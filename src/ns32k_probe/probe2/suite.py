"""PROBE2's first catalogue: instructions whose time may depend on their operands.

Each case's time is measured against a baseline kernel without the instruction, so a sweep
reports the instruction's own cycles for each value. Sweeps over bit lengths (0, 1, 3, 7, ...)
are bisected on the machine: where two neighbouring lengths take different times, the program
finds the exact value at which the time changes.
"""
from __future__ import annotations

from ns32k_probe.probe2.model import (
    FPU_LONG,
    FPU_SINGLE,
    Case,
    Group,
    Measure,
    Sweep,
    f32,
    f64,
    ones,
)

BIT_LENGTHS = tuple(ones(n) for n in range(33))            # 0, 1, 3, ..., FFFFFFFF
SINGLE_BITS = tuple(1 << n for n in range(32))             # 1, 2, 4, ..., 80000000
COUNTS = tuple(range(32))
NEGATIVE_COUNTS = tuple(sorted((-n) & 0xFFFFFFFF for n in range(1, 33)))
F = 8                                                      # F register n is register F + n

CASES = {c.name: c for c in (
    # The loop on its own, and simple instructions as checks of the method.
    Case("empty", "", 0, baseline=None, title="the loop alone (ACBD per 8 bodies)"),
    Case("nop", "NOP", 3, title="NOP"),
    Case("movd-rr", "MOVD R1, R0", 3, title="MOVD R1, R0"),
    Case("addd-rr", "ADDD R1, R0", 3, title="ADDD R1, R0"),
    Case("movqd", "MOVQD 1, R0", 3, title="MOVQD 1, R0"),
    Case("movd-imm", "MOVD H'12345678, R0", 6, title="MOVD H'12345678, R0"),
    Case("movd-abs", "MOVD buf1, R0", 12, title="MOVD from program memory (PC relative), aligned"),
    Case("movd-abs-odd", "MOVD buf1+1, R0", 16, title="MOVD from program memory (PC relative), odd"),
    Case("movd-rel", "MOVD 4(R3), R0", 12, title="MOVD from register relative, aligned"),
    Case("movd-rel-odd", "MOVD 5(R3), R0", 16, title="MOVD from register relative, odd"),

    # Integer multiply and divide. R2 holds the destination's starting value.
    Case("base-r2", "MOVD R2, R0", 3, title="MOVD R2, R0 (baseline)"),
    Case("muld", "MOVD R2, R0\nMULD R1, R0", 80, baseline="base-r2", title="MULD R1, R0"),
    Case("mulw", "MOVD R2, R0\nMULW R1, R0", 50, baseline="base-r2", title="MULW R1, R0"),
    Case("mulb", "MOVD R2, R0\nMULB R1, R0", 35, baseline="base-r2", title="MULB R1, R0"),
    Case("quod", "MOVD R2, R0\nQUOD R1, R0", 100, baseline="base-r2", title="QUOD R1, R0"),
    Case("divd", "MOVD R2, R0\nDIVD R1, R0", 110, baseline="base-r2", title="DIVD R1, R0"),
    Case("remd", "MOVD R2, R0\nREMD R1, R0", 100, baseline="base-r2", title="REMD R1, R0"),
    Case("modd", "MOVD R2, R0\nMODD R1, R0", 110, baseline="base-r2", title="MODD R1, R0"),
    Case("quow", "MOVD R2, R0\nQUOW R1, R0", 60, baseline="base-r2", title="QUOW R1, R0"),
    Case("base-r45", "MOVD R4, R2\nMOVD R5, R3", 6, title="MOVD R4, R2; MOVD R5, R3 (baseline)"),
    Case("deid", "MOVD R4, R2\nMOVD R5, R3\nDEID R1, R2", 150, baseline="base-r45",
         title="DEID R1, R2 (dividend R5:R4)"),
    Case("base-r4", "MOVD R4, R2", 3, title="MOVD R4, R2 (baseline)"),
    Case("meid", "MOVD R4, R2\nMEID R1, R2", 90, baseline="base-r4", title="MEID R1, R2"),

    # Shifts, by the count in R1's low byte.
    Case("ashd", "MOVD R2, R0\nASHD R1, R0", 40, baseline="base-r2", title="ASHD R1, R0"),
    Case("lshd", "MOVD R2, R0\nLSHD R1, R0", 40, baseline="base-r2", title="LSHD R1, R0"),
    Case("rotd", "MOVD R2, R0\nROTD R1, R0", 40, baseline="base-r2", title="ROTD R1, R0"),
    Case("ashb", "MOVD R2, R0\nASHB R1, R0", 30, baseline="base-r2", title="ASHB R1, R0"),

    # Bit searching.
    Case("base-q0", "MOVQD 0, R0", 3, title="MOVQD 0, R0 (baseline)"),
    Case("ffsd", "MOVQD 0, R0\nFFSD R1, R0", 40, baseline="base-q0", title="FFSD R1, R0"),

    # Strings: R3 bytes or double words from buf1 to buf2.
    Case("base-str", "MOVD R3, R0\nADDR buf1, R1\nADDR buf2, R2", 12, title="string set-up (baseline)"),
    Case("movsb", "MOVD R3, R0\nADDR buf1, R1\nADDR buf2, R2\nMOVSB", 120, baseline="base-str",
         title="MOVSB, R3 bytes"),
    Case("movsb-long", "MOVD R3, R0\nADDR buf1, R1\nADDR buf2, R2\nMOVSB", 1500, baseline="base-str",
         title="MOVSB, R3 bytes"),
    Case("movsd", "MOVD R3, R0\nADDR buf1, R1\nADDR buf2, R2\nMOVSD", 200, baseline="base-str",
         title="MOVSD, R3 double words"),
    Case("movmd4", "MOVMD buf1, buf2, 1", 40, title="MOVMD of 4 bytes"),
    Case("movmd8", "MOVMD buf1, buf2, 2", 50, title="MOVMD of 8 bytes"),
    Case("movmd16", "MOVMD buf1, buf2, 4", 70, title="MOVMD of 16 bytes"),

    # The NS32081, single precision. F2 holds the destination's starting value.
    Case("base-f", "MOVF F2, F0", 27, fpu=FPU_SINGLE, title="MOVF F2, F0 (baseline)"),
    Case("empty-f", "", 0, baseline=None, fpu=FPU_SINGLE, title="the loop alone, FPU loaded"),
    Case("addf", "MOVF F2, F0\nADDF F1, F0", 100, baseline="base-f", fpu=FPU_SINGLE, title="ADDF F1, F0"),
    Case("subf", "MOVF F2, F0\nSUBF F1, F0", 100, baseline="base-f", fpu=FPU_SINGLE, title="SUBF F1, F0"),
    Case("mulf", "MOVF F2, F0\nMULF F1, F0", 75, baseline="base-f", fpu=FPU_SINGLE, title="MULF F1, F0"),
    Case("divf", "MOVF F2, F0\nDIVF F1, F0", 115, baseline="base-f", fpu=FPU_SINGLE, title="DIVF F1, F0"),
    Case("cmpf", "CMPF F1, F2", 50, baseline="empty-f", fpu=FPU_SINGLE, title="CMPF F1, F2"),
    Case("movf", "MOVF F1, F0", 27, baseline="empty-f", fpu=FPU_SINGLE, title="MOVF F1, F0"),
    Case("negf", "NEGF F1, F0", 24, baseline="empty-f", fpu=FPU_SINGLE, title="NEGF F1, F0"),
    Case("absf", "ABSF F1, F0", 24, baseline="empty-f", fpu=FPU_SINGLE, title="ABSF F1, F0"),
    Case("movdf", "MOVDF R1, F0", 60, baseline="empty-f", fpu=FPU_SINGLE, title="MOVDF R1, F0"),
    Case("truncfd", "TRUNCFD F1, R0", 60, baseline="empty-f", fpu=FPU_SINGLE, title="TRUNCFD F1, R0"),
    Case("roundfd", "ROUNDFD F1, R0", 60, baseline="empty-f", fpu=FPU_SINGLE, title="ROUNDFD F1, R0"),
    Case("floorfd", "FLOORFD F1, R0", 60, baseline="empty-f", fpu=FPU_SINGLE, title="FLOORFD F1, R0"),
    Case("movfl", "MOVFL F1, F2", 30, baseline="empty-f", fpu=FPU_SINGLE, title="MOVFL F1, F2"),

    # The NS32081, double precision: pairs F0/F1, F2/F3 and F4/F5. F2/F3 holds the
    # destination's starting value, F4/F5 the source.
    Case("base-l", "MOVL F2, F0", 30, fpu=FPU_LONG, title="MOVL F2, F0 (baseline)"),
    Case("addl", "MOVL F2, F0\nADDL F4, F0", 110, baseline="base-l", fpu=FPU_LONG, title="ADDL F4, F0"),
    Case("mull", "MOVL F2, F0\nMULL F4, F0", 95, baseline="base-l", fpu=FPU_LONG, title="MULL F4, F0"),
    Case("divl", "MOVL F2, F0\nDIVL F4, F0", 150, baseline="base-l", fpu=FPU_LONG, title="DIVL F4, F0"),
)}


