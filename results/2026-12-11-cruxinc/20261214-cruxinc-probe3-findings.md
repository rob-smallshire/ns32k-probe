# Findings: instruction timings from the first PROBE3 run

These findings come from one run of PROBE3 build `3A57B202` on Elliot's (Cruxinc's) Acorn 32016
second processor, received 2026-12-14. The board has:
- an NS32016 Rev K CPU (central processing unit);
- an NS32081 Rev D FPU (floating-point unit);
- no MMU (memory management unit).

The raw results, their manifest and the generated report are beside this file: `RESULT3`,
`manifest3-3A57B202.json` and `RESULT3-report.txt`. The PROBE2 findings
(`20261214-cruxinc-probe2-findings.md`) explain why the figures are fractions. This file assumes
that explanation.

All figures are in CPU clock cycles, taking the board's clock to be the nominal 6 MHz. Each is
per execution of the instruction, after subtracting a baseline kernel. Unless a row says
otherwise, the baseline is the loop alone. Where an instruction needs its operand reset each
time, the baseline is the loop plus the reset.

**The run is clean.**
- All 891 rows finished, with no traps and no hangs.
- The program counted clock reads over 256 ticks, at the start and the end of the run. The two
  counts, 6745 and 6742, agree to 0.05%.
- Repeated measurements agree to about 0.05 cycles.

**The comparison column.** "ISR" means the formulas in Appendix B of National's *NS32000
Instruction Set Reference Manual* (1984). The ISR column gives them as MAME (the Multiple Arcade
Machine Emulator) computed them for the same catalogue. MAME reproduces those formulas, so its
figures are the manual's, not an independent measurement.

*Correction, 2026-12-15:* MAME doesn't follow the manual everywhere, so four comparisons below are
wrong. The measurements are unaffected.
- **Branches.** The ISR does allow for refilling the queue: about 10 cycles more than its table's
  figure (ISR B-3 [pdf 308]). MAME leaves that out. With it, a taken branch is 16 (measured 16.7),
  `BSR` and `RET` 42 (51.8), `JSR @` and `RET` 52 (51.8), and `CXP` and `RXP` 92 (98.3).
- **Floating-point memory operands.** The ISR adds 12 cycles for a single and 23 for a double, not 3
  and 11. The hardware still takes longer: about 17.5 and 32.
- **Divides.** The ISR gives ranges, not one figure. Those for `DIVD` (126-136) and `MODD` (122-141)
  fit well.
- **Exact `DIV`.** An exact division is 4 cycles slower only when the signs agree. When they differ it
  is about 2 cycles faster.

ns32k-research's `docs/analysis/ns32016-ns32081-measured.md` has the corrected comparisons.

## Mistakes in the catalogue

Two sets of rows don't measure what their titles say.

- **MOVMD with more than 4 double words, and CMPMD 16.** A block instruction moves at most 16
  bytes (ISR 5-102), so these rows asked for blocks that aren't allowed. They nonetheless tell
  us something about the silicon (see "Blocks and strings").
- **CMPSB beyond 16 bytes, and CMPSD beyond 4 double words.** The two buffers were equal only
  for their first 16 bytes. CMPS stops at the first difference, so these rows timed a
  comparison of 17 bytes or 5 double words, whatever count they asked for. They don't affect
  the other rows.

The "program memory" rows in the addressing-mode group used 4-byte displacements, because the
code was more than 8 KB from `buf1`. They therefore measure the cost of the displacement's
length, not of PC-relative mode (see "Addressing modes").

## The 3% loss, and the loop

| Kernel | Hardware | ISR | Ratio |
|---|---|---|---|
| MULD R1, R0 (bus mostly idle) | 86.19 | 83 | 1.038 |
| MULF F1, F0 | 53.15 | 49 | 1.084 |
| 22 × MOVD R1, R2 (fetch-bound: 44 bytes = 88 cycles) | 91.90 | 66 | 1.044 vs 88 |
| 4 × MOVD 0(R3), 4(R3) | 107.19 | 100 | 1.072 |

MULD barely uses the bus, yet it is still 3.8% slower than the ISR.

**The clock isn't slow.** Elliot reports a crystal marked 12 MHz. The TCU (timing control unit)
halves it, so the CPU runs at 6 MHz. A quartz crystal is accurate to a few parts in 100,000, far
better than the 3.8% that a slow clock would need. So:
- MULD really takes about 86 cycles on this chip. The ISR's 83 is 3 cycles short, and the
  ISR's figure, not a stolen 4%, explains MULD.
