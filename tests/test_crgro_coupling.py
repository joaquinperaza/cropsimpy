"""CROPGRO treatment inputs, layer matching and links between the DSSAT files."""

import pytest
from conftest import DATA, INPUTS, arguments

from cropsimpy.core.simulation import simulate
from cropsimpy.management import Experiment
from cropsimpy.management.fertilizer import FertPlace
from cropsimpy.management.irrigation import Irrig
from cropsimpy.soil import Soil
from cropsimpy.soil.soildyn import read_soil


def experiment(name):
    return Experiment.from_filex(DATA / "soybean" / name / f"{name}.SBX")


def test_analysis_is_matched_to_profile_layers_only_with_nitrogen():
    exp = experiment("PARA1801")
    analysis = exp.soil_analysis(1)
    assert analysis.layers[1].saoc == 86.0
    profile = Soil.from_sol(INPUTS / "soybean/Soil/BR.SOL", "BRPA080004")
    initial = exp.initial_condition(1)
    matched, _ = read_soil(profile, "2", "Y", initial, "Y", analysis)
    assert matched.bd[1:4] == pytest.approx([0.9, 1.0, 0.97])
    assert matched.oc[1:4] == pytest.approx([1.18, 43.6, 29.0])
    assert matched.ph[1:4] == pytest.approx([5.8, 5.55, 5.03])

    unmodified, _ = read_soil(profile, "2", "Y", initial, "N", analysis)
    assert unmodified.bd[1:4] == pytest.approx([1.02, 1.09, 1.3])
    assert unmodified.oc[1:4] == pytest.approx([0.9, 0.9, 0.7])
    assert unmodified.ph[1:4] == pytest.approx([5.8, 5.8, 5.5])


def test_soil_analysis_survives_json_without_local_file_paths():
    exp = experiment("PARA1801")
    text = exp.to_json()
    assert str(DATA) not in text
    assert Experiment.from_json(text).soil_analysis(1) == exp.soil_analysis(1)


def test_fertilizer_accepts_right_aligned_numeric_codes():
    fert = FertPlace(experiment("UCEA7701").fertilizer(1), "R", 1977140)
    assert fert.fertyp == [1]
    assert fert.metfer == [2]
    assert fert.anfer == [17.0]


def test_zero_irrigation_on_day_zero_of_next_year():
    level = experiment("UFGA7601").irrigation(1)
    schedule = Irrig(level, "R", "Y", 1976126)
    assert schedule.amir == [10.0, 15.0, 25.0, 25.0]
    assert schedule.julapl == [1976126, 1976132, 1976204, 1976246]
    level.events[-1].irval = 1.0
    with pytest.raises(ValueError, match="no date"):
        Irrig(level, "R", "Y", 1976126)


def test_filea_is_chosen_by_experiment_and_treatment():
    inputs = arguments(
        DATA / "soybean/CLMO8501/CLMO8501.SBX",
        1,
        ["soybean/Weather/CLMO8501.WTH"],
        "soybean/Soil/SOIL.SOL",
        "SBGRO048",
    )
    result = simulate(**inputs, run=2)
    assert result.evaluate["RUN"] == 2
    assert result.evaluate["TN"] == 1
    assert result.evaluate["HWAMM"] == 2271.0
    assert result.evaluate["HWAMS"] == 2495
