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


def _root_profile(depth, increment):
    state = State(nlayr=2, rtdep=depth, wrdotn=increment, dtx=1.0, iswwat="N")
    state.dlayr[1:3] = [10.0, 10.0]
    state.wr[1:3] = [1.0, 0.0]
    state.roots.rfac1 = 10000.0
    state.roots.depmax = 20.0
    state.roots.rtwtmin = 1.0
    state.roots.rtsen = 0.1
    state.roots.rldsm = 0.1
    state.roots.xrtfac = [0.0, 0.0, 3.0, 6.0, 30.0]
    state.roots.yrtfac = [0.0, 2.5, 2.5, 2.5, 2.5]
    return state


@pytest.mark.parametrize("depth, expected", [(10.0000001, 12.5), (10.000001, 10.000001)])
def test_real_root_front_at_an_impenetrable_layer(depth, expected):
    # Isolated DSSAT 4.8.6.4 ROOTS.for with constant RFAC2=2.5. The first
    # depth is 10 cm in REAL. The second is already in layer 2, with WR=0.
    state = _root_profile(depth, 0.125)
    roots(state, Phase.INTEGR)

    assert single(state.rtdep) == single(expected)
    assert single(state.rlv[1]) == single(0.0125)
    assert state.rlv[2] == 0.0
    assert state.trlv == 0.125


@pytest.mark.parametrize("mass, loss", [(1.00000001, 0.0), (1.5, 0.15)])
def test_root_senescence_at_minimum_retained_length(mass, loss):
    # In the same Fortran run, RTWT and RTWTMIN are exactly equal for
    # the first case. Above that limit, the daily senescence rate is 10%.
    state = _root_profile(10.0, 0.0)
    state.rtwt = mass
    state.trlv = 1.0
    state.rlv[1] = 0.1
    roots(state, Phase.INTEGR)

    assert single(state.srdot) == single(loss)
    assert state.trlv == pytest.approx(1.0 - loss / mass)


@pytest.mark.parametrize("density, loss", [(0.100000002, 0.3), (0.10000001, 1.8)])
def test_water_stress_loss_at_root_density_limit(density, loss):
    # ROOTS.for applies the extra 50% drought loss only above RLDSM=0.1.
    # Its first REAL density still equals that threshold, the second exceeds it.
    state = _root_profile(10.0, 0.0)
    state.iswwat = "Y"
    state.rtwt = 3.0
    state.trlv = density * 10.0
    state.rlv[1] = density
    state.roots.rtsdf = 0.5
    state.sw[1] = state.ll[1] = 0.0
    state.dul[1], state.sat[1] = 0.2, 0.4
    roots(state, Phase.INTEGR)

    assert single(state.srdot) == single(loss)


def test_root_advance_from_a_trace_with_little_nitrogen_left():
    # UFGA7902 T3, DAS 62. Reproduce ROOTS in isolation from the trace at
    # the first divergent day. In the reference, 2.98e-8 g N m^-2 remains
    # after pod growth. The tip is in a moist layer below the dry topsoil.
    state = _root_profile(111.10716247558594, 1.5623417084498215e-6)
    state.iswwat = "Y"
    state.dlayr[1:3] = [90.0, 30.0]
    state.wr[2] = 0.133
    state.sw[1:3] = [0.0, 0.2]
    state.dul[1:3] = [0.2, 0.2]
    state.sat[1:3] = [0.4, 0.4]
    state.swfac = 0.4691653847694397
    state.dtx = 0.7662967443466187
    state.roots.depmax = 120.0
    state.roots.rfac1 = 7500.0
    state.roots.yrtfac[1:] = [single(2.6)] * 4
    roots(state, Phase.INTEGR)

    assert single(state.rtdep) == 113.36393737792969
    assert state.rlv[1] == 0.0
    assert state.rlv[2] > 0.0


def test_moving_front_and_nitrate_discontinuity_at_iuam():
    """IUAM9001 T1, DAS 95, traced in SOILNI, ROOTS and NUPTAK of DSSAT 4.8.6.4."""
    from conftest import DATA, arguments

    from cropsimpy.core.simulation import Land, SimulationResult

    land = Land(
        **arguments(
            DATA / "soybean/IUAM9001/IUAM9001.SBX",
            1,
            ["soybean/Weather/IUAM9001.WTH"],
            "soybean/Soil/SOIL.SOL",
            "SBGRO048",
        )
    )
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    for _ in range(95):
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        land.run(Phase.OUTPUT, result)

    # Fortran has 0.510253131 ppm. Yesterday's layer widths leave the
    # availability response just above 0.04 and fixation at 2.898 kg N/ha.
    s = land.crop.state
    ppm = s.no3[9]
    assert ppm == pytest.approx(0.510253131, abs=1.0e-5)
    assert s.uno3[9] == 0.0
    assert s.nfixn * 10.0 == pytest.approx(3.051, abs=0.0005)
    assert s.trno3u * 10 == pytest.approx(sum(s.uno3))


def test_layer_boundary_distributes_new_length_without_creating_it():
    s = _root_profile(12.0, 0.125)
    s.iswnit = "Y"
    s.wr[2] = 1.0
    s.dlayr[1:3] = [single(9.9), 10.0]
    s.ds[1:3] = [single(9.9), single(19.9)]
    roots(s, Phase.INTEGR)
    assert s.rlv[2] > 0.0
    length = sum(density * width for density, width in zip(s.rlv, s.dlayr, strict=True))
    assert length == pytest.approx(s.roots.rlnew)
    assert s.trlv == pytest.approx(length)


@pytest.mark.parametrize(
    "depth,expected",
    [(35.01000213623047, 37.51000213623047), (35.010005950927734, 35.010005950927734)],
)
def test_front_after_multiple_noninteger_layer_widths(depth, expected):
    # Isolated ROOTS.for, 4.8.6.4. Sequential REAL additions place the
    # third boundary at 35.010002 cm. Rounding only the final sum places
    # it one float below the front, inside the impenetrable fourth layer.
    state = _root_profile(depth, 0.125)
    state.nlayr = 4
    state.swfac = 1.0
    state.roots.depmax = 45.01
    state.dlayr[1:5] = map(single, [4.98, 10.03, 20.0, 10.0])
    state.wr[1:5] = [1.0, 1.0, 1.0, 0.0]

    roots(state, Phase.INTEGR)

    assert single(state.rtdep) == expected
    assert state.rlv[4] == 0.0
    assert state.trlv == pytest.approx(0.125)
