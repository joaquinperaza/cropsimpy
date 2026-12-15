"""Check DSSAT numeric reports on the coupled, mode-A soybean driver.

Run with -rxX to see pending groups, or --runxfail for the underlying failures.
The strict regression check is separate from the known discrepancies.
"""

import csv
import math
import zipfile
from collections import Counter, defaultdict
from contextlib import ExitStack
from types import SimpleNamespace

import pytest
from conftest import DATA, INPUTS
from reference.validate_soybean import DAILY, SEASONAL, open_reports, validate

CASES = DATA / "soybean"


class PendingDifference(AssertionError):
    """A recorded disagreement with the Docker reference that is still present."""


def known_differences():
    """Index individual cells, never a blanket exclusion for a variable or a run."""
    result = {}
    tighter = {}
    lines = (CASES / "known_differences.txt").read_text(encoding="ascii").splitlines()
    for line in lines[1:]:
        group, variable, exp, trt, day, reference, error, prior = line.split()
        key = (exp, trt, group.split("-")[-1] + ".OUT", day, variable)
        if key in result:
            raise ValueError(f"Duplicate exception for {key}")
        result[key] = (group, reference, float(error))
        if prior != "-":
            if not 0 <= float(prior) < float(error):
                raise ValueError(f"Invalid prior limit for {key}")
            tighter[key] = float(prior)
    return result, tighter


KNOWN, TIGHTER = known_differences()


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


def cell(row):
    return (
        row["experiment"],
        row["treatment"],
        row["file"],
        row.get("yrdoy") or "-",
        row["variable"],
    )


def exceeds(error, limit):
    return error > limit and not math.isclose(error, limit, rel_tol=1e-9, abs_tol=1e-12)


def classify(rows, known):
    """Reject new, duplicated or larger errors before considering any xfail mark."""
    pending = defaultdict(list)
    regressions = []
    seen = set()
    for row in rows:
        if row["status"] in ("match", "difference"):
            continue
        key = cell(row)
        if key in seen or key not in known or row["status"] not in ("over_5pct", "from_zero"):
            regressions.append(diagnostics(row))
        else:
            group, reference, limit = known[key]
            error = float(row["absolute_error"])
            if reference != row["reference"] or exceeds(error, limit):
                regressions.append(f"{diagnostics(row)} (previous abs={limit})")
            else:
                pending[group].append(row)
        seen.add(key)
    return pending, regressions


@pytest.fixture(scope="module")
def comparison(tmp_path_factory):
    """Simulate each treatment once and share the results across all checks."""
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


@pytest.mark.parametrize("group", sorted({KNOWN[key][0] for key in TIGHTER}))
@pytest.mark.xfail(
    raises=PendingDifference, strict=True, reason="Recover earlier per-cell accuracy against DSSAT"
)
def test_recover_prior_accuracy(comparison, group):
    """Keep earlier, tighter limits visible independently of the current regression guard."""
    pending, _ = comparison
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
