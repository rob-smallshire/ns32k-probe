"""Assemble the probe program and package it: binary, INF, ADFS disc, ZIP and manifest."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from panasm.assembler import Assembler
from panasm.diagnostics import DiagnosticSink, Severity
from panasm.output import format_listing, write_binary, write_disc, write_inf, write_zip

from ns32k_probe.generate import data_dirpath, generate
from ns32k_probe.model import PROBE, PROBE6, PROBE8, Group, Program
from ns32k_probe.suite import GROUPS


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


def build(output_dirpath: Path, *, program: Program = PROBE, groups: tuple[Group, ...] = GROUPS) -> Built:
    """A behaviour probe: PROBE unless `program` and `groups` say otherwise."""
    name, stem = program.program, program.program.lower()
    output_dirpath.mkdir(parents=True, exist_ok=True)
    generated = generate(groups, program)
    source_filepath = output_dirpath / f"{stem}.s"
    source_filepath.write_text(generated.source)

    sink = DiagnosticSink(max_errors=50)
    assembly = _assemble(source_filepath, sink)
    warnings = [d for d in sink.diagnostics if d.severity == Severity.WARNING]

    binary_filepath = output_dirpath / name
    write_binary(assembly, binary_filepath)
    write_inf(binary_filepath, name, assembly.origin, assembly.entry, len(assembly.image))
    (output_dirpath / f"{stem}.lst").write_text(format_listing(assembly))

    files = [(name, assembly.image, assembly.origin, assembly.entry)]
    disc_filepath = output_dirpath / f"{stem}.adl"
    write_disc(disc_filepath, files, boot=name, new=True)
    ssd_filepath = output_dirpath / f"{stem}.ssd"
    write_ssd(ssd_filepath, assembly.image, assembly.origin, assembly.entry, name=name)
    zip_filepath = output_dirpath / f"{stem}.zip"
    write_zip(zip_filepath, files, new=True)

    manifest_filepath = output_dirpath / program.manifest_filename(generated.suite_hash)
    manifest_filepath.write_text(json.dumps(generated.manifest, indent=1))
    return Built(binary_filepath, disc_filepath, ssd_filepath, zip_filepath, manifest_filepath,
                 len(assembly.image), assembly.origin, generated.suite_hash,
                 len(generated.manifest["tests"]), len(warnings))


def build6(output_dirpath: Path, *, only: set[str] | None = None) -> Built:
    """PROBE6, the second behaviour probe. `only` keeps just the named groups, for trial runs."""
    from ns32k_probe.suite6 import GROUPS as GROUPS6
    return build(output_dirpath, program=PROBE6, groups=tuple(g for g in GROUPS6 if only is None or g.name in only))


def build8(output_dirpath: Path, *, only: set[str] | None = None) -> Built:
    """PROBE8, the third behaviour probe. `only` keeps just the named groups, for trial runs."""
    from ns32k_probe.suite8 import GROUPS as GROUPS8
    return build(output_dirpath, program=PROBE8, groups=tuple(g for g in GROUPS8 if only is None or g.name in only))


def write_ssd(ssd_filepath: Path, image: bytes, load: int, exec_address: int, *,
              name: str, title: str = "NS32K PROBE", boot: str | None = None) -> None:
    """An 80-track single-sided Acorn DFS image holding the program `name` and a !BOOT that runs it.
    DFS keeps 18-bit addresses: &1000 fits. Its names have at most seven characters, which
    is why the harness's files are RESULTS and RUNNING."""
    from oaknut.dfs import ACORN_DFS_80T_SINGLE_SIDED, DFS
    from oaknut.file.boot_option import BootOption

    if ssd_filepath.exists():
        ssd_filepath.unlink()
    with DFS.create_file(ssd_filepath, ACORN_DFS_80T_SINGLE_SIDED, title=title) as dfs:
        (dfs.root / name).write_bytes(image, load_address=load, exec_address=exec_address)
        (dfs.root / "!BOOT").write_bytes((boot or f"*RUN {name}\r").encode("ascii"))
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


def build7(output_dirpath: Path, *, only: set[str] | None = None) -> Built2:
    """PROBE7: timings that PROBE2 to PROBE4 left out. `only` keeps just the named groups, for trial runs."""
    from ns32k_probe.probe2.model import PROBE7
    from ns32k_probe.probe2.suite7 import CASES, GROUPS as GROUPS7
    return build_timing(output_dirpath, PROBE7, CASES, GROUPS7, only=only)


def build9(output_dirpath: Path, *, only: set[str] | None = None) -> Built2:
    """PROBE9: the timings that go with PROBE8. `only` keeps just the named groups, for trial runs."""
    from ns32k_probe.probe2.model import PROBE9
    from ns32k_probe.probe2.suite9 import CASES, GROUPS as GROUPS9
    return build_timing(output_dirpath, PROBE9, CASES, GROUPS9, only=only)


def build_a(output_dirpath: Path) -> Built2:
    """PROBEA: the time that interrupts take."""
    from ns32k_probe.probe5.generate import HostBuildError
    from ns32k_probe.probea.generate import generate as generate_a

    output_dirpath.mkdir(parents=True, exist_ok=True)
    try:
        source, manifest = generate_a()
    except HostBuildError as exc:
        raise BuildError(str(exc)) from None
    source_filepath = output_dirpath / "probea.s"
    source_filepath.write_text(source)
    return _package(output_dirpath, "PROBEA", "A", _assemble(source_filepath), manifest, 60.0)


#: PROBE8's questions need three programs. This runs them in turn.
TOGETHER = ("PROBE8", "PROBE9", "PROBEA")


