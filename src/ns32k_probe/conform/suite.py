"""CONFORM's programs. Each must fit on a 200 KB DFS disc, with room for its log."""
from __future__ import annotations

from ns32k_probe.conform import control, floating, integers, measured, memory
from ns32k_probe.conform.model import Group


def _named(groups: tuple[Group, ...], *names: str) -> tuple[Group, ...]:
    return tuple(next(group for group in groups if group.name == name) for name in names)


ARITHMETIC = ("moves", "add", "multiply", "decimal", "logic", "shift")
#: Name, title and groups. A DFS name has at most seven characters.
PROGRAMS: tuple[tuple[str, str, tuple[Group, ...]], ...] = (
    ("CONF1", "Moves, arithmetic, logic and shifts", _named(integers.GROUPS, *ARITHMETIC)),
    ("CONF2", "Comparisons, bits, fields, arrays and sequences",
     (*(group for group in integers.GROUPS if group.name not in ARITHMETIC), integers.SEQUENCES, measured.CHECKS)),
    ("CONF3", "Addressing, strings, control, traps and user mode", (*memory.GROUPS, *control.GROUPS)),
    ("CONF4", "Floating point", (*floating.GROUPS, measured.CONVERSIONS)),
    ("CONF5", "What was measured: quirks, Pandora and the board, and timing", measured.GROUPS),
)
