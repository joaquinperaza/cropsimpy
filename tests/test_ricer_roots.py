"""Compare root growth and nitrogen with the DSSAT-CSM 4.8.6.4 Fortran driver."""

from conftest import DATA, INPUTS

from cropsimpy.core.fortran import single as r
from cropsimpy.crops.ricer import initialize, inputs_from_experiment
from cropsimpy.crops.ricer.nitrogen import nfacto, nfacto_seasinit, nuptak, nuptak_seasinit
from cropsimpy.crops.ricer.roots import rootgr, rootgr_seasinit
from cropsimpy.management import Experiment

REF = DATA / "ricer_roots" / "reference.txt"


def _cases(group):
    for line in REF.read_text().splitlines():
        code, i, *row = line.split()
        if code == group:
            yield int(i), [r(float(v)) for v in row]


def _season():
    experiment = Experiment.from_filex(INPUTS / "DTSP8502.RIX")
    s = initialize(inputs_from_experiment(experiment, 4, genotype_dir=INPUTS))
    s.nlayr = 4
    s.dlayr[1:5] = [10.0, 25.0, 50.0, 35.0]
    s.ds[1:5] = [10.0, 35.0, 85.0, 120.0]
    s.ll[1:5] = [r(0.12)] * 4
    s.dul[1:5] = [r(0.32)] * 4
    s.shf[1:5] = [1.0, r(0.7), 0.5, 0.25]
    s.kg2ppm[1:5] = list(map(r, [0.8, 0.32, 0.22, 0.16]))
    s.sw[1:5] = list(map(r, [0.19, 0.15, 0.35, 0.30]))
    s.no3[1:5] = [3.0, 1.0, 0.0, 45.0]
    s.nh4[1:5] = [6.0, r(0.6), 12.0, 8.0]
    s.floodn.fldh4c, s.floodn.fldn3c = 9.75, r(2.4)
    s.floodn.fldh4, s.floodn.fldn3 = r(0.015), r(0.01)
    s.plants, s.flood = 75.0, r(42.7)
    rootgr_seasinit(s)
    nfacto_seasinit(s)
    nuptak_seasinit(s)
    return s


def test_rootgr_transplant_drought_flood_and_profile_limit():
    s = _season()
    s.dtt, s.rlwr, s.swfac = r(14.7), r(1.05), 0.75
    for i, expected in _cases("R"):
        s.yrdoy = s.yrplt if i in (1, 2) else s.yrplt + 1
        s.itrans = i + 1 if i in (1, 2) else 1
        s.iswnit = "N" if i == 5 else "Y"
        s.sumdtt = r(225.3)
        s.flood = 0.0 if i == 4 else r(42.7)
        s.grort = 0.0 if i == 3 else r(0.42)
        s.rtwt = r(0.45)
        s.rtdep = r(119.9) if i == 6 else 34.75
        s.rlv[1:5] = list(map(r, [1.27, 0.35, 0.23, 0.72]))
        if i == 7:
            s.sw[1:5] = [r(0.07)] * 4
        if i == 8:
            s.sw[1:5] = [r(0.3)] * 4
            s.rtdep = r(83.6)
            s.dlayr[1] = 15.0
        rootgr(s)
        assert [s.rtwt, s.rtdep, *s.rlv[1:5]] == expected, i
    assert i == 8


def test_nfacto_stage_interpolation_and_nursery():
    s = _season()
    for i, expected in _cases("F"):
        s.xstage = expected[0]
        s.field = i != 3
        s.tanc = r(0.022)
        nfacto(s)
        assert [s.agefac, s.ndef3, s.nfac, s.nstres, s.rcnp, s.tanc, s.tcnp, s.tmnc] == expected[
            1:
        ], i
    assert i == 40


def test_nuptak_daily_soil_flood_and_root_senescence():
    s = _season()
    s.tcnp, s.rtwt, s.stovwt = r(0.028), r(0.45), 3.0
    s.ptf, s.pligrt, s.pgrort = r(0.68), r(0.18), r(0.042)
    for i, expected in _cases("N"):
        for values in (s.senesce_rese, s.senesce_reswt, s.senesce_reslig):
            values[1:5] = [0.0] * 4
        s.flood = 0.0 if i == 3 else r(42.7)
        s.floodn.fldh4c, s.floodn.fldn3c = (500.0, 600.0) if i == 4 else (9.75, r(2.4))
        s.rlv[1:5] = list(map(r, [1.27, 0.35, 0.23, 0.72]))
        s.st[1:5] = [8.0] * 4 if i == 2 else [24.0, 9.0, 27.0, 28.0]
        s.pdwi = {10: 5.0, 12: 8.0}.get(i, r(0.07))
        s.stovn = r(0.095) if i in (8, 9) else r(0.076)
        s.rootn = r(0.01) if i == 9 else r(0.0031)
        s.rlv[1] = {5: 1.0, 11: 0.0, 12: 40.0}.get(i, s.rlv[1])
        s.rlv[2] = {6: r(0.00099), 7: r(0.001)}.get(i, s.rlv[2])
        nuptak(s)
        actual = [
            s.stovn,
            s.ranc,
            s.rootn,
            s.tanc,
            s.trnlos,
            s.cumnuptake,
            s.floodn.frnh4u,
            s.floodn.frno3u,
            *s.unh4[1:5],
            *s.uno3[1:5],
            *s.rnloss[1:5],
            *s.senesce_rese[1:5],
            *s.senesce_reswt[1:5],
            *s.senesce_reslig[1:5],
        ]
        assert actual == expected, i
    assert i == 12
