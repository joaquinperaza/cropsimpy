"""Nitrogen-limited seed growth in CROPGRO's PODCOMP."""

import pytest

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.crops.crgro.reproductive import podcomp
from cropsimpy.crops.crgro.state import State


@pytest.mark.parametrize(
    "fninsd,gdmsd,navl,pgavlr,agrsd1,xrsd,aninsd",
    [
        pytest.param(
            0.0662366971,
            16.0205917,
            1.02505922,
            20.4540672,
            1.03967762,
            0.994202733,
            0.0643569455,
            id="demand-limited",
        ),
        pytest.param(
            0.0645448342,
            20.3447514,
            1.23686993,
            20.7360649,
            1.05281079,
            0.995245755,
            0.0630983040,
            id="carbon-limited",
        ),
    ],
)
def test_seed_n_response(fninsd, gdmsd, navl, pgavlr, agrsd1, xrsd, aninsd):
    # Crop inputs from LQBR1905, treatment 1, days 110 and 116. The expected
    # REAL values were computed independently with the PODS.for equations.
    state = State(
        fninsd=single(fninsd),
        gdmsd=single(gdmsd),
        navl=single(navl),
        agrsd1=single(agrsd1),
        potlip=0.18,
        potcar=0.32,
    )
    state.pods.pgavlr = single(pgavlr)
    comp = state.podcomp
    comp.promin = single(0.03)
    comp.theta = single(0.8)
    comp.rlip, comp.rch2o = 3.106, 1.242

    podcomp(state, Phase.INTEGR)

    assert comp.xrsd == single(xrsd)
    assert state.pods.aninsd == single(aninsd)
