# Elliot (Cruxinc), 2026-12-17

PROBE6 and PROBE7 on the same board as [the earlier runs](../2026-12-11-cruxinc/README.md): an NS32016 Rev K
and an NS32081 Rev D at 6 MHz, with no MMU. Three files were received on 2026-12-17.

| File here | Received as | Bytes | SHA-256 |
|---|---|---|---|
| `RESULT6` | `RESULT6F.IN` | 48512 | `099a6d2f5473aa11877f49c5dcc13a0c115a319b135afe46c1b78bd07c2e5d41` |
| `RESULT6-damaged` | `RESULT6` | 11520 | `94494194b1deefa97640f33f25b4f3f5084b8b8243c2f4802140be57ac7c73a3` |
| `RESULT7` | `RESULT7` | 30432 | `cc9c54c8f947b80f80442c8a30862e64e425f8625439272858416a427f94ba70` |

- `RESULT6` is a finished run of build `8DF2FA55`, started 4 times, with tests 304 and 305 marked hung.
- `RESULT6-damaged` is an earlier run. The first byte of its header is 0 where `N` should be, and the file
  stops after test 87. Its 88 records are the same as `RESULT6`'s, byte for byte.
- `RESULT7` is a finished run of build `B924E694`, in one go.
- The manifests and programs are beside them, as sent, with a report of each.
- `PROBE7-model-comparison.txt` compares the timing model, as it was before this run, with PROBE7's rows.
- `20261217-cruxinc-probe6-probe7-findings.md` describes what they show.

`uv run ns32k-probe report results/2026-12-17-cruxinc/RESULT6` (or `RESULT7`)
