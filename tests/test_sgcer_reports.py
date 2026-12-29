"""Reports, photoperiod coefficients and simultaneous pest damage in CERES-Sorghum."""

import gzip
from datetime import datetime

import pytest
from conftest import DATA, INPUTS, arguments, differences, printed_tolerance, read_summary

from cropsimpy.core.dates import from_yrdoy
from cropsimpy.core.simulation import simulate
from cropsimpy.crops import sgcer
from cropsimpy.crops.summary import env_summary_text, evaluate_text
from cropsimpy.io.observed import read_observed_text
from cropsimpy.io.out import read_out_text

REFERENCE = DATA / "sgcer_reports"


def _inputs():
    return arguments(INPUTS / "ITHY8001.SGX", 1, ("ITHY8001.WTH",), "CERES-SG.SOL", "SGCER048")


def _lines(report):
    # The DSSAT version line includes the date, time and build branch.
    return [line for line in report.splitlines() if "DSSAT Cropping System Model Ver." not in line]


def test_reports_with_observations():
    inputs = _inputs()
    observed = read_observed_text(INPUTS / "ITHY8001.SGA")
    result = simulate(**inputs, observed=observed)
    now = datetime.now()
    for filename, report in (
        ("OVERVIEW.OUT", result.overview),
        ("Evaluate.OUT", evaluate_text(result.evaluate, inputs["experiment"].description, now)),
        ("EnvSum.OUT", env_summary_text(result.env_summary, now)),
    ):
        assert _lines(report) == _lines((REFERENCE / filename).read_text(encoding="latin1"))
    assert "PBASE" not in result.overview


def test_short_day_cultivar():
    inputs = _inputs()
    inputs["cultivar"].coefficients.update(PBASE=12.0, PSAT=11.0)
    result = simulate(**inputs)
    assert " PBASE  : 12.00  PSAT   : 11.00" in result.overview.splitlines()
    assert result.summary["ADAT"] == 1980230
    assert result.summary["MDAT"] == 1980272
    assert round(result.summary["HWAM"]) == 5012


def test_zero_photosynthesis_shortens_grain_filling_even_without_water_stress():
    inputs = _inputs()
    experiment = inputs["experiment"]
    options = experiment.simulation_control(1).options
    options.water = options.nitro = "N"
    weather = inputs["weather"]
    cold_day = weather.day(from_yrdoy(1980250))
    cold_day.tmax, cold_day.tmin, cold_day.rain = 7.0, 2.0, 0.0
    result = simulate(**inputs)
    run = sgcer.inputs_from_experiment(experiment, 1, genotype_dir=INPUTS)
    potential = sgcer.potential_phenology(run, weather)
    assert result.summary["MDAT"] == potential.mdate == 1980252
    assert round(result.summary["HWAM"]) == 3021


def test_partial_harvest_reports_grain_and_stover_in_kg_per_ha():
    inputs = _inputs()
    harvest = inputs["experiment"].simulation_control(1).harvest
    harvest.hpcnp, harvest.hpcnr = 75.0, 40.0
    result = simulate(**inputs)
    assert round(result.summary["HWAM"]) == 5465
    assert round(result.summary["HWAH"]) == 4099
    assert round(result.summary["BWAH"]) == 3074


def test_simultaneous_damage(tmp_path):
    inputs = _inputs()
    switches = inputs["experiment"].simulation_control(1)
    switches.options.dises = "Y"
    switches.outputs.diout = "Y"
    result = simulate(**inputs, path_t=REFERENCE / "ITHY8001.SGT")

    assert "Pest.OUT" in result.output_list
    file = tmp_path / "Pest.OUT"
    file.write_bytes(gzip.decompress((REFERENCE / "Pest.OUT.gz").read_bytes()))
    ((_, _, codes, expected),) = read_out_text(file)
    assert len(result.pest) == len(expected) == 114
    assert list(result.pest[0]) == codes
    assert not differences(expected, result.pest, codes)
    row = next(row for row in result.pest if row["DOY"] == 248)
    assert all(row[key] > 0 for key in ("DLFM", "DSTM", "DRTM", "DSDM", "DASM"))
    summary = read_summary(REFERENCE / "PestSummary.OUT")
    compared = [key for key in summary if key in result.summary.values]
    assert len(compared) == 83
    for key in compared:
        printed = summary[key]
        assert result.summary[key] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), key
