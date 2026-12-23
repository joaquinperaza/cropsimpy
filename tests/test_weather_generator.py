"""Generated weather and the messages of the weather module, against DSSAT-CSM v4.8.6.4.

The simulation option ``WTHER`` chooses where the weather comes from: ``W`` generates it with
the WGEN parameters of a climate file (``.CLI``), ``S`` with the parameters that SIMMETEO
derives from its monthly means, ``G`` reads a file of weather generated beforehand (``.WTG``)
and ``M`` a file of measured weather. DSSAT-CSM ran variants of the experiments of ``inputs/``
with each of them, a seasonal run of three seasons with ``W`` and one with ``S``, and the
reference runs of weather files with missing or wrong records again, to keep their warnings
and notes. Every day and every column of the daily files that a folder keeps is compared at
the precision DSSAT printed, with the end-of-season results; the warnings and notes of the
weather routines in ``WARNING.OUT`` and ``INFO.OUT`` are compared line by line. See the section
"Generated weather and the messages of the weather module" of ``tests/data/README.md``.
"""

import gzip
import os
import struct
from dataclasses import dataclass, field
from datetime import timedelta
from functools import cache
from pathlib import Path

import pytest
from conftest import DATA, INPUTS, differences, printed_tolerance, read_summary

from cropsimpy.core.control import Control
from cropsimpy.core.dates import from_yrdoy, to_yrdoy
from cropsimpy.core.messages import Message, MessageLog, collect, message_path
from cropsimpy.core.simulation import SimulationResult, simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.out import read_messages, read_out_text
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather import Climate, Weather
from cropsimpy.weather.co2 import Co2Val
from cropsimpy.weather.ipwth import daily_weather_check
from cropsimpy.weather.weathr import Weathr
from cropsimpy.weather.wgen import randn, wgenin
from cropsimpy.weather.wthmod import WthMod

# Daily output files of DSSAT and the lists of records that cropsimpy gives for them
ATTRIBUTES = {
    "Weather.OUT": "weather",
    "PlantGro.OUT": "daily",
    "PlantN.OUT": "plant_n",
    "SoilWat.OUT": "soil_water",
    "ET.OUT": "et",
    "SoilNi.OUT": "soil_n",
    "SoilTemp.OUT": "soil_temperature",
}
# The routines of the weather module, and the input module's note on the weather file
WEATHER_ROUTINES = {"MAKEFW", "IPWTH", "WTHINIT", "WEATHR", "WGEN", "WTHMOD", "CO2VAL"}
GENOTYPE = {"WHX": "WHCER048", "BAX": "BACER048", "MZX": "MZCER048"}
SOIL = {"WHX": "SOIL.SOL", "BAX": "IB.SOL", "MZX": "MZ.SOL"}


@dataclass
class Run:
    """A reference run: a treatment of an experiment file, with its weather or its climate."""

    folder: str  # under tests/data
    filex: str  # in the folder, or in tests/data/inputs
    treatment: int
    climate: str | None = None  # .CLI file in tests/data/inputs
    weather: tuple[str, ...] = ()  # weather files, in the folder or in tests/data/inputs
    messages: str | None = None  # folder of WARNING.OUT and INFO.OUT, if not the run's
    known: dict[str, list[str]] = field(default_factory=dict)

    @property
    def path(self) -> Path:
        return DATA / self.folder


def first_of(folder: Path, name: str) -> Path:
    return folder / name if (folder / name).exists() else INPUTS / name


RUNS = [
    # Maize at Gainesville with the climate of the station: WGEN, SIMMETEO, and a file of
    # weather generated beforehand.
    Run("ufga8201_wther_w_trt1", "UFGA8201.MZX", 1, climate="UFGA.CLI"),
    Run("ufga8201_wther_s_trt1", "UFGA8201.MZX", 1, climate="UFGA.CLI"),
    Run("ufga8201_wther_g_trt1", "UFGA8201.MZX", 1, weather=("UFGA8201.WTG",)),
    # Wheat at Ashland with the climate of Rothamsted (WGEN: radiation below 1 MJ/m2 in
    # winter) and of Tillabery, Niger (SIMMETEO: no annual temperature, dry months).
    Run("ksas8101_wther_w_roro_trt3", "KSAS8101.WHX", 3, climate="RORO.CLI"),
    Run(
        "ksas8101_wther_s_nitl_trt3",
        "KSAS8101.WHX",
        3,
        climate="NITL.CLI",
        # The crop never flowers: the productivity of the grain that CSCER sends to Summary.OUT
        # is 0, which OPSUM prints as -99.
    ),
    # Barley at Breda with the climate of Chitedze, Malawi: the southern hemisphere.
    Run("iebr8201_wther_w_mwcz_trt1", "IEBR8201.BAX", 1, climate="MWCZ.CLI"),
    # Weather files with records that DSSAT-CSM warns about: no annual temperature, a
    # latitude that is not a number, a repeated record, equal temperatures, radiation below
    # 0.1 MJ/m2, and a record with errors, which ends the season; records out of order.
    Run("ufga8201_wx_messages_trt1", "UFGA8201.MZX", 1, weather=("UFGA8201.WTH",)),
    Run("ufga8201_wx_nonseq_trt1", "UFGA8201.MZX", 1, weather=("UFGA8201.WTH",)),
]
BY_FOLDER = {run.folder: run for run in RUNS}

