"""UFGA7901 with synthetic resin-extractable P, reference DSSAT-CSM 4.8.6.4."""

from shutil import copyfile
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS
from reference.phosphorus import BALANCES, check_balance, check_session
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


def test_daily_phosphorus_parity(case):
    """All daily plant and soil fields, including uptake in each rooted layer."""
    ref, results = case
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
                    status, _, _ = difference(text, actual[key], key)
                    assert status in ("match", "difference"), (
                        ref.name,
                        n,
                        day,
                        name,
                        key,
                        text,
                        actual[key],
                        status,
                    )
    assert compared == 45_672


def test_phosphorus_uptake_parity(cases):
    """Irrigated 12 mg/kg treatment, including the small uptake on 1979-280."""
    ref, results = cases[12]
    for name, fields in (
        ("PlantP.OUT", ("PUPD", "PTDD")),
        ("SoilPi.OUT", ("PUP4D", "PUP5D")),
    ):
        expected = read_out_text(ref / name)[0][-1]
        simulated = getattr(results[0], DAILY[name])
        for row, actual in zip(expected, simulated, strict=True):
            for field in fields:
                assert difference(row[field], actual[field], field)[0] == "match", (
                    name,
                    row["DOY"],
                    field,
                    row[field],
                    actual[field],
                )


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
