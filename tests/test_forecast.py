"""The yield forecast run mode (``RNMODE = Y``) against DSSAT-CSM v4.8.6.4.

DSSAT's forecast example, ``YieldForecast/CAPE2002.FCX`` (wheat near Petropavl, Kazakhstan,
forecasts of 2020 from June 1, July 1 and August 1 over the weather of 1984 to 2019), with the
CENTURY organic matter as DSSAT runs it, and with every daily file of the July forecast over
2010 to 2019; variants with the CERES organic matter (``MESOM = G``), variants for the edges of
the forecast (a forecast date on the start, missing, after the weather, a pre-season forecast,
one year of ensemble) and forecasts of the maize of ``UFGA8201.MZX`` moved to 1987 and 1984
with each method of the weather (measured, generated beforehand, WGEN and SIMMETEO). Every value of ``Summary.OUT``,
every day and column of the daily files kept, the reports and the messages are compared. See
the section "Yield forecast runs" of ``tests/data/README.md``.
"""

import gzip
import re
import tempfile
from collections import defaultdict
from datetime import date
from functools import cache
from pathlib import Path

import pytest
from conftest import DATA, INPUTS, differences, event_differences, printed_tolerance

from cropsimpy.core.control import Control
from cropsimpy.core.outputs import OUTPUT_FILES
from cropsimpy.core.session import Session, simulate_forecast, simulate_treatments
from cropsimpy.core.simulation import SimulationResult
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.out import read_messages, read_mgmtevent, read_out_text, read_run_table
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.climate import Climate
from cropsimpy.weather.forecast import Forecast, incdat
from cropsimpy.weather.weather import Weather
from cropsimpy.weather.weathr import WeatherVars

CAPE = DATA / "cape2002_forecast"  # The original example, the weather and the soil
SEASONS = DATA / "ufga8201_seasons_n6"  # The weather of Gainesville, 1983 to 1987

# ----------------------------------------------------------------------------------------------
# Inputs and readers


def unpacked(path: Path) -> Path:
    """A file kept compressed (``.gz``), decompressed into a temporary folder."""
    folder = Path(tempfile.mkdtemp(prefix="cropsimpy_forecast_"))
    plain = folder / path.name[:-3]
    plain.write_bytes(gzip.decompress(path.read_bytes()))
    return plain


@cache
def cape_weather() -> Weather:
    """``CAPE8437.WTH``: the weather of Petropavl, 1984 to August 16, 2020 (two-digit years)."""
    plain = unpacked(CAPE / "CAPE8437.WTH.gz")
    weather = Weather.from_wth(plain)
    plain.unlink()
    plain.parent.rmdir()
    return weather


def wheat() -> dict:
    cultivar = Cultivar.from_cul(INPUTS / "WHCER048.CUL", "KZ0001")
    return {
        "soil": Soil.from_sol(CAPE / "KZ.SOL", "KZ01826030"),
        "cultivar": cultivar,
        "ecotype": Ecotype.from_eco(INPUTS / "WHCER048.ECO", cultivar.eco),
        "species": Species.from_spe(INPUTS / "WHCER048.SPE"),
    }


def maize() -> dict:
    cultivar = Cultivar.from_cul(INPUTS / "MZCER048.CUL", "IB0035")
    return {
        "soil": Soil.from_sol(INPUTS / "MZ.SOL", "IBMZ910014"),
        "cultivar": cultivar,
        "ecotype": Ecotype.from_eco(INPUTS / "MZCER048.ECO", cultivar.eco),
        "species": Species.from_spe(INPUTS / "MZCER048.SPE"),
    }


def batch(folder: Path) -> list[int]:
    """The treatments of the batch file of a run, in its order."""
    lines = (folder / "BATCH.v48").read_text().splitlines()
    return [int(line[92:99]) for line in lines if line[:1].isalnum() and len(line) > 92]


def forecast(folder: str, inputs: dict, outputs=None) -> list[SimulationResult]:
    """Run the treatments of a folder's batch file in one session of mode Y."""
    path = DATA / folder
    filex = next(path.glob("*.[FM][CZ]X"))
    experiment = Experiment.from_filex(filex)
    session = Session("Y", outputs)
    results: list[SimulationResult] = []
    for treatment in batch(path):
        results += session.run(experiment, treatment, **inputs)
    return results


