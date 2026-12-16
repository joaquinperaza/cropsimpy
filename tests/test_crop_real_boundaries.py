"""REAL arithmetic at crop-model boundaries in DSSAT-CSM 4.8.6.4."""

import pytest
from conftest import DATA, INPUTS

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.phenol import Phenology
from cropsimpy.crops.mzcer.roots import rootgr
from cropsimpy.crops.mzcer.state import State
from cropsimpy.management import Experiment


@pytest.mark.parametrize(
    "growth,thousandths",
    [
        (0.009999998845160007, 9),
        (0.009999999776482582, 10),
        (0.0109, 10),
    ],
)
def test_maize_root_density_truncates_the_real_product(growth, thousandths):
    # The first two inputs are adjacent REAL values. MZ_ROOTS.for:202 takes
    # INT(RLV*1000.) after a REAL multiplication. A binary64 product gives 9
    # for both. Rounding to nearest instead of INT would give 11 for the last.
    s = State()
    s.istage = 1
    s.nlayr = 1
    s.dlayr[1] = s.rtdep = s.depmax = 1.0
    s.shf[1] = s.swfac = s.pltpop = s.rlwr = 1.0
    s.grort = growth
    rootgr(s)
    assert s.rlv[1] == single(thousandths / 1000.0)


def test_phenology_rounds_inside_the_quadratic_temperature_response():
    # Exercise a non-linear response with a controlled post-emergence day.
    # gfortran, UTILS.for CURV('QDR',7.,28.,34.,45.,7.1), accumulated for
    # 24 hours as in PHENOL.for:237-238. A cast only on return loses 103 ulps.
    experiment = Experiment.from_filex(DATA / "soybean" / "CLMO8501" / "CLMO8501.SBX")
    model = Phenology.from_experiment(experiment, 1, genotype_dir=INPUTS)
    model.stages.nveg0 = 1
    p = model.p
    k = p.tselc[2]
    p.ctmp[2] = "QDR"
    p.tb[k], p.to1[k], p.to2[k], p.tm[k] = 7.0, 28.0, 34.0, 45.0
    model.rate(2, model.stages.yrplt + 1, dayl=12.0, tmin=7.1, tgro=[7.1] * 24)
    assert model.dtx == 0.009501218795776367
