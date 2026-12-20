"""The programs that ran on real hardware can be rebuilt, byte for byte, from this source."""
import shutil
from pathlib import Path
from zipfile import ZipFile

import pytest

from ns32k_probe.build import build4, build5, build6, build7, build8, build9, build_a

RESULTS_DIRPATH = Path(__file__).parent.parent / "results"


@pytest.mark.parametrize("builder, program_filename", [
    (build4, "2026-12-11-cruxinc/program4-1FAF34A8.zip"),
    pytest.param(build5, "2026-12-11-cruxinc/program5-0C062F77.zip",
                 marks=pytest.mark.skipif(shutil.which("beebasm") is None, reason="beebasm is not installed")),
    (build6, "2026-12-17-cruxinc/program6-8DF2FA55.zip"),
    (build7, "2026-12-17-cruxinc/program7-B924E694.zip"),
    (build8, "2026-12-20-cruxinc/program8-70399CBA.zip"),
    (build9, "2026-12-20-cruxinc/program9-59FA35C7.zip"),
    pytest.param(build_a, "2026-12-20-cruxinc/programA-DF62C971.zip",
                 marks=pytest.mark.skipif(shutil.which("beebasm") is None, reason="beebasm is not installed")),
])
def test_rebuilds_the_program_that_ran(builder, program_filename, tmp_path):
    with ZipFile(RESULTS_DIRPATH / program_filename) as archive:
        [name] = archive.namelist()
        ran = archive.read(name)
    assert builder(tmp_path).binary_filepath.read_bytes() == ran
