"""What National's manuals say that each integer instruction does, as plain Python.

This is written from the Instruction Set Reference Manual, not from any emulator, so that an emulator can be
checked against it. Operands and results are unsigned numbers of the operation's length. A function
that returns flags gives a dictionary of those that the instruction sets, each 0 or 1.
"""
from __future__ import annotations

BITS = {"B": 8, "W": 16, "D": 32}
BYTES = {"B": 1, "W": 2, "D": 4}
#: The conditions in the order of their codes, with the flags that each needs (ISR 3-35).
CONDITIONS = {
    "EQ": lambda f: f["Z"], "NE": lambda f: not f["Z"], "CS": lambda f: f["C"], "CC": lambda f: not f["C"],
    "HI": lambda f: f["L"], "LS": lambda f: not f["L"], "GT": lambda f: f["N"], "LE": lambda f: not f["N"],
    "FS": lambda f: f["F"], "FC": lambda f: not f["F"], "LO": lambda f: not f["L"] and not f["Z"],
    "HS": lambda f: f["L"] or f["Z"], "LT": lambda f: not f["N"] and not f["Z"], "GE": lambda f: f["N"] or f["Z"],
}


def mask(size: str) -> int:
    return (1 << BITS[size]) - 1


def signed(value: int, size: str) -> int:
    value &= mask(size)
    return value - (1 << BITS[size]) if value >> BITS[size] - 1 else value


def _fits(value: int, size: str) -> bool:
    return -(1 << BITS[size] - 1) <= value < 1 << BITS[size] - 1


# Arithmetic: (src, dest, size, C) -> (result, flags) ------------------------------------------

def add(src, dest, size, c=0):
    total = src + dest + c
    return total & mask(size), {"C": int(total > mask(size)),
                                "F": int(not _fits(signed(src, size) + signed(dest, size) + c, size))}


def sub(src, dest, size, c=0):
    return (dest - src - c) & mask(size), {"C": int(dest - src - c < 0),
                                           "F": int(not _fits(signed(dest, size) - signed(src, size) - c, size))}


def neg(src, _dest, size, _c=0):
    return sub(src, 0, size)


def abs_(src, _dest, size, _c=0):
    lowest = signed(src, size) == -(1 << BITS[size] - 1)
    return abs(signed(src, size)) & mask(size), {"F": int(lowest)}


def mul(src, dest, size, _c=0):
    return signed(src, size) * signed(dest, size) & mask(size), {}


def _truncated(dest: int, src: int) -> int:
    quotient = abs(dest) // abs(src)
    return quotient if (dest < 0) == (src < 0) else -quotient


def quo(src, dest, size, _c=0):
    return _truncated(signed(dest, size), signed(src, size)) & mask(size), {}


def rem(src, dest, size, _c=0):
    d, s = signed(dest, size), signed(src, size)
    return d - s * _truncated(d, s) & mask(size), {}


def div(src, dest, size, _c=0):
    return signed(dest, size) // signed(src, size) & mask(size), {}


def mod(src, dest, size, _c=0):
    return signed(dest, size) % signed(src, size) & mask(size), {}


def _decimal(value: int) -> int:
    return int(f"{value:x}")


def addp(src, dest, size, c=0):
    limit = 10 ** (BITS[size] // 4)
    total = _decimal(src) + _decimal(dest) + c
    return int(str(total % limit), 16), {"C": int(total >= limit), "F": 0}


def subp(src, dest, size, c=0):
    limit = 10 ** (BITS[size] // 4)
    total = _decimal(dest) - _decimal(src) - c
    return int(str(total % limit), 16), {"C": int(total < 0), "F": 0}


# Logic and shifts ------------------------------------------------------------------------------

LOGIC = {
    "AND": lambda s, d: s & d, "OR": lambda s, d: s | d, "XOR": lambda s, d: s ^ d, "BIC": lambda s, d: d & ~s,
    "COM": lambda s, d: ~s, "NOT": lambda s, d: s ^ 1,
}


def shift(op: str, value: int, count: int, size: str) -> int:
    """ASH, LSH or ROT by a count that is shorter than the operand (ISR 3-16)."""
    bits = BITS[size]
    if op == "ROT":
        count %= bits
        return (value << count | value >> bits - count) & mask(size)
    if op == "ASH":
        value = signed(value, size)
    return (value << count if count >= 0 else value >> -count) & mask(size)


def compare(src1: int, src2: int, size: str) -> dict[str, int]:
    return {"Z": int(src1 == src2), "N": int(signed(src1, size) > signed(src2, size)), "L": int(src1 > src2)}


# Bits --------------------------------------------------------------------------------------------

def ffs(base: int, offset: int, size: str) -> tuple[int, int]:
    """The new offset, and F."""
    for bit in range(offset, BITS[size]):
        if base >> bit & 1:
            return bit, 0
    return 0, 1


def extract(memory: int, offset: int, length: int, size: str) -> int:
    """A field of a number whose bit 0 is the base's bit 0."""
    return (memory >> offset & (1 << length) - 1) & mask(size)


def insert(memory: int, offset: int, length: int, value: int, size: str) -> int:
    field = ((1 << length) - 1) << offset
    return memory & ~field | (value & mask(size)) << offset & field


# Strings: the sequence of ISR table 3-4 -------------------------------------------------------------

def string(op: str, memory: bytearray, r: list[int], size: str, flags: dict[str, int], *, backward=False,
           until=False, while_=False, translate=None, origin=0) -> None:
    """MOVS, CMPS or SKPS, changing `memory`, which starts at `origin`, the registers and the flags."""
    n = BYTES[size]
    if op == "CMPS":
        flags.update(Z=1, N=0, L=0)
    while True:
        if r[0] == 0:
            flags["F"] = 0
            return
        at = r[1] - origin
        element = int.from_bytes(memory[at:at + n], "little")
        if translate is not None:
            element = translate(element)
        matches = element == r[4] & mask(size)
        if until and matches or while_ and not matches:
            flags["F"] = 1
            return
        other = r[2] - origin
        if op == "CMPS":
            flags.update(compare(element, int.from_bytes(memory[other:other + n], "little"), size))
            if not flags["Z"]:
                flags["F"] = 0
                return
        elif op == "MOVS":
            memory[other:other + n] = element.to_bytes(n, "little")
        step = -n if backward else n
        r[1] += step
        if op != "SKPS":
            r[2] += step
        r[0] -= 1
