"""The year of the dates of five digits of an experiment, and the seasons it leads to.

``Y4K_DOY`` (``Utilities/DATES.for``) gives its four-digit year to a date that an experiment
file writes with two. When the weather file of the first year has dates of seven digits, the
input module keeps its first date (``FirstWeatherDate`` of ``MAKEFILEW``) and the date is
placed in the hundred years that start on it; otherwise the years up to 35 are of this century.
In the experiments that DSSAT-CSM distributes this moves only the window of the automatic
planting (``PFRST``, ``PLAST``) and the latest date of the automatic harvest (``HLAST``), which
are placeholders of the files and are read only when ``PLANT`` or ``HARVS`` ask for them:
119 treatments of 27 files, and no date of an event, of the initial conditions or of the start
of the simulation. Read with the wrong century, a window is before the simulation, which stops
DSSAT-CSM, or the harvest is due before the crop is planted.

The cases are those experiments with ``PLANT = A`` or ``HARVS = A`` and nothing else changed,
run with DSSAT-CSM v4.8.6.4 (``tests/data/README.md``). They also show what DSSAT-CSM does in
seasons that the examples do not have:

``planting_sb``
    ``GAGR0201`` (window of 2082, with a weather file from 1996: never planted, and the season
    ends on its reported harvest date) and the first four treatments of ``LQBR1905``, whose
    window closes without a planting. CROPGRO then sets its harvest stage on that last day:
    ``OPVIEW`` writes its line in ``OVERVIEW.OUT``, because the planting date is -99, and
    ``OpMgmt`` its event.
``planting_su``
    ``TRKO1601`` (window of 2115): the weather files end first. The harvest stage is an event
    of ``MgmtEvent.OUT`` and not a line of ``OVERVIEW.OUT`` (the planting date is still
    9999999).
``planting_mz``
    ``GAGR0201`` with CERES-Maize.
``planting_cscrp``
    ``KSAS8101`` with CROPSIM (CSCRP), a window of the year 80 and its weather files written
    with dates of seven digits, which the files of DSSAT of that experiment do not have: the
    window is of 2080, the crop is never planted and the season ends with the weather. With a
    window that starts on the day 279 of the year 80 (``late``), more than 99 years after the
    first date of the weather file, DSSAT-CSM stops in ``Y4K_DOY``, and cropsimpy raises.
``harvest_fx``
    ``GSDX2001``, harvested at maturity with a latest date of 2102.
``harvest_su``
    ``TRKO1501``, with a latest date of 2101. The first treatment is not harvested, and 300
    days after flowering CROPGRO has no room for another cohort of flowers:
    ``DEMAND`` ends the run with ``ErrorCode`` (code 100). The values that the modules send to
    ``OPSUM`` are then -99 in ``Summary.OUT`` and ``EnvSum.OUT``, ``OVERVIEW.OUT`` has the
    lines of a simulation that was aborted in the place of its tables, and ``MgmtEvent.OUT``
    reports -99 kg/ha harvested and -990 kg/ha of by-product.

The fifth treatment of ``LQBR1905`` starts after its window (``stopped``): DSSAT-CSM stops
there with an error, and cropsimpy raises.

Every other date of the experiment goes through ``Y4K_DOY`` too, and DSSAT-CSM reads its five
digits: with the weather of 2051 the date 51125 is one of 2051. The runs of
``uncommon_options/*_weather_of_20*`` have such files, and
``uncommon_options/sunflower_operations_before_the_weather`` has a fertilizer and an irrigation
of two years before the weather file, which are operations of 2113 that never happen. A date of
the year before the file is in none of the hundred years, and stops DSSAT-CSM.
"""

import zipfile
from collections import Counter
from contextlib import ExitStack
from types import SimpleNamespace

import pytest
from conftest import DATA, INPUTS, as_written
from conftest import arguments as wheat_arguments
from reference.validate_soybean import Inputs, difference, open_reports, validate
from test_crgro_crops import SUPPLEMENTAL, compare_texts
from test_mzcer_outputs import arguments as maize_arguments
from test_mzcer_outputs import same_text, text_lines

from cropsimpy.core.dates import from_yrdoy, weather_century, y4k_doy
from cropsimpy.core.session import Session
from cropsimpy.io.observed import read_observed
from cropsimpy.io.out import read_messages, read_summary_text
from cropsimpy.management import Experiment
from cropsimpy.weather import Weather
from cropsimpy.weather.weathr import first_weather_date