def _float_values(values) -> tuple[int, ...]:
    return tuple(sorted({f32(v) for v in values}))


ADD_ALIGN = _float_values([0.0] + [2.0 ** -k for k in range(0, 31)])
ADD_CANCEL = _float_values([-(1.0 - 2.0 ** -k) for k in range(1, 25)] + [-1.0])
MANTISSA = _float_values([2.0 - 2.0 ** -k for k in range(0, 24)])
MAGNITUDE = _float_values([2.0 ** k for k in range(0, 31)])


def _long_sweep(case: str, values, note: str) -> tuple[Measure, ...]:
    """Long operands span two words, so they are measured one by one, not bisected."""
    one = f64(1.0)
    items = []
    for v in values:
        low, high = f64(v)
        items.append(Measure(case, f_words={2: one[0], 3: one[1], 4: low, 5: high},
                             note=f"F4/F5 = {v!r}" + (f"; {note}" if note else "")))
    return tuple(items)


GROUPS: tuple[Group, ...] = (
    Group("method", "Checks of the method", (
        Measure("empty"),
        Measure("nop"),
        Measure("movd-rr", {1: 5}),
        Measure("addd-rr", {1: 5}),
        Measure("movqd"),
        Measure("movd-imm"),
        Measure("movd-abs"),
        Measure("movd-abs-odd"),
        Measure("movd-rel", {3: "buf1"}),
        Measure("movd-rel-odd", {3: "buf1"}),
    )),
    Group("multiply", "MULi: by the bit length of each operand", (
        Measure("base-r2", {1: 0x12345, 2: 0x12345}),
        Sweep("muld", 1, BIT_LENGTHS, {2: 0x12345}, bisect=True, note="multiplier (source) R1"),
        Sweep("muld", 2, BIT_LENGTHS, {1: 0x12345}, bisect=True, note="multiplicand (destination) R2"),
        Sweep("muld", 1, SINGLE_BITS, {2: 0x12345}, note="multiplier a single bit"),
        Sweep("mulw", 1, tuple(ones(n) for n in range(17)), {2: 0x1234}, bisect=True),
        Sweep("mulb", 1, tuple(ones(n) for n in range(9)), {2: 0x12}, bisect=True),
    )),
    Group("divide", "QUOi, DIVi, REMi, MODi: by dividend and divisor", (
        Sweep("quod", 2, BIT_LENGTHS, {1: 3}, bisect=True, note="dividend R2, divisor 3"),
        Sweep("quod", 1, BIT_LENGTHS[1:], {2: 0x7FFFFFFF}, bisect=True, note="divisor R1, dividend H'7FFFFFFF"),
        Sweep("quow", 2, tuple(ones(n) for n in range(17)), {1: 3}, bisect=True),
        Measure("divd", {1: 3, 2: 100}),
        Measure("divd", {1: 3, 2: -100 & 0xFFFFFFFF}, note="negative dividend"),
        Measure("divd", {1: -3 & 0xFFFFFFFF, 2: 100}, note="negative divisor"),
        Measure("divd", {1: -3 & 0xFFFFFFFF, 2: -100 & 0xFFFFFFFF}, note="both negative"),
        Measure("divd", {1: 3, 2: 99}, note="exact"),
        Measure("remd", {1: 3, 2: 100}),
        Measure("remd", {1: 3, 2: -100 & 0xFFFFFFFF}, note="negative dividend"),
        Measure("modd", {1: 3, 2: 100}),
        Measure("modd", {1: 3, 2: -100 & 0xFFFFFFFF}, note="negative dividend"),
    )),
    Group("extended", "DEID and MEID", (
        Measure("base-r45"),
        Measure("base-r4"),
        Sweep("deid", 4, BIT_LENGTHS, {1: 3, 5: 0}, bisect=True, note="low dividend R4, high 0, divisor 3"),
        Sweep("deid", 5, tuple(ones(n) for n in range(31)), {1: 0x7FFFFFFF, 4: 0x12345678}, bisect=True,
              note="high dividend R5, divisor H'7FFFFFFF"),
        Sweep("meid", 1, BIT_LENGTHS, {4: 0x12345}, bisect=True, note="multiplier R1"),
    )),
    Group("shift", "ASHi, LSHi, ROTi: by count", (
        Sweep("ashd", 1, COUNTS + NEGATIVE_COUNTS, {2: 0x12345678}),
        Sweep("lshd", 1, COUNTS + NEGATIVE_COUNTS, {2: 0x12345678}),
        Sweep("rotd", 1, COUNTS + NEGATIVE_COUNTS, {2: 0x12345678}),
        Sweep("ashb", 1, tuple(range(9)) + tuple(sorted((-n) & 0xFFFFFFFF for n in range(1, 9))), {2: 0x5A}),
    )),
    Group("ffs", "FFSD: by the position of the first set bit", (
        Measure("base-q0"),
        Sweep("ffsd", 1, (0,) + SINGLE_BITS),
    )),
    Group("string", "MOVSi and MOVMi: by length", (
        Measure("base-str", {3: 0}),
        Sweep("movsb", 3, tuple(range(17)), note="count R3"),
        Sweep("movsb-long", 3, (16, 32, 64, 128, 255), note="count R3"),
        Sweep("movsd", 3, tuple(range(17)) + (32, 64), note="count R3"),
        Measure("movmd4"),
        Measure("movmd8"),
        Measure("movmd16"),
    )),
    Group("float", "NS32081 single precision: by operand values", (
        Measure("empty-f"),
        Measure("base-f", f_words={1: f32(1.0), 2: f32(1.0)}),
        Sweep("addf", F + 1, ADD_ALIGN, f_words={2: f32(1.0)},
              note="F1 = 0 or 2^-k: alignment shift k, F2 = 1.0"),
        Sweep("addf", F + 1, ADD_CANCEL, f_words={2: f32(1.0)},
              note="F1 = -(1 - 2^-k): cancellation, normalising by k"),
        Sweep("subf", F + 1, ADD_ALIGN, f_words={2: f32(1.0)}, note="F1 = 0 or 2^-k"),
        Sweep("mulf", F + 1, MANTISSA, f_words={2: f32(1.5)}, bisect=True,
              note="F1 = 2 - 2^-k: k mantissa bits set; F2 = 1.5"),
        Sweep("mulf", F + 2, MANTISSA, f_words={1: f32(1.5)}, bisect=True,
              note="F2 = 2 - 2^-k; F1 = 1.5"),
        Measure("mulf", f_words={1: 0, 2: f32(1.5)}, note="F1 = 0"),
        Sweep("divf", F + 1, MANTISSA, f_words={2: f32(1.5)}, bisect=True, note="divisor F1 = 2 - 2^-k"),
        Sweep("divf", F + 2, MANTISSA, f_words={1: f32(1.5)}, bisect=True, note="dividend F2 = 2 - 2^-k"),
        Measure("divf", f_words={1: f32(1.5), 2: 0}, note="dividend 0"),
        Measure("cmpf", f_words={1: f32(1.0), 2: f32(1.0)}, note="equal"),
        Measure("cmpf", f_words={1: f32(2.0), 2: f32(1.0)}, note="greater"),
        Measure("cmpf", f_words={1: f32(-2.0), 2: f32(1.0)}, note="less, signs differ"),
        Measure("cmpf", f_words={1: 0, 2: 0}, note="zeros"),
        Measure("movf", f_words={1: f32(1.5)}),
        Measure("movf", f_words={1: 0}, note="zero"),
        Measure("negf", f_words={1: f32(1.5)}),
        Measure("absf", f_words={1: f32(-1.5)}),
        Measure("movfl", f_words={1: f32(1.5)}),
        Sweep("movdf", 1, BIT_LENGTHS, bisect=True, note="integer R1"),
        Sweep("truncfd", F + 1, MAGNITUDE, note="F1 = 2^k"),
        Sweep("roundfd", F + 1, MAGNITUDE, note="F1 = 2^k"),
        Measure("floorfd", f_words={1: f32(-2.5)}),
        Measure("floorfd", f_words={1: f32(2.5)}),
    )),
    Group("long", "NS32081 double precision: by operand values", (
        Measure("base-l", f_words=dict(zip((2, 3, 4, 5), f64(1.0) + f64(1.0)))),
        *_long_sweep("addl", [0.0] + [2.0 ** -k for k in (0, 1, 2, 4, 8, 16, 23, 24, 31, 32, 40, 52, 53, 60)],
                     "alignment"),
        *_long_sweep("mull", [2.0 - 2.0 ** -k for k in (0, 1, 4, 8, 16, 23, 24, 32, 40, 48, 52)],
                     "mantissa bits"),
        *_long_sweep("divl", [2.0 - 2.0 ** -k for k in (0, 1, 4, 8, 16, 23, 24, 32, 40, 48, 52)],
                     "mantissa bits"),
    )),
)
