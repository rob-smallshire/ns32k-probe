# Questions for the probes

These were collected while writing the ns32000-guide site, and from earlier runs. PROBE6 asks the B
questions, and PROBE7 the T and P ones. The last column names the group of tests that asks each. Some
of PROBE6's tests came up later and have no number here: the `edges` and `errata` groups.

Both ran on real hardware on 2026-12-17. The answers are in
[the findings](results/2026-12-17-cruxinc/20261217-cruxinc-probe6-probe7-findings.md).

PROBE8 asks B13 to B22, PROBE9 T11 to T18, and PROBEA T19 to T21. They ran on real hardware on 2026-12-20, and
[the findings](results/2026-12-20-cruxinc/20261220-cruxinc-probe8-probe9-probea-findings.md) have the answers.

## Where we draw the line

Decided on 2026-12-20. We pursue a question only if at least one of these is true:

- a manual defines the behaviour, and the chip might differ;
- working software could plausibly depend on it;
- it could hang or corrupt an emulated machine that the real one survives.

Everything else is **undefined, not pursued**. So is anything that can hang the real board.

The timing model is finished while its mean error is below 1% and ordinary instructions are within 3%. Larger errors in single loops are known limits, and one is
reopened only if real software shows a problem. An emulator that passes [CONFORM](docs/conform.md) is good enough.

Other revisions of the chips, and an MMU, would be new projects.

**Undefined, not pursued:**

- **A write to a constant** (B22), such as `MOVD R0, 5`. No assembler should produce one, and some stop the real machine. We know where `MOVD` puts the result, but not why `ADDD` and `MOVQD` upset the
  next file operation, or why `constant.pointer` hangs. An emulator should not trap. It should discard the result, leave the constant alone, and carry on with the next instruction. A warning in its debugger would help.

**Known limits:**

- a Tube access takes about a clock longer than RAM, and we don't know why (T13);
- the guide's array loop is quicker than the timing model at an even address (T18);
- `RETI` takes 28 clocks more than `RETT` in PROBE9, but only 13 more at the end of a real interrupt in PROBEA. The end-of-interrupt cycle reads a byte that nothing on Acorn's board drives. If it reads as
  negative, the chip should do a second such cycle, so the time may depend on that byte (inferred). Nothing on this board needs `RETI`, as its interrupts aren't vectored.

Add new questions at the end of a table, with `-` in the last column until a probe asks them.

The timings marked "assumed" are ones the timing model or the guide already relies on.

## Behaviour

| # | Question | Suggested test | Came from | Asked in |
|---|---|---|---|---|
| B1 | Does `ADDR` keep all 32 bits of its sum on a chip with 24 address lines? The guide recommends `ADDR 0(R0)[R0:W], R0` for multiplying by 3 | `ADDR` with sums above 2^24 and with a negative register; each scale factor; and `ADDR R0[R0:W], R0` | Guide, MULi and scaled index | addresses |
| B2 | What does `DEIi` leave when the quotient doesn't fit? | `DEIB`, `DEIW` and `DEID` with the high half equal to, and above, the divisor. Record both halves and the PSR | Guide, DEIi | division |
| B3 | What do `QUOi` and `DIVi` give for the most negative number ÷ -1, and `REMi` and `MODi`? | All four, at each length | Guide, dividing integers | division |
| B4 | Does Trap (DVZ) leave the destination and PSR alone, as ISR 3-6 says? | All five divisions, in a register and in memory | Guide, dividing integers | division |
| B5 | `MEIi` and `DEIi` with odd registers other than R1, and the byte forms | R3, R5 and R7; `MEIB`, `DEIB` | OI-5 | extended |
| B6 | Does `MEIi` to `TOS` leave SP alone? | `MEID R1, TOS`, reading SP before and after | ISR 5-91 | extended |
| B7 | `BICPSRD` and `BISPSRD` with a non-zero operand | A few harmless bits: C, F, Z | OI-13 | psr |
| B8 | Absolute and register-relative addresses beyond 24 bits | Repeat OI-2's loads at addresses known not to hold 0 | OI-2 | beyond |
| B9 | What do double-precision operands in odd F registers do? | Set all eight registers to distinct values, then `MOVL`, `ADDL` with one odd operand at a time | OI-6 | fodd |
| B10 | Undefined operations inside valid formats, and format 12 | One encoding of each, expecting Trap (UND) | OI-4 | undefined, undef-fpu |
| B11 | Immediate mode for an operand that is written | `MOVB R0, <immediate>`: trap, or discarded? | OI-11, guide, immediate | operands |
| B12 | What do shifts and rotations give when the count is as long as the operand, or longer? `ASHD` by -32 was as quick as by 0, so perhaps it does nothing | `ASHi`, `LSHi` and `ROTi` at each length, by ±length, ±(length + 1), ±32, ±64, 127 and -128 | Guide, ASHi; ISR 3-16 | shifts; PROBE7 shifts |
| B13 | What does `CHECKi` leave when a number or a bound is negative, and when the number is out of bounds? | `CHECKB` and `CHECKW` with bounds of mixed signs, and both negative; `CHECKD` to compare | CONFORM, guide | PROBE8 check |
| B14 | Does `DEIi` still give the bits of a shift-and-subtract divider when the quotient is more than one bit too long? | Divisors in the upper half of their range, and high halves at least twice the divisor | PROBE6 | PROBE8 division |
| B15 | `FFSi` with a start beyond the operand | Starts up to 255, with bit 0 set and with every bit set | Guide, FFSi | PROBE8 ffs |
| B16 | Which conversions by `TRUNCfi` set the inexact flag? `TRUNC` of -0.75 in mode 0 didn't | 32 numbers in all four modes, single and double; IEN set; `ROUNDfi` and `FLOORfi` to compare | CONFORM | PROBE8 trunc, round |
| B17 | `MOVLF` of every kind of reserved operand, and at the ends of the single range | NaNs, infinities, denormalized numbers with UEN clear and set, 2^128, 2^-126 and just beside them | CONFORM | PROBE8 movlf |
| B18 | Do SP, FP, SB and INTBASE keep their top byte? | `LPRD`, `SPRD` and `ADDR` with a top byte of H'5A | OI-19 | PROBE8 widths |
| B19 | `MOVSUi` and `MOVUSi` in user mode, and with registers. `MOVSUB` copied and didn't trap; `MOVUSD` did | All six, in user and supervisor mode, with flags clear and set | CONFORM | PROBE8 user, spaces |
| B20 | `BICPSRD` and `BISPSRD` in user mode | A few flags, and the U flag | Guide, BICPSRi | PROBE8 user |
| B21 | The MMU's instructions in user mode without an MMU: ILL or UND? | One of each | ISR notes | PROBE8 user |
| B22 | Does a write to a constant go to the last address used for data, and which accesses set that address? | Set it with a read, a write, a push, a pop, `BSR`, `ADDR` and others, then write to a constant | PROBE6 | PROBE8 constant, const-tos, const-index |

