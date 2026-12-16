"""Nitrogen remobilization before fixation and pod growth in DSSAT-CSM 4.8.6.4."""

import pytest

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.crops.crgro.allocation import _mobilization, mobil
from cropsimpy.crops.crgro.state import State


@pytest.mark.parametrize(
    "demand,uptake,storage,expected",
    [
        (0.2000100001, 0.2, 0.2, 0.0),
        (single(0.20001001656), single(0.2), 0.2, single(1.001358032e-5)),
        (0.4, 0.2, 0.0001000000001, 0.0),
        (0.4, 0.2, single(0.00010000000475), single(0.00010000000475)),
    ],
)
def test_mobil_uses_real_deficit_and_storage_boundaries(demand, uptake, storage, expected):
    # Isolated MOBIL.for. Rounding demand and uptake before subtraction
    # gives 9.99867916e-6 in the first case, below the 1.e-5 switch.
    s = State(ndmnew=demand, nminep=storage, trnu=uptake, nmobr=0.2, rpro=0.36)
    s.wnrlf, s.wnrrt, s.wnrsh, s.wnrst = 0.4, 0.1, 0.2, 0.3
    s.nminea = s.nruslf = s.nrusrt = s.nrussh = s.nrusst = 1.0
    s.mobil.cnmine = 2.25

    mobil(s, Phase.INTEGR)

    assert s.nminea == expected
    if expected == 0.0:
        assert s.nruslf == s.nrusrt == s.nrussh == s.nrusst == s.mobil.cnmine == 0.0


@pytest.mark.parametrize(
    "inputs,outputs",
    [
        # UFGA7801 T2, DAS 90. Reserves alone meet the demand.
        (
            (
                0.315865725,
                0.464702189,
                0.0745972842,
                0.36,
                0.0,
                2.45878673,
                0.263210118,
                1.18527818,
                2.32220340,
            ),
            (0.315865725, 0.124672785, 0.0133460695, 0.0600995310, 0.117747322),
        ),
        # UFGW8801 T1, DAS 94. Uptake and all mobilizable N still fall short.
        (
            (
                0.459161401,
                0.364227980,
                0.0422078781,
                0.36,
                0.0398647375,
                3.36326408,
                0.303985953,
                2.50815129,
                2.45398283,
            ),
            (0.364227980, 0.141956240, 0.0128306020, 0.105863743, 0.103577405),
        ),
    ],
)
def test_mobil_real_organ_fluxes(inputs, outputs):
    s = State()
    (s.ndmnew, s.nminep, s.nmobr, s.rpro, s.trnu, s.wnrlf, s.wnrrt, s.wnrsh, s.wnrst) = map(
        single, inputs
    )

    _mobilization(s, single)

    assert (s.nminea, s.nruslf, s.nrusrt, s.nrussh, s.nrusst) == tuple(map(single, outputs))