# Reference runs of other tests, run again to keep their warnings and notes
# (weather_messages/<folder>/).
MESSAGE_RUNS = [
    Run("ufga8201_trt1", "UFGA8201.MZX", 1, weather=("UFGA8201.WTH",)),
    Run("ufga8201_wx_gap_before_trt1", "UFGA8201.MZX", 1, weather=("UFGA8201.WTH",)),
    Run("ufga8201_wx_bad_before_trt1", "UFGA8201.MZX", 1, weather=("UFGA8201.WTH",)),
    Run("ufga8201_wx_late_start_trt1", "UFGA8201.MZX", 1, weather=("UFGA8201.WTH",)),
    Run("ufga8201_wx_gap_mid_trt1", "UFGA8201.MZX", 1, weather=("UFGA8201.WTH",)),
    Run("ufga8201_wx_bad_last_trt1", "UFGA8201.MZX", 1, weather=("UFGA8201.WTH",)),
    Run("gagr0201_trt2", "GAGR0201.MZX", 2, weather=("GAGR9626.WTH",)),
    Run("ufga8201_emsc_env_trt4", "UFGA8201.MZX", 4, weather=("EMSC1801.WTH",)),
    Run("ksas8101_co2_w_trt3", "KSAS8101.WHX", 3, weather=("KSCW8101.WTH", "KSCW8201.WTH")),
]
for _run in MESSAGE_RUNS:
    _run.messages = f"weather_messages/{_run.folder}"


def arguments(run: Run) -> dict:
    """Return the arguments of ``simulate`` for a run."""
    experiment = Experiment.from_filex(first_of(run.path, run.filex))
    level = experiment.treatment(run.treatment)
    kind = run.filex[-3:]
    cultivar = Cultivar.from_cul(
        INPUTS / f"{GENOTYPE[kind]}.CUL", experiment.cultivar(level.cu).ingeno
    )
    values = {
        "experiment": experiment,
        "treatment": run.treatment,
        "soil": Soil.from_sol(INPUTS / SOIL[kind], experiment.field(level.fl).id_soil),
        "cultivar": cultivar,
        "ecotype": Ecotype.from_eco(INPUTS / f"{GENOTYPE[kind]}.ECO", cultivar.eco),
        "species": Species.from_spe(INPUTS / f"{GENOTYPE[kind]}.SPE"),
    }
    if run.climate:
        values["climate"] = Climate.from_cli(INPUTS / run.climate)
    if run.weather:
        # The paths as the messages give them, relative to the working directory: DSSAT-CSM
        # cuts the path of a file to its 78 first characters.
        paths = [os.path.relpath(first_of(run.path, name)) for name in run.weather]
        values["weather"] = Weather.from_wth(*paths)
    return values


def result(run: Run) -> SimulationResult:
    return _result(run.folder)


@cache
def _result(folder: str) -> SimulationResult:
    return simulate(**arguments({run.folder: run for run in RUNS + MESSAGE_RUNS}[folder]))


def daily_files():
    return [
        pytest.param(run, name, id=f"{run.folder}-{name}")
        for run in RUNS
        for name in ATTRIBUTES
        if (run.path / name).exists()
    ]


