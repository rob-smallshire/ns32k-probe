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
    with _data_dir() as include_dirpath:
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
    zip_filepath = output_dirpath / "probe.zip"
    write_zip(zip_filepath, program, new=True)

    manifest_filepath = output_dirpath / f"manifest-{generated.suite_hash:08X}.json"
    manifest_filepath.write_text(json.dumps(generated.manifest, indent=1))
    return Built(binary_filepath, disc_filepath, zip_filepath, manifest_filepath,
                 len(assembly.image), assembly.origin, generated.suite_hash,
                 len(generated.manifest["tests"]), len(warnings))


class _data_dir:
    """The package's data directory as a real path, for panasm's include search."""

    def __enter__(self) -> Path:
        from importlib import resources
        self._context = resources.as_file(data_dirpath())
        return Path(self._context.__enter__())

    def __exit__(self, *exc) -> None:
        self._context.__exit__(*exc)
