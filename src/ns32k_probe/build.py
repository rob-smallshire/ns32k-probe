"""Assemble the probe program and package it: binary, INF, ADFS disc, ZIP and manifest."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from panasm.assembler import Assembler
from panasm.diagnostics import DiagnosticSink, Severity
from panasm.output import format_listing, write_binary, write_disc, write_inf, write_zip

from ns32k_probe.generate import data_dirpath, generate
from ns32k_probe.suite import GROUPS

PROGRAM_NAME = "PROBE"


@dataclass(frozen=True)
class Built:
    binary_filepath: Path
    disc_filepath: Path
    ssd_filepath: Path
    zip_filepath: Path
    manifest_filepath: Path
    size: int
    load_address: int
    suite_hash: int
    test_count: int
    warnings: int


class BuildError(Exception):
    pass


def build(output_dirpath: Path, *, disc_name: str = "probe.adl") -> Built:
    output_dirpath.mkdir(parents=True, exist_ok=True)
    generated = generate(GROUPS)
    source_filepath = output_dirpath / "probe.s"
    source_filepath.write_text(generated.source)

    sink = DiagnosticSink(max_errors=50)
    with _include_dirpath() as include_dirpath:
        assembly = Assembler("32016", include_dirpaths=[include_dirpath], sink=sink).assemble_file(
            source_filepath)
    errors = [d for d in sink.diagnostics if d.severity == Severity.ERROR]
    if assembly is None or errors:
        from panasm.diagnostics import render
        raise BuildError("\n".join(render(d, color=False) for d in sink.diagnostics))
    warnings = [d for d in sink.diagnostics if d.severity == Severity.WARNING]

    binary_filepath = output_dirpath / PROGRAM_NAME
    write_binary(assembly, binary_filepath)
    write_inf(binary_filepath, PROGRAM_NAME, assembly.origin, assembly.entry, len(assembly.image))
    (output_dirpath / "probe.lst").write_text(format_listing(assembly))

    program = [(PROGRAM_NAME, assembly.image, assembly.origin, assembly.entry)]
    disc_filepath = output_dirpath / disc_name
    write_disc(disc_filepath, program, boot=PROGRAM_NAME, new=True)
    ssd_filepath = output_dirpath / "probe.ssd"
    write_ssd(ssd_filepath, assembly.image, assembly.origin, assembly.entry)
    zip_filepath = output_dirpath / "probe.zip"
    write_zip(zip_filepath, program, new=True)

    manifest_filepath = output_dirpath / f"manifest-{generated.suite_hash:08X}.json"
    manifest_filepath.write_text(json.dumps(generated.manifest, indent=1))
    return Built(binary_filepath, disc_filepath, ssd_filepath, zip_filepath, manifest_filepath,
                 len(assembly.image), assembly.origin, generated.suite_hash,
                 len(generated.manifest["tests"]), len(warnings))


def write_ssd(ssd_filepath: Path, image: bytes, load: int, exec_address: int, *,
              name: str = PROGRAM_NAME) -> None:
    """An 80-track single-sided Acorn DFS image holding PROBE and a !BOOT that runs it.
    DFS keeps 18-bit addresses: &1000 fits. Its names have at most seven characters, which
    is why the harness's files are RESULTS and RUNNING."""
    from oaknut.dfs import ACORN_DFS_80T_SINGLE_SIDED, DFS
    from oaknut.file.boot_option import BootOption

    if ssd_filepath.exists():
        ssd_filepath.unlink()
    with DFS.create_file(ssd_filepath, ACORN_DFS_80T_SINGLE_SIDED, title="NS32K PROBE") as dfs:
        (dfs.root / name).write_bytes(image, load_address=load, exec_address=exec_address)
        (dfs.root / "!BOOT").write_bytes(f"*RUN {name}\r".encode("ascii"))
        dfs.boot_option = BootOption.EXEC


@dataclass(frozen=True)
class Built2:
    binary_filepath: Path
    disc_filepath: Path
    ssd_filepath: Path
    zip_filepath: Path
    manifest_filepath: Path
    size: int
    suite_hash: int
    row_count: int
    estimated_seconds: float


def build2(output_dirpath: Path, *, only: set[str] | None = None) -> Built2:
    """PROBE2, the first timing probe. `only` keeps just the named groups, for trial runs."""
    from ns32k_probe.probe2.model import PROBE2
    from ns32k_probe.probe2.suite import CASES, GROUPS as GROUPS2
    return build_timing(output_dirpath, PROBE2, CASES, GROUPS2, only=only)


