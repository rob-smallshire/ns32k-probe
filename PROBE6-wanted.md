# Wanted for PROBE6

Questions collected for the next hardware test, while writing the ns32000-guide site and from earlier
runs. Nothing here is built yet. Add to the list as gaps turn up, with where the question came from.
When a test is designed, check each item against what PROBE to PROBE4 already measured.

The timings marked "assumed" are ones the timing model or the guide already relies on.

## Behaviour

| # | Question | Suggested test | Came from |
|---|---|---|---|
| B1 | Does `ADDR` keep all 32 bits of its sum on a chip with 24 address lines? The guide recommends `ADDR 0(R0)[R0:W], R0` for multiplying by 3 | `ADDR` with sums above 2^24 and with a negative register; each scale factor; and `ADDR R0[R0:W], R0` | Guide, MULi and scaled index |
| B2 | What does `DEIi` leave when the quotient doesn't fit? | `DEIB`, `DEIW` and `DEID` with the high half equal to, and above, the divisor. Record both halves and the PSR | Guide, DEIi |
| B3 | What do `QUOi` and `DIVi` give for the most negative number ÷ -1, and `REMi` and `MODi`? | All four, at each length | Guide, dividing integers |
| B4 | Does Trap (DVZ) leave the destination and PSR alone, as ISR 3-6 says? | All five divisions, in a register and in memory | Guide, dividing integers |
| B5 | `MEIi` and `DEIi` with odd registers other than R1, and the byte forms | R3, R5 and R7; `MEIB`, `DEIB` | OI-5 |
| B6 | Does `MEIi` to `TOS` leave SP alone? | `MEID R1, TOS`, reading SP before and after | ISR 5-91 |
| B7 | `BICPSRD` and `BISPSRD` with a non-zero operand | A few harmless bits: C, F, Z | OI-13 |
| B8 | Absolute and register-relative addresses beyond 24 bits | Repeat OI-2's loads at addresses known not to hold 0 | OI-2 |
| B9 | What do double-precision operands in odd F registers do? | Set all eight registers to distinct values, then `MOVL`, `ADDL` with one odd operand at a time | OI-6 |
| B10 | Undefined operations inside valid formats, and format 12 | One encoding of each, expecting Trap (UND) | OI-4 |
| B11 | Immediate mode for an operand that is written | `MOVB R0, <immediate>`: trap, or discarded? | OI-11, guide, immediate |
| B12 | What do shifts and rotations give when the count is as long as the operand, or longer? `ASHD` by -32 was as quick as by 0, so perhaps it does nothing | `ASHi`, `LSHi` and `ROTi` at each length, by ±length, ±(length + 1), ±32, ±64, 127 and -128 | Guide, ASHi; ISR 3-16 |

## Timing: never measured

| # | Instructions | Notes | Came from |
|---|---|---|---|
| T1 | `SUBi`, `ADDCi`, `SUBCi`, `ORi`, `XORi`, `BICi` | Assumed equal to `ADDi`. One length each, register and memory, would confirm it | Timing model's `ASSUMED` |
| T2 | `ADDQi`, `CMPQi` | Register and memory. Assumed 0 and 3 clocks for the operation in the guide | Guide, ADDQi |
| T3 | `NEGi`, `ABSi` (both signs), `COMi`, `NOTi` | National gives 9, 12 or 13, 11 and 9 clocks between registers | Guide, NEGi and ABSi |
| T4 | `Scondi`, true and false | | ISR B-10 |
| T5 | `MOVXBW`, `MOVZBW`; and `MOVXiD`, `MOVZiD` between registers | Only the memory forms of `MOVXBD` and `MOVZBD` were timed | ISR B-8, B-9 |
| T6 | `LPRi`, `SPRi` for each register; `ADJSPi`; `BISPSRi` | National gives ranges with no explanation | ISR B-5 to B-10 |
| T7 | `CBITIi`, `CVTP`, `CMPST`, `SKPST` | | ISR B-6, B-10 |
| T8 | `CXPD`, and a call through a second module | | ISR B-7 |
| T9 | Traps: `SVC`, `FLAG`, `BPT`, DVZ, UND, with `RETT` | Pandora's vectors must be borrowed | ISR B-5 to B-10 |
| T10 | `MOVSUi`, `MOVUSi` | They should work without an MMU, from supervisor mode, with both spaces the same | Guide, MOVSUi |

