"""Independent SG_ROOTGR and SG_NFACT calls against DSSAT-CSM 4.8.6.4."""

import pytest
from conftest import DATA

from cropsimpy.core.fortran import single as f
from cropsimpy.crops.sgcer import State
from cropsimpy.crops.sgcer.nitrogen import nfact, nfact_seasinit
from cropsimpy.crops.sgcer.roots import rootgr, rootgr_seasinit

REFERENCE = DATA / "sgcer_phenology"


def rows(name):
    return [line.split() for line in (REFERENCE / name).read_text().splitlines()[1:]]


@pytest.mark.parametrize("row", rows("rootgr.txt"), ids=lambda row: row[0])
def test_rootgr(row):
    case, *expected = row
    s = State()
    s.nlayr = 3
    s.dlayr[1:4] = [5.0, 10.0, 7.0]
    s.ds[1:4] = [5.0, 15.0, 22.0]
    s.dul[1:4] = [f(0.22)] * 3
    s.ll[1:4] = list(map(f, (0.08, 0.085, 0.09)))
    s.no3[1:4] = list(map(f, (2.8, 3.8, 4.8)))
    s.nh4[1:4] = [4.5, 4.0, 3.5]
    s.shf[1:4] = list(map(f, (1, 0.95, 0.9)))
    s.sat[1:4] = [f(0.31)] * 3
    s.sw[1:4] = list(map(f, (0.099, 0.244, 0.259)))
    s.rlv[1:4] = list(map(f, (0.72, 0.36, 0.0514)))
    s.cumdtt = 274
    s.dtt = 15
    s.grort = f(0.073)
    s.pltpop = 18
    s.pormin, s.rlwr = f(0.05), f(0.98)
    s.rtdep, s.swfac = 16.0, 1.0
    s.iswwat = s.iswnit = "Y"
    if case == "threshold":
        s.cumdtt = 275
    elif case == "no_n":
        s.iswnit = "N"
    elif case == "saturated":
        s.grort = 0.0
        s.sw[3] = s.sat[3]
    elif case == "dry":
        s.grort = 0.0
        s.sw[1:4] = [0.0] * 3
    elif case == "caps":
        s.grort, s.rtdep = 7.0, 21.0
    elif case == "shallow":
        s.rtdep, s.swfac = 10.0, f(0.15)
    elif case == "limited":
        s.no3[1] = s.nh4[1] = 0.0
        s.sw[3] = f(0.1)
    else:
        assert case == "base"

    rootgr_seasinit(s)
    rootgr(s)
    assert [s.cumdep, s.rtdep, *s.rlv[1:4]] == [f(float(v)) for v in expected]


@pytest.mark.parametrize("row", rows("nfact.txt"), ids=lambda row: row[1])
def test_nfact(row):
    istage, xstage, tanc, *expected = row
    s = State()
    s.istage, s.xstage = int(istage), f(float(xstage))
    s.tanc, s.ranc = f(float(tanc)), f(0.025)
    s.iswnit = "Y"
    nfact_seasinit(s)
    assert s.agefac == s.nfac == s.ndef3 == s.nstres == 1.0
    nfact(s)
    assert [s.agefac, s.ndef3, s.nfac, s.nstres, s.ranc, s.rcnp, s.tanc, s.tcnp, s.tmnc] == [
        f(float(v)) for v in expected
    ]
    s.iswnit = "N"
    nfact(s)
    assert s.agefac == s.nfac == s.ndef3 == s.nstres == 1.0
