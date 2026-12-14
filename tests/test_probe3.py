"""PROBE3: the shared timing harness with PROBE3's names, unroll, alignment and set-up."""
import struct
import zipfile

import pytest
from click.testing import CliRunner

from ns32k_probe.build import build3
from ns32k_probe.cli import main
from ns32k_probe.probe2.generate import generate, harness_text
from ns32k_probe.probe2.model import (
    HEADER_SIZE,
    KIND_HEADING,
    PROBE2,
    PROBE3,
    RECORD_SIZE,
    Case,
    Group,
    Measure,
)
from ns32k_probe.probe2.report import report
from ns32k_probe.probe2.results import parse
from ns32k_probe.probe2.suite3 import CASES, GROUPS
from ns32k_probe.results import ResultsError

P16 = 500
CPU_HZ = 6_000_000

SMALL_CASES = {c.name: c for c in (
    Case("e1", "", 0, baseline=None, unroll=1, align=0, title="the loop alone, 1 a loop"),
    Case("nop1", "NOP", 3, baseline="e1", unroll=1, align=0, title="NOP, 1 a loop"),
    Case("e16", "", 0, baseline=None, unroll=16, align=2, title="the loop alone, 16 a loop"),
    Case("nop16", "NOP", 3, baseline="e16", unroll=16, align=2, setup="CMPD R0, R0", title="NOP, 16 a loop"),
)}
SMALL_GROUPS = (Group("unroll", "NOP by unroll", (
    Measure("e1"), Measure("nop1"), Measure("e16"), Measure("nop16"),
)),)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return build3(tmp_path_factory.mktemp("build3"), only={"loss"})


@pytest.fixture(scope="module")
def small():
    return generate(SMALL_CASES, SMALL_GROUPS, PROBE3)


def m_for(cycles: float, loops: int, unroll: int) -> int:
    return round(cycles * unroll * loops * P16 / (0.01 * CPU_HZ))


def synthetic(manifest, cycles_for) -> bytes:
    rows = manifest["rows"]
    header = bytearray(HEADER_SIZE)
    header[:4] = b"NSP3"
    struct.pack_into("<HHIIII", header, 4, 1, RECORD_SIZE, len(rows), manifest["hash"], 1, 1)
    struct.pack_into("<III", header, 100, P16, P16, CPU_HZ)
    body = bytearray()
    for row in rows:
        record = bytearray(RECORD_SIZE)
        if row["kind"] != KIND_HEADING:
            record[0], record[2] = 2, ord(".")
            m = m_for(cycles_for(row), row["loops"], row["unroll"])
            ticks = m // P16 + 1
            spins = round((ticks * P16 - m) / 16)
            struct.pack_into("<III", record, 4, ticks, spins, ticks * P16 - 16 * spins)
        body += record
    return bytes(header + body)


def test_the_build_assembles_with_probe3s_names(built):
    assert built.binary_filepath.name == "PROBE3"
    assert built.ssd_filepath.name == "probe3.ssd"
    assert built.manifest_filepath.name == f"manifest3-{built.suite_hash:08X}.json"
    with zipfile.ZipFile(built.zip_filepath) as archive:
        assert [i.filename for i in archive.infolist()] == ["PROBE3"]
    image = built.binary_filepath.read_bytes()
    assert b"RESULT3" in image and b"RUN3" in image and b"NSP3" in image
    assert b"RESULT2" not in image


def test_the_whole_catalogue_generates_within_a_reasonable_time():
    generated = generate(CASES, GROUPS, PROBE3)
    assert "{{" not in generated.source
    assert len(generated.manifest["rows"]) > 500
    names = {g.name for g in GROUPS}
    assert {"loss", "unroll", "align", "queue", "branch", "modes", "memops"} <= names


def test_the_harness_takes_each_probes_names():
    assert "'RESULT2'" in harness_text(PROBE2) and "'NSP2'" in harness_text(PROBE2)
    assert "'RESULT3'" in harness_text(PROBE3) and "'RUN3'" in harness_text(PROBE3)