- The steady loss on fetch-bound code (4.12 for a 2-byte MOVD, 12.49 for 6 bytes, both about
  3% over 2 cycles a byte) happens while the bus is busy. That fits cycles taken from the bus,
  such as DRAM (dynamic random-access memory) refresh. It doesn't fit a uniform slowdown.

*Update, 2026-12-15:* Acorn's service manual for this board confirms that refresh works this way. A
counter starts a refresh about every 16 µs, and a memory cycle that meets one waits for it. The
circuit diagram suggests every 128 cycles at 6 MHz, at about 4 to 5 cycles each. See
`docs/analysis/acorn-32016-service-manual.md` in ns32k-research.

*Correction, 2026-12-16:* The period is 71 or 72 cycles, not 128, and each refresh holds a busy bus for 3.
The counter asks after 64 cycles, and the refresh itself then restarts it. Many loops take an exact
fraction of 142, two periods: the empty loop's 20.29 cycles is a seventh.

**The loop costs more than its instructions.** The loop is closed by an ACBD, which is taken.
It costs 20.3 cycles a loop, against the ISR's 17. With one body per loop, it adds 20.3 cycles
to every body.

## Fetching and the instruction queue

Unrolling makes little difference once there are 8 or more bodies a loop. With 1, 2 or 4
bodies the figures wander by up to a cycle, because the loop's branch interacts with the
queue. At 8 or 16 bodies:

| Instruction | Bytes | Hardware | ISR |
|---|---|---|---|
| NOP | 1 | 2.8–3.1 | 3 |
| MOVD R1, R0 | 2 | 4.12 | 3 |
| ADDB 5, R0 | 3 | 7.8 | 8 |
| ADDW H'1234, R0 | 4 | 8.3 | 8 |
| ADDD H'12345678, R0 | 6 | 12.49 | 8 |

A rough model fits: a straight run of instructions takes the greater of its execution time and
2 cycles a byte (a 4-cycle bus cycle fetches 2 bytes), plus about 3%. ADDD with a double-word
immediate is fetch-bound at 12.5 cycles, not the ISR's 8.

**The instruction queue hardly helps.** Following an 83-cycle MULD with some instructions
saves at most 2–3 cycles over running them separately:
- with 1 to 8 MOVD R2, R4, the saving is −0.8 to +3.5 cycles;
- with 1 to 4 ADDD immediates, which are fetch-bound, it is 0.6 to 2.2 cycles.

If the CPU kept fetching during the MULD and filled an 8-byte queue, the ADDDs should have
saved about 16 cycles. Either the 32016 doesn't fetch during a long instruction, or its queue
is already full when the MULD starts.

**Alignment.** Placing the loop at 0 or 2 mod 4 gives identical times; 1 or 3 mod 4 gives
identical times too. On the odd alignments, the loop costs 3.4 cycles more per 8 bodies, and
each body costs 0.1 to 0.3 cycles more. Only word alignment matters on the 16-bit bus.

## Control flow

| Kernel | Hardware | ISR |
|---|---|---|
| BR taken, 1- or 2-byte displacement | 16.7 | 6 |
| BR taken, 4-byte displacement | 20.9 | 6 |
| BEQ taken | 16.7 | 6 |
| BNE not taken | 6.7 | 7 |
| JUMP (program memory) | 22.5 | 7 |
| BSR then RET 0 | 51.8 | 22 |
| JSR @t_ret then RET 0 | 51.8 | 32 |
| JSR 0(R3) then RET 0 | 56.6 | 33 |
| CXP then RXP 0, same module | 98.3 | 72 |
| CASEB, 1-entry table | 35.4 | 17 |
| ACBD taken (net of a MOVQD) | 22.2 | 17 |
| ACBD not taken | 10.7 | 18 |
| ENTER then EXIT, n registers (n ≥ 1) | about 64 + 24n (48.2 with none) | 49 + 23n |
| SAVE then RESTORE, n registers (n ≥ 1) | about 40 + 24n (23.7 with none) | 25 + 23n |

