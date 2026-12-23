"""Cabbage planted automatically: its planting stage and its phase before it.

CROPGRO keeps the planting date as a stage (``STGDOY(15)``): ``RSTAGES`` sets it when the
season starts and on the planting day. With an automatic planting the date is -9999999 until
the crop is planted (``AUTPLT``), and ``LAND`` calls CROPGRO for its outputs every day, also
before the planting. ``OPHARV`` gives ``OPSTRESS`` the phases of each day, and that of cabbage
is every day after the planting stage: the days before the planting are days of that phase,
which has no name in ``OVERVIEW.OUT``, and the planting day is not. No other crop has a phase
before its planting.

No cabbage experiment of DSSAT is planted automatically. The case is ``IBMC9601`` (a
transplanted crop) with ``PLANT`` = A and a window of 45 days from the start of the
simulation, run with ``dscsm048 A IBMC9601.CBX`` (DSSAT-CSM v4.8.6.4,
``tests/data/README.md``): planted six days after the start, with 99 days in the phase without
a name (six before the planting and 93 after it) and 94 from planting to harvest.
"""

import re
from functools import cache
from zipfile import Path as ZipPath
from zipfile import ZipFile

from conftest import DATA, INPUTS, as_written
from reference.validate_soybean import difference, read_reference

from cropsimpy.core.session import Session
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

FOLDER = DATA / "cabbage_automatic_planting"
OUTPUTS = ["Summary.OUT", "PlantGro.OUT", "Evaluate.OUT", "OVERVIEW.OUT"]


@cache
def simulation():
    experiment = Experiment.from_filex(FOLDER / "IBMC9601.CBX")
    level = experiment.treatment(1)
    cultivar = Cultivar.from_cul(INPUTS / "CBGRO048.CUL", experiment.cultivar(level.cu).ingeno)
    session = Session("A", outputs=OUTPUTS)
    (result,) = session.run(
        experiment=experiment,
        treatment=1,
        weather=Weather.from_wth(FOLDER / "IBMC9601.WTH", FOLDER / "IBMC9701.WTH"),
        soil=Soil.from_sol(FOLDER / "SOIL.SOL", experiment.field(level.fl).id_soil),
        cultivar=cultivar,
        ecotype=Ecotype.from_eco(INPUTS / "CBGRO048.ECO", cultivar.eco),
        species=Species.from_spe(INPUTS / "CBGRO048.SPE"),
    )
    with ZipFile(FOLDER / "reports.zip") as archive:
        reports = ZipPath(archive)
        reference = read_reference(FOLDER, reports)[1]
        overview = (reports / "OVERVIEW.OUT").read_bytes().decode("latin-1")
    return result, session.land, reference, overview


def lines(text: str) -> list[str]:
    """The lines of ``OVERVIEW.OUT`` without the time of the run and the trailing blanks."""
    return [re.sub(r"(?<=-HEAD)  [A-Z]{3} .*", "", line.rstrip()) for line in text.splitlines()]


def test_every_value_is_the_one_of_dssat():
    result, _, reference, _ = simulation()
    daily = reference["PlantGro"]
    assert len(result.daily) == len(daily) == 48  # A line every two days
    rows = [("Summary", reference["Summary"], result.summary)]
    rows += [("PlantGro", line, row) for line, row in zip(daily, result.daily, strict=True)]
    compared = 0
    for report, line, row in rows:
        for code, text in line.items():
            where = (report, line.get("YEAR"), line.get("DOY"), code, text, row.get(code))
            assert difference(text, row.get(code), code)[0] == "match", where
            assert as_written(text, row.get(code)), where
            compared += 1
    assert compared > 2_000


def test_the_planting_stage_is_the_day_of_the_automatic_planting():
    result, land, reference, _ = simulation()
    assert (reference["Summary"]["SDAT"], reference["Summary"]["PDAT"]) == ("1996344", "1996350")
    assert (result.summary["SDAT"], result.summary["PDAT"]) == (1996344, 1996350)
    assert land.plant.crgro.state.stgdoy[15] == 1996350
    assert land.plant.crgro.phenology.stages.plme == "T"  # Transplanted on that day


def test_the_days_before_the_planting_are_of_the_phase_of_cabbage():
    result, _, _, overview = simulation()
    assert lines(result.overview) == lines(overview)
    phases = [x for x in lines(overview) if x.startswith((" ....", " Planting to H"))]
    assert [(x[1:24], int(x[24:29])) for x in phases] == [
        ("." * 23, 99),
        ("Planting to Harvest ...", 94),
    ]
