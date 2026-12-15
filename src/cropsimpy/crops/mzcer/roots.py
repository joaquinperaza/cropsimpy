"""Root growth of CERES-Maize: rooting depth and root length density by layer.

A line-by-line translation: variable names are the Fortran names in lowercase and arrays keep
their Fortran indices.

Fortran source: ``Plant/CERES-Maize/MZ_ROOTS.for`` (``MZ_ROOTGR``).
"""

from math import exp, sqrt

from cropsimpy.core.fortran import NL, single
from cropsimpy.crops.mzcer.state import State


def rootgr_seasinit(s: State) -> None:
    """Start the season without roots (the ``SEASINIT`` phase)."""
    for layer in range(1, NL + 1):
        s.rlv[layer] = 0.0
        s.esw[layer] = s.dul[layer] - s.ll[layer]
        s.rldf[layer] = 0.0
    s.rtdep = 0.0
    s.rnlf = 0.0
    s.rnfac = 0.0
    s.rlnew = 0.0


def rootgr(s: State) -> None:
    """Deepen the roots and distribute today's root growth (the ``INTEGR`` phase)."""
    nlayr = s.nlayr
    dlayr = s.dlayr
    rlv = s.rlv

    if s.istage == 7 or s.istage == 8:
        s.rtdep = s.sdepth
    if s.istage == 9:
        s.rtdep = s.rtdep + 0.15 * s.dtt

    if s.yrdoy == s.stgdoy[9]:
        # Emergence: the first roots
        s.cumdep = 0.0
        layer = 1
        while layer <= nlayr:
            s.cumdep = s.cumdep + dlayr[layer]
            rlv[layer] = 0.20 * s.pltpop / dlayr[layer]
            if s.cumdep > s.rtdep:
                break
            layer += 1
        rlv[layer] = rlv[layer] * (1.0 - (s.cumdep - s.rtdep) / dlayr[layer])
        l1 = layer + 1
        if l1 < nlayr:
            for layer in range(l1, nlayr + 1):
                rlv[layer] = 0.0

    # Grow roots
    if s.grort <= 0.0001:
        return

    s.rlnew = s.grort * s.rlwr * s.pltpop
    s.cumdep = 0.0
    s.rnfac = 1.0
    layer = 0

    while s.cumdep < s.rtdep and layer < nlayr:
        layer = layer + 1
        s.cumdep = s.cumdep + dlayr[layer]
        # The extractable water is that of the layers as they were when the season started.
        if s.sw[layer] - s.ll[layer] < 0.25 * s.esw[layer]:
            s.swdf = 4.0 * (s.sw[layer] - s.ll[layer]) / s.esw[layer]
            s.swdf = max(s.swdf, 0.0)
        else:
            s.swdf = 1.0

        if s.iswnit != "N":
            s.rnfac = 1.0 - (1.17 * exp(-0.15 * (s.no3[layer] + s.nh4[layer])))
            s.rnfac = max(s.rnfac, 0.01)

        s.rldf[layer] = min(s.swdf, s.rnfac) * s.shf[layer] * dlayr[layer]

    l1 = layer

    # Too little air in the deepest layer with roots kills part of the roots.
    rtexf = 0.1
    swexf = 1.0
    if s.sat[layer] - s.sw[layer] < s.pormin:
        swexf = (s.sat[layer] - s.sw[layer]) / s.pormin
        swexf = min(swexf, 1.0)

    rtsurv = min(1.0, (1.0 - rtexf * (1.0 - swexf)))

    if s.cumdtt < 275.0:
        s.rtdep = s.rtdep + s.dtt * 0.1 * sqrt(s.shf[layer] * min(s.swfac * 2.0, s.swdf))
    else:
        s.rtdep = s.rtdep + s.dtt * 0.2 * sqrt(s.shf[layer] * min(s.swfac * 2.0, s.swdf))

    s.rtdep = min(s.rtdep, s.depmax)
    s.rldf[l1] = s.rldf[l1] * (1.0 - (s.cumdep - s.rtdep) / dlayr[l1])
    s.trldf = 0.0

    for layer in range(1, l1 + 1):
        s.trldf = s.trldf + s.rldf[layer]

    if s.trldf >= s.rlnew * 0.00001:
        s.rnlf = s.rlnew / s.trldf
        for layer in range(1, l1 + 1):
            rlv[layer] = rlv[layer] + s.rldf[layer] * s.rnlf / dlayr[layer] - 0.005 * rlv[layer]
            rlv[layer] = rlv[layer] * rtsurv
            # Truncated to three decimals. DSSAT computes the product in single precision,
            # in which a density of exactly 0.057 times 1000 is 57 and not 56.99999...
            # A density that falls within a few hundred-millionths of a thousandth may still
            # be truncated to the other side than in DSSAT: see tests/data/README.md.
            rlv[layer] = int(single(single(rlv[layer]) * 1000.0)) / 1000.0
            rlv[layer] = max(rlv[layer], 0.0)
            rlv[layer] = min(rlv[layer], 4.0)
