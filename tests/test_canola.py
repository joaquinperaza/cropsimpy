"""Compare CROPGRO canola with unmodified DSSAT-CSM 4.8.6.4 mode A runs."""

import csv
import zipfile
from contextlib import ExitStack
from functools import lru_cache
from types import SimpleNamespace

import pytest
from conftest import DATA, INPUTS
from reference.report_differences import PendingDifference, classify, diagnostics, known_differences
from reference.validate_soybean import Inputs, difference, open_reports, read_reference, validate

from cropsimpy.core.fortran import single
from cropsimpy.core.simulation import simulate
from cropsimpy.io.observed import read_observed
from cropsimpy.management import Experiment

CASES = {"NOTH1201": 4, "NOTH1301": 4, "NOTH1401": 4, "USON0801": 1, "USOT0801": 1}
REFERENCES = DATA / "canola"
DRIVERS = INPUTS / "canola"


def run_experiment(name):
    """Use one session for the complete FileX in treatment order, including zero N."""
    filex = REFERENCES / name / f"{name}.CNX"
    experiment = Experiment.from_filex(filex)
    inputs = Inputs(DRIVERS, INPUTS, crop="CN")
    inputs.start_experiment(filex)
    return [inputs.run(experiment, trt.n) for trt in experiment.treatments]


@lru_cache(maxsize=1)
def experiment_results(name):
    """Keep the original mode A run order, even when pytest selects a single treatment."""
    with zipfile.ZipFile(REFERENCES / "reports.zip") as archive:
        tables = read_reference(REFERENCES / name, zipfile.Path(archive) / name)
    results = run_experiment(name)
    assert len(results) == CASES[name]
    assert set(tables) == set(range(1, CASES[name] + 1))
    return tables, results


def check_record(expected, actual, where):
    """Enforce printed precision or 5% relative error, with exact dates and stages."""
    for code, printed in expected.items():
        value = actual[code]
        status, error, percent = difference(printed, value, code)
        if code in {"R#", "O#", "P#", "WYEAR", "HYEAR", "NDCH", "GSTD"}:
            assert value == int(printed), (where, code, printed, value)
        assert status in ("match", "difference"), (
            where,
            code,
            f"DSSAT={printed}",
            f"Python={value}",
            status,
            error,
            percent,
        )


@pytest.mark.parametrize(
    "name,run",
    [
        pytest.param(name, run, id=f"{name}-{run}")
        for name, count in CASES.items()
        for run in range(1, count + 1)
    ],
)
def test_canola_against_dssat(name, run):
    tables, results = experiment_results(name)
    result = results[run - 1]
    summary = tables[run]["Summary"]
    assert int(summary["TRNO"]) == result.trtnum == run
    assert len(summary) == 99
    check_record(summary, result.summary, "Summary.OUT")
    assert result.summary["CR"] == "CN"
    if name.startswith("NOTH"):
        # All twelve request SYMBI=Y. IPSIM forces it off for non-legumes.
        assert result.summary["NFXM"] == 0
    check_record(tables[run]["Evaluate"], result.evaluate, "Evaluate.OUT")
    records = tables[run]["PlantGro"]
    assert len(records) == len(result.daily) > 0
    # DSSAT writes four soil layers for Ottana and seven for the other sites.
    columns = 42 if name == "USON0801" else 45
    for expected, actual in zip(records, result.daily, strict=True):
        assert len(expected) == columns
        check_record(expected, actual, f"PlantGro.OUT {expected['YEAR']}-{expected['DOY']}")

    for table, rows in (("PlantN", result.plant_n), ("PlantC", result.plant_c)):
        assert len(rows) == len(records)
        for ref, row in zip(tables[run][table], rows, strict=True):
            check_record(ref, row, f"{table}.OUT {ref['YEAR']}-{ref['DOY']}")


def test_canola_first_flower_stress_before_printing():
    """Check the independent daily REAL trace behind the 0.17 vs 0.16 in OVERVIEW.OUT."""
    _, results = experiment_results("NOTH1401")
    trace = REFERENCES / "NOTH1401" / "first_flower_nstres.txt"
    lines = trace.read_text(encoding="ascii").splitlines()[1:]
    expected = {int(day): float(n) for day, n in (line.split() for line in lines)}
    assert list(expected) == list(range(2014165, 2014192))
    # NSTD is 1 - NSTRES. This experiment prints daily.
    actual = {r["YEAR"] * 1000 + r["DOY"]: 1 - r["NSTD"] for r in results[0].daily}
    ref_total = total = 0.0
    for day, value in expected.items():
        assert actual[day] == pytest.approx(value, rel=0.0001), day
        ref_total = single(ref_total + single(value))
        total = single(total + single(actual[day]))
    # Same sequence of REAL operations as OPVIEW, before F5.2 formatting.
    reference = single(1 - single(ref_total / len(lines)))
    simulated = single(1 - single(total / len(lines)))
    assert f"{reference:.2f}" == "0.17"
    assert simulated == pytest.approx(reference, rel=0.0001)


