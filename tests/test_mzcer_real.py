"""REAL arithmetic along the fertilizer, soil and crop path in CERES-Maize."""

from conftest import INPUTS, arguments

from cropsimpy.core.simulation import simulate
from cropsimpy.management.experiment import Experiment
from cropsimpy.management.fertilizer import FertPlace

FILEX = INPUTS / "SIAZ9601.MZX"


def test_fertilizer_placement_rounds_the_layer_fraction_before_the_dose():
    # Fert_Place.for, FertLayers and FertApply. SIAZ9601 incorporates
    # 100 kg N/ha as urea to 15 cm. The first two layers are 5 and 10 cm.
    experiment = Experiment.from_filex(FILEX)
    fertilizer = FertPlace(experiment.fertilizer(1), "R", 1996136, iswnit="Y")
    applied = fertilizer.rate(1996136, 3, [0.0, 5.0, 10.0, 15.0])
    assert applied.addurea[1:4] == [33.333335876464844, 66.66667175292969, 0.0]


def test_maize_n_stress_and_top_n_at_dssat_printed_precision():
    # DSSAT-CSM 4.8.6.4, mode A, SIAZ9601.MZX. The last week of T2 is
    # sensitive to the root profile. In T6, 248.75 kg N/ha is a print tie.
    weather = [str(INPUTS / "SIAZ9601.WTH")]
    trt2 = simulate(**arguments(FILEX, 2, weather, "MZ.SOL", "MZCER048"), run=2)
    nstd = [f"{d['NSTD']:.3f}" for d in trt2.daily if 268 <= d["DOY"] <= 273]
    assert nstd == ["0.010", "0.026", "0.027", "0.027", "0.027", "0.028"]  # PlantGro.OUT
    trt6 = simulate(**arguments(FILEX, 6, weather, "MZ.SOL", "MZCER048"), run=6)
    cnad = [f"{d['CNAD']:.1f}" for d in trt6.plant_n if 281 <= d["DOY"] <= 288]
    assert cnad == ["248.8"] * 8  # PlantN.OUT
