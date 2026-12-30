"""CERES-Rice nitrogen stress and uptake from soil and flood water.

Fortran sources: Plant/CERES-Rice/RI_Nfacto.for and RI_Nuptak.for.
"""

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as r
from cropsimpy.crops.crgro._power import exp_real
from cropsimpy.crops.ricer.state import State
from cropsimpy.crops.ricer.transplant import nfacto as _nfacto


def nfacto_seasinit(s: State) -> None:
    """Initialize RI_NFACTO before RI_GROSUB applies the nitrogen switch."""
    s.nstres = s.agefac = s.ndef3 = s.nfac = 1.0
    s.tcnp = s.tanc = r(0.044)
    s.rcnp = r(0.01)
    s.tmnc = 0.0


def nfacto(s: State, xstage: float | None = None) -> None:
    """Use the same RI_NFACTO curve as TRNSPL_GROSUB, at today's stage by default."""
    _nfacto(s, s.xstage if xstage is None else xstage)


def nuptak_seasinit(s: State) -> None:
    """Reset root N losses and the nitrogen taken from soil and flood water."""
    s.unh4 = [0.0] * (NL + 1)
    s.uno3 = [0.0] * (NL + 1)
    s.rnloss = [0.0] * (NL + 1)
    s.trnlos = s.cumfnu = s.cumnuptake = 0.0
    s.floodn.frnh4u = s.floodn.frno3u = 0.0


def _availability(concentration: float) -> float:
    factor = r(1.0 - exp_real(r(r(-0.030) * concentration)))
    return 0.0 if factor < r(0.03) else min(factor, 1.0)


