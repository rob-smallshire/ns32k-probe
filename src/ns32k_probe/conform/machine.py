"""A small model of the registers, flags and sandbox, to work out what a sequence of instructions should do.

It executes a list of instructions with the functions in reference.py. It isn't a decoder: an operand here is
an object that knows its own panasm text.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from ns32k_probe.conform import reference as ref
from ns32k_probe.conform.model import FP0, SANDBOX, SANDBOX_SIZE, SB0, SP0, Case, flag_bits, register, sandbox

M32 = 0xFFFFFFFF


@dataclass(frozen=True)
class Operand:
    text: str
    register: int | None = None
    address: int | None = None          # in memory
    value: int | None = None            # an immediate
    tos: bool = False


def reg(n: int) -> Operand:
    return Operand(f"R{n}", register=n)


def at(offset: int, base: str = "SB") -> Operand:
    """The sandbox's byte `offset`, by way of SB or FP, or as an absolute address or a label."""
    address = SANDBOX + offset
    text = {"SB": f"{address - SB0}(SB)", "FP": f"{address - FP0}(FP)", "@": f"@{address}",
            "label": f"sandbox+{offset}"}[base]
    return Operand(text, address=address)


def imm(value: int, size: str) -> Operand:
    return Operand(str(ref.signed(value, size)), value=value & ref.mask(size))


TOS = Operand("TOS", tos=True)


class Machine:
    def __init__(self, case: Case):
        self.case = case
        self.r = [register(case, n) for n in range(8)]
        self.flags = {name: int(name in case.flags) for name in "CLFZN"}
        self.memory = bytearray(sandbox(case))
        self.sp, self.fp = SP0, FP0

    # Operands

    def load(self, address: int, length: int) -> int:
        offset = address - SANDBOX
        if offset < 0 or offset + length > SANDBOX_SIZE:
            raise ValueError(f"reads outside the sandbox, at {offset}")
        return int.from_bytes(self.memory[offset:offset + length], "little")

    def store(self, address: int, value: int, length: int) -> None:
        offset = address - SANDBOX
        if offset < 0 or offset + length > SANDBOX_SIZE:
            raise ValueError(f"writes outside the sandbox, at {offset}")
        self.memory[offset:offset + length] = (value & (1 << 8 * length) - 1).to_bytes(length, "little")

    def read(self, operand: Operand, size: str) -> int:
        """An operand of access class read."""
        n = ref.BYTES[size]
        if operand.value is not None:
            return operand.value
        if operand.register is not None:
            return self.r[operand.register] & ref.mask(size)
        if operand.tos:
            self.sp += n
            return self.load(self.sp - n, n)
        return self.load(operand.address, n)

    def peek(self, operand: Operand, size: str) -> int:
        """The old value of an operand of access class rmw."""
        return self.load(self.sp, ref.BYTES[size]) if operand.tos else self.read(operand, size)

    def write(self, operand: Operand, value: int, size: str, *, rmw: bool = False) -> None:
        n = ref.BYTES[size]
        if operand.register is not None:
            keep = M32 & ~ref.mask(size)
            self.r[operand.register] = self.r[operand.register] & keep | value & ref.mask(size)
        elif operand.tos:
            if not rmw:
                self.sp -= n
            self.store(self.sp, value, n)
        else:
            self.store(operand.address, value, n)

    # Instructions

    def two(self, op: str, size: str, src: Operand, dest: Operand) -> None:
        """An instruction of two operands that stores a result in the second."""
        s = self.read(src, size)
        if op in WRITE_ONLY:
            d = 0
        else:
            d = self.peek(dest, size)
        if op == "MOV":
            result, flags = s, {}
        elif op in ref.LOGIC:
            result, flags = ref.LOGIC[op](s, d), {}
        else:
            function, with_carry = ARITHMETIC[op]
            result, flags = function(s, d, size, self.flags["C"] if with_carry else 0)
        self.write(dest, result, size, rmw=op not in WRITE_ONLY)
        self.flags.update(flags)

    def shift(self, op: str, size: str, count: Operand, dest: Operand) -> None:
        n = ref.signed(self.read(count, "B"), "B")
        self.write(dest, ref.shift(op, self.peek(dest, size), n, size), size, rmw=True)

    def compare(self, size: str, src1: Operand, src2: Operand) -> None:
        a = self.read(src1, size)
        self.flags.update(ref.compare(a, self.read(src2, size), size))

    def psr(self) -> int:
        return flag_bits(self.flag_text())

    def flag_text(self) -> str:
        return "".join(name for name in "CLFZN" if self.flags[name])

    # The expectation

    def outcome(self, **changes) -> Case:
        """The case, with what this machine has done to it as the expectation."""
        before = sandbox(self.case)
        memory, at_ = {}, 0
        while at_ < SANDBOX_SIZE:
            if before[at_] != self.memory[at_]:
                end = at_
                while end < SANDBOX_SIZE and before[end] != self.memory[end]:
                    end += 1
                memory[at_] = bytes(self.memory[at_:end])
                at_ = end
            else:
                at_ += 1
        return replace(self.case, flags_out=self.flag_text(), mem_out=memory,
                       r_out={n: v for n, v in enumerate(self.r) if v != register(self.case, n)},
                       sp=self.sp - SP0 if self.sp != SP0 else None, fp=self.fp - FP0 if self.fp != FP0 else None,
                       **changes)


#: The operations whose second operand isn't read, so that TOS pushes.
WRITE_ONLY = ("MOV", "NEG", "ABS", "COM", "NOT")
#: function, and whether it takes the carry in.
ARITHMETIC = {
    "ADD": (ref.add, False), "ADDC": (ref.add, True), "SUB": (ref.sub, False), "SUBC": (ref.sub, True),
    "NEG": (ref.neg, False), "ABS": (ref.abs_, False), "MUL": (ref.mul, False), "QUO": (ref.quo, False),
    "REM": (ref.rem, False), "DIV": (ref.div, False), "MOD": (ref.mod, False), "ADDP": (ref.addp, True),
    "SUBP": (ref.subp, True),
}
