# Findings: the open issues after the first hardware run

From one run of build `614A46EE`, on Elliot's (Cruxinc's) Acorn 32016 second processor, on
2026-12-11. The CPU is an NS32016 Rev K, and an NS32081 FPU is fitted. The issue numbers are
those of `docs/spec/open-issues.md` in ns32k-research.

These results come from one chip of one revision. National's errata (UI85) describe Rev N,
which is later than K. So "settled" below means "settled for Rev K".

| Issue | Question | Status after this run |
|---|---|---|
| OI-1 | Condition codes 1110 and 1111 | Settled: as the datasheets say |
| OI-2 | Displacements beyond 24 bits, and first byte H'E0 | Branches settled; absolute addressing inconclusive |
| OI-4 | Do undefined encodings trap UND? | Settled for the first bytes tested; most cases still untested |
| OI-5 | MEIi and DEIi with an odd register | Settled: the pair is Rn and R(n XOR 1) |
| OI-6 | Long floats in odd F registers (NS32081) | Recorded, but the results are ambiguous |
| OI-13 | BICPSRD and BISPSRD | Partly settled: no trap with operand 0 |

## OI-1: condition codes 1110 and 1111

**The issue.** The ISR names 14 conditions. The datasheets call code 1110 "unconditionally
true" and 1111 "unconditionally false", and binutils accepts `BUF`, `SUTi` and `SUFi`. Nothing
said whether the NS32016 implements them.

**The result.** They behave as the datasheets say:
- `BUF` fell through, both with every flag clear and with every flag set.
- `SUTB`, `SUTW` and `SUTD` set R0's byte, word or double word to 1.
- `SUFB`, `SUFW` and `SUFD` set it to 0, even with every flag set.
- The rest of R0 was left unchanged.

**Further work.**
- The specification (1.6 and 4.6.3) can document the codes as the datasheets define them,
  confirmed on Rev K.
- panasm's warning can be relaxed to a note that the ISR doesn't document them.
- Run the tests on another revision if one becomes available.

## OI-2: displacements beyond 24 bits

**The issue.** A 4-byte displacement holds 30 bits, but the ISR limits it to ±(2^24 − 1), and
the 32016 has a 24-bit address bus. The question was whether a larger displacement is an
error or is truncated, and what the CPU does with the reserved first byte H'E0.

