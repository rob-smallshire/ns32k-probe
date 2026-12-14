"""PROBE3's catalogue: the questions PROBE2 raised, addressing modes and memory operands, and
the instructions PROBE2 did not time.

As in PROBE2, each case is measured against a baseline kernel without the instruction under
test. Every PROBE3 loop starts at a known alignment (0 modulo 4 unless a case says otherwise),
which PROBE2's did not. R3 holds buf1 for memory operands unless a row says otherwise. Where a
memory operand needs a value, the case's setup stores it there before the loop.

The groups, roughly in order of importance:
- loss: is the 3% that PROBE2 saw a slow clock or stolen bus cycles?
- unroll, align, queue, branch: the prefetch queue and the cost of control flow.
- fpshift, fpdiv: the NS32081's data-dependent times, in more detail.
- divide: integer divide by sign, exactness and size.
- modes, memops, overlap: addressing modes, memory operands, and the FPU's overlap with the CPU.
- bits, bcd, blocks, fpmisc, fpexcept: instructions PROBE2 did not time.
"""
from __future__ import annotations

import random

from ns32k_probe.probe2.model import (
    FPU_LONG,
    FPU_SINGLE,
    Case,
    Group,
    Measure,
    Sweep,
    f32,
    f64,
)

F = 8                                       # F register n is register F + n
BUF1 = {3: "buf1"}

_cases: list[Case] = []


def case(name: str, body: str, cycles: int, **kwargs) -> str:
    """Add a case, aligned at 0 modulo 4 unless it says otherwise, and return its name."""
    kwargs.setdefault("align", 0)
    _cases.append(Case(name, body, cycles, **kwargs))
    return name


def lines(*parts: str) -> str:
    return "\n".join(p for p in parts if p)


def repeat(line: str, n: int) -> str:
    return "\n".join([line] * n)


def single(**words: float) -> dict[int, int]:
    """F register words for single precision: single(f1=1.5) is {1: f32(1.5)}."""
    return {int(k[1:]): f32(v) for k, v in words.items()}


def long_(**pairs: float) -> dict[int, int]:
    """F register words for long precision: long_(f2=1.5) fills F2 (low word) and F3."""
    out = {}
    for k, v in pairs.items():
        n = int(k[1:])
        out[n], out[n + 1] = f64(v)
    return out


# ---------------------------------------------------------------------------------------
# Baselines used across groups.

EMPTY = case("empty", "", 0, baseline=None, title="the loop alone (ACBD per 8 bodies)")
BASE_R2 = case("base-r2", "MOVD R2, R0", 3, title="MOVD R2, R0 (baseline)")
BASE_F = case("base-f", "MOVF F2, F0", 27, fpu=FPU_SINGLE, title="MOVF F2, F0 (baseline)")
EMPTY_F = case("empty-f", "", 0, baseline=None, fpu=FPU_SINGLE, title="the loop alone, FPU loaded")
BASE_L = case("base-l", "MOVL F2, F0", 30, fpu=FPU_LONG, title="MOVL F2, F0 (baseline)")
EMPTY_L = case("empty-l", "", 0, baseline=None, fpu=FPU_LONG, title="the loop alone, FPU loaded (long)")
BASE_Q0 = case("base-q0", "MOVQD 0, R0", 3, title="MOVQD 0, R0 (baseline)")

# ---------------------------------------------------------------------------------------
# loss: a CPU clock 3% slow would stretch every kernel alike. Cycles stolen from the bus
# (refresh, say) would stretch only kernels that keep the bus busy. Compare kernels that
# mostly execute with kernels that mostly fetch or move data.

LOSS = (
    Measure(EMPTY),
    Measure(case("loss-muld", "MULD R1, R0", 85, title="MULD R1, R0 alone (executing; bus mostly idle)"),
            {0: 3, 1: 5}),
    Measure(case("loss-mulf", "MULF F1, F0", 50, baseline=EMPTY_F, fpu=FPU_SINGLE,
                 title="MULF F1, F0 alone (F0 = F1 = 1.0)"), f_words=single(f0=1.0, f1=1.0)),
    Measure(EMPTY_F),
    Measure(case("loss-fetch", repeat("MOVD R1, R2", 22), 88,
                 title="22 x MOVD R1, R2 (fetching; bus always busy)")),
    Measure(case("loss-copy", repeat("MOVD 0(R3), 4(R3)", 4), 80,
                 title="4 x MOVD 0(R3), 4(R3) (moving data; bus always busy)"), BUF1),
    Measure(case("loss-mix", lines("MULD R1, R0", repeat("MOVD R1, R2", 11)), 130,
                 title="MULD R1, R0 then 11 x MOVD R1, R2"), {0: 3, 1: 5}),
)

# ---------------------------------------------------------------------------------------
# unroll and align: the same instructions with 1 to 16 bodies a loop, and with the loop at
# each alignment. Instructions of 1, 2, 3, 4 and 6 bytes that touch only registers.

SHORT = (
    ("nop", "NOP", 3, "NOP (1 byte)"),
    ("movd", "MOVD R1, R0", 3, "MOVD R1, R0 (2 bytes)"),
    ("addb", "ADDB 5, R0", 4, "ADDB 5, R0 (3 bytes)"),
    ("addw", "ADDW H'1234, R0", 5, "ADDW H'1234, R0 (4 bytes)"),
    ("addd", "ADDD H'12345678, R0", 7, "ADDD H'12345678, R0 (6 bytes)"),
)

_unroll_items = []
for u in (1, 2, 4, 8, 16):
    base = case(f"empty-u{u}", "", 0, baseline=None, unroll=u, title=f"the loop alone, {u} bodies a loop")
    _unroll_items.append(Measure(base))
    for key, body, cycles, title in SHORT:
        _unroll_items.append(Measure(case(f"{key}-u{u}", body, cycles, baseline=base, unroll=u,
                                          title=f"{title}, {u} a loop")))
UNROLLS = tuple(_unroll_items)

_align_items = []
for a in range(4):
    base = case(f"empty-a{a}", "", 0, baseline=None, align=a, title=f"the loop alone, at {a} mod 4")
    _align_items.append(Measure(base))
    for key, body, cycles, title in SHORT:
        _align_items.append(Measure(case(f"{key}-a{a}", body, cycles, baseline=base, align=a,
                                         title=f"{title}, loop at {a} mod 4")))
