# Elliot (Cruxinc), 2026-12-20

PROBE8, PROBE9 and PROBEA on the same board as [the earlier runs](../2026-12-17-cruxinc/README.md): an NS32016 Rev K and an
NS32081 Rev D at 6 MHz, with no MMU. They ran from an Econet file server.

| File | Build | Bytes | Outcome | SHA-256 |
|---|---|---|---|---|
| `RESULT8` | `70399CBA` | 45696 | Finished, on the second recorded start. 354 tests have results, and one hung | `79260ac82b558ad4ccbb90e5107b1059a0e453d27e790da86addfc3262f56315` |
| `RESULT9` | `59FA35C7` | 9024 | Finished in one go | `c9d7e626c5b43c8b4b0ad20c5591424fdfc1ad930d6782a7d9db45efc8b057bf` |
| `RESULTA` | `DF62C971` | 1056 | Finished in one go | `d50074b971ccd9bfb55cf9691592688536b098004d12aa086c9581544a19e567` |

PROBE8 twice said "Could not save: Bad command", near the end, and then stalled. Elliot tried several times, and got it to finish with
the errors still appearing. The findings say which tests were involved, and why the results can still be used.

- [`conform/`](conform/README.md) holds the revised CONFORM's run, later the same day. Everything passed.
- The manifests and programs are beside the results, as sent, with a report of each. `proball-sent.zip` is what Elliot received.
- `20261220-cruxinc-probe8-probe9-probea-findings.md` describes what they show.
