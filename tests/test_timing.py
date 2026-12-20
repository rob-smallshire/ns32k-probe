"""The NS32016 timing model, against the measurements and on its own."""
import struct
import subprocess
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner
from panasm.assembler import Assembler

from ns32k_probe.cli import main
from ns32k_probe.timing.bus import ACORN_32016, IDEAL_BOARD, Board, Bus
from ns32k_probe.timing.chip import Chip, UnknownInstruction, shift_clocks
from ns32k_probe.timing.events import Operand, Step
from ns32k_probe.timing.interpreter import Machine
from ns32k_probe.timing.kernels import Kernels
from ns32k_probe.timing.oracle import COLUMNS, PROBE_NUMBERS, compare, pass_clocks

RESULTS_DIRPATH = Path(__file__).parent.parent / "results"


@pytest.fixture(scope="module")
def timed():
    return compare(RESULTS_DIRPATH)


def run(source: str, tmp_path, **registers) -> tuple[Machine, list[Step]]:
    """Execute a few instructions at H'1000, up to a label named `end`."""
    source_filepath = tmp_path / "test.s"
    source_filepath.write_text("        .org H'1000\n" + source + "\nend: NOP\nbuf: .blkb 64\n")
    assembly = Assembler("32016").assemble_file(source_filepath)
    machine = Machine(assembly.image, assembly.origin)
    for name, value in registers.items():
        machine.r[int(name[1:])] = value
    end, steps = assembly.symbols["end"].value.num, []
    while machine.pc != end:
        steps.append(machine.step())
    return machine, steps


# -- the model against the hardware

