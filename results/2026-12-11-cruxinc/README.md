# Elliot (Cruxinc), 2026-12-11

The first run on real hardware: an Acorn 32016 second processor under Pandora V2.00, with an
FPU, and free memory from &100 to &FF9BC (a 1 MB board). Received 2026-12-11 as a bare
`RESULTS` file, 6016 bytes, SHA-256
`a4415877779f4be83e3f807cd3479982463938c3cd73b831d3949a8e5f41faaf`.

- Build: `614A46EE`, whose manifest is beside the results.
- CPU: NS32016, revision K (from the tester, via the user, 2026-12-11).
- FPU: present (the configuration switches say so, and `fpu.movf` passed); part not yet known.
- MMU: none (from the tester, via the user, 2026-12-14; the configuration switches, H'1, agree).

`uv run ns32k-probe report results/2026-12-11-cruxinc/RESULTS`
