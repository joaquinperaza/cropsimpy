"""The oxidized layer at the soil surface: fertilizer that is not incorporated.

Fertilizer left on the surface stays in a thin layer where urea hydrolyses, ammonium nitrifies
and ammonia is lost to the air, hour by hour during the ten days that follow an application
and day by day afterwards. The module is only active once a fertilizer has been applied
without being fully incorporated; until then it does nothing.

Under flood water the layer does not work: the flood chemistry (`cropsimpy.soil.floodn`)
takes its place, and `equil2` moves the N between the flood water, the layer and the soil.

Fortran source: ``Soil/Inorganic_N/OXLAYER.for`` (``OXLAYER``), ``Soil/Inorganic_N/EQUIL2.for``
(``EQUIL2`` and ``AMTHERM``) and the initial values that ``Soil/FloodN/Flood_Chem.for`` gives
to the variables they share.
"""

from collections.abc import Sequence
from math import exp, log, log10, sin, sqrt

from cropsimpy.soil.soildyn import SoilProp

UREA = 1  # Species of N that ``equil2`` moves (``ISI``)
NITRATE = 2
AMMONIUM = 3


class OxLayer:
    """The oxidized layer: one method per phase."""

    def __init__(self) -> None:
        self.oxlt = 0.0  # Thickness of the layer, cm
        self.oxu = 0.0  # Urea, ammonium and nitrate in the layer, kg N/ha
        self.oxh4 = 0.0
        self.oxn3 = 0.0
        self.dltoxu = 0.0  # Their changes today
        self.dltoxh4 = 0.0
        self.dltoxn3 = 0.0
        self.oxmin3 = 0.0  # Nitrate and ammonium that stay in the layer
        self.oxmin4 = 0.0
        self.dailycalc = True  # Daily, not hourly, calculations
        self.bd1 = 0.0  # Bulk density of the layer, g/cm3
        self.fpi = 0.50
        self.oxni = 0.05
        self.oxph = 7.0  # pH of the layer
        self.algact = 0.1  # Activity of the algae, 0-1
        self.totaml = 0.0  # Ammonia lost since the start of the season, kg N/ha
        # Work variables that keep their value from one hour, or one day, to the next.
        self.oxh3c = 0.0
        self.oxph1 = 0.0
        self.hes = 0.0
        self.sti = 0.0

    def seasinit(
        self,
        soilprop: SoilProp,
        snh4: Sequence[float],
        sno3: Sequence[float],
        urea: Sequence[float],
        carry: bool = False,
    ) -> None:
        """Start a season. ``carry``: a run of a sequence after the first, whose oxidized
        layer goes on from the run before (OXLAYER initializes it only in the first)."""
        s = soilprop
        self.bd1 = s.bd[1]  # Set by the flood chemistry routine
        self.fpi = 0.50
        if carry:
            self.algact = 0.1
            return

        self.oxlt = 0.50 - 0.1 * s.oc[1]
        self.oxlt = max(0.001, self.oxlt)
        oxfac = 1.0 / (self.bd1 * self.oxlt * 1.0e-01)

        self.oxu = urea[1] * s.kg2ppm[1] / oxfac
        self.oxn3 = sno3[1] * s.kg2ppm[1] / oxfac
        self.oxh4 = snh4[1] * s.kg2ppm[1] / oxfac
        self.oxni = 0.05

        self.totaml = 0.0
        self.dailycalc = True

        self.oxph = s.ph[1]
        self.algact = 0.1

    def rate(
        self,
        yrdoy: int,
        es: float,
        addoxh4: float,
        addoxn3: float,
        addoxu: float,
        fertype: int,
        uninco: bool,
        lfd10: int,
        nswitch: int,
        snh4: Sequence[float],
        sno3: Sequence[float],
        soilprop: SoilProp,
        srad: float,
        st: Sequence[float],
        sw: Sequence[float],
        tmax: float,
        tmin: float,
        urea: Sequence[float],
        xhlai: float,
        dltsnh4: list[float],
        dltsno3: list[float],
        dlturea: list[float],
    ) -> None:
        """Compute today's changes of the layer and of the N of the top soil layer.

        ``addox...`` is the fertilizer that reaches the layer today, ``fertype`` the code of the
        last fertilizer applied, ``uninco`` whether a fertilizer was left on the surface and
        ``lfd10`` the tenth day after the last application. The changes of the ammonium, the
        nitrate and the urea of the top soil layer are replaced by those that result from the
        processes in the oxidized layer.
        """
        s = soilprop
        dlayr = s.dlayr
        surcec = s.cec[1]
        dul = s.dul
        ll = s.ll
        oc = s.oc
        ph = s.ph
        msalb = s.msalb
        sat = s.sat
        sw1 = sw[1]
        bd1 = self.bd1
        oxlt = self.oxlt
        oxmin3 = self.oxmin3
        oxmin4 = self.oxmin4
        yrdry = -99  # Without flood water EQUIL2 does not look at the day the flood dried up

        oxfac = 1.0 / (bd1 * oxlt * 1.0e-01)

        tmpurea = urea[1] + dlturea[1]
        tmpno3 = sno3[1] + dltsno3[1]
        tmpnh4 = snh4[1] + dltsnh4[1]

        tmpoxu = self.oxu + self.dltoxu + addoxu
        tmpoxn3 = self.oxn3 + self.dltoxn3 + addoxn3
        tmpoxh4 = self.oxh4 + self.dltoxh4 + addoxh4

        oxh4c = tmpoxh4 * oxfac
        oxn3c = tmpoxn3 * oxfac

        # If every fertilizer was incorporated, there is no oxidized layer.
        if not uninco:
            return

        tmpoxu = min(tmpoxu, tmpurea)
        tmpoxh4 = min(tmpoxh4, tmpnh4)
        tmpoxn3 = min(tmpoxn3, tmpno3)

        # Activity of the algae (in a saturated soil)
        surad = srad * (1.0 - msalb) * exp(-0.85 * xhlai)
        oxali = 1.0 - exp(-surad / 10.0)

        if sw[1] == sat[1]:
            ali = 1.0 - exp(-surad / 10.0)
        else:
            ali = 1.0

        if st[1] < 30.0:
            self.sti = (st[1] - 15.0) * 0.1
        elif st[1] >= 30.0:
            self.sti = 1.0 - (st[1] - 30.0) * 0.05

        self.sti = min(self.sti, 1.0)
        swi = 1.0
        if sw[1] < dul[1]:
            swi = (sat[1] - dul[1]) / (sat[1] - sw[1])

        # Biological and chemical activity of the layer
        elag = min(self.oxni, self.fpi, ali, self.sti, swi)
        self.algact = elag * (4.0 - self.algact) * self.algact
        if xhlai > 1.5:
            self.algact = min(self.algact, ali)
        self.algact = min(self.algact, 1.00)
        self.algact = max(self.algact, 0.05)
        algact = self.algact

        # Soil evaporation by hour
        ampes = 0.38 * es
        if algact >= 0.2 or yrdoy < lfd10:
            self.dailycalc = False
        else:
            self.dailycalc = True

        if self.dailycalc:
            ihday = 1
            ist = 6
            ihr = 6
        else:
            ihday = 12
            ist = 1
            ihr = 12

        # Potential hydrolysis
        ak = 0.25 + 0.075 * oc[1]
        ak = max(ak, 0.25)
        ak = min(ak, 1.00)

        for i in range(ist, ihr + 1):
            k = 7 - i
            if i > 6:
                k = i - 6
            htmfac = 0.931 + 0.114 * k - 0.0703 * k**2 + 0.0053 * k**3

            # Temperature of the soil surface this hour
            stemp = tmin + htmfac * (tmax + 2.0 - tmin)

            # Soil evaporation this hour
            if i <= 6 or i > 9:
                self.hes = ampes * sin(3.141593 * float(i) / 12.0) + 0.08
            self.hes = max(es / 24.0, abs(self.hes))

            # Indices of biochemical activity
            if i == 6:
                self.oxni = (oxh4c + oxn3c) / 10.0 + 0.10
            self.oxni = min(self.oxni, 1.0)

            phshift = 0.75 + 2.0 * algact
            if (0 <= fertype <= 3 or fertype == 8 or 11 <= fertype <= 50) and oxh4c <= oxn3c:
                phshift = 0.6

            # Urea hydrolysis, from the organic carbon of the surface or from the biological
            # activity, whichever is greater.
            tempfu = 0.04 * stemp - 0.2
            tempfu = min(tempfu, 1.0)
            tempfu = max(tempfu, 0.0)
            xl = dul[1] - ll[1] * 0.5
            xl2 = sw[1] - ll[1] * 0.5
            mf = xl2 / xl
            mf = max(mf, 0.0)
            swf = mf + 0.20
            if sw[1] >= dul[1]:
                swf = 1.0
            swf = min(swf, 1.0)
            swf = max(swf, 0.0)
            ualgct = 0.25 * algact
            oxuhydr = max(ak, ualgct) * min(swf, tempfu) * tmpoxu
            oxuhydr = min(tmpurea, oxuhydr)

            tmpoxu = tmpoxu - oxuhydr
            tmpoxh4 = tmpoxh4 + oxuhydr
            tmpurea = tmpurea - oxuhydr
            tmpnh4 = tmpnh4 + oxuhydr

            if i <= 6:
                self.oxph1 = ph[1] + phshift * sin(3.1412 * float(i) / 12.0)

            # Effect of the hydrolysis of urea on the pH of the layer
            if mf > 1.5 and self.oxph1 < 7.2:
                self.oxph1 = 7.2
            if oxuhydr > 0.001:
                oxuhydc = oxuhydr * oxfac
                oxuhydm = oxuhydc * 0.001 / 14.0  # Molar concentration
                phoxuhy = min(10.0, -log10(oxuhydm))
                self.oxph = self.oxph1 + oxali * (10.0 - phoxuhy) / 10.0
            self.oxph = min(self.oxph, 9.0)
            self.oxph = max(self.oxph, ph[1])
            oxph = self.oxph

            # Ammonia of the layer
            tk = stemp + 273.15
            oxh4c = tmpoxh4 * oxfac
            if i <= 6 or self.oxh3c >= oxh4c:
                self.oxh3c = oxh4c / (1.0 + 10.0 ** (0.09018 + 2729.92 / tk - oxph))

            if self.oxh3c <= 0.00001 and self.oxh3c > 0.0:
                self.oxh3c = 0.0
            oxh3 = self.oxh3c / oxfac
            if oxh3 > (tmpoxh4 - oxmin4):
                oxh3 = tmpoxh4 - oxmin4
                self.oxh3c = oxh3 * oxfac

            wind = 7.15 * self.hes
            aloghk = 158.559 - 8621.06 / tk - 25.6767 * log(tk) + 0.035388 * tk
            hk = exp(aloghk)
            oxh3m = self.oxh3c * 0.001 / 14.0
            oxh3p = 10.0 * oxh3m / hk
            amlos1 = 0.0
            if oxh3p > 0.0:
                amlos1 = 0.0012 * oxh3p + 0.0014 * wind + 0.00086 * oxh3p**2 * wind
            if nswitch == 8:
                amlos1 = 0.0
            if oxh3p <= 0.0:
                amlos1 = 0.0
            amlos1 = min(amlos1, tmpoxh4 - oxmin4)
            self.totaml = self.totaml + amlos1
            tmpoxh4 = tmpoxh4 - amlos1
            oxh4c = tmpoxh4 * oxfac
            tmpnh4 = tmpnh4 - amlos1

            # Nitrification
            tfactor = exp(-6572 / tk + 21.4)

            wfp = sw[1] / sat[1]
            if sw[1] > dul[1]:
                wf2 = -2.5 * wfp + 2.55
            elif wfp > 0.4:
                wf2 = 1.0
            else:
                wf2 = 3.15 * wfp - 0.1
            wf2 = max(wf2, 0.0)
            wf2 = min(1.0, wf2)
            phfact = 0.3 * oxph - 1.8
            phfact = min(phfact, 1.0)
            phfact = max(phfact, 0.0)
            rntrfi = tfactor * wf2 * phfact / 13.0
            rntrfi = min(rntrfi, 0.90)
            hoxrnt = rntrfi * tmpoxh4 * oxlt / dlayr[1]
            tmpoxh4 = max(tmpoxh4, oxmin4)
            if tmpoxh4 - hoxrnt <= oxmin4:
                hoxrnt = tmpoxh4 - oxmin4
            if -0.00001 < hoxrnt < 0.00001:
                hoxrnt = 0.0

            hoxrnt = min(hoxrnt, tmpoxh4)
            tmpnh4 = tmpnh4 - hoxrnt
            tmpno3 = tmpno3 + hoxrnt
            tmpoxh4 = tmpoxh4 - hoxrnt
            tmpoxn3 = tmpoxn3 + hoxrnt

            # Equilibrium between the layer and the rest of the top soil layer
            _, tmpoxu, tmpurea = equil2(
                bd1, surcec, dlayr, 0.0, ihday, UREA, oxlt, oxmin3, oxmin4, sw1, yrdoy, yrdry,
                0.0, tmpoxu, tmpurea,
            )  # fmt: skip
            _, tmpoxn3, tmpno3 = equil2(
                bd1, surcec, dlayr, 0.0, ihday, NITRATE, oxlt, oxmin3, oxmin4, sw1, yrdoy, yrdry,
                0.0, tmpoxn3, tmpno3,
            )  # fmt: skip
            _, tmpoxh4, tmpnh4 = equil2(
                bd1, surcec, dlayr, 0.0, ihday, AMMONIUM, oxlt, oxmin3, oxmin4, sw1, yrdoy, yrdry,
                0.0, tmpoxh4, tmpnh4,
            )  # fmt: skip

        # Changes of the top soil layer
        dlturea[1] = max(0.0, tmpurea) - urea[1]
        dltsno3[1] = max(0.0, tmpno3) - sno3[1]
        dltsnh4[1] = max(0.0, tmpnh4) - snh4[1]

        self.dltoxu = max(0.0, tmpoxu) - self.oxu
        self.dltoxh4 = max(0.0, tmpoxh4) - self.oxh4
        self.dltoxn3 = max(0.0, tmpoxn3) - self.oxn3

    def integr(self) -> None:
        self.oxu = self.oxu + self.dltoxu
        self.oxh4 = self.oxh4 + self.dltoxh4
        self.oxn3 = self.oxn3 + self.dltoxn3

        self.dltoxu = 0.0
        self.dltoxh4 = 0.0
        self.dltoxn3 = 0.0


