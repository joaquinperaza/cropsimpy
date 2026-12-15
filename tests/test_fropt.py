"""The frequency of the daily outputs (``FROPT`` > 1), against DSSAT-CSM v4.8.6.4.

DSSAT writes its daily files every ``FROPT`` days of the output switches, with the first day,
the last day, the planting day or the harvest day as each output routine decides, and some of
them print means over the days between two lines (`cropsimpy.core.outputs.OutputDays`). The
reference runs are earlier reference runs run again by DSSAT-CSM with another ``FROPT`` and
the daily files on (``VBOSE = Y``, which keeps the frequency, and ``CAOUT``, ``OPOUT`` and the
other switches on): see the section "The frequency of the daily outputs" of
``tests/data/README.md``. Every line of every daily file is compared: the same days (year, day
of the year and days after the start), in the same order, and every column at the precision
DSSAT printed. A seasonal run and a sequence are compared run by run, a sequence as the one
table of daily records that DSSAT writes for the runs of a replication.
"""

import gzip
import re
import tempfile
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import pytest
from conftest import DATA, INPUTS, differences

from cropsimpy.core.outputs import (
    EVERY_FROP,
    EVERY_FROP_AND_FIRST_DAY,
    EVERY_FROP_AND_LAST_DAY,
    EVERY_FROP_FIRST_AND_LAST_DAY,
    OutputSwitches,
)
from cropsimpy.core.session import Session, simulate_sequence
from cropsimpy.core.simulation import SimulationResult, simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.out import read_out_text
from cropsimpy.management.experiment import Experiment, SimulationOutputs
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.climate import Climate
from cropsimpy.weather.weather import Weather

# The daily files of DSSAT and the fields of the result that hold them
FILES = {
    "PlantGro.OUT": "daily",
    "PlantN.OUT": "plant_n",
    "PlantGr2.OUT": "plant_gr2",
    "PlantGrf.OUT": "plant_grf",
    "SoilWat.OUT": "soil_water",
    "ET.OUT": "et",
    "SoilTemp.OUT": "soil_temperature",
    "Weather.OUT": "weather",
    "SoilNi.OUT": "soil_n",
    "N2O.OUT": "n2o",
    "GHG.OUT": "ghg",
    "Mulch.OUT": "mulch",
    "MgmtOps.OUT": "management",
    "FloodW.OUT": "flood",
    "FloodN.OUT": "flood_n",
    "SoilWater.OUT": "soil_water_layers",
    "SoilOrg.OUT": "soil_organic",
}

# The columns of GHG.OUT that the methane of a flooded field drives: they leave DSSAT's from
# the day the steady-state model of methane parts from it (see "Flooded fields and methane" in
# the README).
METHANE = {"CO2GED", "CH4GED", "CO2EC", "CH4EC", "MCEQC", "TCEQC"}


def humus(*days: str) -> list[str]:
    """The days on which CO2END of GHG.OUT differs: the daily change of the carbon of the humus,
    in g/ha, which follows the last bit of a single-precision total (see the README)."""
    return [f"{day} CO2END" for day in days]


@dataclass
class Run:
    """A reference run: a treatment of the experiment file of a folder under tests/data."""

    folder: str
    treatment: int
    frop: int  # The frequency of the daily outputs that DSSAT used, days
    # Values that do not agree with DSSAT, by output file: "year-doy code". See the README.
    known: dict[str, list[str]] = field(default_factory=dict)
    # The first day on which the methane of a flooded field leaves DSSAT's
    methane_from: str | None = None

    @property
    def path(self) -> Path:
        return DATA / self.folder


# The water content of a layer rounded to the other side than in DSSAT: the denitrification
# and the NO of KSAS8101 treatment 3 on these days (as in its run with FROPT = 1, see the
# README).
KSAS8101_TRT3_N2O = [
    "1982-004 NOFLD",
    "1982-004 NOF7D",
    "1982-060 NOFLD",
    "1982-116 N2FLD",
    "1982-116 NOFLD",
    "1982-144 N2FLD",
]

