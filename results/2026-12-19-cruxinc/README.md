# Elliot (Cruxinc), 2026-12-19

The first run of [CONFORM](../../docs/conform.md) on a real board, the same as in [the earlier runs](../2026-12-17-cruxinc/README.md): an NS32016
Rev K and an NS32081 Rev D at 6 MHz, with no MMU and 1 MB of memory. Elliot ran all five programs twice. The logs are as received, with CR line ends.

| Here | Received as | What it is |
|---|---|---|
| `run1/LOG1` to `LOG5` | `CONFRES1/` | The first run |
| `run2/LOG1` to `LOG5` | `CONFRES2/` | The second run. Each log is the same as the first run's, byte for byte |
| `conform-sent.zip` | | The programs that ran |
| `catalogue/conf1.txt` to `conf5.txt` | | What every test in them does and expects |

| Program | Build | Passed | Failed | SHA-256 of the log |
|---|---|---|---|---|
| `CONF1` | `8A4C7E63` | 183 | 0 | `a25ae2348e5a756df3c32ddd5388e0c8031142bad26be5ae8af1d98ed8ae1086` |
| `CONF2` | `8E35ECBC` | 179 | 2 | `7bbe59b70190e71fe63cbd59f614170767c675f51a8fdb7ec734bd815709d12d` |
| `CONF3` | `0168D461` | 238 | 1 | `34089d61a3ef2acd66347a93074f6c85d856064634aeed26482f09cd01e6522e` |
| `CONF4` | `35FFC312` | 144 | 7 | `37983432f796cedd7645291558990d02bb8c36b8ec16025825db69bd56ba26b8` |
| `CONF5` | `02ECA04A` | 333 | 0 | `29204edc640971cbb6b29ac0e9e079fcd1c5057ef733fbab8c7ad6005bc4dcbd` |

[20261219-cruxinc-conform-findings.md](20261219-cruxinc-conform-findings.md) says what the ten failures mean.