def equil2(
    bd1: float,
    surcec: float,
    dlayr: Sequence[float],
    flood: float,
    ihday: int,
    isi: int,
    oxlt: float,
    oxmin3: float,
    oxmin4: float,
    sw1: float,
    yrdoy: int,
    yrdry: int,
    fspec: float,
    oxspec: float,
    sspec: float,
) -> tuple[float, float, float]:
    """Diffusion of a species of N between the flood water, the oxidized layer and the soil.

    ``fspec`` is the amount in the flood water, ``oxspec`` that in the oxidized layer and
    ``sspec`` that in the whole top soil layer, kg N/ha; the three are returned updated.
    ``ihday`` is the number of time steps in the day. Without flood water (``flood``, mm) the
    exchange is between the oxidized layer and the soil under it; with it, between the soil and
    the flood water, but on the day the flood dried up (``yrdry``), when the oxidized layer
    takes the place of the soil if it is richer.
    """
    # VOLFLD, the water of the flood in a hectare, litres (FLOOD in mm)
    dlayr1 = dlayr[1]
    fac1 = 1.0 / (bd1 * 1.0e-01 * dlayr1)
    oxfac = 1.0 / (bd1 * oxlt * 1.0e-01)
    oxc = oxspec * oxfac
    sppm = sspec * fac1

    # Without flood water the top layer is what lies under the oxidized layer.
    if flood <= 1.0e-6:
        dlayr1 = dlayr[1] - oxlt
        fac1 = 1.0 / (bd1 * 1.0e-01 * dlayr1)
        if sppm > oxc:
            oxc = sppm
            oxspec = oxc / oxfac

    if isi == UREA:
        smin = 0.0
        oxmin = 0.0
        fis = 0.9
        aqdc = 1.8
    elif isi == NITRATE:
        smin = 0.0
        oxmin = oxmin3
        fis = 0.9
        aqdc = 1.8
    else:
        smin = 0.0
        oxmin = oxmin4
        fis = 1.0
        aqdc = 0.8

    # Volumes of water in a hectare, litres
    volsw = dlayr1 * sw1 * 1.0e5
    volox = oxlt * sw1 * 1.0e5

    oxdiff = 0.0
    oxsc = 0.0
    oxspp = 0.0
    volfld = 0.0
    floodc = 0.0
    yssspec = ysmin = yoxspec = 0.0
    if flood > 1.0e-6:
        # Flooded
        volfld = 1.0e4 * flood
        # FLOODC (mg/l) = amount (kg/ha) / VOLFLD (l) * 1.E6
        floodc = fspec / flood * 100.0
        delx = dlayr1 * 0.5
        if yrdoy == yrdry and oxc > sppm:
            yssspec = sspec
            ysmin = smin
            yoxspec = oxspec
            sspec = oxspec
            oxc = oxspec * oxfac
            sppm = oxc
            smin = oxmin
            volsw = volox
            delx = oxlt * 0.5
            oxdiff = 1.0
    else:
        # Not flooded: the concentrations of the oxidized layer
        if oxspec < 1.0e-10:
            oxspec = 0.0
        if (sspec - oxspec) < smin:
            oxspec = sspec - smin
            sspec = smin
            oxspec = max(oxspec, oxmin)
        else:
            sspec = sspec - oxspec
        oxc = oxspec * oxfac
        sppm = sspec * fac1
        oxspp = (oxspec - oxmin) * fis
        if volox > 0.0:
            oxsc = oxspp / volox * 1.0e6
        else:
            oxsc = 0.0
        if oxspec < 1.0e-6:
            oxspp = 0.0

    bps = 1.0
    soilc = 0.0
    if isi == AMMONIUM:
        oxminc = 0.0
        soilc, bps = amtherm(sppm, bd1, surcec, 1, bps, oxminc)
        if flood <= 1.0e-6:
            oxsc, bpoxl = amtherm(oxc, bd1, surcec, 2, 0.0, oxminc)
            bps = min(bpoxl, bps)

    # Concentration (mg/l) = amount (kg/ha) / volume (l) * 1.E6
    sspp = (sspec - smin) * fis
    if sspp < 1.0e-6:
        sspp = 0.0

    if isi == AMMONIUM:
        if flood <= 1.0e-6:
            oxspp = oxsc * volox * 1.0e-6
        sspp = soilc * volsw * 1.0e-6
        if sspp < 1.0e-6:
            sspp = 0.0
    elif volsw > 0.0:
        soilc = sspp / volsw * 1.0e6
    else:
        soilc = 0.0

    soilc = max(soilc, 0.0)

    # If POTFLUX is positive the flow is from the soil to the flood water.
    jump = False
    if flood > 1.0e-6:
        equilc = (fspec + sspp) / (volfld + volsw) * 1.0e6
        potflux = (equilc * volfld * 1.0e-6) - fspec
        if potflux >= 1.0e-10:
            potflux = 0.0
        else:
            exdfac = 2.25 * potflux
            exdfac = max(exdfac, -40.0)
            dfac = 1 - exp(-(0.025 + exp(exdfac)) * surcec)
            diffn = (potflux / float(ihday)) * dfac
            if (fspec + diffn) < 1.0e-10:
                diffn = -fspec
            if oxdiff == 1.0:
                sspec = yssspec
                smin = ysmin
                oxdiff = 0.0
            jump = True

    if not jump:
        # The diffusion distance is half the thickness of the top layer; once in the flood
        # water there is no resistance to diffusion.
        if flood > 1.0e-6:
            delc = soilc - floodc
        else:
            delx = dlayr1 * 0.5 - oxlt * 0.5
            delc = soilc - oxsc

        # Effective diffusion coefficient; AQDC is in 1.E-5 cm2/s.
        de = aqdc * 1.0e-5 * sqrt(sw1) * sw1 / bps
        if abs(delc) > 1.0e-10 and abs(de) > 1.0e-10:
            diffn = delc / delx * de * 360.0 * 24.0 / float(ihday)
        else:
            diffn = 0.0

        if diffn < 1.0e-10:
            # From the oxidized layer to the soil
            if (diffn + oxspec - oxmin) < 1.0e-6:
                diffn = oxmin - oxspec
        elif diffn > sspec - smin:
            # From the soil to the flood water or to the oxidized layer
            diffn = sspec - smin

    # Keep the mass balance: from the flood water to the soil when the diffusion is negative.
    sspec = sspec - diffn
    if (smin - sspec) > 1.0e-10:
        sspec = smin

    if flood > 1.0e-6:
        fspec = fspec + diffn
        if oxdiff == 1.0:
            # From the flood water to the oxidized layer
            oxspec = sspec
            sspec = yssspec - yoxspec + oxspec
    else:
        oxspec = oxspec + diffn
        if (oxmin - oxspec) > 1.0e-10:
            oxspec = oxmin
        sspec = sspec + oxspec
    return fspec, oxspec, sspec


