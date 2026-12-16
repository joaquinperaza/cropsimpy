"""Daily soybean NFIX calls traced in DSSAT-CSM 4.8.6.4."""

import pytest

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.crops.crgro.root import _fixation, nfix
from cropsimpy.crops.crgro.state import State


@pytest.fixture
def soybean():
    """Shared soybean coefficients and preceding eight days without drought."""
    s = State(nr7=10000, agrnod=single(0.952589989))
    c = s.nfix
    c.sdwnod = 1
    c.swmem[1:9] = [1.0] * 8
    c.cnodcr, c.snactm, c.efnfix = 0.05, 0.045, 1.0
    c.ndthmx, c.rfixn, c.nodrgm, c.efinoc = 0.07, 2.83, 0.17, 1.0
    c.typfxt = c.typngt = c.typfxw = c.typfxd = "LIN"
    c.typfxa = "INL"
    c.fnfxt[1:] = [4.0, 20.0, 35.0, 44.0]
    c.fnngt[1:] = [6.0, 22.0, 35.0, 44.0]
    c.fnfxw[1:] = [-0.02, 0.001, 1.0, 2.0]
    c.fnfxd[1:] = [0.0, 0.85, 1.0, 10.0]
    c.fnfxa[1:] = [0.0, 0.1, 1.0, 0.0]
    return s


def test_nfix_water_stress_and_partial_layer(soybean):
    """LUGO9102, treatment 1, DAS 97. Only the first 50 cm contribute."""
    s = soybean
    s.das, s.nlayr = 97, 9
    s.dwnod, s.ctonod = single(27.7092571), single(10.3677979)
    s.turfac, s.dxr57 = single(0.783395827), single(0.132232726)
    s.dlayr[1:6] = [5, 10, 15, 10.0011272, 10.0009670]
    s.st[1:6] = [17.9869995, 17.8099995, 17.5179996, 17.2299995, 17.0039997]
    s.sat[1:6] = [0.348, 0.348, 0.350, 0.354, 0.354]
    s.sw[1:6] = [0.0909679979, 0.140791997, 0.146945000, 0.130597994, 0.130968004]

    _fixation(s, single)

    c = s.nfix
    assert (c.tnfix, c.tngro, c.swfact, c.swmem8) == tuple(
        map(single, (0.841431499, 0.716431499, 0.921642125, 0.990205288))
    )
    assert (c.pnfixn, s.nfixn, s.nodgr, s.cnod) == tuple(
        map(single, (0.493217915, 0.454570413, 1.14442599, 9.13038349))
    )
    assert s.ndth == single(0.151986703)
    assert s.sennod[1:10] == list(
        map(single, [0.151986703, 0.303973407, 0.455960095, 0.304007709, 0.303939164, 0, 0, 0, 0])
    )


def test_nfix_carbon_exhaustion(soybean):
    """LQBR1905, treatment 12, DAS 115. All available carbon goes to fixation."""
    s = soybean
    s.das, s.nlayr = 115, 10
    s.dwnod, s.ctonod = single(7.47060061), single(0.0883488581)
    s.turfac, s.dxr57 = 1.0, single(0.274208874)
    s.dlayr[1:7] = [5.00138569, 10.0006866, 5.00035238, 10.0, 10.0036621, 10.0026569]
    s.st[1:7] = [26.1130009, 26.0720005, 26.0279999, 25.9820004, 25.9179993, 25.8509998]
    s.sat[1:7] = [0.508, 0.508, 0.508, 0.508, 0.534, 0.534]
    s.sw[1:7] = [0.317214996, 0.326054007, 0.326837987, 0.314651012, 0.403353006, 0.408784002]

    _fixation(s, single)

    assert s.nfixn == single(0.00499498844)
    assert s.ndth == single(0.399253637)
    assert s.cnod == s.ctonod
    assert s.nfix.cleft == s.nodgr == 0.0


@pytest.mark.parametrize("mass,expected", [(0.0001000000001, 1.0), (0.00010000001, 0.0)])
def test_nodule_carbon_stress_switch(soybean, mass, expected):
    # NFIX.for evaluates DWNOD > 1.E-4 before dividing CTONOD by DWNOD.
    s = soybean
    s.dwnod, s.ctonod = mass, 0.0
    s.nlayr, s.dlayr[1], s.st[1] = 1, 50.0, 25.0
    s.sat[1], s.sw[1], s.turfac = 0.45, 0.2, 1.0
    nfix(s, Phase.INTEGR)
    assert s.nfix.cnfact == expected
    assert s.nfixn == 0.0
