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
from math import sqrt

from cropsimpy.core import precision
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel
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
            self.algact = r32(0.1)
            return

        self.oxlt = r32(0.5 - r32(r32(0.1) * r32(s.oc[1])))
        self.oxlt = r32(max(r32(0.001), r32(self.oxlt)))
        oxfac = r32(1.0 / r32(r32(r32(self.bd1) * r32(self.oxlt)) * r32(0.1)))

        self.oxu = r32(r32(r32(urea[1]) * r32(s.kg2ppm[1])) / r32(oxfac))
        self.oxn3 = r32(r32(r32(sno3[1]) * r32(s.kg2ppm[1])) / r32(oxfac))
        self.oxh4 = r32(r32(r32(snh4[1]) * r32(s.kg2ppm[1])) / r32(oxfac))
        self.oxni = r32(0.05)

        self.totaml = 0.0
        self.dailycalc = True

        self.oxph = s.ph[1]
        self.algact = r32(0.1)

    @soil_kernel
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

        oxfac = r32(1.0 / r32(r32(r32(bd1) * r32(oxlt)) * r32(0.1)))

        tmpurea = r32(r32(urea[1]) + r32(dlturea[1]))
        tmpno3 = r32(r32(sno3[1]) + r32(dltsno3[1]))
        tmpnh4 = r32(r32(snh4[1]) + r32(dltsnh4[1]))

        tmpoxu = r32(r32(r32(self.oxu) + r32(self.dltoxu)) + r32(addoxu))
        tmpoxn3 = r32(r32(r32(self.oxn3) + r32(self.dltoxn3)) + r32(addoxn3))
        tmpoxh4 = r32(r32(r32(self.oxh4) + r32(self.dltoxh4)) + r32(addoxh4))

        oxh4c = r32(r32(tmpoxh4) * r32(oxfac))
        oxn3c = r32(r32(tmpoxn3) * r32(oxfac))

        # If every fertilizer was incorporated, there is no oxidized layer.
        if not uninco:
            return

        tmpoxu = r32(min(r32(tmpoxu), r32(tmpurea)))
        tmpoxh4 = r32(min(r32(tmpoxh4), r32(tmpnh4)))
        tmpoxn3 = r32(min(r32(tmpoxn3), r32(tmpno3)))

        # Activity of the algae (in a saturated soil)
        surad = r32(
            r32(r32(srad) * r32(1.0 - r32(msalb)))
            * precision.exp(r32(r32(-r32(0.85)) * r32(xhlai)))
        )
        oxali = r32(1.0 - precision.exp(r32(r32(-surad) / 10.0)))

        if r32(sw[1]) == r32(sat[1]):
            ali = r32(1.0 - precision.exp(r32(r32(-surad) / 10.0)))
        else:
            ali = 1.0

        if r32(st[1]) < 30.0:
            self.sti = r32(r32(r32(st[1]) - 15.0) * r32(0.1))
        elif r32(st[1]) >= 30.0:
            self.sti = r32(1.0 - r32(r32(r32(st[1]) - 30.0) * r32(0.05)))

        self.sti = r32(min(r32(self.sti), 1.0))
        swi = 1.0
        if r32(sw[1]) < r32(dul[1]):
            swi = r32(r32(r32(sat[1]) - r32(dul[1])) / r32(r32(sat[1]) - r32(sw[1])))

        # Biological and chemical activity of the layer
        elag = r32(min(r32(self.oxni), r32(self.fpi), r32(ali), r32(self.sti), r32(swi)))
        self.algact = r32(r32(r32(elag) * r32(4.0 - r32(self.algact))) * r32(self.algact))
        if r32(xhlai) > 1.5:
            self.algact = r32(min(r32(self.algact), r32(ali)))
        self.algact = r32(min(r32(self.algact), 1.0))
        self.algact = r32(max(r32(self.algact), r32(0.05)))
        algact = self.algact

        # Soil evaporation by hour
        ampes = r32(r32(0.38) * r32(es))
        if r32(algact) >= r32(0.2) or r32(yrdoy) < r32(lfd10):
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
        ak = r32(0.25 + r32(r32(0.075) * r32(oc[1])))
        ak = r32(max(r32(ak), 0.25))
        ak = r32(min(r32(ak), 1.0))

        for i in range(ist, ihr + 1):
            k = r32(7 - r32(i))
            if r32(i) > 6:
                k = r32(r32(i) - 6)
            htmfac = r32(
                r32(
                    r32(r32(0.931) + r32(r32(0.114) * r32(k)))
                    - r32(r32(0.0703) * precision.power(k, 2))
                )
                + r32(r32(0.0053) * precision.power(k, 3))
            )

            # Temperature of the soil surface this hour
            stemp = r32(r32(tmin) + r32(r32(htmfac) * r32(r32(r32(tmax) + 2.0) - r32(tmin))))

            # Soil evaporation this hour
            if r32(i) <= 6 or r32(i) > 9:
                self.hes = r32(
                    r32(
                        r32(ampes)
                        * r32(precision.sin(r32(r32(r32(3.141593) * r32(float(i))) / 12.0)))
                    )
                    + r32(0.08)
                )
            self.hes = r32(max(r32(r32(es) / 24.0), r32(abs(r32(self.hes)))))

            # Indices of biochemical activity
            if r32(i) == 6:
                self.oxni = r32(r32(r32(r32(oxh4c) + r32(oxn3c)) / 10.0) + r32(0.1))
            self.oxni = r32(min(r32(self.oxni), 1.0))

            phshift = r32(0.75 + r32(2.0 * r32(algact)))
            if (0 <= r32(fertype) <= 3 or r32(fertype) == 8 or 11 <= r32(fertype) <= 50) and r32(
                oxh4c
            ) <= r32(oxn3c):
                phshift = r32(0.6)

            # Urea hydrolysis, from the organic carbon of the surface or from the biological
            # activity, whichever is greater.
            tempfu = r32(r32(r32(0.04) * r32(stemp)) - r32(0.2))
            tempfu = r32(min(r32(tempfu), 1.0))
            tempfu = r32(max(r32(tempfu), 0.0))
            xl = r32(r32(dul[1]) - r32(r32(ll[1]) * 0.5))
            xl2 = r32(r32(sw[1]) - r32(r32(ll[1]) * 0.5))
            mf = r32(r32(xl2) / r32(xl))
            mf = r32(max(r32(mf), 0.0))
            swf = r32(r32(mf) + r32(0.2))
            if r32(sw[1]) >= r32(dul[1]):
                swf = 1.0
            swf = r32(min(r32(swf), 1.0))
            swf = r32(max(r32(swf), 0.0))
            ualgct = r32(0.25 * r32(algact))
            oxuhydr = r32(
                r32(r32(max(r32(ak), r32(ualgct))) * r32(min(r32(swf), r32(tempfu)))) * r32(tmpoxu)
            )
            oxuhydr = r32(min(r32(tmpurea), r32(oxuhydr)))

            tmpoxu = r32(r32(tmpoxu) - r32(oxuhydr))
            tmpoxh4 = r32(r32(tmpoxh4) + r32(oxuhydr))
            tmpurea = r32(r32(tmpurea) - r32(oxuhydr))
            tmpnh4 = r32(r32(tmpnh4) + r32(oxuhydr))

            if r32(i) <= 6:
                self.oxph1 = r32(
                    r32(ph[1])
                    + r32(
                        r32(phshift)
                        * r32(precision.sin(r32(r32(r32(3.1412) * r32(float(i))) / 12.0)))
                    )
                )

            # Effect of the hydrolysis of urea on the pH of the layer
            if r32(mf) > 1.5 and r32(self.oxph1) < r32(7.2):
                self.oxph1 = r32(7.2)
            if r32(oxuhydr) > r32(0.001):
                oxuhydc = r32(r32(oxuhydr) * r32(oxfac))
                oxuhydm = r32(r32(r32(oxuhydc) * r32(0.001)) / 14.0)  # Molar concentration
                phoxuhy = r32(min(10.0, r32(-r32(precision.log10(r32(oxuhydm))))))
                self.oxph = r32(
                    r32(self.oxph1) + r32(r32(r32(oxali) * r32(10.0 - r32(phoxuhy))) / 10.0)
                )
            self.oxph = r32(min(r32(self.oxph), 9.0))
            self.oxph = r32(max(r32(self.oxph), r32(ph[1])))
            oxph = self.oxph

            # Ammonia of the layer
            tk = r32(r32(stemp) + r32(273.15))
            oxh4c = r32(r32(tmpoxh4) * r32(oxfac))
            if r32(i) <= 6 or r32(self.oxh3c) >= r32(oxh4c):
                self.oxh3c = r32(
                    r32(oxh4c)
                    / r32(
                        1.0
                        + precision.power(
                            10.0, r32(r32(r32(0.09018) + r32(r32(2729.92) / r32(tk))) - r32(oxph))
                        )
                    )
                )

            if r32(self.oxh3c) <= r32(1e-05) and r32(self.oxh3c) > 0.0:
                self.oxh3c = 0.0
            oxh3 = r32(r32(self.oxh3c) / r32(oxfac))
            if r32(oxh3) > r32(r32(tmpoxh4) - r32(oxmin4)):
                oxh3 = r32(r32(tmpoxh4) - r32(oxmin4))
                self.oxh3c = r32(r32(oxh3) * r32(oxfac))

            wind = r32(r32(7.15) * r32(self.hes))
            aloghk = r32(
                r32(
                    r32(r32(158.559) - r32(r32(8621.06) / r32(tk)))
                    - r32(r32(25.6767) * r32(precision.log(r32(tk))))
                )
                + r32(r32(0.035388) * r32(tk))
            )
            hk = precision.exp(aloghk)
            oxh3m = r32(r32(r32(self.oxh3c) * r32(0.001)) / 14.0)
            oxh3p = r32(r32(10.0 * r32(oxh3m)) / r32(hk))
            amlos1 = 0.0
            if r32(oxh3p) > 0.0:
                amlos1 = r32(
                    r32(r32(r32(0.0012) * r32(oxh3p)) + r32(r32(0.0014) * r32(wind)))
                    + r32(r32(r32(0.00086) * precision.power(oxh3p, 2)) * r32(wind))
                )
            if r32(nswitch) == 8:
                amlos1 = 0.0
            if r32(oxh3p) <= 0.0:
                amlos1 = 0.0
            amlos1 = r32(min(r32(amlos1), r32(r32(tmpoxh4) - r32(oxmin4))))
            self.totaml = r32(r32(self.totaml) + r32(amlos1))
            tmpoxh4 = r32(r32(tmpoxh4) - r32(amlos1))
            oxh4c = r32(r32(tmpoxh4) * r32(oxfac))
            tmpnh4 = r32(r32(tmpnh4) - r32(amlos1))

            # Nitrification
            tfactor = precision.exp(r32(r32(r32(-6572) / r32(tk)) + r32(21.4)))

            wfp = r32(r32(sw[1]) / r32(sat[1]))
            if r32(sw[1]) > r32(dul[1]):
                wf2 = r32(r32(r32(-2.5) * r32(wfp)) + r32(2.55))
            elif r32(wfp) > r32(0.4):
                wf2 = 1.0
            else:
                wf2 = r32(r32(r32(3.15) * r32(wfp)) - r32(0.1))
            wf2 = r32(max(r32(wf2), 0.0))
            wf2 = r32(min(1.0, r32(wf2)))
            phfact = r32(r32(r32(0.3) * r32(oxph)) - r32(1.8))
            phfact = r32(min(r32(phfact), 1.0))
            phfact = r32(max(r32(phfact), 0.0))
            rntrfi = r32(r32(r32(r32(tfactor) * r32(wf2)) * r32(phfact)) / 13.0)
            rntrfi = r32(min(r32(rntrfi), r32(0.9)))
            hoxrnt = r32(r32(r32(r32(rntrfi) * r32(tmpoxh4)) * r32(oxlt)) / r32(dlayr[1]))
            tmpoxh4 = r32(max(r32(tmpoxh4), r32(oxmin4)))
            if r32(r32(tmpoxh4) - r32(hoxrnt)) <= r32(oxmin4):
                hoxrnt = r32(r32(tmpoxh4) - r32(oxmin4))
            if r32(-r32(1e-05)) < r32(hoxrnt) < r32(1e-05):
                hoxrnt = 0.0

            hoxrnt = r32(min(r32(hoxrnt), r32(tmpoxh4)))
            tmpnh4 = r32(r32(tmpnh4) - r32(hoxrnt))
            tmpno3 = r32(r32(tmpno3) + r32(hoxrnt))
            tmpoxh4 = r32(r32(tmpoxh4) - r32(hoxrnt))
            tmpoxn3 = r32(r32(tmpoxn3) + r32(hoxrnt))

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
        dlturea[1] = r32(r32(max(0.0, r32(tmpurea))) - r32(urea[1]))
        dltsno3[1] = r32(r32(max(0.0, r32(tmpno3))) - r32(sno3[1]))
        dltsnh4[1] = r32(r32(max(0.0, r32(tmpnh4))) - r32(snh4[1]))

        self.dltoxu = r32(r32(max(0.0, r32(tmpoxu))) - r32(self.oxu))
        self.dltoxh4 = r32(r32(max(0.0, r32(tmpoxh4))) - r32(self.oxh4))
        self.dltoxn3 = r32(r32(max(0.0, r32(tmpoxn3))) - r32(self.oxn3))

    @soil_kernel
    def integr(self) -> None:
        self.oxu = r32(r32(self.oxu) + r32(self.dltoxu))
        self.oxh4 = r32(r32(self.oxh4) + r32(self.dltoxh4))
        self.oxn3 = r32(r32(self.oxn3) + r32(self.dltoxn3))

        self.dltoxu = 0.0
        self.dltoxh4 = 0.0
        self.dltoxn3 = 0.0


