"""UFGA7901 with synthetic resin-extractable P, reference DSSAT-CSM 4.8.6.4."""

from shutil import copyfile
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS
from reference.phosphorus import BALANCES, check_balance, check_session
from reference.report_differences import PendingDifference, exceeds
from reference.validate_soybean import Inputs, difference

from cropsimpy.core.session import Session
from cropsimpy.io.out import read_out_text, read_summary_text
from cropsimpy.management import Experiment

DAILY = {
    "PlantGro.OUT": "daily",
    "PlantC.OUT": "plant_c",
    "PlantN.OUT": "plant_n",
    "PlantP.OUT": "plant_p",
    "SoilPi.OUT": "soil_p",
    "SoilOrg.OUT": "soil_organic",
}
OUTPUTS = set(DAILY) | {
    "Summary.OUT",
    "PlantPBal.OUT",
    "SoilPBalSum.OUT",
    "SoilPiBal.OUT",
    "SoilPoBal.OUT",
}


def simulate_case(folder, outputs):
    inputs = Inputs(INPUTS / "soybean", INPUTS)
    filex = folder / "UFGA7901.SBX"
    experiment = Experiment.from_filex(filex)
    inputs.start_experiment(filex)
    inputs.session = Session("A", outputs=outputs)
    return [inputs.run(experiment, trt.n) for trt in experiment.treatments]


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    folder = tmp_path_factory.mktemp("sbp")
    with ZipFile(DATA / "ufga7901_phosphorus.zip") as archive:
        archive.extractall(folder)
    return {ppm: run_variant(folder / str(ppm)) for ppm in (1, 12)}


def run_variant(ref):
    for suffix in ("SBA", "SBT"):
        name = f"UFGA7901.{suffix}"
        copyfile(DATA / "soybean" / "UFGA7901" / name, ref / name)
    results = simulate_case(ref, OUTPUTS)
    assert len(results) == 2
    return ref, results


@pytest.fixture(scope="module", params=[1, 12], ids=["1ppm", "12ppm"])
def case(request, cases):
    return cases[request.param]


def test_summary_and_p_stress(case):
    ref, results = case
    # Running without any P output must still simulate P uptake and stress.
    summaries = simulate_case(ref, {"Summary.OUT"})
    for n, (target, result, brief) in enumerate(
        zip(read_summary_text(ref / "Summary.OUT"), results, summaries, strict=True), 1
    ):
        assert len(target) == 99
        for key, text in target.items():
            value = result.summary[key]
            assert difference(text, value, key)[0] in ("match", "difference"), (n, key, text, value)
            assert brief.summary[key] == value
        assert result.summary["PUPC"] > 0
        assert result.plant_p_balance["season"]
        assert result.inorganic_p_balance["season"]
        assert result.organic_p_balance["season"]
        assert result.plant_p[-1]["PUPC"] == pytest.approx(result.summary["PUPC"], rel=1e-5)
        assert max(row["PST1A"] for row in result.plant_p) > 0


# One uptake on 1979-280 in the irrigated, 12 mg/kg variant. The plant prints
# the total twice, at different resolutions, and SoilPi prints its distribution.
# Keep individual limits separate from the original 189-treatment inventory.
PENDING = {
    ("PlantP.OUT", "PUPD"): ("0.0040", 0.002431134166384134),
    ("PlantP.OUT", "PTDD"): ("0.00", 0.006431134166384134),
    ("SoilPi.OUT", "PUP4D"): ("0.000", 0.0006660765009313509),
    ("SoilPi.OUT", "PUP5D"): ("0.000", 0.0006829830896067601),
}


def compare_daily(case):
    ref, results = case
    pending = {}
    compared = 0
    for name, attr in DAILY.items():
        tables = read_out_text(ref / name)
        for n, (table, result) in enumerate(zip(tables, results, strict=True), 1):
            run, _, _, rows = table
            assert n == run and rows
            for expected, actual in zip(rows, getattr(result, attr), strict=True):
                day = int(expected["YEAR"]) * 1000 + int(expected["DOY"])
                for key, text in expected.items():
                    compared += 1
                    status, error, _ = difference(text, actual[key], key)
                    if status in ("match", "difference"):
                        continue
                    where = (ref.name, n, day, name, key, text, actual[key], status)
                    assert status in ("over_5pct", "from_zero"), where
                    assert (ref.name, n, day) == ("12", 1, 1979280), where
                    assert (name, key) in PENDING and (name, key) not in pending, where
                    printed, limit = PENDING[name, key]
                    assert text == printed and not exceeds(error, limit), where
                    pending[name, key] = where
    assert compared == 45_672
    return pending


@pytest.fixture(scope="module")
def daily_differences(cases):
    return {ppm: compare_daily(case) for ppm, case in cases.items()}


def test_no_new_or_larger_daily_differences(daily_differences):
    assert daily_differences[1] == {}
    assert daily_differences[12].keys() <= PENDING.keys()


@pytest.mark.xfail(strict=True, raises=PendingDifference, reason="UFGA7901 P uptake at 12 ppm")
def test_phosphorus_uptake_parity(daily_differences):
    if daily_differences[12]:
        raise PendingDifference(list(daily_differences[12].values()))


@pytest.mark.parametrize("name", BALANCES)
def test_soybean_p_balances(case, name):
    ref, results = case
    check_balance(ref, results, name)


def test_soybean_p_summary(case):
    ref, results = case
    check_session(ref, results, count=1)


def test_missing_p_data_stops_the_run():
    # The original FileX has no selected soil analysis. Fortran stops at SPINIT
    # if PHOSP is enabled without supplying a P measurement.
    path = DATA / "soybean" / "UFGA7901" / "UFGA7901.SBX"
    experiment = Experiment.from_filex(path)
    experiment.simulation_control(1).options.phosp = "Y"
    inputs = Inputs(INPUTS / "soybean", INPUTS)
    inputs.start_experiment(path)
    with pytest.raises(ValueError, match="no measured phosphorus"):
        inputs.run(experiment, 1)
