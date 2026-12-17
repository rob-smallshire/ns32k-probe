"""Fit the model's internal clocks, `TIMINGS`, to the probes' measurements.

A loop's time is nearly linear in the clocks, until one of them hides behind a bus cycle. So `solve` finds how
each loop responds to each clock, solves a linear program for the changes that make the total error least,
and repeats. It then does the same for whole numbers, and ends by trying each clock a little either way, since
the times of branches move in steps that a linear program can't see across.

Only totals were measured, so several sets of values can fit almost equally well. FIXED holds the values that
the measurements can't settle, or that come from the ISR's Appendix B.

This needs numpy and scipy: `uv sync --extra fit`. The model itself doesn't.
"""
from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from pathlib import Path

from ns32k_probe.timing.events import Step
from ns32k_probe.timing.oracle import measured_rows, pass_clocks

FIXED = frozenset({"read.overlap", "write.tail", "index.1", "index.2", "index.4", "index.8", "multiply.byte",
                   "shift.bit", "FFSi.bit", "ADDf.base", "SUBf.base", "RETT.before", "BICPSRi.1"})
MAXIMUM_ERROR = 0.6         # a worse error counts as this, so that one odd loop can't dominate
REACH = 4                   # the most that a clock may change in one round

Progress = Callable[[str], None]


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


def used_by(loop: Loop, timings: dict[str, int]) -> set[str]:
    """The timings that decide how long the model takes over a loop."""
    recorder = _Recorder(timings)
    pass_clocks(loop.steps, timings=recorder)
    return recorder.used


def error(loop: Loop, timings: dict[str, float]) -> float:
    """The model's error on a loop, as a signed fraction."""
    return pass_clocks(loop.steps, timings=timings) / loop.measured - 1