## Timing: measured only in part

| # | Question | Came from |
|---|---|---|
| P1 | `FFSi` starting above bit 0, and a base whose 1 bits all lie below the start | Guide, FFSi |
| P2 | `MEIi` and `DEIi` with operands in memory | Guide, MEIi and DEIi |
| P3 | `QUOi`, `REMi`, `DIVi` and `MODi` with the dividend in memory; `REM`, `DIV` and `MOD` with the divisor in memory | Guide, DIVi |
| P4 | `MULi` from memory to memory, and with an immediate | Guide, MULi |
| P5 | `TOS` as a push and a pop separately, for each length and at odd SP. Only a push and pop together have been timed | Guide, top of stack |
| P6 | Scaled index on each base mode, above all `R3[R4:B]`, `TOS` and memory relative; only register relative and program memory have been timed | Guide, scaled index |
| P7 | Memory relative and external with odd pointers, and with longer displacements | Guide, memory relative and external |
| P8 | Memory space modes as destinations | Guide, memory space |
| P9 | `ACBi` counting in memory, and `ACBB` and `ACBW`. In a register, `ACBD` is 5 to 7 clocks quicker than National says: is memory too? | Guide, ACBi |
| P10 | `EXTi` and `INSi` with offsets above 7 in a register | Measured reference |
| P11 | The 6-clock step in `DIVF` and `DIVL`: a larger sample of operand bits | Guide, DIVf |
| P12 | The loop on the guide's cost model page, `ADDD -4(R1)[R2:D], R0` with `ACBD`: predicted 50 or 51 clocks an element | Guide, cost model |
| P13 | `ANDi` and `CMPi` between registers and with memory as the second operand; only a memory source has been timed | Guide, ANDi and CMPi |
| P14 | Shifts with the destination in memory, and `ASHW` | Guide, ASHi |
| P15 | `MOVQi` to memory | Guide, MOVQi |
| P16 | `ADDR` on its own in each mode, and to memory. So far it appears only in the set-up of string tests | Guide, ADDR |
| P17 | `MOVXWD` and `MOVZWD`, and all the extending moves to memory | Guide, MOVXiD |
| P18 | `IBITi` and `CBITi` in memory, and `EXTSi`, `INSi` and `INSSi` with the field in memory | Guide, bits |
| P19 | `JSR` and `JUMP` in other modes, above all memory relative, and `JUMP R3` | Guide, JSR |
| P20 | `CASEW` with a table of words, and `CASEi` from a register | Guide, CASEi |
| P21 | `SAVE`, `RESTORE`, `ENTER` and `EXIT` separately. Only each pair has been timed, so the model's split is a guess | Guide, SAVE |
| P22 | `MOVSi` and `CMPSi` with `U` or `W`, `SKPSi` with words and double words, and strings at odd addresses | Guide, strings |
| P23 | `ADDPi`, `SUBPi`, `INDEXi` and `CHECKi` with operands in memory, and `INDEXB` and `INDEXW` | Guide, INDEX |
| P24 | `MOVFL`, `MOVLF`, `NEGf`, `ABSf`, `ROUNDfi`, `FLOORfi`, `LFSR` and `SFSR` with operands in memory; `MOVif` to double precision | Guide, floating-point speed |
| P25 | Why `ADDF` to a memory destination takes 5 to 7 clocks more than the model (43 and 49 measured, over registers) | Guide, floating-point speed |

## Not for this board

- The overflow trap and the V flag need an NS32532, NS32GX32 or NS32GX320.
- The MMU instructions need an NS32082 fitted, which Elliot has decided against.
