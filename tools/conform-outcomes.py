"""Write the files of measurements that CONFORM's tests are made from, in src/ns32k_probe/data:

- measured.tsv: what PROBE's and PROBE6's tests did on the real board;
- timings.tsv: some loops from results/timing-oracle.tsv.

Run it from the repository's root, after adding results. A line of measured.tsv has the probe, the test's id, the trap (or -), the
flags afterwards, the registers that changed, the 32-byte sandbox (or - if it didn't change), the FSR, and F0 to F7.
"""
import json
from pathlib import Path

from ns32k_probe.conform.model import flag_names
from ns32k_probe.results import parse

RUNS = (
    ("PROBE", "results/2026-12-11-cruxinc/RESULTS", "results/2026-12-11-cruxinc/manifest-614A46EE.json"),
    ("PROBE6", "results/2026-12-17-cruxinc/RESULT6", "results/2026-12-17-cruxinc/manifest6-8DF2FA55.json"),
)
OUTPUT_FILEPATH = Path("src/ns32k_probe/data/measured.tsv")
TIMINGS_FILEPATH = Path("src/ns32k_probe/data/timings.tsv")
#: Rows of the oracle: the probe's number, then its rows. Between them they use each part of the timing model.
#: None depends on what is in memory, or on the flags at the start.
TIMED_ROWS = {
    2: (13,),
    3: (93, 575, 524, 534, 539, 529, 564, 595, 559, 94, 108, 113, 118, 435, 483, 507, 721, 751, 784, 838, 804, 633, 630,
        635, 653, 654, 655, 846, 855),
    7: (31, 139, 174, 382, 394, 332, 485, 491, 718),
}


def main() -> None:
    measured()
    timings()


def timings() -> None:
    header, *rows = Path("results/timing-oracle.tsv").read_text().splitlines()
    chosen = [row for row in rows if int(row.split("\t")[1]) in TIMED_ROWS.get(int(row.split("\t")[0]), ())]
    TIMINGS_FILEPATH.write_text("\n".join([header, *chosen]) + "\n")


def measured() -> None:
    lines = ["probe\tid\ttrap\tflags\tregisters\tsandbox\tfsr\tf"]
    for probe, results_filepath, manifest_filepath in RUNS:
        results = parse(Path(results_filepath).read_bytes())
        tests = json.loads(Path(manifest_filepath).read_text())["tests"]
        for test, record in zip(tests, results.records, strict=True):
            if record.status not in (2, 3):
                continue
            changed = ",".join(f"{n}={after:X}" for n, (before, after) in enumerate(
                zip(test["registers"], record.registers)) if before != after)
            psr = record.trap_psr if record.trap else record.psr
            lines.append("\t".join((
                probe, test["id"], record.trap or "-", flag_names(psr) or "-", changed or "-",
                "-" if record.sandbox.hex() == test["sandbox"] else record.sandbox.hex(),
                f"{record.fsr:X}" if test["fpu"] else "-",
                ",".join(f"{word:X}" for word in record.f_registers) if test["fpu"] else "-")))
    OUTPUT_FILEPATH.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