@pytest.mark.parametrize("name", ["USON0801", "USOT0801"])
@pytest.mark.parametrize("provided", [False, True], ids=["auto", "read_observed"])
def test_canola_cross_year_measurements(name, provided):
    """Resolve bare days of year relative to planting, including user-supplied FileA."""
    filex = REFERENCES / name / f"{name}.CNX"
    exp = Experiment.from_filex(filex)
    field = exp.field(1)
    inputs = Inputs(DRIVERS, INPUTS, crop="CN")
    cultivar, ecotype = inputs.genotype(exp.cultivar(1).ingeno)
    result = simulate(
        exp,
        1,
        weather=inputs.weather(field.wsta, exp.simulation_control(1).general.sdate.year),
        soil=inputs.soil(field.id_soil),
        cultivar=cultivar,
        ecotype=ecotype,
        species=inputs.species,
        observed=read_observed(filex.with_suffix(".CNA")) if provided else None,
        outputs={"Evaluate.OUT"},
    )
    with zipfile.ZipFile(REFERENCES / "reports.zip") as archive:
        expected = read_reference(REFERENCES / name, zipfile.Path(archive) / name)[1]["Evaluate"]
    assert result.evaluate["CR"] == "CN"
    measured = {k: float(v) for k, v in expected.items() if k.endswith("M")}
    assert len(measured) == 27
    assert {k: result.evaluate[k] for k in measured} == measured


KNOWN, _ = known_differences(REFERENCES)


@pytest.fixture(scope="module")
def comparison(tmp_path_factory):
    """Run the full numeric comparison, including the soil and gas reports."""
    out = tmp_path_factory.mktemp("canola-reports")
    args = SimpleNamespace(
        data=DRIVERS, genotypes=INPUTS, reference=REFERENCES, only=None, quiet=True, crop="CN"
    )
    with zipfile.ZipFile(REFERENCES / "reports.zip") as archive, ExitStack() as stack:
        runs, totals = validate(args, open_reports(stack, out), reports=zipfile.Path(archive))
    assert [(r["experiment"], r["treatment"]) for r in runs] == [
        (name, trt) for name, count in CASES.items() for trt in range(1, count + 1)
    ]
    for run in runs:
        assert run["status"] == "completed", run.get("error")
    assert len(totals) == 24
    assert sum(t["compared"] for t in totals.values()) == 706_517
    assert totals["PlantGro"]["reference_rows"] == 1_687
    for report, counts in totals.items():
        assert not counts["missing_rows"] and not counts["extra_rows"], (report, counts)
        assert not counts["unavailable"], (report, counts)
    with (out / "large.csv").open() as daily, (out / "seasonal.csv").open() as seasonal:
        pending, regressions = classify([*csv.DictReader(daily), *csv.DictReader(seasonal)], KNOWN)
    assert sum(map(len, pending.values())) + len(regressions) == sum(
        counts["large"] for counts in totals.values()
    )
    return pending, regressions


def test_recorded_soil_model_matches_each_filex():
    """Keep a soil residual with the model actually selected for that treatment."""
    models = {}
    for name in CASES:
        experiment = Experiment.from_filex(REFERENCES / name / f"{name}.CNX")
        for treatment in experiment.treatments:
            method = experiment.simulation_control(treatment.sm).methods.mesom
            models[name, str(treatment.n)] = {"G": "Godwin", "P": "CENTURY"}[method]
    for (name, number, *_), (group, _, _) in KNOWN.items():
        assert group.split("-")[1] == models[name, number], (name, number, group)


def test_canola_no_new_or_larger_differences(comparison):
    _, regressions = comparison
    assert not regressions, "\n".join(regressions[:20])


@pytest.mark.parametrize("group", sorted({value[0] for value in KNOWN.values()}))
@pytest.mark.xfail(strict=True, raises=PendingDifference, reason="Remaining DSSAT soil differences")
def test_canola_soil_parity(comparison, group):
    """Only recorded and bounded cells may reach this expected failure."""
    pending, _ = comparison
    if pending[group]:
        raise PendingDifference("\n".join(diagnostics(row) for row in pending[group]))
