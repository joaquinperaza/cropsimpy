"""The identifiers and the site of a run in ``Summary.OUT``, against DSSAT-CSM v4.8.6.4.

A line of ``Summary.OUT`` starts with the run, the treatment, the rotation, the option and the
replication, the crop and its model, the experiment, the treatment's name, the field, the
weather station and its year, the soil, and the latitude, longitude and elevation of the field
or of the weather station (``RUNNO`` to ``ELEV``). They are compared, value by value and as the
text of the line, with the ``Summary.OUT`` files of the reference runs: single runs of wheat,
barley, maize and a fallow, generated weather (``WTHER = W`` and ``S``) and weather generated
beforehand (``.WTG``), a treatment of each experiment of DSSAT (whose fields have coordinates
or not, and whose weather files write them in many ways), seasonal runs, a sequence, a session
of several treatments and forecasts. See the section "The site of a run in Summary.OUT" of
``tests/data/README.md``.
"""

from dataclasses import dataclass

import pytest
from conftest import DATA, INPUTS, arguments
from test_forecast import cape_summary, ufga
from test_runs import (
    ebaf1101,
    ksas8101_session,
    roro7401,
    roro7401_generated,
    snx,
    ufga8201_seasons,
)

from cropsimpy.core.simulation import SimulationResult, simulate
from cropsimpy.crops.summary import SITE_CODES, SiteData, Summary, site_text
from cropsimpy.io.out import read_summary_text
from cropsimpy.management.experiment import Experiment
from cropsimpy.weather.climate import Climate
from cropsimpy.weather.weather import Weather

KSAS = ("KSAS8101.WTH", "KSAS8201.WTH")
IEBR = ("IEBR8201.WTH", "IEBR8301.WTH")
UFGA = ("UFGA8201.WTH",)


@dataclass(frozen=True)
class Run:
    folder: str  # under tests/data: the experiment file and DSSAT's Summary.OUT
    filex: str
    treatment: int
    weather: tuple[str, ...]
    soil_file: str
    genotype: str
    run: int = 1  # the number of the run in DSSAT's session (its line of Summary.OUT)
    climate: str | None = None  # the climate file of generated weather


SINGLE_RUNS = [
    # Wheat and barley: the fields have no coordinates; those of the weather files
    Run("ksas8101_trt3", "KSAS8101.WHX", 3, KSAS, "SOIL.SOL", "WHCER048"),
    Run("iebr8201_trt3", "IEBR8201.BAX", 3, IEBR, "IB.SOL", "BACER048"),
    # Maize: the field has coordinates (latitude and longitude swapped in the experiment file)
    Run("ufga8201_trt4", "UFGA8201.MZX", 4, UFGA, "MZ.SOL", "MZCER048"),
    # A fallow (model CRGRO048)
    Run("ebpl8501_fallow_g_trt4", "EBPL8501.MZX", 4, ("EBCH8401.WTH", "EBCH8501.WTH"),
        "MZ.SOL", "MZCER048"),
    # Generated weather: the station is the climate file; the coordinates of the field...
    Run("ufga8201_wther_w_trt1", "UFGA8201.MZX", 1, UFGA, "MZ.SOL", "MZCER048",
        climate="UFGA.CLI"),
    Run("ufga8201_wther_s_trt1", "UFGA8201.MZX", 1, UFGA, "MZ.SOL", "MZCER048",
        climate="UFGA.CLI"),
    # ... or those of the climate file (F9.4 and F6.0), when the field has none
    Run("ksas8101_wther_s_nitl_trt3", "KSAS8101.WHX", 3, KSAS, "SOIL.SOL", "WHCER048",
        climate="NITL.CLI"),
    Run("iebr8201_wther_w_mwcz_trt1", "IEBR8201.BAX", 1, IEBR, "IB.SOL", "BACER048",
        climate="MWCZ.CLI"),
    # Weather generated beforehand: the .WTG file is the station
    Run("ufga8201_wther_g_trt1", "UFGA8201.MZX", 1, ("UFGA8201.WTG",), "MZ.SOL", "MZCER048"),
]  # fmt: skip

