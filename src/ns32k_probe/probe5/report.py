"""Read RESULT5 and report what it says about the Tube."""
from __future__ import annotations

import struct
from dataclasses import dataclass

from ns32k_probe.probe5.generate import HEADER_SIZE, MAGIC, RECORD_SIZE
from ns32k_probe.probe5.suite import CALLS, HEADING, LOOPS, NMI, NMI_PAUSE, SETUPS_PER_PAGE, SWEEP_REPS, TYPES, WAITS
from ns32k_probe.results import ResultsError

RAN_OUT = 0xFFFFFFFF
HOST_MHZ = 2
LEAD_FIXED = 20             # us from &0406's return to the first byte in tubehost.6502, with aux 0
LEAD_UNIT = 10.5            # and for each unit of aux


@dataclass(frozen=True)
class Record:
    status: int
    wrong: int
    moved: int                  # how far Pandora's transfer pointer went
    times: tuple[int, ...]      # us, without the ones that overran the timer

    @property
    def best(self) -> int | None:
        """The shortest repetition: an Econet NMI or the like can only lengthen one."""
        return min(self.times) if self.times else None


@dataclass(frozen=True)
class Results5:
    suite_hash: int
    runs: int
    complete: bool
    config: int
    pandora_version: int
    host_type: int
    records: tuple[Record, ...]


def parse(data: bytes, manifest: dict) -> Results5:
    if data[:4] != MAGIC:
        raise ResultsError("not a RESULT5 file")
    _version, size, count, suite_hash, runs, complete, _row, config, version, host = \
        struct.unpack_from("<HHIIIIIIII", data, 4)
    if size != RECORD_SIZE or len(data) != HEADER_SIZE + count * size or count != len(manifest["rows"]):
        raise ResultsError("RESULT5 does not fit its manifest")
    records = []
    for n, row in enumerate(manifest["rows"]):
        status, _mark, wrong, moved, *times = struct.unpack_from("<BBHi6I", data, HEADER_SIZE + n * size)
        times = times[:row.get("reps", 0)] if status == 2 else []
        records.append(Record(status, wrong, moved, tuple(t for t in times if t != RAN_OUT)))
    return Results5(suite_hash, runs, bool(complete), config, version, host, tuple(records))


def clean_from(waits_wrong: list[tuple[int, int]]) -> int | None:
    """The shortest wait from which every longer one was also free of errors."""
    answer = None
    for wait, wrong in sorted(waits_wrong, reverse=True):
        if wrong:
            break
        answer = wait
    return answer


def _rate(us_per_byte: float) -> str:
    return f"{us_per_byte:7.2f} us a byte  {1000 / us_per_byte:6.1f} kB/s"


