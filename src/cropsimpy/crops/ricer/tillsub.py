"""Tillering and allocation between tiller leaves, stems and grains.

Fortran source: Plant/CERES-Rice/RI_Tillsub.for. The potential tiller number,
development stage and leaf allocation coefficient B persist between calls.
"""

from cropsimpy.core.fortran import single as r
from cropsimpy.crops.crgro._power import exp_real, pow_real
from cropsimpy.crops.ricer.state import State


def tillsub(s: State) -> None:
    """Distribute today's tiller assimilate (TCARBO) at the current stage."""
    swtil = 1.0
    if s.flood <= 0.0:
        swtil = r(r(1.5 * exp_real(r(s.turfac - 1.0))) - 0.5)
    swtil = max(swtil, 0.0)
    if s.istage < 3 or (s.istage == 3 and s.sumdtt < 80.0):
        s.itdur = s.itdur + 1
        if s.itdur == 1:
            s.ptilno = 0.0
            s.tstage = 0.0
        yptilno = max(s.ptilno, 0.0)
        tslope = r(r(1.35) * s.g3)
        x = r(s.xn - r(4.0 / s.g3))
        x2 = r(x * x)
        x3 = r(x2 * x)
        potential = r(r(-r(0.1) + r(tslope * x)) - r(r(0.376) * x2))
        s.ptilno = r(r(potential + r(r(0.0458) * x3)) * pow_real(s.g3, 0.5))
        if s.lai > 7.0:
            trsm = exp_real(r(-r(1.1) * r(s.lai - 7.0)))
        else:
            trsm = 1.0
        tilst = exp_real(r(-r(0.4) * s.tstage))
        ecrat = r(r(s.rtr * tilst) * trsm)
        ecrat = min(ecrat, 1.0)
        dptilno = max(r(s.ptilno - yptilno), 0.0)
        dtilno = r(
            r(dptilno * ecrat)
            * min(r(s.agefac * s.agefac), swtil, s.temf, s.tshock, s.pstres2, s.kstres)
        )
        s.tilno = r(s.tilno + dtilno)
        s.tilno = max(s.tilno, 0.0)
    if s.mgrolf > 0.0 and s.mplag > 0.0:
        slw = r(s.mgrolf / s.mplag)
    elif s.tgrolf > 0.0 and s.tplag > 0.0:
        slw = r(s.tgrolf / s.tplag)
    else:
        slw = r(0.0055)
    if s.istage == 1:
        s.tstage = 0.0
        s.tgrolf = r(s.tcarbo * r(0.65))
        s.tgrostm = r(s.tcarbo - s.tgrolf)
        s.tplag = r(s.tgrolf / slw)
        s.tpla = r(s.tpla + s.tplag)
    elif s.istage == 2:
        s.tstage = 0.0
        s.tplag = r(
            r(r(s.tcarbo * r(0.55)) / slw) * min(s.turfac, s.nstres, s.temf, s.pstres1, s.kstres)
        )
        s.tgrolf = r(s.tplag * max(r(0.0055), slw))
        s.tgrostm = r(s.tcarbo - s.tgrolf)
        s.tpla = r(s.tpla + s.tplag)
    elif s.istage == 3:
        s.tstage = 0.0
        fraction = r(s.sumdtt / r(r(s.p3 + s.p4) + s.p5))
        sentil = r(r(s.tilno * r(0.01)) * r(fraction * fraction))
        tils = max(r(s.tilno * r(1.0 - min(s.slfw, s.slft, s.slfn))), sentil)
        s.tilno = max(0.0, r(s.tilno - tils))
        s.till_b = max(
            r(r(r(0.55) - r(r(5e-05) * s.sumdtt)) - r(r(2e-06) * r(s.sumdtt * s.sumdtt))), r(0.35)
        )
        if s.till_b > r(0.15) and s.sumdtt > r(0.75 * s.p3):
            s.till_b = r(0.15)
        slw = max(slw, r(0.0055))
        s.tplag = r(
            r(r(s.till_b * s.tcarbo) / slw) * min(s.turfac, s.nstres, s.temf, s.pstres1, s.kstres)
        )
        s.tgrolf = r(s.tplag * r(0.0055))
        s.tpla = r(s.tpla + s.tplag)
        s.tgrostm = r(s.tcarbo - s.tgrolf)
    elif s.istage == 4:
        fraction = r(r(s.sumdtt + s.p3) / r(r(s.p4 + s.p5) + s.p3))
        sentil = r(
            r(r(s.tilno * r(0.065)) * r(fraction * fraction))
            * r(2.0 - min(s.agefac, s.turfac, s.temf, s.pstres2, s.kstres))
        )
        tils = sentil
        s.tilno = max(0.0, r(s.tilno - tils))
        s.tgrostm = r(r(0.015) * s.dtt)
        s.tgrostm = min(s.tgrostm, s.tcarbo)
        if s.sumdtt < 30.0:
            s.tgrolf = r(s.tcarbo - s.tgrostm)
            s.tgrolf = min(s.tgrolf, r(s.till_b * s.tcarbo))
            s.tgrostm = r(s.tcarbo - s.tgrolf)
            s.tplag = r(
                r(s.tgrolf / r(0.0055)) * min(s.turfac, s.nstres, s.temf, s.pstres1, s.kstres)
            )
            s.tpla = r(s.tpla + s.tplag)
        else:
            s.tgrostm = s.tcarbo
            s.tgrolf = 0.0
            s.tplag = 0.0
    elif s.istage == 5 or (s.istage == 6 and s.sumdtt >= r(s.p5 * r(0.9))):
        s.tgrogrn = r(r(r(r(r(s.tgpp + s.mgpp) - s.tfill) * s.rgfill) * s.dtt) * s.tmpfil)
        # RI_TILLSUB changes its grain mass limit at maturity.
        factor = r(1.15) if s.istage == 5 else r(1.05)
        gno = r(s.grnwt / r(s.g2 * factor))
        if gno > s.gpp:
            s.tgrogrn = 0.0
        s.tgrogrn = min(max(s.tgrogrn, 0.0), s.tcarbo)
        s.tgrostm = r(s.tcarbo - s.tgrogrn)
        if s.tgrogrn < r(0.001):
            s.tgrostm = 0.0
    s.tlfwt = r(s.tlfwt + s.tgrolf)
    s.tstmwt = r(s.tstmwt + s.tgrostm)
