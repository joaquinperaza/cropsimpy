"""Phenology of CERES-Maize: thermal time and growth stages.

A line-by-line translation: variable names are the Fortran names in lowercase and arrays keep
their Fortran indices, so the code can be read side by side with the original.

The growth stage ``istage`` is 7 at sowing, 8 until germination, 9 until emergence, then 1
(juvenile), 2 (until tassel initiation), 3 (until the end of leaf growth, silking), 4 (until
the start of effective grain filling), 5 (grain filling) and 6 (until physiological maturity).
After maturity it is 10.

Fortran source: ``Plant/CERES-Maize/MZ_PHENOL.for``.
"""

from cropsimpy.core import overview
from cropsimpy.core.fortran import f_fmt
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.crops.crgro._power import pow_real
from cropsimpy.crops.mzcer.state import NOT_REACHED, State
from cropsimpy.crops.utils import layer_water
from cropsimpy.weather._real import sinf as sin


def phenol_seasinit(s: State) -> None:
    """Reset the phenology when the season starts (the ``SEASINIT`` phase)."""
    s.kep = f(f(s.kcan / f(1.0 - f(0.07))) * f(1.0 - 0.25))

    for i in range(1, 21):
        s.stgdoy[i] = NOT_REACHED
    s.stgdoy[14] = s.yrsim
    # The emergence date of the experiment file is read and then discarded.
    s.yremrg = -99

    s.cumdtt = 0.0
    s.sumdtt = 0.0
    s.dtt = 0.0
    s.gpp = 0.0
    s.istage = 7
    s.xstage = f(0.1)
    s.mdate = -99
    s.dummy_phenol = 0

    s.isdate = 0
    s.swsd = 0.0
    s.ratein = 0.0
    s.psker = 0.0
    s.pdtt = 0.0
    s.p9 = 0.0
    s.p3 = 0.0
    s.ndas = 0
    s.l0 = 0

    s.seedfrac = 0.0
    s.vegfrac = 0.0