@cache
def cape(folder: str) -> list[SimulationResult]:
    """A variant of CAPE2002.FCX, with every output file."""
    return forecast(folder, {"weather": cape_weather(), **wheat()}, list(OUTPUT_FILES))


@cache
def cape_summary(folder: str) -> list[SimulationResult]:
    """A variant of CAPE2002.FCX, with Summary.OUT only."""
    return forecast(folder, {"weather": cape_weather(), **wheat()}, ["Summary.OUT"])


def ufga_inputs(folder: str) -> dict:
    """The soil, the genotype and the weather of a forecast of UFGA8201.MZX."""
    path = DATA / folder
    inputs = maize()
    if folder.endswith("_m"):
        names = [INPUTS / "UFGA8201.WTH"] + [SEASONS / f"UFGA{y}01.WTH" for y in range(83, 88)]
        inputs["weather"] = Weather.from_wth(*names)
    elif folder.endswith("_g"):
        inputs["weather"] = Weather.from_wth(SEASONS / "UFGA8401.WTH")
        inputs["generated"] = Weather.from_wth(INPUTS / "UFGA8201.WTG", path / "UFGA8301.WTG")
    else:
        inputs["weather"] = Weather.from_wth(SEASONS / "UFGA8701.WTH")
        inputs["climate"] = Climate.from_cli(INPUTS / "UFGA.CLI")
    return inputs


@cache
def ufga(folder: str) -> list[SimulationResult]:
    """A forecast of the maize of UFGA8201.MZX, with every output file."""
    return forecast(folder, ufga_inputs(folder), list(OUTPUT_FILES))


def output(folder: str, name: str) -> Path:
    path = DATA / folder / name
    return path if path.exists() else DATA / folder / f"{name}.gz"


def tables(path: Path) -> list:
    if not path.name.endswith(".gz"):
        return read_out_text(path)
    plain = unpacked(path)
    try:
        return read_out_text(plain)
    finally:
        plain.unlink()
        plain.parent.rmdir()


def text_lines(path: Path) -> list[str]:
    data = gzip.decompress(path.read_bytes()) if path.name.endswith(".gz") else path.read_bytes()
    try:
        return data.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return data.decode("latin-1").splitlines()


def summary_rows(path: Path) -> list[dict[str, str]]:
    """Every line of a ``Summary.OUT``: its values as text, by column code."""
    lines = path.read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    count = len(header) - header.index("SDAT")
    rows = []
    for line in lines:
        if line.strip() and line[0] not in "*!@":
            values = line.split()
            identifiers = dict(zip(("RUNNO", "TRNO", "R#", "O#", "P#"), values[:5]))
            # (from the right: the name of the treatment, to its left, may hold blanks)
            wyear = values[header.index("WYEAR") - len(header)] if "WYEAR" in header else None
            rows.append(
                identifiers | {"WYEAR": wyear} | dict(zip(header[-count:], values[-count:]))
            )
    return rows


def summary_differences(folder: str, results: list[SimulationResult]) -> list[str]:
    """Compare every line of ``Summary.OUT``: the run, the treatment, the member and every value."""
    rows = summary_rows(DATA / folder / "Summary.OUT")
    assert len(rows) == len(results)
    found = []
    for row, result in zip(rows, results, strict=True):
        assert (int(row["RUNNO"]), int(row["TRNO"])) == (result.run, result.trtnum)
        assert int(row["P#"]) == result.repno  # The member of the ensemble (REPNO)
        compared = 0
        for code, printed in row.items():
            if code not in result.summary.values:
                continue
            compared += 1
            try:
                value = float(printed)
            except ValueError:
                continue
            if abs(result.summary.values[code] - value) > printed_tolerance(printed):
                found.append(f"run {result.run} {code}")
        assert compared > 70
    return found


