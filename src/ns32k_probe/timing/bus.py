"""The bus, the prefetch queue and DRAM refresh."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

QUEUE_BYTES = 8
BUS_CYCLE = 4               # clocks: T1 to T4, with no wait states


REQUEST_TO_HOLD_END = 4     # clocks from a refresh's start to the end of the hold on the bus
SEQUENCER_CLOCKS = 8        # from a refresh's start until the counter runs again, if the bus is idle


@dataclass(frozen=True)
class Board:
    """What the board adds to the chips' own timing. Times are in clocks.

    `refresh_count` is how far the refresh counter counts before asking for a refresh; 0 means
    no refresh. `bus_extra` lengthens every bus cycle: 1 for an MMU, or the number of wait states.

    Refresh follows the circuit of Acorn's 32016 Co-Processor (drawing 0110,000/C). IC7 counts
    clocks until the tap chosen by LK7 goes high. Four flip-flops (IC12 and IC13) then pass the
    request along, one a clock. The first pulls CWAIT low, which holds a bus cycle at the end of
    its T1; the fourth clears the counter. The TCU's TSO output, low in T2 and T3, keeps all four
    clear, so a refresh can only start in T4, T1 or an idle clock. The counter starts again once
    the fourth has cleared: 5 clocks after the start if a cycle was held, or up to 8 if not."""
    refresh_count: int = 0
    bus_extra: int = 0


IDEAL_BOARD = Board()
ACORN_32016 = Board(refresh_count=64)       # LK7 at B, as drawn


class Bus:
    """Time passes as the execution unit asks for things; prefetching happens behind it.

    `time` is the execution unit's clock. Whenever the bus is free and the queue has room for a
    word, a prefetch cycle starts, unless the execution unit's own request comes first."""

    def __init__(self, board: Board, start_address: int = 0):
        self.board = board
        self.length = BUS_CYCLE + board.bus_extra
        self.time = self.free = self.room = 0
        self.queue: deque[tuple[float, int]] = deque()      # (arrival time, bytes)
        self.queued = 0
        self.fetch_address = start_address
        self.t2 = float("-inf")             # when the last bus cycle's T2 began
        self.refresh_due = board.refresh_count or float("inf")

    def cycle(self, at: float) -> float:
        """Run one bus cycle, requested at time `at`; return when it starts, after any hold."""
        start = max(at, self.free)
        while self.refresh_due <= start:
            refresh = self.refresh_due
            if self.t2 <= refresh <= self.t2 + 1:
                refresh = self.refresh_due = self.t2 + 2    # wait for the last cycle's T4
                continue
            if start < refresh + REQUEST_TO_HOLD_END:
                start = refresh + REQUEST_TO_HOLD_END
                restart = start + 1                         # T2 clears the sequencer
            else:
                restart = min(refresh + SEQUENCER_CLOCKS, start + 1)
            self.refresh_due = restart + self.board.refresh_count
        self.t2 = start + 1
        self.free = start + self.length
        return start

    def _fetch(self) -> None:
        self.cycle(max(self.free, self.room))
        count = 2 - (self.fetch_address & 1)
        self.fetch_address += count
        self.queued += count
        self.queue.append((self.free, count))

    def prefetch(self, until: float) -> None:
        while self.queued <= QUEUE_BYTES - 2 and max(self.free, self.room) < until:
            self._fetch()

    def take(self, count: int) -> None:
        """Take instruction bytes from the queue, waiting for them if need be."""
        while count > QUEUE_BYTES - 2:
            self.take(2)
            count -= 2
        self.prefetch(self.time)
        while self.queued < count:
            self._fetch()
        was_full = self.queued > QUEUE_BYTES - 2
        self.queued -= count
        while count:
            arrival, available = self.queue[0]
            self.time = max(self.time, arrival)
            if available <= count:
                count -= available
                self.queue.popleft()
            else:
                self.queue[0] = (arrival, available - count)
                count = 0
        if was_full:
            self.room = self.time

    def data(self, address: int, size: int) -> tuple[float, float]:
        """Move an operand, word by word; return when the first cycle starts and the last ends.
        The execution unit's clock does not move."""
        self.prefetch(self.time)
        first, end = None, address + size
        while address < end:
            start = self.cycle(self.time)
            first = start if first is None else first
            address += 1 if address & 1 or end - address == 1 else 2
        return first, self.free

    def flush(self, address: int) -> None:
        """Empty the queue and start fetching at `address`."""
        self.prefetch(self.time)
        self.queue.clear()
        self.queued = 0
        self.fetch_address = address
        self.room = self.time