@soil_kernel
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
    fac1 = r32(1.0 / r32(r32(r32(bd1) * r32(0.1)) * r32(dlayr1)))
    oxfac = r32(1.0 / r32(r32(r32(bd1) * r32(oxlt)) * r32(0.1)))
    oxc = r32(r32(oxspec) * r32(oxfac))
    sppm = r32(r32(sspec) * r32(fac1))

    # Without flood water the top layer is what lies under the oxidized layer.
    if r32(flood) <= r32(1e-06):
        dlayr1 = r32(r32(dlayr[1]) - r32(oxlt))
        fac1 = r32(1.0 / r32(r32(r32(bd1) * r32(0.1)) * r32(dlayr1)))
        if r32(sppm) > r32(oxc):
            oxc = sppm
            oxspec = r32(r32(oxc) / r32(oxfac))

    if r32(isi) == r32(UREA):
        smin = 0.0
        oxmin = 0.0
        fis = r32(0.9)
        aqdc = r32(1.8)
    elif r32(isi) == r32(NITRATE):
        smin = 0.0
        oxmin = oxmin3
        fis = r32(0.9)
        aqdc = r32(1.8)
    else:
        smin = 0.0
        oxmin = oxmin4
        fis = 1.0
        aqdc = r32(0.8)

    # Volumes of water in a hectare, litres
    volsw = r32(r32(r32(dlayr1) * r32(sw1)) * 100000.0)
    volox = r32(r32(r32(oxlt) * r32(sw1)) * 100000.0)

    oxdiff = 0.0
    oxsc = 0.0
    oxspp = 0.0
    volfld = 0.0
    floodc = 0.0
    yssspec = ysmin = yoxspec = 0.0
    if r32(flood) > r32(1e-06):
        # Flooded
        volfld = r32(10000.0 * r32(flood))
        # FLOODC (mg/l) = amount (kg/ha) / VOLFLD (l) * 1.E6
        floodc = r32(r32(r32(fspec) / r32(flood)) * 100.0)
        delx = r32(r32(dlayr1) * 0.5)
        if r32(yrdoy) == r32(yrdry) and r32(oxc) > r32(sppm):
            yssspec = sspec
            ysmin = smin
            yoxspec = oxspec
            sspec = oxspec
            oxc = r32(r32(oxspec) * r32(oxfac))
            sppm = oxc
            smin = oxmin
            volsw = volox
            delx = r32(r32(oxlt) * 0.5)
            oxdiff = 1.0
    else:
        # Not flooded: the concentrations of the oxidized layer
        if r32(oxspec) < r32(1e-10):
            oxspec = 0.0
        if r32(r32(sspec) - r32(oxspec)) < r32(smin):
            oxspec = r32(r32(sspec) - r32(smin))
            sspec = smin
            oxspec = r32(max(r32(oxspec), r32(oxmin)))
        else:
            sspec = r32(r32(sspec) - r32(oxspec))
        oxc = r32(r32(oxspec) * r32(oxfac))
        sppm = r32(r32(sspec) * r32(fac1))
        oxspp = r32(r32(r32(oxspec) - r32(oxmin)) * r32(fis))
        if r32(volox) > 0.0:
            oxsc = r32(r32(r32(oxspp) / r32(volox)) * 1000000.0)
        else:
            oxsc = 0.0
        if r32(oxspec) < r32(1e-06):
            oxspp = 0.0

    bps = 1.0
    soilc = 0.0
    if r32(isi) == r32(AMMONIUM):
        oxminc = 0.0
        soilc, bps = amtherm(sppm, bd1, surcec, 1, bps, oxminc)
        if r32(flood) <= r32(1e-06):
            oxsc, bpoxl = amtherm(oxc, bd1, surcec, 2, 0.0, oxminc)
            bps = r32(min(r32(bpoxl), r32(bps)))

    # Concentration (mg/l) = amount (kg/ha) / volume (l) * 1.E6
    sspp = r32(r32(r32(sspec) - r32(smin)) * r32(fis))
    if r32(sspp) < r32(1e-06):
        sspp = 0.0

    if r32(isi) == r32(AMMONIUM):
        if r32(flood) <= r32(1e-06):
            oxspp = r32(r32(r32(oxsc) * r32(volox)) * r32(1e-06))
        sspp = r32(r32(r32(soilc) * r32(volsw)) * r32(1e-06))
        if r32(sspp) < r32(1e-06):
            sspp = 0.0
    elif r32(volsw) > 0.0:
        soilc = r32(r32(r32(sspp) / r32(volsw)) * 1000000.0)
    else:
        soilc = 0.0

    soilc = r32(max(r32(soilc), 0.0))

    # If POTFLUX is positive the flow is from the soil to the flood water.
    jump = False
    if r32(flood) > r32(1e-06):
        equilc = r32(r32(r32(r32(fspec) + r32(sspp)) / r32(r32(volfld) + r32(volsw))) * 1000000.0)
        potflux = r32(r32(r32(r32(equilc) * r32(volfld)) * r32(1e-06)) - r32(fspec))
        if r32(potflux) >= r32(1e-10):
            potflux = 0.0
        else:
            exdfac = r32(2.25 * r32(potflux))
            exdfac = r32(max(r32(exdfac), r32(-40.0)))
            dfac = r32(
                1 - precision.exp(r32(r32(-r32(r32(0.025) + precision.exp(exdfac))) * r32(surcec)))
            )
            diffn = r32(r32(r32(potflux) / r32(float(ihday))) * r32(dfac))
            if r32(r32(fspec) + r32(diffn)) < r32(1e-10):
                diffn = -fspec
            if r32(oxdiff) == 1.0:
                sspec = yssspec
                smin = ysmin
                oxdiff = 0.0
            jump = True

    if not jump:
        # The diffusion distance is half the thickness of the top layer; once in the flood
        # water there is no resistance to diffusion.
        if r32(flood) > r32(1e-06):
            delc = r32(r32(soilc) - r32(floodc))
        else:
            delx = r32(r32(r32(dlayr1) * 0.5) - r32(r32(oxlt) * 0.5))
            delc = r32(r32(soilc) - r32(oxsc))

        # Effective diffusion coefficient; AQDC is in 1.E-5 cm2/s.
        de = r32(r32(r32(r32(r32(aqdc) * r32(1e-05)) * r32(sqrt(r32(sw1)))) * r32(sw1)) / r32(bps))
        if r32(abs(r32(delc))) > r32(1e-10) and r32(abs(r32(de))) > r32(1e-10):
            diffn = r32(
                r32(r32(r32(r32(r32(delc) / r32(delx)) * r32(de)) * 360.0) * 24.0)
                / r32(float(ihday))
            )
        else:
            diffn = 0.0

        if r32(diffn) < r32(1e-10):
            # From the oxidized layer to the soil
            if r32(r32(r32(diffn) + r32(oxspec)) - r32(oxmin)) < r32(1e-06):
                diffn = r32(r32(oxmin) - r32(oxspec))
        elif r32(diffn) > r32(r32(sspec) - r32(smin)):
            # From the soil to the flood water or to the oxidized layer
            diffn = r32(r32(sspec) - r32(smin))

    # Keep the mass balance: from the flood water to the soil when the diffusion is negative.
    sspec = r32(r32(sspec) - r32(diffn))
    if r32(r32(smin) - r32(sspec)) > r32(1e-10):
        sspec = smin

    if r32(flood) > r32(1e-06):
        fspec = r32(r32(fspec) + r32(diffn))
        if r32(oxdiff) == 1.0:
            # From the flood water to the oxidized layer
            oxspec = sspec
            sspec = r32(r32(r32(yssspec) - r32(yoxspec)) + r32(oxspec))
    else:
        oxspec = r32(r32(oxspec) + r32(diffn))
        if r32(r32(oxmin) - r32(oxspec)) > r32(1e-10):
            oxspec = oxmin
        sspec = r32(r32(sspec) + r32(oxspec))
    return fspec, oxspec, sspec


