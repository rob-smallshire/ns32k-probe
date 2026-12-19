# ns32k-probe

[![CI](https://github.com/rob-smallshire/ns32k-probe/actions/workflows/ci.yml/badge.svg)](https://github.com/rob-smallshire/ns32k-probe/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/rob-smallshire/ns32k-probe)](https://github.com/rob-smallshire/ns32k-probe/releases/latest)
[![Licence](https://img.shields.io/github/license/rob-smallshire/ns32k-probe)](LICENSE)
[![Guide](https://img.shields.io/badge/guide-NS32000-blue)](https://rob-smallshire.github.io/ns32000-guide/)

Programs that find out how a real National Semiconductor NS32016 processor and NS32081 floating-point unit behave, and how long
their instructions take. They run on Acorn's 32016 second processor for the BBC Micro.

The manuals of the 1980s leave questions open, and give times that don't always match the chips. The measurements made with these programs are
the source of every figure marked "measured" in the **[NS32000 Guide](https://rob-smallshire.github.io/ns32000-guide/)**. They are published here
so that anyone can see how they were made, check them, and repeat them.

| Here | What it is |
|---|---|
| [The probes](docs/probes.md) | Seven programs that run on the 32016, and what each one asks |
| [CONFORM](docs/conform.md) | Five programs that check an emulator, or a board, against what we know: over 1,000 tests that say pass or fail |
| [The results](results) | What came back from real hardware, byte for byte, with our findings |
| [The timing model](docs/timing-model.md) | Predicts how long code takes, to within 0.55% on average. It can check an emulator |
| [Questions](QUESTIONS.md) | What we wanted to know, and what is still open |

The programs are assembled with **[panasm](https://github.com/rob-smallshire/panasm)**, our assembler for the NS32000 family.

## The probes

| Program | Asks | Time from a file server | From floppy disc | Writes |
|---|---|---|---|---|
| `PROBE` | How the chip behaves in 45 doubtful cases | 1 to 2 minutes | Much the same | `RESULTS` |
| `PROBE2` | How long instructions take, and how that depends on their operands | 70 minutes | 3 to 4 hours | `RESULT2` |
| `PROBE3` | Times of branches, addressing modes, strings and more, and how prefetching works | 30 minutes | 2 hours | `RESULT3` |
| `PROBE4` | Whether the chips have the faults that National listed | 5 minutes | 30 minutes | `RESULT4` |
| `PROBE5` | How fast the Tube is. This is about Acorn's board and not the chip | 5 minutes | 5 minutes | `RESULT5` |
| `PROBE6` | Behaviour again: 377 more cases, some of them dangerous to the program but not to the machine | 5 minutes | 25 minutes | `RESULT6` |
| `PROBE7` | Times of everything that was left | 30 minutes | 90 minutes or more | `RESULT7` |
| `PROBE8` | Behaviour that was still open: 355 more cases, the last few of them dangerous to the program | 5 minutes | 30 minutes | `RESULT8` |
| `PROBE9` | Times that were still open | 10 minutes | 30 minutes | `RESULT9` |
| `PROBEA` | How long interrupts take | 1 minute | 2 minutes | `RESULTA` |

PROBE7's to PROBEA's times, and those from floppy disc, are estimates. PROBE8, PROBE9 and PROBEA haven't run on a real board yet. If you only have a few minutes, run `PROBE` and `PROBE4`.

## What you need

- **A BBC Micro or BBC Master.** Our results used a Master 128.
- **Acorn's 32016 second processor,** also known as the Cambridge Co-Processor, with the **Pandora** ROM. Ours has Pandora 2.00.
- **A way to load and save files:** a disc drive or floppy emulator, with ADFS or Acorn DFS, or an Econet file server.

An NS32081 FPU isn't required, but without one the floating-point tests only record a trap. An MMU isn't needed.
Our board has 1 MB of memory. The largest program takes 159 KB, so a smaller board may do, but nobody has tried.

**A Cambridge Workstation** has the same processor and also runs Pandora, but the probes haven't been tried on one. Its clock is faster,
so give `--cpu-hz 8000000` when you make the report.

## Running a probe

**1. Get the program.** Download it from [the latest release](https://github.com/rob-smallshire/ns32k-probe/releases/latest), or
[build it yourself](#building-the-probes). Each probe comes in three forms, and all hold the same program:

| File | For |
|---|---|
| `probe.adl` | A disc for ADFS (640 KB, double-sided) |
| `probe.ssd` | A disc for Acorn DFS (80 tracks, single-sided, 200 KB) |
| `probe.zip` | An Econet file server |

The others are `probe2.adl`, `probe2.ssd`, `probe2.zip` and so on. `proball.adl` and `proball.zip` hold PROBE8, PROBE9 and PROBEA together,
and `*EXEC PROBALL` runs all three.

**2. Copy it to the machine.**

- *Disc:* write the image to a floppy disc, or put it in a floppy emulator. **It must not be write-protected,** because the results are saved to it.
- *File server:* unpack the ZIP with a RISC OS archiver (SparkFS, SparkPlug or Info-ZIP), into a directory that you can write to. That keeps the
  load and execution addresses, which are both &1000.

**3. Start it,** with the second processor switched on.

- *Disc:* hold SHIFT and press BREAK. Or type `*ADFS` or `*DISC`, and then `*RUN PROBE`.
- *File server:* log on with `*I AM`, go to the directory with `*DIR`, and type `*RUN PROBE`. The results go to the **current directory**.

**4. Leave it alone.** It needs no attention, and shows a character for each test. The times come from the BBC's clock, so anything else that keeps the machine
busy makes them less precise.

**5. If it stops** with nothing new on the screen for a minute, press BREAK and start it again in the same way. It carries on from
where it was, and marks the test that stopped it with `H`. Do that as often as needed. PROBE6 is the most likely to stop, as it runs encodings that nobody should. If
BREAK isn't enough, switch the second processor off and on. What has been saved is kept.

**6. When it has finished,** it says so and goes back to the `*` prompt. The results are in the file that the table above names.

To start from the beginning again, first delete that file, and `RUNNING` (PROBE) or `RUN2` to `RUN7`.

[The probes, one by one](docs/probes.md) explains the characters on the screen.

## Reading the results

On a modern computer with [uv](https://docs.astral.sh/uv/) and Git:

```sh
git clone https://github.com/rob-smallshire/ns32k-probe.git
cd ns32k-probe
uv sync
uv run ns32k-probe report probe.adl            # the disc image, a ZIP, or just the results file
```

To compare your machine with ours, or an emulator with either:

```sh
uv run ns32k-probe compare results/2026-12-11-cruxinc/RESULTS yours.adl
```

`compare` is for PROBE. For the timing probes, compare your report with the one beside our results, such as
[`RESULT7-report.txt`](results/2026-12-17-cruxinc/RESULT7-report.txt).

**If the report asks for a manifest,** your program is from another build than your copy of this repository. Download the
`manifest` file from the release that your program came from, and add `--manifest` with its name.

**Please share what you find.** We have measured one machine only: an NS32016 Rev. K and an NS32081 Rev. D at 6 MHz. Results from any other would
be valuable. [Open an issue](https://github.com/rob-smallshire/ns32k-probe/issues) with the results file attached. Please say what is printed on the
processor and FPU, including date codes, and what crystal the board has.

## Checking an emulator

**[CONFORM](docs/conform.md)** runs on an emulated 32016 second processor, and says where it differs from the real one:

```
 124 D SUBPB R0, R1                                                      [pass]
 125 D SUBPB: memory, immediate and stack operands                       [fail]
```

It covers nearly every instruction, the addressing modes, flags, traps and floating point, and the quirks and timings that we measured. It can log the details of each failure to a file. Its
expectations have been checked on [a real board](results/2026-12-19-cruxinc/README.md).

## Building the probes

```sh
uv run ns32k-probe build                       # writes the probes to build/
uv run ns32k-probe conform                     # and CONFORM
```

uv installs panasm, and the [oaknut](https://pypi.org/project/oaknut-adfs/) packages that write the discs.
PROBE5 and PROBEA have a half that runs on the BBC's own 6502, so they also need [BeebAsm](https://github.com/stardot/beebasm) on the PATH.

**What ran is what is here.** PROBE4, PROBE6 and PROBE7 built from this source are identical, byte for byte, to the programs that ran on the real machine,
and [a test](tests/test_reproducible.py) makes sure of it. PROBE2 and PROBE3 have been improved since. The programs that ran are kept beside their results, as
`program2-84428AC6.zip` and so on.

[Development](docs/development.md) explains how the tests are written, and how to run a probe in an emulator.

## How the measurements are made

The second processor has no fast timer. So each measurement repeats an instruction for about a second, and uses the BBC's clock, which ticks 100 times a second. It starts on a
tick, and afterwards counts how long the next one takes to come, to get a fraction of a tick. It then subtracts the time of the same loop without the instruction. The result is good to
much better than one clock in most cases. [More detail](docs/probes.md#how-probe2-measures).

## Credits

Elliot, also known as Cruxinc, ran every probe on their Acorn 32016 second processor.

## Related projects

- [NS32000 Guide](https://rob-smallshire.github.io/ns32000-guide/): a reference to the whole family, for programmers and writers of emulators
- [panasm](https://github.com/rob-smallshire/panasm): the assembler ([documentation](https://rob-smallshire.github.io/panasm/))

## Licence

ns32k-probe is under the [MIT licence](LICENSE).
