"""Phenological development, thermal time and kernel-set stages.

Fortran source: Plant/CERES-IXIM-Maize/MZ_IX_PHENOL.for.
"""

from cropsimpy.core import overview
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.crops.mzcer.state import State
from cropsimpy.crops.utils import layer_water
from cropsimpy.weather._real import sinf


def phenol_seasinit(s: State) -> None:
    s.kep = f(f(s.kcan / f(1 - f(0.07))) * f(1 - 0.25))
    for i in range(1, 20 + 1):
        s.stgdoy[i] = 9999999
    s.stgdoy[14] = s.yrsim
    s.cumdtt = 0.0
    s.sumdtt = 0.0
    s.gddae = 0.0
    s.dtt = 0.0
    s.gpp = 0.0
    s.istage = 7
    s.xstage = f(0.1)
    s.z2stage = 0.0
    s.mdate = -99
    s.dummy = 0
    s.isdate = 0
    s.tnsoil = 0.0
    s.tmsoil = 0.0
    s.th = 0.0
    s.tempcx = 0.0
    s.tempcr = 0.0
    s.tdsoil = 0.0
    s.swsd = 0.0
    s.snup = 0.0
    s.sndn = 0.0
    s.s1 = 0.0
    s.ratein = 0.0
    s.psker = 0.0
    s.pdtt = 0.0
    s.p9 = 0.0
    s.p3 = 0.0
    s.ndas = int(0.0)
    s.l0 = int(0.0)
    s.dlv = 0.0
    s.dec = 0.0
    s.c1 = 0.0
    s.acoef = 0.0
    s.dopt = 0.0
    s.seedfrac = 0.0
    s.vegfrac = 0.0