CASES = DATA / "two_digit_years"
# Case: crop, inputs, the treatments to run, numeric fields compared, lines of OVERVIEW.OUT
CROPGRO = {
    "planting_sb": ("SB", "soybean", ["GAGR0201", *(f"LQBR1905:{n}" for n in (1, 2, 3, 4))]),
    "planting_su": ("SU", "crgro", ["TRKO1601"]),
    "harvest_fx": ("FX", "crgro", ["GSDX2001"]),
    "harvest_su": ("SU", "crgro", ["TRKO1501"]),
}
COUNTS = {
    "planting_sb": (10, 78_780, 482),
    "planting_su": (2, 162_382, 93),
    "harvest_fx": (1, 47_443, 155),
    "harvest_su": (2, 230_958, 247),
}
STATION = ["KSAS8101.WTH"]  # Replaced by the files of the case, with dates of seven digits
ABORTED = "*** SIMULATION ABORTED, ERROR CODE 100 ***"
HARVEST_LINE = (
    "  1 JAN    0 Harvest          0   0.00   0.0    0  0.0  0.00  0.00  0.00  0.00     0"
)


@pytest.mark.parametrize(
    "date,first,year",
    [
        (82050, 1996001, 2082),  # GAGR0201: before the weather file, so a hundred years on
        (96001, 1996001, 1996),
        (95001, 1996001, 2095),  # The last day of those hundred years
        (3057, 1996001, 2003),
        (99366, 2015001, 2099),
        (14001, 2015001, 2114),
        (82050, -99, 1982),  # No first date: the years from 36 on are of the last century
        (35001, -99, 2035),
        (36001, -99, 1936),
    ],
)
def test_the_year_of_a_date_of_five_digits(date, first, year):
    assert y4k_doy(date, first) == year * 1000 + date % 1000


def test_a_date_out_of_the_hundred_years_of_the_weather_file_is_an_error():
    # Day 100 of a year 96 is before a file that starts on day 200 of 1996 and after the
    # ninety-nine years that follow it.
    with pytest.raises(ValueError, match="Y4K_DOY"):
        y4k_doy(96100, 1996200)
    with pytest.raises(ValueError, match="Y4K_DOY"):
        y4k_doy(95365, 1996001)


def test_a_date_of_an_experiment_takes_the_century_of_the_weather_file():
    assert weather_century(1982050, 1996001) == 2082050
    assert weather_century(2003057, 1996001) == 2003057
    assert weather_century(1951125, 2051001) == 2051125  # What FileX has is 51125
    assert weather_century(1982050, -99) == 1982050  # A weather file with dates of five digits
    assert weather_century(-99, 1996001) == -99


def test_the_first_date_of_the_weather_file_is_that_of_a_file_with_dates_of_seven_digits():
    seven = Weather.from_wth(INPUTS / "GAGR9626.WTH")
    five = Weather.from_wth(INPUTS / "UFGA8201.WTH")
    assert [(source.y4k, source.first_date) for source in seven.sources] == [(True, 1996001)]
    assert [(source.y4k, source.first_date) for source in five.sources] == [(False, -99)]
    assert first_weather_date(seven, None, "M", from_yrdoy(2002274), "GAGR9626") == 1996001
    assert first_weather_date(five, None, "M", from_yrdoy(1982056), "UFGA8201") == -99


class Recording(Inputs):
    """Run as `Inputs` does, keeping the results and the land of each experiment."""

    def __init__(self, crop, drivers):
        super().__init__(INPUTS / drivers, INPUTS, crop)
        self.results = {}
        self.lands = {}
        self.name = None

    def start_experiment(self, filex):
        super().start_experiment(filex)
        self.session = Session("A", outputs=self.session.outputs | SUPPLEMENTAL)
        self.name = filex.stem

    def run(self, experiment, number):
        result = super().run(experiment, number)
        self.results.setdefault(self.name, []).append(result)
        self.lands[self.name] = self.session.land
        return result


