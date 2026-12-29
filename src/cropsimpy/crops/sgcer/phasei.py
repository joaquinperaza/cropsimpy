"""Stage transitions of CERES-Sorghum.

Fortran source: Plant/CERES-Sorghum/SG_PHASEI.for.
"""

from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real
from cropsimpy.crops.sgcer.state import State


def flowering_time(s: State) -> float:
    """Thermal time to anthesis, recomputed with today's civil day length."""
    if s.twilen > s.p2o:
        return f(s.p3 + f(s.p2r * f(s.twilen - s.p2o)))
    return s.p3


def phasei(s: State) -> None:
    """Start the next stage and initialize its state (SG_PHASEI)."""
    s.cnsd1 = s.cnsd2 = s.csd1 = s.csd2 = 0.0
    s.icsdur = 1
    if s.istage == 1:
        s.istage = 2
        s.sind = 0.0
        s.bioms1 = s.bioms2 = f(0.1)
        s.cump2 = 0.0
    elif s.istage == 2:
        s.istage = 3
        s.tlno = f(f(s.cumdtt / 35.0) + 6.0)
        s.bioms1 = f(s.biomas / s.pltpop)
        s.xnti = f(s.sumdtt / 43.0)
        s.idur1 = 0
        s.plamx = s.pla
        s.tdur = s.sumrtr = s.sumdtt = 0.0
    elif s.istage == 3:
        s.istage = 4
        s.pgc = 0.0
        s.paf = f(0.1)
        s.tsize = exp_real(f(f(-0.15) * f(s.pltpop - 2.0)))
        s.ptf = 1.0
        s.sumdtt = f(s.sumdtt - f(s.panth - s.p3))
        s.pflowr = flowering_time(s)
        s.cump4 = 0.0
    elif s.istage == 4:
        s.istage = 5
        s.vanc = s.tanc
        s.vmnc = s.tmnc
        ag2 = f(s.g2 * f(0.05))
        s.panwt = f(s.stmwt * ag2)
        # SG_PHASEI moves stem mass but never sets Stem2Ear for P_Ceres.
        s.stmwt = f(s.stmwt - s.panwt)
        s.grainn = f(s.panwt * s.tcnp)
        s.stovn = f(s.stovn - s.grainn)
        s.stovwt = f(s.stovwt - s.panwt)
        s.swmin = f(s.stmwt * f(0.80))
        s.lwmin = f(s.lfwt * f(0.95))
        s.swmax = s.stmwt
        s.pgc = f(s.panwt * ag2)
        s.gpp = f(1340.0 * f(f(s.bioms2 - s.bioms1) / s.idur1))
        s.sumdtt = f(s.sumdtt - f(s.pflowr + s.p4))
        s.emat = 0.0
    elif s.istage == 5:
        s.istage = 6
    elif s.istage == 6:
        s.istage = 7
        s.cumdtt = s.dtt = 0.0
    elif s.istage == 7:
        s.istage = 8
        s.rtdep = s.sdepth
        s.sumdtt = 0.0
    elif s.istage == 8:
        s.istage = 9
        s.cumdtt = 0.0
        s.nstres = s.agefac = 1.0
        s.sumdtt = 0.0
    elif s.istage == 9:
        s.istage = 1
        s.sumdtt = f(s.sumdtt - s.p9)
        s.grostm = s.grnwt = s.senla = s.grort = 0.0
        s.tiln = 1.0
        s.grolf = s.slan = 0.0
        s.tlno = 30.0
        s.leafno = 1
        s.cumdtt = f(s.cumdtt - s.p9)
        s.tpsm = 1.0
        s.plan = s.plato = 0.0
        s.plao = s.pla = 0.5
        s.lfwt = s.mlfwt = f(0.01)
        s.tlfwt = f(0.005)
        s.rtwt = s.stmwt = s.mstmwt = f(0.006)
        s.tstmwt = f(0.001)
        s.panwt = s.mpanwt = s.tpanwt = 0.0
        s.mgrostm = s.tgrostm = s.tgrolf = s.mgrolf = 0.0
        s.mgropan = s.tgropan = s.tcarbo = s.tdur = s.sumrtr = 0.0
        s.cumph = f(s.sumdtt / s.phint)
        s.stovwt = f(0.016)
        s.play = f(f(0.130) + f(f(0.003) * s.g1))
        s.seedrv = f(0.020)
        s.lai = f(f(s.pltpop * s.pla) * f(0.0001))
        s.biomas = s.stovwt
        s.cumdep = 0.0
        if s.iswwat == "N":
            return

        # Emergence initializes root length only when water is simulated.
        for layer in range(1, s.nlayr + 1):
            s.cumdep = f(s.cumdep + s.dlayr[layer])
            s.rlv[layer] = f(f(f(0.20) * s.pltpop) / s.dlayr[layer])
            if s.cumdep > s.rtdep:
                break
        else:
            layer = s.nlayr + 1
        s.rlv[layer] = f(s.rlv[layer] * f(1.0 - f(f(s.cumdep - s.rtdep) / s.dlayr[layer])))
        if layer + 1 < s.nlayr:
            for index in range(layer + 1, s.nlayr + 1):
                s.rlv[index] = 0.0
        for index in range(1, s.nlayr + 1):
            s.rwu[index] = 0.0
        if s.iswnit != "N":
            s.ranc = f(0.025)
            s.tanc = f(0.050)
            s.grainn = 0.0
            s.rootn = f(s.ranc * s.rtwt)
            s.stovn = f(s.stovwt * s.tanc)
    else:
        raise ValueError(f"invalid CERES-Sorghum stage {s.istage}")
