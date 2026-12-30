"""FileX fertilizer dates and treatment identifiers in the daily CSV reports."""

import csv

import pytest
from conftest import DATA, INPUTS
from reference.validate_soybean import Inputs

from cropsimpy.core.session import Session
from cropsimpy.io.csvout import write_csv
from cropsimpy.management import Experiment
from cropsimpy.management.fertilizer import FertPlace


@pytest.mark.parametrize(
    "option,day,expected",
    [("R", 1, 2000001), ("R", 366, 2000366), ("D", 367, 367)],
)
def test_short_fdate_depends_on_the_fertilizer_option(option, day, expected):
    filex = DATA / "crgro" / "SU" / "UCCO9301" / "UCCO9301.SUX"
    level = Experiment.from_filex(filex).fertilizer(1)
    level.applications[0].fday = day
    assert FertPlace(level, option, 1993001).fday[0] == expected


@pytest.mark.parametrize("code,text", [("FE002", "Ammonium sulfate"), ("IB002", ""), ("FE901", "")])
def test_the_name_of_a_fertilizer_is_that_of_its_whole_code(code, text):
    # READ_DETAIL compares the five characters: a code of an old file has no name in DETAIL.CDE.
    filex = DATA / "crgro" / "SU" / "UCCO9301" / "UCCO9301.SUX"
    level = Experiment.from_filex(filex).fertilizer(1)
    level.applications[0].fmcd = code
    fertilizer = FertPlace(level, "R", 1993001)
    assert fertilizer._described(fertilizer.fertyp[0], fertilizer.fertype_cde[0]) == text
    assert fertilizer.cde_at_end == (not text)  # And the next search in the file stops the run


@pytest.mark.parametrize("option,day", [("R", 367), ("R", 999), ("R", -1), ("D", -1)])
def test_invalid_fdate_is_rejected_before_year_expansion(option, day):
    # IPFERT in IPMAN.for checks the raw FDATE before calling Y4K_DOY.
    filex = DATA / "crgro" / "SU" / "UCCO9301" / "UCCO9301.SUX"
    level = Experiment.from_filex(filex).fertilizer(1)
    level.applications[0].fday = day
    with pytest.raises(ValueError, match="FDATE"):
        FertPlace(level, option, 1993001)


@pytest.mark.parametrize(
    "mode,name,number,trtnum",
    [("A", "UFQU9502", 14, 1), ("I", "UFGA9601", 3, 1), ("C", "UFQU9502", 14, 14)],
)
def test_daily_csv_uses_control_trtnum(mode, name, number, trtnum):
    # The first treatment in these FileX files has a number other than 1. In modes
    # A and I OPWEATH uses its position, unlike Summary.OUT and summary.csv.
    filex = DATA / "crgro" / "TM" / name / f"{name}.TMX"
    inputs = Inputs(INPUTS / "crgro", INPUTS, "TM")
    inputs.start_experiment(filex)
    outputs = {"weather.csv", "summary.csv", "RunList.OUT", "Summary.OUT"}
    inputs.session = Session(mode, outputs=outputs)
    result = inputs.run(Experiment.from_filex(filex), number)
    assert result.trtnum == result.summary["TRNO"] == number
    assert result.run_list["TRT"] == trtnum
    weather = csv.DictReader(write_csv(result, "weather.csv").splitlines())
    assert {int(row["TRTNUM"]) for row in weather} == {trtnum}
    summary = csv.DictReader(write_csv(result, "summary.csv").splitlines())
    assert int(next(summary)["TRNO"]) == number
