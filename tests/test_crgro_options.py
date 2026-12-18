"""Options of CROPGRO that no example experiment of DSSAT-CSM exercises alone.

Each case is a controlled variant of an example, run with the unmodified DSSAT-CSM 4.8.6.4
(`tests/data/README.md` says how): every numeric report must agree at the printed precision.
"""

import shutil
import zipfile
from contextlib import ExitStack
from types import SimpleNamespace

import pytest
from conftest import DATA, INPUTS
from reference.validate_soybean import Inputs, open_reports, validate

from cropsimpy.io.out import read_summary_text
from cropsimpy.weather import Weather

CASES = DATA / "crgro_options"
# Case: crop, inputs, treatments and numeric fields compared
OPTIONS = {
    # PHOTO = R: IPSIM accepts any letter, and CROPGRO assimilates only with C or L.
    "photo_r": ("SB", "soybean", 2, 88_376),
    # DETACH = Y in the species file of peanut: pod detachment (PODDET).
    "detach": ("PN", "crgro", 9, 490_509),
    # The phosphorus experiments of peanut without their pests (DISES = N).
    "phosphorus": ("PN", "crgro", 16, 992_496),
    # DISES = O: the ozone of the weather file lowers the photosynthesis of an ecotype that
    # is sensitive to it and sheds its leaves, with the leaf photosynthesis (ETPHOT) and
    # with the canopy photosynthesis (PHOTO).
    "ozone": ("SB", "soybean", 2, 98_888),
    "ozone_canopy": ("SB", "soybean", 2, 94_360),
}


class OzoneInputs(Inputs):
    """The inputs of the ozone runs: the weather file with an ozone column."""

    def weather(self, station, year, last=None):
        return Weather.from_wth(CASES / "ozone" / "UFOZ7801.WTH")


@pytest.mark.parametrize("name", sorted(OPTIONS))
def test_option_agrees_with_dssat(name, tmp_path):
    crop, drivers, treatments, fields = OPTIONS[name]
    folder = CASES / name
    genotypes = INPUTS
    if name == "detach":
        # The species file with the switch on, beside the cultivars and ecotypes as distributed
        genotypes = tmp_path / "genotype"
        genotypes.mkdir()
        for suffix in ("CUL", "ECO"):
            shutil.copyfile(INPUTS / f"PNGRO048.{suffix}", genotypes / f"PNGRO048.{suffix}")
        shutil.copyfile(folder / "PNGRO048.SPE", genotypes / "PNGRO048.SPE")
    if name.startswith("ozone"):
        # The ecotype file with an ecotype sensitive to ozone, beside the other two files
        genotypes = tmp_path / "genotype"
        genotypes.mkdir()
        for suffix in ("CUL", "SPE"):
            shutil.copyfile(INPUTS / f"SBGRO048.{suffix}", genotypes / f"SBGRO048.{suffix}")
        shutil.copyfile(CASES / "ozone" / "SBGRO048.ECO", genotypes / "SBGRO048.ECO")
    kind = OzoneInputs if name.startswith("ozone") else Inputs
    inputs = kind(INPUTS / drivers, genotypes, crop)
    args = SimpleNamespace(reference=folder, only=None, quiet=True, crop=crop)
    with zipfile.ZipFile(folder / "reports.zip") as archive, ExitStack() as stack:
        runs, totals = validate(
            args, open_reports(stack, tmp_path), reports=zipfile.Path(archive), inputs=inputs
        )
    assert len(runs) == treatments
    for run in runs:
        assert run["status"] == "completed", (run["experiment"], run["treatment"], run["error"])
    for report, counts in totals.items():
        for kind in ("mismatches", "large", "missing_rows", "extra_rows", "unavailable"):
            assert not counts[kind], (name, report, kind, counts[kind])
    assert sum(counts["compared"] for counts in totals.values()) == fields


def test_pod_detachment_removes_pods():
    """The reference of the detachment case does lose pods (PWDD of PlantGro.OUT)."""
    with zipfile.ZipFile(CASES / "detach" / "reports.zip") as archive:
        text = archive.read("UFGA7901/PlantGro.OUT").decode("latin-1")
    header = next(line for line in text.splitlines() if line.startswith("@YEAR"))
    column = header.split().index("PWDD")
    rows = [line.split() for line in text.splitlines() if line[:3] == " 19"]
    assert max(int(row[column]) for row in rows) == 378


@pytest.mark.parametrize("name", ["ozone", "ozone_canopy"])
def test_ozone_lowers_the_yield(name):
    """The references of the ozone cases do lose yield (HWAM of Summary.OUT)."""
    clean = read_summary_text(DATA / "soybean" / "UFGA7801" / "Summary.OUT")
    ozone = read_summary_text(CASES / name / "UFGA7801" / "Summary.OUT")
    assert len(clean) == len(ozone) == 2
    for without, damaged in zip(clean, ozone):
        assert int(damaged["HWAM"]) < 0.8 * int(without["HWAM"])
