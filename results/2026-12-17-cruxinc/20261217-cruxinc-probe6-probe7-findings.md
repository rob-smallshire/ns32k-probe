# Findings: behaviour and the remaining timings, from PROBE6 and PROBE7

From PROBE6 build `8DF2FA55` and PROBE7 build `B924E694` on Elliot's (Cruxinc's) Acorn 32016 second
processor, received 2026-12-17: an NS32016 Rev K and an NS32081 Rev D at 6 MHz, with no MMU. Other revisions
may differ. The files are described in the [README](README.md), and the question numbers are those of
[QUESTIONS.md](../../QUESTIONS.md). Most of PROBE6's tests ran once each.

## Summary

- **PROBE6: 377 tests.** All 137 with a documented answer agreed with it, 238 had no documented answer and were
  recorded, and 2 crashed the machine.
- **PROBE7: 943 rows,** all measured, with no traps or hangs. The clock read 6796 and 6798 times in 256 ticks at
  the start and end, so it was steady.
- Every question has an answer except P25, and a small part of B2 and of P11.

## Why tests 304 and 305 crashed

**Corrected 2026-12-19.** This section has twice been wrong. It first said that a constant as the destination writes to
the stack pointer. It then said that test 303 ran in an earlier run than test 313, so that the two couldn't be
connected. But results are saved only at the end of each group of tests, so after each crash the probe ran 303 again,
and 303 and 313 ran in the same start. The crashes and the recorded values have not changed.

**A constant as the destination seems to write to the last memory address that the CPU used for an operand.** This is
inferred, not measured directly. Just before each test, the harness stores SP in a variable, `saved_sp`, with
`SPRD SP, saved_sp`. Only registers are loaded after that, so `saved_sp` is the last address. After the test, the harness loads SP
from the variable again. So a test that writes to a constant changes the SP that the harness goes back to:

| Test | Instruction | Written to `saved_sp` | Result |
|---|---|---|---|
| 303 | `MOVD R0, <constant>`, R0 = H'12345678 | H'12345678 | SP = H'345678, after the cut to 24 bits. Some memory answers there, presumably the board's 1 MB repeating, so the tests go on. Test 313 records this SP |
| 304 | `ADDD R0, <constant>`, R0 = 1 | H'A2A2A3 in the low 24 bits: 1 more than the constant, which is H'A2A2A2A2 | No RAM for the stack: a crash |
| 305 | `MOVQD 3, <constant>` | 3 | The next push runs off the bottom of memory: a crash |

Tests 301 and 302, `MOVB` and `MOVW`, would change only the low part of SP, which does no harm.

An emulator of the Acorn board was given this rule, and nothing else was changed. It then gave the same results as the board
in all 377 tests, with 304 and 305 hanging and 4 starts recorded. Before, it differed in test 313 and recorded 3 starts. That shows that the rule is enough to
explain what we saw, but not that the chip has no other rule that would do the same here. A direct test is planned.

A stray stack would also explain the corrupted screen. The damaged file could come from either crash, or from a
BREAK during a save. Its length alone was enough for the probe to say it was "not from this build".

The constant itself, in the instruction stream, was unchanged after `MOVB`, `MOVW` and `MOVD`.

## Behaviour: the answers

