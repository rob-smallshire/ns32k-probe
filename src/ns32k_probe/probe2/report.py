"""Timing probe reports: cycles per instruction, sweeps as tables, the thresholds found, and
checks against the documentation and the errata."""
from __future__ import annotations

from ns32k_probe.model import FLAGS
from ns32k_probe.probe2.model import KIND_BISECT, KIND_CHECK, KIND_HEADING, KIND_MEASURE, UNROLL, register_name
from ns32k_probe.probe2.results import Results2, Timing, baselines, measurement_cycles, signed


def _value(row: dict) -> str:
    v = row["value"]
    return v if isinstance(v, str) else f"H'{v:X}"


def net_cycles(manifest: dict, results: Results2, cpu_hz: int) -> tuple[dict[int, float], dict[str, float]]:
    """Each measurement's cycles with its case's baseline subtracted, and each case's mean."""
    cycles = measurement_cycles(manifest, results, cpu_hz)
    base = baselines(manifest, cycles)
    cases = manifest["cases"]
    net = {}
    for index, value in cycles.items():
        baseline = cases[manifest["rows"][index]["case"]]["baseline"]
        if baseline is None:
            net[index] = value
        elif baseline in base:
            net[index] = value - base[baseline]
    return net, base


def report(results: Results2, manifest: dict, cpu_hz: int | None = None) -> str:
    cpu_hz = cpu_hz or results.cpu_hz or manifest["cpu_hz"]
    timing = Timing(results, cpu_hz)
    cycles = measurement_cycles(manifest, results, cpu_hz)
    net, base = net_cycles(manifest, results, cpu_hz)
    rows, cases = manifest["rows"], manifest["cases"]
    out = [
        f"{manifest['title']} results: build {results.suite_hash:08X}, {results.count} rows",
        f"Pandora H'{results.pandora_version:X}; configuration H'{results.config:X}; runs started "
        f"{results.runs}; {'finished' if results.complete else 'NOT finished'}",
        f"Clock: {results.p16_start} and {results.p16_end} reads in 16 ticks"
        + (f", {results.p256_start} and {results.p256_end} in 256" if results.p256 else "")
        + f" ({0.01 / results.reads_per_tick * 1e6:.0f} us a read). Cycles assume a {cpu_hz / 1e6:g} MHz CPU clock.",
        "Cycles are per execution of the instruction, after subtracting its baseline kernel.",
    ]
    sweep_rows: dict[int, list[dict]] = {}
    bisects: dict[int, list[dict]] = {}
    for row in rows:
        if row["kind"] == KIND_MEASURE and row.get("sweep") is not None:
            sweep_rows.setdefault(row["sweep"], []).append(row)
        elif row["kind"] == KIND_BISECT:
            bisects.setdefault(row["sweep"], []).append(row)

    shown: set[int] = set()
    for row in rows:
        record = results.records[row["index"]]
        if row["kind"] == KIND_HEADING:
            title = next(g["title"] for g in manifest["groups"] if g["name"] == row["group"])
            out += ["", f"== {row['group']}: {title}"]
            continue
        if row["kind"] == KIND_BISECT:
            continue
        if row["kind"] == KIND_CHECK:
            out += check_lines(row, cases[row["case"]], record)
            continue
        sweep = row.get("sweep")
        if sweep is not None:
            if sweep in shown:
                continue
            shown.add(sweep)
            first = sweep_rows[sweep][0]
            case = cases[first["case"]]
            out += ["", f"{case['title']}: {register_name(first['register'])} varied"
                    + (f" ({first['note']})" if first["note"] else "")]
            for r in sweep_rows[sweep]:
                rec = results.records[r["index"]]
                out.append(f"    {_value(r):>12}  " + _cell(rec, net.get(r["index"]), cycles.get(r["index"])))
            for b in bisects.get(sweep, []):
                rec = results.records[b["index"]]
                a_value = rows[b["a"]]["value"]
                b_value = rows[b["b"]]["value"]
                if rec.mark == "b":
                    lo, hi = rec.words[4], rec.words[5]
                    step = timing.cycles_per_execution(signed(rec.words[1]) - signed(rec.words[0]), b["loops"],
                                                       b.get("unroll", UNROLL))
                    out.append(f"    between H'{a_value:X} and H'{b_value:X}: changes from H'{lo:X} to "
                               f"H'{hi:X} ({step:+.2f} cycles, {rec.words[6]} measurement{"" if rec.words[6] == 1 else "s"})")
                elif rec.mark == "T":
                    out.append(f"    between H'{a_value:X} and H'{b_value:X}: trapped {rec.trap} at H'{rec.words[4]:X}")
            continue
        case = cases[row["case"]]
        label = case["title"] + (f" ({row['note']})" if row["note"] else "")
        out.append(f"{label:<58} " + _cell(record, net.get(row["index"]), cycles.get(row["index"])))
    return "\n".join(out) + "\n"


