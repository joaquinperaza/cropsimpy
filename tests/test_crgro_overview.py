"""Compare the complete soybean OVERVIEW.OUT from every mode-A run with DSSAT-CSM."""

import pytest
from conftest import DATA, INPUTS
from reference.overview_comparison import compare_overview
from reference.sgcer_variants import CONTROLS, put
from test_uncommon_options import inputs

from cropsimpy.core.session import Session
from cropsimpy.io.sol import description_field, family_field
from cropsimpy.soil import Soil

FAMILY = "Loamy,silic,hyperth Arenic Paleudult"  # That of IBMZ910014


def test_soil_labels_preserve_blanks_until_edited():
    soil = Soil.from_sol(INPUTS / "soybean/Soil/BR.SOL", "BRPA080004")
    assert (soil.description, soil.family) == ("Oxisol", "Oxisols")
    assert (description_field(soil), family_field(soil)) == ("  Oxisol", "    Oxisols")
    assert "_text" not in soil.to_json()
    soil.description, soil.family = "Updated soil", "Updated family"
    assert (description_field(soil), family_field(soil)) == (soil.description, soil.family)


@pytest.mark.parametrize(
    "description,family,echo,header",
    [  # The same soil with other texts, in INFO.OUT and OVERVIEW.OUT of DSSAT-CSM v4.8.6.4
        ("Millhopper Fine Sand", "", ["MILLHOPPER FINE SAND", ""], "Millhopper Fine Sand"),
        ("Millhopper Fine Sand", "-99", ["MILLHOPPER FINE SAND", "-99"], "Millhopper Fine Sand"),
        ("-99", FAMILY, ["-99", FAMILY.upper()], "-99"),
        ("", "", ["", ""], ""),
        ("   -99", "  x", ["-99", "X"], "   -99"),
    ],
)
def test_soil_texts_that_are_blank_or_missing(tmp_path, description, family, echo, header):
    case = DATA / "session_controls" / "maize_in_batch"
    for path in case.iterdir():
        if path.name != "reports.zip":
            (tmp_path / path.name).write_bytes(path.read_bytes())
    text = (case / "SOIL.SOL").read_text(encoding="latin-1")
    text = text.replace("Millhopper Fine Sand", description)
    text = text.replace(FAMILY, family)
    (tmp_path / "SOIL.SOL").write_text(text, encoding="latin-1")
    filex = (case / "HGLV3205.MZX").read_text(encoding="latin-1")
    for code in ("VBOSE", "OVVEW"):
        filex = put(filex, CONTROLS, code, "Y", 1)
    (tmp_path / "HGLV3205.MZX").write_text(filex, encoding="latin-1")
    arguments = inputs(tmp_path, 1, "HGLV3205.MZX", "HGLV3205", "MZCER048")
    (result,) = Session("C").run(**arguments)
    soil = next(m for m in result.messages if m.lines and m.lines[0].startswith("Soil ID"))
    assert [line.strip() for line in soil.lines[1:3]] == echo
    line = next(line for line in result.overview.splitlines() if "TEXTURE" in line)
    assert line.rstrip() == f" SOIL           : IBMZ910014     TEXTURE : -99   - {header}".rstrip()


@pytest.fixture(scope="module")
def overview_differences(soybean_reference, soybean_supplemental):
    """Check every run, including the file title and separators between runs."""
    differences = {}
    experiments = sorted({experiment for experiment, _ in soybean_supplemental})
    assert len(experiments) == 36
    for experiment in experiments:
        path = soybean_reference / experiment / "OVERVIEW.OUT"
        reference = path.read_text(encoding="latin-1")
        runs = [key for key in sorted(soybean_supplemental) if key[0] == experiment]
        text = "".join(soybean_supplemental[key].overview for key in runs)
        differences.update(compare_overview(experiment, reference, text, len(runs)))
    return differences


def test_complete_soybean_overview(overview_differences):
    assert not overview_differences, overview_differences
