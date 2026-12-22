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

``CRP_Output`` also writes the year and the day of that ``PDATE`` as the planting date of
``Plantsum.OUT`` (day zero in a first run), warns of a measured emergence more than 200 days
"after planting", and writes its files of leaves and of phases, without a line, for the crop
that was never planted.

DSSAT-CSM does this, and cropsimpy reproduces it. The references are those of
``dscsm048 CSCRP048 A <FileX>`` (DSSAT-CSM v4.8.6.4; see ``tests/data/README.md``). Every value
of ``Summary.OUT``, ``Evaluate.OUT``, ``PlantGro.OUT`` and ``Plantsum.OUT`` is compared as DSSAT
writes it, ``OVERVIEW.OUT`` line by line, and the warnings of CSCRP one by one.
"""

import re
from functools import cache
from zipfile import Path as ZipPath
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, arguments, as_written
from reference.validate_soybean import difference, read_reference
from test_cscrp import compare, plant_summaries

from cropsimpy.core.outputs import OUTPUT_FILES
from cropsimpy.core.session import Session
from cropsimpy.io.observed import read_observed
from cropsimpy.io.out import read_messages

CASES = DATA / "cscrp_automatic_planting"
RUNS = {"KSAS8101": 6, "SWSW7501": 14}
MESSAGE = "     Conditions not met during defined window for planting"
OUTPUTS = ["Summary.OUT", "PlantGro.OUT", "Evaluate.OUT", "OVERVIEW.OUT", "WARNING.OUT"]
OUTPUTS += ["Plantsum.OUT", "Leaves.OUT", "Phases.OUT", "Measured.OUT"]
LANDS = {}  # The land of the last run of each experiment


def decoded(data: bytes) -> str:
    """The text of a file of DSSAT: AUTPLT writes its degree sign as one byte."""
    try:
        return data.decode("utf8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


@cache
def experiment(name: str):
    """The runs of an experiment in one process, and what DSSAT-CSM wrote for them."""
    folder = CASES / name
    weather = sorted(path.name for path in INPUTS.glob(f"{name[:4]}*.WTH"))
    observed = read_observed(INPUTS / f"{name}.WHA")
    daily = read_observed(INPUTS / f"{name}.WHT")
    session = Session("A", outputs=OUTPUTS)
    runs = []
    for treatment in range(1, RUNS[name] + 1):
        kw = arguments(folder / f"{name}.WHX", treatment, weather, "SOIL.SOL", "WHCRP048")
        (result,) = session.run(**kw, model="CSCRP048", observed=observed, observed_daily=daily)
        runs.append(result)
    with ZipFile(folder / "reports.zip") as archive:
        reports = ZipPath(archive)
        reference = read_reference(folder, reports)
        files = {path.name: decoded(path.read_bytes()) for path in reports.iterdir()}
    LANDS[name] = session.land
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


@pytest.mark.parametrize("name", RUNS)
def test_the_plant_summary_has_the_planting_date_that_cscrp_read(name, tmp_path):
    runs, _, files = experiment(name)
    (tmp_path / "Plantsum.OUT").write_bytes(files["Plantsum.OUT"].encode("utf8"))
    printed = list(plant_summaries(tmp_path))
    for number, (run, row) in enumerate(zip(runs, printed, strict=True), 1):
        assert list(run.plant_sum) == list(row)
        compare("Plantsum.OUT", run.plant_sum, row, number, None)
    planting = [(row["PYEAR"], row["PDAT"]) for row in printed]
    if name == "KSAS8101":
        # Day zero in the first run, then the reported date, which no run plants on but two
        assert planting == [("1981", "0")] + [("1981", "289")] * 5
        assert [run.summary["PDAT"] % 1000 for run in runs] == [282, 289, 282, 282, 289, 282]
    else:
        assert planting == [("1975", "0")] * 14


@pytest.mark.parametrize("name", RUNS)
def test_the_warnings_of_cscrp_are_those_of_dssat(name, tmp_path):
    runs, _, files = experiment(name)
    (tmp_path / "WARNING.OUT").write_bytes(files["WARNING.OUT"].encode("utf8"))
    expected = [m for m in read_messages(tmp_path / "WARNING.OUT") if m.errkey == "CSCRP"]
    for number, run in enumerate(runs, 1):
        mine = [
            (m.yrdoy, [line.rstrip() for line in m.lines])
            for m in run.messages
            if m.kind == "WARNING" and m.errkey == "CSCRP"
        ]
        assert mine == [(m.yrdoy, m.lines) for m in expected if m.run == number], number
    late = "Measured emergence over 200DAP Maybe reported before planting.Check files"
    warned = [m.run for m in expected if m.lines == [late]]
    # The emergence of the experiment, 365 days after day zero of the year of the first run
    assert warned == ([1] if name == "KSAS8101" else list(range(1, 15)))


def test_a_crop_that_is_never_planted_has_its_files_of_leaves_and_of_phases():
    runs, _, files = experiment("SWSW7501")
    for name in ("Leaves.OUT", "Phases.OUT"):
        assert len(re.findall(r"^\*RUN", files[name], re.MULTILINE)) == 14
    assert files["Leaves.OUT"].count("! LEAF NUMBER    0.0") == 14
    assert not re.search(r"^ +\d", files["Phases.OUT"], re.MULTILINE)  # No line of a phase
    for run in runs:
        assert run.phases == []
        assert run.leaves["L#SD"] == 0.0 and run.leaves["LEAVES"] == []
    land = LANDS["SWSW7501"]
    for name in ("Plantsum.OUT", "Leaves.OUT", "Phases.OUT", "Evaluate.OUT", "OVERVIEW.OUT"):
        assert OUTPUT_FILES[name].written(land), name
    assert OUTPUT_FILES["Measured.OUT"].written(land)  # The experiment has a FileT
