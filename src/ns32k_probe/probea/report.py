"""Read RESULTA and work out what an interrupt costs."""
from __future__ import annotations

import struct
from dataclasses import dataclass

from ns32k_probe.probea.generate import HEADER_SIZE, MAGIC, RECORD_SIZE
from ns32k_probe.probea.suite import HANDLERS, K_WAIT, KERNELS
from ns32k_probe.results import ResultsError

CPU_HZ, HOST_HZ = 6_000_000, 2_000_000


def window_clocks(blocks: int) -> float:
    """The 32016's clocks from the first interrupt to the last, from the BBC's instructions between its two
    writes (interrupthost.6502): every slot is 200 cycles, and a block's end adds 7."""
    cycles = 3 + blocks * (256 * 200 + 7) - 1 + 171 + 2 + 4
    return cycles * CPU_HZ / HOST_HZ


@dataclass(frozen=True)
class Record:
    status: int
    passes: tuple[int, ...]
    taken: tuple[int, ...]
    deepest: int
    lost: int

    @property
    def best(self) -> int:
        """The middle repetition: an Econet NMI in the BBC lengthens the window, so it can only add passes."""
        return sorted(self.passes)[len(self.passes) // 2]


@dataclass(frozen=True)
class ResultsA:
    suite_hash: int
    runs: int
    complete: bool
    config: int
    pandora_version: int
    host_type: int
    records: tuple[Record, ...]


def parse(data: bytes, manifest: dict) -> ResultsA:
    if data[:4] != MAGIC:
        raise ResultsError("not a RESULTA file")
    _version, size, count, suite_hash, runs, complete, _row, config, version, host = \
        struct.unpack_from("<HHIIIIIIII", data, 4)
    if size != RECORD_SIZE or len(data) != HEADER_SIZE + count * size or count != len(manifest["rows"]):
        raise ResultsError("RESULTA does not fit its manifest")
    records = []
    for n in range(count):
        status, _mark, *numbers = struct.unpack_from("<BBxx3i3HHH", data, HEADER_SIZE + n * size)
        records.append(Record(status, tuple(numbers[:3]), tuple(numbers[3:6]), numbers[6], numbers[7]))
    return ResultsA(suite_hash, runs, bool(complete), config, version, host, tuple(records))


def cost(window: float, points: list[tuple[int, int]]) -> tuple[float, float]:
    """Clocks for a pass of the loop, and for an interrupt, from (interrupts, passes) pairs, by least
    squares: window = passes * p + (interrupts + 1) * c. The one more is half each of the first and the last."""
    a = sum(n * n for _, n in points)
    b = sum(n * (k + 1) for k, n in points)
    d = sum((k + 1) ** 2 for k, _ in points)
    e = window * sum(n for _, n in points)
    f = window * sum(k + 1 for k, _ in points)
    determinant = a * d - b * b
    return (e * d - f * b) / determinant, (a * f - b * e) / determinant


def report(results: ResultsA, manifest: dict) -> str:
    out = [f"PROBEA results: build {results.suite_hash:08X}, {len(results.records)} rows",
           f"  Runs started {results.runs}; {'finished' if results.complete else 'NOT finished'}; "
           f"BBC OS type {results.host_type}", ""]
    groups: dict[tuple[int, int], list] = {}
    for row, record in zip(manifest["rows"], results.records):
        if record.status != 2:
            out.append(f"  {'H' if record.status == 4 else '-'} {row['title']}: {'hung' if record.status == 4 else 'not run'}")
            continue
        out.append(f"  . {row['title']}: {', '.join(map(str, record.passes))} passes; {', '.join(map(str, record.taken))} "
                   f"taken{f', nested {record.deepest} deep' if record.deepest else ''}"
                   f"{f'; the last never came {record.lost} times' if record.lost else ''}")
        if row["blocks"] and row["kernel"] != K_WAIT and not record.lost:
            groups.setdefault((row["kernel"], row["handler"]), []).append((row, record))
    out += ["", "Clocks at 6 MHz. An interrupt's include its handler."]
    for (kernel, handler), found in groups.items():
        if len(found) > 1:
            a_pass, an_interrupt = cost(window_clocks(found[0][0]["blocks"]), [(row["interrupts"], r.best) for row, r in found])
            out.append(f"  {HANDLERS[handler]}; {KERNELS[kernel]}: {an_interrupt:.1f} an interrupt, {a_pass:.3f} a pass")
    return "\n".join(out) + "\n"