@soil_kernel
def amtherm(
    sppm: float, pbd: float, surcec: float, kflag: int, bpox: float, sminc: float
) -> tuple[float, float]:
    """Adsorption and desorption isotherm of ammonium.

    ``sppm`` is the ammonium of the soil (mg/kg), ``pbd`` its bulk density and ``surcec`` its
    cation exchange capacity. Returns the concentration in the soil solution (mg/l) and the
    buffering power; ``bpox`` is the buffering power that is returned when the routine does not
    compute one (``kflag`` 1 with no ammonium).
    """
    effc = r32(min(4.0, r32(r32(0.225) * precision.power(surcec, r32(0.65)))))
    b = r32(r32(4.1) - r32(effc))
    b = r32(max(r32(b), r32(0.001)))
    # mg/l to mol*10^6 per cm3 of soil
    c = r32(r32(r32(r32(sppm) - r32(sminc)) / 14.0) * r32(pbd))
    if r32(-r32(0.1)) < r32(c) < r32(1e-06):
        c = 0.0
    if r32(1e-06) < r32(c) < r32(1e-05):
        c = 0.0
    if r32(abs(r32(c))) < r32(1e-06):
        soilc = 0.0
        if r32(kflag) == 2:
            bpox = r32(
                r32(30.0 * r32(1.0 - precision.exp(r32(r32(-r32(0.065)) * r32(surcec))))) + 1.0
            )
        return soilc, bpox
    a = r32(1.83)
    alnsol = r32(r32(r32(b) * r32(precision.log(r32(c)))) - r32(a))
    soln = precision.exp(alnsol)
    # SOLN (mol*10^6/ml) * 14000 (mg/mol) / 10^6 * 1000 (ml/l)
    soilc = r32(r32(soln) * 14.0)
    soilc = r32(min(r32(soilc), r32(r32(sppm) - r32(sminc))))
    bp = r32(r32(c) / r32(soln))
    bp = r32(max(r32(bp), 1.0))
    return soilc, bp
