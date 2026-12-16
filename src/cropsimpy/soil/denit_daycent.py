"""Denitrification, DayCent method (simulation option ``MEGHG = 1``).

The method of Del Grosso et al. (2000), from the DayCent model. The potential denitrification
of a layer, in mg N per kg of soil, is the smaller of a function of its nitrate and one of the
CO2 that the decomposition of the organic matter released in it that day (the labile carbon,
corrected for the diffusion of gases in a wet soil), with a minimum of 0.066 in the layers of
the top 30 cm; the water-filled pore space scales it. The nitrate, the labile carbon, the
water-filled pore space and the number of days with more than 80 % of the pores filled with
water set the ratio of N2 to N2O of what denitrifies. The CO2 of the surface residues counts
in the top layer.

DSSAT's quirks, reproduced:

- The denitrification of a flooded soil, half of its nitrate a day, looks at a flood depth
  that the routine never sets (a local variable, zero): it never applies.
- The routine keeps its results of the last day (``SAVE``), which it gives to the other
  routines when a season starts; they show only if the denitrification is switched off
  (``NSWIT = 6``), when the routine is not called in the rates. The driver carries them from
  one run of a session to the next.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer (the CO2
of the decomposition has the surface at index 0).

Fortran source: ``Soil/GHG/Denit_DayCent.for`` (``Denit_DayCent``).
"""

from collections.abc import Sequence

from cropsimpy.core import precision
from cropsimpy.core.fortran import NL, single
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel
from cropsimpy.soil.ghg import N2OData
from cropsimpy.soil.soildyn import SoilProp

PI = single(3.14159265)  # ``PI`` of ``ModuleDefs.for``, a single-precision number
# The coefficients of the effect of the nitrate on the denitrification (Del Grosso et al.)
A = (0.0, 9.23, 1.556, 76.91, 0.00222)
MIN_NITRATE = 0.1
DENIT_DEPTH = 30.0  # Depth of the layers with a minimum of denitrification, cm


