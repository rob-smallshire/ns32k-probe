# Findings: errata checks and corrected timings from the PROBE4 run

From PROBE4 build `1FAF34A8` on Elliot's (Cruxinc's) Acorn 32016 second processor, received
2026-12-15. The board has an NS32016 Rev K CPU, an NS32081 Rev D FPU, no MMU, and a 6 MHz clock.
The raw results, their manifest and the generated report are beside this file: `RESULT4`,
`manifest4-1FAF34A8.json` and `RESULT4-report.txt`.

UI85 is National's *User Information* (errata) of August 1985, in ns32k-research. It covers the
NS32081 Rev D, which is this board's FPU, and the NS32016 Rev N, which is **not** this board's CPU.

## Summary

| Question | Answer on this board |
|---|---|
| Does `MOVLF` of zero set the underflow flag (Rev D, item 1)? | Yes, and it traps if UEN is set |
| Do `TRUNC`, `ROUND` and `FLOOR` flag exact results as inexact (Rev D, item 3)? | Yes, for every odd and every negative whole value tested |
| Does the FSR's TT field behave as UI85 clarifies? | Yes |
| Does the Rev N indexed-address bug (item 5) appear on Rev K? | Not seen, in 8 checks |
| Does the Rev N shift-to-TOS bug (item 6) appear on Rev K? | Not seen, in 12 checks |
| Does PC-relative cost more than register-relative or absolute? | No: only the displacement's length matters |
| Do `CMPM` and `CMPS` stop at the first difference? | Yes |

## The run

- All 220 rows have results, with no hangs. Of the 129 checks, 70 came out as documented, 59 as
  the erratum says, and none any other way.
- The clock read 6797 and 6800 times in 256 ticks at the start and end. Rows repeated from
  PROBE2 and PROBE3 agree with them to about 0.01 cycles.
- **Elliot ran it twice** (from the tester, via the user, 2026-12-15), and the header counts 2
  runs. The second is not an independent repeat. A rerun that finds `RESULT4` keeps every row
  already done and measures only what is missing, so each row here was measured once. If the
  first run finished, the second only took the clock calibration again. No row is marked hung.

## NS32081 Rev D errata

**`MOVLF` of zero (item 1): confirmed.** The result is right, including the sign of −0.0, but
the FSR reads H'11: TT = 1 (underflow) with UF set. With UEN set, it traps. A real underflow
(2^−140) also gives zero with FSR = H'11, so the FSR can't tell the two apart. 1.5 sets nothing.

**Conversions to integer (item 3): confirmed.** The integer is right every time, but an exact
conversion may read as inexact (TT = 6, IF set):

| Source | Inexact flag |
|---|---|
| 0, 2, 4, 100 | clear, correctly |
| 1, 3, 5, 7, 101 | **set, wrongly** |
| −1, −2, −3, −100 | **set, wrongly** |
| 2.5, −2.5 | set, correctly |

- `TRUNC`, `ROUND` and `FLOOR` behave identically, from F and from L, always to a double word.
- UI85 says "certain odd integral values". Every odd value tested was affected. Five values
  don't prove that all are.
- With IEN set, `TRUNCFD` of 3.0 and of −3.0 trap. 2.0 doesn't.
- `ROUNDFD` and `ROUNDLD` took 2.5 to 2 and −2.5 to −2, so ties go to even.

**What software should do on this FPU:**
- Don't use IF or TT to learn whether a conversion was exact. Convert back and compare.
- Don't enable inexact traps across a conversion, or underflow traps across `MOVLF`, unless the
  handler allows for the false ones.
- IF and UF are sticky, so a false one also spoils a later test of the flag.

**The TT field (UI85 [pdf 9], clarifications 3 and 4): confirmed.**
- An inexact `ADDF` with its trap disabled still sets TT = 6.
- The next `MOVF` clears TT and leaves IF set.
- `LFSR` loads TT with whatever it is given.

## NS32016 Rev N errata, on a Rev K

**Neither bug appeared.**
- **Item 5:** `ADDR R2[R4:B]`, `ADDR R2[R4:D]`, `CVTP` and `CHECKD` gave the right answer straight
  after `ADDQD 1, R5` and after `ADDD R1, 0(R3)`.
