"""What a real board did: an NS32016 Rev. K and an NS32081 Rev. D in an Acorn 32016 second processor.

Most of these tests are PROBE's and PROBE6's, with the outcomes that those programs recorded (data/measured.tsv).
`checks` and `conversions` are what CONFORM's own first run found. A test whose outcome a manual gives is of kind M. One that no manual gives, or that a manual contradicts, is of kind B.
An emulator of some other revision might well differ on those.
"""
from __future__ import annotations

import csv
from importlib import resources
from itertools import groupby

from ns32k_probe.conform import softfloat as sf
from ns32k_probe.conform.floating import in_registers, number, specials
from ns32k_probe.conform.model import SANDBOX, SP0, Case, Group, Test, Timed
from ns32k_probe.model import DEFAULT_REGISTER
from ns32k_probe.suite import GROUPS as PROBE_GROUPS
from ns32k_probe.suite6 import GROUPS as PROBE6_GROUPS

M32 = 0xFFFFFFFF
CONFORM_RUN = "measured: CONFORM, 2026-12-19"
OLD_SANDBOX = 0x1738                        # in PROBE6; no test that we take from PROBE gives an address
OLD_SP = 0xFF9B4                            # SP at the start of a test

#: Tests that are not used, and why.
NOT_USED = {
    "operand.movb-immediate": "a constant as a destination can corrupt memory",
    "operand.movw-immediate": "a constant as a destination can corrupt memory",
    "operand.movd-immediate": "a constant as a destination can corrupt memory",
    "operand.addd-immediate": "crashes the board",
    "operand.movqd-immediate": "crashes the board",
    "operand.index-immediate": "reads address 0, which belongs to Pandora",
    "operand.mode-10011": "depends on where the program is: see quirks() for another",
    "disp.abs-control": "reads Pandora's memory",
    "disp.abs-2p28": "reads Pandora's memory",
    "disp.abs-e0": "reads Pandora's memory: see quirks() for another",
    "traps.svc-unknown": "the unknown call has a test of its own, with Pandora's",
}
#: Results that are addresses in the program, as expressions.
ADDRESSES = {
    "operand.addr-immediate": {1: "{t}i", 2: "{t}i"},
    "operand.jump-register": {0: 0, 3: "{t}x"},
    "operand.jsr-register": {0: 0, 3: "{t}x", 4: SP0, 5: SP0 - 4, 6: "{t}x-2"},
    "operand.spr-11": {0: "{k}"},
}
#: Tests that push, or leave something on the stack, so that the top of the sandbox changes.
USES_STACK = ("errata.ashd", "errata.lshd", "meid.tos", "deid.tos", "operand.jsr-register")
#: How far they leave SP from where it was.
STACK_CHANGES = {"errata.ashd.odd": -1, "errata.lshd.odd": -1, "meid.tos": -8, "deid.tos": -8}
#: Titles for tests that are put together as the cases of one.
TITLES = {
    "shift": "{op} by counts {which} the operand's length",
    "lowest": "{op} of the most negative number by -1",
    "dei": "{op} when the quotient doesn't fit",
}


def _rows(filename: str) -> list[dict[str, str]]:
    text = resources.files("ns32k_probe").joinpath("data", filename).read_text()
    return list(csv.DictReader(text.splitlines(), delimiter="\t"))


def _moved(value: int) -> int:
    """An address in PROBE6's sandbox or stack, as the same place in ours."""
    if OLD_SANDBOX <= value & 0xFFFFFF < OLD_SANDBOX + 32:
        return value - OLD_SANDBOX + SANDBOX
    if OLD_SP - 64 <= value <= OLD_SP:
        return value - OLD_SP + SP0
    return value


def _case(test, row: dict[str, str]) -> Case:
    registers = {}
    if row["registers"] != "-":
        for change in row["registers"].split(","):
            n, value = change.split("=")
            registers[int(n)] = _moved(int(value, 16))
    registers.update(ADDRESSES.get(test.id, {}))
    trap = None if row["trap"] == "-" else row["trap"]
    before = test.sandbox.ljust(32, b"\0")
    changes = {}
    if test.fpu and not trap:
        words = [int(word, 16) for word in row["f"].split(",")]
        changes = {"f_out": dict(enumerate(words)), "fsr_out": int(row["fsr"], 16)}
    elif test.fpu:
        # PROBE6 didn't record these when there was a trap.
        changes = {"any_fsr": M32, "any_f": {n: M32 for n in range(8)}}
    return Case(
        r=dict(test.registers), flags="".join(f for f in "CLFZN" if test.flags.get(f)), mem={0: before},
        r_out=registers, flags_out="" if row["flags"] == "-" else row["flags"],
        mem_out={} if row["sandbox"] == "-" else {0: bytes.fromhex(row["sandbox"])},
        trap=trap, mem_length=32 if test.id.startswith(USES_STACK) else 64,
        sp=STACK_CHANGES.get(test.id), note=test.id, **changes)


