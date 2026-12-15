"""Nitrogen gases of the soil: denitrification and the emission of N2O, N2 and NO.

Denitrification is computed with the CERES method (option ``MEGHG = 0``, the default) or with
DayCent's (``MEGHG = 1``, `cropsimpy.soil.denit_daycent`). The gases produced in each layer by
nitrification and denitrification diffuse to the surface at a rate that depends on the water
content of the soil (functions taken from DayCent).

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/GHG/Denit_Ceres.for`` (``Denit_Ceres``), ``Soil/GHG/GHG_mod.for``
(``N2O_type``, ``N2Oemit`` and the daily values that ``OpN2O`` writes to ``N2O.OUT``),
``Soil/GHG/diffusiv.for`` (``DayCent_diffusivity``) and ``Soil/GHG/nox_pulse.f90``
(``nox_pulse``).
"""

from collections.abc import Sequence
from math import exp

from cropsimpy.core.fortran import NL, single
from cropsimpy.soil.soildyn import SoilProp

S0_1 = single(0.1)


class N2OData:
    """What the routines of the nitrogen gases share (DSSAT-CSM's ``N2O_type``).

    Daily values (``t...d``), values accumulated since the start of the season (``c...``) and
    values by layer, all in kg N/ha.
    """

    def __init__(self) -> None:
        self.tnoxd = 0.0  # Denitrification
        self.cnox = 0.0
        self.denitrif: list[float] = [0.0] * (NL + 1)
        self.tn2odenitd = 0.0  # N2O from denitrification
        self.cn2odenit = 0.0
        self.n2odenit: list[float] = [0.0] * (NL + 1)
        self.tn2onitrifd = 0.0  # N2O from nitrification
        self.cn2onitrif = 0.0
        self.n2onitrif: list[float] = [0.0] * (NL + 1)
        self.tn2d = 0.0  # N2 from denitrification
        self.cn2 = 0.0
        self.n2flux: list[float] = [0.0] * (NL + 1)
        self.n2oflux: list[float] = [0.0] * (NL + 1)  # N2O from both processes
        self.tnofluxd = 0.0  # NO
        self.cnoflux = 0.0
        self.noflux: list[float] = [0.0] * (NL + 1)
        self.tnitrify = 0.0  # Nitrification
        self.cnitrify = 0.0
        self.nitrif: list[float] = [0.0] * (NL + 1)
        self.n2_emitted = 0.0  # Gases that leave the soil
        self.cn2_emitted = 0.0
        self.n2o_emitted = 0.0
        self.cn2o_emitted = 0.0
        self.no_emitted = 0.0
        self.cno_emitted = 0.0
        self.tngsoil = 0.0  # N2, N2O and NO held in the soil
        self.wfps: list[float] = [0.0] * (NL + 1)  # Water-filled pore space, fraction


class NoxPulse:
    """The pulse of NO that follows rain on a dry soil (DayCent's ``nox_pulse``).

    DayCent gives the rain in cm and DSSAT-CSM passes it in mm: the thresholds are applied to
    the rain in mm, as DSSAT-CSM does.
    """

    PPTDAYS = 15
    PLDAYS = 2
    PMDAYS = 6
    PHDAYS = 13

    def __init__(self) -> None:
        self.seasinit()

    def seasinit(self) -> float:
        self.cumppt = [0.0] * self.PPTDAYS
        self.pl = [1.0] * self.PLDAYS
        self.pm = [1.0] * self.PMDAYS
        self.ph = [1.0] * self.PHDAYS
        self.mtplr = [1.0] * self.PHDAYS
        self.npl = 0
        self.npm = 0
        self.nph = 0
        self.nppt = 0
        self.mptr = 0
        self.pflag = 0
        return 1.0

    def rate(self, rain: float, snow: float) -> float:
        """Return today's multiplier of the NO flux (1 or more, 0 under snow)."""
        sumppt = 0.0
        self.cumppt[self.nppt] = rain
        for ii in range(1, self.PPTDAYS):
            indx = (self.nppt + ii) % self.PPTDAYS
            sumppt = sumppt + self.cumppt[indx]

        if snow > 0.0:
            self.mtplr[self.mptr] = 0.0
        elif sumppt <= 1.0 and single(rain) > S0_1:  # REALs: generated rain may be 0.1 exactly
            # A new pulse starts.
            if rain < 0.5:
                for ii in range(self.PLDAYS):
                    indx = (self.npl + ii) % self.PLDAYS
                    self.pl[indx] = 2.8 * exp(-0.805 * (ii + 1))
                self.pflag = 2
            elif 0.5 <= rain <= 1.5:
                for ii in range(self.PMDAYS):
                    indx = (self.npm + ii) % self.PMDAYS
                    self.pm[indx] = 3.67 * exp(-0.384 * (ii + 1))
                self.pflag = 6
            else:
                for ii in range(self.PHDAYS):
                    indx = (self.nph + ii) % self.PHDAYS
                    self.ph[indx] = 4.615 * exp(-0.208 * (ii + 1))
                self.pflag = 13
            self.mtplr[self.mptr] = max(self.pl[self.npl], self.pm[self.npm], self.ph[self.nph])
            self.pflag = self.pflag - 1
        elif self.pflag > 0:
            self.mtplr[self.mptr] = max(self.pl[self.npl], self.pm[self.npm], self.ph[self.nph])
            self.pflag = self.pflag - 1
        else:
            self.mtplr[self.mptr] = 1.0

        nox_puls = self.mtplr[self.mptr]

        self.pl[self.npl] = 1.0
        self.pm[self.npm] = 1.0
        self.ph[self.nph] = 1.0

        # Pointers of the circular arrays
        self.npl = (self.npl + 1) % self.PLDAYS
        self.npm = (self.npm + 1) % self.PMDAYS
        self.nph = (self.nph + 1) % self.PHDAYS
        self.nppt = (self.nppt + 1) % self.PPTDAYS
        self.mptr = (self.mptr + 1) % self.PHDAYS
        return nox_puls