**A taken branch costs about 10 cycles more than the ISR says.** The ISR's branch times
apparently leave out refilling the queue. A taken branch costs about 16.7 cycles; JUMP, BSR,
RET and the like pay the same refill.
- A 4-byte displacement adds 4 cycles: one more fetch.
- The first register in an ENTER/EXIT or SAVE/RESTORE costs about 16 cycles more than each
  later one.

## The NS32081: adds, subtracts, conversions and divides

The PROBE2 shifter model holds for every alignment from 1 to 23 bits (and to 52 for ADDL).
In it, shift(s) = (s mod 8) + (s div 8): a byte shifter followed by a bit shifter.

| ADDF/ADDL F1, F0 case | Model | Fit |
|---|---|---|
| Effective addition, no carry out | 56 + shift(a) | within 0.3 |
| Effective addition with carry out | 53 + shift(a) | within 0.3 |
| Effective subtraction, no normalising | 64 + shift(a) | within 1.1 |
| Subtraction, no alignment, normalise by n | 62 + shift(n) | within 1.1 |
| Subtraction, align 1, normalise n (or align n, normalise 1) | 66 + shift(n) | within 1.2 |

- ADDL takes exactly the same time as ADDF when the shifts are the same. Neither precision
  costs more for register operands.
- The subtract times sit on a lumpy staircase (65.1, 66.0, 67.1, 69.1, 69.3, 70.0 …) rather
  than on whole cycles. They may include a step for synchronising with the FPU.

**DIVF and DIVL take one of four times.**

| Instruction | Quotient ≥ 1 | Quotient < 1 |
|---|---|---|
| DIVF | 78.9 or 85.0 | 80.9 or 86.9 |
| DIVL | 108 or 114 | 110 or 115 |

- A quotient below 1, which needs a normalising shift, costs 2 cycles more for DIVF and 1–2
  more for DIVL.
- The other 6-cycle step isn't explained. It doesn't follow the round bit or the sticky bit of
  the result.
- The ISR gives 89 for DIVF and 119 for DIVL; both are pessimistic.
- Rounding mode makes no difference: ADDF 65.1 and DIVF 80.9 in all four modes.
- Underflow without a trap costs nothing extra: MULF 2^−100 × 2^−100 takes 53.0, the same as
  2^−60 × 2^−60.

**Conversions and the rest.**
- MOVBF/MOVWF follow the MOVDF model less about 2 cycles. They take 47–48 for 0, 69 for 5, 65
  for 100 and 77 for −1. The ISR gives 54.
- MOVLF: 33.1 (ISR 28).
- TRUNCLD/ROUNDLD: 64–67, a cycle or so less for larger values.
- FLOOR: 66 for a positive value. A negative value costs 84 if it isn't whole (−2.5) and 78 if
  it is (−3.0). National's errata for this Rev D FPU say that a conversion of any negative whole
  value sets the inexact flag in error (UI85 [pdf 8], item 3). That may be why −3.0 is slow.
- CMPL: 43.1 if the operands are equal, 35.2 if one is greater, 34.3 if the signs differ, 33.0
  for zeros. The ISR gives 50.
- NEGL/ABSL 28.3 and MOVL 26.1, as for single precision.
- LFSR 34.1 and SFSR 33.5 (ISR 19 and 14).

**No overlap with the CPU.** A MULF followed by n integer ADDDs takes exactly MULF plus n ADDDs
(53.0, 57.4, 61.6, 65.6, 69.0). Two independent MULFs take 106.2, and a MULF then a memory read
takes their sum. The 32016 waits for each FPU operation to finish, so an emulator can treat FP
instructions as strictly serial.

## Integer divide and the extended operations

The ISR column is the same for every row of a size, because the ISR ignores the operands' signs.

| Instruction | (+,+) | (−,+) | (+,−) | (−,−) | Exact (99/±3) | ISR |
|---|---|---|---|---|---|---|
| QUOB | 77.9 | 77.9 | 78.9 | 75.0 | as inexact | 69 |
| QUOW | 94.0 | 94.0 | 94.9 | 91.3 | as inexact | 85 |
| QUOD | 126.1 | 126.0 | 127.5 | 123.1 | as inexact | 117 |
| REMB / REMW / REMD | 82.0 / 97.9 / 130.0 | same | same | −2 | as inexact | 77 / 93 / 125 |
| DIVB | 82.9 | 88.9 | 90.0 | 79.9 | +4 (87.1, 87.9, 83.9) | 78 |
| DIVW | 99.0 | 104.9 | 105.9 | 95.9 | +4 | 94 |
| DIVD | 130.9 | 136.9 | 138.0 | 127.9 | +4.3 | 126 |
| MODB | 91.9 | 92.9 | 92.9 | 90.0 | 76–79 | 74 |
| MODW | 108.0 | 109.3 | 109.3 | 105.9 | 92–95 | 90 |
| MODD | 139.9 | 141.0 | 141.0 | 138.0 | 124–127 | 122 |

