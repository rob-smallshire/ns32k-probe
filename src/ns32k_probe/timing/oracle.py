"""Compare the timing model with the probes' measurements, and export both for an emulator."""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from ns32k_probe.probe2.model import CPU_HZ, UNROLL
from ns32k_probe.probe2.results import load, measurement_cycles
from ns32k_probe.timing.bus import ACORN_32016, IDEAL_BOARD, Board
from ns32k_probe.timing.chip import Chip
from ns32k_probe.timing.events import Step
from ns32k_probe.timing.kernels import Kernels

PROBE_NUMBERS = (2, 3, 4, 7, 9)
WARM_UP_PASSES = 4
MINIMUM_CLOCKS = 3000       # run for at least this long, so that refreshes average out
MINIMUM_PASSES = 8


@dataclass(frozen=True)
class Timed:
    """One measured row: CPU clocks for one pass of its kernel's loop."""
    probe: int
    row: dict
    case: dict
    addresses: dict             # the kernel's start and loop
    measured: float
    modelled: float
    modelled_ideal: float       # on a board with no refresh

    @property
    def error(self) -> float:
        """The model's error as a fraction of the measurement."""
        return self.modelled / self.measured - 1

    @property
    def unroll(self) -> int:
        return self.row.get("unroll", UNROLL)


def pass_clocks(steps: list[Step], board: Board = ACORN_32016, timings: dict | None = None) -> float:
    """The mean clocks for one pass of a loop, once it has settled."""
    chip = Chip(board, timings, steps[0].address)
    for _ in range(WARM_UP_PASSES):
        chip.run_all(steps)
    start, passes = chip.time, 0
    while passes < MINIMUM_PASSES or chip.time - start < MINIMUM_CLOCKS:
        chip.run_all(steps)
        passes += 1
    return (chip.time - start) / passes


def measured_rows(results_dirpath: Path) -> Iterator[tuple[int, Kernels, dict, list[Step], float]]:
    """Every row that PROBES 2, 3, 4, 7 and 9 measured, but for a few (`unmodelled`): the probe, its kernels, the row, the steps of one pass
    of its loop, and the CPU clocks that a pass took."""
    for number in PROBE_NUMBERS:
        kernels = Kernels.load(results_dirpath, number)
        results = load(kernels.results_filepath)
        if results.suite_hash != kernels.manifest["hash"]:
            raise ValueError(f"RESULT{number} is not from the program beside it")
        cycles = measurement_cycles(kernels.manifest, results, CPU_HZ)
        for row, steps in kernels.traces():
            if row["index"] in cycles:
                yield number, kernels, row, steps, cycles[row["index"]] * row.get("unroll", UNROLL)


def compare(results_dirpath: Path, board: Board = ACORN_32016) -> list[Timed]:
    """Run the model on every row that the probes measured."""
    return [Timed(number, row, kernels.manifest["cases"][row["case"]], kernels.addresses["cases"][row["case"]],
                  measured, pass_clocks(steps, board), pass_clocks(steps, IDEAL_BOARD))
            for number, kernels, row, steps, measured in measured_rows(results_dirpath)]


def _summary(timed: list[Timed]) -> str:
    errors = sorted(abs(t.error) * 100 for t in timed)
    count = len(errors)
    return (f"{count:5} rows  mean {sum(errors) / count:5.2f}%  median {errors[count // 2]:5.2f}%  "
            f"within 2%: {100 * sum(e <= 2 for e in errors) / count:5.1f}%  worst {errors[-1]:5.2f}%")


def report(timed: list[Timed], worst: int = 20) -> str:
    out = ["The timing model against the measurements: CPU clocks for one pass of each loop.", "",
           f"{'all':<18}{_summary(timed)}", ""]
    groups: dict[str, list[Timed]] = {}
    for t in timed:
        groups.setdefault(f"PROBE{t.probe} {t.row['group']}", []).append(t)
    out += [f"{name:<18}{_summary(group)}" for name, group in groups.items()]
    out += ["", f"The {worst} worst cases, by their worst row:",
            f"{'measured':>10}{'model':>10}{'error':>8}{'per body':>10}  case"]
    cases: dict[tuple, Timed] = {}
    for t in sorted(timed, key=lambda t: -abs(t.error)):
        cases.setdefault((t.probe, t.row["case"]), t)
    for t in list(cases.values())[:worst]:
        value = f" ({t.row['value']})" if t.row["value"] is not None else ""
        out.append(f"{t.measured:10.2f}{t.modelled:10.2f}{t.error * 100:7.2f}%"
                   f"{(t.modelled - t.measured) / t.unroll:+10.2f}  PROBE{t.probe} {t.row['case']}: "
                   f"{t.case['title']}{value}")
    return "\n".join(out) + "\n"


COLUMNS = ("probe", "row", "group", "case", "start", "loop", "unroll", "fpu",
           *(f"r{n}" for n in range(7)), *(f"f{n}" for n in range(8)),
           "measured", "model", "model_no_refresh", "body", "note")


def export(timed: list[Timed], results_dirpath: Path) -> str:
    """The oracle: a tab-separated table, one measured row to a line."""
    kernels = {n: Kernels.load(results_dirpath, n) for n in PROBE_NUMBERS}
    out = ["\t".join(COLUMNS)]
    for t in timed:
        registers = [f"{kernels[t.probe].register(v):08X}" for v in t.row["registers"]]
        words = [f"{v & 0xFFFFFFFF:08X}" for v in t.row["f_words"]]
        body = "; ".join(line.strip() for line in t.case["body"].splitlines())
        out.append("\t".join((str(t.probe), str(t.row["index"]), t.row["group"], t.row["case"],
                              f"{t.addresses['start']:X}", f"{t.addresses['loop']:X}", str(t.unroll),
                              str(t.case["fpu"]), *registers, *words, f"{t.measured:.2f}",
                              f"{t.modelled:.2f}", f"{t.modelled_ideal:.2f}", body, t.row["note"])))
    return "\n".join(out) + "\n"
