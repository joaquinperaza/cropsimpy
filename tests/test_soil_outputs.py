"""The reports of the soil modules and their messages, against DSSAT-CSM v4.8.6.4.

The balances of the soil water (``SoilWatBal.OUT``, ``SWBalSum.OUT``), of the inorganic and
organic nitrogen (``SoilNiBal.OUT``, ``SoilNoBal.OUT``) and of the carbon of the soil
(``SoilCBal.OUT``, ``SoilCBalSum.OUT``), the daily water limits of the layers
(``SoilWater.OUT``), the soil organic matter (``SoilOrg.OUT``) and the soil properties that
tillage and the organic matter change (``SoilDyn.OUT``), with the warnings and notes of the
soil modules and of the soil part of the input module in ``WARNING.OUT`` and ``INFO.OUT``.

The reference runs are existing reference runs of other sections run again by DSSAT-CSM with
more output switches on (``VBOSE = D``, ``CAOUT = Y``; one with ``VBOSE = A`` and one with
``VBOSE = Y`` and ``FROPT = 3``): see the section "The reports of the soil modules" of
``tests/data/README.md``. Every day and every column of the daily tables, every line of the
seasonal reports and every value of the summaries is compared at the precision DSSAT printed,
including the residuals of the single-precision balance calculations.
"""

import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import pytest
from conftest import DATA, INPUTS, printed_tolerance

from cropsimpy.core.outputs import OUTPUT_FILES, dssat_outputs
from cropsimpy.core.simulation import Land, simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.out import read_balance_report, read_messages, read_out_text
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.weather import Weather

# The files of this test and the fields of the result that hold them
REPORTS = {
    "SoilWatBal.OUT": "soil_water_balance",
    "SoilNiBal.OUT": "inorganic_n_balance",
    "SoilNoBal.OUT": "organic_n_balance",
    "SoilCBal.OUT": "carbon_balance",
}
SUMMARIES = {"SWBalSum.OUT": "water_balance_summary", "SoilCBalSum.OUT": "carbon_balance_summary"}
DAILY = {
    "SoilWater.OUT": "soil_water_layers",
    "SoilOrg.OUT": "soil_organic",
    "SoilDyn.OUT": "soil_dynamics",
}
FILES = {**REPORTS, **SUMMARIES, **DAILY}

# The routines whose messages this test compares
ROUTINES = {"IPSOIL", "IPSLIN", "SOILDYN", "RETC", "SETPM", "SOLORG", "NCHECK", "CCHECK"}


@dataclass
class Run:
    """A reference run: a treatment of the experiment file of a folder under tests/data."""

    folder: str
    treatment: int

    @property
    def path(self) -> Path:
        return DATA / self.folder


RUNS = [
    # Wheat with the N balance, every report and the daily tables (VBOSE = D).
    Run("ksas8101_trt3_soilout", 3),
    # A soil that gains organic matter: SOILDYN changes the thickness, the bulk density and
    # the water limits of its layers.
    Run("ksas8101_lowoc_trt6_soilout", 6),
    # Without the N balance, with a mulch: the water of the mulch, and the values of the
    # methane module that SOILCBAL sees when it is not simulated.
    Run("ksas8101_water_mulch_trt4_soilout", 4),
    # Barley: urea broadcast, the oxidized layer and the loss of ammonia.
    Run("iebr8201_trt3_soilout", 3),
    # Maize, irrigated, with the N balance.
    Run("ufga8201_trt4_soilout", 4),
    # Maize in potential production: only the carbon reports and SoilOrg.OUT.
    Run("ufga8201_potential_soilout", 1),
    # A flooded field: the flood water, its N and its algae, the methane.
    Run(
        "ksas8101_flood_trt3_soilout",
        3,
    ),
    # A fallow.
    Run("ebpl8501_fallow_g_trt4_soilout", 4),
    # Maize after 5590 kg/ha of mucuna applied as residue.
    Run("ebpl8501_trt2_soilout", 2),
    # Tillage: the days SOILDYN prints because a layer settles.
    Run("iuaf9901_till_trt4_soilout", 4),
    # Tile drains above a water table: lateral flow, drain flow and the N lost to the drains.
    Run("iuaf9901_drains_wt90_trt4_soilout", 4),
    # VBOSE = Y and FROPT = 3: the seasonal reports without the daily tables, the daily files
    # every third day, and the final date of the carbon report (the initial date).
    Run("ksas8101_trt6_soilout_y", 6),
    # VBOSE = A: the daily tables but that of the carbon balance, which needs VBOSE = D.
    Run("ufga8201_trt1_soilout_a", 1),
]
BY_FOLDER = {run.folder: run for run in RUNS}