def _family(test) -> tuple:
    """Tests with the same family become the cases of one test."""
    parts = test.id.split(".")
    if parts[0] == "shift":
        return test.code, TITLES["shift"].format(op=test.code.split()[0], which="within" if test.expect else "of at least")
    if parts[-1] == "lowest":
        return test.code, TITLES["lowest"].format(op=test.code.split()[0])
    if parts[0] in ("deib", "deiw", "deid") and parts[-1] in ("equal", "above", "far"):
        return test.code, TITLES["dei"].format(op=test.code.split()[0])
    return test.code, test.title


def recorded(*wanted: str) -> tuple[Test, ...]:
    """The tests of the groups named, as `PROBE.conditions` or `PROBE6.shifts`."""
    outcomes = {(row["probe"], row["id"]): row for row in _rows("measured.tsv")}
    tests = []
    for probe, groups in (("PROBE", PROBE_GROUPS), ("PROBE6", PROBE6_GROUPS)):
        for group in groups:
            if f"{probe}.{group.name}" in wanted:
                tests += [(probe, test) for test in group.tests if test.id not in NOT_USED]

    def key(item):
        return _family(item[1]), item[1].expect is not None
    out = []
    for ((code, title), documented), members in groupby(tests if "PROBE6.shifts" not in wanted else sorted(tests, key=key),
                                                        key):
        members = list(members)
        out.append(Test(title[:64], code, tuple(_case(t, outcomes[p, t.id]) for p, t in members),
                        kind="M" if documented else "B", fpu=members[0][1].fpu,
                        source=f"{members[0][0]}, measured"))
    return tuple(out)


def quirks():
    measured = "measured: PROBE and PROBE6"
    yield Test("An address's top 8 bits are ignored", ".byte H'17, H'A8, H'E0, 0, H'11, 0\n.byte H'17, H'A8, H'D0, 0, H'11, 0\n"
               "MOVD R0, R1\nMOVD @sandbox, R0\nCMPD R0, R1",
               (Case(flags_out="Z", r_out={0: 0x83828180, 1: 0x83828180}),), kind="B", source=measured)
    yield Test("Mode 10011: memory relative, on the program counter",
               "{t}a: .byte H'57, H'98, {t}p - {t}a, 4\nBR {t}e\n{t}p: .double sandbox\n{t}e:",
               (Case(r_out={1: 0x87868584}),), kind="B", source="worked out from PROBE6's operand.mode-10011")


def fpu_quirks():
    source = "measured: PROBE4. UI85 [pdf 8], item 1"
    minus = 1 << 63
    tiny = number(2.0 ** -140, "L")
    status = sf.UF | sf.TT_UNDERFLOW
    yield Test("MOVLF of 0 and -0 reports an underflow (Rev. D)", "MOVLF F2, F0", (
        Case(f=in_registers(0, "L", 2), f_out={0: 0}, fsr_out=status),
        Case(f=in_registers(minus, "L", 2), f_out={0: 0x80000000}, fsr_out=status),
        Case(f=in_registers(number(1.5, "L"), "L", 2), f_out={0: number(1.5, "F")}),
        Case(f=in_registers(tiny, "L", 2), f_out={0: 0}, fsr_out=status)), kind="B", fpu=True, source=source)
    yield Test("MOVLF of 0 traps if UEN is set (Rev. D)", "MOVLF F2, F0", (
        Case(f=in_registers(0, "L", 2), fsr=sf.UEN, fsr_out=sf.UEN | status, trap="FPU"),), kind="B", fpu=True, source=source)
    source = "measured: PROBE4. UI85 [pdf 8], item 3"
    false = (1, 3, 5, 7, 101, -1, -2, -3, -100)
    true = (0, 2, 4, 100)
    for op in ("TRUNC", "ROUND", "FLOOR"):
        for f, n in (("F", 1), ("L", 2)):
            yield Test(f"{op}{f}D reports odd and negative integers as inexact (Rev. D)", f"{op}{f}D F{n}, R0", tuple(
                Case(f=in_registers(number(v, f), f, n), r_out={0: v & M32}, fsr_out=sf.IF | 6 if v in false else 0)
                for v in (*false, *true)), kind="B", fpu=True, source=source)
    yield Test("TRUNCFD of 3 and -3 traps if IEN is set (Rev. D)", "TRUNCFD F1, R0", (
        *(Case(f={1: number(v, "F")}, fsr=sf.IEN, fsr_out=sf.IEN | sf.IF | 6, trap="FPU") for v in (3, -3)),
        Case(f={1: number(2, "F")}, fsr=sf.IEN, r_out={0: 2})), kind="B", fpu=True, source=source)


