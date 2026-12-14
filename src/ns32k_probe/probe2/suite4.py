"""PROBE4's catalogue: checks of National's published errata, and PROBE3's rows done properly.

Errata (checks, not timings: each runs once, and the program records what it left):
- errata-fpu: the NS32081 Rev D errata (UI85 [pdf 8], items 1 and 3), and two clarifications
  of how the FSR's TT field behaves (UI85 [pdf 9], items 3 and 4).
- errata-cpu: the NS32016 Rev N errata that are safe to run (UI85 [pdf 3], items 5 and 6). The
  board's CPU is Rev K, earlier than N, so it may well share them. Items 2 and 3 (FLOOR, ROUND
  and TRUNC to a byte or word from an immediate; CMPF or CMPL on a reserved operand) are left
  out: they lock up the CPU and FPU, which needs a reset.

Timings, correcting PROBE3 (see results/2026-12-11-cruxinc/20261214-cruxinc-probe3-findings.md):
- modes: PC-relative operands with 1-, 2- and 4-byte displacements, against register-relative
  and absolute ones of the same lengths. PROBE3's PC-relative rows all had 4-byte displacements.
- blocks: MOVM and CMPM with legal lengths only (at most 16 bytes), and CMPM with a difference.
- strings: CMPS over buffers made equal first. In PROBE3 they were equal for only 16 bytes.

A check's expectation is `documented`: what the ISR and datasheets say. `erratum` is what the
erratum says happens instead, where it is definite enough to compare.
"""
from __future__ import annotations

from ns32k_probe.probe2.model import (
    FPU_LONG,
    FPU_SINGLE,
    Case,
    Check,
    Group,
    Measure,
    Outcome,
    Sweep,
    f32,
)
from ns32k_probe.probe2.suite3 import lines, long_, single

FSR_UEN, FSR_UF, FSR_IEN, FSR_IF = 0x08, 0x10, 0x20, 0x40
TT = 0x07
TT_UNDERFLOW, TT_INEXACT = 1, 6
FPU_ERRATA = "UI85 [pdf 8], NS32081 Rev D"
CPU_ERRATA = "UI85 [pdf 3], NS32016 Rev N"
CLARIFY = "UI85 [pdf 9], NS32081 documentation clarification"

_cases: list[Case] = []


def case(name: str, body: str, cycles: int, **kwargs) -> str:
    """Add a case, aligned at 0 modulo 4 unless it says otherwise, and return its name."""
    kwargs.setdefault("align", 0)
    _cases.append(Case(name, body, cycles, **kwargs))
    return name


def check(name: str, body: str, title: str, fpu: int = 0, setup: str = "") -> str:
    return case(name, body, 0, baseline=None, check=True, fpu=fpu, setup=setup, title=title)


def u32(value: int) -> int:
    return value & 0xFFFFFFFF


# ---------------------------------------------------------------------------------------
# errata-fpu

_fpu: list[Check] = []

# Item 1: MOVLF of zero sets UF, and traps if UEN is set.
MOVLF = check("e-movlf", "MOVLF F2, F0", "MOVLF F2, F0", FPU_LONG)
MOVLF_UEN = check("e-movlf-uen", "LFSR H'8\nMOVLF F2, F0", "MOVLF F2, F0 with UEN set", FPU_LONG)
_uf = Outcome(fsr=FSR_UF, fsr_mask=FSR_UF)
_movlf_item1 = f"{FPU_ERRATA}, item 1: MOVLF of zero sets UF, and traps if UEN is set"
_fpu += [
    Check(MOVLF, Outcome(fsr=0, fsr_mask=TT | FSR_UF | FSR_IF, f0=0), _uf, f_words=long_(f2=0.0),
          note="0.0", source=_movlf_item1),
    Check(MOVLF, Outcome(fsr=0, fsr_mask=TT | FSR_UF | FSR_IF, f0=0x80000000), _uf, f_words=long_(f2=-0.0),
          note="-0.0", source=_movlf_item1),
    Check(MOVLF, Outcome(fsr=0, fsr_mask=TT | FSR_UF | FSR_IF, f0=f32(1.5)), f_words=long_(f2=1.5),
          note="1.5, a control"),
    Check(MOVLF, Outcome(fsr=TT_UNDERFLOW | FSR_UF, fsr_mask=TT | FSR_UF, f0=0), f_words=long_(f2=2.0 ** -140),
          note="2^-140: a real underflow, a control"),
    Check(MOVLF_UEN, Outcome(fsr=0, fsr_mask=TT | FSR_UF), Outcome(trap="FPU"), f_words=long_(f2=0.0),
          note="0.0", source=_movlf_item1),
    Check(MOVLF_UEN, Outcome(trap="FPU", fsr=TT_UNDERFLOW, fsr_mask=TT), f_words=long_(f2=2.0 ** -140),
          note="2^-140: a real underflow, a control"),
]

