"""Seasonal runs, sequences and several treatments in one session, against DSSAT-CSM v4.8.6.4.

DSSAT-CSM ran each reference in the run mode of the folder's name (``N``, ``Q``, ``A`` or
``C``), from a batch file where the mode takes one; the daily files of the long runs are kept
compressed. Every season (or run) of a session is compared with the run of DSSAT's files that it
corresponds to: every day and every column of the daily files, matched by date, and every value
of ``Summary.OUT``. See the section "Seasonal runs, sequences and sessions" of
``tests/data/README.md``.
"""

import gzip
import tempfile
from functools import cache
from pathlib import Path

import pytest
from conftest import DATA, INPUTS, differences, printed_tolerance

from cropsimpy.core.control import Control
from cropsimpy.core.dates import add_years
from cropsimpy.core.messages import MessageLog, collect
from cropsimpy.core.session import (
    Session,
    simulate_seasons,
    simulate_sequence,
    simulate_treatments,
)
from cropsimpy.core.simulation import SimulationResult, simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.out import read_messages, read_out_text, read_run_table
from cropsimpy.management.experiment import Experiment
from cropsimpy.management.fertilizer import FertPlace
from cropsimpy.management.harvest import AutHar
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.climate import Climate
from cropsimpy.weather.weather import Weather

# Daily output files of DSSAT and the lists of records that cropsimpy gives for them
ATTRIBUTES = {
    "PlantGro.OUT": "daily",
    "PlantN.OUT": "plant_n",
    "SoilWat.OUT": "soil_water",
    "SoilNi.OUT": "soil_n",
    "ET.OUT": "et",
    "SoilTemp.OUT": "soil_temperature",
    "N2O.OUT": "n2o",
    "Weather.OUT": "weather",
}


def tables(path: Path) -> list:
    """Read the tables of a daily output file, compressed (``.gz``) or not."""
    if not path.name.endswith(".gz"):
        return read_out_text(path)
    with tempfile.TemporaryDirectory() as folder:
        plain = Path(folder) / path.name[:-3]
        plain.write_bytes(gzip.decompress(path.read_bytes()))
        return read_out_text(plain)


def output_file(folder: str, name: str) -> Path | None:
    for candidate in (DATA / folder / name, DATA / folder / f"{name}.gz"):
        if candidate.exists():
            return candidate
    return None


def summary_lines(path: Path) -> list[dict[str, str]]:
    """Return every line of a ``Summary.OUT``: its values as text, by column code."""
    lines = path.read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    count = len(header) - header.index("SDAT")
    rows = []
    for line in lines:
        if line.strip() and line[0] not in "*!@":
            values = line.split()
            rows.append(
                {"RUNNO": values[0], "TRNO": values[1]}
                | dict(zip(header[-count:], values[-count:]))
            )
    return rows


def summary_differences(folder: str, results: list[SimulationResult]) -> list[str]:
    rows = summary_lines(DATA / folder / "Summary.OUT")
    assert len(rows) == len(results)
    found = []
    for number, (row, result) in enumerate(zip(rows, results), 1):
        assert int(row["RUNNO"]) == result.run
        assert int(row["TRNO"]) == result.trtnum
        for code, printed in row.items():
            if code in ("RUNNO", "TRNO") or code not in result.summary.values:
                continue
            try:
                value = float(printed)
            except ValueError:
                continue
            if abs(result.summary.values[code] - value) > printed_tolerance(printed):
                found.append(f"run {number} {code}")
    return found


def daily_differences(
    folder: str, name: str, groups: list[list[SimulationResult]], by_replication: bool = False
) -> list:
    """Compare a daily file with the results of a session, matching its rows by date.

    ``groups`` are the results each table of DSSAT's file holds: one per run, or one per
    replication of a sequence (whose runs are one table).
    """
    attribute = ATTRIBUTES[name]
    found = []
    path = output_file(folder, name)
    assert path is not None
    read = tables(path)
    if len(read) != len(groups):
        groups = [[result] for group in groups for result in group if getattr(result, attribute)]
    assert len(read) == len(groups)
    for (_, _, codes, expected), group in zip(read, groups, strict=True):
        rows = {}
        for result in group:
            for row in getattr(result, attribute):
                rows.setdefault((row["YEAR"], row["DOY"], row.get("DAS", 0)), row)
        pairs = []
        for row in expected:
            key = (int(row["YEAR"]), int(row["DOY"]), int(row.get("DAS", 0)))
            assert key in rows, f"{name}: no record for {key}"
            pairs.append((row, rows[key]))
        simulated = [pair[1] for pair in pairs]
        assert [code for code in codes if code not in simulated[0]] == []
        lines = differences([p[0] for p in pairs], simulated, codes)
        if by_replication:
            found += [(group[0].repno, line.partition(":")[0]) for line in lines]
        else:
            found += [line.partition(":")[0] for line in lines]
    return found


