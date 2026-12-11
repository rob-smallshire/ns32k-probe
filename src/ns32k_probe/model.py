"""Tests, groups and expectations, and the layouts shared with the 32016 harness."""
from __future__ import annotations

from dataclasses import dataclass, field

#: Trap vector numbers, as the harness records them (the VDT entry's index).
TRAPS = ("NVI", "NMI", "ABT", "FPU", "ILL", "SVC", "DVZ", "FLG", "BPT", "TRC", "UND")

#: PSR flag bits.
FLAGS = {"C": 0, "T": 1, "L": 2, "F": 5, "Z": 6, "N": 7, "U": 8, "S": 9, "P": 10, "I": 11}

#: The value each register holds before a test unless the test says otherwise. Distinct and
#: easy to spot in a result.
DEFAULT_REGISTER = tuple(0xC0DE0000 + 0x1111 * n for n in range(8))

#: The F registers' contents before an FPU test, as doubles: F0/F1, F2/F3, F4/F5, F6/F7.
FPU_INITIAL_DOUBLES = (1.0, 2.0, 3.0, 4.0)

HEADER_SIZE = 256
RECORD_SIZE = 128
FORMAT_VERSION = 1
MAGIC = b"NSPR"

STATUS_NOT_RUN, STATUS_DONE, STATUS_TRAPPED, STATUS_HUNG = 0, 2, 3, 4


@dataclass(frozen=True)
class Expect:
    """What a source says should happen. Only what is given is checked.

    `registers` maps a register number to its expected value; `flags` maps a flag name
    to 0 or 1; `trap` names the expected trap, or None for none. `sandbox` maps byte offsets
    to expected byte strings, and `f_same` maps an F register to another F register whose
    final contents it should equal; these two are checked on the host only. `source` says
    where the expectation comes from.
    """

    source: str
    registers: dict[int, int] = field(default_factory=dict)
    flags: dict[str, int] = field(default_factory=dict)
    trap: str | None = None
    sandbox: dict[int, bytes] = field(default_factory=dict)
    f_same: dict[int, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Test:
    """One test: code run with a known state, and what is recorded about it.

    `code` is panasm source. `{t}` in it is replaced by a prefix unique to the test, for
    local labels: `{t}skip:`. The label `sandbox` names 32 bytes the test may use.
    """

    id: str
    title: str
    code: str
    registers: dict[int, int] = field(default_factory=dict)
    flags: dict[str, int] = field(default_factory=dict)
    sandbox: bytes = b""
    fpu: bool = False
    expect: Expect | None = None
    issue: str | None = None
    notes: str = ""

    def initial_registers(self) -> tuple[int, ...]:
        return tuple(self.registers.get(n, DEFAULT_REGISTER[n]) for n in range(8))

    def initial_flags(self) -> int:
        bits = 0
        for name, value in self.flags.items():
            if name not in ("C", "L", "F", "Z", "N"):
                raise ValueError(f"{self.id}: only C, L, F, Z and N can be set before a test")
            if value:
                bits |= 1 << FLAGS[name]
        return bits


@dataclass(frozen=True)
class Group:
    name: str
    title: str
    tests: tuple[Test, ...]
