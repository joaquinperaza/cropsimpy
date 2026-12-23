"""Development of CERES-Sorghum, from sowing to physiological maturity.

Fortran sources: Plant/CERES-Sorghum/SG_PHENOL.for and SG_CERES.for.
The crop driver supplies the leaf number, soil water and growth variables
before each call. SG_PHASEI initializes each new stage.
"""

from cropsimpy.core import overview
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.crops.sgcer.phasei import flowering_time, phasei
from cropsimpy.crops.sgcer.state import State
from cropsimpy.crops.utils import layer_water
from cropsimpy.weather._real import sinf


def phenol_seasinit(s: State) -> None:
    """Set up a season, preserving the saved ISTAGE and CUMDTT of SG_PHENOL."""
    s.swfac = s.turfac = s.nstres = s.agefac = 1.0
    s.mdate = s.isdate = s.cropstatus = -99
    s.kep = f(f(s.kcan / f(1.0 - f(0.07))) * f(1.0 - 0.25))
    s.seedfrac = s.vegfrac = s.sumdtt_2 = s.sumdtt_3 = 0.0
    # This also clears stage 14 (start of simulation) set by SG_CERES.
    s.stgdoy = [-99] * 21


def thermal_time(s: State) -> None:
    """Compute crown temperature and daily thermal time for the sorghum CTYPE of 1."""
    tmax = s.tmax
    tmin = s.tmin
    tbase = s.tbase

    # Crown temperature under a snow pack
    tempcn = tmin
    tempcx = tmax
    xs = s.snow
    xs = min(xs, 15.0)
    if tmin < 0.0:
        tempcn = f(2.0 + f(tmin * f(f(0.4) + f(f(0.0018) * f(f(xs - 15.0) ** 2)))))
    if tmax < 0.0:
        tempcx = f(2.0 + f(tmax * f(f(0.4) + f(f(0.0018) * f(f(xs - 15.0) ** 2)))))

    s.tempcr = f(f(tempcx + tempcn) / 2.0)

    # Thermal time. The optimum temperature for development is TOPT during vegetative growth
    # and ROPT after anthesis.
    dopt = s.topt
    if s.istage > 3 and s.istage <= 6:
        dopt = s.ropt

    if tmax < tbase:
        s.dtt = 0.0
    elif tmin > dopt:
        s.dtt = f(dopt - tbase)
    elif s.leafno <= 10:
        # Before ten leaves the growing point is below the ground: soil temperature counts.
        if xs > 0.0:
            # Snow on the ground
            s.dtt = f(f(f(tempcn + tempcx) / 2.0) - tbase)
        else:
            acoef = f(f(f(0.01061) * s.srad) + f(0.5902))
            tdsoil = f(f(acoef * tmax) + f(f(1.0 - acoef) * tmin))
            tnsoil = f(f(f(0.36354) * tmax) + f(f(0.63646) * tmin))
            if tdsoil < tbase:
                s.dtt = 0.0
            else:
                tnsoil = max(tnsoil, tbase)
                tdsoil = min(tdsoil, dopt)
                tmsoil = f(f(tdsoil * f(s.dayl / 24.0)) + f(tnsoil * f(f(24.0 - s.dayl) / 24.0)))
                if tmsoil < tbase:
                    s.dtt = f(f(f(tbase + tdsoil) / 2.0) - tbase)
                else:
                    s.dtt = f(f(f(tnsoil + tdsoil) / 2.0) - tbase)
                s.dtt = min(s.dtt, f(dopt - tbase))
    elif tmin < tbase or tmax > dopt:
        # Tmax or Tmin out of range: hourly temperatures
        s.dtt = 0.0
        for i in range(1, 25):
            th = f(
                f(f(tmax + tmin) / 2.0)
                + f(f(f(tmax - tmin) / 2.0) * sinf(f(f(f(3.14) / 12.0) * i)))
            )
            th = max(th, tbase)
            th = min(th, dopt)
            s.dtt = f(s.dtt + f(f(th - tbase) / 24.0))
    else:
        s.dtt = f(f(f(tmax + tmin) / 2.0) - tbase)


