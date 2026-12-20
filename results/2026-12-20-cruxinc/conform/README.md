# CONFORM, 2026-12-20

The revised [CONFORM](../../../docs/conform.md) on Elliot's (Cruxinc's) board, the same as in [the earlier runs](../../2026-12-17-cruxinc/README.md): an NS32016
Rev K and an NS32081 Rev D at 6 MHz, with no MMU and 1 MB of memory. **All 1,168 tests passed.** None was skipped.

| Program | Build | Passed | Failed | SHA-256 of the log |
|---|---|---|---|---|
| `CONF1` | `445EECC8` | 183 | 0 | `51a70b60761b8f4b89b2d2271f591cf39eeb2dd67eed05ba95db66c62699b9f9` |
| `CONF2` | `543B2F8A` | 183 | 0 | `236a552a38ad2ed9638aae76e82d3213b457f0e438a040f424f7846c7b675a63` |
| `CONF3` | `4F96A256` | 239 | 0 | `02b466910d912b27b9647380eee4230f848dfd02419b3415ef84c0ad779863d5` |
| `CONF4` | `5EE4317A` | 159 | 0 | `adf98221a82bc923a80ba4ea15629173045dee6f5904d838e40beea99411a9ca` |
| `CONF5` | `9C2EDF4E` | 404 | 0 | `bbd3978a36ae1218f3df3689b366a725afccf20ae802918219555834d697544e` |

- `LOG1` to `LOG5` are as received, in a folder called `CONFRES2`, with CR line ends. We have one run of these builds.
- `conform-sent.zip` holds the programs that ran, built from commit `1e60e79`.
- `catalogue/` says what every test in them does and expects.

The run confirms:
- the ten tests that failed [the day before](../../2026-12-19-cruxinc/README.md), which now expect what the board did;
- the 71 tests that CONF5 gained from [PROBE8 and PROBE9](../20261220-cruxinc-probe8-probe9-probea-findings.md). PROBE8 had trouble saving its results, so it is useful to see them again from another program;
- all 47 timings, each within 3% or 2 hundredths of a second.

It doesn't test the new messages for a test with many failures, as there were none.
