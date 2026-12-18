# Findings: the speed of the Tube, from the PROBE5 run

From PROBE5 build `0C062F77` on Elliot's (Cruxinc's) Acorn 32016 second processor, received
2026-12-15. The board has a 6 MHz NS32016 Rev K under Pandora V2.00. The host was a BBC Master
128 (from the tester, via the user), with a 2 MHz 6502. The raw results, their manifest and the
generated report are beside this file: `RESULT5`, `manifest5-0C062F77.json` and
`RESULT5-report.txt`.

AN004 is Acorn's [Application Note 004, *Tube*](https://mdfs.net/Info/Comp/Acorn/AppNotes/004.pdf),
issue 1.10, 12 October 1992. kB means 1000 bytes.

## Summary

| Question | Answer on this machine |
|---|---|
| How fast is the Tube with both ends polling? | 75 to 95 kB/s, whichever register is used |
| What is the fastest way found? | Pairs through register 3 with the BBC not polling: 129 kB/s to the BBC, at least 143 kB/s to the 32016 |
| The fastest using Pandora's own transfers? | Type 7, 256 bytes to the 32016: at least 111 kB/s. Type 6, to the BBC: 87 kB/s |
| **Does Pandora meet Acorn's timing rules?** | **Not at 6 MHz, for types 0, 1, 2, 3 and 6. Type 7 does** |
| Did Acorn know? | It seems so: ADFS 1.40, made for the 32016, slows every hard-disc Tube loop to 22 µs a byte or more |
| How long is a one-byte round trip? | 17 to 18 µs by polling, 32 µs by NMI |
| What does a system call cost? | 88 µs before any Tube traffic; 250 to 360 µs for simple `OS_BYTE` and `OS_WORD` calls |
| Does using the Tube at once slow the 32016? | Only its Tube reads, by at most 6% of a tight loop |

## The run

It finished in one run with no hangs. The only wrong bytes were in the pace sweeps and the
shortest lead time, where they were expected. Most repetitions agree within a few microseconds.

## Pandora misses Acorn's timing rules at 6 MHz

AN004 gives each transfer type a "service time": the most the second processor may take over
each byte or pair. The BBC's code doesn't poll, so it relies on this. PROBE5 sped up the BBC in
steps of 0.5 µs until bytes went wrong.

| Type | Direction | Method | Acorn allows | Pandora needs | |
|---|---|---|---|---|---|
| 0 | to the BBC | NMI | 24 µs a byte | 30 | **too slow** |
| 1 | to the 32016 | NMI | 24 µs a byte | 29 | **too slow** |
| 2 | to the BBC | NMI | 26 µs a pair | 36 | **too slow** |
| 3 | to the 32016 | NMI | 26 µs a pair | 35.5 | **too slow** |
| 6 | to the BBC, 256 bytes | polling | 10 µs a byte | 11.5 | **too slow** |
| 7 | to the 32016, 256 bytes | polling | 10 µs a byte | 9 or less | meets it |

The edges are sharp. One step (0.5 µs) faster than the figure above, types 0 to 3 had 210 to
1163 wrong bytes of 1280, and type 6 had 471.

**A faster board would do better.** If the time scales with the clock, types 0 and 1 would need
about 22 µs at 8 MHz, and pairs about 27. At 10 MHz, which the board was designed for, all would
meet the rules. This is arithmetic, not measurement.

**What it could break.** These are predictions from instruction counts in the acornaeology
disassemblies. We haven't seen any of them fail. ADFS 1.50 and 2.03, in the Master's MOS 3.20 and
3.50, have the same loops as 1.30 for whole and part sectors on a hard disc. We don't know which
versions Elliot's Master has.

| Loop | Type | Its pace | Needed |
|---|---|---|---|
| ADFS 1.30, floppy disc | 0, 1 | 32 µs, set by the disc | 30, 29: works, with little to spare |
| ADFS 1.30, part of a sector, reading a file (&B9CF) | 1 | 30 µs | 29: just works |
| ADFS 1.30, part of a sector, writing a file (&B9CF) | 0 | 29.5 µs | 30: **predicted to fail**, by one cycle |
| ADFS 1.30, hard disc, saving (&8210) | 6 | about 10 µs | 11.5: **predicted to fail** |
| ADFS 1.30, hard disc, loading (&8228) | 7 | about 10 µs | 9 or less: works |
| ADFS 1.30, hard disc, loading the last part-sector (&8B97) | 1 | 26 µs | 29: **predicted to fail** |
| ANFS 4.18, a short copy loop (&9FF7) | 1 | 25 µs | 29: **predicted to fail** |
| AN004's own example for type 6 | 6 | 10.5 µs | 11.5: **predicted to fail** |

