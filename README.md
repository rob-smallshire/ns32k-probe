# ns32k-probe

Tests that record how an NS32016 really behaves, run on an Acorn 32016 second processor under
its Pandora ROM. The same tests run in an emulator show how faithful the emulation is.

The program boots from an ADFS disc, runs every test without attention, shows its progress on
the screen, and saves what it found in a file called `RESULTS` on the same disc. Back on a
modern machine, `ns32k-probe report` explains the results and `ns32k-probe compare` sets two
runs side by side: real hardware against an emulator, say.

The tests address the open questions of the ns32k-research specification
(`docs/spec/open-issues.md` there): what the undefined condition codes do (OI-1), displacements
beyond 24 bits (OI-2), undefined instructions (OI-4), MEI and DEI with an odd register (OI-5),
long floats in odd F registers (OI-6) and BICPSRD and BISPSRD (OI-13). Controls with known
results check the harness itself.

A second program, PROBE2, measures how long instructions take, and how that depends on their
operands: see [PROBE2: instruction timings](#probe2-instruction-timings). It is built and
reported by the same tool, and later rounds of questions will get PROBE3 and so on.

## For the person running it

You need a BBC Micro or Master with an Acorn 32016 second processor, and either a disc drive
(or a floppy emulator) or an Econet file server. There are three ways to bring the probe to the
machine; use whichever suits it. They run the same program.

**From the ADFS disc image** `probe.adl` (ADFS, 640 KB): write it to a disc, or load it in a floppy
emulator, and make sure it is **not write-protected**. Then either hold SHIFT and press BREAK,
or type `*ADFS` and then `*RUN PROBE`.

**From the DFS disc image** `probe.ssd` (Acorn DFS, 80 tracks, single-sided, 200 KB): the same,
on a disc that is not write-protected; SHIFT-BREAK, or `*DISC` and then `*RUN PROBE`.

**From the ZIP** `probe.zip`: unpack it with a RISC OS archiver (SparkFS, SparkPlug or Info-ZIP)
into a directory you can write to on the file server, so that `PROBE` keeps its load and
execution addresses (both &1000). Then, with that directory current, type `*RUN PROBE`.

The probe saves its files by plain name, so on a file server they go to the **currently
selected directory**, not necessarily the one `PROBE` came from (NFS's `*RUN` also searches
the library). Make sure that directory is current and writable by the user logged on. If a save
fails, the probe prints "Could not save:" with the reason and carries on. To resume after
BREAK, the same directory must be current: if a hard reset loses the login, log on again
(`*I AM`) and select the directory (`*DIR`) before `*RUN PROBE`.

The screen shows the program's title, then one line per group of tests, with one character
for each test:

| Mark | Meaning |
|---|---|
| `.` | As the documentation says |
| `x` | Different from the documentation |
| `T` | An unexpected trap |
| `?` | Recorded: an open question, with no expected answer |
| `t` | Recorded, and it trapped |
| `H` | Did not finish on an earlier attempt (see below) |

It takes a minute or two, most of it spent saving to disc, and ends with a summary and the
`*` prompt. The disc (or directory) then holds two new files: `RESULTS`, which is what we need, and
`RUNNING`.

**If it stops** part way, with no disc activity for a minute: press BREAK, then run it again
in the same way. It carries on from where it stopped, and records the test that did not
finish as hung (`H`). Repeat as often as needed.

**Please send back** the disc image, or just the `RESULTS` file (with its `.inf` if your tools
make one). Notes on the machine help too: the second processor's issue, and the CPU, FPU and
MMU chips' part numbers and date codes if they can be read.

To start again from scratch, delete `RESULTS` and `RUNNING` first.

## PROBE2: instruction timings

PROBE2 times instructions on the real chip, to find out how many clock cycles each takes, and
in particular how the count changes with the operands: the bit length of a multiplier, the
size of a dividend, a shift count, the exponents and mantissas of floating-point operands. It
is the data a cycle-accurate emulator needs, and the documentation does not give all of it.

**Running it** is like running PROBE, with `PROBE2` in place of `PROBE`: the discs are
`probe2.adl` and `probe2.ssd` (SHIFT-BREAK, or `*ADFS` or `*DISC` then `*RUN PROBE2`), and the
ZIP is `probe2.zip`. The same notes about write protection and the current directory apply.
It runs on its own, but **it takes a long time: up to about four hours** on a 6 MHz Acorn
board, usually less. Each measurement runs for about a second, and some are repeated many
times while the program searches for the operand value at which the timing changes.

The screen shows the build, a calibration of the clock, then one line per group with one
character per measurement:

| Mark | Meaning |
|---|---|
| `.` | Measured |
| `:` | A search in progress: one for each measurement, replaced by the search's mark when it ends |
| `b` | A search that found the value where the time changes |
| `-` | A search that was not needed: the times either side were the same |
| `~` | A search that was skipped, because a measurement either side did not finish |
| `T` | The instruction trapped (for example, no FPU) |
| `H` | Did not finish on an earlier attempt |

At the end of each group's line it shows how far it has got, as rows finished of the total:
`(412 of 1326)`. Something new appears on the screen every second or two.

It saves `RESULT2` after each group and at the end, and keeps the row it is on in `RUN2`. **If
nothing new appears on the screen for a minute**, it has stopped: press BREAK and run it again.
It carries on from where it was, and records the row that did not finish as hung (`H`). When it has finished,
the screen says "Finished. The results are in the file RESULT2." **Please send back** the disc
image or `RESULT2`, with the machine notes as for PROBE. Leave the machine alone while it runs:
the timings come from the BBC's clock, and anything else that keeps the host busy (disc,
Econet, keyboard) makes them less precise. To start again, delete `RESULT2` and `RUN2`.