def summarise(errors: Iterable[float]) -> Errors:
    ordered = sorted(abs(e) for e in errors)
    count = len(ordered)
    if not count:
        raise ValueError("no loops to summarise")
    return Errors(count, sum(ordered) / count, ordered[count // 2], ordered[int(count * .9)], ordered[-1])


_loops: Sequence[Loop] = ()         # each worker process's copy


def _start_worker(loops: Sequence[Loop]) -> None:
    global _loops
    _loops = loops


def _evaluate(job: tuple[int, dict[str, float], dict[str, float]]) -> float:
    index, timings, changes = job
    return error(_loops[index], timings | changes if changes else timings)


class Solver:
    """Use as a context manager, which keeps a pool of processes."""

    def __init__(self, loops: Sequence[Loop], timings: dict[str, int]):
        self.loops = loops
        used = [used_by(loop, timings) for loop in loops]
        self.loops_using: dict[str, list[int]] = {}
        for index, keys in enumerate(used):
            for key in keys:
                self.loops_using.setdefault(key, []).append(index)
        self.keys = [k for k in timings if k in self.loops_using and k not in FIXED]
        self.pool = ProcessPoolExecutor(initializer=_start_worker, initargs=(loops,))

    def __enter__(self) -> Solver:
        return self

    def __exit__(self, *_) -> None:
        self.pool.shutdown()

    def errors(self, timings: dict[str, float]) -> list[float]:
        return self._evaluate([(i, timings, {}) for i in range(len(self.loops))])

    def _evaluate(self, jobs: list) -> list[float]:
        return list(self.pool.map(_evaluate, jobs, chunksize=max(1, min(64, len(jobs) // 40))))

    def solve(self, timings: dict[str, int], progress: Progress = lambda text: None) -> dict[str, int]:
        """Whole-number timings with the least total error that this can find, starting from `timings`."""
        start = self._improve({k: float(v) for k, v in timings.items()}, False, progress)
        whole = {k: round(v) for k, v in start.items()}
        whole = min((whole, dict(timings)), key=lambda t: _total(self.errors(t)))
        return self._nudge(self._improve(whole, True, progress), progress)

    def _improve(self, timings: dict, whole: bool, progress: Progress) -> dict:
        """Solve linear programs until they stop helping."""
        errors, reach = self.errors(timings), float(REACH)
        while reach >= (1 if whole else .25):
            trial = timings | self._step(timings, errors, reach, whole)
            trial_errors = self.errors(trial)
            if _total(trial_errors) < _total(errors) * .999:
                timings, errors = trial, trial_errors
                progress(f"{'whole' if whole else 'real'} numbers: {summarise(errors)}")
            else:
                reach /= 2
        return timings

    def _step(self, timings: dict, errors: list[float], reach: float, whole: bool) -> dict:
        """The new values, each within `reach`, that would be best if every loop's time were linear in them."""
        import numpy as np
        from scipy import sparse
        from scipy.optimize import Bounds, LinearConstraint, milp
        rows = [(i, j) for j, key in enumerate(self.keys) for i in self.loops_using[key]]
        changed = self._evaluate([(i, timings, {self.keys[j]: timings[self.keys[j]] + 1}) for i, j in rows])
        loops, keys, e = len(self.loops), len(self.keys), np.array(errors)
        slopes = sparse.csr_matrix(([c - e[i] for c, (i, _) in zip(changed, rows)], tuple(zip(*rows))), (loops, keys))
        now = np.array([timings[k] for k in self.keys], float)
        rest, identity = e - slopes @ now, sparse.identity(loops)
        result = milp(
            np.r_[np.zeros(keys), np.ones(loops)],
            constraints=LinearConstraint(sparse.bmat([[slopes, -identity], [-slopes, -identity]]).tocsr(),
                                         ub=np.r_[-rest, rest]),
            bounds=Bounds(np.r_[now - reach, np.zeros(loops)], np.r_[now + reach, np.full(loops, np.inf)]),
            integrality=np.r_[np.full(keys, int(whole)), np.zeros(loops)],
            options={"time_limit": 60, "mip_rel_gap": .002})
        if result.x is None:
            return {}
        return {k: int(round(v)) if whole else float(v) for k, v in zip(self.keys, result.x)}

    def _nudge(self, timings: dict, progress: Progress) -> dict:
        """Change one value at a time, by up to REACH. Changes that share no loop are made together."""
        moves = [(key, step) for key in self.keys for step in range(-REACH, REACH + 1) if step]
        while True:
            errors = [_capped(e) for e in self.errors(timings)]
            jobs = [(move, i) for move in moves for i in self.loops_using[move[0]]]
            results = self._evaluate([(i, timings, {key: timings[key] + step}) for (key, step), i in jobs])
            gains: dict[tuple, float] = {}
            for (move, i), result in zip(jobs, results):
                gains[move] = gains.get(move, 0) + errors[i] - _capped(result)
            touched: set[int] = set()
            changes = {}
            for (key, step), gain in sorted(gains.items(), key=lambda item: -item[1]):
                if gain <= 1e-5:
                    break
                if touched.isdisjoint(self.loops_using[key]):
                    changes[key] = timings[key] + step
                    touched.update(self.loops_using[key])
            if not changes:
                return timings
            timings = timings | changes
            progress(f"{len(changes)} values moved: {summarise(self.errors(timings))}")


def _capped(value: float) -> float:
    return min(abs(value), MAXIMUM_ERROR)


def _total(errors: Iterable[float]) -> float:
    return sum(map(_capped, errors))


def hold_out(loops: Sequence[Loop], timings: dict[str, int], seed: int,
             progress: Progress = lambda text: None) -> tuple[Errors, Errors, int]:
    """Set aside a random quarter of the loops, disturb the timings, and fit them to the rest.

    Returns the errors of the loops fitted, and of those set aside, and how many of those were left out
    because they use a timing that no fitted loop does."""
    rng = random.Random(seed)
    held = set(rng.sample(range(len(loops)), len(loops) // 4))
    disturbed = {k: v if k in FIXED else v + rng.randint(-3, 3) for k, v in timings.items()}
    kept = [loop for i, loop in enumerate(loops) if i not in held]
    with Solver(kept, disturbed) as solver:
        fitted = solver.solve(disturbed, progress)
        settled = set(solver.loops_using)
        errors = summarise(solver.errors(fitted))
    unseen = [loops[i] for i in sorted(held)]
    fair = [loop for loop in unseen if used_by(loop, timings) <= settled]
    return errors, summarise(error(loop, fitted) for loop in fair), len(unseen) - len(fair)
