"""What a real board did: an NS32016 Rev. K and an NS32081 Rev. D in an Acorn 32016 second processor.

Most of these tests are PROBE's, PROBE6's and PROBE8's, with the outcomes that those programs recorded (data/measured.tsv).
`checks` and `conversions` are what CONFORM's own first run found. A test whose outcome a manual gives is of kind M. One that no manual gives, or that a manual contradicts, is of kind B.
An emulator of some other revision might well differ on those.
"""
from __future__ import annotations

import csv
import struct
from importlib import resources
from dataclasses import replace
from itertools import groupby

from ns32k_probe.conform import softfloat as sf
from ns32k_probe.conform.floating import in_registers, number, specials
from ns32k_probe.conform.model import FP0, SANDBOX, SB0, SP0, Case, Group, Test, Timed
from ns32k_probe.model import DEFAULT_REGISTER
from ns32k_probe.suite import GROUPS as PROBE_GROUPS
from ns32k_probe.suite6 import GROUPS as PROBE6_GROUPS
from ns32k_probe.suite8 import GROUPS as PROBE8_GROUPS
from ns32k_probe.suite8 import MODES

M32 = 0xFFFFFFFF
CONFORM_RUN = "measured: CONFORM, 2026-12-19"
#: No test that we take from PROBE gives an address.
OLD_SANDBOXES = {"PROBE": 0x1738, "PROBE6": 0x1738, "PROBE8": 0x1740}
USER = 0x0B                                 # the PSR's high byte in user mode: I, S and U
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


def _moved(value: int, old_sandbox: int) -> int:
    """An address in a probe's sandbox or stack, as the same place in ours."""
    if old_sandbox <= value & 0xFFFFFF < old_sandbox + 32:
        return value - old_sandbox + SANDBOX
    if OLD_SP - 64 <= value <= OLD_SP:
        return value - OLD_SP + SP0
    return value


def _case(test, row: dict[str, str]) -> Case:
    registers = {}
    if row["registers"] != "-":
        for change in row["registers"].split(","):
            n, value = change.split("=")
            registers[int(n)] = _moved(int(value, 16), OLD_SANDBOXES[row["probe"]])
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
        r=dict(test.registers), flags="".join(f for f in "CLFZN" if test.flags.get(f)),
        mem={} if row["probe"] == "PROBE8" and not test.sandbox else {0: before},       # ours shows a stray write better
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


def _probe8(*groups: str) -> list:
    """The tests of PROBE8's groups, and what each one did."""
    outcomes = {row["id"]: row for row in _rows("measured.tsv") if row["probe"] == "PROBE8"}
    return [(test, outcomes[test.id]) for group in PROBE8_GROUPS if group.name in groups for test in group.tests]


def _together(members, title, kind, *, fpu: bool = False):
    """Tests with the same code become the cases of one. `members` has pairs of code and case."""
    codes = {}
    for code, case in members:
        codes.setdefault(code, []).append(case)
    return [Test(title(code), code, tuple(cases), kind=kind, fpu=fpu, source="PROBE8, measured") for code, cases in codes.items()]


def subtractions():
    """CHECKi. Kind M is for results that the manual gives too: inside the bounds, and zero-extended (ISR 5-38)."""
    agree, differ = [], []
    for test, row in _probe8("check"):
        size = test.code[5]
        n_bytes = {"B": 1, "W": 2, "D": 4}[size]
        mask = (1 << 8 * n_bytes) - 1
        _, lower = struct.unpack({"B": "<2b", "W": "<2h", "D": "<2i"}[size], test.sandbox)
        case = _case(test, row)
        documented = row["flags"] == "-" and case.r_out[0] == (test.registers[1] & mask) - (lower & mask) & mask
        (agree if documented else differ).append((test.code, case))
    yield from _together(agree, lambda code: f"{code.split()[0]}: negative numbers and bounds", "M")
    yield from _together(differ, lambda code: f"{code.split()[0]}: what is left outside the bounds, or if one is below 0", "B")


def oversize():
    cases = [(test.code, _case(test, row)) for test, row in _probe8("division")]
    yield from _together(cases, lambda code: f"{code.split()[0]}: quotients far too long (Rev. K)", "B")
    cases = [(test.code, _case(test, row)) for test, row in _probe8("ffs")]
    yield from _together(cases, lambda code: f"{code.split()[0]} from starts at and beyond the end of the operand", "B")