def daily_differences(folder: str, name: str, results: list[SimulationResult]) -> list[str]:
    """Compare every day and every column of a daily file: one table per member."""
    attribute = OUTPUT_FILES[name].attribute
    read = tables(output(folder, name))
    members = [result for result in results if getattr(result, attribute)]
    assert len(read) == len(members)
    found = []
    for (run, _, codes, expected), result in zip(read, members, strict=True):
        assert run == result.run
        simulated = getattr(result, attribute)
        assert len(simulated) == len(expected), f"{name}, run {run}"
        assert [code for code in codes if code not in simulated[0]] == []
        for row, ours in zip(expected, simulated, strict=True):
            assert (int(row["YEAR"]), int(row["DOY"])) == (ours["YEAR"], ours["DOY"])
        found += [
            f"run {run} {line.partition(':')[0]}"
            for line in differences(expected, simulated, codes)
        ]
    return found


def _file_name(line: str) -> str:
    """A line that names a file, without the file: DSSAT gives the path where it found it,
    and cropsimpy the path it read it from, both cut to 78 characters."""
    words = line.split(" ")
    if "/" in words[-1] or words[-1].upper().endswith((".WTH", ".WTG", ".CLI", ".WDA")):
        words[-1] = "<file>"
    return " ".join(words)


def message_differences(folder: str, results: list[SimulationResult]) -> dict:
    """Compare the messages of WARNING.OUT and INFO.OUT, routine by routine, in their order.

    The input module issues its warnings at the start of each run. The name of
    the batch file (``FILEB``), which cropsimpy does not use, is left out.
    """
    found = {}
    for kind in ("WARNING", "INFO"):
        path = DATA / folder / f"{kind}.OUT"
        if not path.exists():
            continue

        def key(message):
            lines = [_file_name(line) for line in message.lines if not line.startswith("FILEB")]
            return (message.yrdoy, message.run, lines)

        expected, simulated = defaultdict(list), defaultdict(list)
        for message in read_messages(path):
            expected[message.errkey].append(key(message))
        for result in results:
            for message in result.messages:
                if message.kind == kind:
                    simulated[message.errkey].append(key(message))
        for errkey in sorted(set(expected) | set(simulated)):
            if expected.get(errkey) != simulated.get(errkey):
                found[(kind, errkey)] = (
                    len(expected.get(errkey, [])),
                    len(simulated.get(errkey, [])),
                )
    return found


def overview_differences(folder: str, results: list[SimulationResult]) -> list[int]:
    """The numbers of the lines of OVERVIEW.OUT that differ, but for the version and date."""
    expected = text_lines(output(folder, "OVERVIEW.OUT"))
    produced = "".join(result.overview for result in results).splitlines()
    assert len(expected) == len(produced)
    return [
        number
        for number, (line, ours) in enumerate(zip(expected, produced), 1)
        if line != ours and "DSSAT Cropping System Model Ver." not in line
    ]


def run_table_differences(folder: str, name: str, attribute: str, results) -> list[str]:
    rows = read_run_table(DATA / folder / name)
    assert len(rows) == len(results)
    found = []
    for row, result in zip(rows, results, strict=True):
        values = getattr(result, attribute)
        for code, text in row.items():
            if code not in values:
                continue
            try:
                number = float(text)
            except ValueError:
                if str(values[code]).strip() != text:
                    found.append(f"run {result.run} {code}")
                continue
            if abs(number - values[code]) > printed_tolerance(text):
                found.append(f"run {result.run} {code}")
    return found


def runlist(folder: str, results: list[SimulationResult]) -> tuple[list, list]:
    lines = (DATA / folder / "RunList.OUT").read_text().splitlines()[1:]
    written = [result.run_list for result in results if result.run_list]
    keys = ("NREP", "EXP", "TRT", "NYR", "FILEX")
    return [line.split() for line in lines], [[str(row[k]) for k in keys] for row in written]


# ----------------------------------------------------------------------------------------------
# DSSAT's example, with the CERES organic matter