# ----------------------------------------------------------------------------------------------
# Inputs


def genotype(name: str, ingeno: str) -> tuple[Cultivar, Ecotype, Species]:
    cultivar = Cultivar.from_cul(INPUTS / f"{name}.CUL", ingeno)
    return (
        cultivar,
        Ecotype.from_eco(INPUTS / f"{name}.ECO", cultivar.eco),
        Species.from_spe(INPUTS / f"{name}.SPE"),
    )


def maize(ingeno: str) -> dict:
    cultivar, ecotype, species = genotype("MZCER048", ingeno)
    return {"cultivar": cultivar, "ecotype": ecotype, "species": species}


@cache
def ufga8201_seasons(folder: str) -> list[SimulationResult]:
    """UFGA8201.MZX over several years of measured weather, in mode N."""
    path = DATA / folder
    experiment = Experiment.from_filex(path / "UFGA8201.MZX")
    files = [INPUTS / "UFGA8201.WTH"]
    files += [DATA / "ufga8201_seasons_n6" / f"UFGA{year}01.WTH" for year in range(83, 88)]
    common = {
        "weather": Weather.from_wth(*files),
        "soil": Soil.from_sol(INPUTS / "MZ.SOL", "IBMZ910014"),
        **maize("IB0035"),
    }
    session = Session("N")
    results = []
    for treatment in [1, 4] if folder.endswith("n6") else [1]:
        results += session.run(experiment, treatment, **common)
    return results


@cache
def snx(folder: str, filex: str, station: str, soil: str, ingeno: str) -> list[SimulationResult]:
    """A seasonal example of DSSAT with generated weather, treatment 1, in mode N."""
    experiment = Experiment.from_filex(DATA / folder / filex)
    return simulate_seasons(
        experiment,
        1,
        climate=Climate.from_cli(INPUTS / f"{station}.CLI"),
        soil=Soil.from_sol(soil_file(folder), soil),
        outputs=["Summary.OUT"],
        **maize(ingeno),
    )


@cache
def roro7401(rnmode: str) -> list[SimulationResult]:
    """RORO7401.WHX over two seasons: treatments 1 and 8 in mode N, treatment 8 in mode C."""
    experiment = Experiment.from_filex(DATA / "roro7401_seasons_n" / "RORO7401.WHX")
    cultivar, ecotype, species = genotype("WHCER048", experiment.cultivar(1).ingeno)
    common = {
        "weather": Weather.from_wth(
            INPUTS / "RORO7401.WTH",
            INPUTS / "RORO7501.WTH",
            DATA / "roro7401_seasons_n" / "RORO7601.WTH",
        ),
        "soil": Soil.from_sol(INPUTS / "SOIL.SOL", experiment.field(1).id_soil),
        "cultivar": cultivar,
        "ecotype": ecotype,
        "species": species,
    }
    if rnmode == "C":
        return simulate_seasons(experiment, 8, rnmode="C", **common)
    session = Session("N")
    return session.run(experiment, 1, **common) + session.run(experiment, 8, **common)


@cache
def ebaf1101() -> list[SimulationResult]:
    """The sequence of EBAF1101.SQX: maize and fallow, 12 years, two replications."""
    path = DATA / "ebaf1101_sequence"
    experiment = Experiment.from_filex(path / "EBAF1101.SQX")
    return simulate_sequence(
        experiment,
        1,
        climate=Climate.from_cli(INPUTS / "EBAF.CLI"),
        soil=Soil.from_sol(path / "SOIL.SOL", "IBMZ910032"),
        genotypes={"MZ": genotype("MZCER048", "IB0058")},
    )


@cache
def ksas8101_session() -> list[SimulationResult]:
    """The six treatments of KSAS8101.WHX in one session (mode A)."""
    experiment = Experiment.from_filex(DATA / "ksas8101_session_a" / "KSAS8101.WHX")
    return simulate_treatments(
        experiment,
        weather=Weather.from_wth(INPUTS / "KSAS8101.WTH", INPUTS / "KSAS8201.WTH"),
        soil=Soil.from_sol(INPUTS / "SOIL.SOL", "IBWH980018"),
        genotypes={"WH": genotype("WHCER048", "IB0488")},
    )


