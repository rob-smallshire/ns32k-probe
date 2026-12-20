# The timing model

`ns32k_probe/timing/` is a model of how long the NS32016 and NS32081 take, fitted to the measurements of
PROBES 2, 3, 4, 7 and 9. It can serve as a test oracle for an emulator.

```sh
uv run ns32k-probe model results
uv run ns32k-probe model results --export results/timing-oracle.tsv
```

The first compares the model with every measured row. The second also writes the oracle table. Both outputs
are kept, as `results/timing-model-report.txt` and `results/timing-oracle.tsv`.

**What it simulates.**
- The bus, at 4 clocks a cycle, with odd addresses costing extra cycles.
- The 8-byte prefetch queue, which a branch empties.
- The clocks each instruction spends inside the chips (`timings.py`).
- The board, kept apart from the chips: DRAM refresh, wait states and an MMU (`Board` in `bus.py`).
  Refresh follows Acorn's circuit diagram, with nothing fitted.

**How good it is.** Over the 3,067 rows it was fitted to, the mean error is 0.58%, the median 0.16% and
the worst 12%. The last fit, after PROBE9, moved only the clocks that PROBE9 gave new evidence on: traps, `RETT`, `CHECKi` above its upper
bound, conversions to integers, and bits in memory. PROBE9's rows for the trace trap, the undefined length, and the ROM, links and Tube are left out.

That is on the rows it was fitted to. To see how well it predicts, we set aside a random quarter of the distinct
loops, disturbed every value, and fitted the rest. The loops set aside then had mean errors of 0.67% and 0.93%, in
two trials. In the second, the worst was 59%. Those trials came before the exact rule for division, below.

**On someone else's hardware.** National's application note 464 (1986) publishes a loop of 30 instructions between
registers, and its time on an NS32016 at 10 MHz with and without an NS32082 MMU. The model was never fitted to those
figures. It is 1.2 to 2.4% above all six (`test_predicts_times_that_national_published`). This also checks that an MMU
costs one clock in each bus cycle.

The largest known gaps:
- **A tight loop** of `ADDD -4(R1)[R2:D], R0` and `ACBD` takes 46.3 clocks an element at an even address, and the
  model says 50.6.
- **`TBITi` in memory with a constant offset** is 7 to 10% slow.
- **`MOVD R1, TOS` then `MOVD TOS, R0`,** `JUMP` to an absolute address, and `INSSi` in memory are 10 to 12% slow.

**How the FPU divides.** `DIVF` and `DIVL` sometimes take 6 clocks more. The model predicts which by simulating a
textbook radix-2 SRT divider (`overshoots` in `chip.py`), whose remainder is kept as a sum and a carry. The extra
clocks come when the final remainder is negative, so that the quotient is one too high.
- It is right for all 229 distinct divisions timed between registers. Simulated non-restoring division gets 177,
  and the best threshold on the quotient's next bits 180.
- It takes 26 steps for single precision and 55 for double. The 29 more steps match the 29 more clocks.
- It was the best of about 19,000 variants, but it is the textbook one, not a tuned one. It needs 54 or 55 fraction
  bits; with 56, one case is wrong.

- It also predicts divisions that it wasn't chosen on. Of 8,990 radix-2 variants, only the textbook one fits all 183
  distinct divisions in PROBES 2 and 3, and it then gets all 46 of PROBE7's new ones. Always saying "no" gets 31.
- PROBE9 then timed 24 more, chosen at random. It is right for all of them.
- The best of 15,000 radix-4 variants gets 173 of the 229.

So the NS32081 Rev. D behaves exactly as a radix-2 SRT divider would, in every division timed. It very probably has
one, but that is inferred from timings.

**Does it need a pipeline?** National says that the chip decodes one instruction while it executes the last, and
that a result is written to memory while the next instruction runs. We tried both in place of the one rule we
use, `long.after_short`:
- Decoding in parallel fits: it finds 3 clocks for a short opcode and 5 for a long one. But it does no better
  than the rule, with a mean of 0.59% for each before rounding to whole clocks (and before the exact
  rule for division), and a worse median.
- Writing in parallel fits badly, with a mean of 1.1%. Each extra bus cycle of a write costs its full 4 clocks.

So the model stays simple. This says what the totals can distinguish, not how the chip is built.

**Fitting it again,** after new measurements or a change to the rules:

```sh
uv sync --extra fit
uv run ns32k-probe fit results                                  # about 7 minutes
uv run ns32k-probe fit results --hold-out 1 --hold-out 2        # the check above
```

The first lists the values in `timings.py` that would change, and leaves you to change them. `fit.py` explains
the method.

**Using it from an emulator.** `events.py`, `bus.py`, `timings.py` and `chip.py` need only the
standard library. Describe each executed instruction as a `Step`, pass it to `Chip.run`, and read
`Chip.time`. An instruction that the probes did not measure raises `UnknownInstruction`.

**Using the table from any language.** Each line of `timing-oracle.tsv` is one measured loop. To
reproduce one:
1. Unpack `PROBE2`, `PROBE3`, `PROBE4` or `PROBE7` from the `programN-HASH.zip` beside its results, and load
   it at H'1000.
2. Set R0 to R6 and, if `fpu` is 1, F0 to F7 from the table, which is in hexadecimal.
3. Store a loop count in the variable `cur_l` (its address is in `kernelsN-HASH.json`), and start at
   `start`.
4. Time successive arrivals at `loop`. Let the first few passes settle, then average over many, since
   refresh makes single passes vary.
5. Compare with `measured` (the hardware), `model`, or `model_no_refresh` if the emulator has no
   refresh. All are CPU clocks for one pass, which holds `unroll` copies of `body`.

Run a probe's rows in order, as some use buffers that earlier ones filled.
