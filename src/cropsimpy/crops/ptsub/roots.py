"""Root growth of SUBSTOR-Potato.

Fortran source: ``Plant/SUBSTOR-Potato/PT_ROOTGR.for``. Every operation is rounded to ``REAL``.
"""

from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real
from cropsimpy.crops.ptsub.state import State


def _first_roots(s: State) -> None:
    """Give the roots of the first day to the top 20 cm of the soil."""
    s.first_roots = False
    rtdepi = min(20.0, s.ds[s.nlayr])
    s.rtdep = rtdepi
    rlv_init = f(f(f(s.grort * s.rlwr) * s.pltpop) / rtdepi)
    cumdep = 0.0
    for layer in range(1, s.nlayr + 1):
        dep = min(f(rtdepi - cumdep), s.dlayr[layer])
        cumdep = f(cumdep + dep)
        s.rlv[layer] = f(f(rlv_init * dep) / s.dlayr[layer])
        if cumdep >= rtdepi:
            break


def _more_roots(s: State) -> None:
    """Deepen the roots and share the new ones among the layers."""
    rlnew = f(f(s.grort * s.rlwr) * s.pltpop)
    trldf = 0.0
    cumdep = 0.0
    rnfac = 1.0
    rldf = [0.0] * len(s.rlv)
    last = 0
    for layer in range(1, s.nlayr + 1):
        last = layer
        dlayr = s.dlayr[layer]
        esw = f(s.dul[layer] - s.ll[layer])
        cumdep = f(cumdep + dlayr)
        swdf = 1.0
        available = f(s.sw[layer] - s.ll[layer])
        if available < f(0.25 * esw):
            swdf = f(f(4.0 * available) / esw)
        swdf = max(swdf, 0.0)
        if s.iswnit != "N":
            mineral = f(s.nh4[layer] + s.no3[layer])
            rnfac = f(1.0 - f(f(1.17) * exp_real(f(f(-0.15) * mineral))))
            rnfac = max(rnfac, f(0.01))
        rldf[layer] = f(f(min(swdf, rnfac) * s.shf[layer]) * dlayr)
        if cumdep < s.rtdep:
            trldf = f(trldf + rldf[layer])
        else:
            deeper = f(f(s.dtt * f(1.3)) * min(f(s.swfac * 2.0), swdf))
            s.rtdep = min(f(s.rtdep + deeper), s.depmax)
            rldf[layer] = f(rldf[layer] * f(1.0 - f(f(cumdep - s.rtdep) / dlayr)))
            trldf = f(trldf + rldf[layer])
            break
    if trldf >= f(rlnew * f(0.00001)):
        rnlf = f(rlnew / trldf)
        for layer in range(1, last + 1):
            rlv = s.rlv[layer]
            grown = f(rlv + f(f(rldf[layer] * rnlf) / s.dlayr[layer]))
            s.rlv[layer] = min(max(f(grown - f(f(0.005) * rlv)), 0.0), 5.0)


def rootgr(s: State) -> None:
    """Grow the roots by one day (PT_ROOTGR, RATE).

    The driver calls it before the phenology and the growth: the new roots (GRORT) and the
    thermal time (DTT) are those of the day before and the water stress is that of the day.
    """
    if s.first_roots:
        _first_roots(s)
    else:
        _more_roots(s)
    trlv = 0.0
    for layer in range(1, s.nlayr + 1):
        trlv = f(trlv + f(s.rlv[layer] * s.dlayr[layer]))
    s.trlv = trlv
