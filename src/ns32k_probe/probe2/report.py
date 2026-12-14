"""Timing probe reports: cycles per instruction, sweeps as tables, and the thresholds found."""
from __future__ import annotations

from ns32k_probe.probe2.model import KIND_BISECT, KIND_HEADING, KIND_MEASURE, UNROLL, register_name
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