def checks():
    """The manual says that the result is zero-extended (ISR 5-38). The chip seems to subtract the unsigned numbers in 32 bits."""
    for size, n_bytes in (("B", 1), ("W", 2)):
        mask = (1 << 8 * n_bytes) - 1
        memory = b"".join((v & mask).to_bytes(n_bytes, "little") for v in (100, -100))
        yield Test(f"CHECK{size}: a negative lower bound, and a number of 0 or more", f"CHECK{size} R0, 4(SB), R1", (
            Case({1: 0xC0DE0000 & ~mask | 27}, "LZ", {20: memory}, r_out={0: 27 - (-100 & mask) & M32}),),
            kind="B", source=CONFORM_RUN)


def conversions():
    """What the NS32081 Rev. D does that no list of its faults mentions."""
    values = {name: specials("L")[name] for name in ("NaN", "infinity", "denormal")}
    yield Test("MOVLF of infinity and NaN reports an overflow (Rev. D)", "MOVLF F0, F3", tuple(
        Case(f=in_registers(values[name], "L", 0), fsr_out=sf.TT_OVERFLOW, trap="FPU") for name in ("NaN", "infinity")),
        kind="B", fpu=True, source=CONFORM_RUN)
    yield Test("MOVLF of a denormalized number underflows (Rev. D)", "MOVLF F0, F3", (
        Case(f=in_registers(values["denormal"], "L", 0), f_out={3: 0}, fsr_out=sf.UF | sf.TT_UNDERFLOW),),
        kind="B", fpu=True, source=CONFORM_RUN)
    for f in "FL":
        for size, n_bytes in (("B", 1), ("W", 2), ("D", 4)):
            op, v = f"TRUNC{f}{size}", number(-0.75, f)
            mask = (1 << 8 * n_bytes) - 1
            yield Test(f"{op} of -0.75 doesn't report an inexact result (Rev. D)",
                       f"{op} 4(SB), R1\n{op} F0, 9(FP)\n{op} F0, R0", (
                           Case(flags="F", f=in_registers(v, f, 0), mem={20: v.to_bytes(4 if f == "F" else 8, "little")},
                                r_out={n: DEFAULT_REGISTER[n] & ~mask & M32 for n in (0, 1)}, mem_out={41: bytes(n_bytes)}),),
                       kind="B", fpu=True, source=CONFORM_RUN)


def board():
    """Pandora, and the 1 MB board's address decoding."""
    traced = "measured: CONFORM, 2026-12-19. Traced from the circuit diagram first"
    yield Test("OS_VERSION gives H'200", "SVC\n.byte OS_VERSION", (Case(r_out={1: 0x200}, any_r=(2, 3, 4, 5, 6, 7)),),
               kind="P", source="Pandora V2.00")
    yield Test("A call that Pandora doesn't know goes to the program's table", "SVC\n.byte 100", (Case(trap="SVC"),), kind="P",
               source="measured: PROBE")
    yield Test("A call gives an error in F, not a trap", "MOVD H'11, R1\nMOVQD 0, R2\nSVC\n.byte OS_ESCAPE\nBFC {t}e\nMOVQD 1, R0\n"
               "{t}e: MOVQD 0, R0", (Case(r_out={0: 0}, any_r=(1, 2, 3), any_flags="CLFZN"),), kind="P",
               source="the Pandora Definition")
    # N and L were set too when PROBE and PROBE6 started, but the flags may be left over from how they were loaded.
    yield Test("SB is 0, MOD H'100, and T is clear as a program starts",
               "MOVD entry_state+24, R0\nMOVZWD entry_state+28, R1\nMOVZBD entry_state+30, R2\nANDD 2, R2",
               (Case(r_out={0: 0, 1: 0x100, 2: 0}),), kind="P", source="measured: PROBE and PROBE6")
    yield Test("R1 to R4 as a program starts", "\n".join(f"MOVD entry_state+{4 * n}, R{n}" for n in range(1, 5)),
               (Case(r_out={1: 1, 2: 0, 3: 0, 4: 1}),), kind="P", source="measured: PROBE and PROBE6; R0 varies")
    yield Test("OS_SVR sets S and I in the PSR, and clears U, P and T",
               "MOVZWD entry_state+32, R0\nANDD H'0F02, R0", (Case(r_out={0: 0xA00}),), kind="P",
               source="measured: PROBE and PROBE6")
    yield Test("INTBASE is H'FFE64 (on a 1 MB board)", "MOVD entry_state+36, R0", (Case(r_out={0: 0xFFE64}),), kind="P",
               source="measured: PROBE and PROBE6")
    for megabyte in (1, 4, 7):
        yield Test(f"RAM repeats every megabyte, at H'{megabyte}00000 (1 MB board)",
                   f"MOVD @(sandbox + H'{megabyte}00000), R0\nMOVW R1, @(sandbox + H'{megabyte}00004)",
                   (Case(r_out={0: 0x83828180}, mem_out={4: b"\x11\x11"}),), kind="P", source=traced)
    yield Test("ROM repeats every 32 KB from H'F00000 (1 MB board)",
               "MOVD 16, R2\n{t}l: MOVD @H'F00000[R2:D], R0\nMOVD @H'F08000[R2:D], R1\nCMPD R0, R1\nBNE {t}e\n"
               "ACBD -1, R2, {t}l\n{t}e: MOVQD 0, R0\nMOVQD 0, R1", (Case(r_out={0: 0, 1: 0, 2: 0}, flags_out="Z"),), kind="P",
               source=traced)


