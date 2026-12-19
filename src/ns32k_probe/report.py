"""Human-readable reports of one run, and comparisons of two."""
from __future__ import annotations

import json
from pathlib import Path

from ns32k_probe.generate import generate
from ns32k_probe.model import FLAGS, PROBE, PROBE8, TRAPS, Program
from ns32k_probe.results import Record, Results, ResultsError, judge

MARKS = {"as expected": ".", "different": "x", "observed": "?", "hung": "H", "not run": "-"}
FLAG_ORDER = ("N", "Z", "F", "L", "T", "C")


def catalogue(program: Program):
    """The present test groups of a behaviour probe."""
    if program is PROBE:
        from ns32k_probe.suite import GROUPS
    elif program is PROBE8:
        from ns32k_probe.suite8 import GROUPS
    else:
        from ns32k_probe.suite6 import GROUPS
    return GROUPS


def find_manifest(results: Results, results_filepath: Path, manifest_filepath: Path | None) -> dict:
    """The manifest of the build that wrote these results: one given, the current catalogue
    if it matches, or the manifest file beside the results."""
    if manifest_filepath is not None:
        manifest = json.loads(manifest_filepath.read_text())
    else:
        manifest = generate(catalogue(results.program), results.program).manifest
        if manifest["hash"] != results.suite_hash:
            beside = results_filepath.with_name(results.program.manifest_filename(results.suite_hash))
            if not beside.exists():
                raise ResultsError(
                    f"these results come from build {results.suite_hash:08X}, and the current "
                    f"catalogue is build {manifest['hash']:08X}; give that build's manifest with "
                    f"--manifest (it is written beside the disc as {beside.name})")
            manifest = json.loads(beside.read_text())
    if manifest["hash"] != results.suite_hash:
        raise ResultsError(f"the manifest is for build {manifest['hash']:08X}, the results for "
                           f"{results.suite_hash:08X}")
    return manifest


def _flags(psr: int) -> str:
    return "".join(name if (psr >> FLAGS[name]) & 1 else "-" for name in FLAG_ORDER)


def _describe(test: dict, record: Record) -> list[str]:
    """What the test did: changes from its starting state."""
    lines = []
    if record.trap:
        lines.append(f"trapped {record.trap} at H'{record.trap_pc:X} (PSR {record.trap_psr:04X})")
    changes = [f"R{n} {before:08X} -> {after:08X}"
               for n, (before, after) in enumerate(zip(test["registers"], record.registers))
               if before != after]
    if changes:
        lines.append("; ".join(changes))
    elif record.ran:
        lines.append("no register changed")
    if record.ran:
        lines.append(f"flags {_flags(test['flags'])} -> {_flags(record.psr)}  (PSR {record.psr:04X})")
    sandbox_before = bytes.fromhex(test["sandbox"])
    if record.ran and record.sandbox != sandbox_before:
        lines.append(f"sandbox {record.sandbox.hex(' ')}")
    if test["fpu"] and record.status == 2:
        lines.append("F0-F7 " + " ".join(f"{f:08X}" for f in record.f_registers)
                     + f"  FSR {record.fsr:08X}")
    elif test["fpu"] and record.trap == "FPU" and record.fsr:
        lines.append(f"FSR {record.fsr:08X} after the trap")
    return lines