RUNS = [
    # Wheat with the N balance, irrigated, every 5 days: the season ends on DAS 261, the
    # harvest day, which CSCER counts as its day 260 and writes; the other files write it at
    # the end of the season.
    Run("ksas8101_trt6_fropt5", 6, 5, known={"GHG.OUT": humus("1982-153", "1982-158")}),
    # Wheat, rainfed, every 7 days: the last day is written at the end of the season, and by
    # CSCER as its harvest day.
    Run("ksas8101_trt3_fropt7", 3, 7, known={"N2O.OUT": KSAS8101_TRT3_N2O}),
    # FROPT = 0: DSSAT writes every 10 days.
    Run(
        "ksas8101_trt3_fropt0",
        3,
        10,
        known={"N2O.OUT": ["1982-133 NOFLD"], "GHG.OUT": humus("1982-163")},
    ),
    # The season ended 110 days after planting by the management module: CER_Output is called
    # once more at the end of the season, and writes the last day again if it is one of its
    # days (every 5 days of its count: twice), or not (every 7 days).
    Run(
        "ksas8101_harvs_d_trt3_fropt5",
        3,
        5,
        known={"N2O.OUT": ["1982-118 N2FLD", "1982-133 NOFLD"]},
    ),
    Run("ksas8101_harvs_d_trt3_fropt7", 3, 7, known={"N2O.OUT": KSAS8101_TRT3_N2O}),
    # Barley: the oxidized layer and the loss of ammonia, every 4 days.
    Run(
        "iebr8201_trt3_fropt4",
        3,
        4,
        known={
            "GHG.OUT": [
                *humus(
                    "1982-309",
                    "1982-313",
                    "1982-353",
                    "1982-357",
                    "1983-064",
                    "1983-088",
                    "1983-096",
                ),
                "1983-096 CCEQC",  # The same carbon, times 3.67: DSSAT 138, cropsimpy 138.51
                *humus("1983-116", "1983-120", "1983-128"),
            ]
        },
    ),
    # Maize, irrigated: the stresses of PlantGro.OUT over the days since the last line; the
    # day of maturity (DAS 130) is not a multiple of 3.
    Run("ufga8201_trt4_fropt3", 4, 3, known={"N2O.OUT": ["1982-094 NDN9D"]}),
    # Maize, rainfed with little N: water and N stresses; every 10 days, maturity on DAS 130.
    Run("ufga8201_trt1_fropt10", 1, 10),
    # Maize harvested 105 days after planting, on the day of an irrigation of 25 mm (DAS 107):
    # no line of the crop on the last day, and OPWBAL counts its irrigation twice. Without a
    # water table, DTWT of SoilWat.OUT is the depth of the saturated zone at the bottom of the
    # profile, which the irrigations change: its mean over the days since the line before.
    Run("ufga8201_harvs_d_irrig_trt1_fropt5", 1, 5),
    # The water balance without the N balance; the season ends on a multiple of 3.
    Run("ksas8101_water_trt4_fropt3", 4, 3),
    # Potential production: PlantGro.OUT, PlantN.OUT, Weather.OUT, MgmtOps.OUT, SoilOrg.OUT.
    Run("ufga8201_potential_fropt5", 1, 5),
    # VBOSE = A sets the frequency to 1, whatever FROPT says.
    Run("ufga8201_potential_fropt5_a", 1, 1),
    # A flooded field: FloodW.OUT (at the end of the season too) and FloodN.OUT.
    Run(
        "ksas8101_flood_trt3_fropt3",
        3,
        3,
        methane_from="1981-309",
        known={"GHG.OUT": humus("1982-129", "1982-162", "1982-168")},
    ),
    # A fallow. The NO and N2O of its nitrification and denitrification differ on these days
    # in its run with FROPT = 1 too: the water content of a layer rounded to the other side.
    Run(
        "ebpl8501_fallow_g_trt4_fropt4",
        4,
        4,
        known={
            "N2O.OUT": [
                "1985-042 NOFLD",
                "1985-042 NOF9D",
                "1985-046 NOFLD",
                "1985-046 NOF9D",
                "1985-050 NOFLD",
                "1985-054 NOFLD",
                "1985-054 NOF9D",
                "1985-098 N2ODD",
                "1985-098 NOFLD",
                "1985-102 N2F8D",
                "1985-102 NOF9D",
                "1985-110 NOF5D",
                "1985-142 NDN9D",
                "1985-170 N2ODD",
            ],
            "GHG.OUT": humus(
                "1985-038",
                "1985-042",
                "1985-078",
                "1985-098",
                "1985-102",
                "1985-118",
                "1985-138",
                "1985-142",
                "1985-146",
            ),
        },
    ),
    # A water table at 90 cm with tile drains: the lateral flow and the drain flow.
    Run("iuaf9901_drains_wt90_trt4_fropt3", 4, 3),
]
BY_FOLDER = {run.folder: run for run in RUNS}