#: The length of each timed loop, in seconds.
LOOP_SECONDS = 0.8
_NAMES = {"": "An empty loop"}


def timings():
    for row in _rows("timings.tsv"):
        body = row["body"]
        second = "sandbox" if "CMPS" in body else "sandbox+32"          # it must find no difference
        text = body.replace("; ", "\n").replace("buf1", "sandbox").replace("buf2", second)
        registers = tuple(_relocated(int(row[f"r{n}"], 16)) for n in range(7))
        words = tuple(int(row[f"f{n}"], 16) for n in range(8))
        clocks = float(row["measured"])
        title = _NAMES.get(body) or body
        for tidy, better in (("MOVD R5, R0; ADDR buf1, R1; ADDR buf2, R2; ", ""), ("@buf1+3", "@odd"), ("buf1", "@even"), ("buf2", "@even")):
            title = title.replace(tidy, better)
        if "[R0, R1, R2, R3, R4, R5, R6]" in title:
            title = "ENTER and EXIT with seven registers"
        elif "SAVE" in title:
            title = "SAVE and RESTORE of four registers"
        if "CMPS" in body or "MOVS" in body:
            title += f", {registers[5]} elements"
        yield Timed(title, text, (*registers, 0, *words), int(row["unroll"]), int(row["loop"], 16) % 4, clocks,
                    round(LOOP_SECONDS * 6_000_000 / clocks), f"PROBE{row['probe']} row {row['row']}", fpu=row["fpu"] != "0")


def _relocated(value: int) -> int:
    """The probes' buffers were at H'1A0C and nearby, and are only used for a few bytes."""
    return SANDBOX + 16 + value % 4 if 0x1A00 <= value < 0x1B00 else value


QUIRKS = (
    Group("shift-counts", "Counts of a shift (measured)", recorded("PROBE6.shifts")),
    Group("division", "Division at its limits (measured)", recorded("PROBE6.division")),
    Group("extended", "MEIi and DEIi in odd registers, and on the stack (measured)",
          recorded("PROBE.extended", "PROBE6.extended")),
    Group("addresses", "Addresses: 32 bits in ADDR, and 24 in memory (measured)",
          (*recorded("PROBE.displacement", "PROBE6.addresses", "PROBE6.beyond"), *quirks())),
    Group("edges", "Ends of ranges (measured)", recorded("PROBE6.edges", "PROBE6.errata")),
    Group("unusual", "Operands and conditions that the manuals leave out (measured)",
          recorded("PROBE.conditions", "PROBE.psr", "PROBE6.psr", "PROBE6.operands")),
    Group("undefined", "Undefined operations (measured)", recorded("PROBE.traps", "PROBE.undefined", "PROBE6.undefined")),
    Group("fpu-quirks", "The NS32081 Rev. D: faults and odd registers (measured)",
          (*fpu_quirks(), *recorded("PROBE.fpu", "PROBE6.fodd", "PROBE6.undef-fpu"))),
)
BOARD = Group("board", "Pandora and the board", tuple(board()))
TIMINGS = Group("timing", "Timing, with the 6 MHz clock and memory refresh (measured)", tuple(timings()))
GROUPS = (*QUIRKS, BOARD, TIMINGS)

#: For CONF2 and CONF4, after the tests of the same instructions that behave as documented.
CHECKS = Group("checks", "Arrays, where the board differs from the manual (measured)", tuple(checks()))
CONVERSIONS = Group("fpu-quirks", "Conversions, where the board differs from the manual (measured)", tuple(conversions()))