@pytest.mark.parametrize(("run", "name"), daily_files())
def test_every_day_and_column_of_the_daily_files_matches_dssat(run, name):
    ((_, _, codes, expected),) = read_out_text(run.path / name)
    simulated = getattr(result(run), ATTRIBUTES[name])
    assert len(simulated) == len(expected)
    # The columns that the options turn on in DSSAT, and no others, in its order.
    assert list(simulated[0]) == codes
    found = differences(expected, simulated, codes)
    assert [line.partition(":")[0] for line in found] == run.known.get(name, []), (
        f"{len(found)} differences:\n" + "\n".join(found[:20])
    )


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
def test_season_results_match_dssat_summary(run):
    expected = read_summary(run.path / "Summary.OUT")
    summary = result(run).summary
    assert [code for code in expected if code not in summary and code != "TRNO"] == []
    found = [
        code
        for code, printed in expected.items()
        if code in summary and abs(summary[code] - float(printed)) > printed_tolerance(printed)
    ]
    assert found == run.known.get("Summary.OUT", []), [
        (code, expected[code], summary[code]) for code in found
    ]


# ----------------------------------------------------------------------------------------------
# The warnings and notes of the weather module


def _file_name(line: str) -> str:
    """A line that names a file, with the file's name only.

    DSSAT-CSM gives the path where it found a file, cropsimpy the path it was read from.
    """
    for extension in (".WTH", ".WTG", ".CLI", ".WDA"):
        if line.upper().endswith(extension):
            words = line.split(" ")
            words[-1] = os.path.basename(words[-1])
            return " ".join(words)
    return line


def weather_messages(messages: list[Message]) -> list[tuple]:
    return [
        (m.kind, m.errkey, m.yrdoy, m.run, [_file_name(line) for line in m.lines])
        for m in messages
        if m.errkey in WEATHER_ROUTINES
    ]


@pytest.mark.parametrize(
    "run",
    [run for run in RUNS if (run.path / "WARNING.OUT").exists()] + MESSAGE_RUNS,
    ids=lambda run: run.folder,
)
def test_the_messages_of_the_weather_module_match_dssat(run):
    folder = DATA / (run.messages or run.folder)
    simulated = weather_messages(result(run).messages)
    for kind in ("WARNING", "INFO"):
        expected = weather_messages(read_messages(folder / f"{kind}.OUT"))
        assert [m for m in simulated if m[0] == kind] == expected, kind


def test_deep_checkout_keeps_the_weather_filename_in_message_fields(tmp_path, monkeypatch):
    folder = tmp_path / ("x" * 80)
    folder.mkdir()
    monkeypatch.chdir(folder)
    assert message_path("data/KSAS8101.WTH") == "data/KSAS8101.WTH"
    assert message_path(str(folder / "data" / "KSAS8101.WTH")) == str(Path("data/KSAS8101.WTH"))
    path = str(folder / ("y" * 80) / "CO2048.WDA")
    assert message_path(path, 76) == "CO2048.WDA"


def test_the_messages_give_the_file_and_the_line_of_a_record():
    # DSSAT-CSM gives the path where it found the file (here, the folder where it ran), and
    # cropsimpy the path it was read from.
    run = BY_FOLDER["ufga8201_wx_messages_trt1"]
    messages = [m for m in result(run).messages if m.kind == "WARNING" and m.errkey == "IPWTH"]
    srad = next(m for m in messages if m.lines[0] == "Warning: SRAD < 1 MJ.m-2.d-1.")
    assert Path(srad.lines[1]).resolve() == (run.path / "UFGA8201.WTH").resolve()
    assert srad.lines[2:] == ["Line      103", "SRAD =   0.80 MJ.m-2.d-1"]
    assert srad.yrdoy == 1982098


def test_a_record_with_errors_ends_the_season_and_weather_out_prints_it():
    # Day 130 has TMAX below TMIN: the season ends that day. WEATHR returns before it
    # computes the weather of the day, and OPWEATH writes its variables, which hold the
    # record: the dew point and the wind as the file gives them (missing), the rest those of
    # the day before.
    weather = result(BY_FOLDER["ufga8201_wx_messages_trt1"]).weather
    last, before = weather[-1], weather[-2]
    assert (last["DOY"], last["TMXD"], last["TMND"], last["SRAD"]) == (130, 12.0, 13.3, 26.3)
    assert (last["TDWD"], last["WDSD"]) == (-99.0, -99.0)
    assert (last["TAVD"], last["DAYLD"], last["CPRED"]) == (
        before["TAVD"],
        before["DAYLD"],
        before["CPRED"],
    )


def test_records_out_of_order_end_the_season_before_its_first_day():
    simulated = result(BY_FOLDER["ufga8201_wx_nonseq_trt1"])
    assert simulated.weather == []
    last = [m for m in simulated.messages if m.errkey == "IPWTH"][-1]
    assert (last.yrdoy, last.lines[0]) == (1982056, "Non-sequential data in file:  1982  80")


