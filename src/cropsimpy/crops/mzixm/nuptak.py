"""Organ-specific nitrogen demand, root uptake and senescence.

Fortran source: Plant/CERES-IXIM-Maize/MZ_IX_NUPTAK.for.
"""

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as f
from cropsimpy.core.precision import exp
from cropsimpy.crops.mzcer.state import State


def nuptak_seasinit(s: State) -> None:
    s.andem = 0.0
    s.dleafn = 0.0
    s.dearn = 0.0
    s.dng = 0.0
    s.drootn = 0.0
    s.dstemn = 0.0
    s.dstovn = 0.0
    s.eanc = 0.0
    s.earn = 0.0
    s.endem = 0.0
    s.factor = 0.0
    s.fnh4 = 0.0
    s.fno3 = 0.0
    i = 0
    s.l1 = 0
    s.lanc = 0.0
    s.leafgn = 0.0
    s.leafn = 0.0
    s.leafsn = 0.0
    s.lfnrt = 0.0
    s.lndem = 0.0
    s.ndem = 0.0
    s.nrf = 0.0
    s.nuf = 0.0
    s.ondem = 0.0
    s.rfac = 0.0
    s.rndem = 0.0
    s.rnloss = 0.0
    s.rootn = 0.0
    s.sanc = 0.0
    s.smdfr = 0.0
    s.snav = 0.0
    s.sndem = 0.0
    s.stemn = 0.0
    s.stovn = 0.0
    s.tndem = 0.0
    s.totna = 0.0
    s.trlv = 0.0
    s.trnlos = 0.0
    s.trnu = 0.0
    s.xmin = 0.0
    s.xndem = 0.0
    s.xnu = 0.0
    for i in range(1, 50 + 1):
        s.leafng[i] = 0.0
        s.leafns[i] = 0.0
        s.leafwtgy[i] = 0.0
        s.lfan[i] = 0.0
    s.rnh4u = [0.0] * (NL + 1)
    s.rno3u = [0.0] * (NL + 1)
    s.snh4 = [0.0] * (NL + 1)
    s.sno3 = [0.0] * (NL + 1)
    s.unh4 = [0.0] * (NL + 1)
    s.uno3 = [0.0] * (NL + 1)


