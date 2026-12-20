"""Execute a probe's kernels, to give the timing model its events.

This is not a general emulator. It covers the instructions the timing kernels use, with only
the flags they test, and raises Unsupported for anything else. It decodes with panasm's table.
"""
from __future__ import annotations

import math
import struct
from functools import cache

from panasm import isa

from ns32k_probe.timing.events import Operand, Step

M32 = 0xFFFFFFFF
SCALES = {28: 1, 29: 2, 30: 4, 31: 8}
MEMORY_BASES = {24: "FP", 25: "SP", 26: "SB"}
MEMORY_RELATIVE_BASES = {16: "FP", 17: "SP", 18: "SB"}
PROCREGS = {v: k for k, v in isa.PROCREGS.items()}
VECTORS = {"DVZ": 6, "FLG": 7, "BPT": 8, "UND": 10, "SVC": 5}
STRINGS = {"MOVSi", "MOVST", "CMPSi", "CMPST", "SKPSi", "SKPST"}
TRAPPING = {"SVC": "SVC", "BPT": "BPT", "FLAG": "FLG"}


class _Trap(Exception):
    """An instruction traps, before changing anything."""


class Unsupported(Exception):
    pass


def signed(value: int, size: int) -> int:
    bits = 8 * size
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


def unsigned(value: int, size: int) -> int:
    return value & ((1 << 8 * size) - 1)