def test_the_forecasts_of_dssat_example_match_dssat():
    # The three forecasts of CAPE2002.FCX (June 1, July 1 and August 1, 2020) over the 36
    # years of 1984 to 2019, in one session: 108 runs. The weather file has 13 379 records,
    # which IPWTH reads in two batches; the members from 2011 on take their weather from the
    # second. Every value of Summary.OUT, the run, the treatment and the member (P#).
    results = cape_summary("cape2002_forecast_g")
    assert [result.run for result in results] == list(range(1, 109))
    assert [result.repno for result in results] == list(range(1, 37)) * 3
    assert {result.multi for result in results} == {0}  # MULTI stays 0 in a forecast
    assert summary_differences("cape2002_forecast_g", results) == []


def test_the_weather_year_of_each_member():
    # WYEAR of Summary.OUT: the year of the ensemble whose weather the member takes, that of
    # the day of the forecast date in Weather.OUT (WDATE). The forecast date, July 1, 2020, is
    # day 183 of a leap year: the members take day 183 of their years, July 2 but in 2012
    # and 2016. The day before takes the weather of 2020.
    results = cape("cape2002_forecast_g_daily")
    rows = summary_rows(DATA / "cape2002_forecast_g_daily" / "Summary.OUT")
    assert [row["WYEAR"] for row in rows] == [str(year) for year in range(2010, 2020)]
    for result, year in zip(results, range(2010, 2020), strict=True):
        days = {row["DOY"]: row["WDATE"] for row in result.weather}
        assert (days[182], days[183], days[184]) == (2020182, year * 1000 + 183, year * 1000 + 184)


# The daily files of the July forecast over 2010 to 2019, kept in the folder
G_DAILY = ["PlantGro.OUT", "PlantN.OUT", "SoilWat.OUT", "SoilNi.OUT", "Weather.OUT",
           "Mulch.OUT", "PlantGr2.OUT", "PlantGrf.OUT"]  # fmt: skip


@pytest.mark.parametrize("name", G_DAILY)
def test_every_day_of_a_forecast_matches_dssat(name):
    # Every member has the weather of 2020 to June 30 and that of its year from July 1 (the
    # WDATE of Weather.OUT); the crop of each member is the same up to the forecast date.
    results = cape("cape2002_forecast_g_daily")
    found = daily_differences("cape2002_forecast_g_daily", name, results)
    assert found == []


def test_the_reports_of_a_forecast_match_dssat():
    folder = "cape2002_forecast_g_daily"
    results = cape(folder)
    assert summary_differences(folder, results) == []
    assert overview_differences(folder, results) == []
    assert run_table_differences(folder, "Plantsum.OUT", "plant_sum", results) == []
    assert run_table_differences(folder, "Evaluate.OUT", "evaluate", results) == []
    # RunList.OUT has one line for the forecast, with its number of years
    expected, written = runlist(folder, results)
    assert written == expected == [["1", "1", "2", "10", "CAPE2002.FCX"]]


def test_the_messages_of_a_forecast_match_dssat():
    # The input module changes PHOTO = L to C for CSCER, once a forecast; the weather of the
    # season is read and checked once, in the first member (a radiation below 1 MJ/m2 on
    # January 2, 2020), and its station header twice (the observed weather, then the ensemble);
    # the soil organic matter warns in every member (MULTI < 2); every member ends a run.
    found = message_differences("cape2002_forecast_g_daily", cape("cape2002_forecast_g_daily"))
    assert found == {}


def test_the_edges_of_the_forecast_match_dssat():
    # Five forecasts of treatment 1 (four years of ensemble but the last): a forecast date on
    # the start (every day from the ensemble), a missing forecast date (the day after the last
    # record, August 17, 2020), one after the weather (August 27: the observed weather repeats
    # the last record from August 17 to 26), a pre-season forecast of 2021 (the forecast date
    # is the start, with a warning; the member of 2020 repeats the last record from August 17
    # on) and one year of ensemble (MULTI = 1). The last three are sown in June.
    folder = "cape2002_forecast_g_branches"
    results = cape(folder)
    assert [result.repno for result in results] == [1, 2, 3, 4] * 3 + [1, 2, 3, 4, 5, 1]
    assert results[-1].multi == 1
    assert summary_differences(folder, results) == []
    assert daily_differences(folder, "Weather.OUT", results) == []
    assert message_differences(folder, results) == {}
    preseason = [m for r in results for m in r.messages if m.errkey == "FORCST"]
    assert [(m.run, m.yrdoy, m.lines[-1]) for m in preseason] == [
        (13, 2021001, "Forecast date =  2021001")
    ]
    # The member of 2020 of the pre-season forecast: the weather of August 16, 2020 every day
    weather = [row for row in results[16].weather if row["WDATE"] >= 2020229]
    assert len({(row["TMXD"], row["PRED"]) for row in weather}) == 1


