"""PROBE5's catalogue: the rows that tube.s runs, in groups."""
from __future__ import annotations

from dataclasses import dataclass

# tubehost.6502's tests.
NULL, STREAM_IN, STREAM_OUT, PAIR_IN, PAIR_OUT, ECHO, NMI, CONTEND, OFFICIAL, PACED, SETUP = range(11)
CALLS, HEADING = 0x20, 0xFF

# tube.s's kernels. "Out" is from the 32016 to the BBC here: "in" in tubehost.6502.
(K_NULL, K_OUT, K_IN, K_OUT3, K_OUT3_PAIR, K_IN3_PAIR, K_ECHO, K_WAIT, K_OFFICIAL, K_PACED,
 K_ALU, K_RAM, K_TUBE) = range(13)

REGISTER = {1: 0xE0, 2: 0xE2, 3: 0xE4, 4: 0xE6}
WAITS = range(99, -1, -1)  # the clock slide's length, slowest first
SWEEP_REPS = 5             # tube.s knows a sweep's rows by this number
LEAD = 20                   # a generous wait before a paced transfer's first byte: about 200 us
SETUPS_PER_PAGE = 32
NMI_PAUSE = 20.5            # us that t_nmi waits after each answer

# Host cycles a turn of each paced loop takes, besides the wait, and the bytes it moves.
LOOPS = {0: (19, 1), 1: (18, 1), 2: (30, 2), 3: (28, 2), 6: (19, 1), 7: (18, 1)}

TYPES = {0: "bytes to the BBC", 1: "bytes to the 32016", 2: "pairs to the BBC", 3: "pairs to the 32016",
         6: "256-byte page to the BBC", 7: "256-byte page to the 32016"}

CALL_NAMES = ("OS_VERSION (no Tube traffic)", "OS_BYTE 0", "OS_BYTE H'DA", "OS_WORD 1 (read the clock)",
              "OS_WORD H'E0, 2 bytes each way", "OS_WORD H'E0, 128 bytes out, 2 back",
              "OS_WORD H'E0, 2 bytes out, 128 back", "OS_WRCH of a null", "OS_STRING of 64 nulls",
              "OS_CLI '*LINE N'")


@dataclass(frozen=True)
class Row:
    kind: int
    title: str
    reg: int = 0
    wait: int = 0
    pages: int = 1
    reps: int = 6
    aux: int = 0
    kernel: int = K_NULL
    receives: bool = False      # the 32016 receives
    count: int = 256


@dataclass(frozen=True)
class Group:
    name: str
    title: str
    rows: tuple[Row, ...]


def _streams() -> tuple[Row, ...]:
    """Each way of moving data with both ends polling. Two lengths, so that the starting costs
    cancel."""
    rows = [Row(NULL, "timer alone")]
    for pages in (1, 4):
        count = 256 * pages
        for register in (1, 2, 3, 4):
            rows.append(Row(STREAM_IN, f"R{register} to the BBC", REGISTER[register], pages=pages,
                            kernel=K_OUT3 if register == 3 else K_OUT, count=count))
            rows.append(Row(STREAM_OUT, f"R{register} to the 32016", REGISTER[register], pages=pages,
                            kernel=K_IN, receives=True, count=count))
        rows.append(Row(PAIR_IN, "R3 pairs to the BBC", REGISTER[3], pages=pages, kernel=K_OUT3_PAIR,
                        count=count))
        rows.append(Row(PAIR_OUT, "R3 pairs to the 32016", REGISTER[3], pages=pages, kernel=K_IN3_PAIR,
                        receives=True, count=count))
    return tuple(rows)


def _latency() -> tuple[Row, ...]:
    rows = [Row(ECHO, f"echo on R{r}", REGISTER[r], pages=2, aux=REGISTER[r], kernel=K_ECHO, count=512)
            for r in (1, 2, 4)]
    rows.append(Row(NMI, "R3 to the 32016 by NMI, answered on R1", REGISTER[3], pages=2, aux=REGISTER[1],
                    kernel=K_WAIT, count=512))
    rows.append(Row(SETUP, "claim, start a type 1 transfer, release", pages=2, kernel=K_OFFICIAL,
                    count=2 * SETUPS_PER_PAGE))
    return tuple(rows)


def _contention() -> tuple[Row, ...]:
    return tuple(Row(CONTEND, f"{what}; the BBC {host}", aux=aux, kernel=kernel, count=count)
                 for kernel, what, count in ((K_ALU, "no data from memory", 8000), (K_RAM, "reading RAM", 5000),
                                             (K_TUBE, "reading the Tube", 5000))
                 for aux, host in ((0, "quiet"), (1, "polling the Tube"), (2, "reading the Tube every 2 us")))


def _paced(transfer: int) -> tuple[Row, ...]:
    return tuple(Row(PACED, f"wait {w}", transfer, w, reps=SWEEP_REPS, aux=LEAD, kernel=K_PACED,
                     receives=bool(transfer & 1)) for w in WAITS)


def _official(transfer: int) -> tuple[Row, ...]:
    return tuple(Row(OFFICIAL, f"wait {w}", transfer, w, reps=SWEEP_REPS, aux=LEAD, kernel=K_OFFICIAL,
                     receives=bool(transfer & 1)) for w in WAITS)


def _leads() -> tuple[Row, ...]:
    return tuple(Row(OFFICIAL, f"type {t}, lead {lead}", t, WAITS[0], reps=4, aux=lead, kernel=K_OFFICIAL,
                     receives=bool(t & 1)) for t in TYPES for lead in range(13))


def _calls() -> tuple[Row, ...]:
    counts = (20000, 5000, 5000, 5000, 5000, 1000, 1000, 12000, 200, 1200)
    return tuple(Row(CALLS, name, reg=n, reps=1, count=count)
                 for n, (name, count) in enumerate(zip(CALL_NAMES, counts)))


GROUPS = (
    Group("stream", "Streams, both ends polling", _streams()),
    Group("latency", "Round trips and set-up", _latency()),
    Group("contend", "Both using the Tube at once", _contention()),
    Group("calls", "Pandora's system calls", _calls()),
    *(Group(f"paced{t}", f"Register 3, BBC not polling: {TYPES[t]}", _paced(t)) for t in (0, 1, 2, 3)),
    *(Group(f"type{t}", f"Pandora's type {t}: {TYPES[t]}", _official(t)) for t in TYPES),
    Group("lead", "Pandora's types: the wait before the first byte", _leads()),
)