# A treatment of each experiment that cropsimpy runs, from the run of the whole experiment
# (mode A): the coordinates and elevations of their weather files are written in many ways
# (21.00, -109.0, an elevation of 0 and of -99), and two fields have -99 for coordinates.
EXPERIMENTS = [
    Run("ufga8201_experiment", "UFGA8201.MZX", 6, UFGA, "MZ.SOL", "MZCER048", 6),
    Run("brpi0202_experiment", "BRPI0202.MZX", 8, ("BRPI0201.WTH",), "MZ.SOL", "MZCER048", 8),
    Run("flsc8101_experiment", "FLSC8101.MZX", 2, ("FLSC8101.WTH",), "MZ.SOL", "MZCER048", 2),
    Run("ibwa8301_experiment", "IBWA8301.MZX", 6, ("IBWA8302.WTH",), "MZ.SOL", "MZCER048", 6),
    Run("iuaf9901_experiment", "IUAF9901.MZX", 4, ("IUAF9901.WTH",), "MZ.SOL", "MZCER048", 4),
    Run("siaz9501_experiment", "SIAZ9501.MZX", 8, ("SIAZ9501.WTH",), "MZ.SOL", "MZCER048", 8),
    Run("siaz9601_experiment", "SIAZ9601.MZX", 9, ("SIAZ9601.WTH",), "MZ.SOL", "MZCER048", 9),
    Run("ebpl8501_experiment", "EBPL8501.MZX", 2, ("EBCH8401.WTH", "EBCH8501.WTH"), "MZ.SOL",
        "MZCER048", 2),
    Run("gagr0201_experiment", "GAGR0201.MZX", 6, ("GAGR9626.WTH",), "MZ.SOL", "MZCER048", 6),
    Run("ksas8101_experiment", "KSAS8101.WHX", 6, KSAS, "SOIL.SOL", "WHCER048", 6),
    Run("swsw7501_experiment", "SWSW7501.WHX", 14, ("SWSW7501.WTH",), "SOIL.SOL", "WHCER048",
        14),
    Run("roro7401_experiment", "RORO7401.WHX", 8, ("RORO7401.WTH", "RORO7501.WTH"), "SOIL.SOL",
        "WHCER048", 8),
    Run("iebr8201_experiment", "IEBR8201.BAX", 4, IEBR, "IB.SOL", "BACER048", 4),
    Run("mtbo7701_experiment", "MTBO7701.BAX", 9, ("MTBO7701.WTH",), "IB.SOL", "BACER048", 9),
]  # fmt: skip


def simulated(run: Run) -> SimulationResult:
    values = arguments(
        DATA / run.folder / run.filex, run.treatment, run.weather, run.soil_file, run.genotype
    )
    if run.climate is not None:
        values["climate"] = Climate.from_cli(INPUTS / run.climate)
    return simulate(**values, run=run.run)


def summary_lines(folder: str) -> list[str]:
    lines = (DATA / folder / "Summary.OUT").read_text(encoding="latin-1").splitlines()
    return [line for line in lines if line.strip() and line[0] not in "*!@"]


def site_differences(folder: str, results: list[SimulationResult], rows=None) -> list[str]:
    """Compare the identifiers and the site of each run with the lines of DSSAT's file."""
    texts = summary_lines(folder)
    expected = read_summary_text(DATA / folder / "Summary.OUT")
    if rows is not None:
        texts = [texts[row] for row in rows]
        expected = [expected[row] for row in rows]
    assert len(expected) == len(results)
    found = []
    for number, (row, line, result) in enumerate(zip(expected, texts, results), start=1):
        site = result.summary.site
        assert list(site) == SITE_CODES
        for code in SITE_CODES:
            if str(site[code]) != row[code]:
                found.append(f"run {number} {code}: DSSAT {row[code]!r}, cropsimpy {site[code]!r}")
        if site_text(result.summary) != line[:150]:
            found.append(f"run {number}: the text of the line")
    return found


@pytest.mark.parametrize("run", SINGLE_RUNS, ids=lambda run: run.folder)
def test_a_run_gives_the_site_of_dssat(run):
    assert site_differences(run.folder, [simulated(run)]) == []