def nuptak(s: State) -> None:
    if s.rtwt > 0.0:
        s.ranc = f(s.rootn / s.rtwt)
    if s.stovwt > 0.0:
        s.tanc = f(s.stovn / s.stovwt)
    if s.stmwt > 0.0:
        s.sanc = f(s.stemn / s.stmwt)
    if s.lfwt > 0.0:
        s.lanc = f(s.leafn / s.lfwt)
    if s.earowt > 0.0:
        s.eanc = f(s.earn / s.earowt)
    else:
        s.eanc = 0.0
    for l in range(1, s.nlayr + 1):
        s.rno3u[l] = 0.0
        s.rnh4u[l] = 0.0
        s.trlv = f(s.trlv + f(s.rlv[l] * s.dlayr[l]))
        s.sno3[l] = f(s.no3[l] / s.kg2ppm[l])
        s.snh4[l] = f(s.nh4[l] / s.kg2ppm[l])
    if s.pdwi == 0.0:
        s.pdwi = 1.0
    s.dng = f(s.pdwi * s.tcnp)
    if s.xstage <= f(1.2):
        s.dng = 0.0
    s.tndem = f(f(s.stovwt * f(s.tcnp - s.tanc)) + s.dng)
    s.rndem = f(f(s.rtwt * f(s.rcnp - s.ranc)) + f(s.pgrort * s.rcnp))
    s.sndem = max(f(f(s.stmwt * f(s.scnp - s.sanc)) + f(s.pgrost * s.scnp)), 0.0)
    s.endem = max(f(f(s.earowt * f(s.ecnp - s.eanc)) + f(s.pgroea * s.ecnp)), 0.0)
    s.lndem = max(f(f(s.lfwt * f(s.lcnp - s.lanc)) + f(s.pgrolf * s.lcnp)), 0.0)
    s.ondem = f(f(s.lndem + s.sndem) + s.endem)
    s.ndem = f(s.tndem + s.rndem)
    s.andem = f(f(s.ndem * s.pltpop) * 10.0)
    for l in range(1, s.nlayr + 1):
        if s.rlv[l] != 0.0:
            s.l1 = l
            s.smdfr = f(
                1.5
                - f(
                    6.0
                    * f(
                        f(f(f(s.sw[l] - s.ll[l]) / f(s.sat[l] - s.ll[l])) - 0.5)
                        * f(f(f(s.sw[l] - s.ll[l]) / f(s.sat[l] - s.ll[l])) - 0.5)
                    )
                )
            )
            s.smdfr = max(s.smdfr, 0.0)
            s.smdfr = min(s.smdfr, 1.0)
            s.rfac = f(1.0 - exp(f(-8.0 * s.rlv[l])))
            s.fnh4 = f(s.shf[l] * f(0.075))
            s.fno3 = f(s.shf[l] * f(0.075))
            s.rnh4u[l] = f(f(f(f(s.rfac * s.smdfr) * s.fnh4) * f(s.nh4[l] - 0.5)) * s.dlayr[l])
            s.rno3u[l] = f(f(f(f(s.rfac * s.smdfr) * s.fno3) * s.no3[l]) * s.dlayr[l])
            s.rnh4u[l] = max(s.rnh4u[l], 0.0)
            s.rno3u[l] = max(s.rno3u[l], 0.0)
            s.trnu = f(f(s.trnu + s.rno3u[l]) + s.rnh4u[l])
    s.xnu = f(f(f(s.nx * f(1.0 - exp(f(-f(0.8) * s.carbo)))) * s.pltpop) * 10.0)
    if s.trnu > s.xnu:
        s.nrf = f(s.xnu / s.trnu)
        s.trnu = 0.0
        for l in range(1, s.l1 + 1):
            s.rno3u[l] = f(s.rno3u[l] * s.nrf)
            s.rnh4u[l] = f(s.rnh4u[l] * s.nrf)
            s.trnu = f(f(s.trnu + s.rno3u[l]) + s.rnh4u[l])
    if s.andem <= 0.0:
        s.trnu = 0.0
        s.nuf = 0.0
    else:
        s.andem = min(s.andem, s.trnu)
        if s.trnu == 0.0:
            return
        s.nuf = f(s.andem / s.trnu)
        s.trnu = 0.0
    for l in range(1, s.l1 + 1):
        s.uno3[l] = f(s.rno3u[l] * s.nuf)
        s.unh4[l] = f(s.rnh4u[l] * s.nuf)
        s.xmin = f(0.25 / s.kg2ppm[l])
        s.uno3[l] = min(s.uno3[l], f(s.sno3[l] - s.xmin))
        s.uno3[l] = max(s.uno3[l], 0.0)
        s.xmin = f(0.5 / s.kg2ppm[l])
        s.unh4[l] = min(s.unh4[l], f(s.snh4[l] - s.xmin))
        s.unh4[l] = max(s.unh4[l], 0.0)
        s.trnu = f(f(s.trnu + s.uno3[l]) + s.unh4[l])
    if s.pltpop > 0.0:
        s.trnu = f(s.trnu / f(s.pltpop * 10.0))
    else:
        s.trnu = 0.0
    if s.ndem > s.trnu:
        s.xndem = s.trnu
        s.factor = f(s.xndem / s.ndem)
        s.ndem = s.xndem
        s.tndem = f(s.tndem * s.factor)
        s.rndem = f(s.rndem * s.factor)
    s.dleafn = 0.0
    s.dstemn = 0.0
    s.dearn = 0.0
    if s.ndem <= 0.0 or s.trnu <= 0.0:
        s.dstovn = 0.0
        s.drootn = 0.0
    else:
        s.trnlos = 0.0
        for l in range(1, s.l1 + 1):
            s.rnloss = f(
                f(f(f(f(f(s.ranc * s.rtwt) * f(0.005)) * s.pltpop) * s.rlv[l]) * s.dlayr[l])
                / s.trlv
            )
            s.senesce_rese[l] = f(s.rnloss * 10.0)
            if s.ranc > 0.0:
                s.senesce_reswt[l] = f(s.senesce_rese[l] / s.ranc)
            else:
                s.senesce_reswt[l] = f(f(s.senesce_rese[l] * 10.0) / f(0.4))
            s.senesce_reslig[l] = f(s.senesce_reswt[l] * s.pligrt)
            s.trnlos = f(s.trnlos + s.rnloss)
        if s.ndem > 0.0 and s.pltpop > 0.0:
            s.dstovn = f(f(f(s.tndem / s.ndem) * s.trnu) - f(f(s.ptf * s.trnlos) / s.pltpop))
            s.drootn = f(
                f(f(s.rndem / s.ndem) * s.trnu) - f(f(f(1.0 - s.ptf) * s.trnlos) / s.pltpop)
            )
            if s.dstovn > 0.0 and s.ondem > 0.0:
                s.dleafn = f(f(s.lndem / s.ondem) * s.dstovn)
                s.dstemn = f(f(s.sndem / s.ondem) * s.dstovn)
                s.dearn = f(f(s.endem / s.ondem) * s.dstovn)
            else:
                s.dstemn = s.dstovn
    s.stovn = f(s.stovn + s.dstovn)
    s.rootn = f(s.rootn + s.drootn)
    s.leafn = f(s.leafn + s.dleafn)
    s.stemn = f(s.stemn + s.dstemn)
    s.earn = f(s.earn + s.dearn)
    if s.stovwt > 0.0:
        s.tanc = f(s.stovn / s.stovwt)
    if s.lfwt > 0.0:
        s.lanc = f(s.leafn / s.lfwt)
    if s.stmwt > 0.0:
        s.sanc = f(s.stemn / s.stmwt)
    if s.earowt > 0.0:
        s.eanc = f(s.earn / s.earowt)
    else:
        s.eanc = 0.0
    if s.rtwt > f(f(0.1) * s.rtwt) and s.rtwt > 0.0:
        s.ranc = f(s.rootn / f(s.rtwt - f(f(0.01) * s.rtwt)))
