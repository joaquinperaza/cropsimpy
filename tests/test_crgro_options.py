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
from reference.phosphorus import BALANCES, check_balance, check_session
from reference.validate_soybean import (
    DAILY,
    Inputs,
    compare_daily,
    difference,
    open_reports,
    read_reference,
    validate,
)

from cropsimpy.core.outputs import default_outputs
from cropsimpy.core.phases import Phase
from cropsimpy.core.session import Session
from cropsimpy.core.simulation import Land
from cropsimpy.io.out import read_out_text, read_summary_text
from cropsimpy.management import Experiment
from cropsimpy.weather import Weather

CASES = DATA / "crgro_options"
# Case: crop, inputs, treatments and numeric fields compared
OPTIONS = {
    # PHOTO = R: IPSIM accepts any letter, and CROPGRO assimilates only with C or L.
    "photo_r": ("SB", "soybean", 2, 88_376),
    # DETACH = Y in the species file of peanut: pod detachment (PODDET).
    "detach": ("PN", "crgro", 9, 490_509),
    # The phosphorus experiments of peanut without their pests (DISES = N).
    "phosphorus": ("PN", "crgro", 16, 1_215_152),
    # DISES = O: the ozone of the weather file lowers the photosynthesis of an ecotype that
    # is sensitive to it and sheds its leaves, with the leaf photosynthesis (ETPHOT) and
    # with the canopy photosynthesis (PHOTO).
    "ozone": ("SB", "soybean", 2, 98_888),
    "ozone_canopy": ("SB", "soybean", 2, 94_360),
    # The insect damage of UFGA7802.SBX with phosphorus (a synthetic soil analysis).
    "pests_phosphorus": ("SB", "soybean", 4, 72_304),
}


PHOSPHORUS_REPORTS = {
    "PlantP.OUT", "SoilPi.OUT", "PlantPBal.OUT", "SoilPBalSum.OUT", "SoilPiBal.OUT",
    "SoilPoBal.OUT",
}  # fmt: skip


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


def test_pod_detachment_stops_on_the_first_day_of_the_next_year(tmp_path, monkeypatch):
    """PODDET leaves its arrays after the year of the stage R2, and DSSAT-CSM stops.

    GHWA0305.PNX without pests, sown on October 1, with the pod detachment on: the first peg
    (R2) is on November 3, and on January 1 DSSAT stops with "Index '301' of dimension 1 of array
    'wtshe' above upper bound of 300" (PODDET.for, line 170). It leaves the daily files of
    the first treatment up to December 31, which must agree, and no summary.
    """
    folder = CASES / "detach_year_end"
    genotypes = tmp_path / "genotype"
    genotypes.mkdir()
    for suffix in ("CUL", "ECO"):
        shutil.copyfile(INPUTS / f"PNGRO048.{suffix}", genotypes / f"PNGRO048.{suffix}")
    shutil.copyfile(CASES / "detach" / "PNGRO048.SPE", genotypes / "PNGRO048.SPE")
    filex = folder / "GHWA0305" / "GHWA0305.PNX"
    inputs = Inputs(INPUTS / "crgro", genotypes, "PN")
    inputs.start_experiment(filex)
    reached = {}
    run = Land.run

    def recording(land, phase, result):
        reached.update(result=result, yrdoy=land.yrdoy, phase=phase)
        return run(land, phase, result)

    monkeypatch.setattr(Land, "run", recording)
    with pytest.raises(IndexError, match="on 2004001, with the stage R2 on 2003307"):
        inputs.run(Experiment.from_filex(filex), 1)
    assert (reached["yrdoy"], reached["phase"]) == (2004001, Phase.INTEGR)

    with zipfile.ZipFile(folder / "reports.zip") as archive, ExitStack() as stack:
        tables = read_reference(folder / "GHWA0305", zipfile.Path(archive) / "GHWA0305")[1]
        writers = open_reports(stack, tmp_path)
        assert "Summary" not in tables and len(tables) == 17
        compared = 0
        for table, expected in tables.items():
            assert (expected[-1]["YEAR"], expected[-1]["DOY"]) == ("2003", "365"), table
            simulated = getattr(reached["result"], DAILY[table])
            totals = compare_daily(writers, ("GHWA0305", 1, 1, table), expected, simulated)
            for kind in ("mismatches", "large", "missing_rows", "extra_rows", "unavailable"):
                assert not totals[kind], (table, kind, totals[kind])
            compared += totals["compared"]
    assert compared == 95_529


def test_phosphorus_reports_of_soybean_with_pests(tmp_path):
    """The P of a soybean crop that insects eat: every P report of the four treatments.

    UFGA7802.SBX (leaf and seed damage of corn earworm in treatments 3 and 4) with the
    phosphorus model on. The reports that every case compares are those of
    `test_option_agrees_with_dssat`; these are the daily plant and soil P, the three P
    balances and the summary of the soil P balance, which DSSAT writes for the first and
    the third run only.
    """
    folder = CASES / "pests_phosphorus"
    with zipfile.ZipFile(folder / "phosphorus.zip") as archive:
        archive.extractall(tmp_path)
    ref = tmp_path / "UFGA7802"
    filex = folder / "UFGA7802" / "UFGA7802.SBX"
    experiment = Experiment.from_filex(filex)
    inputs = Inputs(INPUTS / "soybean", INPUTS, "SB")
    inputs.start_experiment(filex)
    inputs.session = Session("A", outputs=default_outputs() | PHOSPHORUS_REPORTS)
    results = [inputs.run(experiment, treatment.n) for treatment in experiment.treatments]
    assert len(results) == 4
    compared = 0
    for name, attribute in (("PlantP.OUT", "plant_p"), ("SoilPi.OUT", "soil_p")):
        tables = read_out_text(ref / name)
        for n, (table, result) in enumerate(zip(tables, results, strict=True), 1):
            run, _, _, rows = table
            assert n == run and rows
            for expected, actual in zip(rows, getattr(result, attribute), strict=True):
                for key, text in expected.items():
                    if key not in actual:
                        # OpSoilPi leaves the labile P of the layers out of its last line
                        assert text in ("", None) and key.startswith("PLAB"), (name, n, key)
                        continue
                    compared += 1
                    assert difference(text, actual[key], key)[0] == "match", (name, n, key, text)
    assert compared == 11_030
    assert max(row["PST1A"] for result in results for row in result.plant_p) > 0.1
    for name in BALANCES:
        check_balance(ref, results, name)
    assert [len(result.p_balance_summary) for result in results] == [1, 0, 1, 0]
    check_session(ref, results, count=2)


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


@pytest.mark.parametrize("photo", ["L", "C", "R"])
def test_only_leaf_photosynthesis_writes_and_lists_etphot(photo):
    """CAOUT = Y requests carbon outputs, but only PHOTO = L calls OPETPHOT."""
    result = _soybean({"ETPhot.OUT", "OUTPUT.LST"}, methods={"photo": photo})
    assert "PlantC.OUT" in result.output_list
    assert bool(result.etphot) == ("ETPhot.OUT" in result.output_list) == (photo == "L")
