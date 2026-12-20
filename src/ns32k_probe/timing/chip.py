"""The execution unit: when an NS32016 with an NS32081 finishes each instruction.

`Chip.run` takes one `events.Step` at a time. It asks the bus for instruction bytes and operands
as the instruction needs them, and adds the internal clocks that `timings.TIMINGS` lists. The
data on which an instruction's time depends comes from the step's `facts`.
"""
from __future__ import annotations

import math
from collections.abc import Iterable

from ns32k_probe.timing.bus import ACORN_32016, Board, Bus
from ns32k_probe.timing.events import Operand, Step
from ns32k_probe.timing.timings import ALIKE, TIMINGS


class UnknownInstruction(Exception):
    """The model has no timing for an instruction, because the probes did not measure it."""


SHIFTS = {"ASHi", "LSHi", "ROTi"}
DIVIDES = {"QUOi", "REMi", "DIVi", "MODi"}
LONG = SHIFTS | DIVIDES | {"MULi", "MEIi", "DEIi", "FFSi"}
BITS = {"TBITi", "SBITi", "SBITIi", "CBITi", "CBITIi", "IBITi"}
FIELDS = {"EXTi", "EXTSi", "INSi", "INSSi"}
SPECIAL_REGISTERS = {"PSR", "INTBASE", "UPSR"}
STRINGS = {"MOVSi", "MOVST", "CMPSi", "CMPST", "SKPSi", "SKPST"}
FP = {"ADDf", "SUBf", "MULf", "DIVf", "CMPf", "MOVf", "NEGf", "ABSf", "MOVLF", "MOVFL", "MOVif",
      "ROUNDfi", "TRUNCfi", "FLOORfi", "LFSR", "SFSR"}


DIVIDER_FRACTION = 55       # bits after the point in the NS32081's divider: 54 fits as well, and 56 doesn't
DIVIDER_STEPS = {4: 26, 8: 55}


# Where a form has no cost of its own, the forms whose cost it shares.
FALLBACKS = {"immediate": ("register",), "store": ("memory",)}


def _form(step: Step) -> str:
    """Which operands are in memory: `register` if none is, `immediate` likewise but for a constant,
    `load` for the source alone, `store` for the destination alone, and `memory` for both."""
    if not step.operands:
        return "register"
    *sources, last = step.operands
    if last.in_memory:
        if not sources:
            return "load" if last.access == "read" else "memory"
        return "memory" if sources[0].in_memory else "store"
    first = sources[0] if sources else last
    return "load" if first.in_memory else first.mode if first.mode == "immediate" else "register"


def _parts(step: Step, op: Operand) -> list[tuple[int, int]]:
    """The addresses and sizes of an operand's transfers. MEI and DEI move each half of their
    double-length destination by itself, so a byte takes them as long as a word."""
    if step.name in ("MEIi", "DEIi") and op.access == "rmw":
        return [(op.address, step.size), (op.address + step.size, step.size)]
    return [(op.address, op.size)]


def overshoots(dividend: float, divisor: float, fsize: int) -> bool:
    """Whether the NS32081's divider ends with a negative remainder, so that its quotient is one too high.

    This is textbook radix-2 SRT division. The remainder is kept as a sum and a carry, so that no step waits for a
    carry to travel. Each step doubles it, then adds or subtracts the divisor, or does neither, by an estimate
    from the whole-number parts. Of the dividers tried, only this one predicts which divisions take 6 clocks more:
    all 229 distinct pairs that were timed between registers."""
    def significand(value: float) -> int:
        return int(math.frexp(abs(value))[0] * 2 ** (DIVIDER_FRACTION + 1))

    total, carry, subtrahend = significand(dividend) >> 1, 0, significand(divisor)
    for _ in range(DIVIDER_STEPS[fsize]):
        total, carry = total << 1, carry << 1
        estimate = (total >> DIVIDER_FRACTION) + (carry >> DIVIDER_FRACTION)
        if estimate >= 0:
            addend, carry_in = ~subtrahend, 1
        elif estimate < -1:
            addend, carry_in = subtrahend, 0
        else:
            addend, carry_in = 0, 0
        total, carry = (total ^ carry ^ addend,
                        (total & carry | total & addend | carry & addend) << 1 | carry_in)
    return total + carry < 0