ALIGNS = tuple(_align_items)

# ---------------------------------------------------------------------------------------
# queue: does the queue refill while a long instruction executes? MULD takes about 87 cycles
# and leaves the bus free; the short instructions after it then run from the queue until it
# empties. Each "after" row has a matching row without the MULD.

_queue_items = [Measure(EMPTY)]
for k in range(9):
    _queue_items.append(Measure(case(f"q-muld-{k}", lines("MULD R1, R0", repeat("MOVD R2, R4", k)),
                                     87 + 3 * k, title=f"MULD R1, R0 then {k} x MOVD R2, R4"),
                                {0: 3, 1: 5}))
    if k:
        _queue_items.append(Measure(case(f"q-movd-{k}", repeat("MOVD R2, R4", k), 3 * k,
                                         title=f"{k} x MOVD R2, R4 alone")))
for k in range(5):
    _queue_items.append(Measure(case(f"q-muld6-{k}", lines("MULD R1, R0", repeat("ADDD H'12345678, R4", k)),
                                     87 + 6 * k, title=f"MULD R1, R0 then {k} x ADDD H'12345678, R4"),
                                {0: 3, 1: 5}))
    if k:
        _queue_items.append(Measure(case(f"q-addd6-{k}", repeat("ADDD H'12345678, R4", k), 6 * k,
                                         title=f"{k} x ADDD H'12345678, R4 alone")))
QUEUE = tuple(_queue_items)

# ---------------------------------------------------------------------------------------
# branch: control flow. Each branch goes to the next instruction, so that taken and not
# taken run the same code. "CMPD R0, R0" in the setup sets Z, and nothing in these loops
# changes the flags.

ZSET = "CMPD R0, R0"
_mod = "ADDR xmod, R6\nLPRW MOD, R6"
BASE_ACB = case("base-acb", "MOVQD 0, R1", 3, title="MOVQD 0, R1 (baseline)")
BASE_ACBN = case("base-acbn", "MOVQD -1, R1", 3, title="MOVQD -1, R1 (baseline)")
BRANCH = (
    Measure(EMPTY),
    Measure(case("br", "BR *+2", 8, setup=ZSET, title="BR to the next instruction (1-byte displacement)")),
    Measure(case("br-w", "BR (*+3):W", 8, title="BR to the next instruction (2-byte displacement)")),
    Measure(case("br-d", "BR (*+5):D", 8, title="BR to the next instruction (4-byte displacement)")),
    Measure(case("beq-t", "BEQ *+2", 8, setup=ZSET, title="BEQ, taken")),
    Measure(case("bne-n", "BNE *+2", 6, setup=ZSET, title="BNE, not taken")),
    Measure(case("bsr", "BSR t_ret", 25, title="BSR to RET 0 and back")),
    Measure(case("jsr-abs", "JSR @t_ret", 25, title="JSR @t_ret (absolute) to RET 0 and back")),
    Measure(case("jsr-rel", "JSR 0(R3)", 25, title="JSR 0(R3) to RET 0 and back"), {3: "t_ret"}),
    Measure(case("jump", "JUMP *+3", 10, title="JUMP to the next instruction (program memory)")),
    Measure(case("cxp", "CXP EXT(2)", 60, setup=_mod, title="CXP to RXP 0 and back, within one module")),
    Measure(case("case", "CASEB *+4[R1:B]\n.byte 5", 15, title="CASEB on a one-entry table, to the next instruction"),
            {1: 0}),
    Measure(BASE_ACB),
    Measure(case("acb-t", "MOVQD 0, R1\nACBD 1, R1, *+3", 20, baseline=BASE_ACB, title="ACBD, taken")),
    Measure(BASE_ACBN),
    Measure(case("acb-n", "MOVQD -1, R1\nACBD 1, R1, *+3", 20, baseline=BASE_ACBN, title="ACBD, not taken")),
    *(Measure(case(f"enter-{n}", f"ENTER [{regs}], 0\nEXIT [{regs}]", 20 + 8 * n,
                   title=f"ENTER then EXIT, {n} register{'' if n == 1 else 's'}"))
      for n, regs in ((0, ""), (1, "R0"), (2, "R0, R1"), (4, "R0, R1, R2, R3"),
                      (7, "R0, R1, R2, R3, R4, R5, R6"))),
    Measure(case("enter-local", "ENTER [], 16\nEXIT []", 25, title="ENTER [], 16 then EXIT []")),
    *(Measure(case(f"save-{n}", f"SAVE [{regs}]\nRESTORE [{regs}]", 10 + 8 * n,
                   title=f"SAVE then RESTORE, {n} register{'' if n == 1 else 's'}"))
      for n, regs in ((0, ""), (1, "R0"), (2, "R0, R1"), (4, "R0, R1, R2, R3"),
                      (7, "R0, R1, R2, R3, R4, R5, R6"))),
)

# ---------------------------------------------------------------------------------------
# fpshift: separating the NS32081's alignment shift from its normalisation shift. ADDF F1,
# F0 with F0 = F2 each time; the pair of values gives the shifts.

def _addf_rows(pairs, note) -> list[Measure]:
    return [Measure(ADDF, f_words=single(f1=f1, f2=f2), note=note.format(k=k)) for k, f1, f2 in pairs]


