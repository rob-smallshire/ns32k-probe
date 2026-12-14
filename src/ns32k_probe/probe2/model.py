"""The timing catalogue: cases (kernels), and the measurements and sweeps made with them.
PROBE2 and PROBE3 share it, and the harness; each has its own catalogue and file names."""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

ROW_SIZE = 80
RECORD_SIZE = 32
HEADER_SIZE = 256
FORMAT_VERSION = 1
CPU_HZ = 6_000_000              # the Acorn board: 12 MHz crystal divided by two
TARGET_CYCLES = 6_000_000       # about a second of kernel per measurement
MAX_LOOPS = 1 << 20

KIND_MEASURE, KIND_BISECT, KIND_HEADING = 0, 1, 2
UNROLL = 8                      # bodies a loop, unless a case says otherwise


@dataclass(frozen=True)
class Probe:
    """A timing probe's identity: PROBE2 or PROBE3."""

    number: int

    @property
    def program(self) -> str:
        return f"PROBE{self.number}"

    @property
    def results_name(self) -> str:
        return f"RESULT{self.number}"

    @property
    def progress_name(self) -> str:
        return f"RUN{self.number}"

    @property
    def magic(self) -> bytes:
        return f"NSP{self.number}".encode()

    @property
    def title(self) -> str:
        return f"NS32000 timing probe ({self.program})"

    @property
    def lower(self) -> str:
        return self.program.lower()


PROBE2 = Probe(2)
PROBE3 = Probe(3)
PROBES = {p.magic: p for p in (PROBE2, PROBE3)}
FPU_NONE, FPU_SINGLE, FPU_LONG = 0, 1, 2


def f32(value: float) -> int:
    return struct.unpack("<I", struct.pack("<f", value))[0]


def f64(value: float) -> tuple[int, int]:
    """A long float as its two 32-bit words, low word first (the even register)."""
    return struct.unpack("<II", struct.pack("<d", value))


def ones(bits: int) -> int:
    return (1 << bits) - 1


@dataclass(frozen=True)
class Case:
    """A kernel: `body` runs `unroll` times a loop, `loops` times. It may use R0-R6 and
    F0-F7, the buffers buf1 and buf2, and SB, FP, SP and MOD, but not R7. `setup` runs once
    before the loop. With `align`, the loop starts at an address that is `align` modulo 4.
    `baseline` names the case whose time is subtracted; it should have the same unroll and
    alignment. `cycles` is a rough estimate of one body, used only to choose the loop count."""

    name: str
    body: str
    cycles: int
    baseline: str | None = "empty"
    fpu: int = FPU_NONE
    title: str = ""
    setup: str = ""
    unroll: int = UNROLL
    align: int | None = None

    def loops(self) -> int:
        return max(1, min(MAX_LOOPS, TARGET_CYCLES // (self.unroll * (self.cycles + 2))))


@dataclass(frozen=True)
class Measure:
    """One measurement. A register's value may be a number or an assembler expression,
    such as "buf1"."""

    case: str
    registers: dict[int, int | str] = field(default_factory=dict)
    f_words: dict[int, int] = field(default_factory=dict)
    note: str = ""


@dataclass(frozen=True)
class Sweep:
    """Measure `case` with register `register` (0-6 R0-R6, 8-15 F0-F7 words) set to each of
    `values` in turn. With `bisect`, then search between each pair of neighbouring values
    whose times differ for the value where the time changes; the values must then rise."""

    case: str
    register: int
    values: tuple[int, ...]
    registers: dict[int, int] = field(default_factory=dict)
    f_words: dict[int, int] = field(default_factory=dict)
    bisect: bool = False
    note: str = ""


@dataclass(frozen=True)
class Group:
    name: str
    title: str
    items: tuple[Measure | Sweep, ...]


def register_name(register: int) -> str:
    return f"R{register}" if register < 8 else f"F{register - 8}"
