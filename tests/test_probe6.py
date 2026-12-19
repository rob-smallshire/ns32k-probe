"""PROBE6: the second behaviour probe, and what it adds to PROBE's harness, results and report."""
import struct

import pytest
from click.testing import CliRunner

from ns32k_probe import suite
from ns32k_probe.build import build6
from ns32k_probe.cli import main
from ns32k_probe.generate import generate
from ns32k_probe.model import HEADER_SIZE, PROBE, PROBE6, RECORD_SIZE, TRAPS, Expect, Group
from ns32k_probe.model import Test as BehaviourTest
from ns32k_probe.results import judge, load, parse
from ns32k_probe.suite6 import GROUPS, format2, format3, format4, raw, three


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return build6(tmp_path_factory.mktemp("build6"))


def results_with(manifest, records=None) -> bytes:
    count = len(manifest["tests"])
    header = bytearray(HEADER_SIZE)
    header[:4] = b"NSP6"
    struct.pack_into("<HHIIII", header, 4, 1, RECORD_SIZE, count, manifest["hash"], 1, 1)
    body = bytearray()
    for test in manifest["tests"]:
        status, trap, registers, psr, sandbox = (records or {}).get(test["index"], (2, None, test["registers"], 0xA00, b""))
        record = bytearray(RECORD_SIZE)
        record[0], record[1], record[2] = status, TRAPS.index(trap) if trap else 0xFF, ord("?")
        struct.pack_into("<8I", record, 12, *registers)
        struct.pack_into("<H", record, 44, psr)
        record[84:116] = sandbox.ljust(32, b"\0")
        body += record
    return bytes(header + body)


def test_it_has_its_own_names(built):
    image = built.binary_filepath.read_bytes()
    assert built.binary_filepath.name == "PROBE6" and built.disc_filepath.name == "probe6.adl"
    assert built.manifest_filepath.name == f"manifest6-{built.suite_hash:08X}.json"
    for name in (b"RESULT6", b"RUN6", b"NSP6"):
        assert name in image
    for name in (b"RESULTS", b"RUNNING", b"NSPR", b"{{"):
        assert name not in image
    assert len(PROBE.results_name) == len(PROBE6.results_name) == 7      # the harness relies on it


def test_the_disc_has_room_for_the_results(built):
    """A 200 KB DFS disc must hold the program and, at most, one results file and the progress file."""
    assert built.size + HEADER_SIZE + built.test_count * RECORD_SIZE < 195 * 1024


def test_traps_can_reach_the_harness(built):
    """The dispatch table and its handlers must lie below H'10000: they come first in the program."""
    source = built.binary_filepath.with_name("probe6.s").read_text()
    assert source.index("vdt: ") < source.index("run_tests:")


def test_every_question_is_asked():
    from pathlib import Path
    questions = (Path(__file__).parent.parent / "QUESTIONS.md").read_text()
    groups = {g.name for g in GROUPS}
    asked = [line.split("|") for line in questions.splitlines() if line.startswith("| B")
             and "PROBE8" not in line.split("|")[-2]]
    assert len(asked) >= 12
    for cells in asked:
        names = {n.strip() for n in cells[-2].replace(";", ",").split(",")}
        assert {n for n in names if "PROBE7" not in n and n != "-"} <= groups, cells


def test_raw_encodings_agree_with_panasm():
    from panasm.assembler import Assembler
    for text, value, size in (("SPRD INTBASE, R3", format2(0b010, 0b1110, 3, 3), 2),
                              ("JUMP R3", format3(0b0100, 3, 3), 2), ("MOVW R5, R2", format4(0b0101, 5, 2, 1), 2),
                              ("ASHD R1, R2", three(0x4E, 0b0001, 1, 2, 3) & ~0x300 | 0x300, 3)):
        image = bytes(Assembler("32016").assemble_text(f".org 0\n{text}\n").image)
        assert image == value.to_bytes(size, "little"), text
    assert raw(0x1234, 2, "x") == ".byte H'34, H'12    ; x"


def test_shift_controls_are_right():
    tests = {t.id: t for g in GROUPS for t in g.tests}
    assert tests["shift.ashb.-1"].expect.registers == {0: 0xA5A5A5C9}            # H'93 / 2, signed
    assert tests["shift.lshb.-1"].expect.registers == {0: 0xA5A5A549}
    assert tests["shift.rotw.1"].expect.registers == {0: 0xA5A52643}             # H'9321, rotated
    assert tests["shift.ashd.-32"].expect is None


def test_state_at_an_expected_trap_is_checked():
    """Division by zero should leave its operands and the flags alone."""
    manifest = generate(GROUPS, PROBE6).manifest
    test = next(t for t in manifest["tests"] if t["id"] == "divd.zero")
    good, psr = test["registers"], 0xA00 | test["flags"]
    spoilt = [1, *good[1:]]
    for registers, flags, kind in ((good, psr, "as expected"), (spoilt, psr, "different"), (good, 0xA00, "different")):
        results = parse(results_with(manifest, {test["index"]: (3, "DVZ", registers, flags, b"")}))
        assert judge(test, results.records[test["index"]]).kind == kind
    results = parse(results_with(manifest))
    assert judge(test, results.records[test["index"]]).differences == ("no trap, expected DVZ",)


def test_results_are_recognised_and_reported(built, tmp_path):
    manifest = generate(GROUPS, PROBE6).manifest
    results_filepath = tmp_path / "RESULT6"
    results_filepath.write_bytes(results_with(manifest))
    assert load(results_filepath).program is PROBE6
    outcome = CliRunner().invoke(main, ["report", str(results_filepath)])
    assert outcome.exit_code == 0, outcome.output
    assert "NS32000 behaviour probe (PROBE6)" in outcome.output


def test_a_report_finds_result6_on_a_disc(built, tmp_path):
    from oaknut.dfs import DFS
    disc_filepath = tmp_path / "run.ssd"
    disc_filepath.write_bytes(built.ssd_filepath.read_bytes())
    with DFS.from_file(disc_filepath, read_only=False) as dfs:
        (dfs.root / "$" / "RESULT6").write_bytes(results_with(generate(GROUPS, PROBE6).manifest))
    outcome = CliRunner().invoke(main, ["report", str(disc_filepath)])
    assert outcome.exit_code == 0, outcome.output


def test_the_two_behaviour_probes_differ_only_where_they_should():
    group = (Group("g", "g", (BehaviourTest("a", "a", "NOP", expect=Expect("x")),)),)
    one, six = generate(group, PROBE).source, generate(group, PROBE6).source
    assert one != six and len(one.splitlines()) == len(six.splitlines())
    assert "{{" not in one + six
    assert suite.GROUPS[0] in GROUPS                # the same controls open both


def test_results_are_saved_before_the_first_test():
    """So that a hang in the first group can be resumed, and two hangs in one group too."""
    source = generate(GROUPS, PROBE6).source
    assert source.index("BSR     save_results") < source.index("BSR     run_tests")
