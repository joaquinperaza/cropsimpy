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

from cropsimpy.core import precision
from cropsimpy.core.acceleration import native
from cropsimpy.core.fortran import NL, single
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel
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

    @soil_kernel
    def rate(self, rain: float, snow: float) -> float:
        """Return today's multiplier of the NO flux (1 or more, 0 under snow)."""
        sumppt = 0.0
        self.cumppt[self.nppt] = rain
        for ii in range(1, self.PPTDAYS):
            indx = (self.nppt + ii) % self.PPTDAYS
            sumppt = r32(r32(sumppt) + r32(self.cumppt[indx]))

        if r32(snow) > 0.0:
            self.mtplr[self.mptr] = 0.0
        elif r32(sumppt) <= 1.0 and single(rain) > r32(
            S0_1
        ):  # REALs: generated rain may be 0.1 exactly
            # A new pulse starts.
            if r32(rain) < 0.5:
                for ii in range(self.PLDAYS):
                    indx = (self.npl + ii) % self.PLDAYS
                    self.pl[indx] = r32(
                        r32(2.8) * precision.exp(r32(r32(-r32(0.805)) * r32(r32(ii) + 1)))
                    )
                self.pflag = 2
            elif 0.5 <= r32(rain) <= 1.5:
                for ii in range(self.PMDAYS):
                    indx = (self.npm + ii) % self.PMDAYS
                    self.pm[indx] = r32(
                        r32(3.67) * precision.exp(r32(r32(-r32(0.384)) * r32(r32(ii) + 1)))
                    )
                self.pflag = 6
            else:
                for ii in range(self.PHDAYS):
                    indx = (self.nph + ii) % self.PHDAYS
                    self.ph[indx] = r32(
                        r32(4.615) * precision.exp(r32(r32(-r32(0.208)) * r32(r32(ii) + 1)))
                    )
                self.pflag = 13
            self.mtplr[self.mptr] = r32(
                max(r32(self.pl[self.npl]), r32(self.pm[self.npm]), r32(self.ph[self.nph]))
            )
            self.pflag = r32(r32(self.pflag) - 1)
        elif r32(self.pflag) > 0:
            self.mtplr[self.mptr] = r32(
                max(r32(self.pl[self.npl]), r32(self.pm[self.npm]), r32(self.ph[self.nph]))
            )
            self.pflag = r32(r32(self.pflag) - 1)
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


