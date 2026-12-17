"""Read a RESULTS file and check it against the manifest's expectations."""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

from ns32k_probe.model import (
    FLAGS,
    HEADER_SIZE,
    PROBE,
    PROGRAMS,
    RECORD_SIZE,
    STATUS_DONE,
    STATUS_HUNG,
    STATUS_NOT_RUN,
    STATUS_TRAPPED,
    TRAPS,
    Program,
)

RESULTS_NAME = "RESULTS"


class ResultsError(Exception):
    pass


@dataclass(frozen=True)
class Environment:
    runs: int
    complete: bool
    entry_registers: tuple[int, ...]
    entry_sp: int
    entry_fp: int
    entry_sb: int
    entry_mod: int
    entry_upsr: int
    psr_after_svr: int
    intbase: int
    pandora_version: int
    config: int
    memory_bottom: int
    memory_top: int
    mos_version: int


@dataclass(frozen=True)
class Record:
    index: int
    status: int
    trap: str | None
    mark: str
    trap_pc: int
    trap_mod: int
    trap_psr: int
    registers: tuple[int, ...]
    psr: int
    fsr: int
    f_registers: tuple[int, ...]
    sandbox: bytes

    @property
    def ran(self) -> bool:
        return self.status in (STATUS_DONE, STATUS_TRAPPED)

    def flag(self, name: str) -> int:
        return (self.psr >> FLAGS[name]) & 1


@dataclass(frozen=True)
class Results:
    count: int
    suite_hash: int
    environment: Environment
    records: tuple[Record, ...]
    program: Program = PROBE


def read_results_bytes(filepath: Path, name: str = RESULTS_NAME) -> bytes:
    """The results file `name` (RESULTS by default) from an ADFS (.adl, .adm, .ads) or DFS
    (.ssd, .dsd) disc image, a ZIP, or the file itself."""
    suffix = filepath.suffix.lower()
    if suffix in (".adl", ".adm", ".ads", ".adf"):
        from oaknut.adfs import ADFS
        with ADFS.from_file(filepath, read_only=True) as adfs:
            path = adfs.root / name
            if not path.exists():
                raise ResultsError(f"{filepath}: no {name} file on the disc; has the probe run?")
            return path.read_bytes()
    if suffix in (".ssd", ".dsd"):
        from oaknut.dfs import DFS
        with DFS.from_file(filepath, read_only=True) as dfs:
            path = dfs.root / "$" / name
            if not path.exists():
                raise ResultsError(f"{filepath}: no {name} file on the disc; has the probe run?")
            return path.read_bytes()
    if suffix == ".zip":
        import zipfile
        with zipfile.ZipFile(filepath) as archive:
            for member_name in archive.namelist():
                if member_name.rsplit("/", 1)[-1].upper().split(",")[0] == name:
                    return archive.read(member_name)
        raise ResultsError(f"{filepath}: no {name} file in the archive")
    return filepath.read_bytes()


def parse(data: bytes) -> Results:
    if len(data) < HEADER_SIZE or data[:4] not in PROGRAMS:
        raise ResultsError("not a behaviour probe's results file: it does not start with "
                           + " or ".join(repr(magic.decode()) for magic in PROGRAMS))
    version, record_size, count, suite_hash, runs, complete = struct.unpack_from("<HHIIII", data, 4)
    if record_size != RECORD_SIZE:
        raise ResultsError(f"unexpected record size {record_size}")
    if len(data) != HEADER_SIZE + count * RECORD_SIZE:
        raise ResultsError(f"the file is {len(data)} bytes; {count} tests need "
                           f"{HEADER_SIZE + count * RECORD_SIZE}")
    entry = struct.unpack_from("<8I", data, 24)
    sp, fp, sb = struct.unpack_from("<3I", data, 56)
    mod, upsr = struct.unpack_from("<HB", data, 68)
    (psr_svr,) = struct.unpack_from("<H", data, 72)
    intbase, version_, config, bottom, top, mos = struct.unpack_from("<6I", data, 76)
    environment = Environment(runs, bool(complete), entry, sp, fp, sb, mod, upsr, psr_svr, intbase,
                              version_, config, bottom, top, mos)
    records = []
    for index in range(count):
        offset = HEADER_SIZE + index * RECORD_SIZE
        d = data[offset:offset + RECORD_SIZE]
        status, trap, mark = d[0], d[1], d[2]
        trap_pc, trap_mod, trap_psr = struct.unpack_from("<IHH", d, 4)
        registers = struct.unpack_from("<8I", d, 12)
        (psr,) = struct.unpack_from("<H", d, 44)
        (fsr,) = struct.unpack_from("<I", d, 48)
        f_registers = struct.unpack_from("<8I", d, 52)
        records.append(Record(
            index, status,
            TRAPS[trap] if status == STATUS_TRAPPED and trap < len(TRAPS) else None,
            chr(mark) if mark else " ",
            trap_pc, trap_mod, trap_psr, registers, psr, fsr, f_registers, bytes(d[84:116])))
    return Results(count, suite_hash, environment, tuple(records), PROGRAMS[data[:4]])


def load(filepath: Path) -> Results:
    """A behaviour probe's results, whichever program's the file or disc holds."""
    for program in PROGRAMS.values():
        try:
            return parse(read_results_bytes(filepath, program.results_name))
        except ResultsError as exc:
            error = exc
    raise error


@dataclass(frozen=True)
class Verdict:
    """The host's verdict on one test: 'as expected', 'different', 'observed', 'hung' or
    'not run', with the differences found."""

    kind: str
    differences: tuple[str, ...] = ()


def judge(test: dict, record: Record) -> Verdict:
    if record.status == STATUS_HUNG:
        return Verdict("hung")
    if record.status == STATUS_NOT_RUN:
        return Verdict("not run")
    expect = test["expect"]
    if expect is None:
        return Verdict("observed")
    differences = []
    trapped = record.status == STATUS_TRAPPED
    if trapped and expect["trap"] != record.trap:
        differences.append(f"trapped {record.trap}" + (f", expected {expect['trap']}" if expect["trap"]
                                                       else ", expected no trap"))
    elif not trapped and expect["trap"]:
        differences.append(f"no trap, expected {expect['trap']}")
    else:
        for n, value in expect["registers"].items():
            actual = record.registers[int(n)]
            if actual != value:
                differences.append(f"R{n} = {actual:08X}, expected {value:08X}")
        for name, value in expect["flags"].items():
            if record.flag(name) != value:
                differences.append(f"{name} = {record.flag(name)}, expected {value}")
        for offset, hex_bytes in expect["sandbox"].items():
            want = bytes.fromhex(hex_bytes)
            got = record.sandbox[int(offset):int(offset) + len(want)]
            if got != want:
                differences.append(f"sandbox+{offset} = {got.hex()}, expected {want.hex()}")
        for a, b in expect["f_same"].items():
            fa, fb = record.f_registers[int(a)], record.f_registers[int(b)]
            if fa != fb:
                differences.append(f"F{a} = {fa:08X}, expected F{b}'s {fb:08X}")
    return Verdict("different" if differences else "as expected", tuple(differences))