# ----------------------------------------------------------------------------------------------
# Seasonal runs


def test_a_seasonal_run_gives_the_seasons_of_dssat():
    # Maize at Gainesville, 1982 to 1987, treatments 1 and 4: the start, the planting, the
    # irrigations and the fertilizer move by a year a season; the soil starts each season from
    # the initial conditions. Every value of the 12 lines of Summary.OUT.
    results = ufga8201_seasons("ufga8201_seasons_n6")
    assert [result.run for result in results] == list(range(1, 13))
    assert [result.multi for result in results] == [1, 2, 3, 4, 5, 6] * 2
    assert summary_differences("ufga8201_seasons_n6", results) == []


def test_runlist_has_a_line_per_run_of_the_session():
    results = ufga8201_seasons("ufga8201_seasons_n6")
    lines = (DATA / "ufga8201_seasons_n6" / "RunList.OUT").read_text().splitlines()[1:]
    expected = [line.split() for line in lines]
    written = [result.run_list for result in results if result.run_list]
    assert [
        [str(row[key]) for key in ("NREP", "EXP", "TRT", "NYR", "FILEX")] for row in written
    ] == expected


# The values of the daily files that do not agree with DSSAT at the printed precision: the
# water content of a layer rounded to the other side, and the denitrification it drives (see the
# README).
SEASONS_KNOWN: dict[str, list[str]] = {"N2O.OUT": ["1984-175 N2FLD", "1984-180 N2FLD"]}


@pytest.mark.parametrize(
    "name", [name for name in ATTRIBUTES if output_file("ufga8201_seasons_n3", name)]
)
def test_every_day_of_the_seasons_matches_dssat(name):
    results = ufga8201_seasons("ufga8201_seasons_n3")
    found = daily_differences("ufga8201_seasons_n3", name, [[result] for result in results])
    assert found == SEASONS_KNOWN.get(name, []), found[:20]


@pytest.mark.parametrize(
    ("folder", "filex", "station", "soil", "ingeno"),
    [
        # The seasonal examples of DSSAT: 30 seasons of WGEN weather (all of them), and the
        # first 10 of the 50 seasons of SIMMETEO weather.
        ("ufga8201_snx_w", "UFGA8201.SNX", "UFGA", "IBMZ910014", "IB0035"),
        ("dtcm0301_snx_s", "DTCM0301.SNX", "DTCM", "IBSB910015", "990004"),
    ],
)
def test_the_seasonal_examples_of_dssat(folder, filex, station, soil, ingeno):
    results = snx(folder, filex, station, soil, ingeno)
    assert summary_differences(folder, results) == []


@pytest.mark.parametrize("rnmode", ["N", "C"])
def test_wheat_over_two_seasons(rnmode):
    # The wheat of Rothamsted over two seasons. The weather file of 1975 ends on day 245: the
    # second season starts with its last record, which IPWTH has in memory since it opened the
    # file at the turn of the year, and ends on its first day, when the record of day 305 is
    # not found. The crop is never planted, so CSCER's flag of initialization stays set and the
    # first season of treatment 8, in mode N, starts with treatment 1's crop and inputs: its N
    # applied, as CSCER counts it, is 0, and its productivity of N is -99 in Summary.OUT.
    folder = "roro7401_seasons_n" if rnmode == "N" else "roro7401_seasons_c"
    results = roro7401(rnmode)
    assert summary_differences(folder, results) == []
    found = daily_differences(folder, "PlantGro.OUT", [[result] for result in results])
    # Treatment 1 has the difference of its single run (see the README): the nitrate uptake
    # of a layer at the threshold of uptake, on day 185 of 1975.
    known = ["1975-185 SWAD", "1975-185 HWAD", "1975-185 EWAD", "1975-185 RSWAD"]
    assert found == (known if rnmode == "N" else [])