def test_unroll_alignment_and_setup_reach_the_source_and_rows(small):
    source = small.source
    assert "        .align  4, 2" in source
    assert "        CMPD R0, R0" in source
    nop16 = source[source.index("; nop16: "):]
    nop16 = nop16[:nop16.index("BR      kernel_done")]
    assert nop16.count("        NOP") == 16
    units = {r["case"]: r["unroll"] for r in small.manifest["rows"] if r.get("case")}
    assert units == {"e1": 1, "nop1": 1, "e16": 16, "nop16": 16}


def test_the_report_divides_by_each_rows_unroll(small):
    cycles = {"e1": 20.0, "nop1": 23.0, "e16": 1.25, "nop16": 4.0}
    text = report(parse(synthetic(small.manifest, lambda r: cycles[r["case"]])), small.manifest)
    assert "NOP, 1 a loop" in text and "3.00 cycles" in text
    assert "2.75 cycles" in text
    assert text.startswith("NS32000 timing probe (PROBE3) results")


@pytest.mark.parametrize("cases, message", [
    ({"e": Case("e", "", 0, baseline=None, unroll=1), "n": Case("n", "NOP", 3, baseline="e")},
     "different unroll"),
    ({"e": Case("e", "", 0, baseline=None, align=1), "n": Case("n", "NOP", 3, baseline="e", align=0)},
     "different unroll or alignment"),
    ({"e": Case("e", "", 0, baseline=None), "n": Case("n", "NOP", 3, baseline="e", unroll=0)},
     "unroll must be"),
    ({"e": Case("e", "", 0, baseline=None), "n": Case("n", "NOP", 3, baseline="e", setup="MOVD R7, R0")},
     "R7"),
])
def test_bad_cases_are_refused(cases, message):
    with pytest.raises(ValueError, match=message):
        generate(cases, (Group("g", "g", (Measure("e"), Measure("n"))),), PROBE3)


def test_a_baseline_must_be_measured():
    cases = {"e": Case("e", "", 0, baseline=None), "n": Case("n", "NOP", 3, baseline="e")}
    with pytest.raises(ValueError, match="never measured"):
        generate(cases, (Group("g", "g", (Measure("n"),)),), PROBE3)


def test_parse_knows_both_probes_and_refuses_others(small):
    data = synthetic(small.manifest, lambda r: 1.0)
    assert parse(data).probe is PROBE3
    with pytest.raises(ResultsError, match="'NSP2' nor 'NSP3'"):
        parse(b"NSPX" + data[4:])


def test_the_cli_reports_result3_with_the_manifest_beside_it(tmp_path, small):
    import json
    (tmp_path / "RESULT3").write_bytes(synthetic(small.manifest, lambda r: 2.0))
    (tmp_path / f"manifest3-{small.suite_hash:08X}.json").write_text(json.dumps(small.manifest))
    result = CliRunner().invoke(main, ["report", str(tmp_path / "RESULT3")])
    assert result.exit_code == 0, result.output
    assert "(PROBE3) results" in result.output


def test_the_finer_calibration_is_preferred_when_present(small):
    from ns32k_probe.probe2.results import Timing
    data = bytearray(synthetic(small.manifest, lambda r: 1.0))
    coarse = parse(bytes(data))
    assert coarse.reads_per_tick == P16 / 16
    struct.pack_into("<II", data, 112, 8020, 8024)          # 31.33 reads a tick, not 31.25
    fine = parse(bytes(data))
    assert fine.p256 == 8022 and fine.reads_per_tick == 8022 / 256
    timing = Timing(fine, CPU_HZ)
    assert timing.measured_seconds(100, 0) == 1.0
    assert abs(timing.measured_seconds(100, 313) - (100 - 313 * 256 / 8022) * 0.01) < 1e-12
    assert ", 8020 and 8024 in 256" in report(fine, small.manifest)
