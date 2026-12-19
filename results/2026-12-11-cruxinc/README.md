# Elliot (Cruxinc), 2026-12-11

The first run on real hardware: an Acorn 32016 second processor under Pandora V2.00, with an
FPU, and free memory from &100 to &FF9BC (a 1 MB board). Received 2026-12-11 as a bare
`RESULTS` file, 6016 bytes, SHA-256
`a4415877779f4be83e3f807cd3479982463938c3cd73b831d3949a8e5f41faaf`.

- Build: `614A46EE`, whose manifest is beside the results. `program-614A46EE.zip` holds the program, rebuilt on 2026-12-19
  from commit `206ce43`. Its manifest matches. The current source makes a later build.
- CPU: NS32016, revision K (from the tester, via the user, 2026-12-11).
- FPU: NS32081, revision D (from the tester, via the user, 2026-12-14). National's errata for
  that revision (UI85 [pdf 8], in ns32k-research) apply.
- Clock: the crystal is marked 12 MHz (from the tester, via the user, 2026-12-14). The TCU
  halves it, so the CPU and FPU clock (CTTL) is the nominal 6 MHz.
- MMU: none (from the tester, via the user, 2026-12-14; the configuration switches, H'1, agree).
- Files: saved to an Econet file server, an Acorn A5000 running RISC OS (from the user, 2026-12-19, as what the tester
  will have used; not recorded run by run).

`uv run ns32k-probe report results/2026-12-11-cruxinc/RESULTS`

## PROBE2

Received 2026-12-14 as a bare `RESULT2` file, 42688 bytes, SHA-256
`11fe9881edf5a788189b45edae0b633b2c1d1bb659489a74536544d51d5d9ca5`. One run, finished; the clock read 425 times in 16 ticks at
both the start and the end.

- Build: `84428AC6`, whose manifest (`manifest2-84428AC6.json`) is beside the results.
- `RESULT2-report.txt` is the report generated from them.
- `20261214-cruxinc-probe2-findings.md` describes what they show.

`uv run ns32k-probe report results/2026-12-11-cruxinc/RESULT2 --manifest results/2026-12-11-cruxinc/manifest2-84428AC6.json`

## PROBE3

Received 2026-12-14 as a bare `RESULT3` file, 28768 bytes, SHA-256
`86323d7eaae002672d06c32c38918b50c89282d873a7a87d58ee8de7e19d8a71`. One run, finished; the clock
read 423 times in 16 ticks and 6745 and 6742 times in 256, at the start and the end.

- Build: `3A57B202`, whose manifest (`manifest3-3A57B202.json`) is beside the results.
- `RESULT3-report.txt` is the report generated from them.
- `20261214-cruxinc-probe3-findings.md` describes what they show.

`uv run ns32k-probe report results/2026-12-11-cruxinc/RESULT3`

## PROBE4

Received 2026-12-15 as a bare `RESULT4` file, 7296 bytes, SHA-256
`3ff6f694a79aaf1dfb345dda5358ba0958f03e14da880359697a8378d6935064`. Finished. Elliot ran it twice;
the second run kept the rows already saved, so it isn't an independent repeat. The clock read 428 and 427 times in 16 ticks and 6797 and 6800
times in 256, at the start and the end.

- Build: `1FAF34A8`, whose manifest (`manifest4-1FAF34A8.json`) is beside the results.
- `RESULT4-report.txt` is the report generated from them.
- `20261215-cruxinc-probe4-findings.md` describes what they show.

`uv run ns32k-probe report results/2026-12-11-cruxinc/RESULT4`

## The timing model

- `program2-84428AC6.zip`, `program3-3A57B202.zip` and `program4-1FAF34A8.zip` hold the programs that
  ran, rebuilt on 2026-12-16 from the commits that made them. Their hashes and manifests match.
- `kernels2-84428AC6.json` and so on give the addresses of each program's kernels.
- `../timing-model-report.txt` compares the model with every row, including PROBE7's, and `../timing-oracle.tsv`
  lists both. [The timing model](../../docs/timing-model.md) explains the columns.

`uv run ns32k-probe model results`

## PROBE5

Received 2026-12-15 as a bare `RESULT5` file, 36672 bytes, SHA-256
`e131a98242c4eb5b4b45c2d7a7a923ae3e8b54b32e2164e233e8064d5c422a53`. One run, finished. The host
was a BBC Master 128 (from the tester, via the user, 2026-12-15); `OS_BYTE` 0 agrees (type 3).

- Build: `0C062F77`, whose manifest (`manifest5-0C062F77.json`) is beside the results. `program5-0C062F77.zip` holds the
  program, rebuilt in the same way. The BBC's half of the test is inside it.
- `RESULT5-report.txt` is the report generated from them.
- `20261215-cruxinc-probe5-findings.md` describes what they show.

`uv run ns32k-probe report results/2026-12-11-cruxinc/RESULT5`