ADDF = case("addf", "MOVF F2, F0\nADDF F1, F0", 75, baseline=BASE_F, fpu=FPU_SINGLE, title="ADDF F1, F0")
ADDL = case("addl", "MOVL F2, F0\nADDL F4, F0", 80, baseline=BASE_L, fpu=FPU_LONG, title="ADDL F4, F0")
_ks = range(1, 24)
FPSHIFT = (
    Measure(BASE_F, f_words=single(f2=1.0)),
    *_addf_rows([(k, 2.0 ** -k, 1.0) for k in _ks], "1 + 2^-{k}: align {k}, no normalising"),
    *_addf_rows([(k, 2.0 ** -k, 2.0 - 2.0 ** -k) for k in _ks], "(2 - 2^-{k}) + 2^-{k}: align {k}, carry out"),
    *_addf_rows([(k, -(2.0 ** -k), 1.5) for k in _ks], "1.5 - 2^-{k}: subtract, align {k}, no normalising"),
    *_addf_rows([(k, -(2.0 ** -k), 1.0) for k in _ks], "1 - 2^-{k}: subtract, align {k}, normalise 1"),
    *_addf_rows([(k, -1.0, 1.0 + 2.0 ** -k) for k in _ks], "(1 + 2^-{k}) - 1: align 0, normalise {k}"),
    *_addf_rows([(k, -(1.0 - 2.0 ** -k), 1.0) for k in _ks], "1 - (1 - 2^-{k}): align 1, normalise {k}"),
    Measure(BASE_L, f_words=long_(f2=1.0, f4=1.0)),
    *(Measure(ADDL, f_words=long_(f2=f2, f4=f4), note=note.format(k=k))
      for k in (1, 4, 8, 16, 24, 32, 40, 48, 52)
      for f4, f2, note in ((2.0 ** -k, 2.0 - 2.0 ** -k, "(2 - 2^-{k}) + 2^-{k}: align {k}, carry out"),
                           (-(2.0 ** -k), 1.5, "1.5 - 2^-{k}: subtract, align {k}, no normalising"),
                           (-1.0, 1.0 + 2.0 ** -k, "(1 + 2^-{k}) - 1: align 0, normalise {k}"))),
)

# ---------------------------------------------------------------------------------------
# fpdiv: DIVF and DIVL in more detail: single set bits, then seeded random mantissas.

DIVF = case("divf", "MOVF F2, F0\nDIVF F1, F0", 90, baseline=BASE_F, fpu=FPU_SINGLE, title="DIVF F1, F0 (F2 / F1)")
DIVL = case("divl", "MOVL F2, F0\nDIVL F4, F0", 120, baseline=BASE_L, fpu=FPU_LONG, title="DIVL F4, F0 (F2 / F4)")
_rng = random.Random(32081)
_random_single = [(1.0 + _rng.getrandbits(23) / 2 ** 23, 1.0 + _rng.getrandbits(23) / 2 ** 23) for _ in range(48)]
_random_long = [(1.0 + _rng.getrandbits(52) / 2 ** 52, 1.0 + _rng.getrandbits(52) / 2 ** 52) for _ in range(24)]
FPDIV = (
    Measure(BASE_F, f_words=single(f2=1.0)),
    *(Measure(DIVF, f_words=single(f2=1.0 + 2.0 ** -k, f1=1.0), note=f"(1 + 2^-{k}) / 1") for k in _ks),
    *(Measure(DIVF, f_words=single(f2=1.0, f1=1.0 + 2.0 ** -k), note=f"1 / (1 + 2^-{k})") for k in _ks),
    *(Measure(DIVF, f_words=single(f2=a, f1=b), note=f"random {n}: {a!r} / {b!r}")
      for n, (a, b) in enumerate(_random_single)),
    Measure(BASE_L, f_words=long_(f2=1.0, f4=1.0)),
    *(Measure(DIVL, f_words=long_(f2=1.0 + 2.0 ** -k, f4=1.0), note=f"(1 + 2^-{k}) / 1")
      for k in (1, 8, 16, 24, 32, 40, 52)),
    *(Measure(DIVL, f_words=long_(f2=a, f4=b), note=f"random {n}: {a!r} / {b!r}")
      for n, (a, b) in enumerate(_random_long)),
)

# ---------------------------------------------------------------------------------------
# divide: every divide by the signs of its operands and whether the division is exact.
# R0 = R2 (the dividend), then OPi R1, R0.

_divide_items = [Measure(BASE_R2)]
for op in ("QUO", "REM", "DIV", "MOD"):
    for size, cycles in (("B", 60), ("W", 80), ("D", 120)):
        name = case(f"{op.lower()}{size.lower()}", f"MOVD R2, R0\n{op}{size} R1, R0", cycles,
                    baseline=BASE_R2, title=f"{op}{size} R1, R0")
        for dividend, divisor, note in ((100, 3, "100 / 3"), (-100, 3, "-100 / 3"), (100, -3, "100 / -3"),
                                        (-100, -3, "-100 / -3"), (99, 3, "99 / 3, exact"),
                                        (-99, 3, "-99 / 3, exact"), (99, -3, "99 / -3, exact"),
                                        (-99, -3, "-99 / -3, exact")):
            _divide_items.append(Measure(name, {1: divisor & 0xFFFFFFFF, 2: dividend & 0xFFFFFFFF}, note=note))
BASE_R45 = case("base-r45", "MOVD R4, R2\nMOVD R5, R3", 6, title="MOVD R4, R2; MOVD R5, R3 (baseline)")
_divide_items.append(Measure(BASE_R45))
for size, cycles in (("B", 40), ("W", 60)):
    _divide_items.append(Measure(case(f"dei{size.lower()}", f"MOVD R4, R2\nMOVD R5, R3\nDEI{size} R1, R2",
                                      cycles, baseline=BASE_R45, title=f"DEI{size} R1, R2"),
                                 {1: 7, 4: 100, 5: 0}, note="100 / 7"))
    _divide_items.append(Measure(case(f"mei{size.lower()}", f"MOVD R4, R2\nMEI{size} R1, R2", cycles,
                                      baseline="base-r4",
                                      title=f"MEI{size} R1, R2"),
                                 {1: 7, 4: 100}, note="100 x 7"))
BASE_R4 = case("base-r4", "MOVD R4, R2", 3, title="MOVD R4, R2 (baseline)")
_divide_items.append(Measure(BASE_R4))
DIVIDE = tuple(_divide_items)

# ---------------------------------------------------------------------------------------
# modes: MOVD (and MOVB, MOVW) from or to each addressing mode, aligned and not. R3 = buf1.