@pytest.fixture(scope="module", params=sorted(CROPGRO))
def comparison(request, tmp_path_factory):
    """Run a case once: the numeric comparison of `validate` and that of the text reports."""
    case = request.param
    crop, drivers, only = CROPGRO[case]
    folder = CASES / case
    out = tmp_path_factory.mktemp(case)
    with zipfile.ZipFile(folder / "supplemental.zip") as archive:
        archive.extractall(out / "supplemental")
    recording = Recording(crop, drivers)
    args = SimpleNamespace(reference=folder, only=only, quiet=True, crop=crop)
    with zipfile.ZipFile(folder / "reports.zip") as archive, ExitStack() as stack:
        runs, totals = validate(
            args, open_reports(stack, out), reports=zipfile.Path(archive), inputs=recording
        )
    differences, counts = [], Counter()
    for name, results in recording.results.items():
        compare_texts(out / "supplemental" / name, results, differences, counts)
        # EnvSum.OUT, whose first line may follow its header in the same line
        printed = (out / "supplemental" / name / "EnvSum.OUT").read_text("latin-1")
        for result in results:
            counts["EnvSum"] += 1
            if result.env_summary["TEXT"].rstrip() not in printed:
                differences.append((name, "EnvSum.OUT", result.run, result.env_summary["TEXT"]))
    return case, runs, totals, recording, differences, counts, out / "supplemental"


def test_every_numeric_report_agrees_with_dssat(comparison):
    case, runs, totals, *_ = comparison
    assert len(runs) == COUNTS[case][0]
    for run in runs:
        assert run["status"] == "completed", (run["experiment"], run["treatment"], run["error"])
    for report, counts in totals.items():
        for kind in ("mismatches", "large", "missing_rows", "extra_rows", "unavailable"):
            assert not counts[kind], (case, report, kind, counts[kind])
    assert sum(counts["compared"] for counts in totals.values()) == COUNTS[case][1]


def test_every_text_report_agrees_with_dssat(comparison):
    case, _, _, _, differences, counts, _ = comparison
    assert not differences, differences[:5]
    assert counts["overview"] == COUNTS[case][2]
    assert counts["INFO"] and (counts["WARNING"] or case == "harvest_fx")
    assert counts["EnvSum"] == COUNTS[case][0]


def test_the_window_and_the_latest_harvest_have_the_century_of_the_weather_file(comparison):
    case, _, _, recording, *_ = comparison
    lands = recording.lands
    if case == "planting_sb":
        # PFRST = 82050 and PLAST = 82064, with weather from 1996
        assert lands["GAGR0201"].first_weather_date == 1996001
        assert (lands["GAGR0201"].autplt.pwdinf, lands["GAGR0201"].autplt.pwdinl) == (
            2082050,
            2082064,
        )
        assert lands["LQBR1905"].first_weather_date == 2017001
    elif case == "planting_su":
        assert lands["TRKO1601"].first_weather_date == 2016001
        # PFRST = 15001, a year before the weather file
        assert (lands["TRKO1601"].autplt.pwdinf, lands["TRKO1601"].autplt.pwdinl) == (
            2115001,
            2115001,
        )
    elif case == "harvest_fx":
        assert lands["GSDX2001"].first_weather_date == 2020001
        assert lands["GSDX2001"].authar.hlate == 2102001  # HLAST = 02001
    else:
        assert lands["TRKO1501"].first_weather_date == 2015001
        assert lands["TRKO1501"].authar.hlate == 2101001  # HLAST = 01001


def test_a_crop_that_is_never_planted_has_its_harvest_stage_on_the_last_day(comparison):
    case, _, _, recording, _, _, reference = comparison
    if not case.startswith("planting"):
        pytest.skip("the crop is planted")
    for name, results in recording.results.items():
        printed = read_summary_text(CASES / case / name / "Summary.OUT")
        closed = name == "LQBR1905"  # Its window closes; the others end before theirs opens
        overview = (reference / name / "OVERVIEW.OUT").read_text("latin-1").splitlines()
        assert overview.count(HARVEST_LINE) == (len(results) if closed else 0)
        for result, row in zip(results, printed, strict=True):
            planted = -99 if closed else 9999999
            assert (int(row["PDAT"]), result.summary["PDAT"]) == (planted, planted)
            assert result.summary["HDAT"] == int(row["HDAT"])
            assert not result.daily
            stages = [e for e in result.management_events if e.get("STNAME", "").strip()]
            assert [(e["STAGE"], e["STNAME"].strip()) for e in stages] == [
                (14, "Start Sim"),
                (16, "Harvest"),
            ]
            assert (HARVEST_LINE in result.overview.splitlines()) == closed


