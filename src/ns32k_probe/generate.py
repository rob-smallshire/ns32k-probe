"""Turn the test catalogue into panasm source for the probe program, and a manifest."""
from __future__ import annotations

import json
import struct
import zlib
from dataclasses import dataclass
from importlib import resources

from ns32k_probe.model import (
    FLAGS,
    FORMAT_VERSION,
    FPU_INITIAL_DOUBLES,
    HEADER_SIZE,
    MAGIC,
    RECORD_SIZE,
    TRAPS,
    Group,
    Test,
)

TITLE = "NS32000 probe"


@dataclass(frozen=True)
class Generated:
    source: str
    manifest: dict
    suite_hash: int


def harness_text() -> str:
    return resources.files("ns32k_probe").joinpath("data", "harness.s").read_text()


def data_dirpath():
    return resources.files("ns32k_probe").joinpath("data")


def _manifest(groups: tuple[Group, ...]) -> dict:
    tests = []
    for group in groups:
        for test in group.tests:
            expect = None
            if test.expect is not None:
                e = test.expect
                expect = {
                    "source": e.source,
                    "registers": {str(n): v for n, v in sorted(e.registers.items())},
                    "flags": dict(sorted(e.flags.items())),
                    "trap": e.trap,
                    "sandbox": {str(o): b.hex() for o, b in sorted(e.sandbox.items())},
                    "f_same": {str(a): b for a, b in sorted(e.f_same.items())},
                }
            tests.append({
                "index": len(tests),
                "id": test.id,
                "group": group.name,
                "title": test.title,
                "code": test.code,
                "registers": list(test.initial_registers()),
                "flags": test.initial_flags(),
                "sandbox": test.sandbox.ljust(32, b"\0").hex(),
                "fpu": test.fpu,
                "issue": test.issue,
                "notes": test.notes,
                "expect": expect,
            })
    return {
        "title": TITLE,
        "format_version": FORMAT_VERSION,
        "groups": [{"name": g.name, "title": g.title} for g in groups],
        "tests": tests,
    }


def suite_hash(manifest: dict) -> int:
    """A CRC-32 of the manifest and the harness: any change to either changes the build."""
    text = json.dumps(manifest, sort_keys=True) + harness_text()
    return zlib.crc32(text.encode("utf-8"))


def _hex(value: int) -> str:
    return f"H'{value & 0xFFFFFFFF:X}"


def _check_ids(groups: tuple[Group, ...]) -> None:
    seen = set()
    for group in groups:
        for test in group.tests:
            if test.id in seen:
                raise ValueError(f"two tests are called {test.id}")
            seen.add(test.id)
            if len(test.sandbox) > 32:
                raise ValueError(f"{test.id}: the sandbox holds 32 bytes")
            if test.expect and test.expect.trap and test.expect.trap not in TRAPS:
                raise ValueError(f"{test.id}: no trap called {test.expect.trap}")


def _test_code(index: int, test: Test) -> list[str]:
    t = f"t{index}_"
    rec = f"results+{HEADER_SIZE + index * RECORD_SIZE}"
    lines = [
        f"; ---- {index}: {test.id}: {test.title}",
        f"t{index}:   CMPQB   0, {rec}",
        f"        BEQ     t{index}_run",
        f"        MOVZBD  {rec}+2, R1         ; already done: show its mark",
        "        SVC",
        "        .byte   OS_WRCH",
        f"        BR      t{index}_done",
        f"t{index}_run:",
        f"        ADDR    {rec}, R0",
        f"        ADDR    t{index}_resume, R1",
        f"        MOVD    {index}, R2",
        "        BSR     begin_test",
    ]
    sandbox = f"sb{index}" if test.sandbox.strip(b"\0") else "sb_zero"
    lines += [
        f"        MOVMD   {sandbox}, sandbox, 4",
        f"        MOVMD   {sandbox}+16, sandbox+16, 4",
    ]
    if test.fpu:
        lines += [
            "        LFSR    0",
            "        MOVL    fconst, F0",
            "        MOVL    fconst+8, F2",
            "        MOVL    fconst+16, F4",
            "        MOVL    fconst+24, F6",
        ]
    lines += [
        "        SPRD    SP, saved_sp",
        f"        LPRB    UPSR, {test.initial_flags()}",
    ]
    lines += [f"        MOVD    {_hex(v)}, R{n}" for n, v in enumerate(test.initial_registers())]
    lines.append("; test code")
    for line in test.code.format(t=t).splitlines():
        lines.append("        " + line.strip() if not line.strip().endswith(":") else line.strip())
    lines.append("; end of test code")
    lines.append("        BSR     capture_normal")
    if test.fpu:
        lines.append("        SFSR    cap_fsr")
        lines += [f"        MOVF    F{n}, cap_f+{4 * n}" for n in range(8)]
    lines += [
        f"t{index}_resume:",
        "        LPRD    SP, saved_sp",
        f"        ADDR    ex{index}, R1",
        "        BSR     end_test",
        f"t{index}_done:",
    ]
    return lines