# ----------------------------------------------------------------------------------------------
# Seasonal runs: the generator goes on from season to season


SEASONAL = [
    pytest.param("ufga8201_seasonal_w", "UFGA8201.SNX", "UFGA.CLI", id="ufga8201-W"),
    pytest.param("dtcm0301_seasonal_s", "DTCM0301.SNX", "DTCM.CLI", id="dtcm0301-S"),
]


# The variables that the generator gives, and PAR, which WEATHR derives from the radiation
GENERATED = ("srad", "tmax", "tmin", "rain", "par")


def seasons(folder: str, filex: str, cli: str, reseed: bool = False, bits: dict | None = None):
    """Drive the weather module over the seasons of a seasonal run, as CSM.for does.

    The run mode is N; each season is a run (RUN and MULTI 1, 2, 3) that starts on the date
    of the first season moved to its year. ``reseed`` builds the module again every season,
    which sets the seeds of the generator again. Returns DSSAT's tables and cropsimpy's
    records, by season. ``bits`` receives the weather of each day as single-precision bits,
    by run and date.
    """
    experiment = Experiment.from_filex(DATA / folder / filex)
    controls = experiment.simulation_control(1)
    tables = read_out_text(DATA / folder / "Weather.OUT")
    control = Control(rnmode="N", nyrs=len(tables))
    climate = Climate.from_cli(INPUTS / cli)
    out = []
    weathr = None
    yr, isim = divmod(to_yrdoy(controls.general.sdate), 1000)
    for multi, (run, _, codes, expected) in enumerate(tables, start=1):
        # As a new run would start, with MULTI 1, when the module is built again.
        control.run, control.multi, control.endyrs = run, 1 if reseed else multi, multi
        control.repno = 1
        start = from_yrdoy((yr + multi - 1) * 1000 + isim)
        control.yrsim = control.yrdoy = to_yrdoy(start)
        control.das = 0
        if weathr is None or reseed:
            weathr = Weathr(
                None, WthMod(None), Co2Val(controls.options.co2), climate=climate,
                mewth=controls.methods.wther, rseed1=controls.general.rseed, control=control,
            )  # fmt: skip
        weathr.seasinit(start)
        records = []
        for das in range(1, len(expected) + 1):
            day = start + timedelta(days=das - 1)
            control.yrdoy, control.das = to_yrdoy(day), das
            values = weathr.rate(day)
            if bits is not None:
                bits[run, to_yrdoy(day)] = tuple(
                    struct.pack(">f", getattr(values, name)).hex().upper() for name in GENERATED
                )
            records.append(weathr.daily_output(to_yrdoy(day), das))
        out.append((codes, expected, records))
    return out


@pytest.mark.parametrize(("folder", "filex", "cli"), SEASONAL)
def test_the_weather_of_every_season_of_a_seasonal_run_matches_dssat(folder, filex, cli):
    found = []
    for codes, expected, records in seasons(folder, filex, cli):
        assert len(expected) > 100
        found += differences(expected, records, codes)
    assert found == []


@pytest.mark.parametrize(("folder", "filex", "cli"), SEASONAL)
def test_the_generated_weather_has_the_bits_of_dssat(folder, filex, cli):
    # A build of DSSAT-CSM whose WEATHR writes, at the end of its rates, the run, the date and
    # SRAD, TMAX, TMIN, RAIN and PAR in hexadecimal, ran the experiment of the folder. The
    # printed weather hides the last bits, and the crop models follow them: WGEN and SIMMETEO
    # take their logarithms, exponentials, powers and trigonometric functions from the
    # mathematical library of the executable, not those of Python rounded to single precision
    lines = gzip.decompress((DATA / folder / "weather_bits.txt.gz").read_bytes()).decode()
    expected = {
        (int(run), int(day)): tuple(cells)
        for run, day, *cells in map(str.split, lines.splitlines())
    }
    generated = {}
    seasons(folder, filex, cli, bits=generated)
    assert len(expected) > 390
    assert generated.keys() == expected.keys()
    different = {
        key: (expected[key], generated[key]) for key in expected if generated[key] != expected[key]
    }
    assert different == {}