def _cell(record, net: float | None, raw: float | None) -> str:
    if record.status == 3:
        return f"trapped {record.trap}"
    if record.status == 4:
        return "hung"
    if not record.done or raw is None:
        return "not run"
    if net is None:
        return f"{raw:8.2f} (no baseline)"
    return f"{net:8.2f} cycles  (kernel {raw:.2f})"


FSR_BITS = (("UEN", 3), ("UF", 4), ("IEN", 5), ("IF", 6))
TT_NAMES = {0: "none", 1: "underflow", 2: "overflow", 3: "divide by zero", 4: "illegal",
            5: "invalid", 6: "inexact", 7: "reserved"}


def describe_fsr(fsr: int) -> str:
    """The FSR's trap type, its flag and enable bits that are set, and its rounding mode."""
    bits = [name for name, bit in FSR_BITS if fsr >> bit & 1]
    rm = ("nearest", "toward zero", "toward +inf", "toward -inf")[fsr >> 7 & 3]
    return f"H'{fsr:X}: TT {fsr & 7} ({TT_NAMES[fsr & 7]})" + "".join(f", {b}" for b in bits) + \
        (f", RM {rm}" if fsr >> 7 & 3 else "")


def matches(outcome: dict, record) -> bool:
    """Whether a check's record shows `outcome` (a manifest's documented or erratum entry)."""
    if record.status == 3:
        return outcome["trap"] == record.trap and \
            record.words[0] & outcome["fsr_mask"] == outcome["fsr"] & outcome["fsr_mask"]
    if not record.done or outcome["trap"] is not None:
        return False
    fsr, r0, r1, f0, _f1, psr = record.words[:6]
    if fsr & outcome["fsr_mask"] != outcome["fsr"] & outcome["fsr_mask"]:
        return False
    for key, value in (("r0", r0), ("r1", r1), ("f0", f0)):
        if outcome[key] is not None and outcome[key] & 0xFFFFFFFF != value:
            return False
    return all(psr >> FLAGS[name] & 1 == bit for name, bit in outcome["flags"].items())


def verdict(row: dict, record) -> str:
    """'as documented', 'as the erratum says', 'differs from the documentation', or why there
    is no verdict."""
    if record.status == 4:
        return "hung"
    if record.status not in (2, 3):
        return "not run"
    if matches(row["documented"], record):
        return "as documented"
    if row.get("erratum") and matches(row["erratum"], record):
        return "as the erratum says"
    return "differs from the documentation"


def check_lines(row: dict, case: dict, record) -> list[str]:
    label = case["title"] + (f" ({row['note']})" if row["note"] else "")
    lines = [f"{label:<58} {verdict(row, record)}"]
    if record.status == 3:
        lines.append(f"    trapped {record.trap}" + (f"; FSR {describe_fsr(record.words[0])}" if case["fpu"] else ""))
    elif record.done:
        fsr, r0, r1, f0, f1, psr = record.words[:6]
        flags = "".join(name for name in ("C", "F", "Z", "N", "L") if psr >> FLAGS[name] & 1) or "none"
        parts = [f"R0 H'{r0:X}", f"R1 H'{r1:X}", f"flags {flags}"]
        if case["fpu"]:
            parts = [f"FSR {describe_fsr(fsr)}"] + parts + [f"F0 H'{f0:X}", f"F1 H'{f1:X}"]
        lines.append("    " + "; ".join(parts))
    if row.get("source"):
        lines.append(f"    erratum: {row['source']}")
    return lines
