"""Tests, cases and expectations, and the machine state that every case starts from.

One test is one line on the screen: a piece of code, and a table of cases to run it with. A case says
what differs from the standard starting state, and what the code should have changed. Everything that a case
doesn't mention must come out as it went in: registers, flags, the F registers, the FSR, SP, FP, SB,
MOD and all 64 bytes of the sandbox.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ns32k_probe.model import DEFAULT_REGISTER, FLAGS, TRAPS
from ns32k_probe.generate import fpu_initial_words

M32 = 0xFFFFFFFF

#: Where conform.s puts the things that tests know the addresses of. The build checks them.
SANDBOX, SANDBOX_SIZE = 0x1100, 64
MODULE, MODULE2, LINKS = 0x1200, 0x1210, 0x1220
TRANSLATION = 0x1240                        # a table of 256 bytes, for MOVST and its relatives
SB0, FP0, SP0 = SANDBOX + 16, SANDBOX + 32, SANDBOX + SANDBOX_SIZE
STATIC2 = SANDBOX + 24                      # the second module's static base

#: The sandbox before a case that doesn't fill it: H'80 to H'BF, so that each byte is different.
DEFAULT_SANDBOX = bytes(range(0x80, 0xC0))
DEFAULT_F = tuple(fpu_initial_words())
DEFAULT_PSR_HIGH = 0x0A                     # I and S: interrupts on, and the program's own stack

#: Where a test's expectations come from. The letter is shown on the screen.
KINDS = {
    "M": "Measured on the board",
    "B": "Quirk: undocumented or a fault",
    "D": "Documented by National",
    "P": "Pandora and the board",
    "T": "Timing, measured",
}


@dataclass(frozen=True)
class Case:
    """What goes in, and what should come out. An expected register may be an assembler expression, as a string
    in which `{t}` is the prefix of the test's labels and `{k}` the address of its code."""

    r: dict[int, int] = field(default_factory=dict)
    flags: str = ""                                 # the flags set beforehand, of CLFZN
    mem: dict[int, bytes] = field(default_factory=dict)
    f: dict[int, int] = field(default_factory=dict)  # F registers, as 32-bit words
    fsr: int = 0
    # Expected: only what changes.
    r_out: dict[int, int | str] = field(default_factory=dict)
    flags_out: str | None = None                    # None: as they were
    mem_out: dict[int, bytes] = field(default_factory=dict)
    f_out: dict[int, int] = field(default_factory=dict)
    fsr_out: int | None = None
    trap: str | None = None
    trap_at: int | str = 0                          # bytes from the start of the code, or a label
    sp: int | None = None                           # changes to SP and FP, in bytes
    fp: int | None = None
    sb: int | None = None                           # absolute
    mod: int | None = None
    psr_high: int | None = None
    # Not compared.
    any_r: tuple[int, ...] = ()
    any_flags: str = ""
    any_fsr: int = 0
    any_f: dict[int, int] = field(default_factory=dict)     # F register: the bits not compared
    mem_length: int = SANDBOX_SIZE                  # only this many bytes of the sandbox are compared
    note: str = ""


@dataclass(frozen=True)
class Test:
    """`code` is panasm source, in which `{t}` stands for a prefix of the test's own. `data` is placed
    after it, where it is never executed."""

    title: str
    code: str
    cases: tuple[Case, ...]
    kind: str = "D"
    data: str = ""
    fpu: bool = False
    source: str = ""                                # a page, a probe's test or a note


@dataclass(frozen=True)
class Timed:
    """A loop whose speed was measured. `clocks` is the time for one pass of the loop. `setup` runs before the loop, and
    `teardown` after it. `data` is never executed in line: it may hold a trap's handler."""

    title: str
    body: str
    registers: tuple[int, ...]
    unroll: int
    align: int
    clocks: float
    loops: int
    source: str
    kind: str = "T"
    fpu: bool = False
    setup: str = ""
    teardown: str = ""
    data: str = ""


@dataclass(frozen=True)
class Group:
    name: str
    title: str
    tests: tuple[Test | Timed, ...]


def translate(byte: int) -> int:
    """What the table at TRANSLATION holds. No two entries are alike."""
    return byte * 7 + 3 & 0xFF


def flag_bits(names: str) -> int:
    bits = 0
    for name in names:
        bits |= 1 << FLAGS[name]
    return bits


def flag_names(bits: int) -> str:
    return "".join(name for name in "CLFZN" if bits >> FLAGS[name] & 1)


def register(case: Case, n: int) -> int:
    return case.r.get(n, DEFAULT_REGISTER[n]) & M32


def sandbox(case: Case) -> bytes:
    """The sandbox as the case finds it."""
    return patched(DEFAULT_SANDBOX, case.mem)


def patched(memory: bytes, patches: dict[int, bytes]) -> bytes:
    changed = bytearray(memory)
    for offset, data in patches.items():
        if offset < 0 or offset + len(data) > len(memory):
            raise ValueError(f"{len(data)} bytes at {offset} are outside the sandbox")
        changed[offset:offset + len(data)] = data
    return bytes(changed)


def check(test: Test) -> None:
    """Refuse a test that the runner couldn't hold or that says nothing."""
    if test.kind not in KINDS:
        raise ValueError(f"{test.title}: no kind {test.kind}")
    if len(test.title) > 64:
        raise ValueError(f"{test.title}: {len(test.title)} characters; a line holds 64")
    if not test.cases:
        raise ValueError(f"{test.title}: no cases")
    for case in test.cases:
        patched(sandbox(case), case.mem_out)
        if case.trap and case.trap not in TRAPS:
            raise ValueError(f"{test.title}: no trap {case.trap}")
        if set(case.flags) - set("CLFZN") or set(case.flags_out or "") - set("CLFZNT"):
            raise ValueError(f"{test.title}: flags {case.flags!r}, {case.flags_out!r}")
