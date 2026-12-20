"""Check each file written by DSSAT in CSV mode against the coupled CERES runs."""

import json
from hashlib import sha256

import pytest
from test_ceres_coupled import EXPERIMENTS, INPUTS, REF, _genotypes, _soil

from cropsimpy.core.outputs import default_outputs
from cropsimpy.core.session import simulate_treatments
from cropsimpy.io.csvout import CSV_FILES, write_csv
from cropsimpy.io.observed import read_observed_text
from cropsimpy.management import Experiment
from cropsimpy.weather import Weather


def fingerprint(text):
    """Hash all lines, including headers, preserving decimals, blanks and field order."""
    lines = text.splitlines()
    return [len(lines), sha256("\n".join(lines).encode("latin-1")).hexdigest()]


@pytest.mark.parametrize("name", EXPERIMENTS)
def test_ceres_csv(name):
    crop, count, stations = EXPERIMENTS[name]
    experiment = Experiment.from_filex(INPUTS / f"{name}.{crop}X")
    for controls in experiment.simulation_controls:
        controls.outputs.fmopt = "C"
    weather = Weather.from_wth(*(INPUTS / f"{station}.WTH" for station in stations))
    profiles = [_soil(experiment, trt, crop) for trt in experiment.treatments]
    observations = INPUTS / f"{name}.{crop}A"
    results = simulate_treatments(
        experiment,
        weather=weather,
        soil={soil.id: soil for soil in profiles},
        genotypes=_genotypes,
        observed=read_observed_text(observations) if observations.exists() else None,
        outputs=default_outputs() | set(CSV_FILES) | {"OUTPUT.LST"},
        rnmode="A",
    )
    assert len(results) == count
    files = json.loads((REF / "csv.json").read_text())[name]
    for filename, expected in files.items():
        text = write_csv(results, filename)
        assert text is not None, filename
        assert fingerprint(text) == expected, (name, filename)
