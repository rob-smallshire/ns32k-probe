"""The timing catalogue: cases (kernels), and the measurements, sweeps and checks made with
them. PROBE2 to PROBE4, PROBE7 and PROBE9 share it, and the harness; each has its own catalogue and file
names."""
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

KIND_MEASURE, KIND_BISECT, KIND_HEADING, KIND_CHECK = 0, 1, 2, 3
UNROLL = 8                      # bodies a loop, unless a case says otherwise


@dataclass(frozen=True)
class Probe:
    """A timing probe's identity: PROBE2, PROBE3, PROBE4, PROBE7 or PROBE9."""

    number: int
    offset_size: str = "W"
    """The size of the kernel table's offsets. CASE sign-extends them, so W reaches only 32 KB."""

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
PROBE4 = Probe(4)
PROBE7 = Probe(7, offset_size="D")
PROBE9 = Probe(9, offset_size="D")
PROBES = {p.magic: p for p in (PROBE2, PROBE3, PROBE4, PROBE7, PROBE9)}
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
    alignment. `cycles` is a rough estimate of one body, used only to choose the loop count.

    `data` is emitted after the kernel, for operands that must be near it. In the body, setup
    and data, `{k}` stands for a label prefix unique to the case: `{k}d: .double 5`.

    A `check` case is not timed: its body runs once, with no loop, and the program records the
    FSR, R0, R1, F0, F1 and the PSR that it leaves, or the trap it causes.

    `teardown` runs after the loop, to undo what `setup` did beyond the registers that the harness
    restores (SP, FP, SB and MOD)."""

    name: str
    body: str
    cycles: int
    baseline: str | None = "empty"
    fpu: int = FPU_NONE
    title: str = ""
    setup: str = ""
    unroll: int = UNROLL
    align: int | None = None
    data: str = ""
    check: bool = False
    teardown: str = ""

    def loops(self) -> int:
        if self.check:
            return 1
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
class Outcome:
    """What a check should leave. Only what is given is compared: `trap` (None for no trap),
    the FSR bits in `fsr_mask`, R0, R1, F0's 32 bits, and PSR flags by name."""

    trap: str | None = None
    fsr: int = 0
    fsr_mask: int = 0
    r0: int | None = None
    r1: int | None = None
    f0: int | None = None
    flags: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"trap": self.trap, "fsr": self.fsr, "fsr_mask": self.fsr_mask, "r0": self.r0,
                "r1": self.r1, "f0": self.f0, "flags": dict(self.flags)}


@dataclass(frozen=True)
class Check:
    """Run a check case once. `documented` is what the manuals say should happen; `erratum`,
    if given, is what a published erratum says happens instead, and `source` cites it."""

    case: str
    documented: Outcome
    erratum: Outcome | None = None
    registers: dict[int, int | str] = field(default_factory=dict)
    f_words: dict[int, int] = field(default_factory=dict)
    note: str = ""
    source: str = ""


@dataclass(frozen=True)
class Group:
    name: str
    title: str
    items: tuple[Measure | Sweep | Check, ...]


def register_name(register: int) -> str:
    return f"R{register}" if register < 8 else f"F{register - 8}"