@pytest.mark.parametrize(("folder", "filex", "cli"), SEASONAL)
def test_the_seeds_are_not_set_again_in_the_next_seasons(folder, filex, cli):
    # The first season is the same, the others differ: their weather follows from the state
    # of the generator at the end of the season before.
    seasonal = seasons(folder, filex, cli, reseed=True)
    first, *others = (
        differences(expected, records, codes) for codes, expected, records in seasonal
    )
    assert first == []
    assert all(len(found) > 50 for found in others)


def test_the_seasonal_run_writes_its_note_on_the_weather_file_once():
    messages = read_messages(DATA / "ufga8201_seasonal_w" / "INFO.OUT")
    assert [m.run for m in messages if m.errkey == "ENDRUN"] == [1, 2, 3]
    assert [(m.errkey, m.yrdoy) for m in messages if m.errkey in WEATHER_ROUTINES] == [
        ("MAKEFW", 0)
    ]


# ----------------------------------------------------------------------------------------------
# The method of the weather, and its inputs


def test_a_method_that_dssat_does_not_know_is_an_error():
    values = arguments(BY_FOLDER["ufga8201_wther_w_trt1"])
    values["experiment"].simulation_control(1).methods.wther = "X"
    with pytest.raises(ValueError, match="WTHER must be M, G, S or W"):
        simulate(**values)


def test_the_input_that_the_method_needs_must_be_given():
    values = arguments(BY_FOLDER["ufga8201_wther_w_trt1"])
    climate = values.pop("climate")
    with pytest.raises(ValueError, match="climate"):
        simulate(**values)
    values["experiment"].simulation_control(1).methods.wther = "M"
    with pytest.raises(ValueError, match="`weather`"):
        simulate(**values, climate=climate)


def test_generated_weather_ignores_the_weather_given():
    values = arguments(BY_FOLDER["ufga8201_wther_w_trt1"])
    weather = Weather.from_wth(INPUTS / "UFGA8201.WTH")
    assert (
        simulate(**values, weather=weather).weather
        == result(BY_FOLDER["ufga8201_wther_w_trt1"]).weather
    )


def test_the_generated_weather_follows_the_seed():
    values = arguments(BY_FOLDER["ufga8201_wther_w_trt1"])
    values["experiment"].simulation_control(1).general.rseed = 1234
    other = simulate(**values, outputs=["Weather.OUT"]).weather
    same = result(BY_FOLDER["ufga8201_wther_w_trt1"]).weather
    assert [day["SRAD"] for day in other] != [day["SRAD"] for day in same]


# ----------------------------------------------------------------------------------------------
# The generator


def test_the_random_numbers_of_wgen():
    # RANDN with the seeds that WGEN sets from RSEED = 2150: the seeds are multiplied by 3 and
    # carried, and the number is made of their digits, (((450*.001+82)*.01+748)*.001+96)*.01,
    # in single precision.
    rseed = [0, 2150, 7692, 2456, 3765]
    assert randn(rseed) == pytest.approx(0.967488245, abs=1e-7)
    assert rseed == [0, 450, 82, 748, 96]
    numbers = [randn(rseed) for _ in range(1000)]
    assert all(0.0 < number < 1.0 for number in numbers)
    assert 0.45 < sum(numbers) / len(numbers) < 0.55


def test_wgen_needs_the_wgen_parameters_of_the_climate():
    climate = Climate.from_cli(INPUTS / "NITL.CLI")  # monthly means only
    with pytest.raises(ValueError, match="no WGEN parameters"):
        wgenin(climate)
    climate = Climate.from_cli(INPUTS / "UFGA.CLI")
    climate.wgen[3].xdmn = None
    with pytest.raises(ValueError, match="missing"):
        wgenin(climate)


# ----------------------------------------------------------------------------------------------
# Climate files


def test_a_climate_file_is_read_by_its_headers():
    climate = Climate.from_cli(INPUTS / "UFGA.CLI")
    assert (climate.insi, climate.lat, climate.long, climate.elev) == ("UFGA", 29.63, -82.37, 10)
    assert (climate.tav, climate.amp, climate.refht, climate.wndht) == (20.9, 13.0, 2.0, 3.0)
    assert (climate.start, climate.durn, climate.source) == (1958, 49, "Calculated_from_daily_data")
    assert (climate.gsst, climate.gsdu, climate.title) == (1, 365, "Gainesville,Florida,USA")
    assert len(climate.monthly) == len(climate.wgen) == 12
    january = climate.monthly[0]
    assert (january.mth, january.samn, january.rtot, january.shmn, january.amth) == (
        1, 10.9, 84.0, None, 0.25,
    )  # fmt: skip
    december = climate.wgen[11]
    assert (december.mth, december.sdmn, december.alpha, december.pdw, december.rnum) == (
        12, 10.5, 0.439, 0.195, 7.4,
    )  # fmt: skip
    assert climate.other.startswith("*RANGE CHECK VALUES")