@cache
def roro7401_generated() -> list[SimulationResult]:
    """RORO7401.WHX over three seasons of WGEN weather: treatments 1 and 8, in mode N."""
    experiment = Experiment.from_filex(DATA / "roro7401_seasons_w" / "RORO7401.WHX")
    cultivar, ecotype, species = genotype("WHCER048", experiment.cultivar(1).ingeno)
    common = {
        "climate": Climate.from_cli(INPUTS / "RORO.CLI"),
        "soil": Soil.from_sol(INPUTS / "SOIL.SOL", experiment.field(1).id_soil),
        "cultivar": cultivar,
        "ecotype": ecotype,
        "species": species,
    }
    session = Session("N")
    return session.run(experiment, 1, **common) + session.run(experiment, 8, **common)


def test_wheat_over_three_seasons_of_generated_weather():
    # Three seasons with a crop each. CER_Init sets the start of the simulation in RUNINIT
    # only: the days after the start of the second and third seasons count from the start of
    # the first (DAS 370 and 735 on their planting days), and start again with treatment 8.
    results = roro7401_generated()
    assert summary_differences("roro7401_seasons_w", results) == []
    planting = [result.daily[0]["DAS"] for result in results]
    assert planting == [5, 370, 735] * 2
    found = daily_differences("roro7401_seasons_w", "PlantGro.OUT", [[r] for r in results])
    # The nitrate uptake of a layer at the threshold of uptake (see the README), on day 189 of
    # 1976 in the second season of treatment 1, which the crop makes up for at harvest.
    known = ["SWAD", "HWAD", "CHWAD", "EWAD", "RSWAD"]
    assert found == [
        *(f"1976-189 {code}" for code in known),
        "1976-191 EWAD",
        "1976-191 RSWAD",
        "1976-210 CHWAD",
    ]


# ----------------------------------------------------------------------------------------------
# Sequences


def test_a_sequence_runs_its_components_one_after_the_other():
    results = ebaf1101()
    # DSSAT reads the SDATE of EBAF1101.SQX one column to the left: 2001, not 2011. The first
    # fallow then lasts until its harvest date of 2012, and the rotation goes on until the 12
    # years from the start are over; the replication starts again from the soil of the file.
    starts = [result.summary["SDAT"] for result in results]
    assert starts == [2001244, 2002057, 2012305, 2013055, 2001244, 2002052, 2012305, 2013054]
    assert [result.rotnum for result in results] == [1, 2, 1, 2] * 2
    assert [result.repno for result in results] == [1] * 4 + [2] * 4
    assert summary_differences("ebaf1101_sequence", results) == SEQUENCE_SUMMARY_KNOWN


# The second replication leaves DSSAT's on day 329 of 2001, in the water of two deep layers. On
# day 328 layer 5 drains to 0.3129995, which DSSAT, in single precision, rounds to 0.312999 and
# cropsimpy to 0.313000, the water content from which SATFLO drains the layer the next day (see
# the README). The nitrate moves with the water, and the yield of the maize differs by 1 kg/ha.
SEQUENCE_SUMMARY_KNOWN = ["run 5 CWAM", "run 5 HWAM", "run 5 HWAH", "run 5 H#AM", "run 5 EPCP"]
SEQUENCE_DIVERGES = (2001, 329)  # The first day of the second replication that differs
# The values of that day that differ, by file
SEQUENCE_DIVERGES_IN = {
    "PlantGro.OUT": ["LN%D"],
    "PlantN.OUT": ["VN%D", "SN%D"],
    "SoilWat.OUT": ["SW5D", "SW8D"],
    "SoilNi.OUT": ["NI5D", "NI6D", "NI8D", "NT5D", "NT8D"],
}


@pytest.mark.parametrize(
    "name", [name for name in ATTRIBUTES if output_file("ebaf1101_sequence", name)]
)
def test_every_day_of_the_sequence_matches_dssat(name):
    results = ebaf1101()
    groups = [[r for r in results if r.repno == repno] for repno in (1, 2)]
    found = daily_differences("ebaf1101_sequence", name, groups, by_replication=True)
    # The first replication agrees but for the print ties of its N2O (the runs of a sequence
    # carry the soil from one to the next); the second agrees until SEQUENCE_DIVERGES, when two
    # deep layers part.
    first = [line for repno, line in found if repno == 1]
    assert first == [], first[:20]
    second = [line for repno, line in found if repno == 2]
    days = sorted({tuple(int(part) for part in line.split()[0].split("-")) for line in second})
    assert days[:1] == ([SEQUENCE_DIVERGES] if name in SEQUENCE_DIVERGES_IN else [])
    day = "{}-{}".format(*SEQUENCE_DIVERGES)
    codes = [line.split()[1] for line in second if line.split()[0] == day]
    assert codes == SEQUENCE_DIVERGES_IN.get(name, [])


