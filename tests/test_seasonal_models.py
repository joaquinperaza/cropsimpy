"""Seasonal runs (mode N) of NWheat, CERES-IXIM and CROPSIM, against DSSAT-CSM v4.8.6.4.

DSSAT-CSM ran one treatment of a distributed experiment for several seasons with each model
(``dscsm048 <MODEL> N BATCH.v48``, with the option ``NYERS`` of the experiment file), and
``data/seasonal_models.zip`` keeps the experiment file that was run, ``Summary.OUT``,
``PlantGro.OUT`` and ``PlantN.OUT`` of each run:

``nwheat``, ``cscrp-wheat``
    Treatment 1 of ``RORO7401.WHX`` for three seasons of generated weather (``WTHER = S``,
    the climate of Rothamsted). The generated weather must have the bits of DSSAT-CSM: with
    the functions of Python rounded to single precision 20 of its 814 days had other bits,
    and NWheat printed a stem weight of 647 kg/ha where DSSAT-CSM prints 648 (day 89 of
    1975).

``ixim``
    Treatment 1 of ``Seasonal/UFGA8201.SNX`` for three seasons of WGEN, with the corrected
    ecotype file.

``cscrp-barley``
    Treatment 1 of ``IEBR8201.BAX`` for two seasons of its weather files, which end on day
    274 of 1983: the second season has no weather on its first day and ends there. CROPSIM
    writes the end of a season that it does not harvest only if it has not written one in
    the run (``SEASENDOUT``, which is set to ``N`` in CRP_RunInit and nowhere else): the
    second season has no line in ``Evaluate.OUT`` and ``Plantsum.OUT``, and the crop fields
    of its line of ``Summary.OUT`` are -99.

Every field of the summary from ``SDAT`` on must be written as DSSAT-CSM wrote it, and every
day and column of the two daily files must agree at the precision it printed. See the section
"Seasonal runs of the new crop models" of ``tests/data/README.md``.
"""

from dataclasses import dataclass
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, as_written, differences

from cropsimpy.core.session import Session
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.out import read_out_text, read_summary_text
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Climate, Weather

DAILY = {"PlantGro.OUT": "daily", "PlantN.OUT": "plant_n"}


@dataclass(frozen=True)
class Case:
    """A seasonal run of treatment 1 of an experiment file with a model."""

    filex: str
    model: str
    genotype: str  # the name of its genotype files
    soil: str
    seasons: int
    values: int  # compared, at least
    climate: str | None = None
    weather: tuple[str, ...] = ()
    ecotype: str | None = None  # another ecotype file, under tests/data/inputs


CASES = {
    "nwheat": Case("RORO7401.WHX", "WHAPS048", "WHAPS048", "SOIL.SOL", 3, 50000, "RORO.CLI"),
    "cscrp-wheat": Case("RORO7401.WHX", "CSCRP048", "WHCRP048", "SOIL.SOL", 3, 40000, "RORO.CLI"),
    "ixim": Case(
        "UFGA8201.SNX", "MZIXM048", "MZIXM048", "MZ.SOL", 3, 20000, "UFGA.CLI",
        ecotype="mzixm_corrected/MZIXM048.ECO",
    ),
    "cscrp-barley": Case(
        "IEBR8201.BAX", "CSCRP048", "BACRP048", "IB.SOL", 2, 8000,
        weather=("IEBR8201.WTH", "IEBR8301.WTH"),
    ),
}  # fmt: skip


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    folder = tmp_path_factory.mktemp("seasonal_models")
    with ZipFile(DATA / "seasonal_models.zip") as archive:
        archive.extractall(folder)
    return folder


def seasons(folder, case: Case):
    """Run the seasons of the experiment file of the folder, in one session."""
    experiment = Experiment.from_filex(folder / case.filex)
    level = experiment.treatment(1)
    cultivar = Cultivar.from_cul(
        INPUTS / f"{case.genotype}.CUL", experiment.cultivar(level.cu).ingeno
    )
    ecotype = INPUTS / (case.ecotype or f"{case.genotype}.ECO")
    return Session("N", outputs=[*DAILY, "Evaluate.OUT", "Plantsum.OUT"]).run(
        experiment,
        1,
        weather=Weather.from_wth(*(INPUTS / name for name in case.weather))
        if case.weather
        else None,
        climate=Climate.from_cli(INPUTS / case.climate) if case.climate else None,
        soil=Soil.from_sol(INPUTS / case.soil, experiment.field(level.fl).id_soil),
        cultivar=cultivar,
        ecotype=Ecotype.from_eco(ecotype, cultivar.eco),
        species=Species.from_spe(INPUTS / f"{case.genotype}.SPE"),
        model=case.model,
    )


