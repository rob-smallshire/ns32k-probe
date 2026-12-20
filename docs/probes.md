# The probes, one by one

How to run them is in the [README](../README.md#running-a-probe). This page says what each one asks, how it works, and
what its marks mean.

## PROBE: behaviour

45 tests of cases that the manuals leave open: what the undefined condition codes do, displacements beyond 24 bits, undefined
instructions, `MEI` and `DEI` with an odd register, long floats in odd F registers, and `BICPSRD` and `BISPSRD`. Controls with
known results check the harness itself. The OI numbers in its reports refer to a list of open issues in our research notes, which aren't
published, because they hold National's and Acorn's copyright manuals.

It takes a minute or two, and writes `RESULTS` and `RUNNING`. The catalogue is in `ns32k_probe/suite.py`.

| Mark | Meaning |
|---|---|
| `.` | As the documentation says |
| `x` | Different from the documentation |
| `T` | An unexpected trap |
| `?` | Recorded: an open question, with no expected answer |
| `t` | Recorded, and it trapped |
| `H` | Did not finish on an earlier attempt |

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
National's errata say happens instead (*User Information*, August 1985).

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
Its 377 tests ask what the manuals leave open ([QUESTIONS.md](../QUESTIONS.md), B1 to B12):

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

PROBE7 uses the same program as PROBE2 to PROBE4, for what they left out ([QUESTIONS.md](../QUESTIONS.md),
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

The catalogue is in `ns32k_probe/probe2/suite7.py`, and each build writes `manifest7-HASH.json`.

## PROBE8: behaviour, third round

PROBE8 is PROBE6 again, with 355 tests of what CONFORM and PROBE6 left open ([QUESTIONS.md](../QUESTIONS.md), B13 to
B22):

| Group | Asks |
|---|---|
| `basics` | Controls with known results |
| `check` | What `CHECK` leaves, with negative numbers and bounds |
| `division` | What `DEI` leaves if the quotient is more than one bit too long |
| `ffs` | `FFS` from a bit beyond the operand |
| `trunc`, `round` | Which conversions set the inexact flag, in each rounding mode. Each test converts eight numbers |
| `movlf` | `MOVLF` of NaNs, infinities and denormalized numbers, and at the ends of the single range |
| `widths` | How many bits SP, FP, SB and INTBASE keep |
| `user` | `MOVSU`, `MOVUS` and others in user mode. `BPT` brings a test back, so a trap of `BPT` means that the instruction didn't trap |
| `spaces` | `MOVSU` and `MOVUS` with registers as operands |
| `constant`, `const-tos`, `const-index` | Where a write to a constant goes |

**Running it** is like running PROBE, with `PROBE8` as the program:
- the discs are `probe8.adl` and `probe8.ssd`, and the ZIP is `probe8.zip`;
- the files it writes are `RESULT8` and `RUN8`.

It should take about five minutes, saving to an Econet file server. From a floppy disc, allow half an hour. Nearly every mark
is `?` or `t`. An `x` is a surprise.

**It stops near the end.** On the one board that has run it, `constant.pointer` hung. Press BREAK and run it again, as with PROBE6. "Could not
save: Bad command" appeared twice before that, after `constant.add` and `constant.movq`. Only the note of which test was running was lost, and the results were complete.

The catalogue is in `ns32k_probe/suite8.py`, and each build writes `manifest8-HASH.json`.

## PROBE9: timings, third round

PROBE9 uses PROBE7's program for 274 more rows (T11 to T18): traps and `RETT` each on its own, the trace trap, the same
instructions on RAM, the ROM, the links and the Tube, `CHECK` with its bounds at every alignment, bits in memory,
conversions of zero, and the guide's loop over an array in pieces.

**Running it** is the same as PROBE7. The discs are `probe9.adl` and `probe9.ssd`, the ZIP is `probe9.zip`, and it writes
`RESULT9` and `RUN9`. It should take under ten minutes on a 6 MHz board saving to an Econet file server.

The catalogue is in `ns32k_probe/probe2/suite9.py`, and each build writes `manifest9-HASH.json`.

## PROBEA: interrupts

PROBEA times NMIs and INTs. Like PROBE5 it has a program at each end: `data/interrupts.s` on the 32016, and
`data/interrupthost.6502`, which it loads at &2000 in the BBC. (The A stands for 10: DFS names have at most seven characters,
which `RESULT10` would exceed.)

The BBC interrupts at times fixed by its own instructions: a first time, then in some of 1,024 slots of 100 µs, then a last
time. Meanwhile the 32016 counts passes of a short loop. The window is the same length however many interrupts come, so the
passes lost are their cost. The report solves for the clocks in a pass and in an interrupt together.

**Running it** is like PROBE5. The discs are `probea.adl` and `probea.ssd`, the ZIP is `probea.zip`, and the only file it
writes is `RESULTA`. It takes about a minute. The BBC's interrupts are off during each test, so **its clock loses time**.

**If nothing new appears for a minute**, press BREAK and run it again. It marks the test that stopped it as hung, and goes on.
`WAIT` comes last, because a lost interrupt would leave it waiting. An `x` means that an interrupt never came.

Building it needs `beebasm` on the PATH. The catalogue is in `ns32k_probe/probea/suite.py`, and each build writes
`manifestA-HASH.json`.

## The three together

`proball.zip` and `proball.adl` hold PROBE8, PROBE9 and PROBEA, and a command file, `PROBALL`, that runs them in turn:
`*EXEC PROBALL`. If one of them stops and needs BREAK, run that program again by name, and then those after it.