def build3(output_dirpath: Path, *, only: set[str] | None = None) -> Built2:
    """PROBE3, the second timing probe. `only` keeps just the named groups, for trial runs."""
    from ns32k_probe.probe2.model import PROBE3
    from ns32k_probe.probe2.suite3 import CASES, GROUPS as GROUPS3
    return build_timing(output_dirpath, PROBE3, CASES, GROUPS3, only=only)


def build4(output_dirpath: Path, *, only: set[str] | None = None) -> Built2:
    """PROBE4: PROBE3's corrected rows, and checks of the published errata. `only` keeps
    just the named groups, for trial runs."""
    from ns32k_probe.probe2.model import PROBE4
    from ns32k_probe.probe2.suite4 import CASES, GROUPS as GROUPS4
    return build_timing(output_dirpath, PROBE4, CASES, GROUPS4, only=only)


def build5(output_dirpath: Path, *, only: set[str] | None = None) -> Built2:
    """PROBE5: the Tube's speed. `only` keeps just the named groups, for trial runs."""
    from ns32k_probe.probe5.generate import HostBuildError, generate as generate5
    from ns32k_probe.probe5.suite import GROUPS as GROUPS5

    output_dirpath.mkdir(parents=True, exist_ok=True)
    try:
        source, manifest = generate5(tuple(g for g in GROUPS5 if only is None or g.name in only))
    except HostBuildError as exc:
        raise BuildError(str(exc)) from None
    source_filepath = output_dirpath / "probe5.s"
    source_filepath.write_text(source)
    return _package(output_dirpath, "PROBE5", 5, _assemble(source_filepath), manifest, 300.0)


def build_timing(output_dirpath: Path, probe, cases, groups, *, only: set[str] | None = None) -> Built2:
    """A timing probe: its program, discs, ZIP and manifest, all named after it."""
    from ns32k_probe.probe2.generate import estimated_seconds, generate as generate2

    name, stem = probe.program, probe.lower
    output_dirpath.mkdir(parents=True, exist_ok=True)
    groups = tuple(g for g in groups if only is None or g.name in only)
    generated = generate2(cases, groups, probe)
    source_filepath = output_dirpath / f"{stem}.s"
    source_filepath.write_text(generated.source)
    assembly = _assemble(source_filepath)
    return _package(output_dirpath, name, probe.number, assembly, generated.manifest,
                    estimated_seconds(generated.manifest, cases))


def _package(output_dirpath: Path, name: str, number: int, assembly, manifest: dict,
             seconds: float) -> Built2:
    """A probe's program, discs, ZIP and manifest."""
    stem = name.lower()
    binary_filepath = output_dirpath / name
    write_binary(assembly, binary_filepath)
    write_inf(binary_filepath, name, assembly.origin, assembly.entry, len(assembly.image))
    (output_dirpath / f"{stem}.lst").write_text(format_listing(assembly))
    program = [(name, assembly.image, assembly.origin, assembly.entry)]
    disc_filepath = output_dirpath / f"{stem}.adl"
    write_disc(disc_filepath, program, boot=name, new=True)
    ssd_filepath = output_dirpath / f"{stem}.ssd"
    write_ssd(ssd_filepath, assembly.image, assembly.origin, assembly.entry, name=name)
    zip_filepath = output_dirpath / f"{stem}.zip"
    write_zip(zip_filepath, program, new=True)
    manifest_filepath = output_dirpath / f"manifest{number}-{manifest['hash']:08X}.json"
    manifest_filepath.write_text(json.dumps(manifest, indent=1))
    return Built2(binary_filepath, disc_filepath, ssd_filepath, zip_filepath, manifest_filepath,
                  len(assembly.image), manifest["hash"], len(manifest["rows"]),
                  seconds)


def _assemble(source_filepath: Path):
    sink = DiagnosticSink(max_errors=50)
    with _include_dirpath() as include_dirpath:
        assembly = Assembler("32016", include_dirpaths=[include_dirpath], sink=sink).assemble_file(
            source_filepath)
    errors = [d for d in sink.diagnostics if d.severity == Severity.ERROR]
    if assembly is None or errors:
        from panasm.diagnostics import render
        raise BuildError("\n".join(render(d, color=False) for d in sink.diagnostics))
    return assembly


class _include_dirpath:
    """The package's data directory as a real path, for panasm's include search."""

    def __enter__(self) -> Path:
        from importlib import resources
        self._context = resources.as_file(data_dirpath())
        return Path(self._context.__enter__())

    def __exit__(self, *exc) -> None:
        self._context.__exit__(*exc)
