# Findings: the first run of CONFORM on a real board

One NS32016 Rev K and one NS32081 Rev D, 2026-12-19. Other revisions may differ. Test numbers are those of the builds in the
[README](README.md). Page numbers are those of National's *Instruction Set Reference Manual* (ISR).

## Summary

- **1,077 of 1,087 tests passed, and the same ten failed in both runs.** The logs of the two runs are identical.
- **The ten failures are four differences between the chips and the manual.** The expectations came from our reading of it, and had never run on a board.
- None of the four is in the lists of faults that we have. The NS32016 lists start at Rev. M, and this is a Rev. K. The NS32081 list for Rev. D is BUGS89 [pdf 68-70].
- Everything that PROBE, PROBE2, PROBE3, PROBE4, PROBE6 and PROBE7 had measured, and that CONF5 repeats, came out the same: 283 behaviours and 39 timings.

## 1. `CHECKB` and `CHECKW` with a negative lower bound (CONF2, 152 and 153)

ISR 5-38 says that the result, *src* - lower bound, is zero-extended to 32 bits. Here the number is 27, and the bounds -100 and 100:

| | Expected | Got |
|---|---|---|
| `CHECKB` | `0000007F` | `FFFFFF7F` |
| `CHECKW` | `0000007F` | `FFFF007F` |

Both fit a 32-bit subtraction of the two numbers taken as *unsigned*: H'1B - H'9C is H'FFFFFF7F, and H'1B - H'FF9C is H'FFFF007F (inferred, from one case of each length). F was
right. Cases where the number and the lower bound were both negative, or both not, gave the documented result, and so did `CHECKD`.

So it goes wrong when the lower bound is negative and the number isn't. The low byte or word is right. The result is meant for use as an index, so this matters.

## 2. `MOVSUB` in user mode (CONF3, 229)

ISR 2-26 and 5-107 say that `MOVSUi` traps ILL in user mode. `MOVSUB 0(SB), 4(SB)` copied the byte instead. The ILL that was logged came later, at H'143D. That is in CONFORM's
own code after the test, at an `SPRW PSR`, which is privileged.

`MOVUSD 0(SB), 4(SB)` did trap, at the instruction, and copied nothing (test 230). We tried `MOVSU` only as a byte and `MOVUS` only as a double word, so we can't say whether the instruction or
the length makes the difference.

## 3. `MOVLF` of reserved operands (CONF4, 100)

ISR 3-13 says that a reserved operand causes an invalid operation, TT = 5, in anything but a simple move.

| Source | Expected | Got |
|---|---|---|
| NaN, `7FF80000 00000000` | Trap, TT = 5 | Trap, TT = 2: overflow |
| Infinity, `7FF00000 00000000` | Trap, TT = 5 | Trap, TT = 2: overflow |
| Denormalized, `00000000 00000001` | Trap, TT = 5 | No trap. The result is 0, with UF set and TT = 1 |

`MOVLF` seems to look only at the size of the exponent (inferred). The known fault, that zero reports an underflow, fits that too. `MOVFL` and the arithmetic instructions treat reserved operands as
the manual says.

## 4. `TRUNC` of -0.75 (CONF4, 124 to 126 and 130 to 132)

The integer, 0, was right, but IF stayed clear and TT was 0. Both should say "inexact". All six forms did the same, from memory and from a register.

National lists the opposite fault for Rev. D: exact results reported as inexact. `ROUND` and `FLOOR` of -0.75, which give -1, did report it.

This was the only number between -1 and 1 that the `TRUNC` tests tried with the FSR's rounding mode at 0, to nearest. 0.75 was tried in mode 3, -0.5 and -0.25 in mode 2, 0.5 in mode 3 and 0.25 in
mode 1, and all were reported. So the cause may be the value, the sign or the mode.

## What hadn't been tried on a board before

- **RAM repeats every megabyte,** at H'100000, H'400000 and H'700000, and **ROM at H'F08000 is the same as at H'F00000**. We had only traced these on the circuit diagram.
- **Addressing mode 10011** is memory relative with PC as its base. PROBE6 had suggested it, in one test.
- **N and L in the PSR** were both clear as each program started. PROBE and PROBE6 found them set, so they aren't a fixed part of how Pandora starts a program.

## What changed in CONFORM

The four differences are now tests of kind B, with the board's results as the expectations: 182 and 183 in CONF2, 229 in CONF3, and 152 to 159 in CONF4. The other cases of those tests stay as
they were, as kind D. The new build hasn't run on a board, but every expectation in it comes from the manual and passed here, or from these logs.