def _expect_data(index: int, test: Test) -> list[str]:
    e = test.expect
    if e is None:
        return [f"ex{index}:  .byte   0, H'FF, 0, 0", "        .word   0, 0", "        .double 0, 0, 0, 0, 0, 0, 0, 0"]
    trap = TRAPS.index(e.trap) if e.trap else 0xFF
    regmask = sum(1 << n for n in e.registers)
    psrmask = sum(1 << FLAGS[f] for f in e.flags)
    psrvalue = sum(1 << FLAGS[f] for f, v in e.flags.items() if v)
    values = [e.registers.get(n, 0) for n in range(8)]
    return [
        f"ex{index}:  .byte   1, H'{trap:02X}, H'{regmask:02X}, 0",
        f"        .word   H'{psrmask:X}, H'{psrvalue:X}",
        "        .double " + ", ".join(_hex(v) for v in values),
    ]


def generate(groups: tuple[Group, ...]) -> Generated:
    _check_ids(groups)
    manifest = _manifest(groups)
    hash_value = suite_hash(manifest)
    manifest["hash"] = hash_value
    count = len(manifest["tests"])

    out = [
        f"; The {TITLE}: generated by ns32k-probe from its test catalogue. Do not edit.",
        "",
        '        .include "pandora.inc"',
        "",
        f"TEST_COUNT:     .equ    {count}",
        f"SUITE_HASH:     .equ    {_hex(hash_value)}",
        "",
        '        .include "harness.s"',
        "",
        "run_tests:",
    ]
    index = 0
    data = []
    for group in groups:
        heading = f"{group.name:<13}"
        out += [
            "",
            f"; ======== {group.name}: {group.title}",
            "        SVC",
            "        .byte   OS_INLINE, 2 + " + str(len(heading)),
            f"        .byte   13, 10, '{heading}'",
        ]
        for test in group.tests:
            out += _test_code(index, test)
            data += _expect_data(index, test)
            if test.sandbox.strip(b"\0"):
                padded = test.sandbox.ljust(32, b"\0")
                data.append(f"sb{index}:  .byte   " + ", ".join(f"H'{b:02X}" for b in padded))
            index += 1
        out.append("        BSR     save_results")
    out += ["        RET     0", "", "; Expectations: see end_test in harness.s.", "        .align  4"]
    out += data
    out += [
        "sb_zero: .blkb  32",
        "",
        f"suite_title:    .byte   '{TITLE}'",
        "suite_title_end:",
        "",
        "; The results: a header, then one record per test. Saved as RESULTS.",
        "        .align  4",
        "results:",
        f"        .byte   '{MAGIC.decode()}'",
        f"        .word   {FORMAT_VERSION}, {RECORD_SIZE}",
        f"        .double {count}, {_hex(hash_value)}",
        f"        .blkb   {HEADER_SIZE - 16}",
        f"        .blkb   {count * RECORD_SIZE}",
        "results_end:",
        "",
    ]
    return Generated("\n".join(out), manifest, hash_value)


def fpu_initial_words() -> list[int]:
    """The F registers' 32-bit halves before an FPU test, in memory order."""
    words = []
    for value in FPU_INITIAL_DOUBLES:
        low, high = struct.unpack("<II", struct.pack("<d", value))
        words += [low, high]
    return words
