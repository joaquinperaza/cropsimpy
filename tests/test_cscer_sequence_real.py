"""CERES wheat in UYLETM33, rainfed Yw, mode Q with DSSAT-CSM 4.8.6.4."""

from types import SimpleNamespace

from cropsimpy.core.fortran import single
from cropsimpy.crops.cscer.model import Cscer
from cropsimpy.crops.cscer.state import State
from cropsimpy.crops.csuts import yvalxy
from cropsimpy.crops.plant import Plant
from cropsimpy.soil.soildyn import SoilProp


def test_wheat_co2_response_on_day_159_of_2021():
    # Interpolating the slope first changes CARBO, then the root mass on day 162.
    x = [0.0, 330.0, 440.0, -99.0]
    y = [0.0, 1.0, single(1.08), -99.0]
    co2fp = yvalxy(x, y, single(415.82))
    # All other assimilation factors are one. Compare CER_Integrate's CARBO.
    assert single(single(0.000658043136) * co2fp) == single(6.99114695e-4)


def test_root_depth_at_the_bottom_of_the_profile_on_day_287_of_2002():
    # DS(NLAYR) and DLAYR after SOILDYN updated the organic matter in this profile.
    soil = SoilProp()
    soil.nlayr = 8
    soil.dlayr[1:9] = map(single, [5.11907959, 10, 15, 15, 15, 30.0166302, 30.0039883, 30])
    soil.ds[8] = single(150.139709)
    layers = Plant._cscer_layers(SimpleNamespace(soilprop=soil))
    state = State()
    state.nlayr = soil.nlayr
    assert layers.depmax == soil.ds[8]
    Cscer.update_soil(SimpleNamespace(state=state), layers)
    assert state.depmax == single(150.139709)

    # Standalone Cscer users can supply layer thicknesses alone.
    layers.depmax = None
    Cscer.update_soil(SimpleNamespace(state=state), layers)
    assert state.depmax == single(150.139709)