GENOTYPES = {"WH": "WHCER048", "BA": "BACER048", "MZ": "MZCER048"}


def genotype(name: str, ingeno: str) -> tuple[Cultivar, Ecotype, Species]:
    cultivar = Cultivar.from_cul(INPUTS / f"{name}.CUL", ingeno)
    return (
        cultivar,
        Ecotype.from_eco(INPUTS / f"{name}.ECO", cultivar.eco),
        Species.from_spe(INPUTS / f"{name}.SPE"),
    )


def arguments(run: Run) -> dict:
    """Return the arguments of ``simulate`` for a run."""
    filex = next(p for p in run.path.iterdir() if re.fullmatch(r"\w+\.(WHX|BAX|MZX)", p.name))
    experiment = Experiment.from_filex(filex)
    treatment = experiment.treatment(run.treatment)
    entry = experiment.cultivar(treatment.cu)
    field_ = experiment.field(treatment.fl)
    year = experiment.simulation_control(treatment.sm).general.sdate.year
    # A fallow takes any genotype: it is not used.
    name = GENOTYPES.get(entry.cr, "MZCER048")
    cultivar, ecotype, species = genotype(name, entry.ingeno if entry.cr in GENOTYPES else "IB0035")
    names = [f"{field_.wsta.strip()[:4]}{(year + k) % 100:02d}01.WTH" for k in range(2)]
    weather = [path for name in names if (path := INPUTS / name).exists()]
    for sol in ("SOIL.SOL", "IB.SOL", "MZ.SOL"):
        try:
            soil = Soil.from_sol(INPUTS / sol, field_.id_soil)
            break
        except KeyError:
            continue
    return {
        "experiment": experiment,
        "treatment": run.treatment,
        "weather": Weather.from_wth(*weather),
        "soil": soil,
        "cultivar": cultivar,
        "ecotype": ecotype,
        "species": species,
    }


@cache
def result(folder: str) -> SimulationResult:
    return simulate(**arguments(BY_FOLDER[folder]), outputs=list(FILES))


def tables(path: Path) -> list:
    """Read the tables of a compressed daily output file."""
    with tempfile.TemporaryDirectory() as folder:
        plain = Path(folder) / path.name[:-3]
        plain.write_bytes(gzip.decompress(path.read_bytes()))
        return read_out_text(plain)


def day_of(text: str) -> tuple[int, int]:
    year, _, doy = text.partition("-")
    return int(year), int(doy)


def days(rows) -> list[tuple[int, int, int]]:
    """The year, day of the year and days after the start of each line or record."""
    return [(int(row["YEAR"]), int(row["DOY"]), int(row["DAS"])) for row in rows]


def file_differences(
    name: str, groups: list[list[SimulationResult]], folder: Path, methane_from: str | None = None
) -> list[str]:
    """Compare a daily file of DSSAT, line by line, with the records of the results.

    ``groups`` holds the results that each table of the file corresponds to: one run, or the
    runs of a replication of a sequence, whose records follow one another in one table. The
    lines must be the same days in the same order; the values that do not agree are returned
    as "year-doy code".
    """
    read = tables(folder / f"{name}.gz")
    attribute = FILES[name]
    groups = [group for group in groups if any(getattr(r, attribute) for r in group)]
    if len(read) != len(groups):
        # MgmtOps.OUT has a table for each run of a sequence.
        groups = [[r] for group in groups for r in group if getattr(r, attribute)]
    assert len(read) == len(groups)
    found = []
    for (_, _, codes, expected), group in zip(read, groups, strict=True):
        simulated = [record for r in group for record in getattr(r, attribute)]
        assert days(simulated) == days(expected), name
        assert [code for code in codes if code not in simulated[0]] == []
        for line in differences(expected, simulated, codes):
            key = line.partition(":")[0]
            day, code = key.split()
            if methane_from and code in METHANE and day_of(day) >= day_of(methane_from):
                continue
            found.append(key)
    return found


def files_of(runs):
    return [
        pytest.param(run, name, id=f"{run.folder}-{name}")
        for run in runs
        for name in FILES
        if (run.path / f"{name}.gz").exists()
    ]


