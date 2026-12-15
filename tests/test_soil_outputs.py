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
but the balances, which are residuals of single-precision sums (see the README).
"""

import re
from dataclasses import dataclass, field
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

# The balances are residuals of DSSAT's single-precision sums: zero but for their rounding.
# They are compared within these bounds (mm of water, kg N/ha, kg C/ha; see the README).
BALANCES = {"WBAL", "CUMWBAL", "DBAL", "CBAL", "DAYBAL", "CUMBAL"}
BOUND = {
    "SoilWatBal.OUT": 0.01,
    "SWBalSum.OUT": 0.01,
    "SoilNiBal.OUT": 0.01,
    "SoilNoBal.OUT": 0.01,
    "SoilCBal.OUT": 0.05,
    "SoilCBalSum.OUT": 0.05,
}
# The lines of the seasonal reports that hold a balance (a residual)
BALANCE_LINES = ("!     Final Balance", "!   Balance", "!   =")

# The routines whose messages this test compares
ROUTINES = {"IPSOIL", "IPSLIN", "SOILDYN", "RETC", "SETPM", "SOLORG", "NCHECK", "CCHECK"}


@dataclass
class Run:
    """A reference run: a treatment of the experiment file of a folder under tests/data."""

    folder: str
    treatment: int
    # Values that do not agree with DSSAT, by output file: "year-doy code". See the README.
    known: dict[str, list[str]] = field(default_factory=dict)
    # The first day on which the methane of a flooded field leaves DSSAT's (see the section
    # "Flooded fields and methane" of the README): from that day on the values of the
    # methane module in the carbon balance differ.
    methane_from: str | None = None

    @property
    def path(self) -> Path:
        return DATA / self.folder


RUNS = [
    # Wheat with the N balance, every report and the daily tables (VBOSE = D). The daily
    # leaching, uptake and N gases of the soil (RLCH, RNUP, TNGAS) differ on a few days in the
    # third or fourth decimal: the water content of a layer rounded to the other side than in
    # DSSAT (see the README).
    Run(
        "ksas8101_trt3_soilout",
        3,
        known={
            "SoilNiBal.OUT": [
                "1981-310 RLCH",
                "1982-049 RLCH",
                "1982-068 TNGAS",
                "1982-075 RLCH",
                "1982-078 RLCH",
                "1982-084 RNUP",
                "1982-129 TNGAS",
                "1982-139 TNGAS",
                "1982-146 RLCH",
                "1982-152 NOED",
            ]
        },
    ),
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
        known={
            "SoilNiBal.OUT": ["1982-033 RLCH", "1982-038 RLCH", "1982-120 RLCH"],
        },
        methane_from="1981-309",
    ),
    # A fallow.
    Run("ebpl8501_fallow_g_trt4_soilout", 4),
    # Maize after 5590 kg/ha of mucuna applied as residue.
    Run("ebpl8501_trt2_soilout", 2),
    # Tillage: the days SOILDYN prints because a layer settles.
    Run("iuaf9901_till_trt4_soilout", 4),
    # Tile drains above a water table: lateral flow, drain flow and the N lost to the drains.
    Run(
        "iuaf9901_drains_wt90_trt4_soilout",
        4,
        known={"SoilNiBal.OUT": ["1999-241 RLTD", "1999-255 RLTD"]},
    ),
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


def day_of(text: str) -> tuple[int, int]:
    year, _, doy = text.partition("-")
    return int(year), int(doy)


def number(text: str) -> float | None:
    try:
        return float(text)
    except ValueError:
        return None


def row_differences(run: Run, name: str, expected, simulated, codes) -> list[str]:
    """Compare rows of a table at the printed precision; the balances within their bound."""
    found = []
    assert len(simulated) == len(expected)
    for reference, row in zip(expected, simulated, strict=True):
        day = f"{reference.get('YEAR', '')}-{reference.get('DOY', '')}"
        for code in codes:
            printed = reference[code]
            value = number(printed)
            if value is None:
                continue  # "******": too wide for its column
            tolerance = BOUND[name] if code in BALANCES else printed_tolerance(printed)
            if abs(value - row[code]) > tolerance:
                found.append(f"{day} {code}")
    return found


def methane_days(run: Run, found: list[str]) -> list[str]:
    """Leave out the differences from the day the methane of a flood leaves DSSAT's."""
    if run.methane_from is None:
        return found
    first = day_of(run.methane_from)
    return [key for key in found if day_of(key.split()[0]) < first]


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
    found = row_differences(run, name, expected, simulated, codes[3:])
    assert found == run.known.get(name, []), found


@pytest.mark.parametrize(("run", "name"), files_of(REPORTS))
def test_the_balance_reports_match_dssat(run, name):
    (expected,) = read_balance_report(run.path / name)
    report = getattr(result(run.folder), REPORTS[name])
    # The daily table: DSSAT writes it with VBOSE = A or D (D for the carbon balance).
    assert len(report["daily"]) == len(expected.rows)
    found = []
    if expected.rows:
        assert [code for code in expected.columns if code not in report["daily"][0]] == []
        found = row_differences(run, name, expected.rows, report["daily"], expected.columns[3:])
    if name == "SoilCBal.OUT":
        found = methane_days(run, found)
    assert found == run.known.get(name, []), found

    # The seasonal report: the same lines, the same text and layout, the same numbers.
    lines = report["season"].splitlines()
    assert len(lines) == len(expected.season)
    for printed, line in zip(expected.season, lines, strict=True):
        words, ours = printed.split(), line.split()
        assert len(words) == len(ours), (printed, line)
        balance = printed.startswith(BALANCE_LINES)
        methane = run.methane_from is not None and name == "SoilCBal.OUT"
        for word, mine in zip(words, ours, strict=True):
            value, simulated = number(word), number(mine)
            if value is None or simulated is None:
                assert word == mine, (printed, line)
            elif methane and ("CH4" in printed or "CO2" in printed or "TOTAL" in printed):
                continue  # The methane of the flood (see methane_from)
            elif methane and printed.startswith("!   ="):
                continue
            elif balance:
                assert abs(value - simulated) <= BOUND[name], (printed, line)
            else:
                assert abs(value - simulated) <= printed_tolerance(word), (printed, line)
        # Each number ends in the column where DSSAT ends it.
        ends = [m.end() for m in re.finditer(r"\S+", printed)]
        assert [m.end() for m in re.finditer(r"\S+", line)] == ends, (printed, line)


# The columns of SoilCBalSum.OUT that the methane module of a flooded field changes
METHANE_SUMMARY = {"CH4STD", "CO2EC", "CH4EC", "CH4LCC", "CH4COC", "CUMBAL"}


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
        tolerance = BOUND[name] if code in BALANCES else printed_tolerance(printed)
        if abs(float(printed) - summary[code]) > tolerance:
            differ.append(code)
    if run.methane_from is not None and name == "SoilCBalSum.OUT":
        differ = [code for code in differ if code not in METHANE_SUMMARY]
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
