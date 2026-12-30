"""Rooting depth and root length density of CERES-Rice.

Fortran source: Plant/CERES-Rice/RI_Rootgr.for.
"""

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as r
from cropsimpy.crops.crgro._power import exp_real
from cropsimpy.crops.ricer.state import State


def rootgr_seasinit(s: State) -> None:
    """Save the initial soil profile and reset root growth (RI_ROOTGR)."""
    # RI_ROOTGR keeps DLAYR and DEPMAX across days, but rereads DUL, LL and WR.
    s.root_dlayr = s.dlayr.copy()
    s.depmax = s.ds[s.nlayr]
    s.rlv = [0.0] * (NL + 1)
    s.rtdep = 0.0
    # RI_IPROOTGR reads the same formatted depth as the establishment routine.
    if s.sdepth <= 0.0:
        s.sdepth = 2.0


def rootgr(s: State) -> None:
    """Grow the roots before today's phenology and biomass calculations."""
    rlv = s.rlv
    if s.yrdoy == s.yrplt and s.itrans in (2, 3):
        if s.itrans == 3:
            if s.iswwat == "Y":
                s.rtdep = 5.0
                sd2 = r(r(s.sumdtt * s.sumdtt) * r(0.001))
                wt = r(r(r(1.290) - r(r(0.008) * s.sumdtt)) + r(r(0.1095) * sd2))
                s.rtwt = r(wt / s.plants)
                rlv[1] = min(r(s.rtwt * s.plants), 0.5)
                rlv[2] = r(rlv[1] * r(0.9))
        else:
            s.rtdep = r(0.5 * s.rtdep)
        s.rtdep = max(s.rtdep, s.sdepth)
        rlv[1] = r(rlv[1] + r(0.75 * rlv[2]))
        rlv[2] = r(0.25 * rlv[2])
        return

    if s.grort <= 0.0:
        return
    dlayr = s.root_dlayr
    rlnew = r(r(s.grort * s.plants) * s.rlwr)
    trldf = cumdep = 0.0
    rnfac = 1.0
    rldf = [0.0] * (NL + 1)
    for layer in range(1, s.nlayr + 1):
        l1 = layer
        cumdep = r(cumdep + dlayr[layer])
        swdf = 1.0
        esw = r(s.dul[layer] - s.ll[layer])
        available = r(s.sw[layer] - s.ll[layer])
        if available < r(0.25 * esw):
            swdf = r(r(4.0 * available) / esw)
        swdf = max(swdf, 0.0)

        if s.iswnit == "Y":
            totinorgn = r(s.no3[layer] + s.nh4[layer])
            if layer == 1 and s.flood > 0.0:
                totinorgn = r(r(totinorgn + s.floodn.fldh4c) + s.floodn.fldn3c)
            if totinorgn > 50.0:
                rnfac = 1.0
            else:
                rnfac = r(1.0 - r(r(1.17) * exp_real(r(-0.25 * totinorgn))))
            rnfac = max(rnfac, r(0.01))

        rldf[layer] = r(r(min(swdf, rnfac) * s.shf[layer]) * dlayr[layer])
        if cumdep >= s.rtdep:
            extension = r(r(s.dtt * r(0.18)) * min(r(s.swfac * 1.5), swdf))
            s.rtdep = min(r(s.rtdep + extension), s.depmax)
            portion = r(1.0 - r(r(cumdep - s.rtdep) / dlayr[layer]))
            rldf[layer] = r(rldf[layer] * portion)
            trldf = r(trldf + rldf[layer])
            break
        trldf = r(trldf + rldf[layer])

    if trldf < r(rlnew * r(0.00001)) or trldf <= 0.0:
        return
    rnlf = r(rlnew / trldf)
    cumdep = 0.0
    for layer in range(1, l1 + 1):
        cumdep = r(cumdep + dlayr[layer])
        increase = r(r(rldf[layer] * rnlf) / dlayr[layer])
        rlv[layer] = r(r(rlv[layer] + increase) - r(r(0.005) * rlv[layer]))
        if cumdep >= 115.0:
            rlvf = r(r(0.377) - r(r(0.0015) * cumdep))
            rlv[layer] = min(rlv[layer], rlvf)
        rlv[layer] = max(rlv[layer], 0.0)
