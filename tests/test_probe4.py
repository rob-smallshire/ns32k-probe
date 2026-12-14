"""PROBE4: checks (code run once, its results recorded), data near a kernel, and the catalogue."""
import struct

import pytest

from ns32k_probe.build import build4
from ns32k_probe.model import FLAGS, TRAPS
from ns32k_probe.probe2.generate import generate
from ns32k_probe.probe2.model import (
    FPU_SINGLE,
    HEADER_SIZE,
    KIND_CHECK,
    KIND_HEADING,
    PROBE4,
    RECORD_SIZE,
    Case,
    Check,
    Group,
    Measure,
    Outcome,
)
from ns32k_probe.probe2.report import describe_fsr, report, verdict
from ns32k_probe.probe2.results import parse
from ns32k_probe.probe2.suite4 import CASES, GROUPS

SMALL_CASES = {c.name: c for c in (
    Case("empty", "", 0, baseline=None, title="the loop alone"),
    Case("near", "MOVD ({k}d):B, R0", 15, data=".align 4\n{k}d: .double 5", title="near"),
    Case("trunc", "TRUNCFD F1, R0", 0, baseline=None, check=True, fpu=FPU_SINGLE, title="TRUNCFD F1, R0"),
    Case("addr", "ADDR R2[R4:B], R0", 0, baseline=None, check=True, title="ADDR R2[R4:B], R0"),
)}
SMALL_GROUPS = (Group("g", "a group", (
    Measure("empty"), Measure("near"),
    Check("trunc", Outcome(fsr=0, fsr_mask=0x47, r0=3), Outcome(fsr=0x40, fsr_mask=0x40), note="3.0",
          source="UI85 [pdf 8], item 3"),
    Check("addr", Outcome(r0=1005, flags={"F": 0}), registers={2: 1000, 4: 5}),
)),)


@pytest.fixture(scope="module")
def small():
    return generate(SMALL_CASES, SMALL_GROUPS, PROBE4)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return build4(tmp_path_factory.mktemp("build4"), only={"errata-cpu"})


def results_with(manifest, records: dict[int, bytes]) -> bytes:
    """A RESULT4 with the given records (by row index); other rows done with no time."""
    rows = manifest["rows"]
    header = bytearray(HEADER_SIZE)
    header[:4] = b"NSP4"
    struct.pack_into("<HHIIII", header, 4, 1, RECORD_SIZE, len(rows), manifest["hash"], 1, 1)
    struct.pack_into("<III", header, 100, 500, 500, 6_000_000)
    body = bytearray()
    for row in rows:
        record = bytearray(RECORD_SIZE)
        if row["index"] in records:
            record[:len(records[row["index"]])] = records[row["index"]]
        elif row["kind"] != KIND_HEADING:
            record[0], record[2] = 2, ord(".")
            struct.pack_into("<III", record, 4, 1, 0, 500)
        body += record
    return bytes(header + body)


def done(fsr=0, r0=0, r1=0, f0=0, f1=0, psr=0) -> bytes:
    return bytes([2, 0, ord("."), 0]) + struct.pack("<6I", fsr, r0, r1, f0, f1, psr)


def trapped(name: str, fsr=0) -> bytes:
    return bytes([3, TRAPS.index(name), ord("T"), 0]) + struct.pack("<I", fsr)


def test_the_build_assembles_with_probe4s_names(built):
    assert built.binary_filepath.name == "PROBE4"
    assert built.manifest_filepath.name == f"manifest4-{built.suite_hash:08X}.json"
    image = built.binary_filepath.read_bytes()
    assert b"RESULT4" in image and b"RUN4" in image and b"NSP4" in image


def test_the_whole_catalogue_generates():
    generated = generate(CASES, GROUPS, PROBE4)
    rows = generated.manifest["rows"]
    checks = [r for r in rows if r["kind"] == KIND_CHECK]
    assert len(checks) > 100 and all(r["loops"] == 1 for r in checks)
    assert all(r["documented"] is not None for r in checks)
    assert "{k}" not in generated.source and "{{" not in generated.source


