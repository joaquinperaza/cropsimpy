"""Check mode-A soybean runs, operations, stage dates and detailed soil balances."""

from zipfile import ZipFile

import pytest
from conftest import DATA, event_differences
from reference.supplemental_reports import check_residuals, compare_balances

from cropsimpy.io.out import read_mgmtevent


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
    return compare_balances(soybean_reference, soybean_supplemental, BALANCES)


def test_soybean_balance_sections(balance_residuals):
    check_residuals(balance_residuals, DATA / "soybean/balance_differences.txt")


@pytest.mark.parametrize("name", sorted(BALANCES))
@pytest.mark.xfail(
    strict=True, raises=AssertionError, reason="Soil balance residual vs DSSAT 4.8.6.4"
)
def test_soybean_balance_residuals(balance_residuals, name):
    errors = {key: pair for key, pair in balance_residuals.items() if key[0] == name}
    assert not errors, errors


@pytest.mark.parametrize(
    "report,experiment,run,limit",
    [
        ("SoilCBal.OUT", "IUAM9702", 2, "0.006"),
        ("SoilCBal.OUT", "NCCL8801", 13, "0.005"),
        ("SoilWatBal.OUT", "IUAM9001", 1, "0.002"),
    ],
)
@pytest.mark.xfail(strict=True, raises=AssertionError, reason="Recover 06f77c4 balance accuracy")
def test_recover_previous_final_balance(balance_residuals, report, experiment, run, limit):
    from decimal import Decimal

    key = (report, experiment, run)
    if key in balance_residuals:
        reference, value = balance_residuals[key]
        assert abs(Decimal(reference) - Decimal(value)) <= Decimal(limit)