## Timing: never measured

| # | Instructions | Notes | Came from | Asked in |
|---|---|---|---|---|
| T1 | `SUBi`, `ADDCi`, `SUBCi`, `ORi`, `XORi`, `BICi` | Assumed equal to `ADDi`. One length each, register and memory, would confirm it | Timing model's `ASSUMED` | simple |
| T2 | `ADDQi`, `CMPQi` | Register and memory. Assumed 0 and 3 clocks for the operation in the guide | Guide, ADDQi | simple |
| T3 | `NEGi`, `ABSi` (both signs), `COMi`, `NOTi` | National gives 9, 12 or 13, 11 and 9 clocks between registers | Guide, NEGi and ABSi | simple |
| T4 | `Scondi`, true and false | | ISR B-10 | simple |
| T5 | `MOVXBW`, `MOVZBW`; and `MOVXiD`, `MOVZiD` between registers | Only the memory forms of `MOVXBD` and `MOVZBD` were timed | ISR B-8, B-9 | simple |
| T6 | `LPRi`, `SPRi` for each register; `ADJSPi`; `BISPSRi` | National gives ranges with no explanation | ISR B-5 to B-10 | system |
| T7 | `CBITIi`, `CVTP`, `CMPST`, `SKPST` | | ISR B-6, B-10 | system, bits, strings |
| T8 | `CXPD`, and a call through a second module | | ISR B-7 | calls |
| T9 | Traps: `SVC`, `FLAG`, `BPT`, DVZ, UND, with `RETT` | Pandora's vectors must be borrowed | ISR B-5 to B-10 | traps |
| T10 | `MOVSUi`, `MOVUSi` | They should work without an MMU, from supervisor mode, with both spaces the same | Guide, MOVSUi | system; PROBE6 edges |
| T11 | The trace trap; entry to a trap without its `RETT`; `RETT` and `RETI` alone | Handlers that leave by a branch, and frames made by hand | Cost model | PROBE9 traps |
| T12 | `SETCFG`, and format 7 with the undefined length | | Cost model | PROBE9 others |
| T13 | Why does each read of the Tube cost about 2 clocks more than one of memory, and do writes? | The same instructions on RAM, the ROM, the links and the Tube | PROBE5 | PROBE9 tube |
| T16 | `ROUNDfi`, `TRUNCfi` and `FLOORfi` of 0.0 | | Timing model | PROBE9 float |
| T19 | Entry to an NMI and an INT | The BBC interrupts at fixed times, and the 32016 counts what it gets done | PROBE5 | PROBEA |
| T20 | Is a second NMI taken before the first handler's `RETT`? | Three NMIs during one long handler | PROBE5 | PROBEA |
| T21 | `WAIT` | Only that it ends at each interrupt: `WAIT` itself has no time to measure | Cost model | PROBEA |