GENOTYPES = {"WH": "WHCER048", "BA": "BACER048", "MZ": "MZCER048"}


def first_of(folder: Path, name: str) -> Path:
    """Return the file of a run folder, or of tests/data/inputs if the folder lacks it."""
    return folder / name if (folder / name).exists() else INPUTS / name


def arguments(run: Run) -> dict:
    """Return the arguments of ``simulate`` for a run."""
    filex = next(p for p in run.path.iterdir() if re.fullmatch(r"\w+\.(WHX|BAX|MZX)", p.name))
    experiment = Experiment.from_filex(filex)
    treatment = experiment.treatment(run.treatment)
    entry = experiment.cultivar(treatment.cu)
    field_ = experiment.field(treatment.fl)
    year = experiment.simulation_control(treatment.sm).general.sdate.year
    # A fallow takes any genotype: it is not used.
    genotype = GENOTYPES.get(entry.cr, "MZCER048")
    ingeno = entry.ingeno if entry.cr in GENOTYPES else "IB0035"
    cultivar = Cultivar.from_cul(INPUTS / f"{genotype}.CUL", ingeno)
    names = [f"{field_.wsta.strip()[:4]}{(year + k) % 100:02d}01.WTH" for k in range(2)]
    weather = [path for name in names if (path := first_of(run.path, name)).exists()]
    for sol in ("SOIL.SOL", "IB.SOL", "MZ.SOL"):
        try:
            soil = Soil.from_sol(first_of(run.path, sol), field_.id_soil)
            break
        except KeyError:
            continue
    return {
        "experiment": experiment,
        "treatment": run.treatment,
        "weather": Weather.from_wth(*weather),
        "soil": soil,
        "cultivar": cultivar,
        "ecotype": Ecotype.from_eco(INPUTS / f"{genotype}.ECO", cultivar.eco),
        "species": Species.from_spe(INPUTS / f"{genotype}.SPE"),
    }


@cache
def result(folder: str):
    return simulate(**arguments(BY_FOLDER[folder]), outputs=[*FILES, "WARNING.OUT"])


def number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def row_differences(expected, simulated, codes) -> list[str]:
    """Compare rows of a table including balance residuals at the printed precision."""
    found = []
    assert len(simulated) == len(expected)
    for reference, row in zip(expected, simulated, strict=True):
        day = f"{reference.get('YEAR', '')}-{reference.get('DOY', '')}"
        for code in codes:
            printed = reference[code]
            value = number(printed)
            if value is None:
                continue  # "******": too wide for its column
            tolerance = printed_tolerance(printed)
            if abs(value - row[code]) > tolerance:
                found.append(f"{day} {code}")
    return found


def files_of(kind: dict[str, str]):
    return [
        pytest.param(run, name, id=f"{run.folder}-{name}")
        for run in RUNS
        for name in kind
        if (run.path / name).exists()
    ]


@pytest.mark.parametrize(("run", "name"), files_of(DAILY))
def test_every_day_and_column_of_the_daily_files_matches_dssat(run, name):
    ((_, _, codes, expected),) = read_out_text(run.path / name)
    simulated = getattr(result(run.folder), DAILY[name])
    # The columns that the options turn on in DSSAT, and no others, in its order.
    assert list(simulated[0]) == codes
    found = row_differences(expected, simulated, codes[3:])
    assert found == []


