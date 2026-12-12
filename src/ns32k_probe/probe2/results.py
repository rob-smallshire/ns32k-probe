"""Read RESULT2 and turn its measurements into cycles."""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from ns32k_probe.model import TRAPS
from ns32k_probe.probe2.model import HEADER_SIZE, KIND_BISECT, KIND_HEADING, MAGIC, RECORD_SIZE
from ns32k_probe.results import ResultsError

RESULTS_NAME = "RESULT2"


@dataclass(frozen=True)
class Record:
    index: int
    status: int
    trap: str | None
    mark: str
    words: tuple[int, ...]      # the seven words at offsets 4 to 28

    @property
    def done(self) -> bool:
        return self.status == 2


@dataclass(frozen=True)
class Results2:
    count: int
    suite_hash: int
    runs: int
    complete: bool
    pandora_version: int
    config: int
    p16_start: int
    p16_end: int
    cpu_hz: int
    records: tuple[Record, ...]

    @property
    def p16(self) -> float:
        values = [p for p in (self.p16_start, self.p16_end) if p]
        return sum(values) / len(values) if values else 0.0


def read_bytes(filepath: Path) -> bytes:
    """RESULT2 from a disc image, a ZIP, or the file itself."""
    from ns32k_probe import results as results1
    old = results1.RESULTS_NAME
    results1.RESULTS_NAME = RESULTS_NAME
    try:
        return results1.read_results_bytes(filepath)
    finally:
        results1.RESULTS_NAME = old


def parse(data: bytes) -> Results2:
    if len(data) < HEADER_SIZE or data[:4] != MAGIC:
        raise ResultsError("not a PROBE2 results file: it does not start with 'NSP2'")
    _version, record_size, count, suite_hash, runs, complete = struct.unpack_from("<HHIIII", data, 4)
    if record_size != RECORD_SIZE or len(data) != HEADER_SIZE + count * RECORD_SIZE:
        raise ResultsError(f"the file is {len(data)} bytes, which does not fit {count} records")
    version, config = struct.unpack_from("<II", data, 80)
    p16_start, p16_end, cpu_hz = struct.unpack_from("<III", data, 100)
    records = []
    for index in range(count):
        offset = HEADER_SIZE + index * RECORD_SIZE
        status, trap, mark = data[offset], data[offset + 1], data[offset + 2]
        records.append(Record(index, status, TRAPS[trap] if status == 3 and trap < len(TRAPS) else None,
                              chr(mark) if mark else " ", struct.unpack_from("<7I", data, offset + 4)))
    return Results2(count, suite_hash, runs, bool(complete), version, config, p16_start, p16_end,
                    cpu_hz, tuple(records))


def load(filepath: Path) -> Results2:
    return parse(read_bytes(filepath))


def signed(value: int) -> int:
    return value - (1 << 32) if value & 0x80000000 else value


class Timing:
    """Seconds and cycles from M values, using one run's calibration."""

    def __init__(self, results: Results2, cpu_hz: int):
        self.p16 = results.p16
        self.cpu_hz = cpu_hz

    def seconds(self, m: int) -> float:
        return signed(m) * 0.01 / self.p16

    def cycles_per_execution(self, m: int, loops: int) -> float:
        return self.seconds(m) / (8 * loops) * self.cpu_hz


def measurement_cycles(manifest: dict, results: Results2, cpu_hz: int) -> dict[int, float]:
    """Each completed measurement row's kernel time per body, in cycles."""
    timing = Timing(results, cpu_hz)
    out = {}
    for row, record in zip(manifest["rows"], results.records):
        if row["kind"] == 0 and record.done:
            out[row["index"]] = timing.cycles_per_execution(record.words[2], row["loops"])
    return out


def baselines(manifest: dict, cycles: dict[int, float]) -> dict[str, float]:
    """Each case's time per body: the mean of its measurements that have no sweep."""
    sums: dict[str, list[float]] = {}
    for row in manifest["rows"]:
        if row["kind"] == 0 and row["index"] in cycles:
            sums.setdefault(row["case"], []).append(cycles[row["index"]])
    return {case: sum(v) / len(v) for case, v in sums.items()}


def kinds() -> tuple[int, int]:
    return KIND_BISECT, KIND_HEADING