## Timing: measured only in part

| # | Question | Came from | Asked in |
|---|---|---|---|
| P1 | `FFSi` starting above bit 0, and a base whose 1 bits all lie below the start | Guide, FFSi | bits |
| P2 | `MEIi` and `DEIi` with operands in memory | Guide, MEIi and DEIi | multiply |
| P3 | `QUOi`, `REMi`, `DIVi` and `MODi` with the dividend in memory; `REM`, `DIV` and `MOD` with the divisor in memory | Guide, DIVi | multiply |
| P4 | `MULi` from memory to memory, and with an immediate | Guide, MULi | multiply |
| P5 | `TOS` as a push and a pop separately, for each length and at odd SP. Only a push and pop together have been timed | Guide, top of stack | modes |
| P6 | Scaled index on each base mode, above all `R3[R4:B]`, `TOS` and memory relative; only register relative and program memory have been timed | Guide, scaled index | modes |
| P7 | Memory relative and external with odd pointers, and with longer displacements | Guide, memory relative and external | modes |
| P8 | Memory space modes as destinations | Guide, memory space | modes |
| P9 | `ACBi` counting in memory, and `ACBB` and `ACBW`. In a register, `ACBD` is 5 to 7 clocks quicker than National says: is memory too? | Guide, ACBi | loops |
| P10 | `EXTi` and `INSi` with offsets above 7 in a register | Measured reference | bits |
| P11 | The 6-clock step in `DIVF` and `DIVL`: a larger sample of operand bits | Guide, DIVf | divide |
| P12 | The loop on the guide's cost model page, `ADDD -4(R1)[R2:D], R0` with `ACBD`: predicted 50 or 51 clocks an element | Guide, cost model | loops |
| P13 | `ANDi` and `CMPi` between registers and with memory as the second operand; only a memory source has been timed | Guide, ANDi and CMPi | simple |
| P14 | Shifts with the destination in memory, and `ASHW` | Guide, ASHi | shifts |
| P15 | `MOVQi` to memory | Guide, MOVQi | simple |
| P16 | `ADDR` on its own in each mode, and to memory. So far it appears only in the set-up of string tests | Guide, ADDR | modes |
| P17 | `MOVXWD` and `MOVZWD`, and all the extending moves to memory | Guide, MOVXiD | simple |
| P18 | `IBITi` and `CBITi` in memory, and `EXTSi`, `INSi` and `INSSi` with the field in memory | Guide, bits | bits |
| P19 | `JSR` and `JUMP` in other modes, above all memory relative, and `JUMP R3` | Guide, JSR | calls |
| P20 | `CASEW` with a table of words, and `CASEi` from a register | Guide, CASEi | calls |
| P21 | `SAVE`, `RESTORE`, `ENTER` and `EXIT` separately. Only each pair has been timed, so the model's split is a guess | Guide, SAVE | frames |
| P22 | `MOVSi` and `CMPSi` with `U` or `W`, `SKPSi` with words and double words, and strings at odd addresses | Guide, strings | strings |
| P23 | `ADDPi`, `SUBPi`, `INDEXi` and `CHECKi` with operands in memory, and `INDEXB` and `INDEXW` | Guide, INDEX | bits |
| P24 | `MOVFL`, `MOVLF`, `NEGf`, `ABSf`, `ROUNDfi`, `FLOORfi`, `LFSR` and `SFSR` with operands in memory; `MOVif` to double precision | Guide, floating-point speed | float |
| P25 | Why `ADDF` to a memory destination takes 5 to 7 clocks more than the model (43 and 49 measured, over registers) | Guide, floating-point speed | float |
| T14 | Does `CHECKi` read the lower bound when the number is above the upper one? The timing fits either | Bounds at every alignment, which makes a read dearer | Timing model | PROBE9 check |
| T15 | `IBITi`, `SBITi` and `CBITi` in memory. The model's times for the last two fit anywhere from -6 to 1 clocks | Each alone, and before an instruction that leaves the bus idle | CONFORM | PROBE9 bits |
| T17 | P25 again: `ADDF` to memory, with and without time to spare after it | | PROBE7 | PROBE9 float |
| T18 | P12 again: the guide's loop at each alignment, and in pieces; and P11's rule on a fresh sample | | PROBE7 | PROBE9 loops, divide |

## Not for this board

- The overflow trap and the V flag need an NS32532, NS32GX32 or NS32GX320.
- `DIA` stops the processor until it is reset, so it can't be timed.
- The MMU instructions need an NS32082 fitted, which Elliot has decided against.