_sb = "ADDR buf1, R6\nLPRD SB, R6"
_fp = "ADDR buf1, R6\nLPRD FP, R6"
_sp = "ADDR buf2+128, R6\nLPRD SP, R6"
_ptr = "ADDR buf1, 0(R4)\n"                       # buf2 holds the address of buf1
MODES_TABLE = (
    # name, body, setup, registers, title
    ("m-reg", "MOVD R1, R0", "", {}, "register"),
    ("m-immb", "MOVB 5, R0", "", {}, "immediate, byte"),
    ("m-immw", "MOVW H'1234, R0", "", {}, "immediate, word"),
    ("m-immd", "MOVD H'12345678, R0", "", {}, "immediate, double word"),
    *((f"m-abs{n}", f"MOVD @buf1+{n}, R0", "", {}, f"absolute, address {n} mod 4") for n in range(4)),
    *((f"m-pc{n}", f"MOVD buf1+{n}, R0", "", {}, f"program memory, address {n} mod 4") for n in range(4)),
    *((f"m-rel{n}", f"MOVD {n}(R3), R0", "", BUF1, f"register relative, address {n} mod 4") for n in range(4)),
    ("m-rel-w", "MOVD 0:W(R3), R0", "", BUF1, "register relative, 2-byte displacement"),
    ("m-rel-d", "MOVD 0:D(R3), R0", "", BUF1, "register relative, 4-byte displacement"),
    ("m-relb0", "MOVB 0(R3), R0", "", BUF1, "register relative, byte"),
    ("m-relb1", "MOVB 1(R3), R0", "", BUF1, "register relative, byte, odd"),
    ("m-relw0", "MOVW 0(R3), R0", "", BUF1, "register relative, word"),
    ("m-relw1", "MOVW 1(R3), R0", "", BUF1, "register relative, word, odd"),
    ("m-sb0", "MOVD 0(SB), R0", _sb, {}, "static base, aligned"),
    ("m-sb1", "MOVD 1(SB), R0", _sb, {}, "static base, odd"),
    ("m-fp0", "MOVD 0(FP), R0", _fp, {}, "frame pointer, aligned"),
    ("m-fp1", "MOVD 1(FP), R0", _fp, {}, "frame pointer, odd"),
    ("m-sp0", "MOVD 0(SP), R0", _sp, {}, "stack pointer, aligned"),
    ("m-sp1", "MOVD 1(SP), R0", _sp, {}, "stack pointer, odd"),
    ("m-mfp0", "MOVD 0(0(FP)), R0", _ptr + "LPRD FP, R4", {4: "buf2"}, "memory relative from FP, aligned"),
    ("m-mfp1", "MOVD 1(0(FP)), R0", _ptr + "LPRD FP, R4", {4: "buf2"}, "memory relative from FP, odd"),
    ("m-msb0", "MOVD 0(0(SB)), R0", _ptr + "LPRD SB, R4", {4: "buf2"}, "memory relative from SB, aligned"),
    ("m-msp0", "MOVD 0(0(SP)), R0", _ptr + "LPRD SP, R4", {4: "buf2"}, "memory relative from SP, aligned"),
    ("m-ext0", "MOVD EXT(0)+0, R0", _mod, {}, "external, aligned"),
    ("m-ext1", "MOVD EXT(1)+0, R0", _mod, {}, "external, odd"),
    ("m-tos", "MOVD R1, TOS\nMOVD TOS, R0", "", {}, "R1 to TOS, then TOS to R0 (a pair)"),
    ("m-pair", "MOVD R1, R2\nMOVD R2, R0", "", {}, "R1 to R2, then R2 to R0 (a pair, to compare)"),
    ("m-pcx", "MOVD buf1[R4:B], R0", "", {4: 0}, "scaled index from program memory, [R4:B], R4 = 0"),
    ("m-xb0", "MOVD 0(R3)[R4:B], R0", "", {3: "buf1", 4: 0}, "scaled index, [R4:B], R4 = 0"),
    ("m-xb1", "MOVD 0(R3)[R4:B], R0", "", {3: "buf1", 4: 1}, "scaled index, [R4:B], R4 = 1 (odd)"),
    ("m-xw", "MOVD 0(R3)[R4:W], R0", "", {3: "buf1", 4: 1}, "scaled index, [R4:W], R4 = 1"),
    ("m-xd", "MOVD 0(R3)[R4:D], R0", "", {3: "buf1", 4: 1}, "scaled index, [R4:D], R4 = 1"),
    ("m-xq", "MOVD 0(R3)[R4:Q], R0", "", {3: "buf1", 4: 1}, "scaled index, [R4:Q], R4 = 1"),
    ("m-to-rel0", "MOVD R1, 0(R3)", "", BUF1, "to register relative, aligned"),
    ("m-to-rel1", "MOVD R1, 1(R3)", "", BUF1, "to register relative, odd"),
    ("m-to-abs", "MOVD R1, @buf2", "", {}, "to absolute, aligned"),
    ("m-to-relb", "MOVB R1, 1(R3)", "", BUF1, "byte to register relative, odd"),
    ("m-to-relw", "MOVW R1, 1(R3)", "", BUF1, "word to register relative, odd"),
    ("m-rmw0", "ADDD R1, 0(R3)", "", BUF1, "ADDD R1 to register relative (read and write), aligned"),
    ("m-rmw1", "ADDD R1, 1(R3)", "", BUF1, "ADDD R1 to register relative (read and write), odd"),
    ("m-mm0", "MOVD 0(R3), 8(R3)", "", BUF1, "memory to memory, aligned"),
    ("m-mm1", "MOVD 1(R3), 9(R3)", "", BUF1, "memory to memory, odd"),
)
MODES = (Measure(EMPTY), *(
    Measure(case(name, body, 20, setup=setup, title=f"{body.replace(chr(10), '; ')} ({title})"),
            dict(registers))
    for name, body, setup, registers, title in MODES_TABLE))

# ---------------------------------------------------------------------------------------
# memops: memory operands for integer and FP instructions, against the register forms.
# The operand is at 4(R3) (aligned) or 5(R3) (odd); long operands at 8(R3) or 9(R3).

