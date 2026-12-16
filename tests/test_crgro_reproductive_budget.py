"""Unrounded DSSAT-CSM 4.8.6.4 carbon and N transfers in CROPGRO."""

import pytest
from reference.soybean_nodules import soybean_nodules

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.allocation import _mobilization
from cropsimpy.crops.crgro.balance import _pod_supply, _reserve_nodule_carbon, _vegetative_supply
from cropsimpy.crops.crgro.reproductive import (
    _after_seed_growth,
    _compose_seeds,
    _seed_growth,
    _shell_growth,
)
from cropsimpy.crops.crgro.root import _advance_front, _fixation
from cropsimpy.crops.crgro.state import State
from cropsimpy.crops.crgro.vegetative import _partition_growth


def test_reproductive_balance_to_root_extension():
    """UFGA7902 T3, DAS 62. Replay the inputs to one step, including all 12 cohorts."""
    s = soybean_nodules()
    s.das, s.yrdoy, s.yremrg, s.nr2 = 62, 1979135, 1979082, 50
    s.iswnit = s.iswsym = "Y"
    s.pgavl, s.navl = single(12.1674976), single(0.0196142402)
    s.ndmnew = s.ndmrep = single(0.387896180)
    s.nminep, s.nmobr, s.rpro = single(0.199625999), single(0.0340796523), single(0.36)
    s.trnu = single(0.0194627251)
    s.wnrlf, s.wnrrt, s.wnrsh, s.wnrst = map(
        single, (3.17036819, 0.290376127, 1.05866146, 1.33822417)
    )
    _mobilization(s, single)
    s.rfixn, s.cdmrep = single(2.83), single(12.4784145)
    _reserve_nodule_carbon(s, single)
    assert s.ctonod == s.ctonodr == single(2.98310208)
    assert s.navl == single(0.219240233)

    # The first five layers span the upper 50 cm used by NFIX.
    s.nlayr = 9
    s.dwnod, s.dwnoda, s.wtnfx = map(single, (10.0965595, 11.0922899, 9.44346905))
    s.pltpop, s.turfac, s.dxr57 = 62.0, single(0.312776953), single(0.152285114)
    s.nfix.swmem[1:4] = [0.463366836, 0.832067072, 0.929979622]
    s.dlayr[1:6] = [5.01172781, 10.0139656, 15.0003538, 15.0, 15.0]
    s.st[1:6] = [24.8449993, 24.5809994, 24.1630001, 23.6949997, 23.2630005]
    s.sat[1:6] = [0.23] * 5
    s.sw[1:6] = [0.0155870002, 0.0350049995, 0.0430039987, 0.0492839999, 0.050294999]
    _fixation(s, single)
    assert (s.cnod, s.nfixn) == (single(1.16304779), single(0.0620608144))
    _pod_supply(s, single)
    assert (s.pgavl, s.navl) == (single(10.5552912), single(0.281301051))

    p = s.pods
    s.xfrt = p.cumsig = p.redpun = 1.0
    p.pgavlr = single(s.pgavl * s.xfrt)
    s.gdmsd, s.agrsd1, s.fninsd = map(single, (1.8512342, 1.11050582, 0.0630936399))
    s.potlip, s.potcar = single(0.204908907), single(0.315755814)
    _compose_seeds(s, single)
    assert p.rsd == 1.0 and p.aninsd == s.fninsd and s.agrsd3 == s.agrsd1
    s.sdgr, s.grrat1 = single(0.00642380491), single(0.0151661867)
    p.thresh, p.cnstres, p.proshi = 77.0, single(0.999958277), 0.25
    s.agrsh1, s.fninsh = single(1.18146002), single(0.04)
    s.lagsd, p.lngsh = single(5.89999962), 10.0
    # SDNO, SHELN, WTSHE, WTSD and PHTIM before the seed loop. SDDES is zero.
    cohorts = [
        (0, 0, 0, 0, 0),
        (52.0829048, 21.70121, 3.18599963, 0.66068989, 0.81619525),
        (125.255089, 52.1896172, 6.9117322, 0.811489403, 1.66069424),
        (110.845436, 46.1855965, 5.44698048, 0, 2.52439785),
        (0, 28.1911869, 2.90698147, 0, 3.3689785),
        (0, 59.6637383, 5.25439692, 0, 4.16226912),
        (0, 52.9086494, 3.87670064, 0, 5.00827122),
        (0, 67.5990601, 3.98493481, 0, 5.82383823),
        (0, 64.6345139, 2.54789448, 0, 6.63957024),
        (0, 66.9582901, 0.97368747, 0, 7.38553858),
        (0, 59.1160698, 0, 0, 8.17359734),
        (0, 45.7676582, 0, 0, 8.96570015),
    ]
    now = single(9.69556808)
    for i, row in enumerate(cohorts, 1):
        s.sdno[i], s.sheln[i], s.wtshe[i], s.wtsd[i], s.phtim[i] = map(single, row)
        p.page = single(now - s.phtim[i])
        if p.page >= s.lagsd:
            _seed_growth(s, i, single)
    _after_seed_growth(s, single)
    for i in range(1, len(cohorts) + 1):
        p.page = single(now - s.phtim[i])
        if p.page <= p.lngsh:
            _shell_growth(s, i, single)
    assert (s.wsddtn, s.wshdtn, s.ngrsd, s.ngrsh) == tuple(
        map(single, (1.8512342, 4.11258459, 0.116801098, 0.164499938))
    )
    s.cadpr1, s.fracdn = single(0.26), single(0.627494633)
    _vegetative_supply(s, single)
    assert s.pgavl == single(3.04666686)
    assert s.navl == 2.0**-25

    v = s.veggr
    v.nstfac, v.xnstres, v.atop, v.cumtur = single(0.7), 1.0, 1.0, single(0.934265614)
    s.pstres2 = 1.0
    s.frrt, s.frlf, s.frstm = map(single, (0.242099583, 0.300949425, 0.456950963))
    s.agrlf, s.agrrt, s.agrstm = map(single, (0.783989966, 1.146662, 1.08773792))
    s.fninl, s.fninr, s.fnins = map(single, (0.0569599979, 0.0147199994, 0.0240000002))
    v.fninlg, v.fninrg, v.fninsg = map(single, (0.045599997, 0.0102400007, 0.0160000008))
    _partition_growth(s, single)
    assert s.wrdotn == single(1.56234171e-6)
    assert s.ngrrt == single(1.59983813e-8)
    s.rtdep, s.dtx, s.swfac = map(single, (111.107162, 0.766296744, 0.469165385))
    s.wr[7] = single(0.133)
    c = s.roots
    c.rfac1, c.rfac2, c.depmax, c.swdf, c.swexf = 7500.0, single(2.6), 180.0, 1.0, 1.0
    c.rlnew = single(single(s.wrdotn * c.rfac1) / 10000.0)
    _advance_front(s, 7, single)
    assert s.rtdep == single(113.363937)


