"""The initial stock in the balance reports, independent of crop and water fluxes."""

import pytest

from cropsimpy.soil.mulch import Mulch
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.soil.watbal import Watbal


@pytest.mark.parametrize(
    ("layers", "water", "mm"),
    [
        (10, 0.513, 513.000061035156250),
        (12, 0.380, 455.999938964843750),
        (15, 0.444, 665.999877929687500),
        (20, 0.322, 644.000122070312500),
        (8, 0.224, 179.199996948242188),
    ],
)
def test_initial_balance_stock_matches_fortran_without_changing_soil(layers, water, mm):
    # SEASINIT of WBSUM extracted from Soil/SoilWater/WBSUBS.for (DSSAT-CSM
    # 4.8.6.4), compiled with gfortran -O0. Print TSWINI*10. as F25.15,
    # with DLAYR(:)=10. and SW(:)=water. Both signs of REAL rounding occur.
    soil = SoilProp()
    soil.nlayr = layers
    for i in range(1, layers + 1):
        soil.dlayr[i] = 10.0
        soil.ds[i] = i * 10.0
        soil.dul[i] = water
        soil.sat[i] = 0.60
    initial = [0.0] + [water] * layers
    model = Watbal(soil, initial, "Y")
    model.seasinit(Mulch())
    original = model.tswini
    reported = model.initial_water_for_balance()
    assert abs(reported * 10.0 - mm) <= 0.5 * 10.0**-4
    if abs(original * 10.0 - mm) > 0.5 * 10.0**-4:
        assert reported * 10.0 == mm
    else:
        assert reported == original
    assert model.sw == initial
    assert model.tsw == model.tswini == original
