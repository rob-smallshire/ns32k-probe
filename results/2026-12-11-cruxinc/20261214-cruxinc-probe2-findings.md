# Findings: instruction timings from the first PROBE2 run

From one run of PROBE2 build `84428AC6` on Elliot's (Cruxinc's) Acorn 32016 second processor,
received 2026-12-14. The CPU (central processing unit) is an NS32016 Rev K, with an NS32081
Rev D FPU (floating-point unit) and no MMU (memory management unit). The raw results, their manifest
and the generated report are beside this file (`RESULT2`, `manifest2-84428AC6.json`,
`RESULT2-report.txt`).

All figures are in CPU clock cycles at the board's nominal 6 MHz, per execution of the
instruction, after subtracting the time of the same kernel without it. They come from one
chip of one revision.

The run is clean:
- All 1326 rows finished, with no traps and no hangs.
- The clock calibration was the same at the start and the end (425 reads in 16 ticks).
- Repeated measurements of the same instruction agree to within about 0.03 cycles. Differences
  of a third of a cycle are real.

"ISR" below means the timing estimates in Appendix B of National's *NS32000 Instruction Set
Reference Manual* (1984).
- The FP (floating-point) figures are from Table B-2 (ISR B-12 [pdf 317]), as tabulated in
  ns32k-research `docs/analysis/ns32016-datasheet.md`.
- The integer figures are the Appendix B formulas (ISR B-1 to B-11 [pdf 306–316]), which MAME
  (the Multiple Arcade Machine Emulator, whose BBC Micro driver emulates the 32016 second
  processor) reproduces exactly. They are quoted here as MAME computed them for the same catalogue.

*Correction, 2026-12-15:* MAME uses only the low end of the ranges that the ISR gives for divides,
so some "ISR" figures for them below are too low, and the one for `QUOD` (126) is wrong. The manual's
formulas give `QUOW` 85-91, `QUOD` 117-123, `DIVD` 126-136, `REMD` 125-130 and `MODD` 122-141. So
"The other divides cost more than the ISR says" holds only for `QUO` and `DEI`, and slightly for `DIVD`.
The measurements are unaffected. ns32k-research's `docs/analysis/ns32016-ns32081-measured.md` has
the corrected comparisons.

## Why the timings are fractions

Every instruction takes a whole number of clock cycles. A single instruction is far too quick
to time directly, though, so PROBE2 times a loop:
- Each pass of the loop runs 8 copies of the kernel, then an `ACBD` (add, compare and branch,
  double word) to close the loop.
- It repeats the loop thousands of times, against the centisecond clock of the
  BBC Micro, the host computer.
- It divides the total time by the number of executions.

Each figure is therefore an average cost in a steady stream of identical instructions.
Three things make that average a fraction.

**1. Subtracting a baseline charges the interactions to the instruction under test.** NOP (no
operation) is an example:
- The NOP kernel costs 5.33 cycles per body, so 42.6 cycles per loop pass.
- The empty loop costs 2.54 per body, so 20.3 per pass.
- Adding 8 NOPs therefore added 22.3 cycles, or 2.79 each.

This is less than the ISR's 3 cycles for one NOP. The likely reason is that a stream of NOPs
lets the `ACBD` start sooner than it does in the empty loop. The saving is credited to the NOPs.