**The result.**
- **Branches.** `BR` with a displacement of 2^28 + d, and with −2^29 + d (first byte H'E0),
  both reached the label d bytes on. Neither trapped. The effective address wraps at 24 bits,
  and the 32016 doesn't treat H'E0 as reserved.
- **Absolute addressing is inconclusive.** All three loads read 0:
  - `MOVD @H'100, R0`, the control;
  - `MOVD @(2^28 + H'100), R0`;
  - `MOVD @(−2^29 + H'100), R0`.

  Memory at &100 happened to hold 0, so a load from the truncated address can't be told
  apart from a load of some other zero. None of the three trapped.

**Further work.**
- Change the absolute-addressing tests to read a known non-zero marker below 2^24, such as a
  word in the program.
- Add the same test for other addressing modes, such as memory relative and external.

## OI-4: undefined encodings

**The issue.** The datasheets list unassigned operations as Trap (UND). A silicon bug would show
up as an encoding that does something instead, and a disassembler must still report it as
undefined.

**The result.** Each of these first bytes trapped UND:
- H'7E (format 10);
- H'9E (format 13);
- H'5E (format 16);
- H'DE (format 17);
- H'8E (format 18);
- H'06 and H'A6 (format 19).

**Further work.** This run covered only whole undefined formats. Still to test:
- the unassigned ops within defined formats: format 6 ops 0100 and 1010; format 7 op 1010;
  format 3's odd ops; format 5 ops 0100 to 1111; and format 14 ops 0100 and above;
- format 12;
- unassigned format 11 ops, with the NS32081 fitted;
- whether any of them trap ILL rather than UND.

## OI-5: MEIi and DEIi with an odd register

**The issue.** ISR 2-2 defines the double-length operand as an even/odd register pair, named
by the even register. It wasn't known what `DEIW R2, R1` does: use R1/R2, use R1/R0, or trap.

**The result.** It uses R1/R0, and doesn't trap. All five tests fit one rule:
- the named register Rn holds the low half (or the remainder);
- R(n XOR 1) holds the high half (or the quotient).

For an even register this is the documented pair; for R1 the partner is R0. For example,
`DEIW R2, R1` with R0 = &0005 and R1 = &0021 divided &00050021 by &10. It left the remainder,
1, in R1, and the quotient, &5002, in R0. `DEIW R4, R1`, `MEIW R2, R1`, `DEID R4, R1` and
`MEID R4, R1` all agree.

B-Em gets the MEI forms right, but its odd-register DEI takes the dividend's high half from
R(n + 1), not R(n XOR 1). Its results for all three DEI tests differ from the hardware's.

**Further work.**
- Test R3, R5 and R7, and the byte forms (`MEIB`, `DEIB`).
- The specification should still call odd registers invalid, as the ISR does. It can record
  the Rev K behaviour as how that silicon behaves.
- An emulator aiming to match Rev K should use R(n XOR 1).
- Report the DEI discrepancy to B-Em.

## OI-6: long floats in odd F registers

**The issue.** The NS32081 holds a long operand in an even/odd pair named by the even register.
It wasn't known what `MOVL F1, F2` and `MOVL F0, F3` do. The NS32381 has true 64-bit registers,
so the question is only about the NS32081.

**The result.** The FPU answered, and the defined long move `MOVL F0, F2` worked. No test
trapped, and the FSR stayed 0. Before each test the registers held 1.0, 2.0, 3.0 and 4.0 as
pairs. In each pair the low word is 0, and the high words are &3FF00000, &40000000, &40080000
and &40100000.

- **`MOVL F1, F2`** left F2 = 0 and set F3 to 0, which had been &40000000. Both halves of the
  result were zero, so the source wasn't F0/F1 (which would give F3 = &3FF00000) or F1/F2.
  One reading is low half from F0 and high half from F2, but this run can't confirm it.
- **`MOVL F0, F3`** changed no register visibly.

The test is weak: every low word was 0, so many possible results look the same.

**Further work.**
- Rerun with eight distinct, non-zero words in F0 to F7, so that every possible source and
  destination register can be told apart.
- Add `MOVL F1, F3`, and long arithmetic such as `ADDL` with an odd register.

## OI-13: BICPSRD and BISPSRD

**The issue.** The ISR defines only the byte and word forms of BICPSR and BISPSR. National's
CSD-32000 opcode table also has double-word forms (i = 11), which GENIX comments out. The
question was what the 32016 does with them.

**The result.** `BICPSRD 0` (`7F A1 00 00 00 00`) and `BISPSRD 0` (`7F A3 00 00 00 00`) don't
trap, and change no flags. Execution carried on after all six bytes.

How we know it read a 4-byte immediate: if the CPU had read a shorter immediate, the leftover
`00 00` would execute as `ADDB R0, R0`. That would clear the C flag, and in the BICPSRD test C
started set and stayed set. (I said earlier that the leftover would loop. That was wrong.)

**Further work.**
- Use non-zero operands. For example, `BICPSRD 1` should clear C if the instruction acts like
  BICPSRW.
- Find out whether a non-zero high word is ignored, and whether user mode traps ILL as it
  does for BICPSRW with a high byte.

## Beyond the open issues

- **The FPU.** The probe barely exercises the NS32081 beyond OI-6. It doesn't test rounding
  modes, conversions, exceptions, reserved operands or the FSR's bits.
- **Pandora's entry state (OI-18).** The hardware entered PROBE with:
  - R5 to R7 = &FFFFFFFF, FP = &FFFFFF, SB = 0 and UPSR = &84;
  - PSR &0A84 after OS_SVR;
  - free memory from &100 to &FF9BC.

  B-Em's entry state differs. These values can go into OI-18 as observed on one machine.
- **B-Em.** 29 of the 45 tests agree with the hardware. B-Em takes no CPU traps (its
  `HandleTrap` only logs them) and gets odd-register DEI wrong.
