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
    """Build the probes. For each, PROBE, PROBE2 to PROBE9 and PROBEA: bootable ADFS (.adl) and DFS (.ssd)
    discs, a ZIP of the program for an Econet file server, and the manifest that the report
    needs."""
    from ns32k_probe.build import (
        BuildError, build, build2, build3, build4, build5, build6, build7, build8, build9, build_a,
        TOGETHER, package_together)
    together = {}
    for name, builder in (("PROBE", build), ("PROBE6", build6), ("PROBE8", build8)):
        try:
            built = builder(output_dirpath)
        except BuildError as exc:
            click.echo(str(exc), err=True)
            sys.exit(1)
        together[name] = built
        click.echo(f"{name} build {built.suite_hash:08X}: {built.test_count} tests, {built.size} bytes at "
                   f"H'{built.load_address:X}")
        for filepath in (built.disc_filepath, built.ssd_filepath, built.zip_filepath, built.binary_filepath,
                         built.manifest_filepath):
            click.echo(f"  {filepath}")
    for name, builder in (("PROBE2", build2), ("PROBE3", build3), ("PROBE4", build4), ("PROBE5", build5),
                          ("PROBE7", build7), ("PROBE9", build9), ("PROBEA", build_a)):
        try:
            built2 = builder(output_dirpath)
        except BuildError as exc:
            click.echo(str(exc), err=True)
            sys.exit(1)
        together[name] = built2
        click.echo(f"{name} build {built2.suite_hash:08X}: {built2.row_count} rows, {built2.size} bytes; "
                   f"at most about {built2.estimated_seconds / 60:.0f} minutes at 6 MHz")
        for filepath in (built2.disc_filepath, built2.ssd_filepath, built2.zip_filepath,
                         built2.binary_filepath, built2.manifest_filepath):
            click.echo(f"  {filepath}")
    click.echo(f"{', '.join(TOGETHER)} and PROBALL, which runs them in turn:")
    for filepath in package_together(output_dirpath, [together[name] for name in TOGETHER]):
        click.echo(f"  {filepath}")


@main.command("conform")
@click.option("-o", "--output", "output_dirpath", type=click.Path(file_okay=False, path_type=Path),
              default=Path("build"), show_default=True, help="Directory for the programs and their discs.")
def conform_command(output_dirpath):
    """Build CONFORM, the programs CONF1 and so on that check an emulator, or a board, against the real chips. There is
    a DFS disc (.ssd) for each program, an ADFS disc (conform.adl) and a ZIP (conform.zip) that hold them all, and a text
    file for each that says what every test does."""
    from ns32k_probe.build import BuildError, build_conform
    try:
        built, disc_filepath, zip_filepath = build_conform(output_dirpath)
    except BuildError as exc:
        click.echo(str(exc), err=True)
        sys.exit(1)
    for program in built:
        click.echo(f"{program.name} build {program.build_hash:08X}: {program.title}. {program.test_count} tests, "
                   f"{program.case_count} cases, {program.size} bytes")
        for filepath in (program.ssd_filepath, program.binary_filepath, program.catalogue_filepath):
            click.echo(f"  {filepath}")
    click.echo(f"All of them:\n  {disc_filepath}\n  {zip_filepath}")


@main.command("report")
@click.argument("results_filepath", metavar="RESULTS", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--manifest", "manifest_filepath", type=click.Path(exists=True, dir_okay=False, path_type=Path),
              help="The manifest of the build that produced the results.")
@click.option("--cpu-hz", "cpu_hz", type=int, help="The timing probes: the CPU clock, for cycles (default 6000000).")
def report_command(results_filepath, manifest_filepath, cpu_hz):
    """Report the results of any of the probes in RESULTS: an ADFS or DFS disc image, a ZIP, or the results
    file itself (RESULTS, RESULT2 to RESULT9 or RESULTA)."""
    from ns32k_probe.results import ResultsError
    try:
        probe, results, manifest = _load_any(results_filepath, manifest_filepath)
        if probe == "A":
            from ns32k_probe.probea.report import report as report_a
            click.echo(report_a(results, manifest), nl=False)
        elif probe == 5:
            from ns32k_probe.probe5.report import report as report5
            click.echo(report5(results, manifest), nl=False)
        elif probe == 2:
            from ns32k_probe.probe2.report import report as report2
            click.echo(report2(results, manifest, cpu_hz), nl=False)
        else:
            from ns32k_probe.report import report
            click.echo(report(results, manifest), nl=False)
    except ResultsError as exc:
        raise click.ClickException(str(exc)) from None