| # | Question | Answer on this chip |
|---|---|---|
| B1 | Does `ADDR` keep 32 bits? | Yes, for every scale, and for negative and register bases |
| B2 | `DEIi` when the quotient doesn't fit | No trap. See below |
| B3 | The most negative number ÷ -1 | `QUO` and `DIV` leave it as it was, `REM` and `MOD` give 0. No trap, and no flag changes |
| B4 | Does division by zero leave everything alone? | Yes: registers, memory and flags, for `QUO`, `REM`, `DIV`, `MOD` and `DEI` |
| B5 | `MEIi` and `DEIi` with R1, R3, R5, R7 | The pair of Rn is R(n XOR 1), for B, W and D |
| B6 | Does `MEIi` to `TOS` move SP? | No. Nor does `DEIi` |
| B7 | `BISPSRD` and `BICPSRD` | No trap. The low bits work; the upper half of the operand did nothing |
| B8 | Data addresses above 24 bits | They wrap at 24 bits, for loads, stores, displacements, absolute and scaled index |
| B9 | Double precision in odd F registers | As a source it reads as 0. As a destination, nothing is written. See below |
| B10 | Undefined operations in valid formats | All 52 tried trapped, 50 of them UND. They include formats 12, 15 and 19, and the MMU's instructions with no MMU. The two sent to the FPU (format 11, 0011 and 1001) trapped FPU |
| B11 | Operands that make no sense | See below |
| B12 | Shifts by the length or more | See below |

### Shifts and rotations (B12)

**The count is taken modulo 32, whatever the length, keeping its sign.**

| Count | `ASHi`, `LSHi` | `ROTi` |
|---|---|---|
| ±32, ±64, -128 | Nothing changes | Nothing changes |
| 33 | The same as 1 | The same as 1 |
| 127 | The same as 31 | The same as 31 |
| 8 or more on a byte, 16 or more on a word | All bits shifted out: 0, or all sign bits for `ASHi` to the right | Goes round again |

PROBE7's times agree: a count of 32 or 64 takes as long as 0, 33 as long as 1, and 127 as long as 31.

### `DEIi` (B2)

- **Usually the quotient is cut to its low half,** and the remainder is right. This held in the seven other cases,
  which include the high half equal to the divisor, and just above it.
- **Not always.** With a high half of all ones, `DEIW` and `DEID` gave a quotient of all ones and a remainder
  larger than the divisor (H'31 for a divisor of H'10). `DEIB` was still right.

So software can't rely on it.

### Odd F registers (B9)

`MOVL F1, F2` sets F2 and F3 to 0, and `MOVL F0, F3` changes no register. `ADDL F1, F2` adds 0, `TRUNCLD F1, R0`
gives 0, and storing F1 writes eight zero bytes. `MOVLF F1, F0` gives 0 and FSR = H'11, just as `MOVLF` of a real
zero does on this revision (PROBE4). Nothing trapped.

### Operands that make no sense (B11)

| Case | What happened |
|---|---|
| A constant as the destination | Seems to write to the last memory address used for an operand (above): inferred |
| `ADDR <constant>, R1` | R1 = the address of the byte after the instruction |
| `ADDR R2, R1` | R1 = the contents of R2 |
| `JUMP R3`, `JSR R3` | Jump to the address in R3 |
| **Addressing mode 10011** | **Memory relative, based on PC.** It read the double word that such a mode would, at a pointer taken from the instruction's own bytes. One test, but no other address in the program holds that value |
| `<constant>[R4:B]` | Read 0: not the constant |
| A scaled index on a scaled index | Only one index counted, the outer one |
| `MOVSB` with U/W = 10, R0 = 0 | Did nothing |
| `SPRD` of registers 1 to 7 | **Reads R1 to R7** |
| `SPRD` of register 11 | Gives the address of the instruction itself |
| `SPRD` of register 12, CFG on an NS32532 | Gives 8. **It doesn't trap** |
| `ADDR` with length B or W | Doesn't trap: stores the low byte or word of the address |

So the processor register numbers seem to be the chip's own register numbers, general registers included, and
PC is 11. Mode 10011 fits that: FP, SP and SB are 8, 9 and 10, and modes 10000 to 10010 use them in that order.

### Other results

- **`MOVSUi` and `MOVUSi`** work as plain moves with no MMU, in supervisor mode.
- **A field longer than 25 bits** that runs past four bytes is cut: `EXTSD` fills with the sign, and `INSSD`
  doesn't write a fifth byte. In a register, neither takes bits from the next register.