@pytest.mark.parametrize(("run", "name"), files_of(RUNS))
def test_every_line_of_the_daily_files_matches_dssat(run, name):
    simulated = result(run.folder)
    ((_, _, codes, _),) = tables(run.path / f"{name}.gz")
    # The columns that the options turn on in DSSAT, and no others, in its order
    assert list(getattr(simulated, FILES[name])[0]) == codes
    found = file_differences(name, [[simulated]], run.path, run.methane_from)
    assert found == run.known.get(name, []), found[:20]


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
def test_the_frequency_is_that_of_dssat(run):
    # FROPT, with the rules of IPSIM: 0 is 10, VBOSE = A or D is 1.
    experiment = arguments(run)["experiment"]
    controls = experiment.simulation_control(experiment.treatment(run.treatment).sm)
    assert OutputSwitches.from_controls(controls.outputs).frop == run.frop
    # Weather.OUT has the first day and the days after the start that are multiples of the
    # frequency.
    lines = tables(run.path / "Weather.OUT.gz")[0][3]
    expected = [1, run.frop, 2 * run.frop] if run.frop > 1 else [1, 2, 3]
    assert [int(row["DAS"]) for row in lines[:3]] == expected


def test_the_rules_of_the_days_of_the_daily_files():
    # Every 5 days; the first day, and the last day at the end of the season if the daily
    # call left it out.
    assert [das for das in range(1, 12) if EVERY_FROP.output(das, 5)] == [5, 10]
    assert [das for das in range(1, 12) if EVERY_FROP_AND_FIRST_DAY.output(das, 5)] == [1, 5, 10]
    assert not EVERY_FROP.season_end(7, 5)
    assert not EVERY_FROP_AND_FIRST_DAY.season_end(1, 5)
    assert EVERY_FROP_AND_LAST_DAY.season_end(7, 5)
    assert not EVERY_FROP_AND_LAST_DAY.season_end(10, 5)
    assert not EVERY_FROP_AND_LAST_DAY.season_end(1, 1)
    assert EVERY_FROP_FIRST_AND_LAST_DAY.season_end(7, 5)
    assert not EVERY_FROP_FIRST_AND_LAST_DAY.season_end(10, 5)
    # A season that ends on its first day: written again at its end, whatever the frequency.
    assert EVERY_FROP_FIRST_AND_LAST_DAY.season_end(1, 1)
    assert EVERY_FROP_FIRST_AND_LAST_DAY.season_end(1, 5)


@pytest.mark.parametrize(
    ("fropt", "vbose", "frop"),
    [
        (5, "Y", 5),
        (5, "N", 5),
        (5, "0", 5),
        (5, "A", 1),
        (5, "D", 1),
        (0, "Y", 10),
        (None, "Y", 10),
    ],
)
def test_the_output_switches_give_the_frequency_of_ipsim(fropt, vbose, frop):
    outputs = SimulationOutputs(fropt=fropt, vbose=vbose)
    assert OutputSwitches.from_controls(outputs).frop == frop


def test_without_the_line_of_outputs_the_frequency_is_3():
    # IPSIM, without simulation controls: the defaults of its first block.
    assert OutputSwitches.from_controls(None).frop == 3


def test_a_plain_run_writes_every_day():
    # With FROPT = 1 nothing is averaged: the records are those of every day.
    run = Run("ksas8101_trt6_fropt5", 6, 5)
    values = arguments(run)
    values["experiment"].simulation_control(1).outputs.fropt = 1
    simulated = simulate(**values)
    assert [row["DAS"] for row in simulated.weather] == list(range(1, 262))
    assert len(simulated.et) == len(simulated.soil_temperature) == 261
    assert len(simulated.soil_water) == 262  # With the initial conditions


def test_et_is_produced_with_its_means_only_when_asked_for():
    # ET.OUT prints means over the days between two lines; their sums are kept only when the
    # file is asked for.
    values = arguments(BY_FOLDER["ksas8101_trt6_fropt5"])
    assert simulate(**values, outputs=["Summary.OUT"]).et == []
    assert len(simulate(**values, outputs=["ET.OUT"]).et) == 54


# ----------------------------------------------------------------------------------------------
# A seasonal run and a sequence


@cache
def seasons() -> list[SimulationResult]:
    """UFGA8201.MZX over three seasons of measured weather, treatment 1, in mode N."""
    path = DATA / "ufga8201_seasons_n3_fropt3"
    experiment = Experiment.from_filex(path / "UFGA8201.MZX")
    files = [INPUTS / "UFGA8201.WTH"]
    files += [DATA / "ufga8201_seasons_n6" / f"UFGA{year}01.WTH" for year in (83, 84)]
    cultivar, ecotype, species = genotype("MZCER048", "IB0035")
    return Session("N", outputs=list(FILES)).run(
        experiment,
        1,
        weather=Weather.from_wth(*files),
        soil=Soil.from_sol(INPUTS / "MZ.SOL", "IBMZ910014"),
        cultivar=cultivar,
        ecotype=ecotype,
        species=species,
    )