def test_model_fits_the_measurements(timed):
    errors = sorted(abs(t.error) for t in timed)
    assert len(errors) == 3067
    assert sum(errors) / len(errors) < 0.006
    assert errors[len(errors) // 2] < 0.005
    assert sum(e <= 0.02 for e in errors) / len(errors) > 0.92
    assert errors[-1] < 0.13


def test_every_group_fits(timed):
    groups = {}
    for t in timed:
        groups.setdefault((t.probe, t.row["group"]), []).append(abs(t.error))
    # PROBE9's loops are the worst, because most of them are the array loop in docs/timing-model.md's known gaps
    assert max(sum(e) / len(e) for e in groups.values()) < 0.03


def test_an_srt_divider_predicts_every_division_between_registers(timed):
    """The correction is 4% of a division or more, so even one wrong prediction would show."""
    divisions = [t for t in timed if t.row["case"] in ("divf", "divl", "divide-divf", "divide-divl")]
    assert len(divisions) > 300
    for t in divisions:
        assert abs(t.error) < 0.01, (t.probe, t.row["case"])


NATIONALS_LOOP = """ABS{i} R1, R2; ADD{i} R1, R2; ADDC{i} R1, R2; ADDP{i} R3, R4; SUBP{i} R3, R4; ADDQ{i} 4, R1
ASH{i} 4, R1; LSH{i} 5, R1; ROT{i} 6, R1; AND{i} R2, R5; COM{i} R2, R1; OR{i} R2, R1; XOR{i} R2, R1; NOP; MUL{i} R5, R6"""


@pytest.mark.parametrize(("length", "without_mmu", "with_mmu"),
                         [("B", 12668, 12750), ("W", 13350, 13432), ("D", 14992, 15075)])
def test_predicts_times_that_national_published(length, without_mmu, with_mmu, tmp_path):
    """Application note 464 (1986) times 256 passes of this loop at 10 MHz without wait states, in
    microseconds. Nothing here was fitted to it. The model is 1.2 to 2.4% high."""
    body = NATIONALS_LOOP.format(i=length).replace("; ", "\n").replace("\n", "\n        ")
    setup = "\n".join(f"        MOV{length} {source}, {register}" for source, register in
                      ((0, "R0"), (9, "R3"), (9, "R4"), ("R3", "R1"), ("R3", "R2"), ("R3", "R5"), ("R3", "R6")))
    _, steps = run(f"{setup}\nloop:\n        {body}\n        {body}\n        ACBB 1, R0, loop", tmp_path)
    assert sum(step.name == "ACBi" for step in steps) == 256
    for bus_extra, published in ((0, without_mmu), (1, with_mmu)):
        chip = Chip(Board(bus_extra=bus_extra), start_address=steps[0].address)
        chip.run_all(steps)
        assert 1.01 < chip.time / 10 / published < 1.025


def test_the_bare_loop_shows_the_refresh_period(timed):
    """Seven passes of the 20-clock loop take two refreshes, 142 clocks apart in all."""
    (loop,) = [t for t in timed if t.probe == 3 and t.row["case"] == "empty-u1"]
    assert loop.measured == pytest.approx(142 / 7, abs=0.01)
    assert loop.modelled == pytest.approx(loop.measured, abs=0.02)
    assert loop.modelled_ideal == 20


@pytest.mark.parametrize("number", PROBE_NUMBERS)
def test_the_program_is_the_one_that_ran(number):
    kernels = Kernels.load(RESULTS_DIRPATH, number)
    assert struct.pack("<I", kernels.manifest["hash"]) in kernels.image
    assert kernels.addresses["hash"] == f"{kernels.manifest['hash']:08X}"


# -- the bus

def test_straight_line_fetching_takes_four_clocks_a_word():
    bus = Bus(IDEAL_BOARD)
    for _ in range(100):
        bus.take(2)
    assert bus.time == 400


def test_an_odd_start_fetches_one_byte_first():
    bus = Bus(IDEAL_BOARD, 0x1001)
    bus.take(1)
    assert bus.time == 4
    bus.take(2)
    assert bus.time == 8


def test_the_queue_holds_eight_bytes():
    bus = Bus(IDEAL_BOARD)
    bus.time = 1000
    bus.prefetch(bus.time)
    assert (bus.queued, bus.free) == (8, 16)


def test_operand_cycles_by_alignment():
    for address, size, cycles in ((0, 4, 2), (1, 4, 3), (0, 2, 1), (1, 2, 2), (1, 1, 1)):
        bus = Bus(IDEAL_BOARD)
        bus.queued = 8                      # keep prefetching out of the way
        assert bus.data(address, size) == (0, 4 * cycles)


def test_refresh_holds_a_cycle_and_restarts_the_counter():
    bus = Bus(ACORN_32016)
    assert bus.cycle(50) == 50
    assert bus.cycle(64) == 68              # asked for as a refresh starts: held for 4 clocks
    assert bus.refresh_due == 69 + 64       # the held cycle's T2 restarts the counter


def test_a_busy_bus_is_refreshed_every_71_clocks():
    """The refresh waits for T4, and holds the cycle that follows for 3 clocks."""
    bus = Bus(ACORN_32016)
    starts = [bus.cycle(0) for _ in range(1000)][100:]      # once settled
    held = [b for a, b in zip(starts, starts[1:]) if b - a > 4]
    assert {b - a for a, b in zip(starts, starts[1:])} == {4, 7}
    assert {b - a for a, b in zip(held, held[1:])} == {71}


def test_an_idle_bus_is_refreshed_every_72_clocks():
    bus = Bus(ACORN_32016)
    bus.cycle(64 + 72 * 5 + 20)
    assert bus.refresh_due == 64 + 72 * 6


def test_an_mmu_lengthens_every_bus_cycle():
    bus = Bus(Board(bus_extra=1))
    for _ in range(100):
        bus.take(2)
    assert bus.time == 500


# -- the chip

def test_shift_clocks():
    assert [shift_clocks(n) for n in (0, 1, 7, 8, 9, 23)] == [0, 1, 7, 1, 2, 9]


def test_an_unmeasured_instruction_is_refused():
    with pytest.raises(UnknownInstruction, match="RETI"):
        Chip().run(Step("RETI", 0, 1))


def test_subtract_matches_add():
    operands = (Operand("register", "read", 4), Operand("register", "rmw", 4))
    times = [pass_clocks([Step(name, 0, 2, 4, operands=operands),
                          Step("BR", 2, 1, implied=(1,), taken=True, next_address=0)], IDEAL_BOARD)
             for name in ("ADDi", "SUBi")]
    assert times[0] == times[1]


def test_the_model_needs_only_the_standard_library():
    code = ("import sys, ns32k_probe.timing.chip\n"
            "assert 'panasm' not in sys.modules\n"
            "extra = {m for m in sys.modules if m.startswith('ns32k_probe.')}\n"
            "print(*sorted(m.rsplit('.', 1)[1] for m in extra))")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.split() == ["bus", "chip", "events", "timing", "timings"]


def test_a_long_instruction_takes_longer_after_a_short_one():
    operands = (Operand("register", "read", 4), Operand("register", "rmw", 4))
    multiply, move = (Step(name, 0, size, 4, operands=operands) for name, size in (("MULi", 3), ("MOVi", 2)))
    chip = Chip(IDEAL_BOARD)
    times = [chip.run(step) for step in (multiply, multiply, move, multiply)]
    assert (times[3] - times[2]) - (times[1] - times[0]) == chip.t["long.after_short"]


# -- the interpreter

def test_interpreter_arithmetic(tmp_path):
    machine, _ = run("""        MOVD  -100, R0
        QUOD  7, R0
        MOVD  -100, R1
        MODD  7, R1
        MOVD  H'12345678, R2
        ROTD  -4, R2
        MOVD  100, R4
        MOVQD 0, R5
        DEID  7, R4
        MOVB  H'FF, buf
        MOVXBD buf, R6""", tmp_path)
    assert machine.r[:3] == [-14 & 0xFFFFFFFF, 5, 0x81234567]
    assert machine.r[4:7] == [2, 14, 0xFFFFFFFF]


def test_interpreter_describes_each_step(tmp_path):
    _, steps = run("        MOVD 1(R3)[R4:W], R0\n        BSR end", tmp_path, r3=0x2000, r4=3)
    load, call = steps
    assert load.basic == 3                  # two bytes and an index byte
    source = load.operands[0]
    assert (source.mode, source.address, source.displacements, source.scale) == ("relative", 0x2007, (1,), 2)
    assert call.taken and call.accesses == ((True, 0xFF00 - 4, 4),)


def test_interpreter_takes_shift_counts_modulo_32(tmp_path):
    machine, steps = run("""        ASHB 32, R0
        ASHD 33, R1
        ASHD -128, R2
        LSHD 127, R3""", tmp_path, r0=1, r1=1, r2=1, r3=1)
    assert machine.r[:4] == [1, 2, 1, 1 << 31]
    assert [step.facts["count"] for step in steps] == [0, 1, 0, 31]


def test_interpreter_enters_and_leaves_a_trap(tmp_path):
    machine, steps = run("""        ADDR table, R0
        LPRD INTBASE, R0
        MOVQD 0, R1
        MOVQD 7, R2
        QUOD R1, R2
        BR end
handler: ADDQD 3, 0(SP)
        RETT 0
        .align 4
module: .double 0, 0, handler, 0
table:  .blkb 24
        .word module, 0""", tmp_path)
    trap = steps[4]
    assert (trap.name, trap.facts, trap.taken) == ("QUOi", {"trap": "DVZ"}, True)
    assert [size for is_write, _, size in trap.accesses if is_write] == [2, 2, 4]
    assert [step.name for step in steps[5:]] == ["ADDQi", "RETT", "BR"]
    assert machine.r[2] == 7 and machine.procregs["SP"] == machine.stack


# -- the command

def test_model_command_exports_the_oracle(tmp_path):
    export_filepath = tmp_path / "oracle.tsv"
    result = CliRunner().invoke(main, ["model", str(RESULTS_DIRPATH), "--worst", "3",
                                       "--export", str(export_filepath)])
    assert result.exit_code == 0, result.output
    assert "3067 rows" in result.output
    lines = export_filepath.read_text().splitlines()
    assert lines[0].split("\t") == list(COLUMNS)
    assert len(lines) == 3068 and all(line.count("\t") == len(COLUMNS) - 1 for line in lines)