def test_a_run_that_cropgro_ends_with_an_error_code_reports_missing_values(comparison):
    case, _, _, recording, _, _, reference = comparison
    if case != "harvest_su":
        pytest.skip("no run ends with an error code")
    aborted, harvested = recording.results["TRKO1501"]
    printed = read_summary_text(CASES / case / "TRKO1501" / "Summary.OUT")
    # DEMAND: 300 days after the first flower, the day on which the run ends
    warnings = [
        (m.errkey, m.yrdoy, [line.rstrip() for line in m.lines])
        for m in aborted.messages
        if m.kind == "WARNING" and m.errkey in ("DEMAND", "ENDRUN")
    ]
    assert warnings == [
        ("DEMAND", 2016136, ["Number of flower cohorts exceeds maximum limit of  300"]),
        ("DEMAND", 2016136, ["Run       1 will be terminated."]),
        ("ENDRUN", 2016136, ["End of run        1", "Simulation ended with error code 100"]),
    ]
    expected = [
        (m.errkey, m.yrdoy, m.lines)
        for m in read_messages(reference / "TRKO1501" / "WARNING.OUT")
        if m.run == 1 and m.errkey in ("DEMAND", "ENDRUN")
    ]
    assert warnings == expected
    assert not [
        m for m in harvested.messages if m.kind == "WARNING" and m.errkey in ("DEMAND", "ENDRUN")
    ]
    # OPSUM: what the modules sent is missing, what LAND gave it is not
    summary = aborted.summary
    assert (summary["SDAT"], summary["PDAT"], summary["HDAT"]) == (2015125, 2015125, 2016136)
    sent = ("EDAT", "ADAT", "MDAT", "CWAM", "HWAM", "HWAH", "LAIX", "PRCM", "ETCM", "NICM")
    sent += ("OCAM", "CO2EM", "DMPPM", "YPNUM", "NDCH", "TMAXA", "CO2A", "PRCP", "CRST")
    for code in sent:
        assert float(printed[0][code]) == -99, code
        assert summary[code] == -99, code
        assert harvested.summary[code] != -99, code
    assert set(aborted.env_summary["TEXT"].split()[9:]) <= {"-99", "-99.00"}
    # OPVIEW and OPSTRESS: no table of a simulation that was aborted
    overview = aborted.overview.splitlines()
    assert ABORTED in overview
    assert overview[overview.index(ABORTED) + 1] == (
        "See Warning.OUT file for additional information."
    )
    assert not [line for line in overview if "MAIN GROWTH AND DEVELOPMENT VARIABLES" in line]
    assert not [line for line in overview if "ENVIRONMENTAL AND STRESS FACTORS" in line]
    assert ABORTED not in harvested.overview
    # OpMgmt: the harvest of the end of the simulation, with the yield that OPSUM has
    end = aborted.management_events[-1]
    assert end["OPERATION"] == "End simulation"
    assert [part["AMOUNT"] for part in end["HARVESTED"]] == [-99.0, -990.0]
    assert harvested.management_events[-1]["HARVESTED"][0]["AMOUNT"] > 1000.0


@pytest.fixture(scope="module")
def maize():
    """GAGR0201 with CERES-Maize and an automatic planting: the runs of one process."""
    folder = CASES / "planting_mz"
    session = Session("A", outputs=["Summary.OUT", "Evaluate.OUT", "EnvSum.OUT", "OVERVIEW.OUT"])
    runs = []
    for treatment in range(1, 7):
        kw = maize_arguments(folder, "GAGR0201.MZX", treatment)
        runs.append(session.run(**kw)[0])
    return folder, runs, session.land


def test_maize_with_a_window_a_hundred_years_on_is_never_planted(maize):
    folder, runs, land = maize
    assert land.first_weather_date == 1996001
    assert (land.autplt.pwdinf, land.autplt.pwdinl) == (2082050, 2082064)
    printed = read_summary_text(folder / "Summary.OUT")
    compared = 0
    for run, row in zip(runs, printed, strict=True):
        assert (row["PDAT"], row["HDAT"]) == ("9999999", "2002347")
        for code, text in row.items():
            value = run.summary.get(code)
            assert difference(text, value, code)[0] == "match", (run.run, code, text, value)
            assert as_written(text, value), (run.run, code, text, value)
            compared += 1
    assert compared == 594


def test_the_reports_of_that_maize_are_those_of_dssat(maize):
    folder, runs, _ = maize
    lines = [x for x in text_lines(folder / "Evaluate.OUT") if x[:4].strip().isdigit()]
    assert [run.evaluate["TEXT"] for run in runs] == lines
    printed = "\n".join(text_lines(folder / "EnvSum.OUT"))
    for run in runs:
        # The line of the first run follows the header of the file, in its line
        assert run.env_summary["TEXT"].rstrip() in printed, run.run
    produced = "".join(run.overview for run in runs).splitlines()
    assert not same_text(text_lines(folder / "OVERVIEW.OUT"), produced)


