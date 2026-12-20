"""A timing probe's program as it ran, and the trace of each measured row's loop.

Beside a set of results lie the manifest, the program itself in a ZIP archive, and the addresses
of its kernels (`kernel_addresses`). The program must be the one that ran, since an instruction's
time depends on its address and on its displacements' lengths.
"""
from __future__ import annotations

import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from ns32k_probe.timing.events import Step
from ns32k_probe.timing.interpreter import Machine

PASSES = 4              # the interpreter runs each loop this often; one pass from the middle is kept
FPU_SINGLE, FPU_LONG = 1, 2
HIGHEST_RAM = 0x100000


def unmodelled(row: dict) -> bool:
    """Whether a row is beyond the interpreter: PROBE9's trace trap, its operations with the undefined length, and
    its reads and writes of the ROM, the links and the Tube."""
    return (row["case"].startswith(("traps-trace-", "others-mul-length", "others-quo-length"))
            or row["case"].startswith("tube-") and isinstance(row["registers"][1], int) and row["registers"][1] >= HIGHEST_RAM)


def kernel_addresses(assembly, manifest: dict) -> dict:
    """The addresses in an assembled probe that a run of its kernels needs."""
    symbols = {name: symbol.value.num for name, symbol in assembly.symbols.items()}
    return {
        "hash": f"{manifest['hash']:08X}",
        "origin": assembly.origin,
        **{name: symbols[name] for name in ("buf1", "buf2", "t_ret", "cur_l", "kernel_done") if name in symbols},
        "cases": {name: {"start": symbols[f"case_{case['number']}"], "loop": symbols[f"case_{case['number']}_loop"]}
                  for name, case in manifest["cases"].items()},
    }


@dataclass(frozen=True)
class Kernels:
    manifest: dict
    addresses: dict
    image: bytes
    results_filepath: Path

    @classmethod
    def load(cls, dirpath: Path, number: int) -> Kernels:
        """PROBE<number>'s manifest, program and addresses, found anywhere under a results directory."""
        (manifest_filepath,) = dirpath.rglob(f"manifest{number}-*.json")
        suffix, dirpath = manifest_filepath.stem.removeprefix("manifest"), manifest_filepath.parent
        with zipfile.ZipFile(dirpath / f"program{suffix}.zip") as archive:
            image = archive.read(f"PROBE{number}")
        return cls(json.loads(manifest_filepath.read_text()),
                   json.loads((dirpath / f"kernels{suffix}.json").read_text()), image,
                   dirpath / f"RESULT{number}")

    def register(self, value) -> int:
        if isinstance(value, int):
            return value & 0xFFFFFFFF
        label, offset = re.fullmatch(r"(\w+)(?:\+(\d+))?", value).groups()
        return self.addresses[label] + int(offset or 0)

    def traces(self):
        """Each measured row with the steps of one pass of its loop, in the order they ran: the
        kernels share two buffers, so a row finds what the rows before it left."""
        machine = Machine(self.image, self.addresses["origin"])
        for row in self.manifest["rows"]:
            if row["kind"] in (0, 3) and not (row["kind"] == 0 and unmodelled(row)):
                steps = self._run(machine, row)
                if row["kind"] == 0:
                    yield row, steps

    def _run(self, machine: Machine, row: dict) -> list[Step]:
        case, addresses = self.manifest["cases"][row["case"]], self.addresses
        check = row["kind"] == 3
        machine.r[:7] = [self.register(v) for v in row["registers"]]
        if case["fpu"]:
            machine.f[:] = [v & 0xFFFFFFFF for v in row["f_words"]]
        machine.procregs.update(FP=0, SP=machine.stack, SB=0, MOD=0, INTBASE=0)
        machine.store(addresses["cur_l"], 4, 1 if check else PASSES)
        machine.pc, loop = addresses["cases"][row["case"]]["start"], addresses["cases"][row["case"]]["loop"]
        if check:
            return []               # checks are not timed, and each loads what it needs
        passes: list[list[Step]] = []
        while machine.pc != addresses["kernel_done"]:
            if machine.pc == loop:
                passes.append([])
            step = machine.step()
            if passes:
                passes[-1].append(step)
        return passes[PASSES // 2]
