"""PROBE8's catalogue: behaviour that CONFORM and PROBE6 left open (QUESTIONS.md, items B13 to B23).

Nearly every test is an observation. Their notes say how to read the result. The groups run in order of
risk. Writes to a constant come last, because PROBE6's crashed its own harness: they went to the last
address used for data, which was the harness's copy of SP. These tests set that address themselves, keep
SP in R7, and put the copy back.

Left out, because they can stop the machine until it is reset: WAIT and DIA. Also left out are FLOOR,
ROUND and TRUNC from an immediate, and CMPF and CMPL of a reserved operand, which lock up the CPU and FPU
(UI85 [pdf 3], items 2 and 3).
"""
from __future__ import annotations

import random
import struct

from ns32k_probe.model import Expect, Group, Test
from ns32k_probe.suite import ALL_FLAGS, BASICS, ISR
from ns32k_probe.suite6 import (
    BITS,
    I_FIELD,
    IMMEDIATE,
    M32,
    MARKERS,
    SCALED_B,
    UPPER,
    format2,
    format4,
    raw,
    three,
    within,
    words,
)

CONFORM_FOUND = "CONFORM on a real board, 2026-12-19"

# ---------------------------------------------------------------------------------------
# check: B13. The number minus the lower bound, when one of them is negative.


def _check_tests():
    cases = {
        "B": ((100, -100, (27, 0, 100, -1, -5, -100, 101, 127, -101, -128)),
              (100, 0, (50, -5, -128, 101)), (-10, -100, (-50, -10, -100, -5, -101, 0, 27)),
              (127, -128, (27, -27, 127, -128))),
        "W": ((1000, -1000, (27, 0, 1000, -1, -5, -1000, 1001, 32767, -1001, -32768)),
              (1000, 0, (500, -5, -32768, 1001)), (-100, -1000, (-500, -100, -1000, -50, -1001, 0, 27)),
              (32767, -32768, (27, -27, 32767, -32768))),
        "D": ((100000, -100000, (27, -5, 100001, -100001)), (100000, 0, (-5,)), (-100, -1000, (-500, 27)))}
    for size, bounds in cases.items():
        code = {"B": "b", "W": "h", "D": "i"}[size]
        mask = (1 << BITS[size]) - 1
        for upper, lower, numbers in bounds:
            for number in numbers:
                difference = (number & mask) - (lower & mask) & M32
                inside = lower <= number <= upper
                yield Test(f"check{size.lower()}.{number}.{lower}.{upper}",
                           f"CHECK{size} of {number} against {lower} to {upper}", f"CHECK{size} R0, sandbox, R1",
                           registers={0: UPPER, 1: within(number, size)}, sandbox=struct.pack(f"<2{code}", upper, lower),
                           expect=Expect(ISR, flags={"F": int(not inside)}),
                           notes=f"R0 = {difference:08X} if zero-extended values are subtracted in 32 bits, and "
                                 f"{number - lower & M32:08X} if sign-extended ones are.")


CHECK = Group("check", "B13: what CHECKi leaves, with negative numbers and bounds", tuple(_check_tests()))

# ---------------------------------------------------------------------------------------
# division: B14. The double-length number is far too big for the quotient.


