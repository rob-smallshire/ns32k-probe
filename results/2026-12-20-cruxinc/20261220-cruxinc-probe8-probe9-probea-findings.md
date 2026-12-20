# What PROBE8, PROBE9 and PROBEA found, 2026-12-20

The questions are in `QUESTIONS.md`. Everything here is for an NS32016 Rev K and an NS32081 Rev D.

## Can PROBE8's results be used?

**Yes, all but one test.** PROBE8 printed "Could not save" errors and stalled, but the file that arrived is complete:

- It has the right size, build number and "finished" mark. 354 of the 355 tests have a result.
- All 67 tests with a predicted answer passed.
- Where it differs from an emulator's run, it does so in patterns that make sense, not at random.
- The 42 divisions all fit one rule, which was written down before the run.

**What went wrong, from Elliot's photograph of the screen.** In the run it shows, all was well up to the `constant` group. Then:

| On the screen | What it means |
|---|---|
| 15 marks, then "Could not save: Bad command" | The save after `constant.add` failed |
| One mark, then the same error | The save after `constant.movq` failed |
| One mark, then `const-tos` with six marks | Saving worked again |
| Nothing more | `constant.pointer` hung, as the file says |

- Both failed saves were of `RUN8`, which only holds the number of the test about to run. No save of `RESULT8` failed in that run.
- Every group before `constant` had finished and been saved before the first error.
- So `ADDD` and `MOVQD` to a constant upset the next file operation, and `MOVD` to one didn't. In PROBE6 too, `MOVD` survived while
  `ADDD` and `MOVQD` (tests 304 and 305) crashed.

**Why they do that isn't known.** The harness puts `saved_sp` back before it next saves, so a write to `saved_sp` alone can't explain it.

## Behaviour (PROBE8)