def test_a_forecast_date_before_the_start_stops():
    # DSSAT-CSM stops: "Forecast date is before start of simulation date." (ERROR.OUT)
    experiment = Experiment.from_filex(DATA / "cape2002_forecast_g" / "CAPE2002.FCX")
    experiment.simulation_control(1).simdates.fodat = date(2019, 12, 1)
    with pytest.raises(ValueError, match="before the start of the simulation"):
        simulate_forecast(experiment, 1, weather=cape_weather(), **wheat())


# ----------------------------------------------------------------------------------------------
# Maize, with each method of the weather


def test_a_forecast_of_maize_with_measured_weather_matches_dssat():
    # UFGA8201.MZX moved to 1987, forecast from April 15 over 1982 to 1986, treatments 1 and 4:
    # the files of one year, UFGA8201.WTH to UFGA8601.WTH, are those of the members (the
    # station of each member in Summary.OUT). OPVIEW rewrites the header on the planting day.
    folder = "ufga8201_forecast_m"
    results = ufga(folder)
    assert summary_differences(folder, results) == []
    for name in ("PlantGro.OUT", "SoilWat.OUT", "Weather.OUT"):
        assert daily_differences(folder, name, results) == [], name
    assert overview_differences(folder, results) == []
    assert run_table_differences(folder, "Evaluate.OUT", "evaluate", results) == []
    assert message_differences(folder, results) == {}
    expected, written = runlist(folder, results)
    assert written == expected
    # MgmtEvent.OUT: the events of every member; the header of the run only in the first
    # (MgmtOps: INDEX('FQNY', RNMODE) <= 0 .OR. RUN == 1), the columns in every member.
    plain = unpacked(DATA / folder / "MgmtEvent.OUT.gz")
    try:
        runs = read_mgmtevent(plain)
        assert plain.read_text(encoding="latin-1").count("*RUN") == 1
    finally:
        plain.unlink()
        plain.parent.rmdir()
    assert len(runs) == len(results)
    for events, result in zip(runs, results, strict=True):
        assert event_differences(events, result.management_events) == []


def test_a_forecast_of_maize_with_weather_generated_beforehand_matches_dssat():
    # The forecast of 1984 from April 15 with WTHER = G: the observed weather of 1984 is
    # UFGA8401.WTH, the ensemble the weather generated for 1982 and 1983 (UFGA8201.WTG,
    # UFGA8301.WTG).
    folder = "ufga8201_forecast_g"
    results = ufga(folder)
    assert summary_differences(folder, results) == []
    assert daily_differences(folder, "PlantGro.OUT", results) == []
    assert daily_differences(folder, "Weather.OUT", results) == []
    assert overview_differences(folder, results) == []
    assert message_differences(folder, results) == {}


def test_a_forecast_of_maize_with_the_weather_generator_matches_dssat():
    # The forecast of 1987 from April 15 with WGEN (treatment 1) and SIMMETEO (treatment 4),
    # and with WGEN from the start (treatment 2: no observed weather). The generator is seeded
    # in the first member of each forecast, gives no weather before the forecast date, and
    # goes on from member to member.
    folder = "ufga8201_forecast_ws"
    results = ufga(folder)
    assert [result.trtnum for result in results] == [1] * 5 + [2] * 5 + [4] * 5
    assert summary_differences(folder, results) == []
    assert daily_differences(folder, "Weather.OUT", results) == []
    assert overview_differences(folder, results) == []
    assert message_differences(folder, results) == {}


# ----------------------------------------------------------------------------------------------
# DSSAT's example as it is, with the CENTURY organic matter


