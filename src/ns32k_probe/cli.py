"""The ns32k-probe command line."""
from __future__ import annotations

import sys
from pathlib import Path

import click

from ns32k_probe import __version__


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(__version__, prog_name="ns32k-probe")
def main():
    """Probe the behaviour of an NS32016 under Acorn's Pandora, and report what it does."""


@main.command("build")
@click.option("-o", "--output", "output_dirpath", type=click.Path(file_okay=False, path_type=Path),
              default=Path("build"), show_default=True, help="Directory for the program and its disc.")
def build_command(output_dirpath):
    """Build the probes. For each, PROBE and PROBE2 to PROBE4: bootable ADFS (.adl) and DFS (.ssd)
    discs, a ZIP of the program for an Econet file server, and the manifest that the report
    needs."""
    from ns32k_probe.build import BuildError, build
    try:
        built = build(output_dirpath)
    except BuildError as exc:
        click.echo(str(exc), err=True)
        sys.exit(1)
    click.echo(f"PROBE build {built.suite_hash:08X}: {built.test_count} tests, {built.size} bytes at "
               f"H'{built.load_address:X}")
    for filepath in (built.disc_filepath, built.ssd_filepath, built.zip_filepath, built.binary_filepath,
                     built.manifest_filepath):
        click.echo(f"  {filepath}")
    from ns32k_probe.build import build2, build3, build4
    for name, builder in (("PROBE2", build2), ("PROBE3", build3), ("PROBE4", build4)):
        try:
            built2 = builder(output_dirpath)
        except BuildError as exc:
            click.echo(str(exc), err=True)
            sys.exit(1)
        click.echo(f"{name} build {built2.suite_hash:08X}: {built2.row_count} rows, {built2.size} bytes; "
                   f"at most about {built2.estimated_seconds / 60:.0f} minutes at 6 MHz")
        for filepath in (built2.disc_filepath, built2.ssd_filepath, built2.zip_filepath,
                         built2.binary_filepath, built2.manifest_filepath):
            click.echo(f"  {filepath}")


@main.command("report")
@click.argument("results_filepath", metavar="RESULTS", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--manifest", "manifest_filepath", type=click.Path(exists=True, dir_okay=False, path_type=Path),
              help="The manifest of the build that produced the results.")
@click.option("--cpu-hz", "cpu_hz", type=int, help="PROBE2 to PROBE4: the CPU clock, for cycles (default 6000000).")
def report_command(results_filepath, manifest_filepath, cpu_hz):
    """Report the results of PROBE or PROBE2 to PROBE4 in RESULTS: an ADFS or DFS disc image, a
    ZIP, or the RESULTS, RESULT2, RESULT3 or RESULT4 file itself."""
    from ns32k_probe.results import ResultsError
    try:
        probe, results, manifest = _load_any(results_filepath, manifest_filepath)
        if probe == 2:
            from ns32k_probe.probe2.report import report as report2
            click.echo(report2(results, manifest, cpu_hz), nl=False)
        else:
            from ns32k_probe.report import report
            click.echo(report(results, manifest), nl=False)
    except ResultsError as exc:
        raise click.ClickException(str(exc)) from None


def _load_any(results_filepath: Path, manifest_filepath: Path | None):
    """Results of PROBE or a timing probe, whichever the file holds, with their manifest."""
    import json
    from ns32k_probe.results import ResultsError, read_results_bytes
    from ns32k_probe.probe2 import results as results2
    if results_filepath.suffix.lower() in (".adl", ".adm", ".ads", ".adf", ".ssd", ".dsd", ".zip"):
        try:
            data = results2.read_bytes(results_filepath)
        except ResultsError:
            data = read_results_bytes(results_filepath)
    else:
        data = results_filepath.read_bytes()
    from ns32k_probe.probe2.model import PROBES
    if data[:4] in PROBES:
        results = results2.parse(data)
        number = results.probe.number
        if manifest_filepath is None:
            beside = results_filepath.with_name(f"manifest{number}-{results.suite_hash:08X}.json")
            built = Path("build") / beside.name
            manifest_filepath = beside if beside.exists() else built if built.exists() else None
        if manifest_filepath is None:
            raise ResultsError(f"give the manifest of {results.probe.program} build "
                               f"{results.suite_hash:08X} with --manifest")
        manifest = json.loads(manifest_filepath.read_text())
        if manifest["hash"] != results.suite_hash:
            raise ResultsError("the manifest is for a different build")
        return 2, results, manifest
    from ns32k_probe.report import find_manifest
    from ns32k_probe.results import parse
    results = parse(data)
    return 1, results, find_manifest(results, results_filepath, manifest_filepath)


@main.command("compare")
@click.argument("a_filepath", metavar="A", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.argument("b_filepath", metavar="B", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--manifest", "manifest_filepath", type=click.Path(exists=True, dir_okay=False, path_type=Path))
def compare_command(a_filepath, b_filepath, manifest_filepath):
    """Compare two runs of the same build: for example real hardware (A) and an emulator (B)."""
    from ns32k_probe.report import compare, find_manifest
    from ns32k_probe.results import ResultsError, load
    try:
        a, b = load(a_filepath), load(b_filepath)
        manifest = find_manifest(a, a_filepath, manifest_filepath)
        click.echo(compare(a, b, manifest, a_filepath.name, b_filepath.name), nl=False)
    except ResultsError as exc:
        raise click.ClickException(str(exc)) from None


@main.command("list")
def list_command():
    """List the tests."""
    from ns32k_probe.suite import GROUPS
    for group in GROUPS:
        click.echo(f"{group.name}: {group.title}")
        for test in group.tests:
            issue = f"  [{test.issue}]" if test.issue else ""
            click.echo(f"  {test.id}: {test.title}{issue}")