def inexact():
    """PROBE8 converted eight numbers in each test, and left the FSR and the result of each in its sandbox."""
    members = []
    for test, row in _probe8("trunc", "round"):
        if test.id.startswith("trunc.ien"):
            continue
        kernel, mode, _ = test.id.split(".")
        values = [float(v) for v in next(line for line in test.code.splitlines() if line.startswith("{t}v:")).split(maxsplit=2)[2].split(",")]
        sandbox = bytes.fromhex(row["sandbox"])
        for n, value in enumerate(values):
            fsr, result = struct.unpack_from("<HH", sandbox, 4 * n)
            if kernel.endswith("d"):
                result = result - (result >> 15 << 16) & M32        # the numbers are small, so the low word says it all
            f = kernel[-2].upper()
            members.append((f"{kernel.upper()} F0, R0", Case(
                {0: 0}, f=in_registers(number(value, f), f, 0), fsr=MODES.index(mode) << 7, r_out={0: result}, fsr_out=fsr,
                note=f"{value:g}, rounding {mode}")))
    yield from _together(members, lambda code: f"{code.split()[0]} of fractions: is it reported as inexact? (Rev. D)", "B", fpu=True)
    traps = []
    for test, row in _probe8("trunc"):
        if test.id.startswith("trunc.ien"):
            _, _, mode, value = test.id.split(".", 3)
            trapped = row["trap"] != "-"
            traps.append(("TRUNCFD F0, R0", Case(
                f={0: number(float(value), "F")}, fsr=MODES.index(mode) << 7 | sf.IEN, fsr_out=int(row["fsr"], 16),
                trap=row["trap"] if trapped else None, r_out={} if trapped else {0: int(row["registers"].split("=")[1], 16)},
                note=f"{value}, rounding {mode}")))
    yield from _together(traps, lambda code: "TRUNCFD of 0.25, -0.75 and 1.5 with IEN set (Rev. D)", "B", fpu=True)


def ranges():
    """MOVLF and MOVFL from memory. Reserved operands, denormalized numbers and zeros are where MOVLF departs from the manual."""
    documented, quirks_, movfl = [], [], []
    for test, row in _probe8("movlf"):
        op, name, *uen = test.id.split(".")
        trapped = row["trap"] != "-"
        case = Case(mem={0: test.sandbox}, fsr=sf.UEN if uen else 0, fsr_out=int(row["fsr"], 16), trap=row["trap"] if trapped else None,
                    f_out={} if trapped else dict(enumerate(int(word, 16) for word in row["f"].split(","))),
                    any_f={0: M32, 1: M32} if trapped else {}, note=name)
        if op == "movfl":
            movfl.append(("MOVFL sandbox, F0", case))
        else:
            odd = any(word in name for word in ("nan", "infinity", "denormal", "zero"))
            (quirks_ if odd else documented).append(("MOVLF sandbox, F0", case))
    yield from _together(documented, lambda code: "MOVLF at the ends of its range", "M", fpu=True)
    yield from _together(quirks_, lambda code: "MOVLF of NaN, infinity, denormalized numbers and -0 (Rev. D)", "B", fpu=True)
    yield from _together(movfl, lambda code: "MOVFL of NaN, infinity and denormalized numbers", "M", fpu=True)


def widths():
    """SP, FP, SB and INTBASE keep 24 bits. The proper value goes back at once."""
    source = "PROBE8, measured"
    for name, value in (("SP", SP0), ("FP", FP0), ("SB", SB0)):
        yield Test(f"{name} keeps only 24 bits", f"LPRD {name}, R1\nSPRD {name}, R0\nADDR 0({name}), R3\nLPRD {name}, R2", tuple(
            Case({1: top << 24 | value, 2: value}, r_out={0: value, 3: value}) for top in (0x5A, 0xFF)), kind="B", source=source)
    yield Test("INTBASE keeps only 24 bits", "SPRD INTBASE, R5\nMOVD R5, R4\nORD R1, R4\nLPRD INTBASE, R4\nSPRD INTBASE, R0\n"
               "LPRD INTBASE, R5\nSUBD R5, R0", tuple(Case({1: top << 24}, r_out={0: 0}, any_r=(4, 5)) for top in (0x5A, 0xFF)),
               kind="B", source=source)
    yield Test("ADJSPD that carries SP past 24 bits", "ADJSPD -H'1000000\nSPRD SP, R0\nLPRD SP, R2", (
        Case({2: SP0}, r_out={0: SP0}),), kind="B", source=source)


