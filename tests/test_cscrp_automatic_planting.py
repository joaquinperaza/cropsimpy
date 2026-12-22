"""CROPSIM (CSCRP) with automatic planting, and a crop that is never planted.

``CRP_SeasInit`` reads the planting and emergence dates of the experiment (``PDATE`` and
``EDATE``) only for a planting on the reported date. With an automatic planting (``PLANT`` = A
or F) both keep what the CSCRP crop before left in the process, and are zero in its first run.
The day of the year of ``PDATE`` (``PLDAY``) is the origin of the days after planting that
``CRP_Output`` gives to the measured dates of ``Evaluate.OUT`` and to the stages of
``OVERVIEW.OUT`` (``Dapcalc``), whatever the day on which the crop was planted.

``KSAS8101``
    The stock experiment with two levels of simulation controls: the treatments 1, 3, 4 and 6
    plant automatically (on 1981-282) and the treatments 2 and 5 on the reported date
    (1981-289). The first run counts from day zero of 1981: its measured anthesis is 506 days
    "after planting" and its germination of 1981-283 is on day 283. The automatic plantings
    after a reported one count from the reported date of that run: 217 days to the measured
    anthesis, and 359 to a germination that is six days before it.

``SWSW7501``
    The stock experiment with ``PLANT`` = A. The soil is colder than 10 °C during the whole
    planting window (1975-138 to 1975-152) and no treatment is planted. ``CRP_Output`` writes
    its end of season all the same: the seed sown, 71 kg/ha, and zeros for the by-product and
    the grain nitrogen in ``Summary.OUT``, a line of ``Evaluate.OUT`` and its part of
    ``OVERVIEW.OUT``. It closes ``OVERVIEW.OUT`` after the lines of a crop that reached
    maturity or its harvest, which these runs do not have, and the unit is the one that
    ``AUTPLT`` writes its message to (``GETLUN`` gives one unit to the file and to its alias):
    the message of the first run goes to a file of that unit (``fort.93``), and that of each
    run after it, written to the open unit, is in ``OVERVIEW.OUT`` before the lines of its run.

DSSAT-CSM does this, and cropsimpy reproduces it. The references are those of
``dscsm048 CSCRP048 A <FileX>`` (DSSAT-CSM v4.8.6.4; see ``tests/data/README.md``). Every value
of ``Summary.OUT``, ``Evaluate.OUT`` and ``PlantGro.OUT`` is compared as DSSAT writes it, and
``OVERVIEW.OUT`` line by line.
"""

import re
from functools import cache
from zipfile import Path as ZipPath
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, arguments, as_written
from reference.validate_soybean import difference, read_reference

from cropsimpy.core.session import Session
from cropsimpy.io.observed import read_observed

CASES = DATA / "cscrp_automatic_planting"
RUNS = {"KSAS8101": 6, "SWSW7501": 14}
MESSAGE = "     Conditions not met during defined window for planting"


@cache
def experiment(name: str):
    """The runs of an experiment in one process, and what DSSAT-CSM wrote for them."""
    folder = CASES / name
    weather = sorted(path.name for path in INPUTS.glob(f"{name[:4]}*.WTH"))
    observed = read_observed(INPUTS / f"{name}.WHA")
    daily = read_observed(INPUTS / f"{name}.WHT")
    session = Session("A", outputs=["Summary.OUT", "PlantGro.OUT", "Evaluate.OUT", "OVERVIEW.OUT"])
    runs = []
    for treatment in range(1, RUNS[name] + 1):
        kw = arguments(folder / f"{name}.WHX", treatment, weather, "SOIL.SOL", "WHCRP048")
        (result,) = session.run(**kw, model="CSCRP048", observed=observed, observed_daily=daily)
        runs.append(result)
    with ZipFile(folder / "reports.zip") as archive:
        reports = ZipPath(archive)
        reference = read_reference(folder, reports)
        files = {path.name: path.read_text(encoding="utf8") for path in reports.iterdir()}
    return runs, reference, files


def lines(text: str) -> list[str]:
    """The lines of ``OVERVIEW.OUT`` without the time of the run and the trailing blanks."""
    return [re.sub(r"(?<=-HEAD)  [A-Z]{3} .*", "", line.rstrip()) for line in text.splitlines()]


