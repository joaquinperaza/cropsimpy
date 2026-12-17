"""Root growth of CERES-Maize: rooting depth and root length density by layer.

A line-by-line translation: variable names are the Fortran names in lowercase and arrays keep
their Fortran indices.

Fortran source: ``Plant/CERES-Maize/MZ_ROOTS.for`` (``MZ_ROOTGR``).
"""

from math import sqrt

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real as exp
from cropsimpy.crops.mzcer.state import State


def rootgr_seasinit(s: State) -> None:
    """Start the season without roots (the ``SEASINIT`` phase)."""
    for layer in range(1, NL + 1):
        s.rlv[layer] = 0.0
        s.esw[layer] = f(s.dul[layer] - s.ll[layer])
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
        s.rtdep = f(s.rtdep + f(f(0.15) * s.dtt))

    if s.yrdoy == s.stgdoy[9]:
        # Emergence: the first roots
        s.cumdep = 0.0
        layer = 1
        while layer <= nlayr:
            s.cumdep = f(s.cumdep + dlayr[layer])
            rlv[layer] = f(f(f(0.20) * s.pltpop) / dlayr[layer])
            if s.cumdep > s.rtdep:
                break
            layer += 1
        rlv[layer] = f(rlv[layer] * f(1.0 - f(f(s.cumdep - s.rtdep) / dlayr[layer])))
        l1 = layer + 1
        if l1 < nlayr:
            for layer in range(l1, nlayr + 1):
                rlv[layer] = 0.0

    # Grow roots
    if s.grort <= f(0.0001):
        return

    s.rlnew = f(f(s.grort * s.rlwr) * s.pltpop)
    s.cumdep = 0.0
    s.rnfac = 1.0
    layer = 0

    while s.cumdep < s.rtdep and layer < nlayr:
        layer = layer + 1
        s.cumdep = f(s.cumdep + dlayr[layer])
        # The extractable water is that of the layers as they were when the season started.
        if f(s.sw[layer] - s.ll[layer]) < f(0.25 * s.esw[layer]):
            s.swdf = f(f(4.0 * f(s.sw[layer] - s.ll[layer])) / s.esw[layer])
            s.swdf = max(s.swdf, 0.0)
        else:
            s.swdf = 1.0

        if s.iswnit != "N":
            s.rnfac = f(1.0 - f(f(1.17) * exp(f(-f(0.15) * f(s.no3[layer] + s.nh4[layer])))))
            s.rnfac = max(s.rnfac, f(0.01))

        s.rldf[layer] = f(f(min(s.swdf, s.rnfac) * s.shf[layer]) * dlayr[layer])

    l1 = layer

    # Too little air in the deepest layer with roots kills part of the roots.
    rtexf = f(0.1)
    swexf = 1.0
    if f(s.sat[layer] - s.sw[layer]) < s.pormin:
        swexf = f(f(s.sat[layer] - s.sw[layer]) / s.pormin)
        swexf = min(swexf, 1.0)

    rtsurv = min(1.0, f(1.0 - f(rtexf * f(1.0 - swexf))))

    if s.cumdtt < 275.0:
        s.rtdep = f(
            s.rtdep
            + f(f(s.dtt * f(0.1)) * f(sqrt(f(s.shf[layer] * min(f(s.swfac * 2.0), s.swdf)))))
        )
    else:
        s.rtdep = f(
            s.rtdep
            + f(f(s.dtt * f(0.2)) * f(sqrt(f(s.shf[layer] * min(f(s.swfac * 2.0), s.swdf)))))
        )

    s.rtdep = min(s.rtdep, s.depmax)
    s.rldf[l1] = f(s.rldf[l1] * f(1.0 - f(f(s.cumdep - s.rtdep) / dlayr[l1])))
    s.trldf = 0.0

    for layer in range(1, l1 + 1):
        s.trldf = f(s.trldf + s.rldf[layer])

    if s.trldf >= f(s.rlnew * f(0.00001)):
        s.rnlf = f(s.rlnew / s.trldf)
        for layer in range(1, l1 + 1):
            rlv[layer] = f(
                f(rlv[layer] + f(f(s.rldf[layer] * s.rnlf) / dlayr[layer]))
                - f(f(0.005) * rlv[layer])
            )
            rlv[layer] = f(rlv[layer] * rtsurv)
            # Truncated to three decimals. DSSAT computes the product in single precision,
            # in which a density of exactly 0.057 times 1000 is 57 and not 56.99999...
            rlv[layer] = f(int(f(rlv[layer] * 1000.0)) / 1000.0)
            rlv[layer] = max(rlv[layer], 0.0)
            rlv[layer] = min(rlv[layer], 4.0)