- A word costs 16 cycles more than a byte, and a double word 32 more than a word.
- When both operands are negative, everything is 2–4 cycles faster.
- DIV is 6–7 cycles slower when the signs differ: it has to correct the quotient to round
  toward minus infinity.
- MOD is about 13 cycles slower when the remainder isn't zero.
- DIV is about 4 cycles slower when the division is exact.

Two pairs of rows carry a two-MOVD baseline:

| Instruction (100 and 7) | Hardware | ISR |
|---|---|---|
| DEIB | 61.8 | 49 |
| MEIB | 49.0 | 43 |
| DEIW | 77.9 | 65 |
| MEIW | 64.9 | 59 |

## Addressing modes

Each row is the full MOVD into R0, net of the loop. The two numbers are for an aligned operand
and an odd (1 or 3 mod 4) operand.

| Source operand | Aligned | Odd | ISR (aligned / odd) |
|---|---|---|---|
| Register | 4.13 | | 3 |
| Immediate, byte / word / double word | 6.91 / 8.32 / 12.49 | | 7 |
| Register relative, 1-byte displacement | 16.06 | 19.95 | 15 / 19 |
| Register relative, 2-byte displacement | 16.70 | | 15 |
| Register relative, 4-byte displacement | 20.88 | | 15 |
| Absolute (`@buf1`, 2-byte address) | 16.71 | 20.93 | 14 / 18 |
| Program memory (4-byte displacement here) | 20.87 | 24.98 | 15 / 19 |
| SB, FP, SP relative | 16.06 | 19.96 | 15 / 19 |
| Memory relative, `0(0(FP))`, SB, SP | 28.94 | 32.85 | 24 / 28 |
| External, `EXT(0)+0` | 40.85 | 44.10 | 35 / 39 |
| TOS (push then pop, vs a register pair) | +24.7 for the pair | | +20 |
| Scaled index `0(R3)[R4:B/W/D/Q]` | 23.4 / 25.3 / 26.2 / 28.4 | 27.7 (B) | 20 / 22 / 23 / 25 |
| Scaled index from program memory | 27.67 | | 20 |

**The length of the displacement matters; the mode itself doesn't.**
- Absolute, SB, FP, SP and 2-byte register-relative operands all cost the same.
- A 4-byte displacement costs about 4 cycles more, the time of one more fetch.
- An odd double word costs about 4 cycles more, the time of one more bus cycle.

This agrees with PROBE2's 2-byte PC-relative rows (16.69 and 20.93).

**Bytes and words.**
- MOVB costs 11.9 whether its operand is aligned or odd.
- MOVW costs 11.9 if aligned and 16.1 if odd, because it crosses a 16-bit boundary.

**Writes, and reads that also write.**

| Kernel | Aligned | Odd | ISR (aligned / odd) |
|---|---|---|---|
| MOVD R1, 0(R3) | 18.60 | 23.61 | 15 / 19 |
| MOVD R1, @buf2 | 19.23 | | 14 |
| MOVB R1, 1(R3) | | 14.73 | 11 |
| MOVW R1, 1(R3) | | 18.59 | 15 |
| ADDD R1, 0(R3) | 23.73 | 32.47 | 24 / 32 |
| MOVD 0(R3), 8(R3) | 26.94 | 35.43 | 25 / 33 |

Plain writes cost about 3–4 cycles more than the ISR says. Read-modify-write and memory-to-memory
instructions match it.

## Memory operands for other instructions

Each figure is the cost of the memory operand over the register form of the same instruction.