def phenol(s: State) -> None:
    """Run SG_PHENOL for one day of INTEGR, including the SG_CERES planting guard."""
    if s.yrdoy == s.yrplt:
        s.istage = 7
    elif s.yrdoy < s.yrplt or s.yrplt == -99 or s.istage == 7:
        return
    s.xanc = f(s.tanc * 100.0)
    s.aptnup = f(f(s.stovn * 10.0) * s.pltpop)
    s.totnup = s.aptnup
    thermal_time(s)
    # Unlike maize, sorghum clamps DTT only later in SG_GROSUB.
    s.sumdtt = f(s.sumdtt + s.dtt)
    s.cumdtt = f(s.cumdtt + s.dtt)
    s.csd1 = f(f(s.csd1 + 1.0) - s.swfac)
    s.csd2 = f(f(s.csd2 + 1.0) - s.turfac)
    s.cnsd1 = f(f(s.cnsd1 + 1.0) - s.nstres)
    s.cnsd2 = f(f(s.cnsd2 + 1.0) - s.agefac)
    s.icsdur += 1

    if s.istage == 7:
        s.stgdoy[7] = s.yrdoy
        phasei(s)
        if s.iswwat != "N":
            s.cumdep = 0.0
            for layer in range(1, s.nlayr + 1):
                s.cumdep = f(s.cumdep + s.dlayr[layer])
                if s.sdepth < s.cumdep:
                    s.l0 = layer
                    break
            else:
                s.l0 = s.nlayr + 1
        return
    if s.istage == 8:
        sw0, ll0 = layer_water(s.sw, s.ll, s.l0, s.nlayr)
        if s.iswwat != "N" and sw0 <= ll0:
            sw1, ll1 = layer_water(s.sw, s.ll, s.l0 + 1, s.nlayr)
            s.swsd = f(f(f(sw0 - ll0) * f(0.65)) + f(f(sw1 - ll1) * f(0.35)))
            if s.swsd < s.swcg:
                return
        s.stgdoy[8] = s.yrdoy
        s.iprint = 0
        phasei(s)
        s.p9 = f(50.0 + f(s.gdde * s.sdepth))
        return
    if s.istage == 9:
        s.rtdep = f(s.rtdep + f(f(0.15) * s.dtt))
        s.idur1 += 1
        if s.sumdtt < s.p9:
            return
        if s.p9 > s.dget:
            s.istage = 6
            s.pltpop = 0.0
            s.gpp = 1.0
            s.grnwt = 0.0
            message = " " * 10 + "Seed ran out of metabolite due to deep planting"
            warning("SGPHEN", [message])
            overview.write(message)
            s.mdate = s.yrdoy
            s.cropstatus = 12
            return
        s.stgdoy[9] = s.yrdoy
        phasei(s)
        return

    if s.istage == 1:
        s.xstage = f(f(2.0 * s.sumdtt) / s.p1)
        s.idur1 += 1
        s.vegfrac = f(s.sumdtt / f(f(f(s.p1 + s.p2r) + s.panth) + s.p4))
        if s.sumdtt < s.p1:
            return
        s.stgdoy[1] = s.yrdoy
    elif s.istage == 2:
        s.xstage = f(2.0 + s.sind)
        s.idur1 += 1
        s.pdtt = s.dtt
        if s.iswwat == "N":
            s.icsdur += 1
        if s.icsdur == 1:
            s.pdtt = f(s.sumdtt - s.p1)
        if s.pbase < f(0.01) or s.psat < f(0.01):
            s.ratein = s.p2
            if s.twilen > s.p2o:
                s.ratein = f(s.p2 + f(s.p2r * f(s.twilen - s.p2o)))
            s.cump2 = f(s.cump2 + s.pdtt)
            s.sind = max(s.sind, f(s.cump2 / s.ratein))
        else:
            if s.twilen > s.psat:
                s.ratein = f(f(s.twilen - s.pbase) / f(s.p1 * f(s.psat - s.pbase)))
            else:
                s.ratein = f(1.0 / s.p1)
            s.sind = f(s.ratein * s.sumdtt)
        s.vegfrac = f(s.sumdtt / f(f(f(s.p1 + s.p2r) + s.panth) + s.p4))
        # The alternate method leaves CUMP2 at zero. A nonpositive RATEIN
        # still advances to stage 3. DSSAT does not test SIND here.
        if s.cump2 < s.ratein:
            return
        s.stgdoy[2] = s.yrdoy
        s.sumdtt_2 = s.sumdtt
        s.vegfrac = max(s.vegfrac, f(s.sumdtt_2 / f(f(s.sumdtt_2 + s.panth) + s.p4)))
    elif s.istage == 3:
        s.idur1 += 1
        s.xstage = f(3.0 + f(f(2.0 * s.sumdtt) / f(s.panth - s.p3)))
        s.vegfrac = max(s.vegfrac, f(f(s.sumdtt_2 + s.sumdtt) / f(f(s.sumdtt_2 + s.panth) + s.p4)))
        if s.sumdtt < f(s.panth - s.p3):
            return
        s.stgdoy[3] = s.yrdoy
        s.maxlai = s.lai
        s.sumdtt_3 = f(s.sumdtt_2 + s.sumdtt)
        s.vegfrac = max(s.vegfrac, f(s.sumdtt_3 / f(f(s.sumdtt_3 + s.p3) + s.p4)))
    elif s.istage == 4:
        s.pflowr = flowering_time(s)
        s.xstage = f(5.0 + f(s.sumdtt / s.pflowr))
        if s.sumdtt <= s.pflowr:
            s.idur1 += 1
        if s.sumdtt >= s.pflowr and s.iprint == 0:
            s.stgdoy[16] = s.yrdoy
            s.cannaa = f(s.stovn * s.pltpop)
            s.canwaa = s.biomas
            s.bioms2 = f(s.biomas / s.pltpop)
            s.isdate = s.yrdoy
            s.iprint = 1
        s.cump4 = f(s.cump4 + s.dtt)
        s.vegfrac = max(s.vegfrac, f(f(s.sumdtt + s.sumdtt_3) / f(f(s.sumdtt_3 + s.pflowr) + s.p4)))
        if s.sumdtt < f(s.pflowr + s.p4):
            return
        s.stgdoy[4] = s.yrdoy
        s.vegfrac = 1.0
        if s.gpp <= 0.0:
            s.gpp = 1.0
    elif s.istage == 5:
        s.cump4 = f(s.cump4 + s.dtt)
        s.xstage = f(6.5 + f(f(2.5 * s.sumdtt) / s.p5))
        s.seedfrac = f(s.sumdtt / s.p5)
        if s.sumdtt < s.p5:
            return
        # SG_PHENOL records no stage 5 date here.
        s.seedfrac = 1.0
    elif s.istage == 6:
        if s.dtt < 2.0 or s.sumdtt < 2.0:
            return
        s.stgdoy[6] = s.yrdoy
        s.iprint = 0
        s.mdate = s.yrdoy
        s.cropstatus = 1
        s.grnwt = f(s.panwt * f(0.8))
        transfer = f(f(f(0.2) * s.panwt) * s.tanc)
        s.grainn = f(s.grainn - transfer)
        s.stovn = f(s.stovn + transfer)
        s.aptnup = f(f(s.stovn * 10.0) * s.pltpop)
        s.yield_ = f(f(s.grnwt * 10.0) * s.pltpop)
        if s.pltpop != 0.0:
            if s.gpp <= 0.0:
                s.gpp = 1.0
            s.skerwt = f(s.grnwt / s.gpp)
            s.gpsm = f(s.gpp * s.pltpop)
            s.stover = f(f(s.biomas * 10.0) - s.yield_)
            s.yieldb = f(s.yield_ / f(62.8))
            s.pgrnwt = f(s.skerwt * 1000.0)
            if s.iswnit == "N":
                s.xgnp = s.gnup = 0.0
            elif s.grnwt > 0.0:
                s.xgnp = f(f(s.grainn / s.grnwt) * 100.0)
                s.gnup = f(f(s.grainn * s.pltpop) * 10.0)
            s.totnup = f(s.gnup + s.aptnup)
            s.si1[6] = s.si2[6] = s.si3[6] = s.si4[6] = 0.0
    if s.iswwat != "N" and s.istage > 0:
        s.si1[s.istage] = f(s.csd1 / s.icsdur)
        s.si2[s.istage] = f(s.csd2 / s.icsdur)
        s.si3[s.istage] = f(s.cnsd1 / s.icsdur)
        s.si4[s.istage] = f(s.cnsd2 / s.icsdur)
    phasei(s)
