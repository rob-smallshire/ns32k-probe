"""What the NS32081 should do, in exact arithmetic: IEEE 754 formats and rounding, as National's
Instruction Set Reference Manual describes them (ISR 2-12 to 2-14 and 3-10 to 3-15).

Numbers are bit patterns. An operation gives a Result: the bits to store (or None, if it
traps), the FSR, and whether it traps.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from math import floor

from ns32k_probe.conform.reference import BITS, mask

NEAREST, ZERO, UP, DOWN = range(4)
UEN, UF, IEN, IF = 0x08, 0x10, 0x20, 0x40
TT_UNDERFLOW, TT_OVERFLOW, TT_ZERO_DIVIDE, TT_ILLEGAL, TT_INVALID, TT_INEXACT = 1, 2, 3, 4, 5, 6
#: fraction bits, exponent bits
FORMATS = {"F": (23, 8), "L": (52, 11)}


@dataclass(frozen=True)
class Result:
    bits: int | None
    fsr: int
    trap: bool = False


class Reserved(Exception):
    """An infinity, a NaN or a denormalized number."""


def width(f: str) -> int:
    return 1 + sum(FORMATS[f])


def bias(f: str) -> int:
    return (1 << FORMATS[f][1] - 1) - 1


def decode(bits: int, f: str) -> tuple[int, Fraction]:
    """The sign, 0 or 1, and the value."""
    fraction_bits, exponent_bits = FORMATS[f]
    sign = bits >> width(f) - 1
    exponent = bits >> fraction_bits & (1 << exponent_bits) - 1
    fraction = bits & (1 << fraction_bits) - 1
    if exponent == 0 and fraction == 0:
        return sign, Fraction(0)
    if exponent in (0, (1 << exponent_bits) - 1):
        raise Reserved
    value = (1 + Fraction(fraction, 1 << fraction_bits)) * Fraction(2) ** (exponent - bias(f))
    return sign, -value if sign else value


def to_integer(value: Fraction, mode: int) -> int:
    lower = floor(value)
    if value == lower:
        return lower
    if mode == NEAREST:
        rest = value - lower
        if rest == Fraction(1, 2):
            return lower + (lower & 1)
        return lower + (rest > Fraction(1, 2))
    if mode == ZERO:
        return lower if value > 0 else lower + 1
    return lower + (mode == UP)


def _exponent(value: Fraction) -> int:
    """e, where 2**e <= |value| < 2**(e + 1)."""
    value = abs(value)
    e = value.numerator.bit_length() - value.denominator.bit_length()
    return e if value >= Fraction(2) ** e else e - 1


def encode(value: Fraction, f: str, fsr: int, zero_sign: int = 0) -> Result:
    """Round an exact answer to the format, and report how it went."""
    fsr &= ~7
    fraction_bits, _ = FORMATS[f]
    if value == 0:
        return Result(zero_sign << width(f) - 1, fsr)
    e = _exponent(value)
    if e < 1 - bias(f):
        fsr |= UF | TT_UNDERFLOW
        return Result(None, fsr, True) if fsr & UEN else Result(0, fsr)
    unit = Fraction(2) ** (e - fraction_bits)
    whole = to_integer(value / unit, fsr >> 7 & 3)
    rounded = whole * unit
    e = _exponent(rounded)
    if e > bias(f):
        return Result(None, fsr | TT_OVERFLOW, True)
    if rounded != value:
        fsr |= IF | TT_INEXACT
        if fsr & IEN:
            return Result(None, fsr, True)
    significand = int(abs(rounded) / Fraction(2) ** (e - fraction_bits))
    return Result(int(rounded < 0) << width(f) - 1 | e + bias(f) << fraction_bits
                  | significand & (1 << fraction_bits) - 1, fsr)


def _invalid(fsr: int, trap_type: int = TT_INVALID) -> Result:
    return Result(None, fsr & ~7 | trap_type, True)


def arithmetic(op: str, src: int, dest: int, f: str, fsr: int = 0) -> Result:
    """ADD, SUB, MUL or DIV."""
    try:
        (s_sign, s), (d_sign, d) = decode(src, f), decode(dest, f)
    except Reserved:
        return _invalid(fsr)
    if op == "DIV":
        if s == 0:
            return _invalid(fsr, TT_INVALID if d == 0 else TT_ZERO_DIVIDE)
        return encode(d / s, f, fsr, s_sign ^ d_sign)
    if op == "MUL":
        return encode(d * s, f, fsr, s_sign ^ d_sign)
    if op == "SUB":
        s, s_sign = -s, s_sign ^ 1
    # IEEE 754: the zeros' own sign if they agree, otherwise plus, or minus when rounding down.
    zero_sign = s_sign if s == d == 0 and s_sign == d_sign else int(fsr >> 7 & 3 == DOWN)
    return encode(d + s, f, fsr, zero_sign)


def convert(src: int, source: str, dest: str, fsr: int = 0) -> Result:
    """MOVFL and MOVLF."""
    try:
        sign, value = decode(src, source)
    except Reserved:
        return _invalid(fsr)
    return encode(value, dest, fsr, sign)


def from_integer(value: int, f: str, fsr: int = 0) -> Result:
    return encode(Fraction(value), f, fsr)


def sign_operation(op: str, src: int, f: str, fsr: int = 0) -> Result:
    """NEGf and ABSf."""
    try:
        decode(src, f)
    except Reserved:
        return _invalid(fsr)
    top = 1 << width(f) - 1
    return Result(src ^ top if op == "NEG" else src & ~top, fsr & ~7)


def integer(op: str, src: int, f: str, size: str, fsr: int = 0) -> Result:
    """ROUND, TRUNC or FLOOR to an integer."""
    try:
        _, value = decode(src, f)
    except Reserved:
        return _invalid(fsr)
    whole = to_integer(value, {"ROUND": NEAREST, "TRUNC": ZERO, "FLOOR": DOWN}[op])
    if not -(1 << BITS[size] - 1) <= whole < 1 << BITS[size] - 1:
        return _invalid(fsr, TT_OVERFLOW)
    fsr &= ~7
    if whole != value:
        fsr |= IF | TT_INEXACT
        if fsr & IEN:
            return Result(None, fsr, True)
    return Result(whole & mask(size), fsr)


def compare(src1: int, src2: int, f: str) -> dict[str, int]:
    (_, a), (_, b) = decode(src1, f), decode(src2, f)
    return {"Z": int(a == b), "N": int(a > b), "L": 0}


def words(bits: int, f: str) -> tuple[int, ...]:
    """The 32-bit words of a number, low half first, as F registers and memory hold them."""
    return (bits,) if f == "F" else (bits & 0xFFFFFFFF, bits >> 32)