def summary_differences(result, row: dict[str, str]) -> list[str]:
    fields = list(row)
    fields = fields[fields.index("SDAT") :]
    assert len(fields) == 83
    found = []
    for code in fields:
        value = result.summary[code]
        same = (
            value.strip() == row[code] if isinstance(value, str) else as_written(row[code], value)
        )
        if not same:
            found.append(f"{code}: DSSAT {row[code]}, cropsimpy {value}")
    return found


@pytest.mark.parametrize("name", CASES)
def test_every_season_matches_dssat(reference, name):
    case = CASES[name]
    folder = reference / name
    results = seasons(folder, case)
    rows = read_summary_text(folder / "Summary.OUT")
    assert len(results) == len(rows) == case.seasons
    compared = 0
    for season, (result, row) in enumerate(zip(results, rows, strict=True), start=1):
        found = summary_differences(result, row)
        assert found == [], f"season {season}: {found[:8]}"
        compared += 83
    for file, attribute in DAILY.items():
        reports = {
            run: (codes, expected) for run, _, codes, expected in read_out_text(folder / file)
        }
        for season, result in enumerate(results, start=1):
            # A season without a crop has no section in the daily files
            codes, expected = reports.get(season, ([], []))
            simulated = getattr(result, attribute)
            assert len(simulated) == len(expected), (file, season)
            found = differences(expected, simulated, codes)
            assert found == [], f"{file}, season {season}: {len(found)} differences: {found[:5]}"
            compared += len(expected) * len(codes)
    assert compared > case.values


def test_nwheat_follows_the_bits_of_the_generated_weather(reference):
    # The stem weight of day 89 of 1975, 647.5 kg/ha to within the last bits of the weather
    tables = read_out_text(reference / "nwheat" / "PlantGro.OUT")
    (day,) = (row for row in tables[0][3] if (row["YEAR"], row["DOY"]) == ("1975", "089"))
    assert (day["VWAD"], day["CWAD"]) == ("648", "648")
    (result, *_) = seasons(reference / "nwheat", CASES["nwheat"])
    (mine,) = (row for row in result.daily if (row["YEAR"], row["DOY"]) == (1975, 89))
    assert round(mine["VWAD"]) == round(mine["CWAD"]) == 648


def test_cropsim_writes_nothing_for_a_season_that_ends_before_its_harvest(reference):
    folder = reference / "cscrp-barley"
    first, second = read_summary_text(folder / "Summary.OUT")
    assert (first["HWAM"], first["DWAP"], first["BWAH"]) == ("1788", "64", "0")
    # The planting date of the experiment moved by a year, and the day the weather ended
    assert (second["PDAT"], second["HDAT"]) == ("1983319", "1983298")
    crop = ("EDAT", "ADAT", "MDAT", "DWAP", "CWAM", "HWAM", "HWAH", "BWAH", "H#AM", "GNAM")
    assert {second[code] for code in crop} == {"-99"}
    # One line in each file of the model: that of the first season
    assert [run for run, *_ in read_out_text(folder / "PlantGro.OUT")] == [1]
    (table,) = read_out_text(folder / "Evaluate.OUT")
    assert len(table[3]) == 1
    plants = (folder / "Plantsum.OUT").read_text(encoding="latin1").splitlines()
    assert sum(line[:6].strip().isdigit() for line in plants) == 1

    harvested, ended = seasons(folder, CASES["cscrp-barley"])
    assert harvested.evaluate and harvested.plant_sum
    assert not ended.evaluate and not ended.plant_sum
    assert ended.daily == [] and ended.plant_n == []
    assert {ended.summary[code] for code in crop} == {-99}