def daycent_diffusivity(sw: Sequence[float], soilprop: SoilProp) -> list[float]:
    """Return the normalized diffusivity of gases in each layer, 0 to 1.

    Method of Millington and Shearer (1971), as in DayCent's ``diffusiv``.
    """
    dul = soilprop.dul
    poros = soilprop.poros
    dd0 = [0.0] * (NL + 1)
    for layer in range(1, soilprop.nlayr + 1):
        # Inter-aggregate porosity
        poroser = poros[layer] - dul[layer]
        pfc = sw[layer] / dul[layer] * 100.0  # Water content as a percentage of DUL
        if pfc >= 100.0:
            vfrac = (sw[layer] - dul[layer]) / poroser
            theta_v = dul[layer] + min(vfrac, 1.0) * (poros[layer] - dul[layer])
        else:
            theta_v = sw[layer]

        theta_p = max(0.0, theta_v - dul[layer])
        theta_a = min(dul[layer], theta_v)

        s_wat = min(1.0, sw[layer] / dul[layer])
        sw_p = min(1.0, theta_p / poroser)

        tp1 = (1.0 - s_wat) ** 2.0
        tp2 = (dul[layer] - theta_a) / (1.0 - poroser)
        tp3 = tp2 ** (0.5 * tp2 + 1.16)
        tp4 = 1.0 - poroser ** (0.5 * poroser + 1.16)
        tp5 = poroser - theta_p
        tp6 = max(0.0, tp5 ** (0.5 * tp5 + 1.16))
        tp7 = (1.0 - sw_p) ** 2.0
        tp8 = max(
            0.0,
            (tp1 * tp3 * tp4 * (tp5 - tp6)) / (1.0e-6 + (tp1 * tp3 * tp4) + tp5 - tp6) * 1.0e7,
        )

        dd0[layer] = max(0.0, tp8 / 1.0e7 + tp7 * tp6)
    return dd0


