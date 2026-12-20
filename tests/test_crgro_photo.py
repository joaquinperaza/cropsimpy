"""Daily canopy photosynthesis against DSSAT-CSM 4.8.6.004."""

import pytest
from conftest import DATA, arguments

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.crgro.inputs import growth_inputs
from cropsimpy.crops.crgro.photo import CanopyPhotosynthesis
from cropsimpy.crops.crgro.state import State
from cropsimpy.management import Planting


@pytest.mark.parametrize(
    "treatment, hwam, cwam, phad",
    [(1, 2582, 4806, [0.9113, 20.4628, 31.1896]), (2, 2541, 4695, [0.9807, 21.4863, 30.7702])],
)
def test_canopy_photosynthesis(treatment, hwam, cwam, phad):
    # Docker DSSAT, mode A, CLMO8501 with only the PHOTO column changed to C.
    # PlantC.OUT spans early vegetative growth, flowering and seed filling.
    inputs = arguments(
        DATA / "soybean/CLMO8501/CLMO8501.SBX",
        treatment,
        ["soybean/Weather/CLMO8501.WTH"],
        "soybean/Soil/SOIL.SOL",
        "SBGRO048",
    )
    inputs["experiment"].simulation_control(1).methods.photo = "C"
    result = simulate(**inputs)
    daily = [day["PHAD"] for day in result.plant_c if day["DOY"] in (165, 192, 237)]
    assert daily == pytest.approx(phad, abs=0.0001)
    assert round(result.summary["HWAM"]) == hwam
    assert round(result.summary["CWAM"]) == cwam
    assert result.summary["HDAT"] == 1985266


@pytest.fixture
def canopy():
    inputs = arguments(
        DATA / "soybean/CLMO8501/CLMO8501.SBX",
        1,
        ["soybean/Weather/CLMO8501.WTH"],
        "soybean/Soil/SOIL.SOL",
        "SBGRO048",
    )
    coefficients = growth_inputs(
        inputs["cultivar"],
        inputs["ecotype"],
        inputs["species"],
        planting=Planting(level=1, ppop=30.0, plrs=50.0),
    )
    photo = CanopyPhotosynthesis(**coefficients["photo"])
    state = State(
        par=40.0,
        betn=0.0667,
        kcan=0.67,
        kc_slope=0.1,
        xhlai=3.0,
        tday=26.0,
        rnitp=photo.lnref,
        pstres1=1.0,
        slaad=300.0,
        co2=400.0,
        swfac=1.0,
        excess=1.0,
        das=60,
        nr5=60,
        dxr57=0.8,
        xpod=0.75,
    )
    photo.rate(state, 1.0)
    assert state.pg > 0 and state.agefac == 1.0
    return photo, state


def test_water_stress_is_cumulative_only_after_first_seed(canopy):
    photo, state = canopy
    full = state.pg
    state.swfac = 0.5
    photo.rate(state, 1.0)
    assert state.pg == pytest.approx(full / 2)
    assert photo.cumstr == 0.0
    state.das += 1
    photo.rate(state, 1.0)
    loss = 0.3 * (0.8 * 0.5 * 0.75 / photo.phthrs10)
    assert state.pg == pytest.approx(full / 2 * (1 - loss))
    state.das += 1
    state.swfac = 1.0
    photo.rate(state, 1.0)
    assert state.pg == pytest.approx(full * (1 - loss))


def test_ozone_and_water_limits_and_previous_day_excess(canopy):
    photo, state = canopy
    full = state.pg
    state.ozon7, state.obase, state.foz1 = 125.0, 25.0, 1.0
    state.excess = 0.75
    photo.rate(state, 1.0)
    assert state.pg == pytest.approx(0.75 * full)
    state.iswdis = "O"
    photo.rate(state, 1.0)
    assert state.pg == 0.0
    state.ozon7 = state.obase
    state.swfac = 0.0
    photo.rate(state, 1.0)
    assert state.pg == 0.0