@pytest.mark.parametrize(("run", "name"), files_of(REPORTS))
def test_the_balance_reports_match_dssat(run, name):
    (expected,) = read_balance_report(run.path / name)
    report = getattr(result(run.folder), REPORTS[name])
    # The daily table: DSSAT writes it with VBOSE = A or D (D for the carbon balance).
    assert len(report["daily"]) == len(expected.rows)
    found = []
    if expected.rows:
        assert [code for code in expected.columns if code not in report["daily"][0]] == []
        found = row_differences(expected.rows, report["daily"], expected.columns[3:])
    assert found == []

    # The seasonal report: the same lines, the same text and layout, the same numbers.
    lines = report["season"].splitlines()
    assert len(lines) == len(expected.season)
    for printed, line in zip(expected.season, lines, strict=True):
        words, ours = printed.split(), line.split()
        assert len(words) == len(ours), (printed, line)
        for word, mine in zip(words, ours, strict=True):
            value, simulated = number(word), number(mine)
            if value is None or simulated is None:
                assert word == mine, (printed, line)
            else:
                assert abs(value - simulated) <= printed_tolerance(word), (printed, line)
        # Each number ends in the column where DSSAT ends it.
        ends = [m.end() for m in re.finditer(r"\S+", printed)]
        assert [m.end() for m in re.finditer(r"\S+", line)] == ends, (printed, line)


@pytest.mark.parametrize(("run", "name"), files_of(SUMMARIES))
def test_the_seasonal_summaries_match_dssat(run, name):
    lines = (run.path / name).read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    expected = dict(zip(header, lines[-1].split(), strict=True))
    summary = getattr(result(run.folder), SUMMARIES[name])
    assert list(summary) == header
    assert (summary["Run"], summary["FILEX"], summary["CR"]) == (
        int(expected["Run"]),
        expected["FILEX"],
        expected["CR"],
    )
    assert summary["TN"] == int(expected["TN"])
    differ = []
    for code in header[4:]:
        printed = expected[code]
        tolerance = printed_tolerance(printed)
        if abs(float(printed) - summary[code]) > tolerance:
            differ.append(code)
    assert differ == []


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
def test_cropsimpy_knows_which_of_these_files_dssat_writes(run):
    # The output switches and the options decide it (WAOUT, NIOUT, CAOUT, VBOSE, FMOPT, the
    # water and N balances). written.txt lists the files that DSSAT wrote in the run.
    written = set((run.path / "written.txt").read_text().split())
    land = Land(**arguments(run))
    assert dssat_outputs(land) & set(FILES) == written & set(FILES)


def message_lines(messages):
    return [
        (m.kind, m.errkey, m.yrdoy, m.run, [line.rstrip() for line in m.lines])
        for m in messages
        if m.errkey in ROUTINES
    ]


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
@pytest.mark.parametrize("kind", ["WARNING", "INFO"])
def test_the_messages_of_the_soil_modules_match_dssat(run, kind):
    # IPSOIL and IPSLIN (written before the run is dated), the defaults and the checks of
    # SOILDYN, the parameters of the water retention curve (RETC), the plastic mulch (SETPM)
    # and the properties of the soil (PRINT_SOILPROP).
    expected = message_lines(read_messages(run.path / f"{kind}.OUT"))
    simulated = message_lines(m for m in result(run.folder).messages if m.kind == kind)
    assert simulated == expected


def test_tile_drain_n_uptake_before_formatting():
    """DSSAT 4.8.6.004, IUAF9901 T4 with drains at 60 cm and initial ICWD of 90 cm.

    From a trace of SoilNiBal.for immediately after DAYBAL. Water flow in
    TILEDRAIN also controls nitrate transport and therefore plant N uptake.
    """
    run = result("iuaf9901_drains_wt90_trt4_soilout")
    day = run.inorganic_n_balance["daily"][117]
    assert (day["YEAR"], day["DOY"]) == (1999, 231)
    assert day["RNUP"] == 0.029949188232421875


def test_the_daily_reports_are_produced_only_when_asked_for():
    # A plain simulation gives the seasonal summaries, not the files with a daily table.
    run = BY_FOLDER["ksas8101_trt3_soilout"]
    plain = simulate(**arguments(run))
    for name in (*REPORTS, *DAILY):
        assert not OUTPUT_FILES[name].default
        assert not getattr(plain, FILES[name])
    for name, attribute in SUMMARIES.items():
        assert OUTPUT_FILES[name].default
        assert getattr(plain, attribute) == getattr(result(run.folder), attribute)