@pytest.mark.parametrize("run", EXPERIMENTS, ids=lambda run: run.folder)
def test_a_treatment_of_each_experiment_gives_the_site_of_dssat(run):
    found = site_differences(run.folder, [simulated(run)], rows=[run.run - 1])
    assert found == []


def test_the_seasons_of_a_seasonal_run_give_their_weather_files():
    # One weather file a season (UFGA8301 ... UFGA8701), and its year
    results = ufga8201_seasons("ufga8201_seasons_n6")
    assert site_differences("ufga8201_seasons_n6", results) == []
    assert [result.summary["WSTA"] for result in results[:3]] == [
        "UFGA8201", "UFGA8301", "UFGA8401",
    ]  # fmt: skip
    assert [result.summary["WYEAR"] for result in results[:3]] == [1982, 1983, 1984]


@pytest.mark.parametrize(
    ("folder", "filex", "station", "soil", "ingeno"),
    [
        ("ufga8201_snx_w", "UFGA8201.SNX", "UFGA", "IBMZ910014", "IB0035"),
        ("dtcm0301_snx_s", "DTCM0301.SNX", "DTCM", "IBSB910015", "990004"),
    ],
)
def test_the_seasonal_examples_of_dssat(folder, filex, station, soil, ingeno):
    # Generated weather over many seasons; the coordinates of the climate file
    assert site_differences(folder, snx(folder, filex, station, soil, ingeno)) == []


@pytest.mark.parametrize("rnmode", ["N", "C"])
def test_wheat_over_two_seasons(rnmode):
    folder = "roro7401_seasons_n" if rnmode == "N" else "roro7401_seasons_c"
    assert site_differences(folder, roro7401(rnmode)) == []


def test_wheat_over_three_seasons_of_generated_weather():
    assert site_differences("roro7401_seasons_w", roro7401_generated()) == []


def test_a_sequence_gives_the_components_and_the_replications():
    # The rotation component (R#) and its treatment name, the option (O#), the replication
    # (P#), the model of each crop, and the coordinates of the climate file
    results = ebaf1101()
    assert site_differences("ebaf1101_sequence", results) == []
    assert [(r.summary["R#"], r.summary["P#"], r.summary["CR"]) for r in results[:3]] == [
        (1, 1, "MZ"), (2, 1, "FA"), (1, 1, "MZ"),
    ]  # fmt: skip
    assert results[1].summary["MODEL"] == "CRGRO048"


def test_a_session_of_several_treatments():
    assert site_differences("ksas8101_session_a", ksas8101_session()) == []


@pytest.mark.parametrize(
    "folder", ["ufga8201_forecast_m", "ufga8201_forecast_ws", "ufga8201_forecast_g"]
)
def test_a_forecast_gives_the_weather_year_of_each_member(folder):
    # The weather year is that of the member of the ensemble (WYEAR of the forecast)
    assert site_differences(folder, ufga(folder)) == []


def test_the_forecasts_of_dssat_example():
    results = cape_summary("cape2002_forecast_g")
    assert site_differences("cape2002_forecast_g", results) == []


# ----------------------------------------------------------------------------------------------
# The rules of the coordinates


@dataclass
class Field:
    id_field: str | None = "FLD00001"
    id_soil: str | None = "IBWH980018"
    xcrd: float | None = None
    ycrd: float | None = None
    elev: float | None = None


def test_valid_coordinates_of_the_field_win_over_the_weather_file():
    site = SiteData()
    site.ipfld(Field(xcrd=-99.75, ycrd=37.18, elev=None))
    weather = Weather(insi="KSAS", lat=10.5, long=20.25, elev=300.0)
    site.read_station(weather, None)
    site.ipwth()
    # The coordinates of the field; the elevation that it lacks, of the weather file
    assert (site.cycrd, site.cxcrd, site.celev) == ("37.18", "-99.75", "300")


