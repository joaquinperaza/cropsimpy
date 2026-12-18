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

from cropsimpy.core.session import Session
from cropsimpy.io.csvout import write_csv
from cropsimpy.management import Experiment

CASES = DATA / "crgro_options"
# Case: crop, inputs, treatments and numeric fields compared
OPTIONS = {
    # PHOTO = R: IPSIM accepts any letter, and CROPGRO assimilates only with C or L.
    "photo_r": ("SB", "soybean", 2, 88_376),
    # DETACH = Y in the species file of peanut: pod detachment (PODDET).
    "detach": ("PN", "crgro", 9, 490_509),
    # The phosphorus experiments of peanut without their pests (DISES = N).
    "phosphorus": ("PN", "crgro", 16, 1_215_152),
}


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
    inputs = Inputs(INPUTS / drivers, genotypes, crop)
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


def _soybean(outputs, **changes):
    """Run treatment 1 of UFGA7801.SBX, with options of its simulation controls changed."""
    filex = DATA / "soybean" / "UFGA7801" / "UFGA7801.SBX"
    experiment = Experiment.from_filex(filex)
    for section, values in changes.items():
        for controls in experiment.simulation_controls:
            for code, value in values.items():
                setattr(getattr(controls, section), code, value)
    inputs = Inputs(INPUTS / "soybean", INPUTS, "SB")
    inputs.start_experiment(filex)
    inputs.session = Session("A", outputs=outputs)
    return inputs.run(experiment, 1)


def test_comma_separated_crop_files_of_cropgro_stop():
    """OPGROW's plantgro.csv, plantn.csv and plantc.csv (FMOPT = C) are not ported."""
    result = _soybean({"PlantGro.OUT", "Summary.OUT", "plantgro.csv"})
    with pytest.raises(NotImplementedError, match="comma-separated"):
        write_csv(result, "plantgro.csv")


@pytest.mark.parametrize("photo", ["L", "C", "R"])
def test_only_leaf_photosynthesis_writes_and_lists_etphot(photo):
    """CAOUT = Y requests carbon outputs, but only PHOTO = L calls OPETPHOT."""
    result = _soybean({"ETPhot.OUT", "OUTPUT.LST"}, methods={"photo": photo})
    assert "PlantC.OUT" in result.output_list
    assert bool(result.etphot) == ("ETPhot.OUT" in result.output_list) == (photo == "L")


def test_ozone_with_leaf_photosynthesis_stops():
    """ETPHOT's ozone factor (DISES = O with PHOTO = L) is not ported; PHOTO = C has it."""
    with pytest.raises(NotImplementedError, match="ozone"):
        _soybean({"Summary.OUT"}, options={"dises": "O"})
    canopy = _soybean({"Summary.OUT"}, options={"dises": "O"}, methods={"photo": "C"})
    assert canopy.summary["HWAM"] > 0
