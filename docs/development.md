# Development

```sh
uv sync
uv run ns32k-probe build              # writes build/probe.adl, probe.ssd, probe.zip, PROBE, manifest,
                                      # and the same for PROBE2 to PROBE9 and PROBEA (probe2.adl, ...,
                                      # manifest2-HASH.json; and so on)
uv run ns32k-probe conform            # writes CONFORM: conf1.ssd to conf5.ssd, conform.adl, conform.zip
uv run ns32k-probe report run.adl      # an ADFS or DFS disc image, a ZIP, or a RESULTS or
                                      # RESULT2 to RESULT7 file
uv run ns32k-probe compare hardware.adl emulator.adl
uv run ns32k-probe list
uv run ns32k-probe model DIRECTORY     # compare the timing model with the results there
uv run ns32k-probe fit DIRECTORY       # refit the timing model to them
uv run pytest
```

Each build has a hash, printed on the 32016's screen and stored in `RESULTS`. The report needs
the manifest of the build that produced the results: the current catalogue if it is unchanged,
otherwise `manifest-HASH.json`, which `build` writes beside the disc. Keep the manifest of any
build that has been sent out.

`tools/bem-run.sh DISC [SECONDS [PROGRAM]]` runs a disc in a private copy of B-Em (BBC Master
128 with the 32016, sound off), so that a build can be checked before it is sent; give
`PROBE2` to `PROBE9`, or `PROBEA`, as the program, and enough seconds, for the others.
`build2(..., only={"method"})` to `build7(..., only={"traps"})` in `build.py` make a probe of just the
named groups, for quick trials.

`tools/beebium-run.py DISC COMMAND [FILE ...]` does the same in Beebium: it types the command at Pandora's prompt, prints the screen
when the program ends, and copies files off the disc.

[CONFORM](conform.md#how-it-is-made) is separate from the probes, and has a page of its own.

## How it works

`ns32k_probe/suite.py` defines PROBE's tests, `suite6.py` PROBE6's, and `suite8.py` PROBE8's. Each has panasm code, the registers, flags and
32-byte sandbox it starts with, and, where a source defines the answer, what should happen.
`generate.py` turns them into panasm source around the fixed harness, `data/harness.s`, and
`build.py` assembles it with panasm and writes the discs and ZIP with oaknut.

The harness enters supervisor mode with `OS_SVR` and installs its own virtual dispatch table
with `OS_SETVDT`, so every trap comes to it. For each test it loads the starting state, runs
the code, and records the registers, the PSR, any trap (with its PC and PSR), the sandbox and,
for FPU tests, the F registers and FSR. Before each test it saves the test's number in
`RUNNING`; after each group it saves `RESULTS`. A later run that finds an unfinished
`RESULTS` of the same build loads it, skips the tests already done, and marks the one named in
`RUNNING` as hung. (PROBE6 uses `RESULT6` and `RUN6`, and PROBE8 `RESULT8` and `RUN8`.) The names have at most seven characters, so that DFS can hold them.

The layout of `RESULTS` is described at the top of `data/harness.s` and read by `results.py`.

## Releasing

```sh
uv run bump-my-version bump patch      # or minor, or major: edits the version, commits, and tags it
git push --follow-tags
```

Pushing the tag runs `.github/workflows/release.yml`. It runs the tests, builds every probe and CONFORM, and attaches the discs, ZIPs, catalogues and
manifests to a GitHub release. Nothing goes to PyPI.

**Keep every build reproducible.** People may send results from any release, and the report needs the manifest of the build that made them.
`tests/test_reproducible.py` rebuilds PROBE4, PROBE6 and PROBE7 and compares them with the programs that ran on real hardware. If you change one of
those programs on purpose, take it out of that test: the original stays beside its results.