@pytest.mark.parametrize("method", ["m", "g", "ws"])
def test_a_forecast_does_not_start_on_earlier_initial_conditions(method, tmp_path):
    # START = I, with the initial conditions ten days before SDATE: the input module writes the
    # year into the name of the weather file as **, FCAST_ScanWeathData looks for that file with
    # every weather method, and DSSAT-CSM aborts
    folder = f"ufga8201_forecast_{method}"
    text = (DATA / folder / "UFGA8201.MZX").read_text(encoding="latin-1")
    text, starts = re.subn(r"(?m)^( ?\d+ GE +\d+ +\d+ +)S", r"\1I", text)
    text, dates = re.subn(
        r"(?m)^( \d +MZ \d\d)(\d{3})", lambda m: f"{m[1]}{int(m[2]) - 10:03d}", text
    )
    assert starts and dates
    (tmp_path / "UFGA8201.MZX").write_text(text, encoding="latin-1")
    experiment = Experiment.from_filex(tmp_path / "UFGA8201.MZX")
    with pytest.raises(ValueError, match=r"error 30 in the weather data"):
        Session("Y").run(experiment, 1, **ufga_inputs(folder))


@pytest.mark.parametrize("title", ["$WEATHER", "*WEATHER"])
def test_a_forecast_with_the_weather_generator_reads_dates_of_five_digits(title, tmp_path):
    # The input module looks for the number of digits of the dates in the file that WTHER names,
    # here that of the climate, which has no dates: IPWTH reads the observed weather with five
    # digits, whatever it has. A file with dates of seven digits stops DSSAT-CSM on the first day
    # ("Weather record not found for YR DOY: 1987  56" in WARNING.OUT, and exit code 99).
    folder = "ufga8201_forecast_ws"
    text = (SEASONS / "UFGA8701.WTH").read_text(encoding="latin-1")
    text = text.replace("*WEATHER", title, 1).replace("@DATE", "@  DATE", 1)
    text, records = re.subn(r"(?m)^(87\d{3} )", r"19\1", text)
    assert records == 365
    (tmp_path / "UFGA8701.WTH").write_text(text, encoding="latin-1")
    inputs = ufga_inputs(folder) | {"weather": Weather.from_wth(tmp_path / "UFGA8701.WTH")}
    experiment = Experiment.from_filex(DATA / folder / "UFGA8201.MZX")
    with pytest.raises(ValueError, match=r"Weather record not found for YR DOY: 1987 +56"):
        Session("Y").run(experiment, 1, **inputs)


def test_dssat_example_as_it_is_matches_dssat():
    # CAPE2002.FCX as DSSAT runs it, with the CENTURY organic matter: the 108 members of the
    # three forecasts, every value of Summary.OUT.
    results = cape_summary("cape2002_forecast")
    assert [result.run for result in results] == list(range(1, 109))
    assert summary_differences("cape2002_forecast", results) == []


# The July forecast over 2010 to 2019 with CENTURY.
CENTURY_DAILY = ["PlantGro.OUT", "SoilWat.OUT", "SoilNi.OUT"]


@pytest.mark.parametrize("name", CENTURY_DAILY)
def test_every_day_of_dssat_example_matches_dssat(name):
    results = cape("cape2002_forecast_daily")
    found = daily_differences("cape2002_forecast_daily", name, results)
    assert found == []


def test_the_reports_and_messages_of_dssat_example_match_dssat():
    # Summary.OUT and WARNING.OUT of the July forecast over 2010 to 2019 with CENTURY: the
    # photosynthesis method changed once, the radiation below 1 MJ/m2 of the season's weather
    # (IPWTH, first member) and of the ensemble's (WTHINIT, the member of 2015).
    folder = "cape2002_forecast_daily"
    results = cape(folder)
    assert summary_differences(folder, results) == []
    assert message_differences(folder, results) == {}


# ----------------------------------------------------------------------------------------------
# The module and the run control


