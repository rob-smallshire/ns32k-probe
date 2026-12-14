"""Read a timing probe's results (RESULT2 or RESULT3) and turn its measurements into cycles."""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from ns32k_probe.model import TRAPS
from ns32k_probe.probe2.model import HEADER_SIZE, PROBE2, PROBES, RECORD_SIZE, UNROLL, Probe
from ns32k_probe.results import ResultsError, read_results_bytes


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
    probe: Probe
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
    p256_start: int = 0
    p256_end: int = 0

    @property
    def p16(self) -> float:
        values = [p for p in (self.p16_start, self.p16_end) if p]
        return sum(values) / len(values) if values else 0.0

    @property
    def p256(self) -> float:
        values = [p for p in (self.p256_start, self.p256_end) if p]
        return sum(values) / len(values) if values else 0.0

    @property
    def reads_per_tick(self) -> float:
        """The finest calibration the run made: P256 if it has one, else P16."""
        return self.p256 / 256 if self.p256 else self.p16 / 16


def read_bytes(filepath: Path, probe: Probe | None = None) -> bytes:
    """A timing probe's results from a disc image, a ZIP, or the file itself. Without `probe`,
    the first of RESULT3 and RESULT2 found."""
    probes = [probe] if probe else sorted(PROBES.values(), key=lambda p: -p.number)
    for candidate in probes[:-1]:
        try:
            return read_results_bytes(filepath, candidate.results_name)
        except ResultsError:
            pass
    return read_results_bytes(filepath, probes[-1].results_name)


def parse(data: bytes) -> Results2:
    probe = PROBES.get(data[:4])
    if len(data) < HEADER_SIZE or probe is None:
        raise ResultsError("not a timing probe's results file: it starts with neither "
                           + " nor ".join(f"'{m.decode()}'" for m in PROBES))
    _version, record_size, count, suite_hash, runs, complete = struct.unpack_from("<HHIIII", data, 4)
    if record_size != RECORD_SIZE or len(data) != HEADER_SIZE + count * RECORD_SIZE:
        raise ResultsError(f"the file is {len(data)} bytes, which does not fit {count} records")
    version, config = struct.unpack_from("<II", data, 80)
    p16_start, p16_end, cpu_hz, p256_start, p256_end = struct.unpack_from("<IIIII", data, 100)
    records = []
    for index in range(count):
        offset = HEADER_SIZE + index * RECORD_SIZE
        status, trap, mark = data[offset], data[offset + 1], data[offset + 2]
        records.append(Record(index, status, TRAPS[trap] if status == 3 and trap < len(TRAPS) else None,
                              chr(mark) if mark else " ", struct.unpack_from("<7I", data, offset + 4)))
    return Results2(probe, count, suite_hash, runs, bool(complete), version, config, p16_start, p16_end,
                    cpu_hz, tuple(records), p256_start, p256_end)


def load(filepath: Path) -> Results2:
    return parse(read_bytes(filepath))


def signed(value: int) -> int:
    """A 32-bit word as a signed value; an already negative Python int is returned unchanged."""
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value & 0x80000000 else value


class Timing:
    """Seconds and cycles from M values, using one run's calibration."""

    def __init__(self, results: Results2, cpu_hz: int):
        self.p16 = results.p16
        self.reads_per_tick = results.reads_per_tick
        self.cpu_hz = cpu_hz

    def seconds(self, m: int) -> float:
        """Seconds from an M the program computed with P16 (in sixteenths of a read)."""
        return signed(m) * 0.01 / self.p16

    def measured_seconds(self, ticks: int, spins: int) -> float:
        """Seconds from a measurement's ticks and spins, with the finest calibration: the
        kernel took `ticks` ticks less the `spins` reads it then waited."""
        return (signed(ticks) - signed(spins) / self.reads_per_tick) * 0.01

    def cycles_per_execution(self, m: int, loops: int, unroll: int = UNROLL) -> float:
        return self.seconds(m) / (unroll * loops) * self.cpu_hz


def measurement_cycles(manifest: dict, results: Results2, cpu_hz: int) -> dict[int, float]:
    """Each completed measurement row's kernel time per body, in cycles."""
    timing = Timing(results, cpu_hz)
    out = {}
    for row, record in zip(manifest["rows"], results.records):
        if row["kind"] == 0 and record.done:
            seconds = timing.measured_seconds(record.words[0], record.words[1])
            out[row["index"]] = seconds / (row.get("unroll", UNROLL) * row["loops"]) * cpu_hz
    return out


def baselines(manifest: dict, cycles: dict[int, float]) -> dict[str, float]:
    """Each case's time per body: the mean of its measurements that have no sweep."""
    sums: dict[str, list[float]] = {}
    for row in manifest["rows"]:
        if row["kind"] == 0 and row.get("sweep") is None and row["index"] in cycles:
            sums.setdefault(row["case"], []).append(cycles[row["index"]])
    return {case: sum(v) / len(v) for case, v in sums.items()}