# Item 3: ROUND, TRUNC and FLOOR of some odd whole values (1.0, 3.0) and of every negative whole
# value set the inexact flag.
_item3 = f"{FPU_ERRATA}, item 3: some odd whole values and all negative ones set IF"
_inexact = Outcome(fsr=FSR_IF, fsr_mask=FSR_IF)
VALUES = (0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 7.0, 100.0, 101.0, -1.0, -2.0, -3.0, -100.0, 2.5, -2.5)
for op in ("TRUNC", "ROUND", "FLOOR"):
    for size, fpu, reg, words in (("F", FPU_SINGLE, "F1", lambda v: single(f1=v)),
                                  ("L", FPU_LONG, "F2", lambda v: long_(f2=v))):
        c = check(f"e-{op.lower()}{size.lower()}d", f"{op}{size}D {reg}, R0", f"{op}{size}D {reg}, R0", fpu)
        for v in VALUES:
            if v == int(v):
                documented = Outcome(fsr=0, fsr_mask=TT | FSR_IF, r0=u32(int(v)))
                predicted = v < 0 or int(v) % 2 == 1
                _fpu.append(Check(c, documented, _inexact if predicted else None, f_words=words(v),
                                  note=f"{v:g}", source=_item3 if predicted else ""))
            else:
                result = {"TRUNC": int(v), "FLOOR": int(v // 1), "ROUND": None}[op]
                documented = Outcome(fsr=TT_INEXACT | FSR_IF, fsr_mask=TT | FSR_IF,
                                     r0=None if result is None else u32(result))
                _fpu.append(Check(c, documented, f_words=words(v), note=f"{v:g}, inexact: a control"))

TRUNC_IEN = check("e-truncfd-ien", "LFSR H'20\nTRUNCFD F1, R0", "TRUNCFD F1, R0 with IEN set", FPU_SINGLE)
_fpu += [
    Check(TRUNC_IEN, Outcome(fsr=0, fsr_mask=TT, r0=u32(-3)), Outcome(trap="FPU"), f_words=single(f1=-3.0),
          note="-3.0", source=_item3 + "; with IEN set, so it would trap"),
    Check(TRUNC_IEN, Outcome(fsr=0, fsr_mask=TT, r0=3), Outcome(trap="FPU"), f_words=single(f1=3.0),
          note="3.0", source=_item3 + "; with IEN set, so it would trap"),
    Check(TRUNC_IEN, Outcome(fsr=0, fsr_mask=TT, r0=2), f_words=single(f1=2.0), note="2.0, a control"),
    Check(TRUNC_IEN, Outcome(trap="FPU", fsr=TT_INEXACT, fsr_mask=TT), f_words=single(f1=2.5),
          note="2.5: really inexact, a control"),
]

# Clarifications 3 and 4: TT is set whether or not the trap is enabled; every FP instruction
# except LFSR and SFSR reloads it (with zero if there was no error); LFSR loads it as given.
ADDF = check("e-addf", "ADDF F1, F0", "ADDF F1, F0", FPU_SINGLE)
ADDF_MOVF = check("e-addf-movf", "ADDF F1, F0\nMOVF F0, F2", "ADDF F1, F0 then MOVF F0, F2", FPU_SINGLE)
LFSR_TT = check("e-lfsr-tt", "LFSR H'3", "LFSR H'3 (TT = 3)", FPU_SINGLE)
_inexact_add = single(f0=1.0, f1=1.5 * 2.0 ** -30)
_fpu += [
    Check(ADDF, Outcome(fsr=TT_INEXACT | FSR_IF, fsr_mask=TT | FSR_IF), f_words=_inexact_add,
          note="1 + 1.5 x 2^-30: inexact, trap disabled", source=f"{CLARIFY}, item 3: TT is set anyway"),
    Check(ADDF_MOVF, Outcome(fsr=FSR_IF, fsr_mask=TT | FSR_IF), f_words=_inexact_add,
          note="the MOVF clears TT; IF stays", source=f"{CLARIFY}, item 4"),
    Check(LFSR_TT, Outcome(fsr=3, fsr_mask=TT), note="LFSR loads TT as given", source=f"{CLARIFY}, item 4"),
]
ERRATA_FPU = tuple(_fpu)

# ---------------------------------------------------------------------------------------
# errata-cpu

_cpu: list[Check] = []
_item5 = f"{CPU_ERRATA}, item 5: after an operand of access class rmw, Rj[Rx:i] may give the wrong address"
_bounds = "MOVD 100, 16(R3)\nMOVD 10, 20(R3)"          # CHECK's bounds at buf1+16: upper, then lower
for name, rmw, title in (("none", "", "alone"),
                         ("reg", "ADDQD 1, R5", "after ADDQD 1, R5"),
                         ("mem", "ADDD R1, 0(R3)", "after ADDD R1, 0(R3)")):
    erratum_source = _item5 if rmw else ""
    regs = {1: 3, 2: 1000, 3: "buf1", 4: 5}
    c = check(f"e-addr-b-{name}", lines(rmw, "ADDR R2[R4:B], R0"), f"ADDR R2[R4:B], R0, {title}")
    _cpu.append(Check(c, Outcome(r0=1005), registers=regs, note="R2 = 1000, R4 = 5", source=erratum_source))
    c = check(f"e-addr-d-{name}", lines(rmw, "ADDR R2[R4:D], R0"), f"ADDR R2[R4:D], R0, {title}")
    _cpu.append(Check(c, Outcome(r0=1020), registers=regs, note="R2 = 1000, R4 = 5", source=erratum_source))
    c = check(f"e-cvtp-{name}", lines(rmw, "CVTP R1, R2[R4:B], R0"), f"CVTP R1, R2[R4:B], R0, {title}")
    _cpu.append(Check(c, Outcome(r0=1005 * 8 + 3), registers=regs, note="R1 = 3, R2 = 1000, R4 = 5",
                      source=erratum_source))
    c = check(f"e-check-{name}", lines(rmw, "CHECKD R0, R2[R4:B], R1"), f"CHECKD R0, R2[R4:B], R1, {title}",
              setup=_bounds)
    _cpu.append(Check(c, Outcome(r0=40, flags={"F": 0}), registers={1: 50, 2: "buf1+16", 3: "buf1", 4: 0},
                      note="bounds 100 and 10, R1 = 50", source=erratum_source))
c = check("e-addr-b-fix", "ADDD R1, 0(R3)\nADDR 0(R2)[R4:B], R0", "ADDR 0(R2)[R4:B], R0, after ADDD R1, 0(R3)")
_cpu.append(Check(c, Outcome(r0=1005), registers={1: 3, 2: 1000, 3: "buf1", 4: 5},
                  note="the erratum's workaround"))

_item6 = f"{CPU_ERRATA}, item 6: a shift to TOS may get the count's sign and size wrong"
for op, size, push, pop, value, count, result in (
        ("ASH", "D", "MOVD R1, TOS", "MOVD TOS, R0", 1, 3, 8),
        ("ASH", "D", "MOVD R1, TOS", "MOVD TOS, R0", -16, -2, -4),
        ("LSH", "D", "MOVD R1, TOS", "MOVD TOS, R0", 0x80000000, -4, 0x08000000),
        ("LSH", "D", "MOVD R1, TOS", "MOVD TOS, R0", 1, 31, 0x80000000),
        ("ASH", "W", "MOVW R1, TOS", "MOVZWD TOS, R0", 1, 3, 8),
        ("LSH", "W", "MOVW R1, TOS", "MOVZWD TOS, R0", 0x8000, -4, 0x0800)):
    note = f"H'{u32(value):X} by {count}"
    for source_kind, operand in (("reg", "R2"), ("imm", str(count))):
        c = check(f"e-{op.lower()}{size.lower()}-tos-{source_kind}-{u32(value):x}-{u32(count):x}",
                  lines(push, f"{op}{size} {operand}, TOS", pop), f"{op}{size} {operand}, TOS")
        _cpu.append(Check(c, Outcome(r0=u32(result)), registers={1: u32(value), 2: u32(count)}, note=note,
                          source=_item6))
    if op == "ASH" and size == "D" and count == -2:
        c = check("e-ashd-sp-fix", lines(push, "ASHD R2, 0(SP)", pop), "ASHD R2, 0(SP)")
        _cpu.append(Check(c, Outcome(r0=u32(result)), registers={1: u32(value), 2: u32(count)},
                          note=note + ", the erratum's workaround"))
ERRATA_CPU = tuple(_cpu)

# ---------------------------------------------------------------------------------------
# modes: MOVD by displacement length, with the operand aligned and odd. The PC-relative
# operand is a double word placed just after its kernel, so that a 1-byte displacement reaches.

EMPTY = case("empty", "", 0, baseline=None, title="the loop alone (ACBD per 8 bodies)")
NEAR = ".align 4\n{k}d: .double H'12345678, H'9ABCDEF0"
_modes = [Measure(EMPTY)]
for length, attr in ((1, "B"), (2, "W"), (4, "D")):
    for offset, where in ((0, "aligned"), (1, "odd")):
        plus = f"+{offset}" if offset else ""
        for name, body, data, regs, mode in (
                ("pc", f"MOVD ({{k}}d{plus}):{attr}, R0", NEAR, {}, "program memory"),
                ("rel", f"MOVD {offset}:{attr}(R3), R0", "", {3: "buf1"}, "register relative"),
                ("abs", f"MOVD @(buf1{plus}):{attr}, R0", "", {}, "absolute")):
            if name == "abs" and length == 1:
                continue                        # buf1 is beyond a 1-byte absolute address
            c = case(f"m-{name}{length}-{offset}", body, 20, data=data,
                     title=f"MOVD from {mode}, {length}-byte displacement, {where}")
            _modes.append(Measure(c, regs))
MODES = tuple(_modes)

# ---------------------------------------------------------------------------------------
# blocks: MOVM and CMPM, at most 16 bytes. The length operand counts elements: the
# instruction encodes (count - 1) x size, in 4 bits. The setup makes buf2 a copy of buf1, then
# may make one byte differ.

EQUAL = "ADDR buf1, R1\nADDR buf2, R2\nMOVD 64, R0\nMOVSD"


def differ_at(offset: int) -> str:
    return EQUAL + f"\nMOVB H'55, buf2+{offset}"


_blocks = [Measure(EMPTY)]
for size, counts in (("B", (1, 2, 3, 4, 5, 8, 12, 15, 16)), ("W", (1, 2, 3, 4, 6, 8)),
                            ("D", (1, 2, 3, 4))):
    for n in counts:
        _blocks.append(Measure(case(f"movm{size.lower()}-{n}", f"MOVM{size} buf1, buf2, {n}", 20 + 8 * n,
                                    setup=EQUAL, title=f"MOVM{size} buf1, buf2: {n} element{'s' * (n > 1)}")))
for size, n in (("W", 4), ("D", 1), ("D", 4)):
    _blocks.append(Measure(case(f"movm{size.lower()}-{n}-odd", f"MOVM{size} buf1+1, buf2+1, {n}", 20 + 8 * n,
                                setup=EQUAL, title=f"MOVM{size} buf1+1, buf2+1: {n} element{'s' * (n > 1)}, odd")))
for size, counts in (("B", (1, 2, 4, 8, 16)), ("W", (1, 4, 8)), ("D", (1, 2, 3, 4))):
    for n in counts:
        _blocks.append(Measure(case(f"cmpm{size.lower()}-{n}", f"CMPM{size} buf1, buf2, {n}", 20 + 12 * n,
                                    setup=EQUAL, title=f"CMPM{size} buf1, buf2: {n} element{'s' * (n > 1)}, equal")))
for offset in (0, 8, 15):
    _blocks.append(Measure(case(f"cmpmb-16-diff{offset}", "CMPMB buf1, buf2, 16", 200, setup=differ_at(offset),
                                title=f"CMPMB buf1, buf2: 16 elements, differing at byte {offset}")))
_blocks.append(Measure(case("cmpmd-4-diff0", "CMPMD buf1, buf2, 4", 140, setup=differ_at(0),
                            title="CMPMD buf1, buf2: 4 elements, differing in the first")))
BLOCKS = tuple(_blocks)

# ---------------------------------------------------------------------------------------
# strings: CMPS over equal buffers, by count in R5, and stopping at a difference.

SET2 = "MOVD R5, R0\nADDR buf1, R1\nADDR buf2, R2"
BASE_S2 = case("base-s2", SET2, 12, setup=EQUAL, title="string set-up, two strings (baseline)")
_strings: list = [Measure(EMPTY), Measure(BASE_S2, {5: 0})]
for size, counts in (("B", (0, 1, 2, 4, 8, 16, 32, 64, 128)), ("W", (0, 1, 2, 4, 8, 16, 32, 64)),
                     ("D", (0, 1, 2, 4, 8, 16, 32))):
    c = case(f"cmps{size.lower()}", lines(SET2, f"CMPS{size}"), 50 * 16, baseline=BASE_S2, setup=EQUAL,
             title=f"CMPS{size}, R5 elements, equal")
    _strings.append(Sweep(c, 5, counts, note="count R5"))
for offset in (0, 1, 8, 32):
    c = case(f"cmpsb-diff{offset}", lines(SET2, "CMPSB"), 50 * (offset + 1), baseline=BASE_S2,
             setup=differ_at(offset), title=f"CMPSB, count 64, differing at byte {offset}")
    _strings.append(Measure(c, {5: 64}))
STRINGS = tuple(_strings)

# ---------------------------------------------------------------------------------------

CASES = {c.name: c for c in _cases}

GROUPS = (
    Group("errata-fpu", "NS32081 Rev D errata, and how the FSR's TT field behaves", ERRATA_FPU),
    Group("errata-cpu", "NS32016 Rev N errata that are safe to run", ERRATA_CPU),
    Group("modes", "PC-relative, register-relative and absolute, by displacement length", MODES),
    Group("blocks", "MOVM and CMPM with legal lengths", BLOCKS),
    Group("strings", "CMPS over equal buffers, and stopping at a difference", STRINGS),
)