class DenitDayCent:
    """Denitrification, DayCent method: one method per phase."""

    def __init__(self) -> None:
        # Days with more than 80 % of the pores filled with water, at most 7
        self.ndays_wet: list[int] = [0] * (NL + 1)
        self.dd_layer = 1  # Last layer of the top 30 cm
        # What the routine keeps (SAVE), kg N/ha: the totals of the season of N2O and N2, and
        # the results of the last day
        self.cn2odenit = 0.0
        self.cn2 = 0.0
        self.tn2odenitd = 0.0
        self.tn2d = 0.0
        self.denitrif: list[float] = [0.0] * (NL + 1)
        self.n2odenit: list[float] = [0.0] * (NL + 1)
        self.n2flux: list[float] = [0.0] * (NL + 1)

    def keep(self, previous: "DenitDayCent") -> None:
        """Take what the routine kept from the run before in the session (see the module)."""
        self.tn2odenitd = previous.tn2odenitd
        self.tn2d = previous.tn2d
        self.denitrif = list(previous.denitrif)
        self.n2odenit = list(previous.n2odenit)
        self.n2flux = list(previous.n2flux)

    @soil_kernel
    def seasinit(self, soilprop: SoilProp, n2o: N2OData) -> None:
        """Start a season: the totals of the season, the wet days and the layers of the top
        30 cm, whose denitrification has a minimum."""
        self.cn2odenit = 0.0
        self.cn2 = 0.0
        self.ndays_wet = [0] * (NL + 1)

        # The layers of the top 30 cm, as in DayCent's denitrify.c: the layer at 30 cm counts
        # if at least half of it is above that depth.
        nlayr = soilprop.nlayr
        dlayr = soilprop.dlayr
        ds = soilprop.ds
        self.dd_layer = 1
        cumdep = 0.0
        for layer in range(1, nlayr + 1):
            cumdep = r32(cumdep + r32(dlayr[layer]))
            if cumdep < DENIT_DEPTH:
                continue
            elif layer > 1:
                frac_layer = r32((r32(DENIT_DEPTH - r32(ds[layer - 1]))) / r32(dlayr[layer]))
                if frac_layer > 0.5:
                    self.dd_layer = layer
                else:
                    self.dd_layer = layer - 1
                break
            else:
                self.dd_layer = 1
                break
        if DENIT_DEPTH > r32(ds[nlayr]):
            self.dd_layer = nlayr

        # SOILNI has set its cumulative and daily denitrification to zero; the rest is what
        # the routine kept from the last day.
        n2o.cnox = 0.0
        n2o.tnoxd = 0.0
        self._give(n2o)

    @soil_kernel
    def rate(
        self,
        dd0: Sequence[float],
        newco2: Sequence[float],
        no3: Sequence[float],
        sno3: Sequence[float],
        soilprop: SoilProp,
        dltsno3: list[float],
        n2o: N2OData,
    ) -> None:
        """Compute today's denitrification and take it from the nitrate (``dltsno3``).

        ``dd0`` is the diffusivity of the gases in each layer, ``newco2`` the carbon that the
        decomposition released today as CO2 (kg/ha; index 0, the surface residues), ``no3``
        and ``sno3`` the nitrate of the layers (mg/kg and kg/ha).
        """
        kg2ppm = soilprop.kg2ppm
        wfps = n2o.wfps
        ndays_wet = self.ndays_wet
        dd_layer = self.dd_layer
        flood = 0.0  # Never set in the routine (see the module)

        tnoxd = 0.0
        tn2odenitd = 0.0
        tn2d = 0.0
        denitrif = [0.0] * (NL + 1)
        n2flux = [0.0] * (NL + 1)
        n2odenit = [0.0] * (NL + 1)
        cnox = n2o.cnox
        cn2odenit = self.cn2odenit
        cn2 = self.cn2

        for layer in range(1, soilprop.nlayr + 1):
            # The labile carbon, mg/kg: the CO2 released today. The top layer has that of the
            # surface residues too.
            if layer == 1:
                co2ppm = r32((r32(r32(newco2[0]) + r32(newco2[1]))) * r32(kg2ppm[layer]))
            else:
                co2ppm = r32(r32(newco2[layer]) * r32(kg2ppm[layer]))

            # Above a threshold of water-filled pore space the labile carbon is corrected for
            # the diffusion of the gases.
            if r32(dd0[layer]) >= r32(0.15):
                wfps_thres = r32(0.80)
            else:
                wfps_thres = r32((r32(r32(r32(dd0[layer]) * 250.0) + 43.0)) / 100.0)

            if r32(wfps[layer]) <= wfps_thres:
                co2_correct = co2ppm
            else:
                if r32(dd0[layer]) >= r32(0.15):
                    a_coeff = r32(0.004)
                else:
                    a_coeff = r32(r32(-r32(0.1) * r32(dd0[layer])) + r32(0.019))
                co2_correct = r32(
                    co2ppm * (r32(1.0 + r32(a_coeff * (r32(r32(wfps[layer]) - wfps_thres)))))
                )

            # The effects of the nitrate and of the labile carbon (Del Grosso et al., 2000)
            fdno3 = r32(
                r32(A[2])
                + r32(
                    (r32(r32(A[3]) / PI))
                    * precision.atan(r32(r32(PI * r32(A[4])) * (r32(r32(no3[layer]) - r32(A[1])))))
                )
            )
            fdno3 = max(0.0, fdno3)

            fdco2 = r32(r32(r32(0.1) * precision.power(co2_correct, r32(1.3))) - r32(MIN_NITRATE))
            fdco2 = max(0.0, fdco2)

            fno3fco2 = min(fdco2, fdno3)

            # A minimum of potential denitrification in the top 30 cm (DayCent's denitrify.c)
            if layer <= dd_layer:
                fno3fco2 = max(fno3fco2, r32(0.066))

            # The effect of the water-filled pore space, 0 to 1, whose inflection depends on
            # the corrected labile carbon
            m = r32(r32(min(r32(0.113), r32(dd0[layer])) * (-1.25)) + r32(0.145))
            x_inflect = r32(9.0 - r32(m * co2_correct))
            fdwfps = r32(
                r32(0.45)
                + r32(
                    (
                        precision.atan(
                            r32(
                                r32(r32(0.6) * PI) * (r32(r32(10.0 * r32(wfps[layer])) - x_inflect))
                            )
                        )
                    )
                    / PI
                )
            )
            fdwfps = max(0.0, fdwfps)

            denitrifppm = r32(fdwfps * fno3fco2)

            # From mg/kg to kg/ha
            denitrif[layer] = r32(denitrifppm / r32(kg2ppm[layer]))
            denitrif[layer] = max(denitrif[layer], 0.0)

            # No more than the nitrate that is left after the other processes.
            xmin = 0.0
            sno3_avail = r32(r32(r32(sno3[layer]) + min(dltsno3[layer], 0.0)) - xmin)
            denitrif[layer] = min(denitrif[layer], sno3_avail)

            if flood > 0.0 and fdwfps > 0.0:
                denitrif[layer] = r32(sno3_avail * 0.5)

            denitrif[layer] = max(denitrif[layer], 0.0)

            # The ratio of N2 to N2O: from the nitrate and the labile carbon, and from the
            # water-filled pore space
            k1 = max(1.5, r32(r32(38.4) - r32(350.0 * r32(dd0[layer]))))
            if co2ppm > r32(1.0e-3):
                frno3_co2 = max(
                    r32(r32(0.16) * k1),
                    r32(k1 * precision.exp(r32(r32(-r32(0.8) * r32(no3[layer])) / co2_correct))),
                )
            else:
                frno3_co2 = r32(r32(0.16) * k1)

            frwfps = max(r32(0.1), r32(r32(r32(r32(0.015) * r32(wfps[layer])) * 100) - r32(0.32)))
            ratio1 = max(r32(0.1), r32(frno3_co2 * frwfps))

            # The days with more than 80 % of the pores filled with water raise it.
            if r32(wfps[layer]) >= r32(0.80):
                ndays_wet[layer] = min(7, ndays_wet[layer] + 1)
            else:
                ndays_wet[layer] = 0

            if ndays_wet[layer] > 0:
                ratio2 = r32(
                    r32(-330.0 + r32(334 * r32(wfps[layer]))) + r32(r32(18.4) * ndays_wet[layer])
                )
                ratio2 = max(ratio2, 0.0)
            else:
                ratio2 = 0.0

            rn2n2o = max(ratio1, ratio2)
            n2odenit[layer] = r32(denitrif[layer] / (r32(rn2n2o + 1.0)))
            n2flux[layer] = r32(denitrif[layer] - n2odenit[layer])

            # The nitrate denitrified goes to the gases.
            dltsno3[layer] = r32(dltsno3[layer] - denitrif[layer])
            cnox = r32(cnox + denitrif[layer])
            tnoxd = r32(tnoxd + denitrif[layer])
            cn2odenit = r32(cn2odenit + n2odenit[layer])
            tn2odenitd = r32(tn2odenitd + n2odenit[layer])
            cn2 = r32(cn2 + n2flux[layer])
            tn2d = r32(tn2d + n2flux[layer])

        self.cn2odenit = cn2odenit
        self.cn2 = cn2
        self.tn2odenitd = tn2odenitd
        self.tn2d = tn2d
        self.denitrif = denitrif
        self.n2odenit = n2odenit
        self.n2flux = n2flux
        n2o.cnox = cnox
        n2o.tnoxd = tnoxd
        self._give(n2o)

    def _give(self, n2o: N2OData) -> None:
        """Give the results to the other routines (the end of ``Denit_DayCent``)."""
        n2o.cn2 = self.cn2
        n2o.cn2odenit = self.cn2odenit
        n2o.tn2d = self.tn2d
        n2o.tn2odenitd = self.tn2odenitd
        n2o.denitrif = self.denitrif
        n2o.n2odenit = self.n2odenit
        n2o.n2flux = self.n2flux
