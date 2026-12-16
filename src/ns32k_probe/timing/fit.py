"""Fit the model's internal clocks, `TIMINGS`, to the probes' measurements.

The fit changes one or two whole numbers at a time, and keeps a change if the mean error over the
distinct loops falls. It works through GROUPS in order, the parts that nearly every instruction uses
first, and repeats until nothing improves. This finds a local optimum, so it needs a sensible start.

Only totals were measured, so several sets of values can fit equally well. FIXED holds the values that
the measurements can't settle, or that come from the ISR's Appendix B.
"""
from __future__ import annotations

import itertools
import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from ns32k_probe.timing.events import Step
from ns32k_probe.timing.oracle import measured_rows, pass_clocks

FIXED = frozenset({"read.overlap", "write.tail", "index.1", "index.2", "index.4", "index.8",
                   "multiply.byte", "shift.bit", "FFSi.bit", "ADDf.base", "SUBf.base"})

# Values fitted together, because the same loops depend on them. Each entry is a whole key or its first part.
GROUPS: tuple[tuple[str, ...], ...] = (
    ("decode", "read", "write", "address", "displacement", "immediate", "index", "pointer", "tos",
     "register_to_memory", "ACBi", "NOP", "MOVi", "ADDi", "ANDi", "CMPi", "MOVZiD", "MOVXiD", "MULi"),
    ("MOVQi",), ("ADDR",), ("BICPSRi",),
    ("branch",), ("JUMP",), ("CASEi",), ("BSR", "JSR", "RET"), ("CXP", "RXP", "module"),
    ("ENTER", "EXIT", "SAVE", "RESTORE", "registers"),
    ("shift",), ("FFSi",), ("long",), ("bit",),
    ("EXTi", "EXTSi", "INSi", "INSSi", "field", "extract", "insert"),
    ("CHECKi",), ("INDEXi",), ("MEIi",), ("DEIi",), ("multiply",), ("decimal",),
    ("QUOi",), ("REMi",), ("DIVi",), ("MODi",),
    ("MOVMi", "CMPMi", "block"), ("MOVSi",), ("MOVST",), ("CMPSi",), ("SKPSi",),
    ("MOVf", "slave"), ("NEGf",), ("ABSf",), ("MOVLF",), ("MOVFL",), ("LFSR",), ("SFSR",),
    ("ADDf", "SUBf"), ("MULf",), ("DIVf",), ("CMPf",), ("MOVif",), ("ROUNDfi", "TRUNCfi", "FLOORfi"),
)
PAIR_STEPS = ((1, -1), (-1, 1), (1, 1), (-1, -1), (2, -2), (-2, 2), (2, -1), (-2, 1), (1, -2), (-1, 2))
MAXIMUM_ERROR = 0.6         # a worse error counts as this, so that one odd loop can't dominate


@dataclass(frozen=True)
class Loop:
    """One distinct loop, and the mean clocks for a pass of it over all the rows that measured it."""
    name: str
    steps: Sequence[Step]
    measured: float


@dataclass(frozen=True)
class Errors:
    count: int
    mean: float
    median: float
    ninetieth: float        # percentile
    worst: float

    def __str__(self) -> str:
        return (f"{self.count} loops: mean {self.mean:.2%}, median {self.median:.2%}, "
                f"90th percentile {self.ninetieth:.2%}, worst {self.worst:.2%}")


class _Recorder(dict):
    """Timings that note which of them the model asks for."""

    def __init__(self, timings: dict[str, int]):
        super().__init__(timings)
        self.used: set[str] = set()

    def __getitem__(self, key: str) -> int:
        self.used.add(key)
        return super().__getitem__(key)


def group_keys(group: Iterable[str], timings: dict[str, int]) -> list[str]:
    return [key for key in timings if key.split(".")[0] in group]


def distinct_loops(results_dirpath: Path) -> list[Loop]:
    """The measured loops, with those that the model can't tell apart made into one."""
    found: dict[str, list] = {}
    for number, _, row, steps, measured in measured_rows(results_dirpath):
        found.setdefault(_signature(steps), []).append((f"PROBE{number} {row['case']}", steps, measured))
    return [Loop(rows[0][0], rows[0][1], sum(row[2] for row in rows) / len(rows)) for rows in found.values()]


def _signature(steps: Iterable[Step]) -> str:
    """Only the alignment of an address matters to the bus."""
    return repr([replace(step, address=step.address % 4, next_address=step.next_address % 4,
                         operands=tuple(replace(op, address=op.address % 4, pointers=tuple(p % 4 for p in op.pointers))
                                        for op in step.operands),
                         accesses=tuple((write, address % 4, size) for write, address, size in step.accesses))
                 for step in steps])