def _load_any(results_filepath: Path, manifest_filepath: Path | None):
    """Results of a behaviour probe or a timing probe, whichever the file holds, with their manifest."""
    from ns32k_probe.model import PROGRAMS
    from ns32k_probe.probe2 import results as results2
    from ns32k_probe.probe2.model import PROBES
    from ns32k_probe.results import ResultsError, read_results_bytes
    suffixes = (".adl", ".adm", ".ads", ".adf", ".ssd", ".dsd", ".zip")
    if results_filepath.suffix.lower() in suffixes:
        names = ["RESULTA", "RESULT5"] + [p.results_name for p in (*reversed(PROBES.values()), *PROGRAMS.values())]
        data = None
        for name in names:
            try:
                data = read_results_bytes(results_filepath, name)
                break
            except ResultsError:
                pass
        if data is None:
            raise ResultsError(f"{results_filepath}: no results file ({', '.join(sorted(names))}); has a probe run?")
    else:
        data = results_filepath.read_bytes()
    from ns32k_probe.probe5.generate import MAGIC as MAGIC5
    if data[:4] == MAGIC5:
        from ns32k_probe.probe5.report import parse as parse5
        manifest = _load_manifest(results_filepath, manifest_filepath, 5, int.from_bytes(data[12:16], "little"))
        return 5, parse5(data, manifest), manifest
    from ns32k_probe.probea.generate import MAGIC as MAGIC_A
    if data[:4] == MAGIC_A:
        from ns32k_probe.probea.report import parse as parse_a
        manifest = _load_manifest(results_filepath, manifest_filepath, "A", int.from_bytes(data[12:16], "little"))
        return "A", parse_a(data, manifest), manifest
    if data[:4] in PROBES:
        results = results2.parse(data)
        manifest = _load_manifest(results_filepath, manifest_filepath, results.probe.number, results.suite_hash)
        return 2, results, manifest
    from ns32k_probe.report import find_manifest
    from ns32k_probe.results import parse
    results = parse(data)
    return 1, results, find_manifest(results, results_filepath, manifest_filepath)


def _load_manifest(results_filepath: Path, manifest_filepath: Path | None, number: int | str,
                   suite_hash: int) -> dict:
    """The manifest of a numbered probe's build: the one given, or beside the results, or built."""
    import json
    from ns32k_probe.results import ResultsError
    if manifest_filepath is None:
        beside = results_filepath.with_name(f"manifest{number}-{suite_hash:08X}.json")
        built = Path("build") / beside.name
        manifest_filepath = beside if beside.exists() else built if built.exists() else None
    if manifest_filepath is None:
        raise ResultsError(f"give the manifest of PROBE{number} build {suite_hash:08X} with --manifest")
    manifest = json.loads(manifest_filepath.read_text())
    if manifest["hash"] != suite_hash:
        raise ResultsError("the manifest is for a different build")
    return manifest


@main.command("compare")
@click.argument("a_filepath", metavar="A", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.argument("b_filepath", metavar="B", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option("--manifest", "manifest_filepath", type=click.Path(exists=True, dir_okay=False, path_type=Path))
def compare_command(a_filepath, b_filepath, manifest_filepath):
    """Compare two runs of the same build of PROBE, PROBE6 or PROBE8: for example real hardware (A) and an emulator (B)."""
    from ns32k_probe.report import compare, find_manifest
    from ns32k_probe.results import ResultsError, load
    try:
        a, b = load(a_filepath), load(b_filepath)
        manifest = find_manifest(a, a_filepath, manifest_filepath)
        click.echo(compare(a, b, manifest, a_filepath.name, b_filepath.name), nl=False)
    except ResultsError as exc:
        raise click.ClickException(str(exc)) from None


@main.command("model")
@click.argument("results_dirpath", metavar="DIRECTORY",
                type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--worst", type=click.IntRange(0), default=20, show_default=True,
              help="How many of the worst cases to list.")
@click.option("--export", "export_filepath", type=click.Path(dir_okay=False, path_type=Path),
              help="Also write the measured and modelled times as a tab-separated table.")
def model_command(results_dirpath, worst, export_filepath):
    """Compare the timing model with the results of PROBES 2, 3, 4, 7 and 9, anywhere in DIRECTORY, each
    beside its manifest, program and kernel addresses."""
    from ns32k_probe.timing.oracle import compare, export, report
    timed = compare(results_dirpath)
    click.echo(report(timed, worst), nl=False)
    if export_filepath:
        export_filepath.write_text(export(timed, results_dirpath))


@main.command("fit")
@click.argument("results_dirpath", metavar="DIRECTORY",
                type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option("--hold-out", "seeds", type=int, multiple=True, metavar="SEED",
              help="Instead, test the fit: refit without a random quarter of the loops, and see how well "
                   "the model does on those. May be repeated.")
def fit_command(results_dirpath, seeds):
    """Refit the timing model's clocks to the results in DIRECTORY, starting from the present ones, and
    list any that would change. Takes several minutes, and writes nothing."""
    try:
        import scipy  # noqa: F401
    except ImportError:
        raise click.ClickException("fitting needs numpy and scipy: run `uv sync --extra fit`") from None
    from ns32k_probe.timing.fit import Solver, distinct_loops, hold_out, summarise
    from ns32k_probe.timing.timings import TIMINGS
    loops = distinct_loops(results_dirpath)
    if seeds:
        for seed in seeds:
            fitted, held, left_out = hold_out(loops, TIMINGS, seed)
            click.echo(f"seed {seed}\n  fitted    {fitted}\n  held out  {held}\n"
                       f"  {left_out} more were held out, but use a timing that no fitted loop does")
        return
    with Solver(loops, TIMINGS) as solver:
        click.echo(f"now: {summarise(solver.errors(TIMINGS))}")
        fitted = solver.solve(TIMINGS, click.echo)
    for key, value in TIMINGS.items():
        if fitted[key] != value:
            click.echo(f"  {key}: {value} -> {fitted[key]}")


@main.command("list")
def list_command():
    """List the behaviour tests: PROBE's, PROBE6's and PROBE8's."""
    from ns32k_probe.model import PROGRAMS
    from ns32k_probe.report import catalogue
    for program in PROGRAMS.values():
        click.echo(f"== {program.program}")
        for group in catalogue(program):
            click.echo(f"{group.name}: {group.title}")
            for test in group.tests:
                issue = f"  [{test.issue}]" if test.issue else ""
                click.echo(f"  {test.id}: {test.title}{issue}")
