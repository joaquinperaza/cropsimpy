"""Root growth and survival by soil layer in CERES-Sorghum.

Fortran sources: Plant/CERES-Sorghum/SG_ROOTGR.for and the SEASINIT
and INTEGR blocks of SG_CERES.for.
"""

from math import sqrt

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real
from cropsimpy.crops.sgcer.state import State


def rootgr_seasinit(s: State) -> None:
    """Store extractable water at the start of the season (SG_CERES)."""
    for layer in range(1, s.nlayr + 1):
        s.esw[layer] = f(s.dul[layer] - s.ll[layer])


def rootgr(s: State) -> None:
    """Deepen roots and update root length densities after growth (SG_ROOTGR)."""
    if s.iswwat != "Y":
        return
    s.depmax = s.ds[s.nlayr]
    # Sorghum deepens roots and applies mortality even when GRORT is zero.
    s.rlnew = f(f(s.grort * s.rlwr) * s.pltpop)
    s.cumdep = 0.0
    s.rnfac = 1.0
    s.rldf = [0.0] * (NL + 1)
    layer = 0
    while s.cumdep < s.rtdep and layer < s.nlayr:
        layer += 1
        s.cumdep = f(s.cumdep + s.dlayr[layer])
        if f(s.sw[layer] - s.ll[layer]) < f(0.25 * s.esw[layer]):
            s.swdf = f(f(4.0 * f(s.sw[layer] - s.ll[layer])) / s.esw[layer])
            s.swdf = max(s.swdf, 0.0)
        else:
            s.swdf = 1.0
        if s.iswnit != "N":
            mineral_n = f(s.no3[layer] + s.nh4[layer])
            s.rnfac = f(1.0 - f(f(1.17) * exp_real(f(f(-0.15) * mineral_n))))
            s.rnfac = max(s.rnfac, f(0.01))
        s.rldf[layer] = f(f(min(s.swdf, s.rnfac) * s.shf[layer]) * s.dlayr[layer])

    l1 = layer
    # Porosity at the root front controls survival in *all* rooted layers.
    rtexf = f(0.1)
    swexf = 1.0
    if f(s.sat[layer] - s.sw[layer]) < s.pormin:
        swexf = f(f(s.sat[layer] - s.sw[layer]) / s.pormin)
        swexf = min(swexf, 1.0)
    rtsurv = min(1.0, f(1.0 - f(rtexf * f(1.0 - swexf))))

    rate = f(0.1) if s.cumdtt < 275.0 else f(0.2)
    s.rtdep = f(
        s.rtdep + f(f(s.dtt * rate) * f(sqrt(f(s.shf[layer] * min(f(s.swfac * 2.0), s.swdf)))))
    )
    s.rtdep = min(s.rtdep, s.depmax)
    s.rldf[l1] = f(s.rldf[l1] * f(1.0 - f(f(s.cumdep - s.rtdep) / s.dlayr[l1])))
    s.trldf = 0.0
    for layer in range(1, l1 + 1):
        s.trldf = f(s.trldf + s.rldf[layer])
    if s.trldf >= f(s.rlnew * f(0.00001)) and s.trldf > 0.0:
        s.rnlf = f(s.rlnew / s.trldf)
        for layer in range(1, l1 + 1):
            rlv = s.rlv[layer]
            rlv = f(f(rlv + f(f(s.rldf[layer] * s.rnlf) / s.dlayr[layer])) - f(f(0.005) * rlv))
            # SG_ROOTGR does not truncate RLV to three decimals as MZ_ROOTGR does.
            s.rlv[layer] = min(max(f(rlv * rtsurv), 0.0), 4.0)
