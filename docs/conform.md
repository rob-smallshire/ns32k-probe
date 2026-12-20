# CONFORM: does it behave like a real Acorn 32016?

CONFORM checks an emulator of Acorn's 32016 second processor against what the real one does. It runs under Pandora, and needs nothing
but the emulated machine: it knows what every test should give, and says `[pass]` or `[fail]`.

**A real board passes all 1,168 tests.** It [ran these builds](../results/2026-12-20-cruxinc/conform/README.md) on 2026-12-20. An earlier version, the day before, had ten failures in 1,087 tests. They showed where the chips differ from National's manual,
and those tests now expect what the board did. [The findings](../results/2026-12-19-cruxinc/20261219-cruxinc-conform-findings.md) describe them. CONF5 then gained 71 tests, from what PROBE8 and PROBE9 measured on the same board.
See also [what the evidence is](#what-the-evidence-is).

## The programs

It is five programs, so that each fits on a DFS disc with room for its log. A test is one line on the screen, and has one or more *cases*: the same code
with other operands.

| Program | Tests | Number | Cases |
|---|---|---|---|
| `CONF1` | Moves, arithmetic, decimal arithmetic, logic and shifts | 183 | 4086 |
| `CONF2` | Comparisons, all conditions with all flags, bits, bit fields, arrays, and random sequences of instructions | 183 | 2321 |
| `CONF3` | Addressing modes, strings, blocks, branches, calls, stack frames, modules, processor registers, traps and user mode | 239 | 901 |
| `CONF4` | Floating point: arithmetic in each rounding mode, exceptions, conversions and comparisons | 159 | 2062 |
| `CONF5` | What we measured on a real board: quirks, faults, undefined operations, user mode, Pandora, and timing | 404 | 1308 |

Each takes about a minute or less at the board's speed, and CONF5 about two and a half.

## Getting it

`uv run ns32k-probe conform` builds it in `build/`:

| File | For |
|---|---|
| `conf1.ssd` to `conf5.ssd` | Discs for Acorn DFS, one program each. SHIFT-BREAK runs it, and keeps a log |
| `conform.adl` | One disc for ADFS, with all five |
| `conform.zip` | All five, for an Econet file server: unpack it there with a RISC OS archiver |
| `conf1.txt` to `conf5.txt` | What every test does: its code, and what each case starts with and expects. Read these when something fails |

The ADFS disc and the ZIP also have `CONFALL`. `*EXEC CONFALL` runs the five in turn, and leaves their logs in `LOG1` to `LOG5`.

## Running it

At Pandora's prompt, type the program's name, with options after it:

```
CONF3
```

**It writes a log,** `LOG3` for `CONF3`, in the current directory, with all that is on the screen and the details of every failure. That is the file to send us. The
disc must not be write-protected; if the log can't be written, the program says so at the start and at the end.

| Option | Does |
|---|---|
| `-L file` | Writes the log to this file instead |
| `-N` | Writes no log |
| `-D` | Shows the details on the screen too |
| `-A` | Gives details of every failing case, not just the first four of a test |
| `-F` | Lists only the tests that fail |
| `-T n` | Runs only test n. Also `-T n-m`, and `-T n-` for n onwards |
| `-K letters` | Runs only these kinds of test: see below |
| `-P` | Stops at each screenful. SHIFT continues |
| `-H` | Lists the options |

With `-T` or `-K` there is no log unless you give `-L`, so that trying a few tests again doesn't replace the log of the whole run.

ESCAPE stops the run. **If it hangs,** note the last number on the screen, since the log may not have been saved. Then go on after that test: if it was 120, type `CONF3 -T 121- -L LOG3B`.

The end of the run looks like this:

```
 331 T IBITD R1, 0(R3)                                                   [fail]
 332 T EXTD R1, R2, R0, 8                                                [pass]

                                passed  failed  skipped
M Measured on the board            124       0       0
B Quirk: undocumented or a fault   159       0       0
P Pandora and the board             11       0       0
T Timing, measured                  38       1       0

Failed: 331
```

The floating-point tests are skipped if there is no FPU.

**The details of a failure** give what the case started with, where that isn't the standard state, and then each thing that came out wrong:

```
  13 D ADDF F0, F2, rounding to nearest                                  [fail]
       case 9: F0  =33800000 F2  =3F800000
              FSR   got 00000000  expected 00000046
```

Every register, the PSR, the FSR, the F registers, SP, FP, SB, MOD, the trap and its PC, and the 64 bytes of memory around the operands are compared, so a test
also fails if an instruction changes something that it shouldn't. `+12` is the double word 12 bytes into that memory.

## What the evidence is

The letter before a test's title is its kind.

| Kind | The expectation comes from | Has it run on a real board? |
|---|---|---|
| **M** | A manual, and our measurements agree | Yes, in PROBE, PROBE6 or PROBE8 |
| **B** | Our measurements only: no manual says, or the chip differs from its manual | Yes, in PROBE, PROBE4, PROBE6, PROBE8 or CONFORM itself |
| **D** | National's *Instruction Set Reference Manual* | Yes, in CONFORM. Where the board differed, the test is now of kind B |
| **P** | Pandora, and how the board decodes addresses | Yes, in PROBE, PROBE6 or CONFORM |
| **T** | Our timings | Yes, in PROBE2, PROBE3, PROBE7 or PROBE9 |

- **It has run on one board,** with one revision of each chip. If a D test fails on another, that would be worth knowing,
  so please [tell us](https://github.com/rob-smallshire/ns32k-probe/issues), with the log.
- **Most of the B tests belong to one pair of chips,** an NS32016 Rev. K and an NS32081 Rev. D. An emulator of another revision is right to fail some: the
  NS32081 Rev. E, for example, corrected some of the faults that CONF4 and CONF5 look for. `-K MDPT` leaves the B tests out.
- **T tests allow 3%,** or 2 hundredths of a second if that is more. They are for a board at 6 MHz with Acorn's memory refresh.
- **Some P tests are for a 1 MB board,** and say so. They should fail on a 4 MB one.

## What it doesn't test

- **Instructions that can hang the real chips,** because of faults that National lists or that PROBE6 met: `CMPf` of an infinity, NaN or denormalized number; `ROUND`, `TRUNC` and `FLOOR` to a byte or word from an
  immediate; a constant as a destination.
- **Cases that National says go wrong on these revisions,** beyond those we measured: a scaled index as the first operand of `EXTSi` or `FFSi` on a register or `TOS`, and an underflow with only the inexact trap on.
- `WAIT` and `DIA`, and interrupts. `RETI` is only timed.
- The MMU. Its instructions are only checked to trap when there isn't one.
- The sign of a zero from a subtraction, a multiplication or a division. National doesn't define it, so the tests ignore it.
- The Tube, which is [PROBE5](probes.md)'s subject.

An interrupt from the Tube in the middle of a few tests, such as those that load SB, would spoil them. There is normally none while the program runs. If
a single failure doesn't repeat, that may be why.

## Trying it on emulators

On 2026-12-20 a development build of Beebium (`ff8692c1`) passed all 1,168 tests. Its logs are the same as [the real board's](../results/2026-12-20-cruxinc/conform/README.md), byte for byte. B-Em, with CONFORM's first version, failed 53 tests in CONF1, 10 in CONF2, and most of CONF4: it
doesn't set the FSR, and it misses some overflow flags. It wasn't tried with CONF3 and CONF5, as it lacks most traps.

`tools/beebium-run.py` runs one program in Beebium, prints the screen, and fetches the log.

## How it is made

The tests are in `src/ns32k_probe/conform/`, in Python:

| Module | Holds |
|---|---|
| `model.py` | What a test, a case and a group are, and the standard starting state |
| `integers.py`, `memory.py`, `control.py`, `floating.py`, `measured.py` | The tests |
| `reference.py`, `machine.py`, `softfloat.py` | What the manual says each instruction does: the source of the expectations |
| `suite.py` | Which tests go in which program |
| `generate.py` | Turns tests into panasm source and a catalogue |

`data/conform.s` is the program around them, which runs on the 32016. `data/measured.tsv` and `data/timings.tsv` hold the recorded results; `tools/conform-outcomes.py`
writes them from the files in `results/`.

**Expectations come from the manuals or from a real board, never from an emulator.**
