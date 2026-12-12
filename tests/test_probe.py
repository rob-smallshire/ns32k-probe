import struct
import zipfile

import pytest
from click.testing import CliRunner

from ns32k_probe.build import build
from ns32k_probe.cli import main
from ns32k_probe.generate import generate
from ns32k_probe.model import HEADER_SIZE, RECORD_SIZE, TRAPS
from ns32k_probe.report import compare, report
from ns32k_probe.results import ResultsError, judge, load, parse
from ns32k_probe.suite import GROUPS


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return build(tmp_path_factory.mktemp("build"))


@pytest.fixture(scope="module")
def manifest():
    return generate(GROUPS).manifest


def synthetic(manifest, outcome):
    """A RESULTS file as the probe would write it, with `outcome(test)` giving each record's
    (status, trap name or None, registers, psr)."""
    count = len(manifest["tests"])
    header = bytearray(HEADER_SIZE)
    header[:4] = b"NSPR"
    struct.pack_into("<HHIIII", header, 4, 1, RECORD_SIZE, count, manifest["hash"], 1, 1)
    struct.pack_into("<6I", header, 76, 0xFFE64, 0x200, 1, 0x100, 0xFF9BC, 3)
    body = bytearray()
    for test in manifest["tests"]:
        status, trap, registers, psr = outcome(test)
        record = bytearray(RECORD_SIZE)
        record[0] = status
        record[1] = TRAPS.index(trap) if trap else 0xFF
        record[2] = ord(".")
        struct.pack_into("<8I", record, 12, *registers)
        struct.pack_into("<H", record, 44, psr)
        record[84:116] = bytes.fromhex(test["sandbox"])
        body += record
    return bytes(header + body)


def as_documented(test):
    """The outcome each test's expectation describes; tests without one leave registers as
    they were."""
    expect = test["expect"]
    registers = list(test["registers"])
    psr = 0x0A00 | test["flags"]
    if expect is None:
        return 2, None, registers, psr
    if expect["trap"]:
        return 3, expect["trap"], registers, psr
    for n, value in expect["registers"].items():
        registers[int(n)] = value
    bits = {"C": 0, "L": 2, "F": 5, "Z": 6, "N": 7}
    for name, value in expect["flags"].items():
        psr = psr | (1 << bits[name]) if value else psr & ~(1 << bits[name])
    return 2, None, registers, psr


def test_build_assembles(built):
    assert built.test_count == sum(len(g.tests) for g in GROUPS)
    assert built.load_address == 0x1000
    assert built.binary_filepath.read_bytes()[:1] == b"\xEA"      # BR main
    with zipfile.ZipFile(built.zip_filepath) as archive:
        assert [i.filename for i in archive.infolist()] == ["PROBE"]


def test_ssd_boots_probe(built):
    from oaknut.dfs import DFS
    with DFS.from_file(built.ssd_filepath, read_only=True) as dfs:
        assert int(dfs.boot_option) == 3
        assert (dfs.root / "$" / "!BOOT").read_bytes() == b"*RUN PROBE\r"
        probe = dfs.root / "$" / "PROBE"
        assert probe.read_bytes() == built.binary_filepath.read_bytes()
        assert (probe.stat().load_address, probe.stat().exec_address) == (0x1000, 0x1000)


def test_results_template_is_in_the_binary(built):
    image = built.binary_filepath.read_bytes()
    offset = image.index(b"NSPR")
    count, suite_hash = struct.unpack_from("<II", image, offset + 8)
    assert (count, suite_hash) == (built.test_count, built.suite_hash)
    assert len(image) - offset >= HEADER_SIZE + count * RECORD_SIZE


def test_the_hash_is_stable(manifest):
    assert generate(GROUPS).manifest["hash"] == manifest["hash"]


def test_documented_outcomes_are_judged_as_expected(manifest):
    results = parse(synthetic(manifest, as_documented))
    for test, record in zip(manifest["tests"], results.records):
        verdict = judge(test, record)
        if test["expect"] is None:
            assert verdict.kind == "observed"
        elif test["expect"]["f_same"] or test["expect"]["sandbox"]:
            continue    # the synthetic file has no F registers and an unchanged sandbox
        else:
            assert verdict.kind == "as expected", (test["id"], verdict.differences)


def test_a_missing_trap_is_reported(manifest):
    results = parse(synthetic(manifest, lambda t: (2, None, t["registers"], 0x0A00)))
    index = next(t["index"] for t in manifest["tests"] if t["id"] == "traps.bpt")
    verdict = judge(manifest["tests"][index], results.records[index])
    assert verdict.differences == ("no trap, expected BPT",)


def test_report_and_compare(manifest):
    a = parse(synthetic(manifest, as_documented))
    b = parse(synthetic(manifest, lambda t: (2, None, t["registers"], 0x0A00)))
    text = report(a, manifest)
    assert "Pandora version 2.00" in text and "traps.bpt" in text
    assert "A: trapped BPT; B: completed" in compare(a, b, manifest, "A", "B")


def test_parse_rejects_other_files():
    with pytest.raises(ResultsError):
        parse(b"not results" * 30)


def test_report_reads_a_raw_results_file(manifest, tmp_path):
    results_filepath = tmp_path / "RESULTS"
    results_filepath.write_bytes(synthetic(manifest, as_documented))
    assert load(results_filepath).count == len(manifest["tests"])
    outcome = CliRunner().invoke(main, ["report", str(results_filepath)])
    assert outcome.exit_code == 0, outcome.output
    assert "Summary:" in outcome.output