A failure would be silent: the bytes are wrong, and nothing reports an error.

**Acorn met this problem, and slowed ADFS down for it.** ADFS 1.40 was made for the 32016.
J.G. Harston's [list of ADFS versions](https://stardot.org.uk/forums/viewtopic.php?t=7878) says so,
and that there was one version for the BBC B and B+ and one for the Master. We compared the BBC B
version ([ROM library](https://tobylobster.github.io/rom_library/?md5=e92d7422b48e82cf1e564f8fafbf62bc),
MD5 `e92d7422b48e82cf1e564f8fafbf62bc`) with 1.30, instruction by instruction. It is the BBC B
version: it keeps its workspace at &1000, as 1.30 does, where the Master's ADFS 1.50 uses &C200.

Every loop that moves hard-disc data over the Tube has an extra delay. The paces are counted from
the instructions, with one extra cycle for each access to the 1 MHz bus:

| Loop in 1.40 | Type | 1.30 | 1.40 | This board needs |
|---|---|---|---|---|
| Saving whole sectors (&8222) | 6 | 10 µs | 22 µs | 11.5 |
| Loading whole sectors (&823D) | 7 | 10 µs | 22 µs | 9 or less |
| Loading the last part-sector (&8BAF) | 1 | 26 µs | 50 µs | 29 |
| Part of a sector, reading a file (&B9F8) | 1 | 30 µs | 54 µs | 29 |
| Part of a sector, writing a file (&B9F8) | 0 | 29.5 µs | 53.5 µs | 30 |
| Other SCSI commands, a byte at a time (&815E) | 0, 1 | about 43 µs | about 67 µs | 30, 29 |

- The delays are nested `JSR`s to an `RTS`: 12 µs in the first two loops and 24 µs in the others.
- This supports the predictions above. All three ADFS loops predicted to fail were slowed, and all
  now have ample margin. It isn't proof: the ROM doesn't say why each delay is there.
- Loops that this board can already keep up with were slowed too, type 7 included. So the delays
  look like a generous allowance, not a measured limit.
- **The price is speed.** A hard disc can't supply a 32016 faster than about 45 kB/s with 1.40,
  against 100 kB/s with 1.30.
- The floppy driver is gone. In its place are the error "MFM floppy drivers not installed" and a
  signature, "Huge wrote this!", from Hugo Tyson of Acorn. Harston's list says that the driver was
  replaced by the new timing code, but the delays themselves take only a few bytes.

**The wait before the first byte.** Type 2 went wrong when the BBC read about 20 µs after &0406
returned, and was right at about 31 µs. Acorn's rule is 26 µs, which lies between, so this doesn't
show whether Pandora meets it. The other types were right at 20 µs, the shortest tried. For
types 1, 3 and 7 Acorn allows no wait at all, which this didn't test.

**When the BBC goes too fast, NMIs may nest: not confirmed on hardware.** A new one arrives before the last
handler has returned. In MAME they then stacked up, and a version of the probe on the normal program stack crashed, so
the probe moved to the interrupt stack. Nothing in this run shows whether the real chip does the same. By the datasheet
it should take the new NMI at the next instruction boundary, but for pairs, a rough simulation
fits the limits above better if it waits for the handler's `RETT`. For bytes, the limits fall between the two.

*Corrected 2026-12-18: this first said that NMIs do nest.*

## Streams

Both ends poll the status before each byte or pair. The figures come from the difference between
1024 and 256 bytes, so starting costs cancel.

| Register | To the BBC | To the 32016 |
|---|---|---|
| 1 | 12.3 µs a byte, 81 kB/s | 12.3 µs, 81 kB/s |
| 2 | 12.3 µs, 81 kB/s | 12.3 µs, 82 kB/s |
| 3, single bytes | 10.9 µs, 92 kB/s | 13.4 µs, 75 kB/s |
| 3, pairs | 11.3 µs, 89 kB/s | 10.5 µs, 95 kB/s |
| 4 | 12.3 µs, 81 kB/s | 12.3 µs, 81 kB/s |

- These are the best times. To the 32016 through registers 1, 2 and 4, repeats varied by up to
  10% (12.3 to 13.5 µs): two polling loops can fall into step in more than one way.
- **The processors are the limit, not the Tube.** Each byte costs each side a status check, two
  memory accesses and a loop, which takes about 12 µs at either end.

**Without polling on the BBC**, while the 32016 polls register 3:

| | To the BBC | To the 32016 |
|---|---|---|
| Single bytes | 11.0 µs, 91 kB/s | 10.5 µs, 95 kB/s |
| Pairs | 7.75 µs a byte, 129 kB/s | 7.0 µs a byte or less, at least 143 kB/s |

Pairs to the 32016 never failed, even in the BBC's fastest loop, so the 32016's limit is higher.
These rates leave no margin. Real code should go a little slower.

## Round trips and set-up

| | Time |
|---|---|
| A byte to the 32016 and back, polling | 17.4 to 18.2 µs |
| The same, with the 32016 answering from an NMI handler | 32.0 µs |
| Claim the Tube, set up a type 1 transfer, release it | 293 µs |

One 256-byte type 7 transfer takes about 2.6 ms in all: 2.3 ms of data and about 0.26 ms around it.

## System calls

Measured with the BBC's 10 ms clock, so within about 1%.

| Call | Time |
|---|---|
| `OS_VERSION`, which doesn't use the Tube | 88 µs |
| `OS_WRCH` of a null | 152 µs |
| `OS_BYTE` 0, and H'DA | 250 and 344 µs |
| `OS_WORD` H'E0, 2 bytes each way | 320 µs |
| `OS_WORD` H'E0, 128 bytes out and 2 back | 2.4 ms: 17 µs for each extra byte |
| `OS_WORD` H'E0, 2 bytes out and 128 back | 1.8 ms: 12 µs for each extra byte |
| `OS_STRING` of 64 nulls | 9.7 ms: 152 µs each, the same as `OS_WRCH` |
| `OS_CLI` of `*LINE N` | 5.6 ms |

- **The 88 µs is Pandora's own overhead** for any system call: about 525 cycles.
- **`OS_STRING` is no faster than `OS_WRCH`**, because the BBC's handling of each character is
  the limit.
- **`*LINE` is slow on the BBC's side.** In the MAME run, on a Model B, it took 1.2 ms. The
  difference is probably how the Master's MOS looks up commands.

## Both processors using the Tube at once

Acorn's service manual says that the 32016's clock pauses when both access the Tube at the same
moment (ACSM 10 [pdf 11]).
- Loops that don't touch the Tube weren't affected, whatever the BBC did (within 0.2%).
- A loop of Tube reads took 5.77 to 5.95 µs a turn with the BBC quiet, and 5.85 to 6.14 with it
  busy. At worst that is 6%, or 0.4 µs a read. Quiet runs already fall into two groups, so part of
  this isn't contention.
- Even with the BBC quiet, reading the Tube took at least 0.29 µs longer than reading RAM: 1.7 cycles.

**For most software, contention can be ignored.**

## What this means

- **For bulk data to the 32016**, use type 7: it is fast, safe and works with Pandora as it is.
- **For bulk data to the BBC**, use type 6 with at least 12 µs a byte, not Acorn's 10. For more
  speed, use pairs through register 3 with code at both ends.
- **For small messages**, poll registers directly. A system call costs as much as 20 to 30 bytes.
- **For types 0 to 3**, allow at least 32 µs a byte and 38 µs a pair.
- **A 50 Hz frame** holds about 7 type 7 pages (1.8 kB) if the BBC does nothing else.
- **For emulators:** these limits test the Tube and the 32016's NMI timing together. B-Em got every
  transfer right at every pace. MAME kept up with 16 µs a byte on types 0 and 1 and 21.5 µs a pair on
  types 2 and 3, faster than the hardware, but its types 6 and 7 never worked.

## Still open

- Whether hard-disc transfers with an ordinary ADFS, and ANFS's short copies, really do lose bytes
  on this board. Saving a known file to a hard disc, loading it back and comparing it would show
  the first. ADFS 1.40 would be the control. Elliot's Master would need the Master version, which we haven't seen.
- How fast pairs to the 32016 can go. The BBC's loop would need unrolling.
- Type 2's exact first-byte time, between 20 and 31 µs.
