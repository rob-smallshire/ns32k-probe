"""Turn a timing probe's catalogue (PROBE2's or PROBE3's) into panasm source and a manifest."""
from __future__ import annotations

import json
import zlib
from dataclasses import dataclass
from importlib import resources

from ns32k_probe.probe2.model import (
    CPU_HZ,
    FORMAT_VERSION,
    HEADER_SIZE,
    KIND_BISECT,
    KIND_HEADING,
    KIND_MEASURE,
    PROBE2,
    RECORD_SIZE,
    Case,
    Group,
    Measure,
    Probe,
    Sweep,
)


@dataclass(frozen=True)
class Generated:
    source: str
    manifest: dict
    suite_hash: int


def harness_text(probe: Probe = PROBE2) -> str:
    """timing.s with the probe's names in place of its {{...}} placeholders."""
    text = resources.files("ns32k_probe").joinpath("data", "timing.s").read_text()
    for key, value in (("PROGRAM", probe.program), ("RESULTS", probe.results_name),
                       ("RUN", probe.progress_name), ("MAGIC", probe.magic.decode())):
        text = text.replace("{{" + key + "}}", value)
    return text


def _rows(cases: dict[str, Case], groups: tuple[Group, ...]) -> list[dict]:
    rows: list[dict] = []

    def measure(case_name: str, registers: dict, f_words: dict, group: str, note: str,
                sweep: int | None, register: int | None = None, value=None) -> dict:
        case = cases[case_name]
        regs = [registers.get(n, 0) for n in range(7)]
        words = [f_words.get(n, 0) for n in range(8)]
        if register is not None:
            if register < 8:
                regs[register] = value
            else:
                words[register - 8] = value
        row = {"index": len(rows), "kind": KIND_MEASURE, "group": group, "case": case_name,
               "loops": case.loops(), "unroll": case.unroll, "registers": regs, "f_words": words, "note": note,
               "sweep": sweep, "register": register, "value": value}
        rows.append(row)
        return row

    sweep_number = 0
    for group in groups:
        rows.append({"index": len(rows), "kind": KIND_HEADING, "group": group.name,
                     "text": f"{group.name:<11}"})
        for item in group.items:
            if isinstance(item, Measure):
                measure(item.case, item.registers, item.f_words, group.name, item.note, None)
                continue
            assert isinstance(item, Sweep)
            points = [measure(item.case, item.registers, item.f_words, group.name, item.note,
                              sweep_number, item.register, v) for v in item.values]
            if item.bisect:
                for a, b in zip(points, points[1:]):
                    if b["value"] - a["value"] > 1:
                        rows.append({"index": len(rows), "kind": KIND_BISECT, "group": group.name,
                                     "case": item.case, "loops": a["loops"], "unroll": a["unroll"],
                                     "register": item.register,
                                     "a": a["index"], "b": b["index"], "sweep": sweep_number,
                                     "note": item.note})
            sweep_number += 1
    return rows


def _check(cases: dict[str, Case], groups: tuple[Group, ...]) -> None:
    for case in cases.values():
        if case.baseline and case.baseline not in cases:
            raise ValueError(f"{case.name}: no baseline case {case.baseline}")
        if "R7" in case.body or "R7" in case.setup:
            raise ValueError(f"{case.name}: R7 is the loop counter")
        if not 1 <= case.unroll <= 255:
            raise ValueError(f"{case.name}: unroll must be 1 to 255")
        if case.align is not None and case.align not in range(4):
            raise ValueError(f"{case.name}: align must be 0 to 3")
        base = cases.get(case.baseline) if case.baseline else None
        if base is not None and (base.unroll, base.align) != (case.unroll, case.align):
            raise ValueError(f"{case.name}: its baseline {base.name} has a different unroll or alignment")
    measured = {item.case for group in groups for item in group.items if isinstance(item, Measure)}
    for group in groups:
        for item in group.items:
            if item.case not in cases:
                raise ValueError(f"{group.name}: no case {item.case}")
            baseline = cases[item.case].baseline
            if baseline and baseline not in measured:
                raise ValueError(f"{group.name}/{item.case}: its baseline {baseline} is never measured")
            if isinstance(item, Sweep) and item.bisect:
                if list(item.values) != sorted(item.values):
                    raise ValueError(f"{group.name}/{item.case}: bisected values must rise")


def _word(value) -> str:
    return value if isinstance(value, str) else f"H'{value & 0xFFFFFFFF:X}"