@pytest.mark.parametrize("fraction,retained", [(0.5, False), (1.0, True)])
def test_shell_growth_is_accumulated_before_the_minimum_check(fraction, retained):
    s = State(agrsh1=1.0, fninsh=0.04, grrat1=1.0)
    c = s.pods
    c.proshi, c.cnstres, c.nleft = 0.25, 1.0, 1.0
    amount = single(1.0e-6) * fraction
    c.pgleft = amount
    s.sheln[1] = 1.0
    _shell_growth(s, 1, float)
    assert s.wshdtn == amount
    assert s.ngrsh == amount * 0.25 * 0.16
    assert c.addshl == (amount if retained else 0.0)
    assert c.nleft == (single(1.0 - single(amount * 0.04)) if retained else 1.0)


def test_seed_n_response_linux_real_power():
    """LUGO9301 T1, DAS 108. powf(x, 0.5) differs from rounded sqrt(x)."""
    s = State()
    s.pods.pgavlr, s.navl, s.gdmsd, s.agrsd1, s.fninsd, s.potlip, s.potcar, s.pods.cumsig = map(
        single,
        (
            4.76503038,
            0.297687173,
            4.94341612,
            0.794336915,
            0.0725965127,
            0.0748644546,
            0.386407346,
            1.0,
        ),
    )
    c = s.podcomp
    (
        c.promin,
        c.promax,
        c.theta,
        c.pligsd,
        c.pminsd,
        c.poasd,
        c.rch2o,
        c.rlig,
        c.rlip,
        c.rmin,
        c.roa,
    ) = map(single, (0.03, 0.08, 0.8, 0.02, 0.025, 0.04, 1.242, 2.174, 3.106, 0.05, 0.929))
    _compose_seeds(s, single)
    assert s.pods.aninsd == single(0.0621020235)
    assert s.agrsd3 == single(0.916146457)
    assert s.pods.rsd == single(0.96967721)
