"""What the timing model is told about each instruction executed.

An emulator, or `interpreter`, makes one `Step` per instruction, after executing it: every
address is already worked out, and `facts` holds the operand values on which the time depends.
"""
from __future__ import annotations

from dataclasses import dataclass, field

MODES = ("register", "immediate", "absolute", "relative", "memory_relative", "external", "tos",
         "indexed_register")


@dataclass(slots=True)
class Operand:
    """A general operand.

    `mode` is one of MODES; "relative" is one register plus one displacement, whether the
    register is general, FP, SP, SB or the program counter, and "indexed_register" is a
    register as the base of an index, `Rn[Rx:i]`. `displacements` holds the length of
    each displacement in bytes, in the order fetched, and `pointers` the address of each double
    word read to find the operand. `scale` is the index's scale (1, 2, 4 or 8), or 0."""
    mode: str
    access: str                             # read, write, rmw, addr or regaddr
    size: int = 0                           # bytes
    address: int = 0                        # meaningless for a register or an immediate
    displacements: tuple[int, ...] = ()
    pointers: tuple[int, ...] = ()
    scale: int = 0

    @property
    def in_memory(self) -> bool:
        return self.mode not in ("register", "immediate")


@dataclass(slots=True)
class Step:
    """One executed instruction.

    `name` is the generic mnemonic in the ns32k-research table (ADDi, MOVXiD, MOVif, BR).
    `size` is the integer length in bytes, and `fsize` the floating-point length: 4, 8 or 0.
    `basic` counts the bytes before the operands' extensions: the basic instruction and any
    index bytes. `implied` holds the lengths of the displacements and immediates that follow the
    operands' own. `taken` says that the instruction broke the sequence, to `next_address`.
    `accesses` lists the stack, link and module table accesses, as (is_write, address, bytes)."""
    name: str
    address: int
    basic: int
    size: int = 0
    fsize: int = 0
    operands: tuple[Operand, ...] = ()
    implied: tuple[int, ...] = ()
    taken: bool = False
    next_address: int = 0
    accesses: tuple[tuple[bool, int, int], ...] = ()
    facts: dict = field(default_factory=dict)