#: Tests in user mode whose outcome the manual gives.
DOCUMENTED_IN_USER_MODE = ("user.movsuw", "user.movsud", "user.movusw", "user.movusd", "user.bicpsrw", "user.bispsrw", "user.sprw-psr",
                           "user.lprd-sp", "space.movsu.user", "space.movus.user")


def modes():
    """Privileged instructions in user mode, and MOVSUi and MOVUSi in both."""
    groups = {"M": [], "B": []}
    titles = {}
    for test, row in _probe8("user", "spaces"):
        if test.id in ("user.nop", "user.ill"):
            continue                            # checks of PROBE8's own harness
        code, case = test.code, _case(test, row)
        if case.trap:
            # The trap comes from the instruction after BISPSRW, or else from the BPT that ends the test.
            at = code.rindex("BPT") if case.trap == "BPT" else code.index("BISPSRW H'100\n") + len("BISPSRW H'100\n")
            code = code[:at] + "{t}x: " + code[at:]
            case = replace(case, trap_at="{t}x", psr_high=USER)
        titles.setdefault(code, test.title.replace(" with every flag set", ""))
        groups["M" if test.id.startswith(("super.", "space.movsu.super", "space.movus.super", *DOCUMENTED_IN_USER_MODE)) else "B"].append(
            (code, case))
    for kind, members in groups.items():
        yield from _together(members, lambda code: titles[code][:64], kind)


def timings():
    for row in _rows("timings.tsv"):
        body = row["body"]
        second = "sandbox" if "CMPS" in body else "sandbox+32"          # it must find no difference
        text = body.replace("; ", "\n").replace("{k}", "{t}").replace("buf1", "sandbox").replace("buf2", second)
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
        if row["probe"] == "9":
            title = TIMED_TITLES.get(row["case"], body)
        yield Timed(title, text, (*registers, 0, *words), int(row["unroll"]), int(row["loop"], 16) % 4, clocks,
                    round(LOOP_SECONDS * 6_000_000 / clocks), f"PROBE{row['probe']} row {row['row']}", fpu=row["fpu"] != "0",
                    **{part: _timed_code(row[part]) for part in ("setup", "teardown", "data")})


#: For PROBE9's loops, whose code says little.
TIMED_TITLES = {
    "traps-svc-both": "SVC, with a handler of ADDQD 1, 0(SP) and RETT 0",
    "traps-und-both": "Undefined instruction, with a handler of ADDQD 3, 0(SP); RETT 0",
    "traps-rett": "RETT 0, from a frame that is pushed first",
    "traps-reti": "RETI, from a frame that is pushed first",
    "check-checkw-1": "CHECKW above the upper bound, the bounds at an odd address",
    "check-checkd-1": "CHECKD inside the bounds, at an odd address",
    "float-truncfd": "TRUNCFD of 0.0",
}


def _timed_code(text: str) -> str:
    """A part of one of PROBE9's kernels. Its handlers were at odd addresses, which makes a difference to the time."""
    return (text.replace("; ", "\n").replace("{k}handler:", ".align 4, 3\n{k}handler:").replace("buf1", "sandbox+16")
            .replace("{k}", "{t}"))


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
    Group("widths", "How many bits the dedicated registers keep (measured)", tuple(widths())),
    Group("beyond", "CHECKi, DEIi and FFSi where the manual says little (measured)", (*subtractions(), *oversize())),
    Group("user", "User mode, and moves between the two address spaces (measured)", tuple(modes())),
    Group("undefined", "Undefined operations (measured)", recorded("PROBE.traps", "PROBE.undefined", "PROBE6.undefined")),
    Group("fpu-quirks", "The NS32081 Rev. D: faults and odd registers (measured)",
          (*fpu_quirks(), *recorded("PROBE.fpu", "PROBE6.fodd", "PROBE6.undef-fpu"), *inexact(), *ranges())),
)
BOARD = Group("board", "Pandora and the board", tuple(board()))
TIMINGS = Group("timing", "Timing, with the 6 MHz clock and memory refresh (measured)", tuple(timings()))
GROUPS = (*QUIRKS, BOARD, TIMINGS)

#: For CONF2 and CONF4, after the tests of the same instructions that behave as documented.
CHECKS = Group("checks", "Arrays, where the board differs from the manual (measured)", tuple(checks()))
CONVERSIONS = Group("fpu-quirks", "Conversions, where the board differs from the manual (measured)", tuple(conversions()))
