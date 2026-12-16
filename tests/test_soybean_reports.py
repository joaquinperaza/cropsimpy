"""Check DSSAT numeric reports on the coupled, mode-A soybean driver.

Run with -rxX to see pending groups, or --runxfail for the underlying failures.
The strict regression check is separate from the known discrepancies.
"""

import csv
import zipfile
from collections import Counter
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from conftest import DATA, INPUTS
from reference.report_differences import (
    PendingDifference,
    cell,
    classify,
    diagnostics,
    exceeds,
    known_differences,
)
from reference.soybean_daily import capture, compare_daily
from reference.validate_soybean import DAILY, SEASONAL, open_reports, validate

from cropsimpy.crops.crgro.model import Crgro

CASES = DATA / "soybean"


KNOWN, TIGHTER = known_differences(CASES)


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
    assert set(totals) == set(DAILY) | set(SEASONAL)
    for report, counts in totals.items():
        assert not counts["missing_rows"] and not counts["unavailable"], (report, counts)
        assert not counts["extra_rows"], (report, counts)
    assert sum(counts["compared"] for counts in totals.values()) == 7_943_655
    # Independent of the inventory of individual outstanding differences. In
    # particular, never trade a better soil residual for a regression in yield.
    assert not totals["Summary"]["large"]
    with (out / "large.csv").open() as daily, (out / "seasonal.csv").open() as seasonal:
        rows = [*csv.DictReader(daily), *csv.DictReader(seasonal)]
    assert not any(
        row["variable"] in {"CWAD", "GWAD"} for row in rows if row["file"] == "PlantGro.OUT"
    )
    pending, regressions = classify(rows, KNOWN)
    assert sum(map(len, pending.values())) + len(regressions) == sum(
        counts["large"] for counts in totals.values()
    )
    return pending, regressions, runs


def test_no_new_or_worse_differences(comparison):
    _, regressions, _ = comparison
    assert not regressions, "\n".join(regressions[:20])


@pytest.mark.parametrize(
    "group",
    [
        pytest.param(
            group,
            id=group,
            marks=pytest.mark.xfail(
                raises=PendingDifference, strict=True, reason=f"{group} vs DSSAT 4.8.6.4"
            ),
        )
        for group in sorted({value[0] for value in KNOWN.values()})
    ],
)
def test_remaining_differences(comparison, group):
    pending, _, _ = comparison
    rows = pending[group]
    if rows:
        counts = Counter(row["variable"] for row in rows)
        worst = max(rows, key=lambda row: float(row["percent_error"] or 0))
        details = ", ".join(f"{variable}={n}" for variable, n in counts.most_common())
        raise PendingDifference(
            f"{group}: {len(rows)} remaining ({details})\n"
            f"First: {diagnostics(rows[0])}\nLargest relative error: {diagnostics(worst)}"
        )


@pytest.mark.parametrize("group", sorted({KNOWN[key][0] for key in TIGHTER}))
@pytest.mark.xfail(
    raises=PendingDifference, strict=True, reason="Recover earlier per-cell accuracy against DSSAT"
)
def test_recover_prior_accuracy(comparison, group):
    """Keep earlier, tighter limits visible independently of the current regression guard."""
    pending, _, _ = comparison
    remaining = []
    for row in pending[group]:
        limit = TIGHTER.get(cell(row))
        if limit is not None and exceeds(float(row["absolute_error"]), limit):
            target = f"abs <= {limit}" if limit else "within DSSAT tolerance"
            remaining.append(f"{diagnostics(row)} (prior target: {target})")
    if remaining:
        raise PendingDifference(
            f"{group}: {len(remaining)} above prior limits\n" + "\n".join(remaining)
        )


def test_reference_inventory():
    """Check the integrity and inventory of the original Fortran fixtures."""
    with zipfile.ZipFile(CASES / "reports.zip") as archive:
        members = archive.namelist()
        assert len(members) == len(set(members)) == 631
        assert {p.split("/")[0] for p in members} == {p.stem for p in CASES.glob("*/*.SBX")}
        assert {p.split("/")[1] for p in members} == {
            f"{report}.OUT" for report in set(DAILY) | set(SEASONAL) if report != "Summary"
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


@pytest.fixture(scope="module")
def processes(comparison, daily_states):
    _, _, runs = comparison
    assert len(daily_states) == 23073
    return compare_daily(CASES, daily_states, runs)


def test_no_new_or_larger_daily_process_errors(processes):
    _, regressions = processes
    assert not regressions, "\n".join(regressions[:20])


@pytest.mark.parametrize("variable", ["rtdep", "nfixn", "wrdotn"])
@pytest.mark.xfail(
    strict=True, raises=PendingDifference, reason="Unrounded CROPGRO process vs DSSAT"
)
def test_daily_process_parity(processes, variable):
    pending, _ = processes
    if rows := pending[variable]:
        raise PendingDifference(f"{variable}: {len(rows)} days outside 5%\n" + "\n".join(rows[:5]))