_memop_items = [Measure(EMPTY), Measure(BASE_R2)]
INT_REGS = {1: 12345, 2: 678, 3: "buf1"}
for m, where in (("4(R3)", "aligned"), ("5(R3)", "odd")):
    store = f"MOVD R1, {m}"
    tag = where[0]
    for name, body, setup, baseline, cycles in (
        ("addd", f"ADDD {m}, R0", store, EMPTY, 15),
        ("cmpd", f"CMPD {m}, R0", store, EMPTY, 15),
        ("andd", f"ANDD {m}, R0", store, EMPTY, 15),
        ("movzbd", f"MOVZBD {m}, R0", store, EMPTY, 15),
        ("movxbd", f"MOVXBD {m}, R0", store, EMPTY, 15),
        ("muld", f"MOVD R2, R0\nMULD {m}, R0", store, BASE_R2, 95),
        ("quod", f"MOVD R2, R0\nQUOD {m}, R0", f"MOVD 3, {m}", BASE_R2, 130),
        ("ashd", f"MOVD R2, R0\nASHD {m}, R0", f"MOVB 5, {m}", BASE_R2, 30),
        ("addd-to", f"ADDD R1, {m}", store, EMPTY, 20),
    ):
        _memop_items.append(Measure(case(f"mi-{name}-{tag}", body, cycles, setup=setup, baseline=baseline,
                                         title=f"{body.splitlines()[-1]} ({where})"), INT_REGS))
    base = case(f"base-m{tag}", f"MOVD R2, {m}", 12, title=f"MOVD R2, {m} (baseline)")
    _memop_items.append(Measure(base, INT_REGS))
    _memop_items.append(Measure(case(f"mi-muld-to-{tag}", f"MOVD R2, {m}\nMULD R1, {m}", 100, baseline=base,
                                     title=f"MULD R1, {m} ({where})"), INT_REGS))
for name, body, baseline, cycles, regs in (
    ("addd", "ADDD R1, R0", EMPTY, 4, INT_REGS),
    ("muld", "MOVD R2, R0\nMULD R1, R0", BASE_R2, 90, INT_REGS),
    ("quod", "MOVD R2, R0\nQUOD R1, R0", BASE_R2, 130, {1: 3, 2: 678}),
    ("ashd", "MOVD R2, R0\nASHD R1, R0", BASE_R2, 30, {1: 5, 2: 678}),
):
    _memop_items.append(Measure(case(f"mi-{name}-r", body, cycles, baseline=baseline,
                                     title=f"{body.splitlines()[-1]} (registers)"), regs))

FP_WORDS = single(f1=1.5, f2=1.25)
FP_REGS = {1: 12345, 3: "buf1"}
_memop_items += [Measure(BASE_F, FP_REGS, FP_WORDS), Measure(EMPTY_F, FP_REGS, FP_WORDS)]
for m, where in (("4(R3)", "aligned"), ("5(R3)", "odd"), ("4(SB)", "static base"), ("@buf1+4", "absolute")):
    tag = {"aligned": "a", "odd": "o", "static base": "sb", "absolute": "abs"}[where]
    sb = _sb if "SB" in m else ""
    fstore = lines(sb, f"MOVF F1, {m}")
    if tag in ("sb", "abs"):
        ops = (("addf", f"MOVF F2, F0\nADDF {m}, F0", fstore, BASE_F, 80),
               ("mulf", f"MOVF F2, F0\nMULF {m}, F0", fstore, BASE_F, 60))
    else:
        ops = (
            ("movf-ld", f"MOVF {m}, F0", fstore, EMPTY_F, 35),
            ("movf-st", f"MOVF F1, {m}", "", EMPTY_F, 35),
            ("addf", f"MOVF F2, F0\nADDF {m}, F0", fstore, BASE_F, 80),
            ("subf", f"MOVF F2, F0\nSUBF {m}, F0", fstore, BASE_F, 80),
            ("mulf", f"MOVF F2, F0\nMULF {m}, F0", fstore, BASE_F, 60),
            ("divf", f"MOVF F2, F0\nDIVF {m}, F0", fstore, BASE_F, 95),
            ("cmpf", f"CMPF {m}, F2", fstore, EMPTY_F, 55),
            ("movdf", f"MOVDF {m}, F0", f"MOVD R1, {m}", EMPTY_F, 75),
            ("truncfd", f"TRUNCFD {m}, R0", fstore, EMPTY_F, 75),
        )
    for name, body, setup, baseline, cycles in ops:
        _memop_items.append(Measure(case(f"mf-{name}-{tag}", body, cycles, setup=setup, baseline=baseline,
                                         fpu=FPU_SINGLE, title=f"{body.splitlines()[-1]} ({where})"),
                                    FP_REGS, FP_WORDS))
    if tag in ("a", "o"):
        base = case(f"base-mf{tag}", f"MOVF F2, {m}", 35, fpu=FPU_SINGLE, title=f"MOVF F2, {m} (baseline)")
        _memop_items.append(Measure(base, FP_REGS, FP_WORDS))
        _memop_items.append(Measure(case(f"mf-addf-to-{tag}", f"MOVF F2, {m}\nADDF F1, {m}", 85, baseline=base,
                                         fpu=FPU_SINGLE, title=f"ADDF F1, {m} ({where})"), FP_REGS, FP_WORDS))
for name, body, baseline, cycles in (
    ("movf", "MOVF F1, F0", EMPTY_F, 27),
    ("addf", "MOVF F2, F0\nADDF F1, F0", BASE_F, 75),
    ("subf", "MOVF F2, F0\nSUBF F1, F0", BASE_F, 75),
    ("mulf", "MOVF F2, F0\nMULF F1, F0", BASE_F, 55),
    ("divf", "MOVF F2, F0\nDIVF F1, F0", BASE_F, 90),
    ("cmpf", "CMPF F1, F2", EMPTY_F, 50),
    ("movdf", "MOVDF R1, F0", EMPTY_F, 70),
    ("truncfd", "TRUNCFD F1, R0", EMPTY_F, 70),
):
    _memop_items.append(Measure(case(f"mf-{name}-r", body, cycles, baseline=baseline, fpu=FPU_SINGLE,
                                     title=f"{body.splitlines()[-1]} (registers)"), FP_REGS, FP_WORDS))