- **Bit offsets in a register** are taken modulo 32, for `TBITD` and `EXTD`.
- **`FFSD`** sets F, and the offset to 0, when the only 1 bits lie below the start. Starts of 32 or more gave no
  clear rule: from 32, a base of 1 wasn't found; from 40, a base of all ones was.
- **Rev N faults:** the indexed address fault (UI85 item 5) and the `TOS` shift fault (item 6) never appeared, in
  2000 tries of each of eight forms.
- **`MOVMD` of 6 double words** moves 2. Until now this was only inferred, from times.

## Timing

Clocks for one execution at 6 MHz, with its baseline taken off.

### Traps (T9)

| Trap | Clocks, with its handler |
|---|---|
| `SVC`, `BPT` | 175 |
| `FLAG` | 179 |
| Undefined instruction | 174 |
| Dividing by zero | 189 (`DEID`), 196 (`QUOD`) |

The handler is `ADDQD 1, 0(SP)`, which takes 28 clocks by itself, and `RETT 0`. So a trap and its return cost
about 150 clocks, or 25 microseconds. `FLAG` takes 6 when F is clear.

### Simple instructions and registers (T1 to T8, T10)

- **As assumed:** `ADD`, `SUB`, `ADDC`, `SUBC`, `AND`, `OR`, `XOR` and `BIC` take the same time in every form:
  4 clocks between registers, 17 from memory, 24 to memory and 33 from memory to memory, for double words.
- **`ABSD`** takes 1 to 2 clocks more for a negative number. `NEGD`'s time doesn't depend on the sign.
- **`LPR` is slow:** 42 clocks for FP, SP, SB and MOD and 46 for INTBASE and PSR, but 25 for UPSR. `SPR` takes 26 to 29.
- **`BISPSRB`** takes 34 to 37 clocks, and `BISPSRW` 46. `BICPSR` is the same.
- **`MOVSU` and `MOVUS`** take 49 clocks more than `MOV`.

### Saving registers (P21)

| | No registers | One | Each one more |
|---|---|---|---|
| `SAVE` | 9 | 27 | 11 |
| `RESTORE` | 9 | 32 | 12 to 13 |
| `ENTER` | 21 | 38 | 11 |
| `EXIT` | 24 | 45 | 11 to 13 |

### Searching for a bit (P1)

`FFSi` behaves as if it first shifts the base down to the start, at about 1 clock a bit. If nothing is left it stops.
Otherwise it searches upwards, at about 3 clocks a bit. So a later start makes a successful search quicker, and a
failed one slower. That is inferred from the times.

### Strings (P22, T7)

Clocks for each further element, at even addresses:

| | B, W | D | Translated (`ST`) |
|---|---|---|---|
| `MOVS` | 21 | 29 | 37 |
| `MOVS` with `U` or `W` | 30 | 36 | 37 |
| `CMPS`, with or without | 43 | 52 | 51 |
| `SKPS`, with or without | 31 | 35 | 38 |

Odd addresses add about 8 clocks an element to `MOVS` and 9 to `CMPS`, for words and double words.

### `DIVF` and `DIVL`: the 6-clock step (P11)

**It looks like a final correction, for when the divider's last step overshoots.** The sample was 97 `DIVF`s and
32 `DIVL`s. `DIVF` takes one of four times:

| | No correction | Correction |
|---|---|---|
| Dividend's significand at least the divisor's | 79 | 85 |
| Dividend's significand smaller | 81 | 87 |

For `DIVL` they are 108, 114, 110 and 116.

Let x be the quotient of the two significands, times 2^25 for `DIVF` or 2^54 for `DIVL`. What decides is the fraction
of x:

| Fraction of x | `DIVF` | `DIVL` |
|---|---|---|
| 0: the division is exact | Never corrected (24 of 24) | None tried |
| Below 0.13 | Never | Never |
| In between | Either | Either, from 0.26 to 0.45 |
| Above 0.76 | Always | Always, above 0.47 |