def test_a_sequence_dates_its_notes_as_dssat():
    # CSM's note on a run of a sequence after the first is dated with the last day of the run
    # before; MAKEFW's note comes once, before the first run is dated.
    results = ebaf1101()
    with tempfile.TemporaryDirectory() as folder:
        plain = Path(folder) / "INFO.OUT"
        path = output_file("ebaf1101_sequence", "INFO.OUT")
        assert path is not None
        plain.write_bytes(gzip.decompress(path.read_bytes()))
        notes = read_messages(plain)
    expected = [m for m in notes if m.errkey in ("CSM", "ENDRUN", "MAKEFW")]
    simulated = [
        m for result in results for m in result.messages if m.errkey in ("CSM", "ENDRUN", "MAKEFW")
    ]
    assert [(m.errkey, m.yrdoy, m.run) for m in simulated] == [
        (m.errkey, m.yrdoy, m.run) for m in expected
    ]

    # The name of the batch file, which cropsimpy has not (FILEB), is left out.
    def lines(messages):
        return [[ln for ln in m.lines if not ln.startswith("FILEB")] for m in messages]

    assert lines(m for m in simulated if m.errkey != "MAKEFW") == lines(
        m for m in expected if m.errkey != "MAKEFW"
    )


# ----------------------------------------------------------------------------------------------
# Several treatments in one session


@pytest.mark.parametrize("name", ["PlantGro.OUT", "N2O.OUT"])
def test_a_session_carries_over_what_dssat_carries_over(name):
    # The crop of a run after the first starts with the cold hardening of the crop before
    # (TKILL) and its partition to the tops (PTFD); the cumulative N2O and NO of the
    # nitrification start with those of the last day of the run before.
    results = ksas8101_session()
    found = daily_differences("ksas8101_session_a", name, [[result] for result in results])
    if name == "N2O.OUT":
        # The daily fluxes have the differences of the single runs (the denitrification of a
        # layer whose water rounds to the other side, see the README); the cumulative
        # nitrification and its gases, which carry over, agree.
        found = [line for line in found if line.split()[1] in ("NITC", "N2ONC", "NOFLC")]
    assert found == [], found[:20]


def test_a_session_gives_the_summary_of_dssat():
    assert summary_differences("ksas8101_session_a", ksas8101_session()) == []


def test_the_second_run_differs_from_a_single_run():
    # Run 2 of the session starts with the cold hardening of run 1's crop: its killing
    # temperature on the planting day is not that of a single run.
    session = ksas8101_session()
    experiment = Experiment.from_filex(DATA / "ksas8101_session_a" / "KSAS8101.WHX")
    cultivar, ecotype, species = genotype("WHCER048", "IB0488")
    single = simulate(
        experiment,
        2,
        weather=Weather.from_wth(INPUTS / "KSAS8101.WTH", INPUTS / "KSAS8201.WTH"),
        soil=Soil.from_sol(INPUTS / "SOIL.SOL", "IBWH980018"),
        cultivar=cultivar,
        ecotype=ecotype,
        species=species,
    )
    assert single.daily[0]["TKILL"] == pytest.approx(-6.0)
    assert session[1].daily[0]["TKILL"] == pytest.approx(-9.7, abs=0.05)
    assert session[1].summary.values == pytest.approx(single.summary.values)


# ----------------------------------------------------------------------------------------------
# Run control


def test_the_run_modes():
    with pytest.raises(ValueError, match="run mode"):
        Session("X")
    assert Session("Y").control.rnmode == "Y"  # the yield forecast: tests/test_forecast.py


def test_dates_move_by_whole_years():
    # (YR + MULTI - 1) * 1000 + DOY: day 366 stays day 366.
    assert add_years(1984366, 1) == 1985366
    assert add_years(1999365, 2) == 2001365
    assert add_years(-99, 1) == 901  # YR_DOY of -99: year 0, day -99


