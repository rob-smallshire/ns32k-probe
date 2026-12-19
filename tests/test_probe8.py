"""PROBE8, PROBE9 and PROBEA: what they add to the earlier probes."""
import re
import shutil
import struct
from pathlib import Path

import pytest

from ns32k_probe.build import build8, build9, build_a, package_together
from ns32k_probe.generate import harness_text
from ns32k_probe.model import HEADER_SIZE, PROBE6, PROBE8, RECORD_SIZE
from ns32k_probe.probe2 import model as timing
from ns32k_probe.probe2.suite9 import CASES, GROUPS as GROUPS9
from ns32k_probe.probea.report import cost, parse, report, window_clocks
from ns32k_probe.suite8 import GROUPS, _movsu

ROOM = 195 * 1024
needs_beebasm = pytest.mark.skipif(shutil.which("beebasm") is None, reason="beebasm is not installed")


@pytest.fixture(scope="module")
def built8(tmp_path_factory):
    return build8(tmp_path_factory.mktemp("build8"))


@pytest.fixture(scope="module")
def built9(tmp_path_factory):
    return build9(tmp_path_factory.mktemp("build9"))


def test_names_and_sizes(built8, built9):
    image8, image9 = built8.binary_filepath.read_bytes(), built9.binary_filepath.read_bytes()
    assert all(name in image8 for name in (b"RESULT8", b"RUN8", b"NSP8")) and b"{{" not in image8
    assert all(name in image9 for name in (b"RESULT9", b"RUN9", b"NSP9"))
    assert built8.size + HEADER_SIZE + built8.test_count * RECORD_SIZE < ROOM
    assert built9.size + timing.HEADER_SIZE + built9.row_count * timing.RECORD_SIZE < ROOM


def test_only_probe8s_harness_is_changed():
    assert "back to supervisor mode" in harness_text(PROBE8)
    assert "back to supervisor mode" not in harness_text(PROBE6)


def test_every_question_is_asked():
    questions = (Path(__file__).parent.parent / "QUESTIONS.md").read_text()
    for probe, groups in (("PROBE8", GROUPS), ("PROBE9", GROUPS9)):
        names = {g.name for g in groups}
        asked = set()
        for cell in (line.split("|")[-2] for line in questions.splitlines() if re.match(r"\| [BTP]\d", line)):
            if cell.strip().startswith(probe):
                asked |= {n.strip() for n in cell.replace(probe, "").split(",")}
        assert asked == names - {"basics"}


def test_space_instructions_are_encoded_as_panasm_does():
    from panasm.assembler import Assembler
    for op in ("MOVSU", "MOVUS"):
        for size in "BWD":
            image = bytes(Assembler("32016").assemble_text(f".org 0\n{op}{size} 0(R1), 0(R2)\n").image)
            assert _movsu(op, size, 9, 10).startswith(".byte " + ", ".join(f"H'{b:02X}" for b in image[:3]))


def test_writes_to_constants_come_last_and_never_aim_at_the_harness():
    assert [g.name for g in GROUPS[-3:]] == ["constant", "const-tos", "const-index"]
    for group in GROUPS[-3:]:
        for test in group.tests:
            before = test.code[:test.code.index("<constant>")]
            assert before.startswith("SPRD SP, R7\nBICPSRW H'800\n") and "MOVD 16(R3), R5" in before, test.id
            assert test.code.endswith("LPRD SP, R7\nMOVD R7, saved_sp\nBISPSRW H'800"), test.id


def test_conversions_fill_the_sandbox():
    for group in GROUPS:
        if group.name in ("trunc", "round"):
            for test in group.tests:
                if ".ien." not in test.id:
                    assert test.code.count("SFSR") == 8, test.id


def test_inner_loops_set_their_own_count():
    """A count set only before the timed loop would be 0 on its second pass, and then go through 2^32."""
    for case in CASES.values():
        if "ACBD" in case.body:
            assert re.match(r"MOVD R[45], R2\n", case.body), case.name


def test_trap_kernels_give_pandora_its_table_back():
    for case in CASES.values():
        if "LPRD INTBASE, R6" in case.setup:
            assert case.teardown.endswith("LPRD INTBASE, {k}old"), case.name
            assert ("BISPSRB 2" in case.setup) == case.teardown.startswith("BICPSRB 2"), case.name


def test_handlers_are_below_64k(built9):
    listing = built9.binary_filepath.with_name("probe9.lst").read_text()
    found = re.findall(r"^([0-9A-F]{6}) .* case_\d+_(?:handler|module):", listing, re.M)
    assert found and all(int(address, 16) < 0x10000 for address in found)


def test_probea_finds_the_cost_of_an_interrupt():
    window = window_clocks(4)
    points = [(k, round((window - (k + 1) * 190) / 21.5)) for k in (4, 128, 512, 1024)]
    a_pass, an_interrupt = cost(window, points)
    assert a_pass == pytest.approx(21.5, abs=0.01) and an_interrupt == pytest.approx(190, abs=0.2)


@needs_beebasm
def test_probea_builds_and_reports(tmp_path):
    import json
    built = build_a(tmp_path)
    assert built.manifest_filepath.name == f"manifestA-{built.suite_hash:08X}.json"
    manifest = json.loads(built.manifest_filepath.read_text())
    rows = manifest["rows"]
    data = bytearray(struct.pack("<4sHHIIIIIIII", b"PRBA", 1, 32, len(rows), built.suite_hash, 1, 1, 0, 1, 0x200, 3))
    data = data.ljust(256, b"\0")
    for n, row in enumerate(rows):
        passes = round((window_clocks(4) - (row["interrupts"] + 1) * 190) / 21.5) if row["blocks"] else 0
        hung = n == len(rows) - 1
        data += struct.pack("<BBxx3i3HHHxxxxxx", 4 if hung else 2, 46, *[passes] * 3, *[row["interrupts"] + 2] * 3, 0, 0)
    text = report(parse(bytes(data), manifest), manifest)
    assert "NMI, RETT; ACBD alone: 190.0 an interrupt, 21.500 a pass" in text and "hung" in text


@needs_beebasm
def test_the_three_together(tmp_path):
    from zipfile import ZipFile
    zip_filepath, disc_filepath = package_together(tmp_path, [build8(tmp_path), build9(tmp_path), build_a(tmp_path)])
    with ZipFile(zip_filepath) as archive:
        names = {name.split(",")[0] for name in archive.namelist()}
        assert names == {"PROBE8", "PROBE9", "PROBEA", "PROBALL"}
    assert disc_filepath.stat().st_size == 640 * 1024