@pytest.mark.parametrize("name", RUNS)
def test_every_run_is_the_one_of_dssat(name):
    runs, reference, files = experiment(name)
    assert sorted(reference) == list(range(1, RUNS[name] + 1))
    compared = 0
    for number, run in enumerate(runs, 1):
        tables = reference[number]
        daily = tables.get("PlantGro", [])
        assert len(run.daily) == len(daily), number
        rows = [
            ("Summary", tables["Summary"], run.summary),
            ("Evaluate", tables["Evaluate"], run.evaluate),
        ]
        rows += [("PlantGro", line, row) for line, row in zip(daily, run.daily, strict=True)]
        for report, line, row in rows:
            for code, text in line.items():
                where = (number, report, line.get("YEAR"), line.get("DOY"), code, text)
                value = row.get(code)
                assert difference(text, value, code)[0] == "match", (*where, value)
                assert as_written(text, value), (*where, value)
                compared += 1
    assert compared > 1500
    assert lines("".join(run.overview for run in runs)) == lines(files["OVERVIEW.OUT"])


def test_the_days_after_planting_count_from_the_planting_date_that_cscrp_read_last():
    runs, reference, _ = experiment("KSAS8101")
    codes = ("EDAPM", "ADAPM", "MDAPM")
    expected = [("365", "506", "539"), ("-99", "217", "250"), ("-99", "217", "250")]
    assert [
        tuple(reference[run]["Evaluate"][code] for code in codes) for run in (1, 2, 3)
    ] == expected
    measured = [tuple(str(run.evaluate[code]) for code in codes) for run in runs[:3]]
    assert measured == expected
    # The crop itself is planted on the day that AUTPLT finds, or on the reported one
    assert [run.summary["PDAT"] for run in runs[:3]] == [1981282, 1981289, 1981282]
    assert [run.evaluate["ADAPS"] for run in runs[:3]] == [224, 217, 224]
    germination = [
        next(
            line
            for line in run.overview.splitlines()
            if line.endswith("0.00") and "Germinate" in line
        )
        for run in runs[:3]
    ]
    assert [line[:32] for line in germination] == [
        " 1981283  10 Oct 283 1 Germinate",
        " 1981290  17 Oct   1 1 Germinate",
        " 1981283  10 Oct 359 1 Germinate",
    ]


def test_a_crop_that_is_never_planted_ends_its_season_in_the_output_files():
    runs, reference, _ = experiment("SWSW7501")
    for number, run in enumerate(runs, 1):
        summary = run.summary
        printed = reference[number]["Summary"]
        assert (printed["PDAT"], printed["HDAT"], printed["CRST"]) == ("-99", "1975152", "1")
        assert (summary["PDAT"], summary["HDAT"], summary["CRST"]) == (-99, 1975152, 1)
        assert (printed["DWAP"], printed["BWAH"], printed["GNAM"]) == ("71", "0", "0")
        assert (round(summary["DWAP"]), summary["BWAH"], summary["GNAM"]) == (71, 0.0, 0.0)
        assert not run.daily
        assert run.evaluate["TRNO"] == number
        assert "RUN TERMINATED PREMATURELY" in run.overview


def test_the_overview_file_that_cscrp_leaves_open_takes_the_message_of_the_next_run():
    runs, _, files = experiment("SWSW7501")
    # DSSAT-CSM: the message of the first run is in the file of the unit, the others in OVERVIEW.OUT
    assert files["fort.93"].splitlines()[1].rstrip() == MESSAGE
    assert files["OVERVIEW.OUT"].count(MESSAGE) == len(runs) - 1
    first, *others = (run.overview.splitlines() for run in runs)
    assert not any(line.startswith(MESSAGE) for line in first)
    for text in others:
        assert text[1].rstrip() == MESSAGE
        assert text[2].startswith("     between DAY 1975 138 and DAY 1975 152")
        assert sum(line.startswith(MESSAGE) for line in text) == 1
    # A run alone is the first of its process: its message is not in OVERVIEW.OUT
    kw = arguments(CASES / "SWSW7501" / "SWSW7501.WHX", 2, ["SWSW7501.WTH"], "SOIL.SOL", "WHCRP048")
    (alone,) = Session("A", outputs=["Summary.OUT", "OVERVIEW.OUT"]).run(**kw, model="CSCRP048")
    assert MESSAGE not in alone.overview
    assert "RUN TERMINATED PREMATURELY" in alone.overview