@cache
def sequence() -> list[SimulationResult]:
    """EBAF1101.SQX for three years, one replication: maize and a fallow of ten years."""
    path = DATA / "ebaf1101_sequence_fropt5"
    return simulate_sequence(
        Experiment.from_filex(path / "EBAF1101.SQX"),
        1,
        climate=Climate.from_cli(INPUTS / "EBAF.CLI"),
        soil=Soil.from_sol(DATA / "ebaf1101_sequence" / "SOIL.SOL", "IBMZ910032"),
        genotypes={"MZ": genotype("MZCER048", "IB0058")},
        outputs=list(FILES),
    )


SEASONS = DATA / "ufga8201_seasons_n3_fropt3"
SEQUENCE = DATA / "ebaf1101_sequence_fropt5"
# Values of the seasonal run and of the sequence that do not agree with DSSAT, by file: those
# of the run with FROPT = 1 (see "Seasonal runs, sequences and sessions" in the README), and the
# daily change of the carbon of the humus.
SEASONS_KNOWN: dict[str, list[str]] = {
    "N2O.OUT": ["1984-175 N2FLD"],
    "GHG.OUT": humus(
        "1984-097", "1984-100", "1984-103", "1984-112", "1984-118", "1984-127", "1984-133",
        "1984-136", "1984-160", "1984-166", "1984-172", "1984-181",
    ),
}  # fmt: skip
SEQUENCE_KNOWN: dict[str, list[str]] = {}


@pytest.mark.parametrize("name", [n for n in FILES if (SEASONS / f"{n}.gz").exists()])
def test_every_line_of_the_seasons_matches_dssat(name):
    # Each season is a run of its own, whose days after the start count from its start.
    results = seasons()
    assert [result.multi for result in results] == [1, 2, 3]
    found = file_differences(name, [[result] for result in results], SEASONS)
    assert found == SEASONS_KNOWN.get(name, []), found[:20]


@pytest.mark.parametrize("name", [n for n in FILES if (SEQUENCE / f"{n}.gz").exists()])
def test_every_line_of_the_sequence_matches_dssat(name):
    # The runs of a replication are one table, and each counts its days from its own start.
    # The simulation controls of the fallow ask for FROPT = 2, but DSSAT reads the output
    # switches in the first run only: every run writes every 5 days.
    results = sequence()
    assert [result.rotnum for result in results] == [1, 2]
    found = file_differences(name, [results], SEQUENCE)
    assert found == SEQUENCE_KNOWN.get(name, []), found[:20]


@cache
def wheat_seasons() -> list[SimulationResult]:
    """RORO7401.WHX over three seasons of WGEN weather, treatment 1, in mode N."""
    path = DATA / "roro7401_seasons_w_fropt5"
    experiment = Experiment.from_filex(path / "RORO7401.WHX")
    cultivar, ecotype, species = genotype("WHCER048", experiment.cultivar(1).ingeno)
    return Session("N", outputs=list(FILES)).run(
        experiment,
        1,
        climate=Climate.from_cli(INPUTS / "RORO.CLI"),
        soil=Soil.from_sol(INPUTS / "SOIL.SOL", experiment.field(1).id_soil),
        cultivar=cultivar,
        ecotype=ecotype,
        species=species,
    )


WHEAT_SEASONS = DATA / "roro7401_seasons_w_fropt5"


@pytest.mark.parametrize("name", [n for n in FILES if (WHEAT_SEASONS / f"{n}.gz").exists()])
def test_every_line_of_the_wheat_seasons_matches_dssat(name):
    # CSCER writes every FROPT days of its own count of days, which in the seasons after the
    # first goes on from the start of the first (370 on the sowing day of the second season);
    # Weather.OUT every FROPT days of the season.
    results = wheat_seasons()
    found = file_differences(name, [[result] for result in results], WHEAT_SEASONS)
    # The second season takes up nitrate from a layer at the threshold of uptake on day 189 of
    # 1976, as in its run with FROPT = 1 (see the README): the chaff and the N of the crop at
    # its harvest.
    known = {"PlantGro.OUT": ["1976-210 CHWAD"], "PlantN.OUT": ["1976-210 TNAD"]}
    assert found == known.get(name, []), found[:20]
    if name == "PlantGro.OUT":
        assert [result.daily[1]["DAS"] for result in results] == [10, 375, 740]