def report(results: Results, manifest: dict) -> str:
    env = results.environment
    out = [f"{manifest['title']} results: build {results.suite_hash:08X}, {results.count} tests", ""]
    major, minor = env.pandora_version >> 8, env.pandora_version & 0xFF
    fitted = [name for bit, name in ((0, "FPU"), (1, "MMU")) if env.config >> bit & 1]
    out += [
        "Environment",
        f"  Pandora version {major}.{minor:02X} (H'{env.pandora_version:X}); configuration switches "
        f"H'{env.config:X}: {', '.join(fitted) if fitted else 'no FPU or MMU'}",
        f"  Free memory H'{env.memory_bottom:X} to H'{env.memory_top:X} (OS_BYTE &83, &84); "
        f"BBC OS version byte {env.mos_version} (OSBYTE 0)",
        f"  Runs started {env.runs}; {'finished' if env.complete else 'NOT finished'}",
        "  Entry (first run): " + " ".join(f"R{n}={v:X}" for n, v in enumerate(env.entry_registers)),
        f"    SP=H'{env.entry_sp:X} FP=H'{env.entry_fp:X} SB=H'{env.entry_sb:X} MOD=H'{env.entry_mod:X} "
        f"UPSR={env.entry_upsr:02X}; after OS_SVR PSR={env.psr_after_svr:04X}; INTBASE=H'{env.intbase:X}",
        "",
    ]
    verdicts = [judge(test, record) for test, record in zip(manifest["tests"], results.records)]
    counts = {kind: sum(v.kind == kind for v in verdicts) for kind in MARKS}
    out.append("Summary: " + ", ".join(f"{n} {kind}" for kind, n in counts.items() if n))
    for group in manifest["groups"]:
        out += ["", f"{group['name']}: {group['title']}"]
        for test, record, verdict in zip(manifest["tests"], results.records, verdicts):
            if test["group"] != group["name"]:
                continue
            issue = f"  [{test['issue']}]" if test["issue"] else ""
            out.append(f"  {MARKS[verdict.kind]} {test['id']}: {test['title']}{issue}")
            detail = list(verdict.differences)
            if verdict.kind in ("observed", "different"):
                detail += _describe(test, record)
            if verdict.kind == "different" and test["expect"]:
                detail.append(f"expected from {test['expect']['source']}")
            if test["notes"] and verdict.kind in ("observed", "different", "hung"):
                detail.append(test["notes"])
            out += [f"      {line}" for line in detail]
    return "\n".join(out) + "\n"


def compare(a: Results, b: Results, manifest: dict, a_name: str, b_name: str) -> str:
    if a.suite_hash != b.suite_hash:
        raise ResultsError(f"{a_name} is from build {a.suite_hash:08X} and {b_name} from "
                           f"{b.suite_hash:08X}: they ran different tests")
    out = [f"Comparing {a_name} (A) with {b_name} (B): build {a.suite_hash:08X}", ""]
    same = 0
    for test, ra, rb in zip(manifest["tests"], a.records, b.records):
        differences = []
        if ra.status != rb.status or ra.trap != rb.trap:
            differences.append(f"A: {_outcome(ra)}; B: {_outcome(rb)}")
        if ra.ran and rb.ran and ra.status == rb.status:
            for n, (x, y) in enumerate(zip(ra.registers, rb.registers)):
                if x != y:
                    differences.append(f"R{n}: A {x:08X}, B {y:08X}")
            if ra.psr & 0xFF != rb.psr & 0xFF:
                differences.append(f"flags: A {_flags(ra.psr)}, B {_flags(rb.psr)}")
            if ra.sandbox != rb.sandbox:
                differences.append(f"sandbox: A {ra.sandbox.hex()}, B {rb.sandbox.hex()}")
            if test["fpu"] and ra.status == 2 and (ra.f_registers != rb.f_registers or ra.fsr != rb.fsr):
                differences.append("F registers: A " + " ".join(f"{f:08X}" for f in ra.f_registers)
                                   + "; B " + " ".join(f"{f:08X}" for f in rb.f_registers))
        if differences:
            out.append(f"{test['id']}: {test['title']}")
            out += [f"    {d}" for d in differences]
        else:
            same += 1
    out.append(f"\n{same} of {len(manifest['tests'])} tests gave the same result.")
    return "\n".join(out) + "\n"


def _outcome(record: Record) -> str:
    return {0: "not run", 2: "completed", 3: f"trapped {record.trap}", 4: "hung"}.get(record.status, "?")


assert len(TRAPS) == 11