**2. Instruction fetch limits short instructions.** These points depend on the prefetch queue:
- The 32016 fetches instructions ahead of execution into a queue.
- Each fetch is a bus cycle of at least four clocks, bringing in 2 bytes
  (32016DS, National's NS32016-10 datasheet [pdf 16]).
- A taken branch empties the queue.

So a two-byte instruction can't run faster than one per 4 clocks, whatever its execution time.
`MOVD R1, R0`, `ADDD R1, R0` and `MOVQD 1, R0` all measure 4.12 cycles; the ISR gives 3.
An instruction's cost in a stream depends on whether its bytes are already in the queue, and
whether the bus is busy with its own operands. Some instances in a loop may take one cycle more
than others, and the average lands between them.

PROBE2 didn't control where each loop starts in memory. So two kernels may line up with the
16-bit bus differently, and that alone can move their averages by a fraction of a cycle.
PROBE3 starts every loop at a known alignment, and measures the effect directly.

**3. Something steals about 3% of the time, out of step with the loop.**

Evidence for the 3%:
- Fetch-limited instructions run about 3% slower than the bus allows:
  - 4.12 cycles where 4 are expected;
  - `MOVD H'12345678, R0` (6 bytes, three fetches) measures 12.48 where 12 are expected.
- Steps that ought to be one cycle measure between 0.8 and 1.4.

Something periodic is costing cycles, and because it isn't synchronised with the loop, it
averages out to a steady fraction.

There are two possible causes, and this run can't tell them apart:
- **Cycle stealing**, most likely by DRAM (dynamic random-access memory) refresh. The board's
  refresh scheme isn't described in our sources.
- **A CPU clock about 3% slower than 6 MHz.** PROBE2 converts seconds to cycles at a nominal
  6 MHz.

*Update, 2026-12-14:* the crystal is marked 12 MHz, and the TCU halves it to give 6 MHz, so the
clock isn't slow. The loss is cycles taken from the bus (see the PROBE3 findings).

Some instructions are well above their ISR figures, for example MULD at 87.1 against 83. That
excess is larger than the 3% either cause explains. Wait states are ruled out: a wait state on
every bus cycle would add a whole cycle per access, which is far more than is seen.

**The consequence for an emulator.** Cycle accuracy can't come from adding up a cycle count
per instruction. It needs a model of:
- the prefetch queue and the bus, including the cost of a taken branch emptying the queue;
- the periodic stall (once its cause is known).

The large differences between operand values, described below, come out close to whole numbers.

## Method checks

| Kernel | Hardware | ISR |
|---|---|---|
| The loop alone (`ACBD` per 8 bodies), per body | 2.54 | 2.13 |
| `NOP` | 2.79 | 3 |
| `MOVD R1, R0`, `ADDD R1, R0`, `MOVQD 1, R0` | 4.12 | 3, 4, 3 |
| `MOVD H'12345678, R0` | 12.48 | 7 |
| `MOVD` from program memory (PC relative), aligned / odd | 16.69 / 20.93 | 15 / 19 |
| `MOVD` from register relative, aligned / odd | 16.06 / 19.96 | 15 / 19 |

There are no wait states. Reading an odd-addressed double word costs 4 cycles more than an
aligned one, as the ISR says. Its TOPD, the time to transfer a double-word operand, is 7
cycles aligned and 11 odd (ISR B-2 [pdf 307]).

PROBE2's report calls the first pair of rows "absolute". They are in fact program-memory
(PC-relative) mode: in panasm, `MOVD buf1, R0` is relative to the PC, and absolute mode is
written `@buf1`. PROBE3 times both modes.

## Integer instructions

**Multiply doesn't depend on the operands.** The multiplier's bit length, a single set bit
at each position, and the multiplicand's bit length all gave the same time to within
0.03 cycles. Each is about 4 cycles over the ISR (6 for `MEID`):

| Instruction | Hardware | ISR |
|---|---|---|
| `MULB` | 38.9 | 35 |
| `MULW` | 55.2 | 51 |
| `MULD` | 87.1 | 83 |
| `MEID` | 96.9 | 91 |

**Divide barely depends on the operands.**

Quotient (`QUOD`):
- It takes 125.0 to 127.4 cycles, against the ISR's 126.
- It costs about 1.4 cycles more when the remainder is non-zero or the signs differ.
- A zero dividend is 1 cycle faster.
- The searches found every such step.

The other divides cost more than the ISR says:

| Instruction | Hardware | ISR |
|---|---|---|
| `QUOW` | 92.9–94.9 | 85 |
| `DIVD` | 128.4–137.9 | 126 |
| `REMD` | 130.0 | 125 |
| `MODD` | 139.9–141.0 | 122 |
| `DEID` | 109.0–110.1 | 97 |

The `DIVD` rows, each dividing by 3:

| Operands | Cycles |
|---|---|
| 100 / 3 | 131.0 |
| −100 / 3 | 136.9 |
| 100 / −3 | 137.9 |
| −100 / −3 | 128.4 |
| 99 / 3 (exact) | 135.3 |

The exact case is slower than the inexact one, the opposite of `QUOD`. This catalogue has too
few `DIVD` rows to explain that.

**Shifts cost 20 + |n| cycles for a count n, from 1 to 31, left or right.**
- `ASHD`, `LSHD` and `ROTD` are the same.
- `ASHB` is the same over its range.
- A count of 0 has a fast path at 15 cycles. So does a count of −32: only the count's low 5
  bits affect the time.
- MAME gives 18 + |n|, and 18 for a count of 0.

**`FFSD` scans one bit position at a time.** It takes 38 + 3p cycles for a first set bit at
position p, and 31 when no bit is set. MAME charges a flat 124, close to the hardware's worst
case of 131.

**String moves.**

| Instruction | Hardware | ISR |
|---|---|---|
| `MOVSB` | 39 + 21.1 per byte | 18 + 19 per byte |
| `MOVSD` | 39 + 29.4 per double word | 18 + 27 per double word |
| Count 0 | 11.3 | 18 |
| `MOVMD` 4 / 8 / 16 bytes | 51.9 / 70.0 / 107.5 | 47 / 64 / 98 |

The per-element excess of about 10% fits the 3% loss above together with fetch effects.

## The NS32081: times depend on the data

The ISR and AB-26 (National's application brief *Instruction Execution Times of FPU
NS32081*, in the 1986 databook) give one figure per FP operation. AB-26's are measured worst
cases. The NS32081 is in fact strongly data-dependent. Most of the variation fits one simple model:

**Shifter model.** A shift of s bits costs (s mod 8) + (s div 8) cycles. This looks like a
shifter that moves whole bytes, then single bits, at one cycle per step. Fitting a constant c
for each operation:

| Operation | Shift s | Fit | Residual |
|---|---|---|---|
| `ADDF` and `ADDL`, effective addition | the alignment shift k | 56 + shift(k) | within 0.3 |
| `SUBF`, effective subtraction | the alignment shift k (normalisation 1) | 66 + shift(k) | within 1.2 |
| `ADDF`, cancellation | normalisation k (alignment 1) | 66 + shift(k) | within 1.2 |
| `MOVDF` | 32 − (the integer's bit length) | 63 + shift(s) | within 0.3 |
| `TRUNCFD`, `ROUNDFD` of 2^k | 36 − k | 59 + shift(s) | within 0.4 |

"Within x" means every measured row lies between −0.1 and x cycles of the fit.

Observations on the fits:
- **Addition** is about 10 cycles cheaper when the signs make it an effective addition rather
  than an effective subtraction.
- **The SUBF and cancellation sweeps give identical times** for the same k. One shifts by k to
  align then by 1 to normalise; the other does the reverse. These data can't separate the
  costs of the two shifts.
- **`ADDL` follows the same formula as `ADDF`,** with the shift running out to k = 60. Double
  precision adds no cost to an add.
- **`TRUNCFD` and `ROUNDFD`:** the shift of 36 − k is a fit, not an explanation. It suggests an
  internal datapath wider than 32 bits.

Special cases outside the model:

| Case | Cycles |
|---|---|
| `ADDF` or `SUBF` with a zero operand | 31 |
| `ADDF` with equal exponents (1 + 1) | 50 |
| `ADDF` or `SUBF` with an exact zero result (1 − 1) | 46 |
| `MOVDF` of 0 | 47 |
| `MOVDF` of −1 | 79 (6 more than +1) |
| `FLOORFD` of 2.5 | 66 (as `TRUNCFD` of a similar magnitude) |
| `FLOORFD` of −2.5 | 84 (rounding down a negative non-integer costs 18 more) |

The other operations:

| Operation | Hardware | ISR |
|---|---|---|
| `ADDF`, `SUBF` | 31–75; typically 57–65 | 74 |
| `MULF` | 53.0 for all mantissas tested; 49.1 for × 0 | 48 |
| `MULL` | 67.1 for all mantissas tested | 62 |
| `DIVF` | 79.0, 80.9 or 87.0, depending on the operands' bits; 32.2 for a zero dividend | 89 |
| `DIVL` | 110.2–115.9 | 119 |
| `CMPF` | 32.5 (zeros), 34.3 (signs differ), 35.2 (greater), 43.1 (equal) | 49 |
| `MOVF`, `MOVL` | 26.1 | 27 |
| `NEGF`, `ABSF` | 28.3 | 24 |
| `MOVFL` | 30.0 | 26 |

Notes on these:
- **Multiply** is the one FP operation that doesn't depend on the data. It is about 5 cycles
  over the ISR in both precisions. The double-precision premium is 14 cycles, the ISR's 14f.
- **DIVF's searches** located nine changes between the levels. The changes fall at irregular
  mantissa values: for example, the time rises 6 cycles between divisors H'3FF574BC and
  H'3FF574BD. These probably depend on the quotient's bit pattern; mapping them needs a
  denser sweep.
- **The ISR's FP figures are not worst cases.** `MULF`, `MULL`, `NEGF`, `ABSF` and `MOVFL` all
  exceed them.

## Further work

**For PROBE3:**
- Memory-operand forms of every instruction that takes them, FP and integer. This also
  answers the open question of whether the ISR (`MULF` from memory 60, `ADDF` 86, `MOVF` load
  39) or MAME (about 8 cycles less) is right for memory-operand FP.
- Separate the two shifts in effective subtraction: sweep alignment and normalisation
  independently.
- Denser sweeps for `DIVF` and `DIVL`, and more `DIVD` sign and exactness cases.
- Give the two `FLOORFD` rows distinct labels; at present they differ only in their operand.

**For the 3% loss:** distinguish a slow clock from cycle stealing. Either measure the board's
CPU clock directly, or compare a fetch-bound kernel with an execution-bound one whose cycle
count is known.

**For the emulator:**
- Model the integer side as the ISR's figures plus the corrections above, run through a model
  of the bus and prefetch queue.
- Model the FPU's shifter explicitly.
- Neither the ISR nor MAME is adequate for the FPU.
