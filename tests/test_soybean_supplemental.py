"""Check mode-A soybean runs, operations, stage dates and detailed soil balances."""

from collections import Counter
from decimal import Decimal
from zipfile import ZipFile

import pytest
from conftest import DATA, event_differences
from reference.validate_soybean import difference

from cropsimpy.core.outputs import OUTPUT_FILES
from cropsimpy.io.out import read_balance_report, read_mgmtevent


def test_soybean_run_list(soybean_reference, soybean_supplemental):
    expected = {}
    for path in soybean_reference.glob("*/RunList.OUT"):
        for run, line in enumerate(path.read_text("latin-1").splitlines()[1:], 1):
            expected[path.parent.name, run] = line.split()
    assert len({exp for exp, _ in expected}) == 36
    assert expected == {
        key: list(map(str, result.run_list.values()))
        for key, result in soybean_supplemental.items()
    }


def test_soybean_management_events(soybean_reference, soybean_supplemental):
    runs = stages = operations = 0
    for path in sorted(soybean_reference.glob("*/MgmtEvent.OUT")):
        for expected in read_mgmtevent(path):
            key = (path.parent.name, int(expected[0]["RUN"]))
            runs += 1
            stages += sum(bool(row["STNAME"]) for row in expected)
            operations += sum(not row["STNAME"] for row in expected)
            actual = soybean_supplemental[key].management_events
            issues = event_differences(expected, actual, harvest_rtol=0.05)
            assert not issues, (key, issues)
    assert (runs, stages, operations) == (42, 539, 218)


BALANCES = {"SoilNiBal.OUT": 140, "SoilNoBal.OUT": 140, "SoilWatBal.OUT": 174, "SoilCBal.OUT": 178}


def test_supplemental_inventory():
    with ZipFile(DATA / "soybean/supplemental.zip") as archive:
        names = archive.namelist()
        assert len(names) == len(set(names)) == 293
        assert {name.split("/")[1] for name in names} == {
            "OUTPUT.LST",
            "INFO.OUT",
            "WARNING.OUT",
            "OVERVIEW.OUT",
            "RunList.OUT",
            "MgmtEvent.OUT",
            *BALANCES,
        }
        assert archive.testzip() is None


@pytest.fixture(scope="module")
def balance_residuals(soybean_reference, soybean_supplemental):
    """Check labels, dates, numeric fields and report boundaries across all 632 sections."""
    counts = Counter()
    outside = {}
    for name in BALANCES:
        for path in sorted(soybean_reference.glob("*/" + name)):
            for expected in read_balance_report(path):
                key = (path.parent.name, expected.run)
                report = getattr(soybean_supplemental[key], OUTPUT_FILES[name].attribute)
                assert expected.rows == report["daily"] == [], (key, name)
                actual = report["season"].splitlines()
                for i, (left, right) in enumerate(zip(expected.season, actual, strict=True), 1):
                    for j, (ref, value) in enumerate(
                        zip(left.split(), right.split(), strict=True), 1
                    ):
                        if ref == value:
                            continue
                        status, *_ = difference(ref, value)
                        if status in ("match", "difference"):
                            continue
                        assert status in ("over_5pct", "from_zero"), (key, name, left, right)
                        # Every known difference is in the final residual, never in a flux or stock.
                        assert i == len(actual) and j == len(right.split()), (
                            key,
                            name,
                            left,
                            right,
                        )
                        ident = (name, *key)
                        assert ident not in outside
                        outside[ident] = ref, value
                counts[name] += 1
    assert counts == BALANCES
    return outside


def test_soybean_balance_sections(balance_residuals):
    """Any new or larger residual discrepancy is a hard failure, including from zero."""
    records = (DATA / "soybean/balance_differences.txt").read_text("ascii").splitlines()
    known = {}
    for record in records[1:]:
        name, experiment, run, printed, limit = record.split()
        key = (name, experiment, int(run))
        assert key not in known
        known[key] = printed, Decimal(limit)
    for key, (ref, value) in balance_residuals.items():
        assert key in known, (key, ref, value)
        reference, limit = known[key]
        assert reference == ref
        assert abs(Decimal(value) - Decimal(ref)) <= limit, (key, ref, value)


@pytest.mark.parametrize("name", sorted(BALANCES))
@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="Soil balance residual vs DSSAT 4.8.6.4"
)
def test_soybean_balance_residuals(balance_residuals, name):
    errors = {key: pair for key, pair in balance_residuals.items() if key[0] == name}
    assert not errors, errors