def phenol(s: State) -> None:
    """Add today's thermal time and see whether a growth stage ends (the ``INTEGR`` phase)."""
    tmax = s.tmax
    tmin = s.tmin
    tbase = s.tbase
    yrdoy = s.yrdoy

    # Crown temperature under a snow pack
    tempcn = tmin
    tempcx = tmax
    xs = s.snow
    xs = min(xs, 15.0)
    if tmin < 0.0:
        tempcn = f(2.0 + f(tmin * f(f(0.4) + f(f(0.0018) * f(f(xs - 15.0) ** 2)))))
    if tmax < 0.0:
        tempcx = f(2.0 + f(tmax * f(f(0.4) + f(f(0.0018) * f(f(xs - 15.0) ** 2)))))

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
                f(f(tmax + tmin) / 2.0) + f(f(f(tmax - tmin) / 2.0) * sin(f(f(f(3.14) / 12.0) * i)))
            )
            th = max(th, tbase)
            th = min(th, dopt)
            s.dtt = f(s.dtt + f(f(th - tbase) / 24.0))
    else:
        s.dtt = f(f(f(tmax + tmin) / 2.0) - tbase)

    s.dtt = max(s.dtt, 0.0)
    s.sumdtt = f(s.sumdtt + s.dtt)
    s.cumdtt = f(s.cumdtt + s.dtt)

    if s.istage == 7:
        # Sowing
        s.stgdoy[s.istage] = yrdoy
        s.ndas = 0
        s.istage = 8
        s.sumdtt = 0.0
        if s.iswwat == "N":
            return

        # The layer that the seed is in
        s.cumdep = 0.0
        layer = 1
        while layer <= s.nlayr:
            s.cumdep = f(s.cumdep + s.dlayr[layer])
            if s.sdepth < s.cumdep:
                break
            layer += 1
        s.l0 = layer
        return

    if s.istage == 8:
        # Germination
        if s.iswwat != "N":
            sw0, ll0 = layer_water(s.sw, s.ll, s.l0, s.nlayr)
            if sw0 <= ll0:
                sw1, ll1 = layer_water(s.sw, s.ll, s.l0 + 1, s.nlayr)
                s.swsd = f(f(f(sw0 - ll0) * f(0.65)) + f(f(sw1 - ll1) * f(0.35)))
                s.ndas = s.ndas + 1

                if s.ndas >= s.dsgt:
                    # Crop failure because of lack of germination
                    s.istage = 6
                    s.pltpop = 0.00
                    s.gpp = 1.0
                    message = (
                        "Crop failure because of lack of germination within"
                        f"{f_fmt(s.dsgt, 7, 3)} days of sowing."
                    )
                    warning("MZPHEN", [message])
                    # WRITE (NOUTDO,3500) gives no value to the F7.3 of the format, and the
                    # line of OVERVIEW.OUT ends where the number of days would start.
                    overview.write("Crop failure because of lack of germination within")
                    s.mdate = yrdoy
                    s.cropstatus = 12
                    return
                # Germinate when the soil water is above SWCG
                if s.swsd < s.swcg:
                    return
        s.stgdoy[s.istage] = yrdoy
        s.istage = 9
        s.cumdtt = 0.0
        s.sumdtt = 0.0

        s.p9 = f(45.0 + f(s.gdde * s.sdepth))
        return

    if s.istage == 9:
        # Seedling emergence
        s.ndas = s.ndas + 1
        if s.yremrg <= 0:
            if s.sumdtt < s.p9:
                return
        else:
            if yrdoy < s.yremrg:
                return

        if s.p9 > s.dget:
            # No emergence: the seed ran out of metabolite
            s.istage = 6
            s.pltpop = 0.00
            s.gpp = 1.0
            message = " " * 10 + "No emergence. Seed ran out of metabolite."
            warning("MZPHEN", [message])
            overview.write(message)
            s.mdate = yrdoy
            s.cropstatus = 13
            return

        s.stgdoy[s.istage] = yrdoy
        s.istage = 1
        s.sumdtt = f(s.sumdtt - s.p9)
        s.tlno = 30.0
        s.yremrg = s.stgdoy[9]
        return

    if s.istage == 1:
        # Emergence to end of juvenile stage
        s.ndas = s.ndas + 1
        s.xstage = f(s.sumdtt / s.p1)
        s.vegfrac = f(s.sumdtt / f(s.p1 + f(25.0 * f(dopt - tbase))))

        if s.sumdtt < s.p1:
            return

        s.stgdoy[s.istage] = yrdoy
        s.istage = 2
        s.sind = 0.0

    elif s.istage == 2:
        # End of juvenile stage to tassel initiation
        s.ndas = s.ndas + 1
        s.xstage = f(1.0 + f(0.5 * s.sind))

        s.pdtt = s.dtt
        if s.iswwat == "N":
            s.dummy_phenol = s.dummy_phenol + 1
        if s.dummy_phenol == 1:
            s.pdtt = f(s.sumdtt - s.p1)

        s.vegfrac = max(s.vegfrac, f(s.sumdtt / f(s.p1 + f(25.0 * f(dopt - tbase)))))

        # Floral induction, driven by day length and the sensitivity of the cultivar to it
        if s.twilen > s.p2o:
            s.ratein = f(1.0 / f(s.djti + f(s.p2 * f(s.twilen - s.p2o))))
        else:
            s.ratein = f(1.0 / s.djti)
        s.pdtt = 1.0
        s.sind = f(s.sind + f(s.ratein * s.pdtt))
        if s.sind < 1.0:
            return

        s.stgdoy[s.istage] = yrdoy
        s.istage = 3
        s.xnti = f(s.sumdtt / 43.0)
        s.tlno = f(f(s.sumdtt / f(s.phint * 0.5)) + 5.0)
        s.p3 = f(f(f(s.tlno + 0.5) * s.phint) - s.sumdtt)
        s.xnti = s.xn

        s.sumdtt_2 = s.sumdtt
        s.vegfrac = max(s.vegfrac, f(s.sumdtt_2 / f(f(s.sumdtt_2 + s.p3) + s.dsgft)))

        s.sumdtt = 0.0

    elif s.istage == 3:
        # Tassel initiation to end of leaf growth
        s.ndas = s.ndas + 1
        s.xstage = f(1.5 + f(f(3.0 * s.sumdtt) / s.p3))

        s.vegfrac = max(s.vegfrac, f(f(s.sumdtt + s.sumdtt_2) / f(s.sumdtt_2 + s.p3)))

        if s.sumdtt < s.p3:
            return

        s.stgdoy[s.istage] = yrdoy
        s.isdate = yrdoy
        s.istage = 4
        s.sumdtt = f(s.sumdtt - s.p3)
        s.idurp = 0

        s.vegfrac = 1.0

    elif s.istage == 4:
        # End of leaf growth to beginning of effective grain filling
        s.ndas = s.ndas + 1
        s.idurp = s.idurp + 1
        s.xstage = f(4.5 + f(f(5.5 * s.sumdtt) / f(s.p5 * f(0.95))))

        s.seedfrac = f(s.sumdtt / s.p5)

        if s.sumdtt < s.dsgft:
            return

        # Grains per plant, ears per plant and barrenness
        s.psker = f(f(f(f(s.sump * 1000.0) / s.idurp) * f(3.4)) / 5.0)
        s.gpp = f(f(f(s.g2 * s.psker) / 7200.0) + 50.0)
        s.gpp = min(s.gpp, s.g2)
        s.gpp = max(s.gpp, 0.0)
        s.ears = s.pltpop

        s.gpp = max(s.gpp, 51.0)
        if s.gpp < f(s.g2 * f(0.15)):
            s.ears = f(s.pltpop * pow_real(f(s.gpp / f(s.g2 * f(0.15))), f(0.33)))
        elif s.pltpop > 12.0 and s.gpp < f(s.g2 * 0.5):
            # Barrenness from high population
            barfac = f(f(f(0.0085) * f(1.0 - f(s.gpp / s.g2))) * pow_real(s.pltpop, 1.5))
            s.ears = f(s.pltpop * pow_real(f(s.gpp / f(s.g2 * 0.50)), barfac))

        s.ears = max(s.ears, 0.0)
        s.stgdoy[s.istage] = yrdoy
        s.istage = 5

    elif s.istage == 5:
        # Effective grain filling
        s.ndas = s.ndas + 1
        s.xstage = f(4.5 + f(f(5.5 * s.sumdtt) / s.p5))

        s.seedfrac = f(s.sumdtt / s.p5)

        # The end of effective grain filling is assumed to be at 95% of P5.
        if s.sumdtt < f(s.p5 * f(0.95)):
            return
        s.stgdoy[s.istage] = yrdoy
        s.istage = 6

    elif s.istage == 6:
        # End of effective grain filling to physiological maturity
        if s.dtt < 2.0:
            s.sumdtt = s.p5

        s.seedfrac = f(s.sumdtt / s.p5)

        if s.sumdtt < s.p5:
            return
        s.stgdoy[s.istage] = yrdoy
        s.mdate = yrdoy
        s.cropstatus = 1  # The crop matured normally.
        s.istage = 10  # Keeps the growth variables from being set back to initial values.
        s.cumdtt = 0.0
        s.dtt = 0.0
        if s.pltpop != 0.0 and s.gpp <= 0.0:
            s.gpp = 1.0

        s.seedfrac = 1.0