def test_climate_files_of_other_layouts():
    # RORO: "@MONTH" for the month and a station code that is not the file's; EBAF-like
    # headers in lower case are read as their upper case; NITL: ".2" and no WGEN section.
    roro = Climate.from_cli(INPUTS / "RORO.CLI")
    assert (roro.insi, roro.monthly[0].mth, roro.refht) == ("ROR1", 1, 0.0)
    nitl = Climate.from_cli(INPUTS / "NITL.CLI")
    assert (nitl.tav, nitl.amp, nitl.wgen, nitl.monthly[2].rnum) == (0.0, 0.0, [], 0.2)
    mwcz = Climate.from_cli(INPUTS / "MWCZ.CLI")
    assert mwcz.lat == -13.98


@pytest.mark.parametrize("name", ["UFGA.CLI", "RORO.CLI", "NITL.CLI", "MWCZ.CLI", "DTCM.CLI"])
def test_cli_and_json_round_trips(tmp_path, name):
    climate = Climate.from_cli(INPUTS / name)
    path = tmp_path / name
    text = climate.to_cli(path)
    assert path.read_text(encoding="utf-8") == text
    assert Climate.from_cli(path) == climate
    assert Climate.from_json(climate.to_json()) == climate


def test_the_climate_file_is_written_in_the_columns_dssat_reads():
    lines = Climate.from_cli(INPUTS / "UFGA.CLI").to_cli().splitlines()
    original = (INPUTS / "UFGA.CLI").read_text().splitlines()
    assert lines[2:4] == original[2:4]  # (6X,2F9.0,F6.0,2F6.0)
    assert lines[11] == original[11]  # (I6,5(1X,F5.0)) and the rest
    wgen = lines.index("*WGEN PARAMETERS")
    start = original.index("*WGEN PARAMETERS")
    assert lines[wgen + 1 : wgen + 14] == original[start + 1 : start + 14]  # (I6,14(1X,F5.0))


def test_a_climate_value_that_does_not_fit_is_an_error():
    climate = Climate.from_cli(INPUTS / "UFGA.CLI")
    climate.wgen[0].sdmn = 123456.0
    with pytest.raises(ValueError, match="does not fit"):
        climate.to_cli()


# ----------------------------------------------------------------------------------------------
# The reader of WARNING.OUT and INFO.OUT


def test_read_messages_gives_each_message_with_its_routine_date_and_run():
    warnings = read_messages(DATA / "ufga8201_wx_messages_trt1" / "WARNING.OUT")
    assert {m.kind for m in warnings} == {"WARNING"}
    first = warnings[0]
    assert (first.errkey, first.yrdoy, first.run) == ("IPSOIL", 0, 1)  # written without a date
    error = next(m for m in warnings if m.lines and m.lines[0] == "Error in weather data:")
    assert (error.errkey, error.yrdoy) == ("IPWTH", 1982130)
    assert error.lines == [
        "Error in weather data:",
        "UFGA8201.WTH",
        "Line  136",
        "SRAD =  26.30 MJ.m-2.d-1",
        "TMAX =  12.00 oC",
        "TMIN =  13.30 oC",
        "RAIN =   0.00 mm",
        "This run will stop.",
    ]
    notes = read_messages(DATA / "ufga8201_wther_w_trt1" / "INFO.OUT")
    assert notes[0].kind == "INFO"
    assert [m.errkey for m in notes][:2] == ["MAKEFW", "CSM"]
    assert notes[-1].lines == ["Normal end of run        1"]


def test_read_messages_refuses_other_files():
    with pytest.raises(ValueError, match="not a WARNING.OUT"):
        read_messages(DATA / "ufga8201_wther_w_trt1" / "Weather.OUT")


def test_the_dates_of_the_messages_follow_the_simulation():
    log = MessageLog(Control(yrdoy=1982100))
    with collect(log):
        srad, yrend = daily_weather_check(
            log.control, "IPWTH ", "TEST.WTH", 0.0, 7, 0.5, 20.0, 10.0, 1982100
        )
    assert (srad, yrend) == (0.5, -99)
    assert [(m.errkey, m.yrdoy, m.lines[2]) for m in log.messages] == [
        ("IPWTH", 1982100, "Line        7")
    ]