def test_coordinates_that_are_zero_or_out_of_range_are_missing():
    site = SiteData()
    site.ipfld(Field(xcrd=0.0, ycrd=0.0, elev=0.0))
    assert (site.cycrd, site.cxcrd, site.celev) == ("-99", "-99", "-99")
    site.ipfld(Field(xcrd=200.0, ycrd=10.0, elev=50.0))
    # An elevation without valid coordinates is kept if it is not zero.
    assert (site.cycrd, site.cxcrd, site.celev) == ("-99", "-99", "50")
    site.read_station(Weather(insi="XXXX", lat=-99.0, long=-99.0), None)
    site.ipwth()
    assert (site.cycrd, site.cxcrd, site.celev) == ("-99", "-99", "50")


def test_a_number_changed_after_reading_is_written_in_its_shortest_form():
    experiment = Experiment.from_filex(INPUTS / "UFGA8201.MZX")
    field = experiment.field(1)
    site = SiteData()
    site.ipfld(field)
    assert (site.cycrd, site.cxcrd, site.celev) == ("-82.3689", "29.638", "40")
    field.ycrd = 29.6
    site.ipfld(field)
    assert site.cycrd == "29.6"


def test_a_file_that_the_season_before_went_on_into_is_not_read_again():
    """IPWTH reads the station of a file whose name is not that of the file opened last.

    A season that goes past the end of the year opens the file of the next one, and does not
    send its station to OPSUM, which has one. The next run starts in that file and does not
    read it again: its ``Summary.OUT`` has the station of the file read before. NMCL1301.SFX
    of DSSAT with ``EVAPO = Z`` and ``WATER = N`` does it (ACNM1301.WTH, -103.2 degrees, and
    ACNM1401.WTH, -102.8).
    """
    from types import SimpleNamespace

    from cropsimpy.weather.weather import WeatherSource

    site = SiteData()
    site.ipfld(Field())
    site.read_station(Weather(insi="ACNM", lat=34.583, long=-103.2, elev=1348.0), None)
    site.ipwth()
    control = SimpleNamespace(rnmode="B", endyrs=1, run=5, yrsim=2014167)
    later = Weather(insi="ACNM", lat=34.583, long=-102.8, elev=1348.0)
    before = WeatherSource("ACNM1401.WTH", [])

    def weathr(source):
        return SimpleNamespace(
            mewth="M", unread=False, lastfilew=source, weather=later, current=None, wsta="ACNM1401"
        )

    site.ipfld(Field())
    site.season(weathr(WeatherSource("ACNM1401.WTH", [])), before, control, "ACNM1401")
    assert site.cxcrd == "-103.2"
    site.ipfld(Field())
    site.season(weathr(WeatherSource("ACNM1501.WTH", [])), before, control, "ACNM1501")
    assert site.cxcrd == "-102.8"


def test_the_climate_file_is_written_f9_4():
    site = SiteData()
    site.ipfld(Field())
    site.wgenin(Climate.from_cli(INPUTS / "MWCZ.CLI"))
    assert (site.cycrd, site.cxcrd, site.celev) == ("-13.9800", "33.6300", "0.")


def test_the_summary_reads_the_site_and_the_values():
    result = simulated(SINGLE_RUNS[0])
    summary = result.summary
    assert summary["WSTA"] == "KSAS8101" and float(summary["XLAT"]) == 37.18
    assert "TNAM" in summary and "HWAM" in summary and "NOPE" not in summary
    assert list(summary)[:3] == ["RUNNO", "TRNO", "R#"]
    assert len(summary) == len(summary.site) + len(summary.values)
    assert summary.get("ELEV") == "226" and summary.get("NOPE", 1) == 1
    # The numbers of the season stay apart: two runs compare by their results.
    assert isinstance(Summary().values, dict)


def test_read_summary_text_reads_names_with_blanks():
    row = read_summary_text(DATA / "ksas8101_session_a" / "Summary.OUT")[2]
    assert row["TNAM"] == "DRYLAND  - 180 KG N/HA SP"
    assert (row["RUNNO"], row["WYEAR"], row["ELEV"], row["SDAT"]) == ("3", "1981", "226", "1981279")
    assert row["CRST"] == "1"