L_WORDS = long_(f2=1.25, f4=1.5)
_memop_items += [Measure(BASE_L, BUF1, L_WORDS), Measure(EMPTY_L, BUF1, L_WORDS)]
for m, where in (("8(R3)", "aligned"), ("9(R3)", "odd")):
    tag = where[0]
    lstore = f"MOVL F4, {m}"
    for name, body, setup, baseline, cycles in (
        ("movl-ld", f"MOVL {m}, F0", lstore, EMPTY_L, 45),
        ("movl-st", f"MOVL F4, {m}", "", EMPTY_L, 45),
        ("addl", f"MOVL F2, F0\nADDL {m}, F0", lstore, BASE_L, 90),
        ("mull", f"MOVL F2, F0\nMULL {m}, F0", lstore, BASE_L, 80),
        ("divl", f"MOVL F2, F0\nDIVL {m}, F0", lstore, BASE_L, 130),
        ("cmpl", f"CMPL {m}, F2", lstore, EMPTY_L, 60),
    ):
        _memop_items.append(Measure(case(f"ml-{name}-{tag}", body, cycles, setup=setup, baseline=baseline,
                                         fpu=FPU_LONG, title=f"{body.splitlines()[-1]} ({where})"),
                                    BUF1, L_WORDS))
for name, body, baseline, cycles in (
    ("movl", "MOVL F4, F0", EMPTY_L, 30),
    ("addl", "MOVL F2, F0\nADDL F4, F0", BASE_L, 75),
    ("mull", "MOVL F2, F0\nMULL F4, F0", BASE_L, 70),
    ("divl", "MOVL F2, F0\nDIVL F4, F0", BASE_L, 120),
    ("cmpl", "CMPL F4, F2", EMPTY_L, 50),
):
    _memop_items.append(Measure(case(f"ml-{name}-r", body, cycles, baseline=baseline, fpu=FPU_LONG,
                                     title=f"{body.splitlines()[-1]} (registers)"), BUF1, L_WORDS))
MEMOPS = tuple(_memop_items)

# ---------------------------------------------------------------------------------------
# overlap: does the CPU do anything while the FPU computes? Compare an FP instruction
# followed by integer instructions with the two measured apart.

OV_WORDS = single(f1=1.5, f2=1.25, f3=1.0, f4=1.0)
_overlap_items = [Measure(BASE_F, BUF1, OV_WORDS), Measure(EMPTY_F, BUF1, OV_WORDS)]
for k in range(5):
    _overlap_items.append(Measure(case(f"ov-mulf-{k}", lines("MOVF F2, F0", "MULF F1, F0", repeat("ADDD R1, R4", k)),
                                       55 + 4 * k, baseline=BASE_F, fpu=FPU_SINGLE,
                                       title=f"MULF F1, F0 then {k} x ADDD R1, R4"), BUF1, OV_WORDS))
    if k:
        _overlap_items.append(Measure(case(f"ov-addd-{k}", repeat("ADDD R1, R4", k), 4 * k, baseline=EMPTY_F,
                                           fpu=FPU_SINGLE, title=f"{k} x ADDD R1, R4 alone"), BUF1, OV_WORDS))
_overlap_items += [
    Measure(case("ov-mulf-mulf", "MOVF F2, F0\nMULF F1, F0\nMULF F4, F3", 110, baseline=BASE_F, fpu=FPU_SINGLE,
                 title="MULF F1, F0 then MULF F4, F3 (independent)"), BUF1, OV_WORDS),
    Measure(case("ov-mulf-mem", "MOVF F2, F0\nMULF F1, F0\nMOVD 0(R3), R4", 70, baseline=BASE_F, fpu=FPU_SINGLE,
                 title="MULF F1, F0 then MOVD 0(R3), R4"), BUF1, OV_WORDS),
    Measure(case("ov-mem", "MOVD 0(R3), R4", 15, baseline=EMPTY_F, fpu=FPU_SINGLE,
                 title="MOVD 0(R3), R4 alone"), BUF1, OV_WORDS),
]
OVERLAP = tuple(_overlap_items)

# ---------------------------------------------------------------------------------------
# bits: single bits, bit fields, bounds and indexes.

TBITM = case("tbitb-m", "TBITB R1, 0(R3)", 25, title="TBITB R1, 0(R3)")
SBITM = case("sbitb-m", "SBITB R1, 0(R3)", 25, title="SBITB R1, 0(R3)")
_bits_items = [Measure(EMPTY), Measure(BASE_Q0)]
for name, body in (("tbitd", "TBITD R1, R0"), ("sbitd", "SBITD R1, R0"), ("cbitd", "CBITD R1, R0"),
                   ("ibitd", "IBITD R1, R0")):
    c = case(name, body, 15, title=body)
    _bits_items += [Measure(c, {1: n}, note=f"bit {n}") for n in (0, 5, 31)]
for c in (TBITM, SBITM):
    _bits_items += [Measure(c, {1: n & 0xFFFFFFFF, 3: "buf1+128"}, note=f"bit offset {n}")
                    for n in (0, 7, 8, 100, 1000, -8)]
_bits_items.append(Measure(case("sbitib-m", "SBITIB R1, 0(R3)", 25, title="SBITIB R1, 0(R3) (interlocked)"),
                           {1: 3, 3: "buf1"}))
for length in (1, 8, 16, 32):
    ext = case(f"extd-{length}", f"EXTD R1, R2, R0, {length}", 30, title=f"EXTD R1, R2, R0, {length}")
    extm = case(f"extd-m-{length}", f"EXTD R1, 0(R3), R0, {length}", 35, title=f"EXTD R1, 0(R3), R0, {length}")
    ins = case(f"insd-{length}", f"INSD R1, R2, R0, {length}", 30, title=f"INSD R1, R2, R0, {length}")
    offsets = (0,) if length == 32 else (0, 7)
    _bits_items += [Measure(ext, {1: o, 2: 0x5A5A5A5A}, note=f"offset {o}") for o in offsets]
    _bits_items += [Measure(extm, {1: o, 3: "buf1"}, note=f"offset {o}") for o in (0, 7, 100)]
    _bits_items += [Measure(ins, {1: o, 2: 0x5A5A5A5A}, note=f"offset {o}") for o in offsets]
    for offset in (0, 7):
        if offset + length <= 32:
            _bits_items.append(Measure(case(f"extsd-{offset}-{length}", f"EXTSD R2, R0, {offset}, {length}", 30,
                                            title=f"EXTSD R2, R0, {offset}, {length}"), {2: 0x5A5A5A5A}))
            _bits_items.append(Measure(case(f"inssd-{offset}-{length}", f"INSSD R2, R0, {offset}, {length}", 30,
                                            title=f"INSSD R2, R0, {offset}, {length}"), {2: 0x5A5A5A5A}))
