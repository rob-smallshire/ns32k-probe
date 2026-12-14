"""PROBE2: the timing catalogue, the program, and reading and reporting its results."""
import struct
import zipfile

import pytest
from click.testing import CliRunner

from ns32k_probe.build import build2
from ns32k_probe.cli import main
from ns32k_probe.probe2.generate import generate
from ns32k_probe.probe2.model import (
    HEADER_SIZE,
    KIND_BISECT,
    KIND_HEADING,
    KIND_MEASURE,
    RECORD_SIZE,
    Case,
    Group,
    Measure,
    Sweep,
)
from ns32k_probe.probe2.report import report
from ns32k_probe.probe2.results import parse, signed
from ns32k_probe.probe2.suite import CASES, GROUPS
from ns32k_probe.results import ResultsError

P16 = 500           # clock reads in 16 ticks
CPU_HZ = 6_000_000

# A small catalogue: the loop, a baseline, and a multiply swept over bit lengths 0, 1, 3, 7.
SMALL_CASES = {c.name: c for c in (
    Case("empty", "", 0, baseline=None, title="the loop alone"),
    Case("base-r2", "MOVD R2, R0", 3, title="baseline"),
    Case("muld", "MOVD R2, R0\nMULD R1, R0", 80, baseline="base-r2", title="MULD R1, R0"),
)}
SMALL_GROUPS = (Group("multiply", "MULD by multiplier", (
    Measure("empty"),
    Measure("base-r2", {2: 5}),
    Sweep("muld", 1, (0, 1, 3, 7), {2: 5}, bisect=True, note="multiplier R1"),
)),)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return build2(tmp_path_factory.mktemp("build2"), only={"method"})


@pytest.fixture(scope="module")
def small():
    return generate(SMALL_CASES, SMALL_GROUPS).manifest


def m_for(cycles: float, loops: int) -> int:
    """The M the program records for a kernel of `cycles` per body, `loops` loops."""
    return round(cycles * 8 * loops * P16 / (0.01 * CPU_HZ))


def measurement(m: int) -> bytes:
    """A measurement's ticks, spins and M, consistent with each other, for an M of about `m`:
    M = ticks * P16 - 16 * spins."""
    ticks = m // P16 + 1
    spins = round((ticks * P16 - m) / 16)
    return struct.pack("<III", ticks, spins, ticks * P16 - 16 * spins)


def synthetic(manifest, record_for):
    """A RESULT2 file as the program would write it; `record_for(row)` gives each row's
    record bytes after the status byte, or None for a row not run."""
    rows = manifest["rows"]
    header = bytearray(HEADER_SIZE)
    header[:4] = b"NSP2"
    struct.pack_into("<HHIIII", header, 4, 1, RECORD_SIZE, len(rows), manifest["hash"], 1, 1)
    struct.pack_into("<II", header, 80, 0x200, 1)
    struct.pack_into("<III", header, 100, P16, P16, CPU_HZ)
    body = bytearray()
    for row in rows:
        record = bytearray(RECORD_SIZE)
        filled = record_for(row)
        if filled is not None:
            record[0] = 2
            record[1:1 + len(filled)] = filled
        body += record
    return bytes(header + body)


def muld_cycles(multiplier: int) -> int:
    """A made-up rule for the synthetic results: 40 cycles, 10 more from multiplier 2 up."""
    return 40 + (10 if multiplier >= 2 else 0)


def plausible(manifest):
    """Records for the small catalogue: whole cycle counts, and the threshold between 1 and 3
    found at 2."""
    rows = manifest["rows"]

    def record_for(row):
        if row["kind"] == KIND_HEADING:
            return None
        if row["kind"] == KIND_MEASURE:
            cycles = {"empty": 2, "base-r2": 5}.get(row["case"])
            if cycles is None:
                cycles = 5 + muld_cycles(row["value"])
            return b"\x00." + b"\x00" + measurement(m_for(cycles, row["loops"]))
        a, b = rows[row["a"]]["value"], rows[row["b"]]["value"]
        lo_m = m_for(5 + muld_cycles(a), row["loops"])
        hi_m = m_for(5 + muld_cycles(b), row["loops"])
        if lo_m == hi_m:
            return b"\x00-\x00" + struct.pack("<7I", lo_m, hi_m, 0, 0, a, b, 0)
        return b"\x00b\x00" + struct.pack("<7I", lo_m, hi_m, 0, 0, 1, 2, 1)
    return record_for


def test_build_assembles(built):
    assert built.row_count == 1 + len(next(g for g in GROUPS if g.name == "method").items)
    assert built.binary_filepath.read_bytes()[:1] == b"\xEA"      # BR main
    with zipfile.ZipFile(built.zip_filepath) as archive:
        assert [i.filename for i in archive.infolist()] == ["PROBE2"]


def test_ssd_boots_probe2(built):
    from oaknut.dfs import DFS
    with DFS.from_file(built.ssd_filepath, read_only=True) as dfs:
        assert (dfs.root / "$" / "!BOOT").read_bytes() == b"*RUN PROBE2\r"
        assert (dfs.root / "$" / "PROBE2").read_bytes() == built.binary_filepath.read_bytes()


def test_results_template_is_in_the_binary(built):
    image = built.binary_filepath.read_bytes()
    offset = image.index(b"NSP2")
    count, suite_hash = struct.unpack_from("<II", image, offset + 8)
    assert (count, suite_hash) == (built.row_count, built.suite_hash)
    assert len(image) - offset == HEADER_SIZE + count * RECORD_SIZE


