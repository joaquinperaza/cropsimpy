"""The warnings of CROPSIM (CSCRP) about the measurements of the experiment.

``CRP_Output`` reads the FileA and the FileT of the experiment on the day of the harvest (or at
the end of a season without one) and tells in ``WARNING.OUT`` what it found:

- a file that it does not find (``Could not find T-file: RORO7401.WHT``; for the FileA, with
  the name of the temporary file of the run, ``DSSAT48.INH``);
- a value that it took from another one (``ProductNo/area/ShootNo used for H#GMM``);
- with ``VBOSE`` = A, a value of the FileA that it completed with the time course of the FileT
  (``Time-course data used for TNUMAMM``), or the difference between both when the FileA has
  it (``Pc difference between final,time-course yields =``);
- a measured emergence more than 200 days after planting.

``CRP_SeasInit`` writes its own warnings when PLANT starts the season, after those of the
weather of the first day: cropsimpy reads the inputs of the crop before, and keeps them until
then.

Without a FileA the measured days of the secondary stages (``DRAPM``, the double ridges of
wheat) are not set: ``Evaluate.OUT`` has those of the last run of the process that read one, and
zero when none did.

The references are the ``WARNING.OUT`` of ``dscsm048 CSCRP048 A <FileX>`` (DSSAT-CSM v4.8.6.4;
see ``tests/data/README.md``): the stock ``RORO7401`` (it has no FileT), the same experiment
without its FileA, and ``KSAS8101`` with ``VBOSE`` = A, with ``HARVS`` = A and with the organic
matter of CENTURY (``MESOM`` = P), where ``CSCRP_Interface`` tells each time a run starts that
the routines are not calibrated for it, with the key of CSCER (``WHCER``).
"""

import re
from functools import cache
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, arguments
from test_cscrp import RUNS, inputs

from cropsimpy.core.session import Session
from cropsimpy.io.observed import read_observed
from cropsimpy.io.out import read_messages, read_out_text

CASES = DATA / "cscrp_messages"
# case: FileX, VBOSE, whether the files of measurements are beside the FileX, HARVS, MESOM
SETUPS = {
    "roro7401": ("RORO7401.WHX", None, True, None, None),
    "roro7401_no_files": ("RORO7401.WHX", None, False, None, None),
    "ksas8101_vbose_a": ("KSAS8101.WHX", "A", True, None, None),
    "ksas8101_harvs_a": ("KSAS8101.WHX", None, True, "A", None),
    "ksas8101_century": ("KSAS8101.WHX", None, True, None, "P"),
}


@cache
def simulated(case: str):
    """The runs of the experiment of a case, in one process."""
    filex, vbose, measured, harvs, mesom = SETUPS[case]
    observed = daily = None
    if measured:
        observed = read_observed(INPUTS / (filex[:-1] + "A"))
        filet = INPUTS / (filex[:-1] + "T")
        daily = read_observed(filet) if filet.exists() else None
    session = Session("A", outputs=["Summary.OUT", "Evaluate.OUT", "WARNING.OUT"])
    runs = []
    for treatment in range(1, RUNS[filex] + 1):
        kw = inputs(filex, treatment)
        experiment = kw["experiment"]
        controls = experiment.simulation_control(experiment.treatment(treatment).sm)
        if vbose:
            controls.outputs.vbose = vbose
        if harvs:
            controls.management.harvs = harvs
        if mesom:
            controls.methods.mesom = mesom
        runs.extend(session.run(**kw, model="CSCRP048", observed=observed, observed_daily=daily))
    return runs


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    folder = tmp_path_factory.mktemp("cscrp_messages")
    for case in SETUPS:
        with ZipFile(CASES / f"{case}.zip") as archive:
            archive.extractall(folder / case)
    return folder


def warnings(run):
    return [m for m in run.messages if m.kind == "WARNING"]


def text(message):
    """The lines of a message, a line that is the path of a file being only its name."""
    lines = [line.rstrip() for line in message.lines]
    return [
        re.split(r"[\\/]", line)[-1]
        if len(line.split()) == 1 and re.search(r"[\\/]", line)
        else line
        for line in lines
    ]


@pytest.mark.parametrize("case", SETUPS)
def test_the_warnings_are_those_of_dssat_in_their_order(case, reference):
    expected = read_messages(reference / case / "WARNING.OUT")
    assert {m.errkey for m in expected} >= {"CSCRP", "IPWTH"}
    for number, run in enumerate(simulated(case), 1):
        theirs = [m for m in expected if m.run == number]
        mine = warnings(run)
        # Every warning, of every routine, on its day and in its place
        assert [(m.errkey, m.yrdoy) for m in mine] == [(m.errkey, m.yrdoy) for m in theirs]
        for a, b in zip(mine, theirs, strict=True):
            if a.errkey != "IPWTH":  # IPWTH writes the path of the weather file
                assert text(a) == text(b), (number, a.errkey, a.yrdoy)


@pytest.mark.parametrize("year", ["year_2000", "year_missing"])
def test_the_year_of_the_measurements(year):
    """A FileA without an ADAT, whose MDAT is a day of the year, and a FileT with the anthesis.

    With a YEAR above zero the date of the maturity goes to all the stages (CRP_Output:786), and
    then the FileT does not give the anthesis: also with 2000, which adds nothing to the day.
    """
    folder = DATA / "cscrp_odd_measurements"
    weather = ["RORO7401.WTH", "RORO7501.WTH"]
    kw = arguments(folder / "RORO7401.WHX", 2, weather, "SOIL.SOL", "WHCRP048")
    observed = read_observed(folder / year / "RORO7401.WHA")
    daily = read_observed(folder / year / "RORO7401.WHT")
    session = Session("A", outputs=["WARNING.OUT"])
    (run,) = session.run(**kw, model="CSCRP048", observed=observed, observed_daily=daily)
    # The file has the three runs of the experiment: the treatment 2 is the first
    expected = [m for m in read_messages(folder / year / "WARNING.OUT") if m.run == 1]
    lines = [text(m) for m in warnings(run) if m.errkey == "CSCRP"]
    assert lines == [text(m) for m in expected if m.errkey == "CSCRP"]
    given = any("Time-course data used for ADATM" in line for m in lines for line in m)
    assert given == (year == "year_missing")