def shift_clocks(bits: int) -> int:
    """How long the NS32081 takes to shift by `bits`: whole bytes, then single bits."""
    return bits % 8 + bits // 8


class Chip:
    def __init__(self, board: Board = ACORN_32016, timings: dict | None = None, start_address: int = 0):
        self.bus = Bus(board, start_address)
        self.t = TIMINGS if timings is None else timings
        self.was_long = False               # whether the last instruction was one of LONG

    @property
    def time(self) -> float:
        return self.bus.time

    # -- parts of an instruction

    def _wait(self, key: str, count: float = 1) -> None:
        self.bus.time += self.t[key] * count

    def _wait_form(self, name: str, step: Step) -> None:
        """Wait for an operation that may have a cost for each form: by which operands are in memory."""
        form = _form(step)
        keys = [f"{name}.{f}" for f in (form, *FALLBACKS.get(form, ()))]
        self._wait(next((key for key in keys if key in self.t), name))

    def _read(self, address: int, size: int) -> None:
        _, end = self.bus.data(address, size)
        self.bus.time = end - self.t["read.overlap"]

    def _write(self, address: int, size: int) -> None:
        _, end = self.bus.data(address, size)
        self.bus.time = end + self.t["write.tail"]

    def _displacement(self, length: int) -> None:
        self.bus.take(length)
        if length == 4:
            self._wait("displacement.4")

    def _address(self, op: Operand) -> None:
        """Fetch an operand's extensions and work out its address."""
        mode = op.mode
        if mode == "register":
            return
        if mode == "immediate":
            self.bus.take(op.size)
            self._wait("immediate")
            if op.size >= 4:
                self._wait("immediate.4")
            return
        if mode == "tos":
            self._wait("tos.write" if op.access == "write" else "tos.read")
        elif mode in ("relative", "absolute"):
            self._displacement(op.displacements[0])
            self._wait("address")
        elif mode in ("memory_relative", "external"):
            self._displacement(op.displacements[0])
            self._wait("address")
            for pointer in op.pointers:
                self._read(pointer, 4)
                self._wait("pointer")
            self._displacement(op.displacements[1])
            self._wait("pointer.displacement")
        if op.scale:
            self._wait("index")
            self._wait(f"index.{op.scale}")
            if op.access == "addr":
                self._wait("index.address")

    def _operands(self, step: Step) -> None:
        for op in step.operands:
            self._address(op)
            if op.in_memory and op.access in ("read", "rmw"):
                for address, size in _parts(step, op):
                    self._read(address, size)
                    if step.name == "MEIi":
                        break                   # only the low half is an operand

    def _store(self, step: Step) -> None:
        if not step.operands:
            return
        op = step.operands[-1]
        if op.in_memory and op.access in ("write", "rmw"):
            for address, size in _parts(step, op):
                self._write(address, size)

    def _implied(self, step: Step) -> None:
        for length in step.implied:
            self.bus.take(length)

    # -- whole instructions

    def run(self, step: Step) -> float:
        """Execute one instruction; return the time at which the next may start."""
        try:
            self._run(step)
        except KeyError as exc:
            raise UnknownInstruction(f"{step.name}: the probes did not measure {exc}") from None
        self.was_long = step.name in LONG
        return self.bus.time

    def _run(self, step: Step) -> None:
        name, bus = step.name, self.bus
        bus.take(step.basic)
        if "trap" in step.facts:
            self._trap(step)
            bus.flush(step.next_address)
        elif step.taken or name in ("Bcond", "ACBi"):
            self._control(step)
            if step.taken:
                bus.flush(step.next_address)
        elif name in ("ENTER", "EXIT", "SAVE", "RESTORE"):
            self._registers(step)
        elif name in ("MOVMi", "CMPMi"):
            self._block(step)
        elif name in STRINGS:
            self._string(step)
        elif name in FP:
            self._float(step)
        else:
            self._integer(step)
            if name in ("BICPSRi", "BISPSRi"):
                bus.flush(step.next_address)

    def run_all(self, steps: Iterable[Step]) -> float:
        for step in steps:
            self.run(step)
        return self.bus.time

    def _control(self, step: Step) -> None:
        name = step.name
        if name == "ACBi":
            self._wait("ACBi.decode")
            self._operands(step)
            self._implied(step)
            self._wait("ACBi.taken" if step.taken else "ACBi.not_taken")
            self._store(step)
            return
        if name in ("BR", "Bcond"):
            self._wait("branch.decode")
            self._implied(step)
            self._wait("branch.taken" if step.taken else "branch.not_taken")
            return
        self._wait("decode" if step.operands else "branch.decode")
        self._operands(step)
        self._implied(step)
        self._wait("CASEi.register" if name == "CASEi" and step.operands[0].mode == "register" else f"{name}.before")
        for is_write, address, size in step.accesses:
            (self._write if is_write else self._read)(address, size)
            if name in ("CXP", "CXPD", "RXP"):
                self._wait("module.access")
        if name == "RET":
            self._wait("RET.after")

    def _trap(self, step: Step) -> None:
        """A trap. Only one that comes before its instruction has changed anything."""
        self._wait("decode")
        self._operands(step)
        self._wait(f"{step.name}.trap")
        for is_write, address, size in step.accesses:
            (self._write if is_write else self._read)(address, size)

    def _registers(self, step: Step) -> None:
        name = step.name
        self._implied(step)
        self._wait(f"{name}.base")
        if step.facts["registers"]:
            self._wait(f"{name}.some")
        for is_write, address, size in step.accesses:
            (self._write if is_write else self._read)(address, size)
            self._wait("registers.write" if is_write else "registers.read")

    def _integer(self, step: Step) -> None:
        name, facts, t = step.name, step.facts, self.t
        self._wait("decode")
        if name in LONG and not self.was_long:
            self._wait("long.after_short")
        if name in BITS | FIELDS:
            self._bits(step)
            return
        if name == "CHECKi":
            self._operands(step)
            bounds, n = step.operands[0], step.size
            self._read(bounds.address, n)
            self._read(bounds.address + n, n)               # even if the number is above the upper bound
            self._wait(f"CHECKi.{facts['outcome']}")
            return
        if name in ("MOVSUi", "MOVUSi"):
            source, dest = step.operands
            self._operands(step)
            self._read(source.address, step.size)
            self._wait("MOVSUi")
            self._write(dest.address, step.size)
            return
        in_memory = bool(step.operands) and step.operands[-1].in_memory and step.operands[-1].access != "read"
        if (in_memory and len(step.operands) == 2 and step.operands[0].mode == "register"
                and f"{ALIKE.get(name, name)}.store" not in t):
            self._wait("register_to_memory")
        self._operands(step)
        if name in SHIFTS | DIVIDES | {"MULi"} and step.operands[0].in_memory:
            self._wait("long.memory_source")
        if name in SHIFTS:
            count = facts["count"]
            self._wait("shift.memory" if in_memory else "shift.base")
            if count:
                self._wait("shift.some")
                self._wait("shift.bit", abs(count))
                if count < 0:
                    self._wait("shift.right")
        elif name == "FFSi":
            position = facts["position"]
            if position is None:
                self._wait("FFSi.none")
            else:
                self._wait("FFSi.found")
                self._wait("FFSi.bit", position - facts["start"])
            if facts["start"]:
                self._wait("FFSi.start")
                self._wait("shift.bit", facts["start"])
        elif name in DIVIDES:
            dividend, divisor = facts["dividend"], facts["divisor"]
            key = f"{name}." + ("-" if dividend < 0 else "+") + ("-" if divisor < 0 else "+")
            if name in ("DIVi", "MODi"):
                key += ".inexact" if dividend % divisor else ".exact"
            self._wait(key)
            self._wait("multiply.byte", step.size)
            if in_memory:
                self._wait("divide.memory")
        elif name == "INDEXi":
            self._wait_form(name, step)
        elif name in ("MULi", "MEIi", "DEIi"):
            self._wait_form(name, step)
            self._wait("multiply.byte", step.size)
        elif name in ("ADDPi", "SUBPi"):
            self._wait("decimal.carry" if _decimal_carry(step) else "decimal")
            if in_memory:
                self._wait("decimal.memory")
        else:
            name = ALIKE.get(name, name)
            self._wait_form(name, step)
            if name == "ABSi" and facts["source"] < 0:
                self._wait("ABSi.negative")
            elif name == "Scondi" and facts["true"] and not in_memory:
                self._wait("Scondi.true")
            elif name in ("SPRi", "LPRi") and facts["register"] in SPECIAL_REGISTERS:
                self._wait(f"{name}.{facts['register']}")
            elif name == "BICPSRi":
                self._wait(f"BICPSRi.{step.size}")          # double words were not measured
        self._store(step)

    def _bits(self, step: Step) -> None:
        name, facts = step.name, step.facts
        self._operands(step)
        self._implied(step)
        base = next(op for op in step.operands if op.access == "regaddr")
        if name in BITS:
            kind = {"T": "test", "S": "set", "C": "set", "I": "invert"}[name[0]]
            if not base.in_memory:
                self._wait(f"bit.{kind}")
                return
            self._wait("bit.memory")
            self._read(facts["address"], 1)
            self._wait(f"bit.memory.{kind}")
            if kind != "test":
                self._write(facts["address"], 1)
            return
        offset = facts["offset"] % (8 if base.in_memory else 32)
        self._wait(f"{name}.base")
        if base.in_memory:
            self._wait("field.memory")
            self._read(facts["address"], 4)
            if name.startswith("EXT"):
                self._wait(f"{name}.memory")
        if offset:
            kind = "extract" if name.startswith("EXT") else "insert"
            self._wait(f"{kind}.some")
            self._wait(f"{kind}.bit", offset)
        if base.in_memory and name.startswith("INS"):
            self._wait(f"{name}.memory")
            self._write(facts["address"], 4)
        elif name.startswith("EXT"):
            self._store(step)

    def _block(self, step: Step) -> None:
        name, n, facts = step.name, step.size, step.facts
        self._wait("decode")
        self._operands(step)
        self._implied(step)
        self._wait(f"{name}.base")
        if n == 1:
            self._wait("block.bytes")
        source, dest = step.operands[0].address, step.operands[1].address
        for k in range(facts["compared"]):
            self._read(source + k * n, n)
            self._wait(f"{name}.middle")
            (self._write if name == "MOVMi" else self._read)(dest + k * n, n)
            self._wait(f"{name}.element")

    def _string(self, step: Step) -> None:
        name, facts = step.name, step.facts
        translated = name.endswith("T")
        n = 1 if translated else step.size
        if not facts["count"]:
            self._wait(f"{name.removesuffix('T')}i.zero" if translated else f"{name}.zero")
            return
        slow = name != "MOVSi" or facts["backward"] or facts["match"]
        key = "MOVSi.options" if name == "MOVSi" and slow else name
        self._wait(f"{key}.base")
        delta, source, dest = -n if facts["backward"] else n, facts["source"], facts["dest"]
        for k in range(facts["elements"]):
            self._read(source + k * delta, n)
            if name.startswith("CMPS"):
                self._read(dest + k * delta, n)
            self._wait(f"{key}.element")
            if translated:
                self._read(source, 1)           # the translation table; its address does not matter
            if name.startswith("MOVS"):
                self._write(dest + k * delta, n)
            if facts["stopped"] and k == facts["elements"] - 1:
                self._wait(f"{key}.stopped")
            else:
                self._wait(f"{key}.next")

    # -- the NS32081

    def _float(self, step: Step) -> None:
        for op in step.operands:
            self._address(op)
            if op.in_memory and op.access in ("read", "rmw"):
                self._read(op.address, op.size)
                if step.name in ("MOVif", "LFSR"):
                    self._wait("slave.load.integer")
                else:
                    self._wait("slave.load")
                    self._wait("slave.load.more", op.size // 8)
        self._wait(step.name if step.name in self.t else f"{step.name}.base")
        self.bus.time += self._float_clocks(step)
        op = step.operands[-1]
        if op.in_memory and op.access in ("write", "rmw"):
            if step.name in ("ROUNDfi", "TRUNCfi", "FLOORfi"):
                self._wait("slave.store.integer")
            elif step.name == "SFSR":
                self._wait("SFSR.store")
            else:
                self._wait("MOVif.store" if step.name == "MOVif" else "slave.store")
                self._wait("slave.store.more", op.size // 8)
            self._write(op.address, op.size)

    def _float_clocks(self, step: Step) -> float:
        name, facts, t = step.name, step.facts, self.t
        if name in ("ADDf", "SUBf"):
            source = -facts["source"] if name == "SUBf" else facts["source"]
            return self._add_clocks(facts["dest"], source)
        if name == "MULf":
            if not facts["source"] or not facts["dest"]:
                return t["MULf.zero"]
            return t["MULf.long"] if step.fsize == 8 else 0
        if name == "DIVf":
            return self._divide_clocks(facts["dest"], facts["source"], step.fsize)
        if name == "CMPf":
            a, b = facts["source"], facts["dest"]
            if not a or not b:
                return t["CMPf.zero"]
            if (a < 0) != (b < 0):
                return t["CMPf.signs"]
            if a == b:
                return t["CMPf.equal"]
            return t["CMPf.mantissa"] if math.frexp(a)[1] == math.frexp(b)[1] else 0
        if name == "MOVif":
            value = facts["integer"]
            clocks = t["MOVif.short"] if step.size < 4 else 0
            if not value:
                return clocks + t["MOVif.zero"]
            return clocks + shift_clocks(32 - abs(value).bit_length()) + (t["MOVif.negative"] if value < 0 else 0)
        if name in ("ROUNDfi", "TRUNCfi", "FLOORfi"):
            short = t["integer.short"] if step.size < 4 else 0
            return short + self._to_integer_clocks(name, facts["source"])
        return 0

    def _add_clocks(self, a: float, b: float) -> float:
        t = self.t
        if not a or not b:
            return t["ADDf.zero"]
        (ma, ea), (mb, eb) = math.frexp(a), math.frexp(b)
        align = abs(ea - eb)
        if (a < 0) == (b < 0):
            carry = math.frexp(a + b)[1] > max(ea, eb)
            return (t["ADDf.add"] + shift_clocks(align) + (t["ADDf.carry"] if carry else 0)
                    + (0 if align else t["ADDf.aligned"]))
        result = a + b
        if not result:
            return t["ADDf.cancel"]
        normalise = max(ea, eb) - math.frexp(result)[1]
        if not normalise:
            return t["ADDf.subtract"] + shift_clocks(align)
        if not align:
            return (t["ADDf.normalise"] + shift_clocks(normalise)
                    + (t["ADDf.reversed"] if abs(b) > abs(a) else 0))
        return t["ADDf.both"] + shift_clocks(align if normalise == 1 else normalise)

    def _divide_clocks(self, dividend: float, divisor: float, fsize: int) -> float:
        t = self.t
        if not dividend:
            return t["DIVf.zero"]
        below = math.frexp(abs(dividend))[0] < math.frexp(abs(divisor))[0]
        return ((t["DIVf.long"] if fsize == 8 else 0) + (t["DIVf.below"] if below else 0)
                + (t["DIVf.correct"] if overshoots(dividend, divisor, fsize) else 0))

    def _to_integer_clocks(self, name: str, value: float) -> float:
        t = self.t
        if not value:
            return t["integer.zero"]
        clocks = shift_clocks(max(36 - (math.frexp(value)[1] - 1), 0))
        if name == "ROUNDfi" and abs(round(value)) > abs(value):
            clocks += t["ROUNDfi.up"]
        if name == "FLOORfi" and value < 0:
            clocks += t["FLOORfi.negative"] + (t["FLOORfi.adjust"] if value != math.floor(value) else 0)
        return clocks


def _decimal_carry(step: Step) -> bool:
    """Whether any digit of a decimal addition or subtraction carries or borrows."""
    a, b, carry = step.facts["addend"], step.facts["augend"], 0
    for k in range(2 * step.size):
        x, y = a >> 4 * k & 15, b >> 4 * k & 15
        carry = int(y + x + carry > 9) if step.name == "ADDPi" else int(y - x - carry < 0)
        if carry:
            return True
    return False