| Instruction | Register | Memory source, aligned | Odd |
|---|---|---|---|
| ADDD, ANDD | 4.1 | +12.9 | +17.4 |
| CMPD | | 16.06 net | 19.95 |
| MOVZBD | | 14.97 | 14.97 |
| MOVXBD | | 19.22 (sign extension costs 4.3 more) | |
| MULD | 87.08 | +13.0 (100.03) | +17.3 |
| QUOD | 127.40 | +11.1 (138.46) | +16.1 |
| ASHD (count from memory) | 24.91 | +8.4 | +8.4 |
| MULD R1, 4(R3), net of a store | | 91.83 | 98.20 |

FP memory operands cost much the same whatever the instruction:

| Instruction | Register | Memory source | Extra | ISR extra |
|---|---|---|---|---|
| MOVF | 26.11 | 43.66 | +17.5 | +3 |
| ADDF | 50.20 | 68.13 | +17.9 | +3 |
| SUBF | 56.18 | 73.80 | +17.6 | |
| MULF | 53.05 | 69.89 | +16.8 | +3 |
| DIVF | 86.93 | 105.05 | +18.1 | +3 |
| CMPF | 46.03 | 63.94 | +17.9 | +3 |
| TRUNCFD | 67.17 | 84.54 | +17.4 | |
| MOVDF (integer source) | 66.95 | 76.45 | +9.5 | |
| MOVL | 26.11 | 58.87 | +32.8 | +11 |
| ADDL | 50.17 | 81.34 | +31.2 | |
| MULL | 67.04 | 99.03 | +32.0 | |
| DIVL | 110.31 | 141.21 | +30.9 | |
| CMPL | 46.03 | 77.88 | +31.9 | |

- A single-precision memory operand costs about 17.5 cycles, and a double-precision one about
  32. Each 32-bit operand goes from memory to the CPU and then on to the FPU, so it costs about
  16 cycles of transfer on top of a memory read.
- The integer source of MOVDF goes straight to the FPU as data, so it costs only 9.5.
- An odd operand adds about 4 cycles per double word: 4.0 for F, 8.5 for L.
- An FP store costs about 23 for MOVF (49.05) and 38 for MOVL (63.74).
- An ADDF with its destination in memory costs 93.2 beyond a MOVF store.
- Static-base and absolute operands cost the same as register-relative.

## Bits and fields

| Kernel | Hardware | ISR |
|---|---|---|
| TBITD R1, R0 | 6.75 | 6 |
| SBITD and CBITD | 10.14 | 9 |
| IBITD | 12.10 | 11 |
| TBITB R1, 0(R3), any bit offset (0, 7, 8, 100, 1000, −8) | 26.07 | 24 |
| SBITB (and SBITIB) to memory | 32.85 (32.48 at offset 7) | 28 |
| CHECKD in range / above / below | 36.5 / 33.0 / 35.5 | 32 / 28 / 31 |
| INDEXD | 92.89 | 93 |

The bit-field instructions depend on the offset within a byte, not on the field's length (1, 8,
16 or 32 bits all cost the same):

| Instruction | Offset 0 | Offset 7 | Per bit of offset |
|---|---|---|---|
| EXTD from a register | 24.1 | 33.1 | 1.29 |
| EXTD from memory | 35.6 | 44.6 | 1.29 (offset 100: 41.1, 4 bits into a byte) |
| EXTSD | 35.1 | 44.1 | 1.29 |
| INSD into a register | 35.1 | 55.1–55.3 | 2.86 |
| INSSD | 49.2 | 69.1 | 2.86 |

The ISR gives no offset term for any of these.

## Packed decimal

Setting up costs a lot: BICPSRB 1 plus a MOVD takes 41.2 (ISR 25).

| Instruction | No decimal carry | Decimal carry or borrow | ISR |
|---|---|---|---|
| ADDPD, ADDPB, SUBPD | 30.5 | 32.1 | 20 |

The time doesn't depend on the number of digits, and byte and double-word forms cost the same.

## Blocks and strings

*Update, 2026-12-15:* PROBE4 timed blocks and `CMPS` again. Both operands of the block rows below
had 4-byte displacements, which makes them 4 to 9 cycles slower than with 2-byte ones. PROBE4's
findings also replace the `CMPSD` figure here.

**Blocks.** MOVM and CMPM by length:

| Instruction | Time |
|---|---|
| MOVMB, 1 to 16 bytes | 34.1 + 10.4 per byte (44.5 … 200.3); ISR 30 + 9 per byte |
| MOVMW, 1, 2, 4 or 8 words | 47.3, 57.6, 78.4, 120.1 (about 10.4 a word) |
| MOVMD, 1 to 4 double words | 57.0, 76.1, 93.7, 113.2 (about 18.7 a double word); ISR 47, 64, 81, 98 |
| CMPMB, 4 and 16 bytes | 100.9, 298.9: 16.5 a byte |
| CMPMD, 1 and 4 double words | 64.4, 137.9 |

**The block length is taken modulo 16.** In the rows that asked for illegal lengths, the
hardware used only the low 4 bits of the length displacement:
- MOVMD of 6 double words (displacement 20) took exactly the time of 2 (displacement 4).
- MOVMD of 8, 12 and 16 (displacements 28, 44 and 60) took the time of 4 (displacement 12).
- CMPMD of 16 took the time of 4.

MAME follows the full length instead. A careful emulator should take the length modulo 16, and
an assembler should reject lengths over 16 bytes.

**Strings.** In this table, n is the number of elements; each figure is net of the string set-up
(the ADDRs and MOVDs into R0–R2).

| Instruction | Count 0 | Then | Per element | ISR per element |
|---|---|---|---|---|
| MOVSB forward (PROBE2) | 11.3 | | 21.1 | 19 |
| MOVSB backward (B) | | 92.2 at n = 1 | 30.4 | 30 |
| MOVSW | 8.7 | 57.4 at n = 1 | 21.1 | 19 |
| MOVSD (PROBE2) | | | 29.4 | 27 |
| MOVST (translated) | 8.7 | 96.9 at n = 1 | 37.0 | 36 |
| CMPSB | 12.1 | 97.8 at n = 1 | 43.0 | 41 |
| CMPSD | 12.2 | 106.5 at n = 1 | 50.7 | 49 |
| SKPSB | 11.3 | 85.5 at n = 1 | 31.0 | 30 |
| SKPSB U | | 86.4 at n = 1 | 31.0 | 30 |

- A zero count costs only 9–12 cycles. The ISR, and MAME, charge 50 or more.
- A backward move costs 9.3 cycles more per byte than a forward one, as the ISR says it should.
- MOVSW moves a word for the price of a byte.
- SKPSB U that stops at the first element took 101.6.

## What this means for an emulator

1. **Fetching dominates simple code.** Model a 2-byte fetch every 4 cycles. A straight run of
   instructions then takes the greater of its execution time and its fetch time.
2. **Taken branches.** Charge a queue refill of about 10 cycles on every taken branch, jump,
   call and return.
3. **Memory operands.** Charge by bus cycles: about 4 cycles per extra 16-bit transfer, and 4
   more for an odd double word.
   - Plain writes cost about 3 more than the ISR says.
   - FP operands cost about 16 cycles of CPU-to-FPU transfer per 32 bits.
4. **The FPU is serial.** It needs the shifter model for ADD/SUB and the two-level DIV.
5. **Data-dependent integer operations.** Divide depends on the signs and on exactness. Bit
   fields depend on the offset within a byte. Shifts depend on the count (PROBE2).
6. **The clock is 6 MHz** (a 12 MHz crystal, halved). The 3% loss on bus-bound code is cycles
   taken from the bus, probably by refresh. It should be modelled as bus stalls, not by slowing
   the clock. Where an execution-bound instruction exceeds the ISR (MULD at 86 against 83), it
   is the ISR that is short.

## Further work

- Find out how the second processor's DRAM refresh works (from the circuit diagram or Acorn's
  documentation), to model the bus stalls exactly.
- Check the Rev D errata (UI85 [pdf 8]) with functional tests:
  - MOVLF of zero sets the underflow flag, and traps if UEN is set;
  - ROUND, TRUNC and FLOOR set the inexact flag wrongly for some odd whole values (1.0, 3.0)
    and for every negative whole value.

  The second may be why FLOORFD of −3.0 takes 12 cycles more than of 3.0.
- Correct the catalogue for any PROBE4: legal block lengths, longer equal buffers for CMPS, and
  a 2-byte displacement for the program-memory rows.
- Fix MAME's block length (modulo 16), or at least record it as a known difference.
- Have panasm reject MOVM and CMPM lengths over 16 bytes.
- Fold these figures, with PROBE2's, into a timing reference in ns32k-research `docs/analysis/`.