@cache
def _by_width() -> list[tuple[int, list]]:
    table = {}
    for ins in isa.all_instructions():
        if isa.PROCESSOR_SETS["32016"].admits(ins):
            table.setdefault(ins.width // 8, []).append(ins)
    return sorted(table.items())


@cache
def _match(word: int) -> isa.Instruction | None:
    best = None
    for width, instructions in _by_width():
        low = word & ((1 << 8 * width) - 1)
        for ins in instructions:
            if low & ins.mask == ins.value and (
                    best is None or ins.mask.bit_count() > best.mask.bit_count()):
                best = ins
    return best


class Machine:
    def __init__(self, image: bytes, origin: int):
        size = 0x10000 if origin + len(image) < 0xF000 else 0x100000
        self.memory = bytearray(size)
        self.stack = size - 0x100
        self.memory[origin:origin + len(image)] = image
        self.r = [0] * 8
        self.f = [0] * 8                    # each register's 32 bits
        self.procregs = {"FP": 0, "SP": self.stack, "SB": 0, "MOD": 0, "INTBASE": 0}
        self.pc = origin
        self.z = self.c = self.flag = False
        self.other_flags = 0                # the rest of the PSR, which nothing here tests

    # -- memory and registers

    def load(self, address: int, size: int) -> int:
        return int.from_bytes(self.memory[address:address + size], "little")

    def store(self, address: int, size: int, value: int) -> None:
        self.memory[address:address + size] = unsigned(value, size).to_bytes(size, "little")

    def _byte(self) -> int:
        value = self.memory[self.pc]
        self.pc += 1
        return value

    def _displacement(self) -> tuple[int, int]:
        first = self.memory[self.pc]
        size = 1 if first < 0x80 else 2 if first < 0xC0 else 4
        value = int.from_bytes(self.memory[self.pc:self.pc + size], "big")
        self.pc += size
        bits = {1: 7, 2: 14, 4: 30}[size]
        value &= (1 << bits) - 1
        return (value - (1 << bits) if value >> (bits - 1) else value), size

    def _push(self, size: int, value: int) -> tuple[bool, int, int]:
        self.procregs["SP"] -= size
        self.store(self.procregs["SP"], size, value)
        return True, self.procregs["SP"], size

    def _pop(self, size: int) -> tuple[int, tuple[bool, int, int]]:
        address = self.procregs["SP"]
        self.procregs["SP"] += size
        return self.load(address, size), (False, address, size)

    @property
    def psr(self) -> int:
        return self.other_flags | self.c | self.flag << 5 | self.z << 6

    @psr.setter
    def psr(self, value: int) -> None:
        self.c, self.flag, self.z = bool(value & 1), bool(value & 0x20), bool(value & 0x40)
        self.other_flags = value & 0xFFFF & ~0x61

    # -- operands

    def _operand(self, mode: int, index: int | None, access: str, size: int, start: int,
                 is_float: bool) -> tuple[Operand, int | None]:
        """The operand, and its register number or immediate value."""
        if mode in SCALES:
            op, number = self._operand(index >> 3, None, "addr", size, start, is_float)
            base = self.r[number] if op.mode == "register" else op.address
            op.mode = "indexed_register" if op.mode == "register" else op.mode
            op.address = (base + self.r[index & 7] * SCALES[mode]) & M32
            op.scale, op.access = SCALES[mode], access
            return op, None
        if mode < 8:
            return Operand("register", access, size, self.r[mode] if access == "addr" else 0), mode
        if mode < 16 or mode in MEMORY_BASES:
            base = self.r[mode - 8] if mode < 16 else self.procregs[MEMORY_BASES[mode]]
            disp, length = self._displacement()
            return Operand("relative", access, size, (base + disp) & M32, (length,)), None
        if mode in MEMORY_RELATIVE_BASES:
            disp1, length1 = self._displacement()
            disp2, length2 = self._displacement()
            pointer = self.procregs[MEMORY_RELATIVE_BASES[mode]] + disp1
            return Operand("memory_relative", access, size, (self.load(pointer, 4) + disp2) & M32,
                           (length1, length2), (pointer,)), None
        if mode == 20:
            value = int.from_bytes(self.memory[self.pc:self.pc + size], "big")
            self.pc += size
            return Operand("immediate", access, size), value
        if mode == 21:
            disp, length = self._displacement()
            return Operand("absolute", access, size, disp, (length,)), None
        if mode == 22:
            disp1, length1 = self._displacement()
            disp2, length2 = self._displacement()
            link_pointer = self.procregs["MOD"] + 4
            entry = self.load(link_pointer, 4) + 4 * disp1
            return Operand("external", access, size, (self.load(entry, 4) + disp2) & M32,
                           (length1, length2), (link_pointer, entry)), None
        if mode == 23:
            stack = self.procregs["SP"]
            if access == "read":
                self.procregs["SP"] += size
            elif access == "write":
                self.procregs["SP"] = stack = stack - size
            return Operand("tos", access, size, stack), None
        if mode == 27:
            disp, length = self._displacement()
            return Operand("relative", access, size, (start + disp) & M32, (length,)), None
        raise Unsupported(f"addressing mode {mode}")

    # -- execution

    def step(self) -> Step:
        """Execute one instruction and describe it."""
        start = self.pc
        ins = _match(self.load(start, 3))
        if ins is None:
            return self._trap(Step("UND", start, 1), "UND")
        word = self.load(start, ins.width // 8)
        self.pc += ins.width // 8
        fields = {name: (word >> lsb) & ((1 << width) - 1) for name, (lsb, width) in ins.fields.items()}
        generals = sorted((op for op in ins.family.operands if op.is_gen), key=lambda op: -ins.fields[op.name][0])
        indexes = {op.name: self._byte() if fields[op.name] in SCALES else None for op in generals}
        basic = self.pc - start
        operands, numbers = {}, {}
        for op in generals:
            size = ins.operand_length(op) or (isa.LENGTHS[ins.choice["i"]] if "i" in ins.choice else 4)
            operands[op.name], numbers[op.name] = self._operand(
                fields[op.name], indexes[op.name], op.access_class, size, start, ins.is_float_operand(op))
        implied, values = [], {}
        for op in ins.family.operands:
            if op.kind.startswith("disp"):
                values[op.name], length = self._displacement()
                implied.append(length)
            elif op.kind.startswith("imm"):
                values[op.name] = self._byte()
                implied.append(1)
            elif not op.is_gen:
                values[op.name] = fields.get(op.name, 0)

        name = ins.family.mnemonic
        self._ins, self._operands, self._numbers, self._values = ins, operands, numbers, values
        self._start, self._next, self._taken, self._accesses, self._facts = start, self.pc, False, [], {}
        isize = isa.LENGTHS[ins.choice["i"]] if "i" in ins.choice else 4
        fsize = isa.LENGTHS[ins.choice["f"]] if "f" in ins.choice else 0
        described = [operands[op.name] for op in generals]
        try:
            self._execute(name, isize, fsize)
        except _Trap as trap:
            return self._trap(Step(name, start, basic, isize, fsize, tuple(described), tuple(implied)), *trap.args)
        self.pc = self._next
        return Step(name, start, basic, isize, fsize, tuple(described),
                    tuple(implied), self._taken, self._next, tuple(self._accesses), self._facts)

    def _trap(self, step: Step, trap: str) -> Step:
        """Enter a trap's handler, whose return address is that of the instruction that trapped."""
        if not self.procregs["INTBASE"]:
            raise Unsupported(f"a {trap} trap with no dispatch table")
        mod, vector = self.procregs["MOD"], self.procregs["INTBASE"] + 4 * VECTORS[trap]
        pushes = [self._push(2, self.psr), self._push(2, mod), self._push(4, step.address)]
        new_mod, offset = self.load(vector, 2), self.load(vector + 2, 2)
        self.procregs.update(MOD=new_mod, SB=self.load(new_mod, 4))
        self.pc = step.next_address = self.load(new_mod + 8, 4) + offset
        step.taken, step.facts = True, {"trap": trap}
        step.accesses = (*pushes, (False, vector, 4), (False, new_mod, 4), (False, new_mod + 8, 4))
        return step

    def _get(self, name: str) -> int:
        op, number = self._operands[name], self._numbers[name]
        is_float = any(o.name == name and self._ins.is_float_operand(o) for o in self._ins.family.operands)
        if op.mode == "immediate":
            return number
        if op.mode == "register":
            bank = self.f if is_float else self.r
            low = unsigned(bank[number], min(op.size, 4))
            return low | bank[number + 1] << 32 if op.size == 8 else low
        return self.load(op.address, op.size)

    def _put(self, name: str, value: int) -> None:
        op, number = self._operands[name], self._numbers[name]
        is_float = any(o.name == name and self._ins.is_float_operand(o) for o in self._ins.family.operands)
        if op.mode == "register":
            bank = self.f if is_float else self.r
            if op.size == 8:
                bank[number], bank[number + 1] = value & M32, value >> 32 & M32
            else:
                mask = (1 << 8 * op.size) - 1
                bank[number] = bank[number] & ~mask & M32 | value & mask
        else:
            self.store(op.address, op.size, value)

    def _get_float(self, name: str) -> float:
        bits, size = self._get(name), self._operands[name].size
        return struct.unpack("<f" if size == 4 else "<d", bits.to_bytes(size, "little"))[0]

    def _put_float(self, name: str, value: float) -> None:
        size = self._operands[name].size
        if size == 4:
            try:
                data = struct.pack("<f", value)
            except OverflowError:
                data = struct.pack("<f", math.copysign(math.inf, value))
        else:
            data = struct.pack("<d", value)
        self._put(name, int.from_bytes(data, "little"))

    def _jump(self, address: int) -> None:
        self._taken, self._next = True, address & M32

    def _execute(self, name: str, n: int, fsize: int) -> None:
        get, put, facts = self._get, self._put, self._facts
        if name in ("ADDi", "SUBi", "ADDCi", "SUBCi", "ANDi", "ORi", "XORi", "BICi"):
            a, b = get("src"), get("dest")
            put("dest", {"ADDi": b + a, "SUBi": b - a, "ADDCi": b + a + self.c, "SUBCi": b - a - self.c,
                         "ANDi": b & a, "ORi": b | a, "XORi": b ^ a, "BICi": b & ~a}[name])
        elif name in ("NEGi", "ABSi", "COMi", "NOTi"):
            value = signed(get("src"), n)
            facts["source"] = value
            put("dest", {"NEGi": -value, "ABSi": abs(value), "COMi": ~value, "NOTi": value ^ 1}[name])
        elif name in ("MOVi", "MOVSUi", "MOVUSi"):
            put("dest", get("src"))
        elif name == "CMPi":
            self.z = get("src1") == get("src2")
        elif name == "CMPQi":
            self.z = unsigned(signed(self._values["src1"] << 4, 1) >> 4, n) == get("src2")
        elif name == "Scondi":
            facts["true"] = {"EQ": self.z, "NE": not self.z}[self._ins.choice["cond"]]
            put("dest", int(facts["true"]))
        elif name == "CVTP":
            put("dest", self._operands["base"].address * 8 + self.r[self._values["offset"]])
        elif name in TRAPPING:
            if name != "FLAG" or self.flag:
                raise _Trap(TRAPPING[name])
        elif name == "MOVQi":
            put("dest", signed(self._values["src"] << 4, 1) >> 4)
        elif name == "ADDQi":
            put("dest", get("dest") + (signed(self._values["src"] << 4, 1) >> 4))
        elif name == "ADDR":
            put("dest", self._operands["src"].address)
        elif name in ("MOVZiD", "MOVZBW"):
            put("dest", get("src"))
        elif name in ("MOVXiD", "MOVXBW"):
            put("dest", signed(get("src"), self._operands["src"].size))
        elif name == "NOP":
            pass
        elif name == "BR":
            self._jump(self._start + self._values["dest"])
        elif name == "Bcond":
            condition = {0: self.z, 1: not self.z}[(self.memory[self._start] >> 4)]
            if condition:
                self._jump(self._start + self._values["dest"])
        elif name == "ACBi":
            value = unsigned(get("index") + (signed(self._values["inc"] << 4, 1) >> 4), n)
            put("index", value)
            if value:
                self._jump(self._start + self._values["dest"])
        elif name == "BSR":
            self._accesses.append(self._push(4, self._next))
            self._jump(self._start + self._values["dest"])
        elif name == "JSR":
            self._accesses.append(self._push(4, self._next))
            self._jump(self._operands["dest"].address)
        elif name == "JUMP":
            self._jump(self._operands["dest"].address)
        elif name == "RET":
            value, access = self._pop(4)
            self._accesses.append(access)
            self.procregs["SP"] += self._values["constant"]
            self._jump(value)
        elif name in ("CXP", "CXPD"):
            mod = self.procregs["MOD"]
            if name == "CXP":
                entry = self.load(mod + 4, 4) + 4 * self._values["index"]
                self._accesses.append((False, mod + 4, 4))
            else:
                entry = self._operands["desc"].address
            descriptor = self.load(entry, 4)
            new_mod = descriptor & 0xFFFF
            self._accesses += [(False, entry, 2), (False, entry + 2, 2)]
            self.procregs["SP"] -= 2
            self._accesses += [self._push(2, mod), self._push(4, self._next)]
            self._accesses += [(False, new_mod, 4), (False, new_mod + 8, 4)]
            self.procregs.update(MOD=new_mod, SB=self.load(new_mod, 4))
            self._jump(self.load(new_mod + 8, 4) + (descriptor >> 16))
        elif name == "RXP":
            address, access1 = self._pop(4)
            mod, access2 = self._pop(2)
            self.procregs["SP"] += 2 + self._values["constant"]
            self.procregs.update(MOD=mod, SB=self.load(mod, 4))
            self._accesses += [access1, access2, (False, mod, 4)]
            self._jump(address)
        elif name in ("RETT", "RETI"):
            address, access1 = self._pop(4)
            mod, access2 = self._pop(2)
            self.psr, access3 = self._pop(2)
            self.procregs["SP"] += self._values.get("constant", 0)
            self.procregs.update(MOD=mod, SB=self.load(mod, 4))
            self._accesses += [access1, access2, access3, (False, mod, 4)]
            self._jump(address)
        elif name == "SETCFG":
            pass
        elif name == "CASEi":
            self._jump(self._start + signed(get("src"), n))
        elif name in ("ENTER", "SAVE"):
            registers = [i for i in range(8) if self._values["reglist"] >> i & 1]
            if name == "ENTER":
                self._accesses.append(self._push(4, self.procregs["FP"]))
                self.procregs["FP"] = self.procregs["SP"]
                self.procregs["SP"] -= self._values["constant"]
            self._accesses += [self._push(4, self.r[i]) for i in registers]
            facts["registers"] = len(registers)
        elif name in ("EXIT", "RESTORE"):
            registers = [7 - i for i in range(8) if self._values["reglist"] >> i & 1]
            for i in reversed(sorted(registers)):
                self.r[i], access = self._pop(4)
                self._accesses.append(access)
            if name == "EXIT":
                self.procregs["SP"] = self.procregs["FP"]
                self.procregs["FP"], access = self._pop(4)
                self._accesses.append(access)
            facts["registers"] = len(registers)
        elif name == "LPRi":
            facts["register"] = register = PROCREGS[self._values["procreg"]]
            if register in ("PSR", "UPSR"):
                self.psr = get("src") if register == "PSR" else self.psr & 0xFF00 | get("src")
            else:
                self.procregs[register] = get("src")
        elif name == "SPRi":
            facts["register"] = register = PROCREGS[self._values["procreg"]]
            put("dest", self.psr if register in ("PSR", "UPSR") else self.procregs[register])
        elif name == "BICPSRi":
            self.psr &= ~get("src")
        elif name == "BISPSRi":
            self.psr |= get("src")
        elif name == "ADJSPi":
            self.procregs["SP"] -= signed(get("src"), n)
        elif name == "MULi":
            facts.update(multiplier=signed(get("src"), n), multiplicand=signed(get("dest"), n))
            put("dest", facts["multiplier"] * facts["multiplicand"])
        elif name == "MEIi":
            a, b = get("src"), unsigned(get("dest"), n)
            facts.update(multiplier=a, multiplicand=b)
            self._put_pair("dest", n, a * b)
        elif name == "DEIi":
            divisor, dividend = get("src"), self._get_pair("dest", n)
            if not divisor:
                raise _Trap("DVZ")
            facts.update(divisor=divisor, dividend=dividend)
            quotient, remainder = divmod(dividend, divisor)
            self._put_pair("dest", n, remainder | quotient << 8 * n)
        elif name in ("QUOi", "REMi", "DIVi", "MODi"):
            divisor, dividend = signed(get("src"), n), signed(get("dest"), n)
            if not divisor:
                raise _Trap("DVZ")
            facts.update(divisor=divisor, dividend=dividend)
            floor_q, modulus = divmod(dividend, divisor)
            truncated = abs(dividend) // abs(divisor) * (1 if (dividend < 0) == (divisor < 0) else -1)
            put("dest", {"QUOi": truncated, "REMi": dividend - truncated * divisor,
                         "DIVi": floor_q, "MODi": modulus}[name])
        elif name in ("ASHi", "LSHi", "ROTi"):
            count, bits = signed(get("count"), 1), 8 * n
            facts["count"] = count = int(math.fmod(count, 32))      # as measured: modulo 32, keeping its sign
            value = signed(get("dest"), n) if name == "ASHi" else get("dest")
            if name == "ROTi":
                k = count % bits
                value = value << k | value >> (bits - k)
            else:
                value = value << count if count >= 0 else value >> -count
            put("dest", value)
        elif name == "FFSi":
            bits, offset = get("base"), get("offset") & 0xFF
            position = next((k for k in range(offset, 8 * n) if bits >> k & 1), None)
            facts.update(start=offset, position=position)
            put("offset", 0 if position is None else position)
            self.flag = position is None
        elif name in ("TBITi", "SBITi", "SBITIi", "CBITi", "CBITIi", "IBITi"):
            offset, base = signed(get("offset"), n), self._operands["base"]
            facts["offset"] = offset
            if base.mode == "register":
                number = self._numbers["base"]
                bit = 1 << (offset & 31)
                value = self.r[number]
            else:
                facts["address"] = address = base.address + (offset >> 3)
                bit, value = 1 << (offset & 7), self.memory[base.address + (offset >> 3)]
            self.flag = bool(value & bit)
            value = {"S": value | bit, "C": value & ~bit, "I": value ^ bit, "T": value}[name[0]]
            if base.mode == "register":
                self.r[number] = value
            elif name[0] != "T":
                self.memory[address] = value
        elif name in ("EXTi", "EXTSi", "INSi", "INSSi"):
            self._bit_field(name, n)
        elif name == "CHECKi":
            bounds, value = self._operands["bounds"].address, signed(get("src"), n)
            upper, lower = (signed(self.load(bounds + k * n, n), n) for k in (0, 1))
            facts["outcome"] = "high" if value > upper else "low" if value < lower else "inside"
            self.r[self._values["dest"]] = (value - lower) & M32
        elif name == "INDEXi":
            accumulator = self._values["accum"]
            facts.update(multiplier=get("length") + 1, multiplicand=self.r[accumulator])
            self.r[accumulator] = (self.r[accumulator] * (get("length") + 1) + get("index")) & M32
        elif name in ("ADDPi", "SUBPi"):
            a, b = (int(f"{get(x):X}", 10) for x in ("src", "dest"))
            limit, carry = 10 ** (2 * n), int(self.c)
            total = b + a + carry if name == "ADDPi" else b - a - carry
            self.c = not 0 <= total < limit
            facts.update(addend=get("src"), augend=get("dest"))
            put("dest", int(str(total % limit), 16))
        elif name in ("MOVMi", "CMPMi"):
            count = self._values["length"] % 16 // n + 1
            source, dest = self._operands["block1"].address, self._operands["block2"].address
            facts.update(count=count, compared=count)
            for k in range(count):
                value = self.load(source + k * n, n)
                if name == "MOVMi":
                    self.store(dest + k * n, n, value)
                elif value != self.load(dest + k * n, n):
                    facts["compared"] = k + 1
                    break
        elif name in STRINGS:
            self._string(name, 1 if name.endswith("T") else n)
        else:
            self._execute_float(name, n, fsize)

    def _get_pair(self, name: str, n: int) -> int:
        op, number = self._operands[name], self._numbers[name]
        if op.mode != "register":
            return self.load(op.address, 2 * n)
        return unsigned(self.r[number], n) | unsigned(self.r[number ^ 1], n) << 8 * n

    def _put_pair(self, name: str, n: int, value: int) -> None:
        op, number = self._operands[name], self._numbers[name]
        if op.mode != "register":
            self.store(op.address, 2 * n, value)
            return
        mask = (1 << 8 * n) - 1
        for register, part in ((number, value), (number ^ 1, value >> 8 * n)):
            self.r[register] = self.r[register] & ~mask & M32 | part & mask

    def _bit_field(self, name: str, n: int) -> None:
        if name.startswith(("EXTS", "INSS")):
            byte = self._values["offset+length"]
            offset, length = byte >> 5, (byte & 31) + 1
        else:
            offset, length = signed(self.r[self._values["offset"]], 4), self._values["length"]
        base = self._operands["base"]
        self._facts.update(offset=offset, length=length)
        mask = (1 << length) - 1
        if base.mode == "register":
            number = self._numbers["base"]
            container, shift = self.r[number], offset & 31
        else:
            self._facts["address"] = address = base.address + (offset >> 3)
            container, shift = self.load(address, 4), offset & 7
        if name.startswith("EXT"):
            self._put("dest", container >> shift & mask)
            return
        container = container & ~(mask << shift) | (self._get("src") & mask) << shift
        if base.mode == "register":
            self.r[number] = container & M32
        else:
            self.store(address, 4, container)

    def _string(self, name: str, n: int) -> None:
        r, facts, options = self.r, self._facts, self._values["options"]
        delta = -n if options & 1 else n
        until, whilst = options >> 1 == 3, options >> 1 == 1
        facts.update(count=r[0], source=r[1], dest=r[2], backward=bool(options & 1),
                     match=until or whilst, stopped=False)
        done = 0
        while r[0]:
            value = self.load(r[1], n)
            done += 1
            if name.endswith("T"):
                value = self.memory[r[3] + value]
            if (until and value == unsigned(r[4], n)) or (whilst and value != unsigned(r[4], n)):
                facts["stopped"] = True
                break
            if name.startswith("CMPS"):
                if value != self.load(r[2], n):
                    facts["stopped"] = True
                    break
            elif name.startswith("MOVS"):
                self.store(r[2], n, value)
            r[1] = (r[1] + delta) & M32
            if not name.startswith("SKPS"):
                r[2] = (r[2] + delta) & M32
            r[0] -= 1
        facts["elements"] = done

    def _execute_float(self, name: str, n: int, fsize: int) -> None:
        get_float, put_float, facts = self._get_float, self._put_float, self._facts
        if name in ("ADDf", "SUBf", "MULf", "DIVf"):
            a, b = get_float("src"), get_float("dest")
            facts.update(source=a, dest=b)
            put_float("dest", {"ADDf": lambda: b + a, "SUBf": lambda: b - a, "MULf": lambda: b * a,
                               "DIVf": lambda: b / a}[name]())
        elif name == "CMPf":
            a, b = get_float("src1"), get_float("src2")
            facts.update(source=a, dest=b)
            self.z = a == b
        elif name in ("MOVf", "NEGf", "ABSf", "MOVLF", "MOVFL"):
            value = get_float("src")
            put_float("dest", {"NEGf": -value, "ABSf": abs(value)}.get(name, value))
        elif name == "MOVif":
            value = signed(self._get("src"), n)
            facts["integer"] = value
            put_float("dest", float(value))
        elif name in ("ROUNDfi", "TRUNCfi", "FLOORfi"):
            value = get_float("src")
            facts["source"] = value
            self._put("dest", {"ROUNDfi": round, "TRUNCfi": math.trunc, "FLOORfi": math.floor}[name](value))
        elif name == "LFSR":
            self._get("src")
        elif name == "SFSR":
            self._put("dest", 0)
        else:
            raise Unsupported(name)
