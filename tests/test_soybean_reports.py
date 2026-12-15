"""Check DSSAT numeric reports on the coupled, mode-A soybean driver.

Run with -rxX to see pending groups, or --runxfail for the underlying failures.
The strict regression check is separate from the known discrepancies.
"""

import csv
import math
import zipfile
from collections import Counter, defaultdict
from contextlib import ExitStack
from importlib.util import find_spec
from types import SimpleNamespace

import pytest
from conftest import DATA, INPUTS
from reference.validate_soybean import DAILY, SEASONAL, open_reports, validate

CASES = DATA / "soybean"
DRIVER = find_spec("cropsimpy.core.session") and find_spec("cropsimpy.soil.century")


class PendingDifference(AssertionError):
    """A recorded disagreement with the Docker reference that is still present."""


def known_differences():
    """Index individual cells, never a blanket exclusion for a variable or a run."""
    result = {}
    lines = (CASES / "known_differences.txt").read_text(encoding="ascii").splitlines()
    for line in lines[1:]:
        group, variable, exp, trt, day, reference, error = line.split()
        key = (exp, trt, group.split("-")[-1] + ".OUT", day, variable)
        if key in result:
            raise ValueError(f"Duplicate exception for {key}")
        result[key] = (group, reference, float(error))
    return result


KNOWN = known_differences()


def diagnostics(row):
    """Report relative and absolute errors, including differences from a printed zero."""
    day = row.get("yrdoy") or "season"
    rel = row["percent_error"]
    relative = f"{float(rel):.3f}%" if rel else row["status"]
    return (
        f"{row['experiment']} T{row['treatment']} {day} {row['file']} {row['variable']} "
        f"DSSAT={row['reference']} Python={row['python']} "
        f"abs={row['absolute_error']} ({relative})"
    )


def classify(rows, known):
    """Reject new, duplicated or larger errors before considering any xfail mark."""
    pending = defaultdict(list)
    regressions = []
    seen = set()
    for row in rows:
        if row["status"] in ("match", "difference"):
            continue
        key = (
            row["experiment"],
            row["treatment"],
            row["file"],
            row.get("yrdoy") or "-",
            row["variable"],
        )
        if key in seen or key not in known or row["status"] not in ("over_5pct", "from_zero"):
            regressions.append(diagnostics(row))
        else:
            group, reference, limit = known[key]
            error = float(row["absolute_error"])
            if reference != row["reference"] or (
                error > limit and not math.isclose(error, limit, rel_tol=1e-9, abs_tol=1e-12)
            ):
                regressions.append(f"{diagnostics(row)} (previous abs={limit})")
            else:
                pending[group].append(row)
        seen.add(key)
    return pending, regressions


@pytest.fixture(scope="module")
def comparison(tmp_path_factory):
    """Simulate each treatment once and share the results across all checks."""
    if not DRIVER:
        pytest.skip("Requires the mode-A driver with CENTURY. See tests/data/README.md")
    out = tmp_path_factory.mktemp("soybean-reports")
    args = SimpleNamespace(
        data=INPUTS / "soybean", genotypes=INPUTS, reference=CASES, only=None, quiet=True
    )
    with zipfile.ZipFile(CASES / "reports.zip") as archive, ExitStack() as stack:
        runs, totals = validate(args, open_reports(stack, out), reports=zipfile.Path(archive))
    errors = [run["error"] for run in runs if run["status"] == "error"]
    assert not errors, errors[0]
    assert len({run["experiment"] for run in runs}) == 36
    assert len({(run["experiment"], run["treatment"]) for run in runs}) == len(runs) == 189
    assert set(totals) == set(DAILY) | set(SEASONAL)
    for report, counts in totals.items():
        assert not counts["missing_rows"] and not counts["unavailable"], (report, counts)
    assert sum(counts["compared"] for counts in totals.values()) == 7_943_655
    with (out / "large.csv").open() as daily, (out / "seasonal.csv").open() as seasonal:
        rows = [*csv.DictReader(daily), *csv.DictReader(seasonal)]
    pending, regressions = classify(rows, KNOWN)
    assert sum(map(len, pending.values())) + len(regressions) == sum(
        counts["large"] for counts in totals.values()
    )
    return pending, regressions


def test_no_new_or_worse_differences(comparison):
    _, regressions = comparison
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
    pending, _ = comparison
    rows = pending[group]
    if rows:
        counts = Counter(row["variable"] for row in rows)
        worst = max(rows, key=lambda row: float(row["percent_error"] or 0))
        details = ", ".join(f"{variable}={n}" for variable, n in counts.most_common())
        raise PendingDifference(
            f"{group}: {len(rows)} remaining ({details})\n"
            f"First: {diagnostics(rows[0])}\nLargest relative error: {diagnostics(worst)}"
        )


def test_reference_inventory():
    """Check the fixtures even if this checkout has no CENTURY implementation."""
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
