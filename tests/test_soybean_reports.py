"""Check every numeric report and daily root and fixation state against DSSAT."""

import csv
import zipfile
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from conftest import DATA, INPUTS
from reference.report_differences import classify, diagnostics
from reference.soybean_daily import capture, compare_daily
from reference.validate_soybean import DAILY, SEASONAL, open_reports, validate

from cropsimpy.crops.crgro.model import Crgro

CASES = DATA / "soybean"
# Files not requested in these original soybean examples.
OTHER_REPORTS = {"FreshWt", "SoilDyn", "PlantP", "SoilPi", "SOMLITP"}


@pytest.fixture(scope="module")
def daily_states():
    return {}


@pytest.fixture(scope="module")
def comparison(tmp_path_factory, daily_states):
    """Simulate each treatment once and share the results across all checks."""
    out = tmp_path_factory.mktemp("soybean-reports")
    args = SimpleNamespace(
        data=INPUTS / "soybean", genotypes=INPUTS, reference=CASES, only=None, quiet=True
    )
    with zipfile.ZipFile(CASES / "reports.zip") as archive, ExitStack() as stack:
        stack.enter_context(patch.object(Crgro, "integr", capture(daily_states)))
        runs, totals = validate(args, open_reports(stack, out), reports=zipfile.Path(archive))
    errors = [run["error"] for run in runs if run["status"] == "error"]
    assert not errors, errors[0]
    assert len({run["experiment"] for run in runs}) == 36
    assert len({(run["experiment"], run["treatment"]) for run in runs}) == len(runs) == 189
    assert set(totals) == (set(DAILY) | set(SEASONAL)) - OTHER_REPORTS
    for report, counts in totals.items():
        assert not counts["missing_rows"] and not counts["unavailable"], (report, counts)
        assert not counts["extra_rows"], (report, counts)
    assert sum(counts["compared"] for counts in totals.values()) == 7_943_655
    assert not totals["Summary"]["large"]
    for report, counts in totals.items():
        assert counts["mismatches"] == 0, (report, counts)
    with (out / "large.csv").open() as daily, (out / "seasonal.csv").open() as seasonal:
        rows = [*csv.DictReader(daily), *csv.DictReader(seasonal)]
    violations = [row for row in rows if row["status"] != "match"]
    assert len(violations) == sum(counts["large"] for counts in totals.values())
    return violations, runs


def test_every_numeric_report_meets_tolerance(comparison):
    violations, _ = comparison
    assert not violations, "\n".join(diagnostics(row) for row in violations[:20])


def test_reference_inventory():
    """Check the integrity and inventory of the original Fortran fixtures."""
    with zipfile.ZipFile(CASES / "reports.zip") as archive:
        members = archive.namelist()
        assert len(members) == len(set(members)) == 631
        assert {p.split("/")[0] for p in members} == {p.stem for p in CASES.glob("*/*.SBX")}
        assert {p.split("/")[1] for p in members} == {
            f"{report}.OUT"
            for report in set(DAILY) | set(SEASONAL)
            if report != "Summary" and report not in OTHER_REPORTS
        }
        assert archive.testzip() is None


def test_only_existing_numeric_differences_are_expected():
    """A failure on an adjacent day, or a worse value, must not be masked."""
    old = {
        "experiment": "CASE",
        "treatment": "1",
        "file": "GHG.OUT",
        "variable": "CO2END",
        "yrdoy": "2020150",
        "reference": "100",
        "python": "107",
        "status": "over_5pct",
        "percent_error": "7",
        "absolute_error": "7",
    }
    key = ("CASE", "1", "GHG.OUT", "2020150", "CO2END")
    known = {key: ("soil-CENTURY-GHG", "100", 7.0)}
    pending, errors = classify([old], known)
    assert not errors and pending == {"soil-CENTURY-GHG": [old]}
    for changes in (
        {"yrdoy": "2020151"},
        {"treatment": "2"},
        {"variable": "CH4GED"},
        {"reference": "99"},
        {"status": "missing"},
        {"status": "invalid"},
        {"absolute_error": "8", "percent_error": "8", "python": "108"},
    ):
        assert classify([old | changes], known)[1]
    assert classify([old, old], known)[1]
    for status in ("difference", "match"):
        assert classify([old | {"status": status}], known) == ({}, [])


@pytest.mark.parametrize("sign", ["", "-"])
def test_exact_five_percent_boundary_in_printed_balances(sign):
    from reference.validate_soybean import difference

    assert difference(sign + "0.020", sign + "0.021") == ("difference", pytest.approx(0.001), 5.0)
    assert difference(sign + "0.020", sign + "0.02100001")[0] == "over_5pct"
    assert difference(sign + "0.020", sign + "0.02099999")[0] == "difference"


def test_daily_process_parity(comparison, daily_states):
    _, runs = comparison
    assert len(daily_states) == 23073
    compare_daily(CASES, daily_states, runs)