def phenol(s: State) -> None:
    i = 0
    s.tempcn = s.tmin
    s.tempcx = s.tmax
    s.xs = s.snow
    s.xs = min(s.xs, 15.0)
    if s.tmin < 0.0:
        s.tempcn = f(
            2.0 + f(s.tmin * f(f(0.4) + f(f(0.0018) * f(f(s.xs - 15.0) * f(s.xs - 15.0)))))
        )
    if s.tmax < 0.0:
        s.tempcx = f(
            2.0 + f(s.tmax * f(f(0.4) + f(f(0.0018) * f(f(s.xs - 15.0) * f(s.xs - 15.0)))))
        )
    s.tempcr = f(f(s.tempcx + s.tempcn) / 2.0)
    s.dopt = s.topt
    if s.istage > 3 and s.istage <= 6:
        s.dopt = s.ropt
    if s.tmax < s.tbase:
        s.dtt = 0.0
    elif s.tmin > s.dopt:
        s.dtt = f(s.dopt - s.tbase)
    elif s.leafno <= 10:
        if s.xs > 0.0:
            s.dtt = f(f(f(s.tempcn + s.tempcx) / 2.0) - s.tbase)
        else:
            s.acoef = f(f(f(0.01061) * s.srad) + f(0.5902))
            s.tdsoil = f(f(s.acoef * s.tmax) + f(f(1.0 - s.acoef) * s.tmin))
            s.tnsoil = f(f(f(0.36354) * s.tmax) + f(f(0.63646) * s.tmin))
            if s.tdsoil < s.tbase:
                s.dtt = 0.0
            else:
                s.tnsoil = max(s.tnsoil, s.tbase)
                s.tdsoil = min(s.tdsoil, s.dopt)
                s.tmsoil = f(
                    f(s.tdsoil * f(s.dayl / 24.0)) + f(s.tnsoil * f(f(24.0 - s.dayl) / 24.0))
                )
                if s.tmsoil < s.tbase:
                    s.dtt = f(f(f(s.tbase + s.tdsoil) / 2.0) - s.tbase)
                else:
                    s.dtt = f(f(f(s.tnsoil + s.tdsoil) / 2.0) - s.tbase)
                s.dtt = min(s.dtt, f(s.dopt - s.tbase))
    elif s.tmin < s.tbase or s.tmax > s.dopt:
        s.dtt = 0.0
        for i in range(1, 24 + 1):
            s.th = f(
                f(f(s.tmax + s.tmin) / 2.0)
                + f(f(f(s.tmax - s.tmin) / 2.0) * sinf(f(f(f(3.14) / 12.0) * i)))
            )
            s.th = max(s.th, s.tbase)
            s.th = min(s.th, s.dopt)
            s.dtt = f(s.dtt + f(f(s.th - s.tbase) / 24.0))
    else:
        s.dtt = f(f(f(s.tmax + s.tmin) / 2.0) - s.tbase)
    s.dtt = max(s.dtt, 0.0)
    s.sumdtt = f(s.sumdtt + s.dtt)
    s.cumdtt = f(s.cumdtt + s.dtt)
    if s.istage == 7:
        s.stgdoy[s.istage] = s.yrdoy
        s.ndas = int(0.0)
        s.istage = 8
        s.sumdtt = 0.0
        if s.iswwat == "N":
            return
        s.cumdep = 0.0
        # A DO loop that ends leaves its variable one past the last layer: the layer of a
        # seed that is below the profile.
        s.l0 = s.nlayr + 1
        for l in range(1, s.nlayr + 1):
            s.cumdep = f(s.cumdep + s.dlayr[l])
            if s.sdepth < s.cumdep:
                s.l0 = l
                break
        return
    elif s.istage == 8:
        sw0, ll0 = layer_water(s.sw, s.ll, s.l0, s.nlayr)
        if s.iswwat != "N" and sw0 <= ll0:
            sw1, ll1 = layer_water(s.sw, s.ll, s.l0 + 1, s.nlayr)
            s.swsd = f(f(f(sw0 - ll0) * f(0.65)) + f(f(sw1 - ll1) * f(0.35)))
            s.ndas = s.ndas + 1
            if s.ndas >= s.dsgt:
                s.istage = 6
                s.pltpop = 0.0
                s.gpp = 1.0
                message = f"Crop failure because of lack of germination within{s.dsgt:7.3f} days of sowing."
                warning("MZPHEN", [message])
                # WRITE (NOUTDO,3500) gives no value to the F7.3 of the format, and the line
                # of OVERVIEW.OUT ends where the number of days would start.
                overview.write("Crop failure because of lack of germination within")
                s.mdate = s.yrdoy
                s.cropstatus = 12
                return
            if s.swsd < s.swcg:
                return
        s.stgdoy[s.istage] = s.yrdoy
        s.istage = 9
        s.cumdtt = 0.0
        s.sumdtt = 0.0
        s.p9 = f(45.0 + f(s.gdde * s.sdepth))
        return
    elif s.istage == 9:
        s.ndas = s.ndas + 1
        if s.yremrg <= 0:
            if s.sumdtt < s.p9:
                return
        else:
            if s.yrdoy < s.yremrg:
                return
        if s.p9 > s.dget:
            s.istage = 6
            s.pltpop = 0.0
            s.gpp = 1.0
            message = "          No emergence. Seed ran out of metabolite."
            warning("MZPHEN", [message])
            overview.write(message)
            s.mdate = s.yrdoy
            s.cropstatus = 12
            return
        s.stgdoy[s.istage] = s.yrdoy
        s.istage = 1
        s.sumdtt = f(s.sumdtt - s.p9)
        s.tlno = 0.0
        s.gddae = s.sumdtt
        s.yremrg = s.stgdoy[9]
        return
    elif s.istage == 1:
        s.gddae = f(s.gddae + s.dtt)
        s.ndas = s.ndas + 1
        s.xstage = f(s.sumdtt / s.p1)
        s.vegfrac = f(s.sumdtt / f(s.p1 + f(25.0 * f(s.dopt - s.tbase))))
        s.z2stage = f(f(0.25 * s.sumdtt) / s.p1)
        s.z2stage = min(0.25, s.z2stage)
        if s.sumdtt < s.p1:
            return
        s.stgdoy[s.istage] = s.yrdoy
        s.istage = 2
        s.sind = 0.0
    elif s.istage == 2:
        s.gddae = f(s.gddae + s.dtt)
        s.ndas = s.ndas + 1
        s.xstage = f(1.0 + f(0.5 * s.sind))
        s.pdtt = s.dtt
        if s.iswwat == "N":
            s.dummy = f(s.dummy + 1)
        if s.dummy == 1:
            s.pdtt = f(s.sumdtt - s.p1)
        s.vegfrac = max(s.vegfrac, f(s.sumdtt / f(s.p1 + f(25.0 * f(s.dopt - s.tbase)))))
        if s.twilen > s.p2o:
            s.ratein = f(1.0 / f(s.djti + f(s.p2 * f(s.twilen - s.p2o))))
        else:
            s.ratein = f(1.0 / s.djti)
        s.pdtt = 1.0
        s.sind = f(s.sind + f(s.ratein * s.pdtt))
        s.z2stage = f(0.25 + f(s.sind * f(0.1)))
        s.z2stage = min(f(0.35), s.z2stage)
        if s.sind < 1.0:
            return
        s.stgdoy[s.istage] = s.yrdoy
        s.istage = 3
        s.tlno = f(f(s.sumdtt / f(s.phint * 0.5)) + 5.0)
        s.p3 = f(f(f(s.tlno * s.phint) + 20.0) - s.sumdtt)
        s.xnti = s.xn
        s.sumdtt_2 = s.sumdtt
        s.vegfrac = max(s.vegfrac, f(s.sumdtt_2 / f(f(s.sumdtt_2 + s.p3) + s.dsgft)))
        s.sumdtt = 0.0
    elif s.istage == 3:
        s.gddae = f(s.gddae + s.dtt)
        s.ndas = s.ndas + 1
        s.xstage = f(1.5 + f(f(3.0 * s.sumdtt) / s.p3))
        s.vegfrac = max(s.vegfrac, f(f(s.sumdtt + s.sumdtt_2) / f(s.sumdtt_2 + s.p3)))
        s.z2stage = f(f(0.35) + f(f(f(0.65) * s.sumdtt) / s.p3))
        s.z2stage = min(1.0, s.z2stage)
        if s.sumdtt < s.p3:
            return
        s.stgdoy[s.istage] = s.yrdoy
        s.isdate = s.yrdoy
        s.istage = 4
        s.sumdtt = f(s.sumdtt - s.p3)
        s.vegfrac = 1.0
    elif s.istage == 4:
        s.ndas = s.ndas + 1
        s.xstage = f(4.5 + f(f(5.5 * s.sumdtt) / f(s.p5 * f(0.95))))
        s.seedfrac = f(s.sumdtt / s.p5)
        s.z2stage = f(1.0 + f(s.sumdtt / s.p5))
        s.z2stage = min(2.0, s.z2stage)
        if s.sumdtt < s.dsgft:
            return
        s.stgdoy[s.istage] = s.yrdoy
        s.istage = 5
    elif s.istage == 5:
        s.gddae = f(s.gddae + s.dtt)
        s.ndas = s.ndas + 1
        s.xstage = f(4.5 + f(f(5.5 * s.sumdtt) / s.p5))
        s.seedfrac = f(s.sumdtt / s.p5)
        s.z2stage = f(1.0 + f(s.sumdtt / s.p5))
        s.z2stage = min(2.0, s.z2stage)
        if s.sumdtt < f(s.p5 * f(0.95)):
            return
        s.stgdoy[s.istage] = s.yrdoy
        s.istage = 6
    elif s.istage == 6:
        s.gddae = f(s.gddae + s.dtt)
        s.ndas = s.ndas + 1
        s.xstage = f(4.5 + f(f(5.5 * s.sumdtt) / s.p5))
        if s.dtt < 2.0:
            s.sumdtt = s.p5
        s.seedfrac = f(f(s.sumdtt - s.dsgft) / f(s.p5 - s.dsgft))
        s.seedfrac = f(s.sumdtt / s.p5)
        s.z2stage = f(1.0 + f(s.sumdtt / s.p5))
        s.z2stage = min(2.0, s.z2stage)
        if s.sumdtt < s.p5:
            return
        s.stgdoy[s.istage] = s.yrdoy
        s.mdate = s.yrdoy
        s.cropstatus = 1
        s.istage = 10
        s.cumdtt = 0.0
        s.dtt = 0.0
        if s.pltpop != 0.0 and s.gpp <= 0.0:
            s.gpp = 1.0
        s.seedfrac = 1.0
