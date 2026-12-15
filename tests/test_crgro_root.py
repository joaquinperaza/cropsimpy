"""Root extension when little carbon or nitrogen remains after pod growth."""

import pytest

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.crops.crgro.root import roots
from cropsimpy.crops.crgro.state import State


@pytest.mark.parametrize(
    "increment,length,depth",
    [
        (0.0, 0.0, 1.0),
        (3.0e-7, 2.25000008e-7, 3.5),
    ],
)
def test_root_length_at_low_growth(increment, length, depth):
    # ROOTS.for stores WRDOTN * RFAC1 / 10000 as REAL. A positive result
    # allows the root front to advance for a whole day, even at low growth.
    state = State(nlayr=1, rtdep=1.0, wrdotn=increment, dtx=1.0, iswwat="N")
    state.dlayr[1] = 10.0
    state.wr[1] = 1.0
    state.roots.rfac1 = 7500.0
    state.roots.depmax = 10.0
    state.roots.xrtfac = [0.0, 0.0, 3.0, 6.0, 30.0]
    state.roots.yrtfac = [0.0, 2.5, 2.5, 2.6, 2.6]

    roots(state, Phase.INTEGR)

    assert state.roots.rlnew == single(length)
    assert state.rtdep == depth
