"""PROBEA's catalogue: the rows that interrupts.s runs."""
from __future__ import annotations

from dataclasses import dataclass

# interrupts.s's kernels and handlers.
K_ACB, K_MUL, K_RAM, K_WAIT = range(4)
N_RETT, N_LONG, N_NEST, I_RETT, I_RETI = range(5)

KERNELS = ("ACBD alone", "MULD and ACBD", "MOVD from RAM and ACBD", "WAIT and ACBD")
HANDLERS = ("NMI, RETT", "NMI, MULD and RETT", "NMI, a handler of about 150 us", "INT, RETT", "INT, RETI")
BLOCKS = 4                  # of 256 slots, each of 100 us
NEVER = 0                   # once in 256 slots, as near to never as the BBC's half allows


@dataclass(frozen=True)
class Row:
    kernel: int
    handler: int
    every: int
    blocks: int = BLOCKS

    @property
    def nmi(self) -> bool:
        return self.handler in (N_RETT, N_LONG, N_NEST)

    @property
    def parameters(self) -> tuple[int, int, int, int]:
        """interrupthost.6502's: the Tube flag to set, the register, every and blocks."""
        return (0x88, 0xE5, self.every, self.blocks) if self.nmi else (0x82, 0xE1, self.every, self.blocks)

    @property
    def interrupts(self) -> int:
        """Those between the first and the last."""
        return 256 * self.blocks // (self.every or 256)

    @property
    def title(self) -> str:
        if not self.blocks:
            return f"{HANDLERS[self.handler]}: three, 40 us apart"
        return f"{HANDLERS[self.handler]}; {KERNELS[self.kernel]}; {self.interrupts} in the window"


# The plainest come first. WAIT comes last: if an interrupt were lost, it would wait for ever.
ROWS: tuple[Row, ...] = (
    *(Row(K_ACB, N_RETT, every) for every in (NEVER, 8, 2, 1)),
    *(Row(K_ACB, I_RETT, every) for every in (NEVER, 8, 2, 1)),
    *(Row(K_ACB, I_RETI, every) for every in (NEVER, 1)),
    *(Row(K_ACB, N_LONG, every) for every in (NEVER, 1)),
    *(Row(kernel, handler, every) for kernel in (K_MUL, K_RAM) for handler in (N_RETT, I_RETT) for every in (NEVER, 1)),
    Row(K_ACB, N_NEST, 1, blocks=0),
    *(Row(K_WAIT, handler, every) for handler in (I_RETT, N_RETT) for every in (8, 1)),
)
