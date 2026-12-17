"""Checks for the independent saved-output comparison, without any model run."""

import csv
import sys
from collections import Counter
from contextlib import ExitStack

import pytest
from reference import validate_soybean
from reference.validate_soybean import compare_daily, difference, open_reports, read_reference


@pytest.mark.parametrize(
    "reference,actual,status",
    [
        ("1.20", 1.204, "match"),
        # BRPI0202 T2, SoilCBalSum.OUT. Test the exact tie and both sides.
        ("168065.38", 168065.375, "match"),
        ("168065.38", 168065.37499999997, "difference"),
        ("168065.38", 168065.37500000003, "match"),
        ("1.20", 1.206, "difference"),
        ("1.20", 1.27, "over_5pct"),
        ("0.00", 0.004, "match"),
        ("0.00", 0.006, "from_zero"),
        ("-99.", -99, "match"),
        ("-99.", -98.99, "missing"),
        ("0", -99, "missing"),
        ("*****", 10.0, "overflow"),
        ("-0.10", -0.11, "over_5pct"),
        ("1.0", None, "absent"),
        ("1.0", float("nan"), "invalid"),
    ],
)
def test_printed_precision_and_sentinels(reference, actual, status):
    assert difference(reference, actual)[0] == status


def test_fixed_width_adjacent_fields(tmp_path):
    (tmp_path / "PlantC.OUT").write_text(
        "*RUN   1: treatment\n@YEAR DOY   DAS    PHAD    CMAD\n 1985 240    50  3.0000-12.1222\n",
        encoding="latin-1",
    )
    row = read_reference(tmp_path)[1]["PlantC"][0]
    assert row["PHAD"] == "3.0000"
    assert row["CMAD"] == "-12.1222"


def test_compare_only_printed_dates_and_preserve_repeated_rows(tmp_path):
    # An output interval of three days, with an extra harvest output and two
    # observations on the same date. The season crosses a calendar year.
    def row(day, value):
        year, doy = divmod(day, 1000)
        return {"YEAR": str(year), "DOY": str(doy), "DAS": str(doy), "PHAD": value}

    expected = [
        row(1985365, "1.00"),
        row(1986003, "4.00"),
        row(1986003, "5.00"),
        row(1986004, "6.00"),
    ]
    simulated = [
        row(1985365, 1),
        row(1986001, 2),
        row(1986002, 3),
        row(1986003, 4),
        row(1986003, 5),
        row(1986004, 6),
    ]
    with ExitStack() as stack:
        writers = open_reports(stack, tmp_path)
        stats = compare_daily(writers, ("TEST", 1, 1, "ETPhot.OUT"), expected, simulated)
    assert stats["compared"] == 16
    assert stats["extra_rows"] == 2
    assert not stats["mismatches"]
    assert not stats["missing_rows"]
    with (tmp_path / "rows.csv").open() as rows:
        assert [r["yrdoy"] for r in csv.DictReader(rows)] == ["1986001", "1986002"]


@pytest.mark.parametrize("flag", ["--strict", "--check-tolerance"])
def test_extra_dates_alone_fail_coverage(tmp_path, monkeypatch, flag):
    """Matching values on common dates cannot hide an incorrect print interval."""
    totals = {"PlantGro": Counter(compared=3, extra_rows=1)}
    monkeypatch.setattr(validate_soybean, "validate", lambda args, writers: ([], totals))
    folder = str(tmp_path)
    args = ["validator", "--reference", folder, "--data", folder, "--out", folder, flag]
    monkeypatch.setattr(sys, "argv", args)
    assert validate_soybean.main() == 1


def test_calendar_dates_are_not_percentages():
    assert difference("1997267", 1997268, "MDAT")[0] == "discrete"
    assert difference("1997267", 1997267, "MDAT")[0] == "match"
    assert difference("-99", 1997267, "MDAT")[0] == "missing"
    for code in ("PD1PS", "EDAPM", "R8APS", "NDCH4"):
        assert difference("63", 64, code)[0] == "discrete"


def test_daily_grain_and_biomass_report(tmp_path):
    expected = [{"YEAR": "2020", "DOY": "10", "DAS": "5", "CWAD": "200", "GWAD": "0"}]
    simulated = [{"YEAR": 2020, "DOY": 10, "DAS": 5, "CWAD": 190, "GWAD": 0}]
    with ExitStack() as stack:
        writers = open_reports(stack, tmp_path)
        stats = compare_daily(writers, ("TEST", 1, 1, "PlantGro.OUT"), expected, simulated)
    assert stats["large"] == 0
    with (tmp_path / "growth.csv").open() as rows:
        row = next(csv.DictReader(rows))
    assert float(row["CWAD_delta"]) == -10
    assert float(row["CWAD_pct"]) == -5
    assert float(row["GWAD_delta"]) == 0
    assert row["GWAD_pct"] == ""


def test_negative_net_carbon_can_print_as_missing_code():
    assert difference("-99", -98.75, "CO2ENC")[0] == "match"
    assert difference("-99", -99.515625, "CO2ENC")[0] == "difference"
    assert difference("-99", -105.0, "CCEQC")[0] == "over_5pct"
    assert difference("-99", -98.75, "MDAT")[0] == "missing"