### How PROBE2 measures

There is no fast timer on the second processor, so the time comes from the host's centisecond
clock, read with `OS_WORD 1` across the Tube. For each measurement PROBE2 waits for the clock
to tick, runs a kernel with interrupts off, then counts how many clock reads it takes for the
clock to tick again. A calibration at the start and end counts the reads in 16 ticks, so the
leftover reads give the time to within a fraction of a read (a few hundred microseconds),
spread over a kernel of a second or so: much better than one cycle per instruction.

A kernel runs the instruction eight times in a loop (`ACBD`) of up to a million passes. Each
case names a baseline kernel that does the same work without the instruction, such as the
`MOVD` that resets its destination, and the report subtracts it, giving the instruction's own
cycles. The cycles assume a 6 MHz clock; give `--cpu-hz` to the report for another.

A sweep measures one case with one register set to each of a series of values. Where a sweep
is bisected, and two neighbouring values (bit lengths 3 and 7, say) take different times,
PROBE2 searches between them on the machine for the exact value where the time changes, and
records it, with the step in cycles.

The catalogue is in `ns32k_probe/probe2/suite.py` (`Case`, `Measure`, `Sweep`), the generator
in `probe2/generate.py`, and the fixed program in `data/timing.s`, which also documents the
layout of `RESULT2`. Each build writes `manifest2-HASH.json`, which the report needs, as for
PROBE.

Run in MAME, whose 32016 follows the timing formulas of the Instruction Set Reference, the
method checks come out as whole numbers of cycles (`NOP` 3, `ADDD R1,R0` 4, `MOVD` from an odd
address 4 more than from an aligned one), so the method recovers exact counts. B-Em charges
every instruction the same, so it serves only to check that the program runs.

## For the developer

```sh
uv sync
uv run ns32k-probe build              # writes build/probe.adl, probe.ssd, probe.zip, PROBE, manifest,
                                      # and the same for PROBE2 (probe2.adl, ..., manifest2-HASH.json)
uv run ns32k-probe report run.adl      # an ADFS or DFS disc image, a ZIP, or a RESULTS or RESULT2 file
uv run ns32k-probe compare hardware.adl emulator.adl
uv run ns32k-probe list
uv run pytest
```

Each build has a hash, printed on the 32016's screen and stored in `RESULTS`. The report needs
the manifest of the build that produced the results: the current catalogue if it is unchanged,
otherwise `manifest-HASH.json`, which `build` writes beside the disc. Keep the manifest of any
build that has been sent out.

`tools/bem-run.sh DISC [SECONDS [PROGRAM]]` runs a disc in a private copy of B-Em (BBC Master
128 with the 32016, sound off), so that a build can be checked before it is sent; give
`PROBE2` as the program, and enough seconds, for PROBE2. `build2(..., only={"method"})` in
`build.py` makes a PROBE2 of just the named groups, for quick trials.

### How it works

`ns32k_probe/suite.py` defines the tests. Each has panasm code, the registers, flags and
32-byte sandbox it starts with, and, where a source defines the answer, what should happen.
`generate.py` turns them into panasm source around the fixed harness, `data/harness.s`, and
`build.py` assembles it with panasm and writes the discs and ZIP with oaknut.

The harness enters supervisor mode with `OS_SVR` and installs its own virtual dispatch table
with `OS_SETVDT`, so every trap comes to it. For each test it loads the starting state, runs
the code, and records the registers, the PSR, any trap (with its PC and PSR), the sandbox and,
for FPU tests, the F registers and FSR. Before each test it saves the test's number in
`RUNNING`; after each group it saves `RESULTS`. A later run that finds an unfinished
`RESULTS` of the same build loads it, skips the tests already done, and marks the one named in
`RUNNING` as hung. The names have at most seven characters, so that DFS can hold them.

The layout of `RESULTS` is described at the top of `data/harness.s` and read by `results.py`.