class DenitCeres:
    """Denitrification, CERES method: one method per phase."""

    def __init__(self) -> None:
        self.dlag: list[float] = [0.0] * (NL + 1)  # Days with water above DUL
        self.ndays_wet: list[int] = [0] * (NL + 1)  # Days with more than 80% of pores filled

    def seasinit(self, n2o: N2OData) -> None:
        n2o.cnox = 0.0
        n2o.cn2odenit = 0.0
        n2o.cn2 = 0.0
        self.ndays_wet = [0] * (NL + 1)
        self.dlag = [0.0] * (NL + 1)

    def rate(
        self,
        soilprop: SoilProp,
        litc: Sequence[float],
        no3: Sequence[float],
        ssomc: Sequence[float],
        sno3: Sequence[float],
        st: Sequence[float],
        sw: Sequence[float],
        dltsno3: list[float],
        n2o: N2OData,
    ) -> None:
        """Compute today's denitrification and take it from the nitrate (``dltsno3``).

        ``litc`` and ``ssomc`` are the carbon of the fresh organic matter and of the humus of
        the layers (kg/ha), ``no3`` and ``sno3`` their nitrate (mg/kg and kg/ha).
        """
        dul = soilprop.dul
        sat = soilprop.sat
        kg2ppm = soilprop.kg2ppm
        wfps = n2o.wfps
        cnox = n2o.cnox
        cn2odenit = n2o.cn2odenit
        cn2 = n2o.cn2

        tnoxd = 0.0
        tn2odenitd = 0.0
        tn2d = 0.0
        denitrif = [0.0] * (NL + 1)
        n2flux = [0.0] * (NL + 1)
        n2odenit = [0.0] * (NL + 1)

        for layer in range(1, soilprop.nlayr + 1):
            # Denitrification needs nitrate, water above the drained upper limit and a soil
            # warmer than 5 degrees.
            if no3[layer] > 0.01 and sw[layer] > dul[layer] and st[layer] >= 5.0:
                # Water-extractable carbon of the soil, mg/kg
                cw = 24.5 + 0.0031 * (ssomc[layer] + 0.2 * litc[layer]) * kg2ppm[layer]

                # Temperature factor
                tfdenit = 0.1 * exp(0.046 * st[layer])
                tfdenit = max(min(tfdenit, 1.0), 0.0)

                # Water factor
                wfdenit = 1.0 - (sat[layer] - sw[layer]) / (sat[layer] - dul[layer])
                wfdenit = max(min(wfdenit, 1.0), 0.0)

                if wfdenit > 0.0:
                    self.dlag[layer] = self.dlag[layer] + 1
                else:
                    self.dlag[layer] = 0

                # Denitrification starts after four days of wet soil.
                if self.dlag[layer] < 5:
                    wfdenit = 0.0

                # Denitrification rate, kg/ha
                denitrif[layer] = (
                    6.0 * 1.0e-04 * cw * no3[layer] * wfdenit * tfdenit / kg2ppm[layer]
                )
                denitrif[layer] = max(denitrif[layer], 0.0)

                # No more than the nitrate that is left after the other processes.
                xmin = 0.0
                sno3_avail = sno3[layer] + min(dltsno3[layer], 0.0) - xmin
                denitrif[layer] = min(denitrif[layer], sno3_avail)
                denitrif[layer] = max(denitrif[layer], 0.0)

                # Ratio of N2 to N2O: from the nitrate, and from the days of wet soil.
                rn2odenit = no3[layer] / (no3[layer] + 30.0)
                ratio1 = 1.0 / rn2odenit - 1.0

                if wfps[layer] >= 0.80:
                    self.ndays_wet[layer] = min(7, self.ndays_wet[layer] + 1)
                else:
                    self.ndays_wet[layer] = 0

                if self.ndays_wet[layer] > 0:
                    ratio2 = -330.0 + 334 * wfps[layer] + 18.4 * self.ndays_wet[layer]
                    ratio2 = max(ratio2, 0.0)
                else:
                    ratio2 = 0.0

                rn2n2o = max(ratio1, ratio2)
                n2odenit[layer] = denitrif[layer] / (rn2n2o + 1.0)
                n2flux[layer] = denitrif[layer] - n2odenit[layer]

                # The nitrate denitrified goes to the gases.
                dltsno3[layer] = dltsno3[layer] - denitrif[layer]
                cnox = cnox + denitrif[layer]
                tnoxd = tnoxd + denitrif[layer]
                cn2odenit = cn2odenit + n2odenit[layer]
                tn2odenitd = tn2odenitd + n2odenit[layer]
                cn2 = cn2 + n2flux[layer]
                tn2d = tn2d + n2flux[layer]
            else:
                # Too dry, too cold or without nitrate: the lag starts again.
                self.dlag[layer] = 0

        n2o.cn2 = cn2
        n2o.cn2odenit = cn2odenit
        n2o.cnox = cnox
        n2o.tn2d = tn2d
        n2o.tn2odenitd = tn2odenitd
        n2o.tnoxd = tnoxd
        n2o.denitrif = denitrif
        n2o.n2odenit = n2odenit
        n2o.n2flux = n2flux


