"""Nitrate and ammonium availability in DSSAT-CSM 4.8.6.4 NUPTAK.for."""

import pytest

from cropsimpy.core.phases import Phase
from cropsimpy.crops.crgro.root import nuptak
from cropsimpy.crops.crgro.state import State


@pytest.mark.parametrize(
    "ppm,uptake",
    [
        (0.5102748274803162, 0.0),
        (0.5102748870849609, 0.0024000010453164577),
    ],
)
def test_nuptak_mineral_availability_at_real_cutoff(ppm, uptake):
    # Neighboring REAL concentrations in an isolated run with SBGRO048.SPE.
    # In Fortran, 1 - EXP(-0.08 * ppm) jumps from 0.03999996185 to
    # 0.04000002146. In double precision both responses fall below 0.04.
    s = State(nlayr=2, ndmtot=1.0)
    s.nuptak.rtno3 = s.nuptak.rtnh4 = 0.006
    s.no3[1] = s.nh4[2] = ppm
    for layer in (1, 2):
        s.rlv[layer] = 0.01
        s.dlayr[layer] = 10.0
        s.ll[layer], s.dul[layer], s.sat[layer] = 0.1, 0.2, 0.4
        s.sw[layer] = 0.2
        s.kg2ppm[layer] = 1.0

    nuptak(s, Phase.INTEGR)

    assert s.uno3[1:3] == pytest.approx([uptake, 0.0], rel=1e-6, abs=0.0)
    assert s.unh4[1:3] == pytest.approx([0.0, uptake], rel=1e-6, abs=0.0)
    assert s.trnu == pytest.approx(2.0 * uptake / 10.0, rel=1e-6, abs=0.0)