def test_the_whole_catalogue_generates_and_its_hash_is_stable():
    first, second = generate(CASES, GROUPS), generate(CASES, GROUPS)
    assert first.suite_hash == second.suite_hash
    assert first.source == second.source


def test_bisections_go_between_neighbours_more_than_one_apart(small):
    rows = small["rows"]
    bisects = [r for r in rows if r["kind"] == KIND_BISECT]
    pairs = [(rows[b["a"]]["value"], rows[b["b"]]["value"]) for b in bisects]
    assert pairs == [(1, 3), (3, 7)]                # 0 and 1 are adjacent: nothing between
    assert all(b["register"] == 1 and b["loops"] == rows[b["a"]]["loops"] for b in bisects)


def test_swept_rows_carry_their_value_and_the_other_registers(small):
    sweep = [r for r in small["rows"] if r["kind"] == KIND_MEASURE and r["sweep"] is not None]
    assert [r["registers"][1] for r in sweep] == [0, 1, 3, 7]
    assert all(r["registers"][2] == 5 for r in sweep)


@pytest.mark.parametrize("case, message", [
    (Case("bad", "MOVD R7, R0", 3), "R7 is the loop counter"),
    (Case("bad", "NOP", 3, baseline="missing"), "no baseline case missing"),
])
def test_bad_cases_are_refused(case, message):
    cases = dict(SMALL_CASES, bad=case)
    with pytest.raises(ValueError, match=message):
        generate(cases, (Group("g", "g", (Measure("bad"),)),))


def test_bisected_values_must_rise():
    groups = (Group("g", "g", (Measure("empty"), Measure("base-r2"), Sweep("muld", 1, (3, 1), bisect=True))),)
    with pytest.raises(ValueError, match="must rise"):
        generate(SMALL_CASES, groups)


def test_report_gives_cycles_net_of_the_baseline_and_the_threshold(small):
    results = parse(synthetic(small, plausible(small)))
    assert results.complete and results.p16 == P16
    text = report(results, small)
    lines = text.splitlines()
    assert any(l.startswith("the loop alone") and " 2.00 cycles" in l for l in lines)
    values = {l.split()[0]: l for l in lines if l.lstrip().startswith("H'") and "cycles" in l}
    assert "40.00 cycles" in values["H'0"] and "40.00 cycles" in values["H'1"]
    assert "50.00 cycles" in values["H'3"] and "50.00 cycles" in values["H'7"]
    assert "between H'1 and H'3: changes from H'1 to H'2 (+10.00 cycles" in text
    assert "between H'3 and H'7" not in text      # no change there: nothing to report


def test_a_threshold_where_the_time_falls_is_reported_as_a_fall(small):
    """Elliot's QUOD results fell by 1.4 cycles at some thresholds; the report once gave
    about -10 million, by sign-extending a difference that was already negative."""
    def falling(multiplier):
        return 50 - (10 if multiplier >= 2 else 0)

    def record_for(row):
        if row["kind"] == KIND_BISECT:
            a, b = small["rows"][row["a"]]["value"], small["rows"][row["b"]]["value"]
            lo_m = m_for(5 + falling(a), row["loops"])
            hi_m = m_for(5 + falling(b), row["loops"])
            mark = b"b" if lo_m != hi_m else b"-"
            return b"\x00" + mark + b"\x00" + struct.pack("<7I", lo_m, hi_m, 0, 0, 1, 2, 1)
        return plausible(small)(row)

    text = report(parse(synthetic(small, record_for)), small)
    assert "between H'1 and H'3: changes from H'1 to H'2 (-10.00 cycles" in text


def test_signed_accepts_words_and_negative_ints():
    assert signed(0xFFFFFFFF) == -1 and signed(-585) == -585 and signed(5) == 5


def test_a_trapped_row_and_an_unfinished_run_are_reported(small):
    def record_for(row):
        if row["kind"] == KIND_MEASURE and row.get("value") == 7:
            return None
        return plausible(small)(row)
    data = bytearray(synthetic(small, record_for))
    struct.pack_into("<I", data, 20, 0)             # not complete
    index = next(r["index"] for r in small["rows"] if r.get("case") == "base-r2")
    data[HEADER_SIZE + index * RECORD_SIZE] = 3     # trapped
    data[HEADER_SIZE + index * RECORD_SIZE + 1] = 0
    text = report(parse(bytes(data)), small)
    assert "NOT finished" in text and "not run" in text and "trapped" in text


def test_parse_rejects_other_files():
    with pytest.raises(ResultsError):
        parse(b"NSPR" + bytes(300))
    with pytest.raises(ResultsError, match="does not fit"):
        parse(b"NSP2" + struct.pack("<HHI", 1, RECORD_SIZE, 3) + bytes(HEADER_SIZE))


def test_the_command_line_reports_result2(small, tmp_path):
    import json
    (tmp_path / "RESULT2").write_bytes(synthetic(small, plausible(small)))
    (tmp_path / f"manifest2-{small['hash']:08X}.json").write_text(json.dumps(small))
    outcome = CliRunner().invoke(main, ["report", str(tmp_path / "RESULT2")])
    assert outcome.exit_code == 0, outcome.output
    assert "timing probe (PROBE2)" in outcome.output and "changes from H'1 to H'2" in outcome.output
