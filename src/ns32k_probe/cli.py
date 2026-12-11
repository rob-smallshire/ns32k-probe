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
    """Build the probe program: a bootable ADFS disc (probe.adl), a ZIP of the program for
    an Econet file server (probe.zip), and the manifest that the report needs."""
    from ns32k_probe.build import BuildError, build
    try:
        built = build(output_dirpath)
    except BuildError as exc:
        click.echo(str(exc), err=True)
        sys.exit(1)
    click.echo(f"Build {built.suite_hash:08X}: {built.test_count} tests, {built.size} bytes at "
               f"H'{built.load_address:X}")
    for filepath in (built.disc_filepath, built.zip_filepath, built.binary_filepath, built.manifest_filepath):
        click.echo(f"  {filepath}")


@main.command("report")
@click.argument("results_filepath", metavar="RESULTS", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--manifest", "manifest_filepath", type=click.Path(exists=True, dir_okay=False, path_type=Path),
              help="The manifest of the build that produced the results.")
def report_command(results_filepath, manifest_filepath):
    """Report the results in RESULTS: a disc image, a ZIP, or the RESULTS file itself."""
    from ns32k_probe.report import find_manifest, report
    from ns32k_probe.results import ResultsError, load
    try:
        results = load(results_filepath)
        click.echo(report(results, find_manifest(results, results_filepath, manifest_filepath)), nl=False)
    except ResultsError as exc:
        raise click.ClickException(str(exc)) from None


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
