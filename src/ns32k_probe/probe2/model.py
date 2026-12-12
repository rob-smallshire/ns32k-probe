"""The timing catalogue: cases (kernels), and the measurements and sweeps made with them."""
from __future__ import annotations

import struct
from dataclasses import dataclass, field

ROW_SIZE = 80
RECORD_SIZE = 32
HEADER_SIZE = 256
MAGIC = b"NSP2"
FORMAT_VERSION = 1
CPU_HZ = 6_000_000              # the Acorn board: 12 MHz crystal divided by two
TARGET_CYCLES = 6_000_000       # about a second of kernel per measurement
MAX_LOOPS = 1 << 20

KIND_MEASURE, KIND_BISECT, KIND_HEADING = 0, 1, 2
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
    """A kernel: `body` runs eight times a loop, `loops` times. It may use R0-R6 and F0-F7,
    and the buffers buf1 and buf2, but not R7. `baseline` names the case whose time is
    subtracted, and `cycles` is a rough estimate of one body, used only to choose the loop
    count."""

    name: str
    body: str
    cycles: int
    baseline: str | None = "empty"
    fpu: int = FPU_NONE
    title: str = ""

    def loops(self) -> int:
        return max(1, min(MAX_LOOPS, TARGET_CYCLES // (8 * (self.cycles + 2))))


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