The overlap is what a divider that chooses its digits from an estimate would give (SRT division).

**A radix-2 SRT divider predicts every one.** This was found later the same day. Simulate the textbook version, with
its remainder kept as a sum and a carry, for 26 steps (`DIVF`) or 55 (`DIVL`). The extra 6 clocks come exactly when
the final remainder is negative. That is right for all 229 distinct divisions between registers in PROBES 2, 3 and 7.
Non-restoring division gets 177. Chosen on PROBES 2 and 3 alone, the divider predicts all 46 of PROBE7's new
divisions. So the NS32081 Rev. D very probably divides this way, though that is inferred from timings. [The timing model](../../docs/timing-model.md) has the details.

### The guide's loop over an array (P12)

| The loop's first instruction | Measured, an element | Model |
|---|---|---|
| Even address | **46.3** | 50.8 |
| Odd address | 51.0 | 52.0 |

The prediction was 10% too slow for the usual case.

### `ADDF` to memory (P25)

Still not explained. The new rows are there for a refit to use.

## The timing model

The model was made from PROBE2 to PROBE4, so this is its first test on rows it hadn't seen. It could run 734 of
PROBE7's rows; the rest use instructions or forms that it doesn't know.

| Group | Rows | Mean error | Worst |
|---|---|---|---|
| strings | 142 | 1.5% | 10% |
| loops | 16 | 1.8% | 9% |
| divide | 132 | 2.3% | 5% |
| modes | 49 | 3.1% | 23% |
| float | 96 | 3.4% | 28% |
| multiply | 37 | 4.5% | 18% |
| simple | 46 | 5.1% | 29% |
| calls | 14 | 5.9% | 18% |
| bits | 120 | 8.6% | 48% |
| system | 8 | 10.1% | 34% |
| shifts | 72 | 39.9% | 188% |
| **all** | 734 | 7.5% (median 1.8%) | 188% |

Traps and frames have one row each here, the empty loop. The large errors have a few causes:
1. **Shift counts of 32 or more:** the model doesn't take them modulo 32.
2. **Shifts of memory:** it is 13 clocks too slow by a count of 0. It is also too slow for several other results
   stored in memory, such as divisions, decimal and `TRUNCfi`.
3. **`INDEXB` and `INDEXW`:** it varies with the length, but the chip takes 92 clocks for all three.
4. **`FFSi`** from a start above 0.
5. **Small errors that show in short instructions:** `ADDR` is 1 to 2 clocks slower than modelled, `ANDD` between
   registers 2 quicker, and `MOVZiD` between registers 4 slower.

### After refitting

The same day, the model was corrected, taught the remaining instructions and fitted to all four probes. Its mean
error over PROBE7 is now about 1%, and over all 2,837 rows 0.67%, or 0.55% with the exact rule for division. Two rules came out of it:
- **A long instruction after a short one takes a clock or two more** than after another long one. `MOVD` then
  `MULD` costs about 5 clocks more than `MULD` alone, and each further `MOVD` about 3.
- **`MEI` and `DEI` move each half of their double-length operand separately,** so a byte costs as much as a word.

The array loop, at 46.3 clocks when it starts at an even address, is still not explained: the model now says 50.6. [The timing model](../../docs/timing-model.md) says
what else was tried.

## What follows from this

- **The model** needs these corrections, the new instructions, and a refit.
- **ns32k-research:** OI-2 (data), OI-5, OI-6, OI-8 (`ADDRB` and `ADDRW`), OI-11 and OI-13 can be settled for this
  chip. OI-4 can too, except for any encodings not tried.
- **The guide:** most of its open questions are answered, and the tables of untimed instructions can go. Its
  array loop needs the measured times.
- **PROBE6's harness** should keep a test from damaging the results, if there is ever another round: restore SP
  after every test, save after each risky one, and check the header before saving.