def report(results: Results5, manifest: dict) -> str:
    groups: dict[str, list[tuple[dict, Record]]] = {}
    titles = {}
    for row, record in zip(manifest["rows"], results.records):
        if row["kind"] == HEADING:
            titles[row["group"]] = row["title"]
            groups[row["group"]] = []
        else:
            groups[row["group"]].append((row, record))
    version = results.pandora_version
    lines = [f"PROBE5, build {results.suite_hash:08X}: {'finished' if results.complete else 'NOT FINISHED'}, "
             f"runs: {results.runs}",
             f"Pandora {version >> 8}.{version & 0xFF:02X}; BBC OS type {results.host_type}; "
             f"hardware switches H'{results.config:X}",
             "kB/s are thousands of bytes a second. Times are the shortest repetition's.", ""]

    def hung(members) -> bool:
        if any(record.status == 4 for _row, record in members):
            lines.append("  DID NOT FINISH on an earlier run (H)")
        return not any(record.status == 2 for _row, record in members)

    overhead = 0
    for name, members in groups.items():
        lines.append(titles[name])
        if hung(members):
            lines.append("  no results")
        elif name == "stream":
            overhead = members[0][1].best or 0
            lines.append(f"  timer alone: {overhead} us")
            pairs: dict[str, dict[int, Record]] = {}
            for row, record in members[1:]:
                pairs.setdefault(row["title"], {})[row["pages"]] = record
            for title, by_pages in pairs.items():
                short, long = by_pages[1], by_pages[4]
                if short.best is None or long.best is None:
                    lines.append(f"  {title:24} over 65 ms: not timed")
                    continue
                wrong = short.wrong + long.wrong
                lines.append(f"  {title:24}{_rate((long.best - short.best) / 768)}"
                             + (f"  {wrong} BYTES WRONG" if wrong else ""))
        elif name == "latency":
            for row, record in members:
                if record.best is None:
                    lines.append(f"  {row['title']:42} over 65 ms: not timed")
                    continue
                each = (record.best - overhead) / row["count"] - (NMI_PAUSE if row["kind"] == NMI else 0)
                lines.append(f"  {row['title']:42}{each:7.2f} us"
                             + (f"  {record.wrong} WRONG" if record.wrong else ""))
        elif name == "contend":
            base = None
            for row, record in members:
                if row["aux"] == 0:
                    base = record.best
                if record.best is None:
                    lines.append(f"  {row['title']:58} over 65 ms: not timed")
                    continue
                change = f"{100 * (record.best - base) / base:+6.1f}%" if base and row["aux"] else ""
                lines.append(f"  {row['title']:58}{record.best / row['count']:6.3f} us a turn {change}")
        elif name == "calls":
            for row, record in members:
                each = record.times[0] * 10000 / row["count"] if record.times else 0
                lines.append(f"  {row['title']:42}{each:8.1f} us")
        elif name == "lead":
            for transfer in TYPES:
                tried = [(row["aux"], record.wrong) for row, record in members
                         if row["reg"] == transfer and record.status == 2]
                least = clean_from(tried)
                lines.append(f"  type {transfer}, {TYPES[transfer]:28} "
                             + (f"right from about {LEAD_FIXED + least * LEAD_UNIT:.0f} us" + (" (the least tried)" if not least else "")
                                if least is not None else "never right"))
        else:
            _paced_lines(lines, members)
        lines.append("")
    return "\n".join(lines)


def _paced_lines(lines: list[str], members: list[tuple[dict, Record]]) -> None:
    """The fastest pace that lost nothing, and the errors just below it."""
    ran = [(row, record) for row, record in members if record.status == 2]
    cycles, size = LOOPS[ran[0][0]["reg"]]
    least = clean_from([(row["wait"], record.wrong) for row, record in ran])
    if least is None:
        worst = cycles + WAITS[0]
        lines.append(f"  bytes were lost even at {worst} host cycles ({worst / HOST_MHZ:.1f} us) a turn")
    else:
        turn = cycles + least
        unit = "byte" if size == 1 else "pair"
        at_limit = " (the BBC's fastest loop: the 32016 may be faster)" if least == 0 else ""
        lines.append(f"  right from {turn} host cycles ({turn / HOST_MHZ:.1f} us) a {unit}: "
                     f"{_rate(turn / HOST_MHZ / size).strip()}{at_limit}")
        chosen = next(record for row, record in ran if row["wait"] == least)
        if ran[0][0]["kind"] != CALLS and chosen.best:
            lines.append(f"  256 bytes at that pace, with starting and waiting: {chosen.best} us")
    if len(ran) < len(members):
        lines.append(f"  the sweep stopped at {min(cycles + row['wait'] for row, _record in ran)} cycles, "
                     "after 8 failing paces in a row")
    errors = [(cycles + row["wait"], record.wrong) for row, record in ran if record.wrong]
    if errors:
        errors.sort(reverse=True)
        shown = ", ".join(f"{turn}: {wrong}" for turn, wrong in errors[:8])
        lines.append(f"  wrong bytes of {256 * SWEEP_REPS} at the slowest failing paces (cycles: bytes): {shown}")


assert SETUPS_PER_PAGE == 32    # t_setup in tubehost.6502