| # | Question | Answer on this chip |
|---|---|---|
| B13 | `CHECKi` with negative numbers and bounds | All 57 as predicted: an unsigned subtraction in 32 bits, in bounds and out |
| B14 | `DEIi` when the quotient is far too long | One rule gives all 42. See below |
| B15 | `FFSi` from a start beyond the operand | From every start up to 255: an operand of ones is found at the start itself, and an operand of 1 is not found. That is as if the sign bit went on for ever (inferred) |
| B16 | When do conversions miss the inexact flag? | For some negative numbers that end in .75. See below |
| B17 | `MOVLF` of reserved operands | NaNs and infinities trap as an overflow (TT = 2), not as a reserved operand. Denormalized numbers give a zero of the same sign, with an underflow (FSR = H'11), and trap if UEN is set. So does minus zero. `MOVFL` does trap them all as reserved operands (TT = 5) |
| B18 | The top byte of SP, FP, SB and INTBASE | Not kept: it reads back as 0 |
| B19 | `MOVSUi` and `MOVUSi` in user mode | **`MOVSUB` and `MOVUSB` copy, and don't trap. The W and D forms trap ILL.** The flags make no difference. In supervisor mode all six copy, and a register operand is taken as an address |
| B20 | `BICPSRD` and `BISPSRD` in user mode | Trap ILL, as the W forms do. `LPRD SP` doesn't trap |
| B21 | The MMU's instructions in user mode, with no MMU | Trap UND, not ILL |
| B22 | Where does a write to a constant go? | Not simply to the last address used. See below |

### `DEIi` (B14)

A divider that shifts and subtracts gives every quotient and remainder, in B, W and D, if:

- it first compares the high half with the divisor and subtracts once, throwing that quotient bit away;
- it then takes n steps, for an operand of n bits;
- its remainder is kept to n + 1 bits.

With remainders of other widths, or without the first step, at most 32 of the 42 are right. The true quotient's low half and true remainder
come out in 12.

### The missed inexact flag (B16)

The flag stays clear, and IEN doesn't trap, though the result is inexact:

| Instruction | Numbers that miss it | Nearby numbers that don't |
|---|---|---|
| `TRUNCfi` | -0.75 (to 0), -2.75 (to -2) | -1.75 (to -1) |
| `ROUNDfi`, `FLOORfi` | -1.75 (to -2) | -0.75 (to -1) |

All four rounding modes agree, and so do single and double precision where both were tried. Each miss is a negative number, ending in exactly .75, with
an even result. Positive numbers never miss, nor do -0.5, -0.875 and -0.999. The rule is inferred from these few numbers.

### A write to a constant (B22)

The write went to the address set by:

| What came before | Where the write went |
|---|---|
| A memory destination: `MOVD R1, 8(R3)`, `ADDQD`, `MOVD` from memory to memory | That destination |
| `CMPD 0(R3), 8(R3)` | The second operand, though it is only read |
| A push, a pop, a read of `TOS`, `BSR`, `RET` | That stack slot |
| `MOVSB` | The last byte of its **source** |

These did **not** set it: a first operand that is only read (based, absolute or indexed), `ADDR`, a branch, arithmetic between registers, and
`SAVE`. After those the write went somewhere that the test doesn't record. For `MOVD` it may be the harness's own `saved_sp`, the last memory
destination before the test, which would fit PROBE6. For `ADDD` and `MOVQD` that can't be all that happened (above).

With a scaled index, `<constant>[R6:B]`, the write went to the address of the last operand read, plus the index. So the chip
seems to keep an address for each of the two operands (inferred).

## Timing (PROBE9)

Clocks at 6 MHz, less the loop. "The model" is the timing model as it was before this run. It has since been corrected with these results.

| # | Question | Answer |
|---|---|---|
| T11 | Trap and `RETT`, apart | The model has the sum right, within 1%, but the split wrong: the trap takes about 28 clocks less than it says, and `RETT` about 23 to 28 more. `RETI` takes 28 more than `RETT`. A traced instruction costs about 136 to 138 clocks with a handler of `RETT 0` |
| T12 | `SETCFG`, and format 7 with length 10 | `SETCFG [F]` takes 18. `MUL` and `QUO` with length 10 take as long as the D forms |
| T13 | Why does the Tube cost more? | It costs about 0.8 to 1 clock more than RAM, not 2: 0.8 for a read, 0.9 for a write, and 0.9 in PROBE5's own loop. The ROM and the links cost the same as RAM. In that loop the model is 2.4 clocks too quick for RAM too, which made the gap look bigger |
| T14 | Does `CHECKi` read the lower bound when the number is above the upper? | **Yes.** Odd addresses cost about 8 clocks more in `CHECKW`, for two bounds, as they do when the number is within. It is the waiting that is shorter |
| T15 | `SBITi`, `CBITi`, `IBITi` in memory | Within 1.3% of the model, except with a constant offset: 1 to 2.4 clocks quicker than it says |
| T16 | Conversions of 0.0 | 35 clocks to a byte and 37 to a double word, for either sign: about 30 fewer than for 1.0 |
| T17 | `ADDF` to memory | 2.6% more than the model. `SUBF` and `MULF` to memory are 3 to 4% more |
| T18 | The guide's loop, and `DIVF` | The loop is still up to 8% quicker than the model. **The SRT divider predicts all 24 new divisions, within 0.25%** |

## Interrupts (PROBEA)

No interrupt was lost. Each figure includes the handler.

| Interrupt | Clocks |
|---|---|
| NMI, left with `RETT` | 190 |
| INT, left with `RETT` | 194 |
| INT, left with `RETI` | 207 |

- **NMIs nest.** Three NMIs, 40 µs apart, with a handler of about 150 µs, nested 3 deep: a second is taken before the first's `RETT` (T20).
- `WAIT` ended at every one of 1,026 interrupts, of both kinds (T21).
- They cost 10 to 16 clocks more when they interrupt a long instruction or a loop that reads memory.