@soil_kernel
def daycent_diffusivity(sw: Sequence[float], soilprop: SoilProp) -> list[float]:
    """Return the normalized diffusivity of gases in each layer, 0 to 1.

    Method of Millington and Shearer (1971), as in DayCent's ``diffusiv``.
    """
    dul = soilprop.dul
    poros = soilprop.poros
    dd0 = [0.0] * (NL + 1)
    fast = native.diffusivity if native is not None and precision.crop_real() else None
    for layer in range(1, soilprop.nlayr + 1):
        if fast is not None:
            result = fast(sw[layer], dul[layer], poros[layer])
            if result is not None:
                dd0[layer] = result
                continue
        # Inter-aggregate porosity
        poroser = r32(r32(poros[layer]) - r32(dul[layer]))
        pfc = r32(
            r32(r32(sw[layer]) / r32(dul[layer])) * 100.0
        )  # Water content as a percentage of DUL
        if r32(pfc) >= 100.0:
            vfrac = r32(r32(r32(sw[layer]) - r32(dul[layer])) / r32(poroser))
            theta_v = r32(
                r32(dul[layer])
                + r32(r32(min(r32(vfrac), 1.0)) * r32(r32(poros[layer]) - r32(dul[layer])))
            )
        else:
            theta_v = sw[layer]

        theta_p = r32(max(0.0, r32(r32(theta_v) - r32(dul[layer]))))
        theta_a = r32(min(r32(dul[layer]), r32(theta_v)))

        s_wat = r32(min(1.0, r32(r32(sw[layer]) / r32(dul[layer]))))
        sw_p = r32(min(1.0, r32(r32(theta_p) / r32(poroser))))

        tp1 = precision.power(r32(1.0 - r32(s_wat)), 2.0)
        tp2 = r32(r32(r32(dul[layer]) - r32(theta_a)) / r32(1.0 - r32(poroser)))
        tp3 = precision.power(tp2, r32(r32(0.5 * r32(tp2)) + r32(1.16)))
        tp4 = r32(1.0 - precision.power(poroser, r32(r32(0.5 * r32(poroser)) + r32(1.16))))
        tp5 = r32(r32(poroser) - r32(theta_p))
        tp6 = r32(max(0.0, precision.power(tp5, r32(r32(0.5 * r32(tp5)) + r32(1.16)))))
        tp7 = precision.power(r32(1.0 - r32(sw_p)), 2.0)
        tp8 = r32(
            max(
                0.0,
                r32(
                    r32(
                        r32(r32(r32(r32(tp1) * r32(tp3)) * r32(tp4)) * r32(r32(tp5) - r32(tp6)))
                        / r32(
                            r32(
                                r32(r32(1e-06) + r32(r32(r32(tp1) * r32(tp3)) * r32(tp4)))
                                + r32(tp5)
                            )
                            - r32(tp6)
                        )
                    )
                    * 10000000.0
                ),
            )
        )

        dd0[layer] = r32(max(0.0, r32(r32(r32(tp8) / 10000000.0) + r32(r32(tp7) * r32(tp6)))))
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

    @soil_kernel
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
            if (
                r32(no3[layer]) > r32(0.01)
                and r32(sw[layer]) > r32(dul[layer])
                and (r32(st[layer]) >= 5.0)
            ):
                # Water-extractable carbon of the soil, mg/kg
                cw = r32(
                    24.5
                    + r32(
                        r32(r32(0.0031) * r32(r32(ssomc[layer]) + r32(r32(0.2) * r32(litc[layer]))))
                        * r32(kg2ppm[layer])
                    )
                )

                # Temperature factor
                tfdenit = r32(r32(0.1) * precision.exp(r32(r32(0.046) * r32(st[layer]))))
                tfdenit = r32(max(r32(min(r32(tfdenit), 1.0)), 0.0))

                # Water factor
                wfdenit = r32(
                    1.0
                    - r32(
                        r32(r32(sat[layer]) - r32(sw[layer]))
                        / r32(r32(sat[layer]) - r32(dul[layer]))
                    )
                )
                wfdenit = r32(max(r32(min(r32(wfdenit), 1.0)), 0.0))

                if r32(wfdenit) > 0.0:
                    self.dlag[layer] = r32(r32(self.dlag[layer]) + 1)
                else:
                    self.dlag[layer] = 0

                # Denitrification starts after four days of wet soil.
                if r32(self.dlag[layer]) < 5:
                    wfdenit = 0.0

                # Denitrification rate, kg/ha
                denitrif[layer] = r32(
                    r32(
                        r32(
                            r32(r32(r32(6.0 * r32(0.0001)) * r32(cw)) * r32(no3[layer]))
                            * r32(wfdenit)
                        )
                        * r32(tfdenit)
                    )
                    / r32(kg2ppm[layer])
                )
                denitrif[layer] = r32(max(r32(denitrif[layer]), 0.0))

                # No more than the nitrate that is left after the other processes.
                xmin = 0.0
                sno3_avail = r32(
                    r32(r32(sno3[layer]) + r32(min(r32(dltsno3[layer]), 0.0))) - r32(xmin)
                )
                denitrif[layer] = r32(min(r32(denitrif[layer]), r32(sno3_avail)))
                denitrif[layer] = r32(max(r32(denitrif[layer]), 0.0))

                # Ratio of N2 to N2O: from the nitrate, and from the days of wet soil.
                rn2odenit = r32(r32(no3[layer]) / r32(r32(no3[layer]) + 30.0))
                ratio1 = r32(r32(1.0 / r32(rn2odenit)) - 1.0)

                if r32(wfps[layer]) >= r32(0.8):
                    self.ndays_wet[layer] = r32(min(7, r32(r32(self.ndays_wet[layer]) + 1)))
                else:
                    self.ndays_wet[layer] = 0

                if r32(self.ndays_wet[layer]) > 0:
                    ratio2 = r32(
                        r32(r32(-330.0) + r32(334 * r32(wfps[layer])))
                        + r32(r32(18.4) * r32(self.ndays_wet[layer]))
                    )
                    ratio2 = r32(max(r32(ratio2), 0.0))
                else:
                    ratio2 = 0.0

                rn2n2o = r32(max(r32(ratio1), r32(ratio2)))
                n2odenit[layer] = r32(r32(denitrif[layer]) / r32(r32(rn2n2o) + 1.0))
                n2flux[layer] = r32(r32(denitrif[layer]) - r32(n2odenit[layer]))

                # The nitrate denitrified goes to the gases.
                dltsno3[layer] = r32(r32(dltsno3[layer]) - r32(denitrif[layer]))
                cnox = r32(r32(cnox) + r32(denitrif[layer]))
                tnoxd = r32(r32(tnoxd) + r32(denitrif[layer]))
                cn2odenit = r32(r32(cn2odenit) + r32(n2odenit[layer]))
                tn2odenitd = r32(r32(tn2odenitd) + r32(n2odenit[layer]))
                cn2 = r32(r32(cn2) + r32(n2flux[layer]))
                tn2d = r32(r32(tn2d) + r32(n2flux[layer]))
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

    @soil_kernel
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
            n2oflux[layer] = r32(max(0.0, r32(r32(n2onitrif[layer]) + r32(n2odenit[layer]))))
            n2flux[layer] = r32(max(0.0, r32(n2flux[layer])))
            noflux[layer] = r32(max(0.0, r32(noflux[layer])))

            self.n2o_soil[layer] = r32(r32(self.n2o_soil[layer]) + r32(n2oflux[layer]))
            self.n2_soil[layer] = r32(r32(self.n2_soil[layer]) + r32(n2flux[layer]))
            self.no_soil[layer] = r32(r32(self.no_soil[layer]) + r32(noflux[layer]))

            n2o_diffused = r32(r32(self.n2o_soil[layer]) * r32(ratediffus))
            n2_diffused = r32(r32(self.n2_soil[layer]) * r32(ratediffus))
            no_diffused = r32(r32(self.no_soil[layer]) * r32(ratediffus))

            if r32(layer) == 1:
                n2o.n2o_emitted = n2o_diffused
                n2o.n2_emitted = n2_diffused
                n2o.no_emitted = no_diffused
            else:
                self.n2o_soil[r32(r32(layer) - 1)] = r32(
                    r32(self.n2o_soil[layer - 1]) + r32(n2o_diffused)
                )
                self.n2_soil[r32(r32(layer) - 1)] = r32(
                    r32(self.n2_soil[layer - 1]) + r32(n2_diffused)
                )
                self.no_soil[r32(r32(layer) - 1)] = r32(
                    r32(self.no_soil[layer - 1]) + r32(no_diffused)
                )

            self.n2o_soil[layer] = r32(r32(self.n2o_soil[layer]) - r32(n2o_diffused))
            self.n2_soil[layer] = r32(r32(self.n2_soil[layer]) - r32(n2_diffused))
            self.no_soil[layer] = r32(r32(self.no_soil[layer]) - r32(no_diffused))

            tngsoil = r32(
                r32(r32(r32(tngsoil) + r32(self.n2o_soil[layer])) + r32(self.n2_soil[layer]))
                + r32(self.no_soil[layer])
            )

        n2o.cn2o_emitted = r32(r32(n2o.cn2o_emitted) + r32(n2o.n2o_emitted))
        n2o.cn2_emitted = r32(r32(n2o.cn2_emitted) + r32(n2o.n2_emitted))
        n2o.cno_emitted = r32(r32(n2o.cno_emitted) + r32(n2o.no_emitted))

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