_checkd = case("checkd", "CHECKD R0, 0(R3), R1", 30, setup="MOVD 100, 0(R3)\nMOVQD 0, 4(R3)",
              title="CHECKD R0, 0(R3), R1 (bounds 100 then 0 in memory)")
_bits_items += [Measure(_checkd, {1: v & 0xFFFFFFFF, 3: "buf1"}, note=f"R1 = {v}") for v in (50, 200, -1)]
_bits_items.append(Measure(case("indexd", "MOVQD 0, R0\nINDEXD R0, R1, R2", 50, baseline=BASE_Q0,
                                title="INDEXD R0, R1, R2"), {1: 10, 2: 3}))
for name, positions in (("ffsb", range(8)), ("ffsw", (0, 4, 8, 12, 15))):
    c = case(name, f"MOVQD 0, R0\n{name.upper()} R1, R0", 40, baseline=BASE_Q0, title=f"{name.upper()} R1, R0")
    _bits_items.append(Sweep(c, 1, (0,) + tuple(1 << p for p in positions)))
BITS = tuple(_bits_items)

# ---------------------------------------------------------------------------------------
# bcd: packed decimal. BICPSRB 1 clears C, which ADDP and SUBP add or subtract.

BASE_BCD = case("base-bcd", "BICPSRB 1\nMOVD R2, R0", 6, title="BICPSRB 1; MOVD R2, R0 (baseline)")
_bcd_items = [Measure(BASE_BCD)]
for op, size, pairs in (
    ("ADDP", "D", ((0, 0), (0x11111111, 0x22222222), (1, 0x99999999), (0x99999999, 0x99999999))),
    ("ADDP", "B", ((1, 0x22), (1, 0x99))),
    ("SUBP", "D", ((0, 0x22222222), (1, 0), (0x11111111, 0x99999999))),
):
    c = case(f"{op.lower()}{size.lower()}", f"BICPSRB 1\nMOVD R2, R0\n{op}{size} R1, R0", 40,
             baseline=BASE_BCD, title=f"{op}{size} R1, R0")
    _bcd_items += [Measure(c, {1: a, 2: b}, note=f"H'{b:X} and H'{a:X}") for a, b in pairs]
BCD = tuple(_bcd_items)

# ---------------------------------------------------------------------------------------
# blocks: MOVM and CMPM by length, and the string instructions PROBE2 did not time.
# Count in R5.

_blocks_items = [Measure(EMPTY)]
for size, counts in (("B", (1, 2, 3, 4, 8, 16)), ("W", (1, 2, 4, 8)), ("D", (1, 2, 3, 4, 6, 8, 12, 16))):
    for n in counts:
        _blocks_items.append(Measure(case(f"movm{size.lower()}-{n}", f"MOVM{size} buf1, buf2, {n}", 20 + 8 * n,
                                          title=f"MOVM{size} buf1, buf2, {n}")))
for size, counts in (("B", (4, 16)), ("D", (1, 4, 16))):
    for n in counts:
        _blocks_items.append(Measure(case(f"cmpm{size.lower()}-{n}", f"CMPM{size} buf1, buf2, {n}", 20 + 12 * n,
                                          title=f"CMPM{size} buf1, buf2, {n} (equal)")))
SET2 = "MOVD R5, R0\nADDR buf1, R1\nADDR buf2, R2"
SET1 = "MOVD R5, R0\nADDR buf1, R1"
SETB = "MOVD R5, R0\nADDR buf1+192, R1\nADDR buf2+192, R2"
SETT = SET2 + "\nADDR buf1, R3"
BASE_S2 = case("base-s2", SET2, 12, title="string set-up, two strings (baseline)")
BASE_S1 = case("base-s1", SET1, 8, title="string set-up, one string (baseline)")
BASE_SB = case("base-sb", SETB, 12, title="string set-up, backward (baseline)")
BASE_ST = case("base-st", SETT, 15, title="string set-up, translated (baseline)")
_blocks_items += [Measure(BASE_S2, {5: 0}), Measure(BASE_S1, {5: 0}), Measure(BASE_SB, {5: 0}),
                  Measure(BASE_ST, {5: 0})]
COUNTS = (0, 1, 2, 4, 8, 16, 32, 64)
for name, setup, base, body, cycles, counts, regs in (
    ("cmpsb", SET2, BASE_S2, "CMPSB", 25, COUNTS + (128,), {}),
    ("cmpsd", SET2, BASE_S2, "CMPSD", 35, (0, 1, 4, 16, 32), {}),
    ("skpsb", SET1, BASE_S1, "SKPSB", 20, COUNTS + (128,), {}),
    ("skpsb-u-miss", SET1, BASE_S1, "SKPSB U", 20, (1, 4, 16, 64), {4: 1}),
    ("movst", SETT, BASE_ST, "MOVST", 30, (0, 1, 4, 16, 64), {}),
    ("movsb-back", SETB, BASE_SB, "MOVSB B", 25, (1, 4, 16, 64), {}),
    ("movsw", SET2, BASE_S2, "MOVSW", 25, (0, 1, 4, 16, 64), {}),
):
    c = case(name, lines(setup, body), cycles * min(max(counts), 16), baseline=base,
             title=f"{body}, R5 elements")
    _blocks_items.append(Sweep(c, 5, counts, regs, note="count R5"))
_blocks_items.append(Measure(case("skpsb-u-hit", lines(SET1, "SKPSB U"), 30, baseline=BASE_S1,
                                  title="SKPSB U, stopping at the first element"), {4: 0, 5: 64},
                             note="count 64, R4 = 0 matches at once"))
BLOCKS = tuple(_blocks_items)

# ---------------------------------------------------------------------------------------
# fpmisc: the remaining FP moves, conversions and comparisons.