def nuptak(s: State) -> None:
    """Distribute N uptake and return senesced roots to their soil layers.

    Soil and flood water have separate uptake fluxes in kg N/ha. The crop
    accumulates their sum in the same units, and stores tissue N in g/plant.
    """
    floodn = s.floodn
    nlayr = s.nlayr
    sno3 = [0.0] * (NL + 1)
    snh4 = [0.0] * (NL + 1)
    esw = [0.0] * (NL + 1)
    for layer in range(1, nlayr + 1):
        sno3[layer] = r(s.no3[layer] / s.kg2ppm[layer])
        snh4[layer] = r(s.nh4[layer] / s.kg2ppm[layer])
        esw[layer] = r(s.dul[layer] - s.ll[layer])
        s.uno3[layer] = s.unh4[layer] = 0.0

    s.trnlos = 0.0
    if s.rtwt > 0.0:
        s.ranc = r(s.rootn / s.rtwt)
    if s.stovwt > 0.0:
        s.tanc = r(s.stovn / s.stovwt)
    trlv = trnu = 0.0
    s.rnloss = [0.0] * (NL + 1)
    rno3u = [0.0] * (NL + 1)
    rnh4u = [0.0] * (NL + 1)
    tempru = [0.0] * (NL + 1)
    for layer in range(1, nlayr + 1):
        trlv = r(trlv + s.rlv[layer])
        if s.st[layer] < 9.0:
            tempru[layer] = 0.0
        elif s.st[layer] > 27.0:
            tempru[layer] = 1.0
        else:
            tempru[layer] = r(1.0 - r(r(0.055) * r(27.0 - s.st[layer])))

    dng = r(s.pdwi * s.tcnp)
    tndem = max(r(r(s.stovwt * r(s.tcnp - s.tanc)) + dng), 0.0)
    rndem = max(r(r(s.rtwt * r(s.rcnp - s.ranc)) + r(s.pgrort * s.rcnp)), 0.0)
    ndem = r(tndem + rndem)
    andem = r(r(ndem * s.plants) * 10.0)

    for layer in range(1, nlayr + 1):
        if s.rlv[layer] < r(0.001):
            break
        # L1 is a SAVE variable. It is only assigned on entering a rooted layer.
        s.root_l1 = layer
        fnh4 = _availability(r(s.nh4[layer] - 0.5))
        fno3 = _availability(s.no3[layer])
        smdfr = r(r(s.sw[layer] - s.ll[layer]) / esw[layer])
        smdfr = min(max(smdfr, 0.0), 1.0)
        if s.flood > 0.0:
            smdfr = 1.0
        rfac = r(r(r(s.rlv[layer] * smdfr) * smdfr) * s.dlayr[layer])
        rfac = r(r(rfac * 100.0) * tempru[layer])
        rno3u[layer] = r(r(rfac * fno3) * r(0.008))
        rnh4u[layer] = r(r(rfac * fnh4) * r(0.008))
        trnu = r(r(trnu + rno3u[layer]) + rnh4u[layer])

    frnh4u = frno3u = 0.0
    flooded_roots = s.flood > 0.0 and s.rlv[1] > 1.0
    if flooded_roots:
        fnh4 = _availability(floodn.fldh4c) if floodn.fldh4c < 500.0 else 1.0
        fno3 = _availability(floodn.fldn3c) if floodn.fldn3c < 500.0 else 1.0
        rfac = r(r(r(r(r(0.005) * s.rlv[1]) * s.flood) * 10.0) * tempru[1])
        frno3u = r(r(rfac * fno3) * r(0.008))
        frnh4u = r(r(rfac * fnh4) * r(0.008))
        trnu = r(r(trnu + frno3u) + frnh4u)

    if andem <= 0.0:
        nuf = 0.0
    else:
        andem = min(andem, trnu)
        if trnu < r(0.0001):
            # The Fortran return precedes the final assignments to FLOODN.
            return
        nuf = r(andem / trnu)

    trnu = 0.0
    for layer in range(1, s.root_l1 + 1):
        s.uno3[layer] = min(r(rno3u[layer] * nuf), sno3[layer])
        s.unh4[layer] = min(r(rnh4u[layer] * nuf), snh4[layer])
        if s.tanc > s.tcnp and trlv > 0.0:
            loss = r(r(r(s.ranc * s.rtwt) * r(0.075)) * s.plants)
            s.rnloss[layer] = r(r(loss * s.rlv[layer]) / trlv)
        s.senesce_rese[layer] = r(s.rnloss[layer] * 10.0)
        if s.ranc > 0.0:
            s.senesce_reswt[layer] = r(s.senesce_rese[layer] / s.ranc)
        else:
            s.senesce_reswt[layer] = r(r(s.senesce_rese[layer] * 10.0) / r(0.40))
        s.senesce_reslig[layer] = r(s.senesce_reswt[layer] * s.pligrt)
        s.trnlos = r(s.trnlos + s.rnloss[layer])
        trnu = r(r(trnu + s.uno3[layer]) + s.unh4[layer])

    if flooded_roots:
        frno3u = min(r(frno3u * nuf), floodn.fldn3)
        frnh4u = min(r(frnh4u * nuf), floodn.fldh4)
        trnu = r(r(trnu + frno3u) + frnh4u)
    s.cumnuptake = r(s.cumnuptake + trnu)
    scale = r(s.plants * 10.0)
    trnu = r(trnu / scale)
    s.cumfnu = r(s.cumfnu + r(r(frnh4u + frno3u) / scale))
    if ndem > trnu and ndem > r(1e-6):
        factor = r(trnu / ndem)
        ndem = trnu
        tndem = r(tndem * factor)
        rndem = r(rndem * factor)
    dstovn = drootn = 0.0
    if ndem > 0.0:
        dstovn = r(r(r(tndem / ndem) * trnu) - r(r(s.ptf * s.trnlos) / scale))
        drootn = r(r(r(rndem / ndem) * trnu) - r(r(r(1.0 - s.ptf) * s.trnlos) / scale))
    s.stovn = r(s.stovn + dstovn)
    s.rootn = r(s.rootn + drootn)
    s.tanc = r(s.stovn / s.stovwt)
    s.ranc = r(s.rootn / s.rtwt)
    floodn.frnh4u = frnh4u
    floodn.frno3u = frno3u