def amtherm(
    sppm: float, pbd: float, surcec: float, kflag: int, bpox: float, sminc: float
) -> tuple[float, float]:
    """Adsorption and desorption isotherm of ammonium.

    ``sppm`` is the ammonium of the soil (mg/kg), ``pbd`` its bulk density and ``surcec`` its
    cation exchange capacity. Returns the concentration in the soil solution (mg/l) and the
    buffering power; ``bpox`` is the buffering power that is returned when the routine does not
    compute one (``kflag`` 1 with no ammonium).
    """
    effc = min(4.0, 0.225 * surcec**0.65)
    b = 4.1 - effc
    b = max(b, 0.001)
    # mg/l to mol*10^6 per cm3 of soil
    c = (sppm - sminc) / 14.0 * pbd
    if -0.1 < c < 1.0e-6:
        c = 0.0
    if 1.0e-6 < c < 0.00001:
        c = 0.0
    if abs(c) < 1.0e-6:
        soilc = 0.0
        if kflag == 2:
            bpox = 30.0 * (1.0 - exp(-0.065 * surcec)) + 1.0
        return soilc, bpox
    a = 1.83
    alnsol = b * log(c) - a
    soln = exp(alnsol)
    # SOLN (mol*10^6/ml) * 14000 (mg/mol) / 10^6 * 1000 (ml/l)
    soilc = soln * 14.0
    soilc = min(soilc, sppm - sminc)
    bp = c / soln
    bp = max(bp, 1.0)
    return soilc, bp