class Fitter:
    def __init__(self, loops: Sequence[Loop], timings: dict[str, int]):
        self.loops = loops
        self.timings = dict(timings)
        self._clocks: dict[tuple, float] = {}
        self._used = [tuple(sorted(used_by(loop, timings))) for loop in loops]
        self.used = frozenset().union(*self._used)

    def error(self, index: int, timings: dict[str, int]) -> float:
        loop, key = self.loops[index], (index, *(timings[k] for k in self._used[index]))
        if key not in self._clocks:
            self._clocks[key] = pass_clocks(loop.steps, timings=timings)
        return abs(self._clocks[key] / loop.measured - 1)

    def errors(self) -> Errors:
        return summarise(self.error(index, self.timings) for index in range(len(self.loops)))

    def fit(self, reach: int = 3, progress=lambda text: None) -> dict[str, int]:
        """Fit every group, again and again, until a whole round changes nothing."""
        for number in itertools.count(1):
            before = dict(self.timings)
            for group in GROUPS:
                self.fit_group(group, reach)
            changes = sum(before[k] != self.timings[k] for k in before)
            progress(f"round {number}: {changes} values changed; {self.errors()}")
            if not changes:
                return self.timings

    def fit_group(self, group: Iterable[str], reach: int = 3) -> None:
        """Fit the values of one group, looking up to `reach` clocks either side of each."""
        keys = [k for k in group_keys(group, self.timings) if k not in FIXED and k in self.used]
        loops_using = {k: {i for i, used in enumerate(self._used) if k in used} for k in keys}
        pairs = [pair for pair in itertools.combinations(keys, 2) if loops_using[pair[0]] & loops_using[pair[1]]]
        while True:
            improved = False
            for key in keys:
                for step in _steps(reach):
                    improved |= self._attempt({key: step}, loops_using[key])
            if improved:
                continue
            for a, b in pairs:
                for step_a, step_b in PAIR_STEPS:
                    improved |= self._attempt({a: step_a, b: step_b}, loops_using[a] | loops_using[b])
            if not improved:
                return

    def _attempt(self, change: dict[str, int], affected: set[int]) -> bool:
        """Make a change if it reduces the total error, giving up as soon as it can't."""
        trial = self.timings | {key: self.timings[key] + step for key, step in change.items()}
        limit = sum(min(self.error(i, self.timings), MAXIMUM_ERROR) for i in affected) - 1e-9
        total = 0.0
        for index in affected:
            total += min(self.error(index, trial), MAXIMUM_ERROR)
            if total >= limit:
                return False
        self.timings = trial
        return True


def _steps(reach: int) -> list[int]:
    return [sign * size for size in range(1, reach + 1) for sign in (1, -1)]


def used_by(loop: Loop, timings: dict[str, int]) -> set[str]:
    """The timings that decide how long the model takes over a loop."""
    recorder = _Recorder(timings)
    pass_clocks(loop.steps, timings=recorder)
    return recorder.used


def summarise(errors: Iterable[float]) -> Errors:
    ordered = sorted(errors)
    count = len(ordered)
    if not count:
        raise ValueError("no loops to summarise")
    return Errors(count, sum(ordered) / count, ordered[count // 2], ordered[int(count * .9)], ordered[-1])


def hold_out(loops: Sequence[Loop], timings: dict[str, int], seed: int, progress=lambda text: None) -> tuple[Errors, Errors, int]:
    """Set aside a random quarter of the loops, disturb the timings, and fit them to the rest.

    Returns the errors of the loops fitted, and of those set aside, and how many of those were left out
    because they use a timing that no fitted loop does."""
    rng = random.Random(seed)
    held = set(rng.sample(range(len(loops)), len(loops) // 4))
    disturbed = {k: v if k in FIXED else v + rng.randint(-3, 3) for k, v in timings.items()}
    fitter = Fitter([loop for i, loop in enumerate(loops) if i not in held], disturbed)
    fitted = fitter.fit(progress=progress)
    unseen = [loops[i] for i in sorted(held)]
    fair = [loop for loop in unseen if used_by(loop, timings) <= fitter.used]
    errors = summarise(abs(pass_clocks(loop.steps, timings=fitted) / loop.measured - 1) for loop in fair)
    return fitter.errors(), errors, len(unseen) - len(fair)