def test_a_check_runs_once_and_reads_the_fsr_first(small):
    source = small.source
    trunc = source[source.index("; trunc: "):source.index("; addr: ")]
    assert "ACBD" not in trunc
    lines = [line.strip() for line in trunc.splitlines()]
    body = lines.index("TRUNCFD F1, R0")
    assert lines[body + 1].startswith("SFSR") and "chk_fsr" in lines[body + 1]
    addr = source[source.index("; addr: "):source.index("; The rows")]
    assert "SFSR" not in addr and "SPRW    PSR, chk_psr" in addr
    row = next(r for r in small.manifest["rows"] if r.get("case") == "addr")
    assert row["kind"] == KIND_CHECK and row["registers"][2] == 1000


def test_data_is_placed_after_the_kernel_with_its_own_labels(small):
    source = small.source
    number = small.manifest["cases"]["near"]["number"]
    assert f"MOVD (case_{number}_d):B, R0" in source
    loop_end = source.index(f"ACBD    -1, R7, case_{number}_loop")
    assert source.index(f"case_{number}_d: .double 5") > loop_end


def test_checks_are_judged_against_the_documentation_and_the_erratum(small):
    manifest = small.manifest
    rows = {r["case"]: r for r in manifest["rows"] if r["kind"] == KIND_CHECK}
    trunc, addr = rows["trunc"], rows["addr"]
    records = {trunc["index"]: done(fsr=0, r0=3), addr["index"]: done(r0=1005)}
    results = parse(results_with(manifest, records))
    assert verdict(trunc, results.records[trunc["index"]]) == "as documented"
    assert verdict(addr, results.records[addr["index"]]) == "as documented"

    records = {trunc["index"]: done(fsr=0x46, r0=3), addr["index"]: done(r0=1006)}
    results = parse(results_with(manifest, records))
    assert verdict(trunc, results.records[trunc["index"]]) == "as the erratum says"
    assert verdict(addr, results.records[addr["index"]]) == "differs from the documentation"

    records = {addr["index"]: done(r0=1005, psr=1 << FLAGS["F"])}
    results = parse(results_with(manifest, records))
    assert verdict(addr, results.records[addr["index"]]) == "differs from the documentation"

    records = {trunc["index"]: trapped("FPU", fsr=6)}
    results = parse(results_with(manifest, records))
    assert verdict(trunc, results.records[trunc["index"]]) == "differs from the documentation"
    text = report(results, manifest)
    assert "trapped FPU; FSR H'6: TT 6 (inexact)" in text
    assert "erratum: UI85 [pdf 8], item 3" in text


def test_a_documented_trap_matches_a_trap():
    row = {"documented": Outcome(trap="FPU", fsr=1, fsr_mask=7).as_dict(), "erratum": None}
    results_row = parse(results_with({"rows": [{"index": 0, "kind": KIND_CHECK}], "hash": 0},
                                     {0: trapped("FPU", fsr=0x11)}))
    assert verdict(row, results_row.records[0]) == "as documented"


def test_describe_fsr():
    assert describe_fsr(0x46) == "H'46: TT 6 (inexact), IF"
    assert describe_fsr(0x19 | 0x80) == "H'99: TT 1 (underflow), UEN, UF, RM toward zero"


def test_checks_and_timings_cannot_be_mixed():
    with pytest.raises(ValueError, match="only a Check"):
        generate({"c": Case("c", "NOP", 0, baseline=None, check=True)}, (Group("g", "", (Measure("c"),)),))
    with pytest.raises(ValueError, match="only a Check"):
        generate({"e": Case("e", "", 0, baseline=None)}, (Group("g", "", (Check("e", Outcome()),)),))
    with pytest.raises(ValueError, match="no baseline"):
        generate({"e": Case("e", "", 0, baseline=None), "c": Case("c", "NOP", 0, baseline="e", check=True)},
                 (Group("g", "", (Measure("e"), Check("c", Outcome()))),))