def test_the_forecast_date_is_read_from_the_simulation_controls():
    experiment = Experiment.from_filex(CAPE / "CAPE2002.FCX")
    dates = [experiment.simulation_control(n).simdates.fodat for n in (1, 2, 3)]
    assert dates == [date(2020, 6, 1), date(2020, 7, 1), date(2020, 8, 1)]
    session = Session("Y")
    branches = Experiment.from_filex(DATA / "cape2002_forecast_g_branches" / "CAPE2002.FCX")
    session.run(branches, 2, weather=cape_weather(), **wheat())
    assert session.control.fodat == -99  # missing: IPSIM's -99


def test_a_blank_forecast_date_is_a_date_of_zero(tmp_path):
    text = (CAPE / "CAPE2002.FCX").read_text(encoding="latin-1")
    line = next(line for line in text.splitlines() if line.startswith(" 1 SI"))
    path = tmp_path / "CAPE2002.FCX"
    path.write_text(text.replace(line, line.replace("2020153", " " * 7)), encoding="latin-1")
    simdates = Experiment.from_filex(path).simulation_control(1).simdates
    assert (simdates.fodat, simdates.foday) == (None, 0)
    copy = tmp_path / "COPY2002.FCX"
    Experiment.from_filex(path).to_filex(copy)
    simdates = Experiment.from_filex(copy).simulation_control(1).simdates
    assert (simdates.fodat, simdates.foday) == (None, 0)
    # FORCST stops: the date is before the start of the simulation
    with pytest.raises(ValueError, match="before the start of the simulation"):
        Session("Y").run(Experiment.from_filex(path), 1, weather=cape_weather(), **wheat())


def test_incdat_keeps_dates_of_five_digits():
    # INCDAT does not expand a two-digit year: the day after 20229 is 20230, and the day
    # after the last of 1999 written with two digits is the first of the year 100.
    assert incdat(20229, 1) == 20230
    assert incdat(99365, 1) == 100001
    assert incdat(2020001, -1) == 2019365
    assert incdat(2019365, 61) == 2020061


def test_the_ensemble_takes_the_days_after_the_forecast_date():
    # From the forecast date, the day of the year of the member; then the day after the day
    # before: a member of a leap year takes the weather of one calendar day earlier.
    module = Forecast()
    module.forecast_date, module.fcount, module.ens_year_first = 2021060, 10, 1984
    control = Control(rnmode="Y", endyrs=2)
    v = WeatherVars()
    assert module.retrieve(2021060, control, v) == 1985060
    assert module.retrieve(2021061, control, v) == 1985061
    module.fyrdoy_y = 1985365
    assert module.retrieve(2021062, control, v) == 1986001
    module.fyrdoy_y = 1984365
    assert module.retrieve(2021062, control, v) == 1984366


def test_several_forecasts_in_one_session():
    # simulate_treatments with rnmode="Y" runs the forecasts as the batch file does.
    folder = DATA / "ufga8201_forecast_g"
    results = simulate_treatments(
        Experiment.from_filex(folder / "UFGA8201.MZX"),
        [1, 4],
        weather=Weather.from_wth(SEASONS / "UFGA8401.WTH"),
        generated=Weather.from_wth(INPUTS / "UFGA8201.WTG", folder / "UFGA8301.WTG"),
        soil=maize()["soil"],
        genotypes={"MZ": (maize()["cultivar"], maize()["ecotype"], maize()["species"])},
        outputs=["Summary.OUT"],
        rnmode="Y",
    )
    assert summary_differences("ufga8201_forecast_g", results) == []


def test_simulate_forecast_needs_its_weather():
    experiment = Experiment.from_filex(DATA / "ufga8201_forecast_g" / "UFGA8201.MZX")
    with pytest.raises(ValueError, match="generated"):
        simulate_forecast(experiment, 1, weather=Weather.from_wth(SEASONS / "UFGA8401.WTH"),
                          **maize())  # fmt: skip
    members = simulate_forecast(
        experiment,
        1,
        weather=Weather.from_wth(SEASONS / "UFGA8401.WTH"),
        generated=Weather.from_wth(
            INPUTS / "UFGA8201.WTG", DATA / "ufga8201_forecast_g" / "UFGA8301.WTG"
        ),
        **maize(),
    )
    assert [(m.run, m.repno) for m in members] == [(1, 1), (2, 2)]