class N2OEmit:
    """The gases held in the soil and what reaches the atmosphere: one method per phase."""

    def __init__(self) -> None:
        self.n2o_soil: list[float] = [0.0] * (NL + 1)
        self.n2_soil: list[float] = [0.0] * (NL + 1)
        self.no_soil: list[float] = [0.0] * (NL + 1)

    def seasinit(self, n2o: N2OData, carry: bool = False) -> None:
        """Start a season. ``carry``: a run of a sequence after the first, which keeps the
        gases of the soil layers (N2Oemit resets them only in the first run of a sequence)."""
        n2o.n2_emitted = 0.0
        n2o.n2o_emitted = 0.0
        n2o.no_emitted = 0.0
        n2o.cn2_emitted = 0.0
        n2o.cn2o_emitted = 0.0
        n2o.cno_emitted = 0.0
        if carry:
            return
        self.n2o_soil = [0.0] * (NL + 1)
        self.no_soil = [0.0] * (NL + 1)
        self.n2_soil = [0.0] * (NL + 1)
        n2o.tngsoil = 0.0

    def rate(self, nlayr: int, dd0: Sequence[float], n2o: N2OData) -> None:
        """Move today's gases towards the surface. ``dd0`` is the diffusivity of each layer.

        Each layer passes to the one above it the fraction ``dd0`` of the gas it holds, and
        the top layer emits it.
        """
        n2odenit = n2o.n2odenit
        n2onitrif = n2o.n2onitrif
        n2flux = list(n2o.n2flux)
        noflux = list(n2o.noflux)
        n2oflux = list(n2o.n2oflux)

        tngsoil = 0.0
        for layer in range(nlayr, 0, -1):
            ratediffus = dd0[layer]

            # Gases produced today
            n2oflux[layer] = max(0.0, n2onitrif[layer] + n2odenit[layer])
            n2flux[layer] = max(0.0, n2flux[layer])
            noflux[layer] = max(0.0, noflux[layer])

            self.n2o_soil[layer] = self.n2o_soil[layer] + n2oflux[layer]
            self.n2_soil[layer] = self.n2_soil[layer] + n2flux[layer]
            self.no_soil[layer] = self.no_soil[layer] + noflux[layer]

            n2o_diffused = self.n2o_soil[layer] * ratediffus
            n2_diffused = self.n2_soil[layer] * ratediffus
            no_diffused = self.no_soil[layer] * ratediffus

            if layer == 1:
                n2o.n2o_emitted = n2o_diffused
                n2o.n2_emitted = n2_diffused
                n2o.no_emitted = no_diffused
            else:
                self.n2o_soil[layer - 1] = self.n2o_soil[layer - 1] + n2o_diffused
                self.n2_soil[layer - 1] = self.n2_soil[layer - 1] + n2_diffused
                self.no_soil[layer - 1] = self.no_soil[layer - 1] + no_diffused

            self.n2o_soil[layer] = self.n2o_soil[layer] - n2o_diffused
            self.n2_soil[layer] = self.n2_soil[layer] - n2_diffused
            self.no_soil[layer] = self.no_soil[layer] - no_diffused

            tngsoil = tngsoil + self.n2o_soil[layer] + self.n2_soil[layer] + self.no_soil[layer]

        n2o.cn2o_emitted = n2o.cn2o_emitted + n2o.n2o_emitted
        n2o.cn2_emitted = n2o.cn2_emitted + n2o.n2_emitted
        n2o.cno_emitted = n2o.cno_emitted + n2o.no_emitted

        n2o.n2oflux = n2oflux
        n2o.n2flux = n2flux
        n2o.noflux = noflux
        n2o.tngsoil = tngsoil


def n2o_output(nlayr: int, n2o: N2OData) -> dict[str, float]:
    """Return today's values of the variables DSSAT writes to ``N2O.OUT``.

    The values accumulated since the start of the season are in kg N/ha and the daily ones in
    g N/ha.
    """
    record: dict[str, float] = {
        "N2OEC": n2o.cn2o_emitted,
        "N2EC": n2o.cn2_emitted,
        "NOEC": n2o.cno_emitted,
        "NDNC": n2o.cnox,
        "NITC": n2o.cnitrify,
        "N2ODC": n2o.cn2odenit,
        "N2ONC": n2o.cn2onitrif,
        "N2FLC": n2o.cn2,
        "NOFLC": n2o.cnoflux,
        "N2OGED": n2o.n2o_emitted * 1000.0,
        "N2GED": n2o.n2_emitted * 1000.0,
        "NOGED": n2o.no_emitted * 1000.0,
        "NDND": n2o.tnoxd * 1000.0,
        # DSSAT prints this one without decimals. It is given unrounded, like every other
        # value: rounded here, it would differ by a whole unit from DSSAT's whenever the two
        # fall on either side of a half.
        "NITRD": n2o.tnitrify * 1000.0,
        "N2ODD": n2o.tn2odenitd * 1000.0,
        "N2OND": n2o.tn2onitrifd * 1000.0,
        "N2FLD": n2o.tn2d * 1000.0,
        "NOFLD": n2o.tnofluxd * 1000.0,
    }
    n_lyr = min(10, max(4, nlayr))
    for code, values in (
        ("NDN", n2o.denitrif),
        ("NIT", n2o.nitrif),
        ("N2O", n2o.n2oflux),
        ("N2F", n2o.n2flux),
        ("NOF", n2o.noflux),
    ):
        for layer in range(1, n_lyr + 1):
            name = f"{code}{layer}D" if layer < 10 else f"{code}10"
            record[name] = values[layer] * 1000.0
    return record
