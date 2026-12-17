"""PROBE7: the remaining timings, and kernels that undo their own set-up."""
import re

import pytest

from ns32k_probe.build import build7
from ns32k_probe.probe2.generate import generate
from ns32k_probe.probe2.model import HEADER_SIZE, PROBE7, RECORD_SIZE, Case, Group, Measure
from ns32k_probe.probe2.suite7 import CASES, GROUPS


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    return build7(tmp_path_factory.mktemp("build7"))


@pytest.fixture(scope="module")
def listing(built):
    return built.binary_filepath.with_name("probe7.lst").read_text()


def test_it_assembles_with_its_own_names(built):
    image = built.binary_filepath.read_bytes()
    assert built.manifest_filepath.name == f"manifest7-{built.suite_hash:08X}.json"
    assert all(name in image for name in (b"RESULT7", b"RUN7", b"NSP7"))
    assert built.estimated_seconds < 45 * 60
    assert built.size + HEADER_SIZE + built.row_count * RECORD_SIZE < 195 * 1024


def test_trap_handlers_and_modules_are_below_64k(listing):
    """A dispatch table entry and MOD hold 16-bit addresses."""
    found = re.findall(r"^([0-9A-F]{6}) .* case_\d+_(handler|module|mod\d?|link):", listing, re.M)
    assert len(found) > 12
    assert all(int(address, 16) < 0x10000 for address, _ in found)


def test_teardown_runs_after_the_loop():
    cases = {c.name: c for c in (Case("e", "", 0, baseline=None),
                                 Case("t", "NOP", 3, baseline="e", setup="NOP ; up", teardown="NOP ; down"))}
    generated = generate(cases, (Group("g", "g", (Measure("e"), Measure("t"))),), PROBE7)
    kernel = generated.source[generated.source.index("; t: "):]
    assert kernel.index("ACBD") < kernel.index("NOP ; down") < kernel.index("BR      kernel_done")
    assert "teardown" in generated.manifest["cases"]["t"] and "teardown" not in generated.manifest["cases"]["e"]


def test_every_trap_kernel_restores_pandoras_table():
    for case in CASES.values():
        if "LPRD INTBASE, R6" in case.setup and "SPRD INTBASE, R1" in case.setup:
            assert case.teardown == "LPRD INTBASE, {k}old", case.name


def test_stack_changes_are_undone_in_every_pass():
    """Eight bodies, a million times: a push without a pop would overwrite the program."""
    for case in CASES.values():
        if re.search(r"^(SAVE|RESTORE|ENTER|EXIT)\b|\bTOS\b", case.body, re.M):
            assert "LPRD SP, R6" in case.body, case.name


def test_no_kernel_changes_the_harness_stack():
    """What lies at SP when a kernel starts is the harness's return address: a kernel may write there
    only after making room, or with SP pointing elsewhere."""
    for case in CASES.values():
        for line in case.body.splitlines():
            op, _, operands = line.partition(" ")
            if re.search(r", (TOS|\d+\(SP\))$", operands) and not op.startswith(("MOV", "CMP", "ADDR")) \
                    or re.search(r"^MOV.*, \d+\(SP\)$", line):
                assert re.search(r"ADJSPB 8|LPRD SP, R[3-5]", case.setup), case.name


def test_rows_have_distinct_labels():
    """Two rows that read the same in the report couldn't be told apart."""
    rows = [(r["group"], CASES[r["case"]].title, r["note"], r["value"])
            for r in generate(CASES, GROUPS, PROBE7).manifest["rows"] if "case" in r]
    repeated = {r for r in rows if rows.count(r) > 1 and not r[2].startswith("random")}
    assert not repeated


def test_the_guides_unmeasured_instructions_are_all_here():
    bodies = "\n".join(c.body for c in CASES.values())
    for name in ("ADDQD", "ADDCD", "SUBD", "SUBCD", "NEGD", "ABSD", "ORD", "XORD", "BICD", "COMD", "NOTD", "SEQB", "CBITIB",
                 "CMPQD", "MOVXBW", "MOVZBW", "CMPST", "SKPST", "SVC", "BPT", "FLAG", "LPRD", "SPRD", "ADJSPB", "BISPSRB",
                 "CXPD", "CVTP", "MOVSUB", "MOVUSB"):
        assert re.search(rf"\b{name}\b", bodies), name


def test_every_kernel_is_within_reach_of_the_dispatch(built, listing):
    """CASE sign-extends its offsets. PROBE7's kernels are too spread out for CASEW: the last 122 would
    have jumped backwards, out of the program."""
    address = {name: int(a, 16) for a, name in re.findall(r"([0-9A-F]{6}) +\d+ +(case_\d+|kdispatch|ktable):", listing)}
    numbers = [n for n in address if n.startswith("case_")]
    assert len(numbers) == len(CASES)
    assert max(address[n] for n in numbers) - address["kdispatch"] > 0x7FFF
    image = built.binary_filepath.read_bytes()
    load = int(built.binary_filepath.with_name("PROBE7.inf").read_text().split()[1], 16)
    for n in numbers:
        at = address["ktable"] - load + 4 * int(n[5:])
        assert int.from_bytes(image[at:at + 4], "little", signed=True) == address[n] - address["kdispatch"]


def test_a_table_out_of_reach_is_refused(tmp_path, monkeypatch):
    from ns32k_probe import build
    from ns32k_probe.probe2 import model
    narrow = model.Probe(7, offset_size="W")
    for module in (build, model):
        if hasattr(module, "PROBE7"):
            monkeypatch.setattr(module, "PROBE7", narrow)
    with pytest.raises(build.BuildError, match="122 kernels"):
        build7(tmp_path)
