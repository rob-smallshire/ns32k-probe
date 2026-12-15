"""PROBE5: its two programs build, and its results are read correctly."""
import re
import shutil
import struct
from importlib import resources

import pytest

from ns32k_probe.build import build5
from ns32k_probe.probe5.generate import HEADER_SIZE, RECORD_SIZE, generate, host_code
from ns32k_probe.probe5.report import clean_from, parse, report
from ns32k_probe.probe5.suite import GROUPS, HEADING, LOOPS, OFFICIAL, PACED, SWEEP_REPS, WAITS
from ns32k_probe.results import ResultsError

needs_beebasm = pytest.mark.skipif(shutil.which("beebasm") is None, reason="beebasm is not installed")
MANIFEST_HASH = 0x12345678


def manifest_rows():
    rows = []
    for group in GROUPS:
        rows.append({"group": group.name, "title": group.title, "kind": HEADING})
        rows += [{"group": group.name, "title": r.title, "kind": r.kind, "reg": r.reg, "wait": r.wait,
                  "pages": r.pages, "reps": r.reps, "aux": r.aux, "kernel": r.kernel,
                  "receives": r.receives, "count": r.count} for r in group.rows]
    return rows


def results_file(answer):
    """RESULT5 with each row's (status, wrong, moved, times) from answer(row)."""
    rows = manifest_rows()
    data = bytearray(b"PRB5" + struct.pack("<HHIIIIIIII", 1, RECORD_SIZE, len(rows), MANIFEST_HASH, 1, 1,
                                           0, 1, 0x200, 1))
    data += bytes(HEADER_SIZE - len(data))
    for row in rows:
        status, wrong, moved, times = (2, 0, 0, []) if row["kind"] == HEADING else answer(row)
        data += struct.pack("<BBHi6I", status, ord("."), wrong, moved, *(list(times) + [0] * 6)[:6])
    return bytes(data), {"hash": MANIFEST_HASH, "rows": rows}


def test_waits_fit_the_clock_slide():
    source = resources.files("ns32k_probe").joinpath("data", "tubehost.6502").read_text()
    slide = int(re.search(r"^SLIDE = (\d+)", source, re.M)[1])
    assert sorted(WAITS) == list(range(slide))


def test_sweeps_go_from_slow_to_fast_and_are_marked_for_the_harness():
    for group in GROUPS:
        waits = [row.wait for row in group.rows if row.reps == SWEEP_REPS]
        if waits:
            assert len(waits) == len(group.rows)
            assert waits == sorted(waits, reverse=True)
            assert {row.kind for row in group.rows} <= {OFFICIAL, PACED}


def test_rows_have_room_for_their_times():
    assert all(1 <= row.reps <= 6 for group in GROUPS for row in group.rows)


def test_clean_from_needs_every_longer_wait_to_be_clean():
    assert clean_from([(3, 0), (2, 0), (1, 5), (0, 0)]) == 2
    assert clean_from([(3, 1), (2, 0)]) is None


def test_report_finds_the_threshold():
    def answer(row):
        if row["kind"] in (OFFICIAL, PACED):
            turn = LOOPS[row["reg"]][0] + row["wait"]
            return 2, 0 if turn >= 48 else 9, 256, [5000] * row["reps"]
        return 2, 0, 0, [1000 * row["pages"]] * row["reps"]
    data, manifest = results_file(answer)
    text = report(parse(data, manifest), manifest)
    assert "right from 48 host cycles (24.0 us) a byte: 24.00 us a byte" in text
    assert "right from 48 host cycles (24.0 us) a pair: 12.00 us a byte" in text
    assert "R1 to the BBC              3.91 us a byte" in text      # 3000 us for 768 bytes


def test_report_copes_with_hung_and_skipped_rows_and_overrun_timers():
    def answer(row):
        if row["kind"] in (OFFICIAL, PACED):
            return (4 if row["reg"] == 0 else 5 if row["wait"] < 50 else 2), 0, 0, [5000] * row["reps"]
        return 2, 0, 0, [0xFFFFFFFF] * row["reps"]
    data, manifest = results_file(answer)
    text = report(parse(data, manifest), manifest)
    assert "DID NOT FINISH" in text
    assert "not timed" in text
    assert "the sweep stopped" in text


def test_parse_rejects_other_files():
    with pytest.raises(ResultsError):
        parse(b"NOPE" + bytes(300), {"rows": []})


@needs_beebasm
def test_host_code_fits_below_the_screen_with_its_buffers():
    assert len(host_code()) + 0x400 <= 0x1000           # &2000 to &3000


@needs_beebasm
def test_host_pattern_matches_the_32016s():
    assert host_code()[-256:] == bytes((n * 167 + 13) & 0xFF for n in range(256))


@needs_beebasm
def test_build_holds_the_host_code_and_every_row(tmp_path):
    built = build5(tmp_path)
    image = built.binary_filepath.read_bytes()
    assert host_code() in image
    _source, manifest = generate()
    assert built.row_count == len(manifest["rows"])
    assert manifest["hash"] == built.suite_hash
    assert built.disc_filepath.exists() and built.ssd_filepath.exists() and built.zip_filepath.exists()