def test_the_management_moves_its_dates_with_the_season():
    experiment = Experiment.from_filex(INPUTS / "UFGA8201.MZX")
    fertilizer = FertPlace(experiment.fertilizer(1), "R", 1982056)
    first = list(fertilizer.fday)
    fertilizer.move_dates(Control(rnmode="N", multi=3, yrsim=1984056))
    assert fertilizer.fday == [add_years(day, 2) for day in first]
    wheat = Experiment.from_filex(DATA / "ksas8101_harvs_r_trt3" / "KSAS8101.WHX")
    harvest = AutHar(wheat.harvest(1), None, "R", 1981279)
    first = list(harvest.hdate)
    harvest.move_dates(Control(rnmode="Q", yrsim=1990001, yrdif=8))
    assert harvest.hdate == [add_years(day, 8) for day in first]


def test_messages_are_dated_by_the_control():
    control = Control()
    messages: list = []
    with collect(MessageLog(control, messages)) as log:
        from cropsimpy.core.messages import info

        info("TEST", ["before"])
        control.yrdoy = 1982056
        info("TEST", ["after"])
    assert [(m.yrdoy, m.lines) for m in log.messages] == [(0, ["before"]), (1982056, ["after"])]


def soil_file(folder: str) -> Path:
    """The soil file of a run: the folder's own, or the maize profiles of tests/data/inputs."""
    own = DATA / folder / "SOIL.SOL"
    return own if own.exists() else INPUTS / "MZ.SOL"


# ----------------------------------------------------------------------------------------------
# The reports of the seasons


def report_lines(path: Path) -> list[str]:
    """The lines of a report of DSSAT, decoded as DSSAT wrote them (UTF-8, or Latin-1)."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return data.decode("latin-1").splitlines()


def text_differences(expected: list[str], produced: list[str]) -> list[str]:
    """The numbers of the lines that differ, but for the line of the version and date."""
    assert len(expected) == len(produced)
    return [
        f"line {number}"
        for number, (line, ours) in enumerate(zip(expected, produced), 1)
        if line != ours and "DSSAT Cropping System Model Ver." not in line
    ]


def data_lines(path: Path) -> list[str]:
    """The lines of a table of one line per run (Evaluate.OUT, EnvSum.OUT)."""
    return [line for line in report_lines(path) if line.split() and line.split()[0].isdigit()]


def test_the_reports_of_the_seasons_of_maize_match_dssat():
    # Three seasons in mode N. OPVIEW updates the header of each run on its planting day, as
    # the seasonal, sequence and forecast modes ask (MULTIRUN): the planting date, which blanks
    # the first letter of "PLANTS/m2", and the weather file of the season as the station.
    results = ufga8201_seasons("ufga8201_seasons_n3")
    folder = DATA / "ufga8201_seasons_n3"
    overview = "".join(result.overview for result in results).splitlines()
    assert text_differences(report_lines(folder / "OVERVIEW.OUT"), overview) == []
    assert data_lines(folder / "Evaluate.OUT") == [r.evaluate["TEXT"] for r in results]
    assert data_lines(folder / "EnvSum.OUT") == [r.env_summary["TEXT"] for r in results]


def test_the_reports_of_the_seasons_of_wheat_match_dssat():
    # In the seasons after the first, CSM updates the header of the run before the season
    # starts (MULTIRUN), with the climate file as the weather station.
    results = roro7401_generated()
    folder = DATA / "roro7401_seasons_w"
    overview = "\n".join(result.overview.rstrip("\n") for result in results).splitlines()
    expected = report_lines(folder / "OVERVIEW.OUT")
    # The crop of the second season, which took up nitrate at the threshold of uptake (see
    # above): its yield, 3006.35 kg/ha against 3006.5 or more in DSSAT, printed 3006 and 3007
    # (lines 262 and 329), and its vegetative weight (271); and two values at a print tie: the
    # biomass of the third season at the end of ear growth (399, DSSAT 3476) and the dry matter
    # per kg of N taken up of the last (936, 54.850046 printed 54.9, DSSAT 54.8).
    assert text_differences(expected, overview) == [
        "line 262",
        "line 271",
        "line 329",
        "line 399",
        "line 936",
    ]
    for name, attribute in (("Plantsum.OUT", "plant_sum"), ("Evaluate.OUT", "evaluate")):
        rows = read_run_table(folder / name)
        assert len(rows) == len(results)
        found = []
        for row, result in zip(rows, results):
            values = getattr(result, attribute)
            for code, text in row.items():
                value = values[code]
                try:
                    number = float(text)
                except ValueError:
                    continue
                if abs(number - value) > printed_tolerance(text):
                    found.append(f"run {result.run} {code}")
        assert found == (["run 2 BWAH"] if name == "Plantsum.OUT" else ["run 2 VWAMS"])
