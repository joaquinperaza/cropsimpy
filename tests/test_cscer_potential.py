"""CERES wheat and barley without water or nitrogen limitation, against DSSAT-CSM v4.8.6.4.

Each case is a treatment of an experiment distributed with DSSAT, run by DSSAT-CSM with the
simulation options WATER and NITRO set to N. See ``tests/data/README.md``.
"""

from dataclasses import dataclass

import pytest
from conftest import DATA, INPUTS, differences, printed_tolerance

from cropsimpy.core.simulation import SimulationResult, simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.out import read_out_text
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.weather import Weather


@dataclass
class Case:
    folder: str  # Reference run, under tests/data
    experiment: str  # FileX in that folder
    treatment: int
    weather: tuple[str, ...]
    soil_file: str
    genotype: str  # Name of the .CUL, .ECO and .SPE files
    days: int  # Days from planting to harvest, both included
    summary: dict[str, str]  # Values of Summary.OUT, as DSSAT printed them


CASES = [
    Case(
        folder="ksas8101_potential",
        experiment="KSAS8101.WHX",
        treatment=1,
        weather=("KSAS8101.WTH", "KSAS8201.WTH"),
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=251,
        summary={
            "PDAT": "1981289",
            "EDAT": "1981294",
            "ADAT": "1982141",
            "MDAT": "1982174",
            "HDAT": "1982174",
            "CWAM": "11908",
            "HWAM": "4989",
            "HWAH": "4989",
            "BWAH": "0",
            "PWAM": "5521",
            "HWUM": "0.0226",
            "H#AM": "22074",
            "H#UM": "18.6",
            "HIAM": "0.419",
            "LAIX": "2.8",
        },
    ),
    Case(
        # On day 185 of 1975 the tiller number is exactly 5 in DSSAT's single precision.
        folder="swsw7501_potential_trt1",
        experiment="SWSW7501.WHX",
        treatment=1,
        weather=("SWSW7501.WTH",),
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=89,
        summary={"CWAM": "11942", "HWAM": "5617"},
    ),
    Case(
        folder="iebr8201_potential_trt1",
        experiment="IEBR8201.BAX",
        treatment=1,
        weather=("IEBR8201.WTH", "IEBR8301.WTH"),
        soil_file="IB.SOL",
        genotype="BACER048",
        days=178,
        summary={"CWAM": "11204", "HWAM": "4767"},
    ),
    Case(
        folder="iebr8201_potential_trt2",
        experiment="IEBR8201.BAX",
        treatment=2,
        weather=("IEBR8201.WTH", "IEBR8301.WTH"),
        soil_file="IB.SOL",
        genotype="BACER048",
        days=180,
        summary={"CWAM": "11612", "HWAM": "3938"},
    ),
    Case(
        folder="mtbo7701_potential_trt1",
        experiment="MTBO7701.BAX",
        treatment=1,
        weather=("MTBO7701.WTH",),
        soil_file="IB.SOL",
        genotype="BACER048",
        days=121,
        summary={"CWAM": "14387", "HWAM": "4909"},
    ),
]


def run(case: Case) -> SimulationResult:
    experiment = Experiment.from_filex(DATA / case.folder / case.experiment)
    treatment = experiment.treatment(case.treatment)
    entry = experiment.cultivar(treatment.cu)
    field = experiment.field(treatment.fl)
    cultivar = Cultivar.from_cul(INPUTS / f"{case.genotype}.CUL", entry.ingeno)
    return simulate(
        experiment,
        case.treatment,
        weather=Weather.from_wth(*(INPUTS / name for name in case.weather)),
        soil=Soil.from_sol(INPUTS / case.soil_file, field.id_soil),
        cultivar=cultivar,
        ecotype=Ecotype.from_eco(INPUTS / f"{case.genotype}.ECO", cultivar.eco),
        species=Species.from_spe(INPUTS / f"{case.genotype}.SPE"),
    )


@pytest.fixture(scope="module", params=CASES, ids=lambda case: case.folder)
def case_and_result(request) -> tuple[Case, SimulationResult]:
    return request.param, run(request.param)


def test_daily_growth_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    ((_, _, columns, expected),) = read_out_text(DATA / case.folder / "PlantGro.OUT")
    assert len(result.daily) == len(expected) == case.days

    compared = [code for code in columns if code in result.daily[0]]
    assert len(compared) == 49  # Every column of PlantGro.OUT

    found = differences(expected, result.daily, compared)
    assert not found, f"{len(found)} differences:\n" + "\n".join(found[:20])


def test_season_results_match_dssat_summary(case_and_result):
    case, result = case_and_result
    for code, printed in case.summary.items():
        assert result.summary[code] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), code
