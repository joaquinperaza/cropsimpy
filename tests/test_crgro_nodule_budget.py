"""Carbon and N between MOBIL and NFIX in DSSAT-CSM 4.8.6.4."""

import pytest

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.balance import _reserve_nodule_carbon
from cropsimpy.crops.crgro.state import State


def test_remobilization_leaves_a_real_reproductive_deficit():
    # IUCA7901 T2, DAS 125. Subtracting uptake first would exactly exhaust
    # the deficit. CROPGRO adds mined N to NAVL and then computes NDMREP - NAVL.
    s = State(das=125, nr2=76, rpro=0.36, rfixn=2.83)
    s.pgavl, s.cdmrep = single(4.23993683), single(5.12748480)
    s.navl, s.nminea = single(0.0555585697), single(0.179640502)
    s.ndmrep = single(0.235199079)
    assert single(s.ndmrep - s.navl) == s.nminea
    _reserve_nodule_carbon(s, single)
    assert s.pgavl == single(3.83574581)
    assert s.navl == single(0.235199064)
    assert s.ndmrep - s.navl == 2.0**-26
    assert s.ctonodr == s.ctonod == single(2.63564289e-7)
    assert s.cavveg == s.navlv == s.cndfx == s.cnodmn == 0.0


def test_preflowering_nodule_budget():
    # CLMO8501 T1, DAS 13. Vegetative N demand and early nodule growth
    # compete for the carbon remaining after protein re-synthesis.
    s = State(das=13, nr2=10000, rpro=0.36, rfixn=2.83, frcnod=0.05)
    s.pgavl, s.navl = single(0.151989460), single(0.00330534764)
    s.nminea, s.ndmveg = single(0.000346836401), single(0.00686419988)
    s.prolfi, s.prorti, s.prosti = 0.356, 0.092, 0.150
    s.frlf, s.frrt, s.frstm = 0.7, single(0.251546472), single(0.0484535322)
    s.agrvg = single(0.889936507)
    _reserve_nodule_carbon(s, single)
    assert s.navl == s.navlv == single(0.00365218404)
    assert s.pgavl == s.cavveg == single(0.151209071)
    assert s.ctonodr == 0.0
    assert s.cndfx == single(0.0568125285)
    assert s.proveg == single(0.279610306)
    assert s.cnodmn == single(0.00190180540)
    assert s.ctonod == single(0.0388765484)


@pytest.mark.parametrize("carbon,above", [(0.0001000000001, False), (0.00010000000475, True)])
def test_vegetative_fixation_switch_uses_real_carbon(carbon, above):
    # Two values straddling the CAVVEG > 1.E-4 condition in CROPGRO.for.
    s = State(das=10, nr2=9, pgavl=carbon, ndmveg=0.1, rfixn=2.83, agrvg=1.0)
    s.frlf, s.prolfi = 1.0, 0.35
    _reserve_nodule_carbon(s, float)
    assert (s.ctonod > 0.0) == above
