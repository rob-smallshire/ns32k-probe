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
reported by the same tool, and so are the later rounds of questions, PROBE3 to PROBE7. The newest
are [PROBE6](#probe6-more-behaviour), about behaviour, and [PROBE7](#probe7-the-remaining-timings), about time.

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
It runs on its own, but **it takes a while**. On a 6 MHz Acorn board saving to an Econet file
server it takes a little over an hour (1 h 10 min on the first real hardware run). From a
floppy disc it takes longer, perhaps three or four hours, because the program saves its place
to disc before every measurement. Each measurement runs for about a second, and some are
repeated many times while the program searches for the operand value at which the timing
changes.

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

## PROBE3: more instruction timings

PROBE3 uses PROBE2's program and method, with a new catalogue. It follows up what PROBE2
found:

- **The 3% loss.** It compares kernels that mostly execute with kernels that keep the bus busy,
  to tell a slow clock from stolen bus cycles.
- **The prefetch queue.**
  - Instructions of 1 to 6 bytes, run 1 to 16 times a loop, and with the loop at each
    alignment.
  - Short instructions after a long one, to see how far the queue refills.
- **Control flow.** Branches taken and not taken, `BSR`, `JSR`, `JUMP`, `CXP`, `CASE`, `ACB`,
  `ENTER`/`EXIT` and `SAVE`/`RESTORE`.
- **The NS32081.** Add's alignment and normalisation shifts apart, and divide over set bits
  and random mantissas.
- **Integer divide** by the signs of its operands, exactness and size.
- **Addressing modes and memory operands.** Every addressing mode, aligned and not, and the
  memory forms of integer and FP instructions against their register forms.
- **Overlap.** Whether the CPU does anything while the FPU computes.
- **Instructions PROBE2 did not time.** Bits and bit fields, `CHECK`, `INDEX`, packed
  decimal, `MOVM`, `CMPM`, the other string instructions, the remaining FP conversions,
  underflow and the rounding modes.

**Running it** is the same as PROBE2, with `PROBE3` in place of `PROBE2`:
- the discs are `probe3.adl` and `probe3.ssd`;
- the ZIP is `probe3.zip`;
- the files it writes are `RESULT3` and `RUN3`.

It has no searches, so the `:`, `b`, `-` and `~` marks don't appear; nearly every mark is `.`.
It takes about half an hour on a 6 MHz board saving to an Econet file server, and perhaps two
hours from a floppy disc. As with PROBE2, leave the machine alone while it runs, and send back
the disc image or `RESULT3`.

PROBE3 starts every loop at a known alignment (0 modulo 4 unless a case says otherwise),
which PROBE2 did not. A case may also give set-up code to run once before its loop, and the
number of bodies a loop (8 unless it says otherwise). The harness restores SB, FP, SP and MOD
after each kernel, so kernels may change them. The catalogue is in
`ns32k_probe/probe2/suite3.py`, and each build writes `manifest3-HASH.json`.

## PROBE4: errata checks, and PROBE3's rows corrected

PROBE4 uses the same program again. Besides timings, it runs **checks**: code run once, whose
results the program records (the FSR, R0, R1, F0, F1 and the PSR it leaves, or the trap it
causes). The report compares each with what the manuals say and, where there is one, with what
National's errata say happens instead (UI85, *User Information*, August 1985).

- **NS32081 Rev D errata.**
  - `MOVLF` of zero, which is said to set the underflow flag, and to trap if underflow traps
    are enabled.
  - `ROUND`, `TRUNC` and `FLOOR` of whole values, which are said to set the inexact flag for
    some odd values and all negative ones.
  - How the FSR's trap-type field behaves.
- **NS32016 Rev N errata that are safe to run.**
  - `ADDR`, `CHECK` and `CVTP` with a register-plus-index operand after an instruction that
    reads and writes an operand.
  - Shifts with `TOS` as the destination.

  Two Rev N errata are left out on purpose because they lock up the CPU and FPU until a reset:
  `FLOOR`, `ROUND` and `TRUNC` to a byte or word from an immediate, and `CMPF`/`CMPL` on a
  reserved operand.
- **PROBE3's rows corrected.**
  - PC-relative operands with 1-, 2- and 4-byte displacements, against register-relative and
    absolute ones.
  - `MOVM` and `CMPM` with legal lengths (at most 16 bytes), and `CMPM` with a difference.
  - `CMPS` over buffers made equal first, and stopping at a difference.

**Running it** is the same as PROBE2 and PROBE3:
- the discs are `probe4.adl` and `probe4.ssd`;
- the ZIP is `probe4.zip`;
- the files it writes are `RESULT4` and `RUN4`.

It has 220 rows, and should take about five minutes on a 6 MHz board saving to an Econet file
server, and perhaps half an hour from a floppy disc. A check is marked `.` or, if it trapped,
`T`; several checks are expected to trap. The catalogue is in `ns32k_probe/probe2/suite4.py`,
and each build writes `manifest4-HASH.json`.

## PROBE5: the speed of the Tube

PROBE5 has a program at each end. `data/tube.s` runs on the 32016 and `data/tubehost.6502` on
the BBC. They are one file to run: the 32016 program carries the 6502 code, writes it into the
BBC at &2000 with `OS_WORD` 6, checks it, and calls it through `USERV` with `*LINE`.

It measures:
- **Streams:** bytes a second each way through registers 1 to 4, with both ends polling, and
  through register 3 in pairs.
- **Round trips:** a byte there and back, by polling and by NMI, and the cost of setting up a
  transfer.
- **Contention:** whether the 32016 slows down when both processors use the Tube at once. Acorn's
  service manual says that its clock can pause.
- **System calls:** what `OS_BYTE`, `OS_WORD`, `OS_WRCH` and others cost under Pandora.
- **Pace limits:** the fastest the BBC can go without polling before bytes are lost. This is done
  for the six transfer types of the BBC's Tube code (&0406), with Pandora's own handlers, and for
  register 3 with a plain polling loop on the 32016. Every byte is checked.
- **Lead times:** how long the BBC must wait before a transfer's first byte.

**Running it** is like the others, with `PROBE5` as the program:
- the discs are `probe5.adl` and `probe5.ssd`, and the ZIP is `probe5.zip`;
- the only file it writes is `RESULT5`.

It takes four or five minutes. It works on a Model B or a Master, and uses &2000 to &2FFF and
&70 to &7E in the BBC, and timer 2 of the user VIA. It turns the BBC's interrupts off during each
test, so **the BBC's clock loses time**. Econet NMIs can't be turned off, so each test is repeated
and the report uses the shortest time.

| Mark | Meaning |
|---|---|
| `.` | Every byte was right |
| `x` | Some bytes were wrong. Expected at the fast end of the pace sweeps |
| `-` | Skipped: the eight slower paces before it all failed |
| `H` | Did not finish on an earlier run |

**If nothing new appears for a minute**, press BREAK and run it again. It marks the rest of the
group it was in as hung, and goes on to the next. It won't start if `RESULT5` is from a finished
run or another build, so rename that first to repeat a run.

**In emulators** the programs work, but the speeds mean little:
- **B-Em** runs every test without an error, but doesn't time the 32016's instructions accurately.
- **MAME** shows errors that come from its model of the Tube. In pairs to the BBC, register 3's
  status doesn't show that a pair is waiting. In types 6 and 7, the status's unused bits read 0
  and not 1, which Pandora takes as ready.

Building it needs `beebasm` on the PATH. The catalogue is in `ns32k_probe/probe5/suite.py`, and
each build writes `manifest5-HASH.json`.

## PROBE6: more behaviour

PROBE6 is like PROBE: it runs each test once, and records the registers, flags, memory and any trap.
Its 377 tests ask what the manuals leave open ([QUESTIONS.md](QUESTIONS.md), B1 to B12):

| Group | Asks |
|---|---|
| `basics` | Controls with known results |
| `shifts` | What a shift or rotation by the operand's length, or more, gives |
| `division` | What `DEI` leaves if the quotient doesn't fit; the most negative number ÷ -1; whether dividing by zero leaves everything alone |
| `extended` | `MEI` and `DEI` in odd registers, and on the stack |
| `addresses` | Whether `ADDR` keeps 32 bits of its sum |
| `edges` | `FFS` from a bit beyond the last 1, fields that run off a register, `MOVSU` without an MMU, and others |
| `errata` | Two faults of the NS32016 Rev. N, 2000 times each |
| `psr` | `BICPSRD` and `BISPSRD` |
| `beyond` | Data at addresses above 24 bits |
| `fodd` | Double precision in odd F registers |
| `operands` | Constants as destinations, a scaled index on another, reserved processor registers |
| `undefined`, `undef-fpu` | Undefined operations inside valid formats |

**Running it** is like running PROBE, with `PROBE6` as the program:
- the discs are `probe6.adl` and `probe6.ssd`, and the ZIP is `probe6.zip`;
- the files it writes are `RESULT6` and `RUN6`.

It should take about five minutes, saving to an Econet file server, and perhaps 25 from a floppy disc.
Most marks are `?`, since most of these questions have no known answer.

**It may stop.** The last three groups run encodings that nobody should, and one of them could lock up
the processor. If nothing new appears for a minute, press BREAK and run it again. It marks that test as
hung (`H`) and goes on. Repeat as often as needed. If BREAK isn't enough, switch the second processor
off and on. The files on the disc are kept.

The catalogue is in `ns32k_probe/suite6.py`, and each build writes `manifest6-HASH.json`.

## PROBE7: the remaining timings

PROBE7 uses the same program as PROBE2 to PROBE4, for what they left out ([QUESTIONS.md](QUESTIONS.md),
T1 to T10 and P1 to P25): traps, calls in other modes, the rest of the simple instructions, processor
registers, scaled index on every base, operands in memory for nearly everything, strings with `U` and `W`,
and a large sample of divisions to find the rule behind `DIVF`'s 6-clock step.

**Running it** is the same as PROBE2:
- the discs are `probe7.adl` and `probe7.ssd`, and the ZIP is `probe7.zip`;
- the files it writes are `RESULT7` and `RUN7`.

It has about 940 rows, and should take under half an hour on a 6 MHz board saving to an Econet file server.
A floppy disc may need an hour and a half or more, since the probe saves its place before every row. If it
stops, press BREAK and run it again, as above.

The `traps` group points the processor's own dispatch table at short handlers while each loop runs, with
interrupts off, and then gives Pandora its table back. So the times are the processor's, without Pandora's.

The catalogue is in `ns32k_probe/probe2/suite7.py`, and each build writes `manifest7-HASH.json`. The
timing model doesn't use these results yet.

## The timing model

`ns32k_probe/timing/` is a model of how long the NS32016 and NS32081 take, fitted to the measurements of
PROBES 2, 3, 4 and 7. It can serve as a test oracle for an emulator.

```sh
uv run ns32k-probe model results
uv run ns32k-probe model results --export results/timing-oracle.tsv
```

The first compares the model with every measured row. The second also writes the oracle table. Both outputs
are kept, as `results/timing-model-report.txt` and `results/timing-oracle.tsv`.

**What it simulates.**
- The bus, at 4 clocks a cycle, with odd addresses costing extra cycles.
- The 8-byte prefetch queue, which a branch empties.
- The clocks each instruction spends inside the chips (`timings.py`).
- The board, kept apart from the chips: DRAM refresh, wait states and an MMU (`Board` in `bus.py`).
  Refresh follows Acorn's circuit diagram, with nothing fitted.

**How good it is.** Over the 2,837 rows it was fitted to, the mean error is 0.55%, the median 0.16% and
the worst 12%.

That is on the rows it was fitted to. To see how well it predicts, we set aside a random quarter of the distinct
loops, disturbed every value, and fitted the rest. The loops set aside then had mean errors of 0.67% and 0.93%, in
two trials. In the second, the worst was 59%. Those trials came before the exact rule for division, below.

**On someone else's hardware.** National's application note 464 (1986) publishes a loop of 30 instructions between
registers, and its time on an NS32016 at 10 MHz with and without an NS32082 MMU. The model was never fitted to those
figures. It is 1.2 to 2.4% above all six (`test_predicts_times_that_national_published`). This also checks that an MMU
costs one clock in each bus cycle.

The largest known gaps:
- **A tight loop** of `ADDD -4(R1)[R2:D], R0` and `ACBD` takes 46.3 clocks an element at an even address, and the
  model says 50.6.
- **`MOVD R1, TOS` then `MOVD TOS, R0`,** `JUMP` to an absolute address, and `INSSi` in memory are 10 to 12% slow.

**How the FPU divides.** `DIVF` and `DIVL` sometimes take 6 clocks more. The model predicts which by simulating a
textbook radix-2 SRT divider (`overshoots` in `chip.py`), whose remainder is kept as a sum and a carry. The extra
clocks come when the final remainder is negative, so that the quotient is one too high.
- It is right for all 229 distinct divisions timed between registers. Simulated non-restoring division gets 177,
  and the best threshold on the quotient's next bits 180.
- It takes 26 steps for single precision and 55 for double. The 29 more steps match the 29 more clocks.
- It was the best of about 19,000 variants, but it is the textbook one, not a tuned one. It needs 54 or 55 fraction
  bits; with 56, one case is wrong.

- It also predicts divisions that it wasn't chosen on. Of 8,990 radix-2 variants, only the textbook one fits all 183
  distinct divisions in PROBES 2 and 3, and it then gets all 46 of PROBE7's new ones. Always saying "no" gets 31.
- The best of 15,000 radix-4 variants gets 173 of the 229.

So the NS32081 Rev. D behaves exactly as a radix-2 SRT divider would, in every division timed. It very probably has
one, but that is inferred from timings.

**Does it need a pipeline?** National says that the chip decodes one instruction while it executes the last, and
that a result is written to memory while the next instruction runs. We tried both in place of the one rule we
use, `long.after_short`:
- Decoding in parallel fits: it finds 3 clocks for a short opcode and 5 for a long one. But it does no better
  than the rule, with a mean of 0.59% for each before rounding to whole clocks (and before the exact
  rule for division), and a worse median.
- Writing in parallel fits badly, with a mean of 1.1%. Each extra bus cycle of a write costs its full 4 clocks.

So the model stays simple. This says what the totals can distinguish, not how the chip is built.

**Fitting it again,** after new measurements or a change to the rules:

```sh
uv sync --extra fit
uv run ns32k-probe fit results                                  # about 7 minutes
uv run ns32k-probe fit results --hold-out 1 --hold-out 2        # the check above
```

The first lists the values in `timings.py` that would change, and leaves you to change them. `fit.py` explains
the method.

**Using it from an emulator.** `events.py`, `bus.py`, `timings.py` and `chip.py` need only the
standard library. Describe each executed instruction as a `Step`, pass it to `Chip.run`, and read
`Chip.time`. An instruction that the probes did not measure raises `UnknownInstruction`.

**Using the table from any language.** Each line of `timing-oracle.tsv` is one measured loop. To
reproduce one:
1. Unpack `PROBE2`, `PROBE3`, `PROBE4` or `PROBE7` from the `programN-HASH.zip` beside its results, and load
   it at H'1000.
2. Set R0 to R6 and, if `fpu` is 1, F0 to F7 from the table, which is in hexadecimal.
3. Store a loop count in the variable `cur_l` (its address is in `kernelsN-HASH.json`), and start at
   `start`.
4. Time successive arrivals at `loop`. Let the first few passes settle, then average over many, since
   refresh makes single passes vary.
5. Compare with `measured` (the hardware), `model`, or `model_no_refresh` if the emulator has no
   refresh. All are CPU clocks for one pass, which holds `unroll` copies of `body`.

Run a probe's rows in order, as some use buffers that earlier ones filled.

## For the developer

```sh
uv sync
uv run ns32k-probe build              # writes build/probe.adl, probe.ssd, probe.zip, PROBE, manifest,
                                      # and the same for PROBE2 to PROBE7 (probe2.adl, ...,
                                      # manifest2-HASH.json; and so on)
uv run ns32k-probe report run.adl      # an ADFS or DFS disc image, a ZIP, or a RESULTS or
                                      # RESULT2 to RESULT7 file
uv run ns32k-probe compare hardware.adl emulator.adl
uv run ns32k-probe list
uv run ns32k-probe model DIRECTORY     # compare the timing model with the results there
uv run ns32k-probe fit DIRECTORY       # refit the timing model to them
uv run pytest
```

Each build has a hash, printed on the 32016's screen and stored in `RESULTS`. The report needs
the manifest of the build that produced the results: the current catalogue if it is unchanged,
otherwise `manifest-HASH.json`, which `build` writes beside the disc. Keep the manifest of any
build that has been sent out.

`tools/bem-run.sh DISC [SECONDS [PROGRAM]]` runs a disc in a private copy of B-Em (BBC Master
128 with the 32016, sound off), so that a build can be checked before it is sent; give
`PROBE2` to `PROBE7` as the program, and enough seconds, for the others.
`build2(..., only={"method"})` to `build7(..., only={"traps"})` in `build.py` make a probe of just the
named groups, for quick trials.

### How it works

`ns32k_probe/suite.py` defines PROBE's tests, and `suite6.py` PROBE6's. Each has panasm code, the registers, flags and
32-byte sandbox it starts with, and, where a source defines the answer, what should happen.
`generate.py` turns them into panasm source around the fixed harness, `data/harness.s`, and
`build.py` assembles it with panasm and writes the discs and ZIP with oaknut.

The harness enters supervisor mode with `OS_SVR` and installs its own virtual dispatch table
with `OS_SETVDT`, so every trap comes to it. For each test it loads the starting state, runs
the code, and records the registers, the PSR, any trap (with its PC and PSR), the sandbox and,
for FPU tests, the F registers and FSR. Before each test it saves the test's number in
`RUNNING`; after each group it saves `RESULTS`. A later run that finds an unfinished
`RESULTS` of the same build loads it, skips the tests already done, and marks the one named in
`RUNNING` as hung. (PROBE6 uses `RESULT6` and `RUN6`.) The names have at most seven characters, so that DFS can hold them.

The layout of `RESULTS` is described at the top of `data/harness.s` and read by `results.py`.

## Licence

ns32k-probe is under the [MIT licence](LICENSE).