def test_the_warning_of_seasinit_follows_those_of_the_weather(reference):
    first = warnings(simulated("roro7401")[0])
    start = first[0].yrdoy or first[1].yrdoy
    opening = [m.errkey for m in first if m.yrdoy in (0, 1974305)]
    assert start in (0, 1974305)
    assert "WTHINIT" in opening and opening.index("CSCRP") > opening.index("WTHINIT")
    (message,) = [m for m in first if m.errkey == "CSCRP" and m.yrdoy == 1974305]
    assert text(message) == ["Photosynthesis method C not an option  Changed to R (RUE)"]


def test_a_missing_filet_is_told_on_the_day_of_the_harvest():
    for run in simulated("roro7401"):
        (message,) = [m for m in warnings(run) if "T-file" in m.lines[0]]
        assert text(message) == ["Could not find T-file: RORO7401.WHT"]
        assert message.yrdoy == run.summary["HDAT"]
        assert not [m for m in warnings(run) if "A-file" in m.lines[0]]


def test_a_missing_filea_is_told_with_the_file_of_the_run(reference):
    runs = simulated("roro7401_no_files")
    for run in runs:
        (message,) = [m for m in warnings(run) if "A-file" in m.lines[0]]
        assert text(message) == [
            "Could not find A-file: RORO7401.WHA",
            "Experiment file:       DSSAT48.INH",
        ]
        assert message.yrdoy == run.summary["HDAT"]
    # The measured day of the double ridges is the zero that the process starts with, and the
    # other measurements are missing.
    _, _, codes, rows = read_out_text(reference / "roro7401_no_files" / "Evaluate.OUT")[0]
    assert len(rows) == len(runs) == 8
    for run, row in zip(runs, rows, strict=True):
        assert list(run.evaluate) == codes
        assert row["DRAPM"] == "0" and run.evaluate["DRAPM"] == 0
        measured = {code for code in codes if code.endswith("M") and code not in ("DRAPM",)}
        assert {row[code] for code in measured} <= {"-99", "-99.0", "-99.00", "-99.000"}
        for code in measured:
            assert run.evaluate[code] in (-99, -99.0), code
    # With the FileA it is the day that the file gives, or -99.
    assert {run.evaluate["DRAPM"] for run in simulated("roro7401")} == {-99}


def test_an_automatic_harvest_without_a_date_is_at_maturity(reference):
    """CRP_SeasInit:2143-2158 writes the first of its two lines, after the method it changed."""
    expected = read_messages(reference / "ksas8101_harvs_a" / "WARNING.OUT")
    stock = simulated("ksas8101_vbose_a")
    for number, run in enumerate(simulated("ksas8101_harvs_a"), 1):
        mine = [text(m) for m in warnings(run) if m.errkey == "CSCRP"]
        theirs = [text(m) for m in expected if m.run == number and m.errkey == "CSCRP"]
        assert mine == theirs
        assert mine[:2] == [
            ["Photosynthesis method C not an option  Changed to R (RUE)"],
            ["No harvest date set although plantingflag set to: A"],
        ]
        # The harvest is the one at maturity of the stock experiment
        assert run.summary["HDAT"] == stock[number - 1].summary["HDAT"] == run.summary["MDAT"]


def test_century_is_told_as_not_calibrated_each_time_a_run_starts(reference):
    """CSCRP_Interface:119-125 writes it in RUNINIT, before SOILNI starts the season."""
    expected = read_messages(reference / "ksas8101_century" / "WARNING.OUT")
    for number, run in enumerate(simulated("ksas8101_century"), 1):
        theirs = [m for m in expected if m.run == number]
        mine = warnings(run)
        (note,) = [m for m in mine if m.errkey == "WHCER"]
        assert [line.rstrip() for line in note.lines] == [
            "You have selected the Century soil nutrient model.",
            "The CSCER (wheat/barley) routines have not been",
            "calibrated for use with this model.",
        ]
        (there,) = [i for i, m in enumerate(theirs) if m.errkey == "WHCER"]
        assert mine.index(note) == there
        assert (note.yrdoy, theirs[there].yrdoy) == (1981279, 1981279)
    assert not [m for m in warnings(simulated("ksas8101_harvs_a")[0]) if m.errkey == "WHCER"]


def test_the_time_course_completes_the_filea_with_all_the_files():
    for run in simulated("ksas8101_vbose_a"):
        mine = [text(m) for m in warnings(run) if m.errkey == "CSCRP"]
        assert ["Time-course data used for TNUMAMM"] in mine
        (difference,) = [m for m in mine if m[0].startswith("Pc difference")]
        assert difference[0].startswith("Pc difference between final,time-course yields =")
        assert difference[1].startswith("Final yield         ")
        assert difference[2].startswith("Time-course yield   ")
    # Without VBOSE = A the FileT is only copied to Measured.OUT.
    assert not any(
        "Time-course" in line
        for run in simulated("roro7401")
        for m in warnings(run)
        for line in m.lines
    )