def test_a_window_before_the_simulation_stops_the_run_as_in_dssat():
    folder = CASES / "stopped"
    error = (folder / "ERROR.OUT").read_text("latin-1")
    assert "Automatic planting date is defined prior to the start of simulation." in error
    assert "TREATMENT  5" in error
    experiment = Experiment.from_filex(folder / "LQBR1905.SBX")
    inputs = Inputs(INPUTS / "soybean", INPUTS, "SB")
    inputs.session = Session("A", outputs=["Summary.OUT"])
    inputs.options = {}
    assert inputs.run(experiment, 4).summary["PDAT"] == -99
    with pytest.raises(ValueError, match="planting window starts before the simulation"):
        inputs.run(experiment, 5)


@pytest.fixture(scope="module")
def cropsim():
    """KSAS8101 with CROPSIM, an automatic planting and weather with dates of seven digits."""
    folder = CASES / "planting_cscrp"
    weather = Weather.from_wth(folder / "KSAS8101.WTH", folder / "KSAS8201.WTH")
    observed = read_observed(INPUTS / "KSAS8101.WHA")
    daily = read_observed(INPUTS / "KSAS8101.WHT")
    session = Session("A", outputs=["Summary.OUT", "Evaluate.OUT", "OVERVIEW.OUT"])
    runs = []
    for treatment in range(1, 7):
        kw = wheat_arguments(folder / "KSAS8101.WHX", treatment, STATION, "SOIL.SOL", "WHCRP048")
        kw |= {"weather": weather, "observed": observed, "observed_daily": daily}
        runs.append(session.run(**kw, model="CSCRP048")[0])
    return folder, runs, session.land, weather


def test_cropsim_with_a_window_a_hundred_years_on_is_never_planted(cropsim):
    folder, runs, land, _ = cropsim
    assert land.first_weather_date == 1981274
    assert (land.autplt.pwdinf, land.autplt.pwdinl) == (2080200, 2080230)  # 80200 and 80230
    printed = read_summary_text(folder / "Summary.OUT")
    compared = 0
    for run, row in zip(runs, printed, strict=True):
        assert (row["PDAT"], row["HDAT"]) == ("9999999", "1982213")  # The weather ends
        for code, text in row.items():
            value = run.summary.get(code)
            assert difference(text, value, code)[0] == "match", (run.run, code, text, value)
            assert as_written(text, value), (run.run, code, text, value)
            compared += 1
    assert compared == 594
    produced = "".join(run.overview for run in runs).splitlines()
    assert not same_text(text_lines(folder / "OVERVIEW.OUT"), produced)


def test_a_window_out_of_the_hundred_years_stops_cropsim_as_dssat(cropsim):
    folder, _, _, weather = cropsim
    error = (folder / "late" / "ERROR.OUT").read_text("latin-1")
    assert "Input date is greather than 99 years after start simulation date." in error
    assert "Error key: Y4KDOY" in error
    kw = wheat_arguments(folder / "late" / "KSAS8101.WHX", 1, STATION, "SOIL.SOL", "WHCRP048")
    with pytest.raises(ValueError, match="80279 is not in the hundred years.*Y4K_DOY"):
        Session("A", outputs=["Summary.OUT"]).run(**(kw | {"weather": weather}), model="CSCRP048")


@pytest.mark.parametrize(
    "line,other,date",
    [
        (" 1 15167 FE001 AP002", " 1 14167 FE001 AP002", "14167"),  # The fertilizer
        ("    SU 15125 ", "    SU 14300 ", "14300"),  # The initial conditions
    ],
)
def test_an_operation_of_the_year_before_the_weather_file_stops_the_run(
    tmp_path, line, other, date
):
    # DSSAT-CSM, with TRKO1501.WTH from 2015: "Input date is greather than 99 years after start
    # simulation date.", error key Y4KDOY, at the line of FileX that has the date
    text = (CASES / "harvest_su" / "TRKO1501" / "TRKO1501.SUX").read_text("latin-1")
    assert text.count(line) == 1
    (tmp_path / "TRKO1501.SUX").write_text(text.replace(line, other), "latin-1")
    run = Inputs(INPUTS / "crgro", INPUTS, "SU")
    run.session = Session("A", outputs=["Summary.OUT"])
    run.options = {}
    with pytest.raises(ValueError, match=f"{date} is not in the hundred years.*Y4K_DOY"):
        run.run(Experiment.from_filex(tmp_path / "TRKO1501.SUX"), 1)