_fpmisc_items = [Measure(EMPTY_F), Measure(EMPTY_L)]
for size in ("B", "W"):
    c = case(f"mov{size.lower()}f", f"MOV{size}F R1, F0", 60, baseline=EMPTY_F, fpu=FPU_SINGLE,
             title=f"MOV{size}F R1, F0")
    _fpmisc_items += [Measure(c, {1: v & 0xFFFFFFFF}, note=f"R1 = {v}") for v in (0, 5, -1, 100)]
_fpmisc_items.append(Measure(case("movlf", "MOVLF F2, F0", 30, baseline=EMPTY_L, fpu=FPU_LONG,
                                  title="MOVLF F2, F0"), f_words=long_(f2=1.5)))
for op in ("TRUNC", "ROUND"):
    c = case(f"{op.lower()}ld", f"{op}LD F2, R0", 70, baseline=EMPTY_L, fpu=FPU_LONG, title=f"{op}LD F2, R0")
    _fpmisc_items += [Measure(c, f_words=long_(f2=2.0 ** k), note=f"2^{k}") for k in (0, 8, 16, 24, 30)]
c = case("floorld", "FLOORLD F2, R0", 80, baseline=EMPTY_L, fpu=FPU_LONG, title="FLOORLD F2, R0")
_fpmisc_items += [Measure(c, f_words=long_(f2=v), note=f"{v}") for v in (2.5, -2.5)]
c = case("floorfd", "FLOORFD F1, R0", 80, baseline=EMPTY_F, fpu=FPU_SINGLE, title="FLOORFD F1, R0")
_fpmisc_items += [Measure(c, f_words=single(f1=v), note=f"{v}") for v in (2.5, -2.5, 3.0, -3.0)]
c = case("cmpl", "CMPL F2, F4", 50, baseline=EMPTY_L, fpu=FPU_LONG, title="CMPL F2, F4")
_fpmisc_items += [Measure(c, f_words=long_(f2=a, f4=b), note=note)
                  for a, b, note in ((1.0, 1.0, "equal"), (2.0, 1.0, "greater"), (-2.0, 1.0, "signs differ"),
                                     (0.0, 0.0, "zeros"))]
for op in ("NEGL", "ABSL", "MOVL"):
    _fpmisc_items.append(Measure(case(op.lower(), f"{op} F2, F0", 30, baseline=EMPTY_L, fpu=FPU_LONG,
                                      title=f"{op} F2, F0"), f_words=long_(f2=-1.5)))
_fpmisc_items.append(Measure(case("lfsr", "LFSR R1", 20, baseline=EMPTY_F, fpu=FPU_SINGLE, title="LFSR R1"),
                             {1: 0}))
_fpmisc_items.append(Measure(case("sfsr", "SFSR R0", 15, baseline=EMPTY_F, fpu=FPU_SINGLE, title="SFSR R0")))
FPMISC = tuple(_fpmisc_items)

# ---------------------------------------------------------------------------------------
# fpexcept: underflow with its trap disabled, and the four rounding modes (FSR bits 7 and 8:
# nearest, toward zero, toward plus infinity, toward minus infinity). The setup loads the FSR
# from R6.

MULF = case("mulf", "MOVF F2, F0\nMULF F1, F0", 55, baseline=BASE_F, fpu=FPU_SINGLE, title="MULF F1, F0")
_rm = ("nearest", "toward zero", "toward +infinity", "toward -infinity")
ADDF_RM = case("addf-rm", "MOVF F2, F0\nADDF F1, F0", 75, baseline="base-f-rm", fpu=FPU_SINGLE, setup="LFSR R6",
               title="ADDF F1, F0 (F2 = 1, F1 = 1.5 x 2^-30: inexact)")
DIVF_RM = case("divf-rm", "MOVF F2, F0\nDIVF F1, F0", 90, baseline="base-f-rm", fpu=FPU_SINGLE, setup="LFSR R6",
               title="DIVF F1, F0 (1 / 3)")
BASE_F_RM = case("base-f-rm", "MOVF F2, F0", 27, fpu=FPU_SINGLE, setup="LFSR R6",
                 title="MOVF F2, F0 with the FSR from R6 (baseline)")
FPEXCEPT = (
    Measure(BASE_F, f_words=single(f2=1.0)),
    Measure(MULF, f_words=single(f1=2.0 ** -100, f2=2.0 ** -100), note="2^-100 x 2^-100: underflow, no trap"),
    Measure(MULF, f_words=single(f1=2.0 ** -60, f2=2.0 ** -60), note="2^-60 x 2^-60: no underflow"),
    Measure(BASE_F_RM, {6: 0}, single(f2=1.0)),
    *(Measure(ADDF_RM, {6: rm << 7}, single(f1=1.5 * 2.0 ** -30, f2=1.0), note=_rm[rm]) for rm in range(4)),
    *(Measure(DIVF_RM, {6: rm << 7}, single(f1=3.0, f2=1.0), note=_rm[rm]) for rm in range(4)),
)

# ---------------------------------------------------------------------------------------

CASES = {c.name: c for c in _cases}

GROUPS = (
    Group("loss", "Executing against fetching: is the 3% a slow clock or stolen cycles?", LOSS),
    Group("unroll", "Register instructions of 1 to 6 bytes, 1 to 16 a loop", UNROLLS),
    Group("align", "The same, with the loop at each alignment", ALIGNS),
    Group("queue", "Does the queue refill during a long instruction?", QUEUE),
    Group("branch", "Branches, calls and procedure entry", BRANCH),
    Group("fpshift", "NS32081 add: alignment and normalisation apart", FPSHIFT),
    Group("fpdiv", "NS32081 divide: set bits and random mantissas", FPDIV),
    Group("divide", "Integer divide by sign, exactness and size", DIVIDE),
    Group("modes", "Addressing modes, aligned and not", MODES),
    Group("memops", "Memory operands against register operands", MEMOPS),
    Group("overlap", "Does the CPU overlap the FPU?", OVERLAP),
    Group("bits", "Bits, bit fields, CHECK, INDEX and FFS", BITS),
    Group("bcd", "Packed decimal", BCD),
    Group("blocks", "MOVM, CMPM and string instructions", BLOCKS),
    Group("fpmisc", "Other FP moves, conversions and comparisons", FPMISC),
    Group("fpexcept", "Underflow and rounding modes", FPEXCEPT),
)