- **Item 6:** `ASHD`, `LSHD`, `ASHW` and `LSHW` to `TOS` shifted correctly, left and right, with the
  count in a register or an immediate.

**This doesn't prove that Rev K is free of them.**
- UI85 says the bugs "can" and "may" happen, and each form ran once, in one setting.
- The `CHECKD` checks are weaker than the others: their index register held 0, so a dropped
  index would not have shown.

Rev K came before Rev N, so the bugs may have arrived with a later revision, or may need
conditions this board didn't provide.

## Addressing modes

`MOVD` from memory into R0, in cycles net of the loop:

| Displacement | Program memory | Register relative | Absolute | Odd operand |
|---|---|---|---|---|
| 1 byte | 16.06 | 16.06 | | 19.96 |
| 2 bytes | 16.70 | 16.70 | 16.70 | 20.93 |
| 4 bytes | 20.87 | 20.87 | 20.87 | 24.98 |

The three modes cost the same at each length. The ISR's formulas make absolute 1 cycle cheaper;
it isn't. This settles what PROBE3 suggested but couldn't show, because its PC-relative rows all
had 4-byte displacements. Keeping data within a 2-byte displacement saves about 4 cycles an access.

## Blocks

Legal lengths only, with aligned buffers and 2-byte displacements. n is the number of elements:

| Instruction | Hardware | ISR |
|---|---|---|
| `MOVMB` | 29.5 + 10.2n | 30 + 9n |
| `MOVMW` | 32.0 + 10.3n | 30 + 9n |
| `MOVMD` | 33.1 + 18.6n | 30 + 17n |
| `CMPMB`, equal | 30.1 + 16.4n | 34 + 15n |
| `CMPMW`, equal | 33.4 + 16.5n | 34 + 15n |
| `CMPMD`, equal | 33.9 + 24.8n | 34 + 23n |

The fits hold within 0.6 cycles.

- **These replace PROBE3's block figures,** which are 4 to 9 cycles higher. PROBE3's two operands
  each had a 4-byte displacement. The per-element costs agree.
- **Odd buffers** add about 8.3 cycles a double word and 8.5 a word: one more bus cycle for the
  read and one for the write.
- **`CMPM` stops at the first difference.** `CMPMB` of 16 takes 44.9 cycles when byte 0 differs,
  175.5 for byte 8 and 291.5 for byte 15, against 292.9 when all are equal.

## Strings

Net of the set-up, with the buffers equal throughout:

| Instruction | Count 0 | Count n ≥ 1 | MAME |
|---|---|---|---|
| `CMPSB` | 14.3 | 58.1 + 43.0n | 53.6 + 41.0n |
| `CMPSW` | 14.6 | 58.3 + 43.0n | 53.9 + 41.0n |
| `CMPSD` | 14.3 | 57.1 + 51.8n | 53.6 + 49.0n |

The fits hold within 2.3 cycles.

- **A count of 0 is quick.** MAME charges the full 54 cycles.
- **The `CMPSD` figure replaces PROBE3's** 50.7 per element, whose buffers stopped matching after
  4 double words.
- **`CMPS` stops at the first difference.** With element k (from 0) different, `CMPSB` takes
  83.0 + 43.0k cycles. That is about 18 fewer than comparing the same k + 1 elements when all
  are equal.

## For an emulator

- Offer the Rev D FPU's false flags as an option; software written on this hardware may meet them.
- MAME's FPU doesn't flag `MOVLF`'s real underflow. It returns a denormalised number, where the
  hardware returns zero with UF set.
- Charge by displacement length, not by addressing mode, and give `CMPS` its fast exit for count 0.

## Further work

- For a true repeat, delete or rename `RESULT4` and `RUN4` before running PROBE4 again.
- If the Rev N bugs matter, repeat items 5 and 6 many times, after varied instructions and at both
  alignments, with a non-zero index for `CHECK`.
- Try more odd values in the conversions, including large ones.
- Measure the Tube's transfer rate, which no probe has timed.