def _division_tests():
    rng = random.Random(8)
    for size, bits in BITS.items():
        top = 1 << bits
        pairs = [(top // 2, top - 1), (top // 2 + 1, top - 1), (top - 1, top - 1), (top - 1, top - 2),
                 (top // 4 + 1, top // 2 + 3), (3, 7), (1, 2), (1, top - 1)]
        for _ in range(6):
            divisor = rng.randrange(top // 4, top // 2)
            pairs.append((divisor, rng.randrange(2 * divisor, top)))
        for n, (divisor, high) in enumerate(pairs):
            low = rng.randrange(top)
            yield Test(f"dei{size.lower()}.{n}", f"DEI{size}: H'{high:X}:{low:X} by H'{divisor:X}", f"DEI{size} R1, R2",
                       registers={1: divisor, 2: within(low, size), 3: within(high, size)},
                       notes="R2 gets the remainder, and R3 the quotient. Neither fits.")


DIVISION = Group("division", "B14: quotients more than one bit too long", tuple(_division_tests()))

# ---------------------------------------------------------------------------------------
# ffs: B15.


def _ffs_tests():
    for size, bits in BITS.items():
        for start in dict.fromkeys((bits - 1, bits, bits + 1, 31, 32, 33, 64, 128, 255)):
            for base in (M32, 1):
                yield Test(f"ffs{size.lower()}.{start}.{base:x}", f"FFS{size} of H'{base:X}, from bit {start}",
                           f"FFS{size} R1, R0", registers={0: within(start, "B"), 1: base})


FFS = Group("ffs", "B15: FFSi with a start beyond the operand", tuple(_ffs_tests()))

# ---------------------------------------------------------------------------------------
# trunc, round: B16. Each test converts eight numbers in one rounding mode. For each, the sandbox gets
# the low word of the FSR, then the low word of the result.

FRACTIONS = (0.25, 0.5, 0.75, 0.875, 0.999)
_VALUES = tuple(sign * (whole + part) for sign in (1, -1) for whole in (0, 1, 2) for part in FRACTIONS) + (0.0, 1.0)
_FEWER = (0.25, 0.5, 0.75, 1.25, 1.5, 1.75, 2.5, 0.999, -0.25, -0.5, -0.75, -1.25, -1.5, -1.75, -2.5, -0.999)
#: "to nearest, to zero, up, down": FSR bits 7 and 8.
MODES = ("nearest", "zero", "up", "down")


def _conversions(op: str, f: str, i: str, mode: int, values: tuple[float, ...]) -> str:
    size = 4 if f == "F" else 8
    directive = ".float" if f == "F" else ".long"
    out = ["BR {t}go", ".align 8", "{t}v: " + directive + " " + ", ".join(repr(v) for v in values), "{t}go: ADDR sandbox, R3",
           "ADDR {t}v, R2"]
    for n in range(len(values)):
        out += [f"LFSR {mode << 7}", f"MOV{f} {n * size}(R2), F0", "MOVQD 0, R0", f"{op}{f}{i} F0, R0", "SFSR R1",
                f"MOVW R1, {4 * n}(R3)", f"MOVW R0, {4 * n + 2}(R3)"]
    return "\n".join(out + ["LFSR 0"])


def _grid(op: str, f: str, i: str, values: tuple[float, ...]):
    for mode, name in enumerate(MODES):
        for first in range(0, len(values), 8):
            chosen = values[first:first + 8]
            yield Test(f"{op.lower()}{f.lower()}{i.lower()}.{name}.{first}", f"{op}{f}{i}, rounding mode {name}, of "
                       + ", ".join(f"{v:g}" for v in chosen), _conversions(op, f, i, mode, chosen), fpu=True,
                       notes="Sandbox: for each number, the FSR's low word, then the result's. IF is H'40, and TT = 6 is "
                             "an inexact result.")


def _trunc_tests():
    yield from _grid("TRUNC", "F", "D", _VALUES)
    yield from _grid("TRUNC", "L", "D", _VALUES)
    yield from _grid("TRUNC", "F", "W", _FEWER)
    yield from _grid("TRUNC", "L", "B", _FEWER)
    for mode, name in enumerate(MODES):
        for value in (0.25, -0.75, 1.5):
            yield Test(f"trunc.ien.{name}.{value}", f"TRUNCFD of {value}, rounding mode {name}, with IEN set",
                       f"BR {{t}}go\n.align 4\n{{t}}v: .float {value}\n{{t}}go: MOVF {{t}}v, F0\nLFSR {mode << 7 | 0x20}\n"
                       "TRUNCFD F0, R0", fpu=True,
                       notes="Trap (FPU) if the conversion sets the inexact condition.")


TRUNC = Group("trunc", "B16: when TRUNCfi reports an inexact result", tuple(_trunc_tests()))
ROUND = Group("round", "B16: the same for ROUNDfi and FLOORfi",
              (*_grid("ROUND", "F", "D", _FEWER), *_grid("FLOOR", "F", "D", _FEWER)))

# ---------------------------------------------------------------------------------------
# movlf: B17.

_LONGS = (
    ("quiet-nan", 0x7FF8000000000000, "a quiet NaN"), ("negative-nan", 0xFFF8000000000000, "a negative quiet NaN"),
    ("signalling-nan", 0x7FF4000000000000, "a NaN with the top bit of its fraction clear"),
    ("low-nan", 0x7FF0000000000001, "a NaN with only the lowest bit of its fraction set"),
    ("full-nan", 0x7FFFFFFFFFFFFFFF, "a NaN with a fraction of ones"),
    ("infinity", 0x7FF0000000000000, "infinity"), ("negative-infinity", 0xFFF0000000000000, "minus infinity"),
    ("small-denormal", 0x0000000000000001, "the smallest denormalized number"),
    ("large-denormal", 0x000FFFFFFFFFFFFF, "the largest denormalized number"),
    ("half-denormal", 0x0008000000000000, "a denormalized number with only its top bit set"),
    ("negative-denormal", 0x800FFFFFFFFFFFFF, "the largest negative denormalized number"),
    ("negative-zero", 0x8000000000000000, "minus zero"),
    ("largest-single", 0x47EFFFFFE0000000, "the largest single number"),
    ("rounds-down", 0x47EFFFFFEFFFFFFF, "just above the largest single, which rounds down to it"),
    ("rounds-up", 0x47EFFFFFF0000000, "just above the largest single, which rounds up to 2^128"),
    ("2p128", 0x47F0000000000000, "2^128"), ("largest-double", 0x7FEFFFFFFFFFFFFF, "the largest double number"),
    ("smallest-single", 0x3810000000000000, "the smallest normal single, 2^-126"),
    ("rounds-to-normal", 0x380FFFFFFFFFFFFF, "just below 2^-126, which rounds up to it"),
    ("2p-127", 0x3800000000000000, "2^-127, a single only as a denormalized number"),
    ("2p-149", 0x36A0000000000000, "2^-149, the smallest denormalized single"),
    ("smallest-double", 0x0010000000000000, "the smallest normal double"),
)
_SINGLES = (("quiet-nan", 0x7FC00000), ("negative-nan", 0xFFC00000), ("signalling-nan", 0x7FA00000),
            ("infinity", 0x7F800000), ("negative-infinity", 0xFF800000), ("small-denormal", 1),
            ("large-denormal", 0x007FFFFF), ("negative-denormal", 0x807FFFFF))
_FSR_NOTE = "The FSR is in the record, after a trap too. "


def _movlf_tests():
    for uen in (0, 8):
        for name, value, title in _LONGS:
            if uen and value & 0x7FF0000000000000 == 0x7FF0000000000000:
                continue                        # UEN has nothing to do with those
            yield Test(f"movlf.{name}{'.uen' if uen else ''}", f"MOVLF of {title}" + (", with UEN set" if uen else ""),
                       f"LFSR {uen}\nADDR sandbox, R3\nMOVLF 0(R3), F0", sandbox=struct.pack("<Q", value), fpu=True,
                       notes=_FSR_NOTE + "TT: 1 underflow, 2 overflow, 5 reserved operand, 6 inexact.")
    for name, value in _SINGLES:
        yield Test(f"movfl.{name}", f"MOVFL of H'{value:08X}", "ADDR sandbox, R3\nMOVFL 0(R3), F0", fpu=True,
                   sandbox=words(value), notes=_FSR_NOTE + "To compare with MOVLF.")


MOVLF = Group("movlf", "B17: MOVLF of reserved operands, and at the ends of its range", tuple(_movlf_tests()))

# ---------------------------------------------------------------------------------------
# widths: B18. With H'5A in the top byte, the address is the same one, so an interrupt does no harm.


def _width_tests():
    for name in ("SP", "FP", "SB", "INTBASE"):
        yield Test(f"width.{name.lower()}", f"LPRD {name}, then SPRD, with H'5A in the top byte",
                   f"SPRD {name}, R5\nADDD H'5A000000, R5\nLPRD {name}, R5\nSPRD {name}, R0\n"
                   + (f"ADDR 0({name}), R1\n" if name != "INTBASE" else "")
                   + f"SUBD H'5A000000, R5\nLPRD {name}, R5",
                   notes="R0 is what SPRD read back, and R1 what ADDR gives. Both keep the 5A if the register has 32 bits. "
                         "R5 is the proper value.")
        yield Test(f"width.{name.lower()}.ones", f"LPRD {name}, then SPRD, with H'FF in the top byte",
                   f"SPRD {name}, R5\nMOVD R5, R4\nORD H'FF000000, R4\nLPRD {name}, R4\nSPRD {name}, R0\nLPRD {name}, R5",
                   notes="R0 is what SPRD read back.")
    yield Test("width.adjsp", "ADJSPD that carries SP past 24 bits",
               "SPRD SP, R5\nADJSPD -H'1000000\nSPRD SP, R0\nLPRD SP, R5",
               notes="R0 - R5 = 1000000 if SP keeps more than 24 bits.")


WIDTHS = Group("widths", "B18: how many bits the dedicated registers keep", tuple(_width_tests()))

# ---------------------------------------------------------------------------------------
# user: B19, B20 and B21. The tests go into user mode, and BPT brings them back.

_USER = "BISPSRW H'100\n"
_BACK = "\nBPT"
_LOW_BITS = "\n.byte 0, 0, 0, H'41"


def _user(name: str, title: str, code: str, *, setup: str = "", notes: str = "", **kwargs) -> Test:
    return Test(f"user.{name}", f"{title}, in user mode", setup + _USER + code + _BACK,
                notes=("BPT means that it didn't trap. " + notes).strip(), **kwargs)


def _movsu(op: str, size: str, source: int, destination: int) -> str:
    code = 0b0011 if op == "MOVSU" else 0b0111
    return raw(three(0xAE, code, source, destination, I_FIELD[size]), 3, f"{op}{size}")


def _user_tests():
    yield _user("nop", "NOP", "NOP", expect=Expect("the harness", trap="BPT"))
    yield _user("ill", "SPRD INTBASE, R0", "SPRD INTBASE, R0", expect=Expect(ISR, trap="ILL"))
    copied = "Sandbox+8 changes if the operand was copied. The trap's PSR shows the flags."
    for flags, suffix in (({}, ""), (ALL_FLAGS, ".flags")):
        for op in ("MOVSU", "MOVUS"):
            for size in BITS:
                yield _user(f"{op.lower()}{size.lower()}{suffix}", f"{op}{size} 0(R3), 8(R3)"
                            + (" with every flag set" if flags else ""), f"{op}{size} 0(R3), 8(R3)",
                            setup="ADDR sandbox, R3\n", sandbox=MARKERS, flags=flags, notes=copied)
    for op in ("MOVSU", "MOVUS"):
        for size in BITS:
            yield Test(f"super.{op.lower()}{size.lower()}", f"{op}{size} 0(R3), 8(R3), in supervisor mode",
                       f"ADDR sandbox, R3\n{op}{size} 0(R3), 8(R3)", sandbox=MARKERS, flags=ALL_FLAGS, notes=copied)
    for name, code in (("bicpsrd", raw(0xA17F, 2) + _LOW_BITS), ("bispsrd", raw(0xA37F, 2) + _LOW_BITS),
                       ("bicpsrd-u", raw(0xA17F, 2) + "\n.byte 0, 0, 1, 0"), ("bicpsrw", "BICPSRW H'41"),
                       ("bispsrw", "BISPSRW H'41"), ("sprw-psr", "SPRW PSR, R0"), ("lprd-sp", "SPRD SP, R0\nLPRD SP, R0")):
        yield _user(name, name.upper().replace("-", " "), code, flags=ALL_FLAGS,
                    notes="The D forms aren't documented. Flag C is H'1 and Z H'40.")
    for op, name in ((0, "RDVAL"), (1, "WRVAL"), (2, "LMR"), (3, "SMR")):
        yield _user(name.lower(), f"{name}, with no MMU", raw(three(0x1E, op, 0, 0, 3), 3), registers={0: 0},
                    notes="ILL or UND: the ISR gives both.")
    yield _user("custom", "A custom slave's instruction (first byte H'16)", raw(0x16, 3), registers={0: 0},
                notes="UND in supervisor mode.")


USER = Group("user", "B19 to B21: privileged and undefined instructions in user mode", tuple(_user_tests()))


def _space_register_tests():
    for op in ("MOVSU", "MOVUS"):
        for title, source, destination in (("registers for both", 1, 2), ("a register source", 1, 0b01011),
                                           ("a register destination", 0b01011, 2)):
            code = _movsu(op, "D", source, destination) + ("\n.byte 8" if source > 7 or destination > 7 else "")
            for user in (False, True):
                yield Test(f"space.{op.lower()}.{'user' if user else 'super'}.{title.split()[-1]}",
                           f"{op}D with {title}, in {'user' if user else 'supervisor'} mode",
                           "ADDR sandbox, R3\nADDR sandbox+16, R1\nADDR sandbox+24, R2\nMOVD 4(R3), R5\n"
                           + (_USER if user else "") + code + (_BACK if user else ""), sandbox=MARKERS,
                           notes="R1 and R2 are the addresses of 55555555 and 77777777, and 0(R3) would be sandbox+8. They "
                                 "show whether a register is an address, or holds the operand.")


SPACES = Group("spaces", "B19: MOVSUi and MOVUSi with registers", tuple(_space_register_tests()))

# ---------------------------------------------------------------------------------------
# constant: B22. Writes to an immediate operand. Interrupts are off, because taking one uses addresses too.
#
# Each test uses sandbox+16 for data first, so that the last address is never the harness's. `between`
# then sets what may or may not count. After the write, ADDQD instructions stand where the constant would
# be, and R2 counts those that ran: a long constant covers two.

_DATA = 0x12345678


def _constant(name: str, title: str, between: str, *, size: str = "D", write: str | None = None, after: str = "",
              notes: str = "", registers: dict | None = None, nops: bool = False) -> Test:
    write = write or raw(format4(0b0101, 0, IMMEDIATE, I_FIELD[size]), 2, f"MOV{size} R0, <constant>")
    filler = "NOP\n" * 8 if size == "B" or nops else "ADDQD 1, R2\n" * 4
    return Test(f"constant.{name}", title,
                f"SPRD SP, R7\nBICPSRW H'800\nADDR sandbox, R3\nMOVD 16(R3), R5\n{between}\nMOVQD 0, R2\n{write}\n{filler}"
                f"SPRD SP, R4\n{after}\nLPRD SP, R7\nMOVD R7, saved_sp\nBISPSRW H'800",
                registers={0: _DATA, 1: 0x9ABCDEF0} | (registers or {}), sandbox=MARKERS,
                notes=("Sandbox+16 changes if the step before the write doesn't set the address. " + notes).strip()
                + (" R2 = 2 if a four-byte constant was stepped over, and 4 if not." if size == "D" and not nops else ""))


def _constant_tests():
    for size in ("D", "W", "B"):
        yield _constant(f"read.{size.lower()}", f"MOV{size} R0, <constant>, after reading sandbox+8", "MOVD 8(R3), R5",
                        size=size)
    yield _constant("read.odd", "MOVD R0, <constant>, after reading a double word at sandbox+9", "MOVD 9(R3), R5")
    yield _constant("read.byte", "MOVD R0, <constant>, after reading a byte at sandbox+11", "MOVB 11(R3), R5")
    yield _constant("write", "MOVD R0, <constant>, after writing sandbox+8", "MOVD R1, 8(R3)")
    yield _constant("modify", "MOVD R0, <constant>, after ADDQD 1, sandbox+8", "ADDQD 1, 8(R3)")
    yield _constant("two", "MOVD R0, <constant>, after MOVD sandbox, sandbox+8", "MOVD 0(R3), 8(R3)")
    yield _constant("compare", "MOVD R0, <constant>, after CMPD sandbox, sandbox+8", "CMPD 0(R3), 8(R3)")
    yield _constant("absolute", "MOVD R0, <constant>, after reading @sandbox+8", "MOVD @(sandbox + 8), R5")
    yield _constant("index", "MOVD R0, <constant>, after reading 0(R3)[R2:D], R2 = 2", "MOVQD 2, R2\nMOVD 0(R3)[R2:D], R5")
    yield _constant("addr", "MOVD R0, <constant>, after ADDR sandbox+8, R5", "ADDR 8(R3), R5",
                    notes="Sandbox+8 changes if ADDR counts.")
    yield _constant("branch", "MOVD R0, <constant>, after a branch", "BR {t}b\nNOP\n{t}b:")
    yield _constant("register", "MOVD R0, <constant>, after ADDD R1, R5", "ADDD R1, R5")
    yield _constant("add", "ADDD R0, <constant>, after reading sandbox+8", "MOVD 8(R3), R5",
                    write=raw(format4(0, 0, IMMEDIATE, 3), 2, "ADDD R0, <constant>"))
    yield _constant("movq", "MOVQD 3, <constant>, after reading sandbox+8", "MOVD 8(R3), R5",
                    write=raw(format2(0b101, 3, IMMEDIATE, 3), 2, "MOVQD 3, <constant>"))
    yield _constant("movs", "MOVD R0, <constant>, after MOVSB of 4 bytes, sandbox to sandbox+8",
                    "MOVD R0, R6\nMOVQD 4, R0\nMOVD R3, R1\nADDR 8(R3), R2\nMOVSB\nMOVD R6, R0",
                    notes="A string's address may be the last byte's, or the one after.")


CONSTANT = Group("constant", "B22: a write to a constant goes to the last address", tuple(_constant_tests()))


def _stack_tests():
    look = "MOVD {0}(SP), R5\nMOVD {1}(SP), R6"
    yield _constant("push", "MOVD R0, <constant>, after MOVD R1, TOS", "MOVD R1, TOS", after=look.format(0, 4),
                    notes="R5 is what was pushed: 12345678 if the push counts, and 9ABCDEF0 if not.")
    yield _constant("pop", "MOVD R0, <constant>, after MOVD TOS, R5", "MOVD R1, TOS\nMOVD 16(R3), R6\nMOVD TOS, R5",
                    after=look.format(-4, 0), notes="R5 is what was popped: 12345678 if the pop counts.")
    yield _constant("tos-read", "MOVD R0, <constant>, after CMPD TOS, R1", "MOVD R1, TOS\nMOVD R1, TOS\nMOVD 16(R3), R6\nCMPD TOS, R1",
                    after=look.format(-4, 0), notes="R5 is what was popped.")
    yield _constant("bsr", "MOVD R0, <constant>, after BSR", "ADDR {t}s, R6\nBSR {t}s\n{t}s:",
                    after="MOVD 0(SP), R5", notes="R5 = R6 if the return address was left alone.")
    yield _constant("ret", "MOVD R0, <constant>, after BSR and RET 0",
                    "BR {t}g\n{t}s: RET 0\n{t}g: ADDR {t}n, R6\nMOVD 16(R3), R5\nBSR {t}s\n{t}n:",
                    after="MOVD -4(SP), R5", notes="R5 = R6 if the popped return address was left alone.")
    yield _constant("save", "MOVD R0, <constant>, after SAVE [R1]", "SAVE [R1]", after="MOVD 0(SP), R5",
                    notes="R5 = 12345678 if SAVE counts, and 9ABCDEF0 if not.")
    yield _constant("pointer", "MOVD R0, <constant>, after reading 0(0(FP)), which points to sandbox+8",
                    "ADDR 8(R3), R5\nMOVD R5, 24(R3)\nSPRD FP, R6\nADDR 24(R3), R5\nLPRD FP, R5\nMOVD 0(0(FP)), R5\nLPRD FP, R6",
                    notes="Sandbox+8 changes if the data counts, and sandbox+24 if the pointer does.")


CONSTANT_STACK = Group("const-tos", "B22: the same, with the stack and pointers", tuple(_stack_tests()))


# If the address came from the bytes of the NOPs, it would be H'A2A2A2, which is in the Acorn board's ROM.


def _indexed_tests():
    for index in (0, 4):
        yield _constant(f"indexed.{index}", f"MOVD R0, <constant>[R6:B], R6 = {index}, after reading sandbox+8",
                        "MOVD 8(R3), R5", registers={6: index}, nops=True,
                        write=raw(format4(0b0101, 0, SCALED_B, 3), 2, "MOVD R0, <constant>[R6:B]")
                        + f"\n.byte H'{IMMEDIATE << 3 | 6:02X}",
                        notes=f"Sandbox+{8 + index} changes if the index is added to the last address.")


CONSTANT_INDEX = Group("const-index", "B22: a constant with an index, as the destination", tuple(_indexed_tests()))

GROUPS: tuple[Group, ...] = (
    BASICS, CHECK, DIVISION, FFS, TRUNC, ROUND, MOVLF, WIDTHS, USER, SPACES, CONSTANT, CONSTANT_STACK, CONSTANT_INDEX)
