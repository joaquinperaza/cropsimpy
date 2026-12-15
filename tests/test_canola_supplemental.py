"""Check canola run identity and the 210 development-stage records of DSSAT-CSM."""

import re
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, event_differences
from reference.overview_comparison import compare_overview
from reference.report_differences import PendingDifference
from reference.supplemental_reports import check_residuals, compare_balances, message_fields
from reference.validate_soybean import Inputs

from cropsimpy.core.session import Session
from cropsimpy.io.out import read_messages, read_mgmtevent
from cropsimpy.management import Experiment

CASES = DATA / "canola"
BALANCES = dict.fromkeys(("SoilNiBal.OUT", "SoilNoBal.OUT", "SoilWatBal.OUT", "SoilCBal.OUT"), 12)
STAGE = re.compile(r"^ [ \d]\d [A-Z]{3} ")


@pytest.fixture(scope="module")
def runs():
    """Keep treatment order and the mode-A session state within each experiment."""
    inputs = Inputs(INPUTS / "canola", INPUTS, crop="CN")
    outputs = {"RunList.OUT", "OVERVIEW.OUT", "Summary.OUT", "Evaluate.OUT", "OUTPUT.LST"}
    outputs.update({"MgmtEvent.OUT", "WARNING.OUT", "INFO.OUT", *BALANCES})
    results = {}
    for path in sorted(CASES.glob("*/*.CNX")):
        experiment = Experiment.from_filex(path)
        inputs.start_experiment(path)
        inputs.session = Session("A", outputs=outputs)
        results[path.stem] = [inputs.run(experiment, t.n) for t in experiment.treatments]
    assert len(results) == 5 and sum(map(len, results.values())) == 14
    return results


def test_canola_run_list(runs):
    with ZipFile(CASES / "supplemental.zip") as archive:
        for name, results in runs.items():
            lines = archive.read(f"{name}/RunList.OUT").decode("latin-1").splitlines()
            expected = [line.split() for line in lines[1:]]
            assert [list(map(str, r.run_list.values())) for r in results] == expected, name


def test_canola_output_list(runs):
    """Each of these single-site experiments requests the same outputs in every run."""
    with ZipFile(CASES / "supplemental.zip") as archive:
        for name, results in runs.items():
            lines = archive.read(f"{name}/OUTPUT.LST").decode("latin-1").splitlines()
            for result in results:
                assert [line.rstrip() for line in result.output_list.splitlines()] == [
                    line.rstrip() for line in lines
                ], (name, result.run)


@pytest.fixture(scope="module")
def overview_differences(runs):
    """Check headers, 210 stage records, measurements, phase summaries and yields."""
    differences = {}
    with ZipFile(CASES / "supplemental.zip") as archive:
        for name, results in runs.items():
            reference = archive.read(f"{name}/OVERVIEW.OUT").decode("latin-1")
            assert sum(bool(STAGE.match(line)) for line in reference.splitlines()) == 15 * len(
                results
            )
            text = "".join(result.overview for result in results)
            differences.update(compare_overview(name, reference, text, len(results)))
    return differences


def test_canola_complete_overview(overview_differences):
    """Any new discrepancy is a hard failure, including a change in the printed stress."""
    if overview_differences:
        assert overview_differences == {("NOTH1401", 1, "First Flwr", 66): ("0.17", "0.16")}


@pytest.mark.xfail(strict=True, raises=PendingDifference, reason="Printed first flower N stress")
def test_canola_stage_nitrogen_stress(overview_differences):
    if overview_differences:
        raise PendingDifference(overview_differences)


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    directory = tmp_path_factory.mktemp("canola-supplemental")
    with ZipFile(CASES / "supplemental.zip") as archive:
        archive.extractall(directory)
    return directory


@pytest.mark.parametrize("kind,count", [("WARNING", 8), ("INFO", 114)])
def test_canola_messages(reference, runs, kind, count):
    total = 0
    for name, results in runs.items():
        path = reference / name / f"{kind}.OUT"
        expected = read_messages(path) if path.exists() else []
        actual = [message_fields(m) for r in results for m in r.messages if m.kind == kind]
        assert actual == [message_fields(m) for m in expected], (name, kind)
        total += len(expected)
    assert total == count


def test_canola_management_events(reference, runs):
    count = 0
    for path in sorted(reference.glob("*/MgmtEvent.OUT")):
        name = path.parent.name
        for expected, result in zip(read_mgmtevent(path), runs[name], strict=True):
            issues = event_differences(expected, result.management_events, harvest_rtol=0.05)
            assert not issues, (name, result.run, issues)
            count += len(expected)
    assert count == 120


@pytest.fixture(scope="module")
def balance_residuals(reference, runs):
    by_run = {(name, r.run): r for name, results in runs.items() for r in results}
    return compare_balances(reference, by_run, BALANCES)


def test_canola_balance_sections(balance_residuals):
    check_residuals(balance_residuals, CASES / "balance_differences.txt")


@pytest.mark.parametrize("name", ["SoilWatBal.OUT", "SoilCBal.OUT"])
@pytest.mark.xfail(strict=True, raises=PendingDifference, reason="Printed soil balance residual")
def test_canola_detailed_residuals(balance_residuals, name):
    errors = {key: pair for key, pair in balance_residuals.items() if key[0] == name}
    if errors:
        raise PendingDifference(errors)