def package_together(output_dirpath: Path, builds: list[Built | Built2]) -> tuple[Path, Path]:
    """A ZIP and an ADFS disc that hold several built probes, and PROBALL, a command file that runs them all."""
    files = [(b.binary_filepath.name, b.binary_filepath.read_bytes(), 0x1000, 0x1000) for b in builds]
    files.append(("PROBALL", "".join(f"*{name}\r" for name, *_ in files).encode("ascii"), 0, 0))
    zip_filepath, disc_filepath = output_dirpath / "proball.zip", output_dirpath / "proball.adl"
    write_zip(zip_filepath, files, new=True)
    write_disc(disc_filepath, files, title="PROBES 8 9 A", new=True)
    return zip_filepath, disc_filepath


@dataclass(frozen=True)
class BuiltConform:
    """One of CONFORM's programs."""

    name: str
    title: str
    binary_filepath: Path
    ssd_filepath: Path
    catalogue_filepath: Path
    size: int
    build_hash: int
    test_count: int
    case_count: int


def build_conform(output_dirpath: Path) -> tuple[list[BuiltConform], Path, Path]:
    """CONFORM: a DFS disc for each program, then one ADFS disc and one ZIP that hold them all."""
    from ns32k_probe.conform.generate import generate as generate_conform
    from ns32k_probe.conform.suite import PROGRAMS as CONFORM_PROGRAMS

    output_dirpath.mkdir(parents=True, exist_ok=True)
    built, files = [], []
    for name, title, groups in CONFORM_PROGRAMS:
        generated = generate_conform(groups, name)
        stem = name.lower()
        source_filepath = output_dirpath / f"{stem}.s"
        source_filepath.write_text(generated.source)
        assembly = _assemble(source_filepath)
        _check_conform_addresses(assembly)
        binary_filepath = output_dirpath / name
        write_binary(assembly, binary_filepath)
        write_inf(binary_filepath, name, assembly.origin, assembly.entry, len(assembly.image))
        catalogue_filepath = output_dirpath / f"{stem}.txt"
        catalogue_filepath.write_text(generated.catalogue)
        ssd_filepath = output_dirpath / f"{stem}.ssd"
        write_ssd(ssd_filepath, assembly.image, assembly.origin, assembly.entry, name=name, title="CONFORM",
                  boot=_conform_command(name))
        files.append((name, assembly.image, assembly.origin, assembly.entry))
        built.append(BuiltConform(name, title, binary_filepath, ssd_filepath, catalogue_filepath, len(assembly.image),
                                  generated.build_hash, generated.test_count, generated.case_count))
    # A command file that runs them all, each with its log.
    everything = "".join(_conform_command(name) for name, *_ in CONFORM_PROGRAMS).encode("ascii")
    files.append(("CONFALL", everything, 0, 0))
    disc_filepath = output_dirpath / "conform.adl"
    write_disc(disc_filepath, files, title="CONFORM", new=True)
    zip_filepath = output_dirpath / "conform.zip"
    write_zip(zip_filepath, files, new=True)
    return built, disc_filepath, zip_filepath


def _conform_command(name: str) -> str:
    return f"*{name}\r"


def _check_conform_addresses(assembly) -> None:
    """The tests use numbers for these addresses, and the program's source uses labels."""
    from ns32k_probe.conform import model
    for label, address in (("sandbox", model.SANDBOX), ("module1", model.MODULE), ("module2", model.MODULE2),
                           ("links", model.LINKS), ("translation", model.TRANSLATION)):
        if assembly.symbols[label].value.num != address:
            raise BuildError(f"conform.s: {label} isn't at H'{address:X}, where the tests expect it")
    for label, symbol in assembly.symbols.items():
        if label.endswith("_module") and symbol.value.num >= 0x10000:
            raise BuildError(f"{label} is too high for a trap's descriptor, which has 16 bits for a module's address")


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
    _check_table(probe, assembly)
    return _package(output_dirpath, name, probe.number, assembly, generated.manifest,
                    estimated_seconds(generated.manifest, cases))


def _package(output_dirpath: Path, name: str, number: int | str, assembly, manifest: dict,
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


def _assemble(source_filepath: Path, sink: DiagnosticSink | None = None):
    sink = sink or DiagnosticSink(max_errors=50)
    with _include_dirpath() as include_dirpath:
        assembly = Assembler("32016", include_dirpaths=[include_dirpath], sink=sink).assemble_file(
            source_filepath)
    errors = [d for d in sink.diagnostics if d.severity == Severity.ERROR]
    if assembly is None or errors:
        from panasm.diagnostics import render
        raise BuildError("\n".join(render(d, color=False) for d in sink.diagnostics))
    return assembly


def _check_table(probe, assembly) -> None:
    """Every kernel must be within reach of the dispatch table's signed offsets. The assembler can't
    tell: an offset of H'8000 fits an unsigned .word, but CASEW would jump backwards."""
    if probe.offset_size == "D":
        return
    addresses = {name: symbol.value.num for name, symbol in assembly.symbols.items()}
    far = [name for name, address in addresses.items()
           if re.fullmatch(r"case_\d+", name) and address - addresses["kdispatch"] > 0x7FFF]
    if far:
        raise BuildError(f"{probe.program}: {len(far)} kernels, from {far[0]}, are beyond the reach of "
                         "CASEW: give the probe offset_size=\"D\"")


class _include_dirpath:
    """The package's data directory as a real path, for panasm's include search."""

    def __enter__(self) -> Path:
        from importlib import resources
        self._context = resources.as_file(data_dirpath())
        return Path(self._context.__enter__())

    def __exit__(self, *exc) -> None:
        self._context.__exit__(*exc)
