"""The reports of a season that the weather file ends, against DSSAT-CSM v4.8.6.4.

``WEATHR`` gives ``IPWTH`` a copy of the control variable (``CONTROL2 = CONTROL``). When a
record is missing, ``WeatherError`` sets the error code and the crop status in that copy,
stores it (``PUT``) and ends the season on the day; the main program stores its own control
variable again before the next phase. So the season ends as any other for the reports of its
end: ``OPSUM`` writes the simulated values of ``Evaluate.OUT`` (it writes -99 for a run with
an error code), ``OPVIEW`` the table of the main variables of ``OVERVIEW.OUT`` and ``LAND``
the note of a normal end of the run. ``WARNING`` reads the stored variable: with ``VBOSE = 0``
it writes no warning of a run until one comes with an error code, and that is the one of
``WeatherError``.

DSSAT-CSM ran treatment 1 of UFGA8201 with every report (the experiment file of
``ufga8201_trt1_reports``) and the weather file of 1982 cut: after 9 June, when the crop fills
its grain (``rate``, and ``rate_vbose0`` with ``VBOSE = 0``), and before 1 March, four days
after the start of the simulation (``seasinit``). See ``tests/data/README.md``.
"""

from datetime import datetime

import pytest
from conftest import DATA, printed_tolerance, read_summary
from test_mzcer_outputs import arguments, same_text, text_lines

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.summary import env_summary_text, evaluate_text
from cropsimpy.io.out import read_messages
from cropsimpy.management.experiment import Experiment

FOLDER = DATA / "ufga8201_weather_ends"
CASES = ["rate", "rate_vbose0", "seasinit"]
WEATHER = "UFGA8201.WTH"
SUMMARY_CODES = ["PDAT", "EDAT", "ADAT", "MDAT", "HDAT", "CWAM", "HWAM", "PRCM", "ETCM", "CRST"]


@pytest.fixture(scope="module", params=CASES)
def case_and_result(request):
    folder = FOLDER / request.param
    return folder, simulate(**arguments(folder, "UFGA8201.MZX", 1))


def messages(found, kind):
    """The messages of a kind, with the paths of the files they name cut to their names."""
    rows = []
    for message in found:
        if message.kind != kind:
            continue
        lines = []
        for line in message.lines:
            text = line.rstrip()
            word = text.lstrip()
            if " " not in word and ("/" in word or "\\" in word):
                name = word.replace("\\", "/").rsplit("/", 1)[1]
                text = text[: len(text) - len(word)] + name
            lines.append(text)
        rows.append((message.errkey, message.yrdoy, lines))
    return rows


def test_the_cases_are_those_of_the_readme():
    assert sorted(p.name for p in FOLDER.iterdir()) == CASES
    for case, last, first in (("rate", "82160", "82001"), ("seasinit", "82365", "82060")):
        days = [line[:5] for line in text_lines(FOLDER / case / WEATHER) if line[:5].isdigit()]
        assert (days[0], days[-1]) == (first, last)
    assert text_lines(FOLDER / "rate" / WEATHER) == text_lines(FOLDER / "rate_vbose0" / WEATHER)


def test_evaluate_matches_dssat(case_and_result):
    folder, result = case_and_result
    experiment = Experiment.from_filex(folder / "UFGA8201.MZX")
    produced = evaluate_text(result.evaluate, experiment.description, datetime.now())
    assert same_text(text_lines(folder / "Evaluate.OUT"), produced.splitlines()) == []


def test_the_simulated_values_of_evaluate_are_written(case_and_result):
    # DSSAT writes -99 for every simulated value of a run that ends with an error code:
    # these runs end without one.
    folder, result = case_and_result
    record = result.evaluate
    if folder.name == "seasinit":
        assert (record["ADAPS"], record["HWAMS"], record["CWAMS"]) == (-99, 0, 0)
    else:
        assert record["ADAPS"] == 76
        assert record["MDAPS"] == -99
        assert record["HWAMS"] == pytest.approx(1064, abs=0.5)
        assert record["CWAMS"] == pytest.approx(5233, abs=0.5)
        assert record["LAIXS"] == pytest.approx(1.99, abs=0.005)


def test_env_summary_matches_dssat(case_and_result):
    folder, result = case_and_result
    produced = env_summary_text(result.env_summary, datetime.now()).splitlines()
    assert same_text(text_lines(folder / "EnvSum.OUT"), produced) == []


def test_the_overview_matches_dssat(case_and_result):
    folder, result = case_and_result
    if folder.name == "rate_vbose0":
        assert not (folder / "OVERVIEW.OUT").exists()  # VBOSE = 0: DSSAT writes none
        return
    expected = text_lines(folder / "OVERVIEW.OUT")
    assert "*MAIN GROWTH AND DEVELOPMENT VARIABLES" in expected
    assert not any("SIMULATION ABORTED" in line for line in expected)
    found = same_text(expected, result.overview.splitlines())
    assert found == [], "\n".join(found[:10])


@pytest.mark.parametrize("kind", ["WARNING", "INFO"])
def test_the_messages_match_dssat(case_and_result, kind):
    folder, result = case_and_result
    path = folder / f"{kind}.OUT"
    produced = messages(result.messages, kind)
    if kind == "INFO" and folder.name == "rate_vbose0":
        # RUNLIST deletes the INFO.OUT of a session that ends with VBOSE = 0, if its last note is
        # not the end of a run. It had the notes of the weather file, which the input module
        # writes before it stores the switches of the run.
        assert not path.exists()
        assert [errkey for errkey, *_ in produced] == ["MAKEFW"]
        return
    assert produced == messages(read_messages(path), kind)


def test_the_weather_error_is_warned_and_the_run_ends_normally(case_and_result):
    folder, result = case_and_result
    day = 1982056 if folder.name == "seasinit" else 1982161
    warnings = messages(result.messages, "WARNING")
    assert warnings[-1] == (
        "IPWTH",
        day,
        [
            f"Weather record not found for YR DOY: {day // 1000} {day % 1000:3d}",
            "  " + WEATHER,
            "Simulation will end.",
        ],
    )
    notes = messages(result.messages, "INFO")
    if folder.name == "rate_vbose0":
        # VBOSE = 0: no note but the one of the input module, before it stores the switches of
        # the run, and no warning but the one that comes with the error code
        assert [errkey for errkey, *_ in notes] == ["MAKEFW"]
        assert len(warnings) == 1
    else:
        assert notes[-1] == ("ENDRUN", day, ["Normal end of run        1"])
        assert len(warnings) > 1


def test_the_season_matches_dssat_summary(case_and_result):
    folder, result = case_and_result
    expected = read_summary(folder / "Summary.OUT")
    for code in SUMMARY_CODES:
        printed = expected[code]
        assert result.summary[code] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), code
    assert expected["HDAT"] == ("1982056" if folder.name == "seasinit" else "1982161")