def generate(cases: dict[str, Case], groups: tuple[Group, ...], probe: Probe = PROBE2) -> Generated:
    _check(cases, groups)
    rows = _rows(cases, groups)
    case_names = list(cases)
    harness = harness_text(probe)
    manifest = {
        "title": probe.title,
        "program": probe.program,
        "format_version": FORMAT_VERSION,
        "cpu_hz": CPU_HZ,
        "cases": {c.name: {"number": case_names.index(c.name), "body": c.body, "title": c.title,
                           "baseline": c.baseline, "fpu": c.fpu, "setup": c.setup,
                           "unroll": c.unroll, "align": c.align} for c in cases.values()},
        "groups": [{"name": g.name, "title": g.title} for g in groups],
        "rows": rows,
    }
    suite_hash = zlib.crc32((json.dumps(manifest, sort_keys=True) + harness).encode())
    manifest["hash"] = suite_hash

    out = [
        f"; {probe.title}: generated by ns32k-probe from its timing catalogue. Do not edit.",
        "",
        '        .include "pandora.inc"',
        "",
        f"ROW_COUNT:      .equ    {len(rows)}",
        f"SUITE_HASH:     .equ    H'{suite_hash:08X}",
        f"CPU_HZ:         .equ    {CPU_HZ}",
        "",
        "; ---- timing.s, the harness ----",
        harness,
        "; ---- end of timing.s ----",
        "",
        "; The kernels. kdispatch (in the harness) is CASEW ktable[R7:W]; each kernel runs its",
        "; setup, then its body U times a loop, cur_l loops, then returns to kernel_done.",
        "        .align  2",
        "ktable:",
    ]
    out += [f"        .word   case_{n} - kdispatch    ; {name}" for n, name in enumerate(case_names)]
    for n, case in enumerate(cases.values()):
        body = [line.strip() for line in case.body.splitlines() if line.strip()]
        out += ["", f"; {case.name}: {case.title}", f"case_{n}:", "        MOVD    cur_l, R7"]
        out += [f"        {line.strip()}" for line in case.setup.splitlines() if line.strip()]
        if case.align is not None:
            out += [f"        BR      case_{n}_loop", f"        .align  4, {case.align}"]
        out += [f"case_{n}_loop:"]
        for _ in range(case.unroll):
            out += [f"        {line}" for line in body]
        out += [f"        ACBD    -1, R7, case_{n}_loop", "        BR      kernel_done"]

    out += ["", "; The rows: see timing.s for their layout.", "        .align  4", "rows:"]
    texts = []
    for row in rows:
        if row["kind"] == KIND_HEADING:
            label = f"text_{row['index']}"
            texts.append(f"{label}: .byte  '{row['text']}'")
            out += [f"        .byte   {KIND_HEADING}, 0", "        .word   0", "        .double 0",
                    f"        .double {label}, {len(row['text'])}, 0, 0, 0, 0, 0",
                    "        .word   0, 0", "        .double 0, 0, 0, 0, 0, 0, 0, 0",
                    "        .double 0, 0"]
            continue
        case = cases[row["case"]]
        if row["kind"] == KIND_MEASURE:
            regs, words, register, a, b = row["registers"], row["f_words"], 0, 0, 0
        else:
            source = rows[row["a"]]
            regs, words = source["registers"], source["f_words"]
            register, a, b = row["register"], row["a"], row["b"]
        out += [
            f"        .byte   {row['kind']}, {register}       ; row {row['index']}: {row['case']}",
            f"        .word   {case_names.index(row['case'])}",
            f"        .double {row['loops']}",
            "        .double " + ", ".join(_word(v) for v in regs),
            f"        .word   {a}, {b}",
            "        .double " + ", ".join(_word(v) for v in words),
            f"        .byte   {case.fpu}, {case.unroll}, 0, 0",
            "        .double 0",
        ]
    out += ["", *texts, "", f"suite_title:    .byte   '{probe.title}'", "suite_title_end:", "",
            f"; The results: a header, then one record per row. Saved as {probe.results_name}.",
            "        .align  4",
            "results:",
            f"        .byte   '{probe.magic.decode()}'",
            f"        .word   {FORMAT_VERSION}, {RECORD_SIZE}",
            f"        .double {len(rows)}, H'{suite_hash:08X}",
            f"        .blkb   {HEADER_SIZE - 16}",
            f"        .blkb   {len(rows) * RECORD_SIZE}",
            "results_end:", ""]
    return Generated("\n".join(out), manifest, suite_hash)


ROW_OVERHEAD_SECONDS = 0.5     # per row, mostly saving the progress file: from Elliot's PROBE2 run
                               # (1 h 10 min, saving to an Econet file server). A floppy disc is
                               # far slower: MAME's takes about 7 s a row.


def estimated_seconds(manifest: dict, cases: dict[str, Case]) -> float:
    """A rough run time at CPU_HZ, counting every bisection at its longest. Each row also
    costs about ROW_OVERHEAD_SECONDS, most of it in saving the progress file to disc first."""
    total = 0.0
    for row in manifest["rows"]:
        if row["kind"] == KIND_HEADING:
            continue
        case = cases[row["case"]]
        kernel = row["loops"] * case.unroll * (case.cycles + 2) / CPU_HZ + 0.03
        total += kernel * (32 if row["kind"] == KIND_BISECT else 1) + ROW_OVERHEAD_SECONDS
    return total
