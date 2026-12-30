"""Inorganic phosphorus of the soil (DSSAT-CSM ``SoilPi``).

Each soil layer has three pools of inorganic P: labile, active and stable (kg/ha), and a part
of the labile P is in the soil solution. The volume of each layer is split into the soil in
contact with roots (the root zone, the fraction ``FracRts`` of `cropsimpy.crops.plantp`) and
the rest, and each part has its own pools: the plants take up the soluble P of the root zone
only, and P moves from the rest of the layer to the root zone as the roots reach new soil.

Each day:

- the P taken up by the plant yesterday leaves the labile P, of the root zone first;
- the pools follow the growth of the root zone;
- the P of a fertilizer applied today goes to the labile and the active P, in proportions
  that depend on the soil (``P_FERTINDEX``): to the root zone if it is placed in a band or a
  hill (a band applied before the roots reach the layer starts a root zone there), to both
  zones in proportion to their volume otherwise;
- a tillage operation mixes the pools of the soil outside the root zone;
- the P that the organic matter mineralizes goes to the labile P, and the P it immobilizes is
  taken from it (from the next layer down when a layer lacks it);
- P moves between the labile, active and stable pools at first-order rates (see
  `cropsimpy.soil.soilpi_init`).

The soluble P of each zone is a fraction of its labile P that depends on the type of the
layer, its water content and texture, and flooding; the soluble P of the root zone is what the
plants can take up (``SPi_AVAIL``).

The daily ``SoilPi.OUT`` (``OpSoilPi``) and the balance of the inorganic P,
``SoilPiBal.OUT``, with ``SoilPBalSum.OUT`` (`cropsimpy.soil.pbalance`), are written from
this module's values.

Arrays keep their Fortran indices: index 0 is not used (the surface, for the mineralization
and immobilization of the organic matter) and layer 1 is the top layer.

Fortran source: ``Soil/Inorganic_P/SoilPi.for`` (``SoilPi``, ``P_FERTINDEX``, ``PCHECK``,
``P_ROOTS_INIT``) and ``Soil/Inorganic_P/OpSoilPi.for`` (``OpSoilPi``).
"""

from collections.abc import Sequence
from typing import TYPE_CHECKING

from cropsimpy.core.dates import yr_doy
from cropsimpy.core.fortran import NL, f_fmt, i_fmt
from cropsimpy.core.messages import info, warning
from cropsimpy.core.precision import add as real_sum
from cropsimpy.core.precision import log10, power, soil_kernel
from cropsimpy.core.precision import rounded as r32
from cropsimpy.soil.soilmixing import soilmix
from cropsimpy.soil.soilpi_init import HedleyFractions, soilpi_init

if TYPE_CHECKING:
    from cropsimpy.crops.plantp import RootSoilVol
    from cropsimpy.management.fertilizer import FertData
    from cropsimpy.management.tillage import TillVals
    from cropsimpy.soil.soildyn import SoilProp

# The fraction of the labile P in solution, by type of soil layer
_FRACPSOLN = {"CALCAREOUS       ": 0.05, "HIGHLYWEATHERED  ": 0.015, "ANDISOL          ": 0.008}


def p_fertindex(
    caco3: float,
    clay: float,
    ph: float,
    pilabile: float,
    soillayertype: str,
    totbas: float,
    nbund: int,
    flood: float,
) -> float:
    """The fraction of fertilizer P that goes to the labile pool (``P_FERTINDEX``).

    The fertilizer-P availability index of Jones et al. (1984) and Sharpley et al. (1984,
    1989), by type of soil layer; in a flooded field (or one with bunds) all of it.
    """
    # REAL arguments: SOILPROP holds the decimal numbers of the temporary file
    caco3, clay, ph, totbas = r32(caco3), r32(clay), r32(ph), r32(totbas)
    # Default value
    if pilabile < 1.0:
        # Singh, 1985; Montage & Zapata, 2002 (IAEA)
        index = min(r32(r32(0.60) + power(r32(0.00020), pilabile)), r32(0.90))
    else:
        index = r32(0.60)
    if soillayertype == "CALCAREOUS       ":
        if caco3 > -r32(1.0e-6):
            index = r32(r32(-r32(0.0042) * caco3) + r32(0.72))  # Sharpley et al. (1989), Table 4
    elif soillayertype == "SLIGHTLYWEATHERED":
        if totbas > -r32(1.0e-6) and ph > 0.0:
            # Sharpley et al. (1984), Table 4
            index = min(
                (
                    real_sum(
                        r32(r32(0.0043) * totbas),
                        r32(r32(0.0034) * pilabile),
                        r32(r32(0.11) * ph),
                        -0.5,
                    )
                ),
                r32(0.90),
            )
    elif soillayertype == "HIGHLYWEATHERED  " and clay > r32(1.0e-6):  # Protection from LOG(0)
        index = r32(r32(-r32(0.19) * log10(clay)) + r32(0.70))  # Sharpley et al. (1989), Table 4
    # For a flooded soil P availability is higher
    if nbund > 0 or flood > 0.0:
        index = max(index, 1.0)
    return index


class SoilPi:
    """The inorganic P of the soil: one method per phase.

    ``soilprop`` is the soil (`cropsimpy.soil.soildyn.SoilProp`); ``rootsoilvol`` the root
    zone that the plant and the soil share (`cropsimpy.crops.plantp.RootSoilVol`); ``hedley``
    the Hedley fractionation of the experiment and ``filex`` the name of its file, for
    ``PHOSP = H``. The arrays are kept from one run of a sequence to the next: a run after the
    first goes on from the P that the run before left.
    """

    def __init__(
        self,
        soilprop: "SoilProp",
        iswpho: str,
        rootsoilvol: "RootSoilVol",
        hedley: HedleyFractions | None = None,
        filex: str = "",
    ) -> None:
        self.soilprop = soilprop
        self.iswpho = iswpho
        self.rootsoilvol = rootsoilvol
        self.fracrts = rootsoilvol.fracrts  # The array FracRts of LAND
        self.hedley = hedley
        self.filex = filex

        def layers() -> list[float]:
            return [0.0] * (NL + 1)

        self.fracnorts = layers()
        self.fracrtsy = layers()  # Yesterday's root zone
        self.fracpsoln = layers()  # Fraction of the labile P in solution
        self.k_act2lab = layers()
        self.k_act2sta = layers()
        self.k_lab2act = layers()
        self.k_sta2act = layers()
        self.ppm2kg_rts = layers()
        self.ppm2kg_norts = layers()
        # The pools, kg/ha: of the layer, of its root zone and of the rest
        self.spi_labile = layers()
        self.spi_active = layers()
        self.spi_stable = layers()
        self.spi_soluble = layers()
        self.spi_total = layers()
        self.spi_avail = layers()  # Soluble P of the root zone: what the plants can take up
        self.spilabrts = layers()
        self.spiactrts = layers()
        self.spistarts = layers()
        self.spisolrts = layers()
        self.spilabnorts = layers()
        self.spiactnorts = layers()
        self.spistanorts = layers()
        self.spisolnorts = layers()
        # The concentrations, ppm (the soluble P in mg/l of water)
        self.pilabile = layers()
        self.piactive = layers()
        self.pistable = layers()
        self.pilabrts = layers()
        self.piactrts = layers()
        self.pistarts = layers()
        self.pisolrts = layers()
        self.pilabnorts = layers()
        self.piactnorts = layers()
        self.pistanorts = layers()
        self.pisolnorts = layers()
        # Today's changes, kg/ha
        self.dltspilabrts = layers()
        self.dltspiactrts = layers()
        self.dltspistarts = layers()
        self.dltspilabnorts = layers()
        self.dltspiactnorts = layers()
        self.dltspistanorts = layers()
        self.dltfracrts = layers()
        self.texfac = layers()
        self.watfac = layers()
        self.first = True
        self.perror = 0.0
        self.pfracrts = 0.0  # Kept from one call to the next, as in the Fortran
        self.tminerp = self.timmobp = 0.0  # Mineralization and immobilization today, kg/ha
        self.cminerp = self.cimmobp = 0.0  # Since the start of the season, kg/ha
        # Totals of the profile, kg/ha
        self.spiavlprof = self.spilabprof = self.spiactprof = self.spistaprof = 0.0
        self.spisolprof = self.spitotprof = 0.0
        self.spisolrtsprof = self.spisolnortsprof = 0.0
        self.spilabrtsprof = self.spilabnortsprof = 0.0
        # The movements between the pools over the profile today, kg/ha (not reported)
        self.proflab2act = self.profact2lab = self.profact2sta = self.profsta2act = 0.0

    def seasinit(
        self, sw: Sequence[float], nbund: int, flood: float, carry: bool, failed: bool = False
    ) -> None:
        """Start the season (``SEASINIT``), and integrate as the routine does then.

        ``sw`` is the soil water as the soil module holds it when ``SoilPi`` starts its
        season (that of the last day of the run before in a session, zero at its start);
        ``carry`` a run of a sequence after the first, whose pools go on, and ``failed``
        whether the season has already ended (``YREND == YRDOY``): the pools do not start.
        """
        s = self.soilprop
        nlayr = s.nlayr
        kg2ppm = s.kg2ppm
        for layer in range(NL + 1):
            self.fracnorts[layer] = 1.0
            self.fracrts[layer] = 0.0
            self.fracrtsy[layer] = 0.0
        self.first = True
        for name in ("spiactrts", "spilabrts", "spistarts", "spisolrts", "spi_avail",
                     "piactrts", "pilabrts", "pistarts", "pisolrts",
                     "dltspilabrts", "dltspiactrts", "dltspistarts",
                     "dltspilabnorts", "dltspiactnorts", "dltspistanorts"):  # fmt: skip
            values = getattr(self, name)
            for layer in range(NL + 1):
                values[layer] = 0.0
        self.perror = 0.0
        self.tminerp = 0.0
        self.timmobp = 0.0
        self.cminerp = 0.0
        self.cimmobp = 0.0

        if not carry:
            # Non-sequenced runs
            if self.iswpho == "N":
                for name in ("spi_active", "spi_labile", "spi_stable", "spi_soluble",
                             "spi_avail", "spiactnorts", "spilabnorts", "spistanorts",
                             "spisolnorts"):  # fmt: skip
                    values = getattr(self, name)
                    for layer in range(NL + 1):
                        values[layer] = 0.0
                return
            init = soilpi_init(self.iswpho, s, self.hedley, self.filex)
            self.k_act2lab = init.k_act2lab
            self.k_act2sta = init.k_act2sta
            self.k_lab2act = init.k_lab2act
            self.k_sta2act = init.k_sta2act
            self.piactive = init.piactive
            self.pilabile = init.pilabile
            self.pistable = init.pistable
            if failed:
                return  # An error in the initialization
            for layer in range(1, nlayr + 1):
                self.fracpsoln[layer] = r32(_FRACPSOLN.get(s.soillayertype[layer], 0.02))
                self.spi_active[layer] = r32(self.piactive[layer] / kg2ppm[layer])
                self.spi_stable[layer] = r32(self.pistable[layer] / kg2ppm[layer])
                self.spi_labile[layer] = r32(self.pilabile[layer] / kg2ppm[layer])
                self._factors(layer, sw, nbund, flood)
                self.spi_soluble[layer] = r32(
                    self.spi_labile[layer]
                    * min(
                        1.0,
                        r32(r32(self.fracpsoln[layer] * self.texfac[layer]) * self.watfac[layer]),
                    )
                )
        for layer in range(NL + 1):
            self.spiactnorts[layer] = self.spi_active[layer]
            self.spilabnorts[layer] = self.spi_labile[layer]
            self.spistanorts[layer] = self.spi_stable[layer]
            self.spisolnorts[layer] = self.spi_soluble[layer]

    @soil_kernel
    def _factors(self, layer: int, sw: Sequence[float], nbund: int, flood: float) -> None:
        """The texture and water factors of the fraction of the labile P in solution.

        As in the Fortran, the texture factor of a flooded field is set for every layer.
        """
        s = self.soilprop
        if nbund > 0 or flood > 0:
            for index in range(NL + 1):
                self.texfac[index] = r32(3.85)
        else:
            # Soil input decimals can still be Python floats here. In SOILPI
            # both SAT and LL have already been read into REAL arrays.
            texture = r32(r32(s.sat[layer]) / r32(s.ll[layer]))
            self.texfac[layer] = r32(0.25 + r32(0.25 * texture))
        self.watfac[layer] = max(r32(r32(sw[layer]) / r32(s.ll[layer])), r32(0.85))

    @soil_kernel
    def p_roots_init(self, sw: Sequence[float]) -> None:
        """Split the pools of each layer between its root zone and the rest (``P_ROOTS_INIT``).

        Called when the roots first reach the soil, or when a band or a hill of fertilizer
        starts a root zone.
        """
        s = self.soilprop
        dlayr, kg2ppm = s.dlayr, s.kg2ppm
        fracrts = self.fracrts
        for layer in range(1, s.nlayr + 1):
            # P in the root zone
            self.spilabrts[layer] = r32(self.spi_labile[layer] * fracrts[layer])
            self.spiactrts[layer] = r32(self.spi_active[layer] * fracrts[layer])
            self.spistarts[layer] = r32(self.spi_stable[layer] * fracrts[layer])
            # P in the rest of the layer
            self.fracnorts[layer] = r32(1.0 - fracrts[layer])
            self.spilabnorts[layer] = r32(self.spi_labile[layer] * self.fracnorts[layer])
            self.spiactnorts[layer] = r32(self.spi_active[layer] * self.fracnorts[layer])
            self.spistanorts[layer] = r32(self.spi_stable[layer] * self.fracnorts[layer])
            # The labile P in solution
            self.spisolrts[layer] = r32(self.spilabrts[layer] * self.fracpsoln[layer])
            self.spisolnorts[layer] = r32(self.spilabnorts[layer] * self.fracpsoln[layer])
            self.spi_soluble[layer] = r32(self.spisolrts[layer] + self.spisolnorts[layer])
            # From kg/ha to ppm
            self.ppm2kg_rts[layer] = r32(fracrts[layer] / kg2ppm[layer])
            if fracrts[layer] > r32(1.0e-6):
                self.pilabrts[layer] = r32(self.spilabrts[layer] / self.ppm2kg_rts[layer])
                self.piactrts[layer] = r32(self.spiactrts[layer] / self.ppm2kg_rts[layer])
                self.pistarts[layer] = r32(self.spistarts[layer] / self.ppm2kg_rts[layer])
                # Soluble P in mg[P]/l[water]
                self.pisolrts[layer] = r32(
                    r32(r32(r32(self.spisolrts[layer] / sw[layer]) / dlayr[layer]) / fracrts[layer])
                    * 10.0
                )
            self.ppm2kg_norts[layer] = r32(self.fracnorts[layer] / kg2ppm[layer])
            if self.fracnorts[layer] > r32(1.0e-6):
                self.pilabnorts[layer] = r32(self.spilabnorts[layer] / self.ppm2kg_norts[layer])
                self.piactnorts[layer] = r32(self.spiactnorts[layer] / self.ppm2kg_norts[layer])
                self.pistanorts[layer] = r32(self.spistanorts[layer] / self.ppm2kg_norts[layer])
                self.pisolnorts[layer] = (
                    r32(r32(r32(r32(self.spisolnorts[layer] / sw[layer]) / dlayr[layer])
                    / self.fracnorts[layer]) * 10.0)
                )  # fmt: skip

    @soil_kernel
    def rate(
        self,
        yrdoy: int,
        sw: Sequence[float],
        puptake: Sequence[float],
        fertdata: "FertData",
        tillvals: "TillVals",
        imm_p: Sequence[float],
        mnr_p: Sequence[float],
        nbund: int,
        flood: float,
    ) -> None:
        """Compute today's changes of the pools (``RATE``).

        ``puptake`` is the P that the plant took up yesterday from each layer (kg/ha);
        ``imm_p`` and ``mnr_p`` the P that the organic matter immobilizes and mineralizes
        today (kg/ha, index 0 the surface); ``nbund`` and ``flood`` the bunds and the depth of
        the flood water of the field.
        """
        if self.iswpho == "N":
            return
        s = self.soilprop
        nlayr = s.nlayr
        dlayr, kg2ppm = s.dlayr, s.kg2ppm
        fracrts = self.fracrts
        fracnorts = self.fracnorts
        for name in ("dltspilabrts", "dltspiactrts", "dltspistarts",
                     "dltspilabnorts", "dltspiactnorts", "dltspistanorts"):  # fmt: skip
            values = getattr(self, name)
            for layer in range(NL + 1):
                values[layer] = 0.0
        self.proflab2act = 0.0
        self.profact2lab = 0.0
        self.profact2sta = 0.0
        self.profsta2act = 0.0

        # The roots grow into the soil (the plant emerges)
        sumrtvol = 0.0
        for layer in range(1, nlayr + 1):
            sumrtvol = r32(sumrtvol + r32(fracrts[layer] * dlayr[layer]))
        if sumrtvol > r32(1.0e-6) and self.first:
            self.p_roots_init(sw)
            self.first = False
            for layer in range(NL + 1):
                self.fracrtsy[layer] = fracrts[layer]

        # P uptake, and the growth of the root zone
        for layer in range(1, nlayr + 1):
            fracnorts[layer] = r32(1.0 - fracrts[layer])
            if puptake[layer] > r32(1.0e-5):
                # Yesterday's uptake, from the labile and soluble P
                if puptake[layer] < self.spisolrts[layer]:
                    # All uptake is from the soluble P in contact with the roots.
                    self.spilabrts[layer] = r32(self.spilabrts[layer] - puptake[layer])
                elif puptake[layer] < r32(self.spisolrts[layer] + self.spisolnorts[layer]):
                    # All uptake is from soluble P: the root zone first, then the rest.
                    self.spilabrts[layer] = r32(self.spilabrts[layer] - self.spisolrts[layer])
                    self.spilabnorts[layer] = r32(
                        self.spilabnorts[layer] - (r32(puptake[layer] - self.spisolrts[layer]))
                    )
                else:
                    # Uptake from the soluble P and the labile P in contact with roots
                    self.spilabnorts[layer] = r32(self.spilabnorts[layer] - self.spisolnorts[layer])
                    self.spilabrts[layer] = r32(
                        self.spilabrts[layer] - (r32(puptake[layer] - self.spisolnorts[layer]))
                    )
                self.ppm2kg_rts[layer] = r32(fracrts[layer] / kg2ppm[layer])
                self.pilabrts[layer] = r32(self.spilabrts[layer] / self.ppm2kg_rts[layer])
                if fracnorts[layer] > r32(1.0e-6):
                    self.ppm2kg_norts[layer] = r32(fracnorts[layer] / kg2ppm[layer])
                    self.pilabnorts[layer] = r32(self.spilabnorts[layer] / self.ppm2kg_norts[layer])
                else:
                    self.ppm2kg_norts[layer] = 0.0
                    self.pilabnorts[layer] = 0.0

            # The soil volumes
            if r32(1.0 - self.fracrtsy[layer]) > r32(1.0e-6):
                dlt = r32(
                    r32(fracrts[layer] - self.fracrtsy[layer]) / r32(1.0 - self.fracrtsy[layer])
                )
                dlt = max(0.0, dlt)
                self.dltfracrts[layer] = min(1.0, dlt)
            else:
                self.dltfracrts[layer] = 0.0

            # The P of the soil that the root zone gains
            if self.dltfracrts[layer] > r32(1.0e-6):
                d = self.dltfracrts[layer]
                self.dltspilabrts[layer] = r32(self.spilabnorts[layer] * d)
                self.dltspilabrts[layer] = min(self.dltspilabrts[layer], self.spilabnorts[layer])
                self.dltspilabnorts[layer] = -self.dltspilabrts[layer]
                self.dltspiactrts[layer] = r32(self.spiactnorts[layer] * d)
                self.dltspiactrts[layer] = min(self.dltspiactrts[layer], self.spiactnorts[layer])
                self.dltspiactnorts[layer] = -self.dltspiactrts[layer]
                self.dltspistarts[layer] = r32(self.spistanorts[layer] * d)
                self.dltspistarts[layer] = min(self.dltspistarts[layer], self.spistanorts[layer])
                self.dltspistanorts[layer] = -self.dltspistarts[layer]
            if fracnorts[layer] <= 0.0:
                self.dltspilabrts[layer] = max(0.0, self.spilabnorts[layer])
                self.dltspilabnorts[layer] = -self.dltspilabrts[layer]
                self.dltspiactrts[layer] = max(0.0, self.spiactnorts[layer])
                self.dltspiactnorts[layer] = -self.dltspiactrts[layer]
                self.dltspistarts[layer] = max(0.0, self.spistanorts[layer])
                self.dltspistanorts[layer] = -self.dltspistarts[layer]

        # Fertilizer added today
        if yrdoy == fertdata.fertday:
            self._fertilizer(yrdoy, sw, fertdata, nbund, flood)

        # Tillage today: the soil P outside the root zone is mixed down to the tillage depth.
        if tillvals.ntil > 0 and yrdoy == tillvals.tildate:
            mixpct = tillvals.tilmix
            tdep = tillvals.tildep
            for pool, delta in (
                (self.spiactnorts, self.dltspiactnorts),
                (self.spilabnorts, self.dltspilabnorts),
                (self.spistanorts, self.dltspistanorts),
            ):
                soilmix(pool, delta, 1, dlayr, mixpct, nlayr, tdep, s.mixing)

        # The daily transformations
        pmineral = 0.0
        for layer in range(1, nlayr + 1):
            # Net mineralization in the layer
            if layer == 1:
                # The first layer takes the mineralization of the surface too.
                pmineral = real_sum(mnr_p[0], mnr_p[1], -imm_p[0], -imm_p[1])
            else:
                # Plus what the layer above could not immobilize, to keep the balance
                pmineral = r32(r32(pmineral + mnr_p[layer]) - imm_p[layer])

            if pmineral > r32(1.0e-6):
                # Mineralization: to the labile pools, in proportion to their volume
                self.dltspilabrts[layer] = r32(
                    self.dltspilabrts[layer] + r32(pmineral * fracrts[layer])
                )
                self.dltspilabnorts[layer] = r32(
                    self.dltspilabnorts[layer] + r32(pmineral * fracnorts[layer])
                )
                pmineral = 0.0
            elif pmineral < -r32(1.0e-6):
                # Immobilization: from the labile P available today in each zone
                pavailrts = r32(self.spilabrts[layer] + self.dltspilabrts[layer])
                pavailnorts = r32(self.spilabnorts[layer] + self.dltspilabnorts[layer])
                ptotavail = r32(pavailrts + pavailnorts)
                if ptotavail > r32(1.0e-6):
                    self.pfracrts = r32(pavailrts / ptotavail)
                if abs(pmineral) <= ptotavail:
                    # Enough P to meet the immobilization demand
                    self.dltspilabrts[layer] = r32(
                        self.dltspilabrts[layer] + r32(pmineral * self.pfracrts)
                    )
                    self.dltspilabnorts[layer] = r32(
                        self.dltspilabnorts[layer] + r32(pmineral * (r32(1.0 - self.pfracrts)))
                    )
                    pmineral = 0.0
                else:
                    # Not enough: all of it, and the rest is demanded from the next layer.
                    self.dltspilabrts[layer] = r32(self.dltspilabrts[layer] - pavailrts)
                    self.dltspilabnorts[layer] = r32(self.dltspilabnorts[layer] - pavailnorts)
                    pmineral = r32(pmineral + ptotavail)

            if layer == nlayr and abs(pmineral) > r32(1.0e-3):
                # Due to the checks of the immobilization, this should never happen.
                self.perror = r32(self.perror + pmineral)

            # The transformations between the pools of the root zone
            if fracrts[layer] > r32(1.0e-5):
                rate_lab2act = r32(self.k_lab2act[layer] * self.pilabrts[layer])  # ppm
                amt_lab2act = r32(rate_lab2act * self.ppm2kg_rts[layer])  # kg/ha
                rate_act2lab = r32(self.k_act2lab[layer] * self.piactrts[layer])
                amt_act2lab = r32(rate_act2lab * self.ppm2kg_rts[layer])
                rate_act2sta = r32(self.k_act2sta[layer] * self.piactrts[layer])
                amt_act2sta = r32(rate_act2sta * self.ppm2kg_rts[layer])
                rate_sta2act = r32(self.k_sta2act[layer] * self.pistarts[layer])
                amt_sta2act = r32(rate_sta2act * self.ppm2kg_rts[layer])
                self.dltspilabrts[layer] = r32(
                    r32(self.dltspilabrts[layer] + amt_act2lab) - amt_lab2act
                )
                self.dltspiactrts[layer] = real_sum(
                    self.dltspiactrts[layer], -amt_act2lab, amt_lab2act, amt_sta2act, -amt_act2sta
                )
                self.dltspistarts[layer] = r32(
                    r32(self.dltspistarts[layer] - amt_sta2act) + amt_act2sta
                )
                self.proflab2act = r32(self.proflab2act + amt_lab2act)
                self.profact2lab = r32(self.profact2lab + amt_act2lab)
                self.profact2sta = r32(self.profact2sta + amt_act2sta)
                self.profsta2act = r32(self.profsta2act + amt_sta2act)

            # ... and of the rest of the layer
            if fracnorts[layer] > r32(1.0e-5):
                self.ppm2kg_norts[layer] = r32(fracnorts[layer] / kg2ppm[layer])
                rate_lab2act = r32(self.k_lab2act[layer] * self.pilabnorts[layer])
                amt_lab2act = r32(rate_lab2act * self.ppm2kg_norts[layer])
                rate_act2lab = r32(self.k_act2lab[layer] * self.piactnorts[layer])
                amt_act2lab = r32(rate_act2lab * self.ppm2kg_norts[layer])
                rate_act2sta = r32(self.k_act2sta[layer] * self.piactnorts[layer])
                amt_act2sta = r32(rate_act2sta * self.ppm2kg_norts[layer])
                rate_sta2act = r32(self.k_sta2act[layer] * self.pistanorts[layer])
                amt_sta2act = r32(rate_sta2act * self.ppm2kg_norts[layer])
                self.dltspilabnorts[layer] = r32(
                    r32(self.dltspilabnorts[layer] + amt_act2lab) - amt_lab2act
                )
                self.dltspiactnorts[layer] = real_sum(
                    self.dltspiactnorts[layer], -amt_act2lab, amt_lab2act, amt_sta2act, -amt_act2sta
                )
                self.dltspistanorts[layer] = r32(
                    r32(self.dltspistanorts[layer] - amt_sta2act) + amt_act2sta
                )
                self.proflab2act = r32(self.proflab2act + amt_lab2act)
                self.profact2lab = r32(self.profact2lab + amt_act2lab)
                self.profact2sta = r32(self.profact2sta + amt_act2sta)
                self.profsta2act = r32(self.profsta2act + amt_sta2act)

    @soil_kernel
    def _fertilizer(
        self, yrdoy: int, sw: Sequence[float], fertdata: "FertData", nbund: int, flood: float
    ) -> None:
        """Add today's fertilizer P to the pools, with ``SOILPI``'s note on where it goes."""
        s = self.soilprop
        nlayr = s.nlayr
        fracrts = self.fracrts
        addspi = fertdata.addspi
        # SUM of the array, over all of its elements
        sum_addspi = 0.0
        for layer in range(1, NL + 1):
            sum_addspi = r32(sum_addspi + addspi[layer])
        msg: list[str] = []
        if sum_addspi > r32(1.0e-6):
            msg = ["Layer    Fertilizer P (kg/ha)"]
        apptype = fertdata.apptype.strip()
        for layer in range(1, nlayr + 1):
            if addspi[layer] <= r32(1.0e-6):
                continue
            if apptype in ("BANDED", "HILL", "POINT", "DRIP"):
                # Fertilizer in bands or hills: to the root zone
                if fracrts[layer] < r32(1.0e-5):
                    # Applied before the roots reach the layer: a root zone starts there.
                    self.rootsoilvol.band(self.iswpho, layer, fertdata.apptype)
                    self.p_roots_init(sw)
                    self.first = False
                fraclabrts = p_fertindex(
                    s.caco3[layer], s.clay[layer], s.ph[layer], self.pilabrts[layer],
                    s.soillayertype[layer], s.totbas[layer], nbund, flood,
                )  # fmt: skip
                fracactrts = r32(1.0 - fraclabrts)
                msg.append(_note(layer, r32(addspi[layer] * fraclabrts), "root zone labile P"))
                msg.append(_note(layer, r32(addspi[layer] * fracactrts), "root zone active P"))
                self.dltspilabrts[layer] = r32(
                    self.dltspilabrts[layer] + r32(addspi[layer] * fraclabrts)
                )
                self.dltspiactrts[layer] = r32(
                    self.dltspiactrts[layer] + r32(addspi[layer] * fracactrts)
                )
            else:
                # Fertilizer applied evenly: over both zones, to the labile and active pools in
                # proportions that depend on the soil and on the labile P of each zone
                ferlabfracrts = p_fertindex(
                    s.caco3[layer], s.clay[layer], s.ph[layer], self.pilabrts[layer],
                    s.soillayertype[layer], s.totbas[layer], nbund, flood,
                )  # fmt: skip
                ferlabfracnorts = p_fertindex(
                    s.caco3[layer], s.clay[layer], s.ph[layer], self.pilabnorts[layer],
                    s.soillayertype[layer], s.totbas[layer], nbund, flood,
                )  # fmt: skip
                fraclabrts = r32(ferlabfracrts * fracrts[layer])
                fracactrts = r32((r32(1.0 - ferlabfracrts)) * fracrts[layer])
                fraclabnorts = r32(ferlabfracnorts * (r32(1.0 - fracrts[layer])))
                fracactnorts = r32((r32(1.0 - ferlabfracnorts)) * self.fracnorts[layer])
                msg.append(_note(layer, r32(addspi[layer] * fraclabrts), "root zone labile P"))
                msg.append(_note(layer, r32(addspi[layer] * fracactrts), "root zone active P"))
                msg.append(
                    _note(layer, r32(addspi[layer] * fraclabnorts), "non-root zone labile P")
                )
                msg.append(
                    _note(layer, r32(addspi[layer] * fracactnorts), "non-root zone active P")
                )
                self.dltspilabrts[layer] = r32(
                    self.dltspilabrts[layer] + r32(addspi[layer] * fraclabrts)
                )
                self.dltspiactrts[layer] = r32(
                    self.dltspiactrts[layer] + r32(addspi[layer] * fracactrts)
                )
                self.dltspilabnorts[layer] = r32(
                    self.dltspilabnorts[layer] + r32(addspi[layer] * fraclabnorts)
                )
                self.dltspiactnorts[layer] = r32(
                    self.dltspiactnorts[layer] + r32(addspi[layer] * fracactnorts)
                )
        if sum_addspi > r32(1.0e-6):
            msg.append(f"Total{f_fmt(sum_addspi, 8, 1)}")
            info("SOILPI", msg)

    @soil_kernel
    def integr(
        self,
        yrdoy: int,
        sw: Sequence[float],
        imm_p: Sequence[float],
        mnr_p: Sequence[float],
        nbund: int,
        flood: float,
    ) -> None:
        """Integrate today's changes (``INTEGR``; also run at the end of ``SEASINIT``)."""
        if self.iswpho == "N":
            return
        s = self.soilprop
        nlayr = s.nlayr
        dlayr, kg2ppm = s.dlayr, s.kg2ppm
        fracrts = self.fracrts
        fracnorts = self.fracnorts
        self.spiavlprof = 0.0
        self.spilabprof = 0.0
        self.spiactprof = 0.0
        self.spistaprof = 0.0
        self.spisolprof = 0.0
        self.spitotprof = 0.0
        self.spilabrtsprof = 0.0
        self.spilabnortsprof = 0.0
        self.spisolrtsprof = 0.0
        self.spisolnortsprof = 0.0

        for layer in range(1, nlayr + 1):
            self.spiactrts[layer] = r32(self.spiactrts[layer] + self.dltspiactrts[layer])
            self.spistarts[layer] = r32(self.spistarts[layer] + self.dltspistarts[layer])
            self.spilabrts[layer] = r32(self.spilabrts[layer] + self.dltspilabrts[layer])
            self.spiactnorts[layer] = r32(self.spiactnorts[layer] + self.dltspiactnorts[layer])
            self.spistanorts[layer] = r32(self.spistanorts[layer] + self.dltspistanorts[layer])
            self.spilabnorts[layer] = r32(self.spilabnorts[layer] + self.dltspilabnorts[layer])

        self._pcheck(yrdoy)

        self.tminerp = mnr_p[0]  # Mineralization
        self.timmobp = imm_p[0]  # Immobilization
        for layer in range(1, nlayr + 1):
            self._factors(layer, sw, nbund, flood)
            fraction = min(
                1.0, r32(r32(self.fracpsoln[layer] * self.texfac[layer]) * self.watfac[layer])
            )
            # The soluble P of the root zone and of the rest of the layer
            self.spisolrts[layer] = r32(self.spilabrts[layer] * fraction)
            self.spisolnorts[layer] = r32(self.spilabnorts[layer] * fraction)
            self.spi_avail[layer] = self.spisolrts[layer]

            # The inorganic P of the layer
            self.spi_labile[layer] = r32(self.spilabrts[layer] + self.spilabnorts[layer])
            self.spi_active[layer] = r32(self.spiactrts[layer] + self.spiactnorts[layer])
            self.spi_stable[layer] = r32(self.spistarts[layer] + self.spistanorts[layer])
            self.spi_soluble[layer] = r32(self.spisolrts[layer] + self.spisolnorts[layer])
            self.spi_total[layer] = r32(
                r32(self.spi_labile[layer] + self.spi_active[layer]) + self.spi_stable[layer]
            )

            self.spiavlprof = r32(self.spiavlprof + self.spi_avail[layer])
            self.spilabprof = r32(self.spilabprof + self.spi_labile[layer])
            self.spiactprof = r32(self.spiactprof + self.spi_active[layer])
            self.spistaprof = r32(self.spistaprof + self.spi_stable[layer])
            self.spisolprof = r32(self.spisolprof + self.spi_soluble[layer])
            self.spisolrtsprof = r32(self.spisolrtsprof + self.spisolrts[layer])
            self.spisolnortsprof = r32(self.spisolnortsprof + self.spisolnorts[layer])
            self.spilabrtsprof = r32(self.spilabrtsprof + self.spilabrts[layer])
            self.spilabnortsprof = r32(self.spilabnortsprof + self.spilabnorts[layer])

            # Conversions
            if fracrts[layer] > r32(1.0e-5):
                self.ppm2kg_rts[layer] = r32(fracrts[layer] / kg2ppm[layer])
                self.pilabrts[layer] = r32(self.spilabrts[layer] / self.ppm2kg_rts[layer])
                self.piactrts[layer] = r32(self.spiactrts[layer] / self.ppm2kg_rts[layer])
                self.pistarts[layer] = r32(self.spistarts[layer] / self.ppm2kg_rts[layer])
                # Soluble P in mg[P]/l[water]
                self.pisolrts[layer] = r32(
                    r32(r32(r32(self.spisolrts[layer] / sw[layer]) / dlayr[layer]) / fracrts[layer])
                    * 10.0
                )
            else:
                self.pilabrts[layer] = 0.0
                self.piactrts[layer] = 0.0
                self.pistarts[layer] = 0.0
                self.pisolrts[layer] = 0.0
            if fracnorts[layer] > r32(1.0e-5):
                self.ppm2kg_norts[layer] = r32(fracnorts[layer] / kg2ppm[layer])
                self.pilabnorts[layer] = r32(self.spilabnorts[layer] / self.ppm2kg_norts[layer])
                self.piactnorts[layer] = r32(self.spiactnorts[layer] / self.ppm2kg_norts[layer])
                self.pistanorts[layer] = r32(self.spistanorts[layer] / self.ppm2kg_norts[layer])
                self.pisolnorts[layer] = r32(
                    r32(
                        r32(r32(self.spisolnorts[layer] / sw[layer]) / dlayr[layer])
                        / fracnorts[layer]
                    )
                    * 10.0
                )
            else:
                self.pilabnorts[layer] = 0.0
                self.piactnorts[layer] = 0.0
                self.pistanorts[layer] = 0.0
                self.pisolnorts[layer] = 0.0
            self.pilabile[layer] = r32(self.spi_labile[layer] * kg2ppm[layer])
            self.piactive[layer] = r32(self.spi_active[layer] * kg2ppm[layer])
            self.pistable[layer] = r32(self.spi_stable[layer] * kg2ppm[layer])

            # The mineralization and immobilization of the day
            self.tminerp = r32(self.tminerp + mnr_p[layer])
            self.timmobp = r32(self.timmobp + imm_p[layer])

        self.spitotprof = r32(r32(self.spilabprof + self.spiactprof) + self.spistaprof)
        self.cimmobp = r32(self.cimmobp + self.timmobp)
        self.cminerp = r32(self.cminerp + self.tminerp)

        for name in ("dltspilabrts", "dltspiactrts", "dltspistarts",
                     "dltspilabnorts", "dltspiactnorts", "dltspistanorts"):  # fmt: skip
            values = getattr(self, name)
            for layer in range(NL + 1):
                values[layer] = 0.0
        for layer in range(NL + 1):
            self.fracrtsy[layer] = fracrts[layer]

    def _pcheck(self, yrdoy: int) -> None:
        """Report and set to zero the negative pools (``PCHECK``)."""
        tol = -1.0e-3
        for layer in range(1, self.soilprop.nlayr + 1):
            for name, label in (
                ("spilabrts", "SPiLabRts ="),
                ("spiactrts", "SPiActRts ="),
                ("spistarts", "SPiStaRts ="),
                ("spilabnorts", "SPiLabNoRts ="),
                ("spiactnorts", "SPiActNoRts ="),
                ("spistanorts", "SPiStaNoRts ="),
            ):
                values = getattr(self, name)
                if values[layer] < tol:
                    day = i_fmt(yrdoy, 7)
                    warning(
                        "PCHECK",
                        [
                            f"Negative soil P value on day {day} in layer {i_fmt(layer, 3)}",
                            f"{label}{f_fmt(values[layer], 10, 3)} kg[P]/ha",
                            "Value will be set to zero.",
                        ],
                    )
                    values[layer] = 0.0


def _note(layer: int, amount: float, where: str) -> str:
    """A line of ``SOILPI``'s note on the fertilizer P: ``(I5,F8.1,A)``."""
    return f"{i_fmt(layer, 5)}{f_fmt(amount, 8, 1)} Added to {where}"


class OpSoilPi:
    """The daily ``SoilPi.OUT`` and the P of the season for ``Summary.OUT`` (``OpSoilPi``).

    ``written`` is whether DSSAT-CSM writes the file (``MIOUT`` Y, the phosphorus model on
    and a verbosity other than 0) and the simulation produces it; its records (`records`) are
    keyed by DSSAT's column codes.
    """

    def __init__(self, written: bool, *, csv: bool = False) -> None:
        self.written = written
        self.csv = written and csv
        self.csv_lines: list[dict[str, float]] = []
        self.written_date = 0  # The day of the last line of SoilPi.OUT (YEAR and DOY, saved)
        self.records: list[dict[str, float]] = []
        self.cumuptakep = 0.0  # P taken up since the start of the season, kg/ha

    def _line(
        self, pi: SoilPi, yrdoy: int, das: int, amtfer_p: float, puptake: Sequence[float]
    ) -> dict[str, float]:
        record: dict[str, float] = {
            "YEAR": yr_doy(yrdoy)[0],
            "DOY": yr_doy(yrdoy)[1],
            "DAS": das,
            "PIAD": pi.spitotprof,
            "PAVLD": pi.spiavlprof,
            "PSOLD": pi.spisolprof,
            "PLABD": pi.spilabprof,
            "PACTD": pi.spiactprof,
            "PSTAD": pi.spistaprof,
            "PAPC": amtfer_p,
            "PMNC": pi.cminerp,
            "PIMC": pi.cimmobp,
            "PUPC": self.cumuptakep,
        }
        for layer in range(1, 6):
            record[f"PAV{layer}D"] = pi.spi_avail[layer]
        for layer in range(1, 6):
            record[f"PUP{layer}D"] = puptake[layer]
        for layer in range(1, 6):
            record[f"PLAB{layer}"] = pi.pilabile[layer]
        return record

    def seasinit(
        self,
        pi: SoilPi,
        yrdoy: int,
        das: int,
        amtfer_p: float,
        puptake: Sequence[float],
        first: bool,
    ) -> None:
        """The line of the initial conditions, dated the start of the run (``SEASINIT``).

        ``first`` is whether the routine writes it: not in a run of a sequence after the
        first, whose lines go on in one table.
        """
        self.cumuptakep = 0.0
        self.records = []
        self.csv_lines = []
        self.output(pi, yrdoy, das, amtfer_p, puptake, first)

    def output(
        self,
        pi: SoilPi,
        yrdoy: int,
        das: int,
        amtfer_p: float,
        puptake: Sequence[float],
        prints: bool,
    ) -> None:
        """Add today's uptake to its sum, and today's line if ``prints`` (``OUTPUT``)."""
        for layer in range(1, pi.soilprop.nlayr + 1):
            self.cumuptakep = r32(self.cumuptakep + puptake[layer])
        if not self.written:
            return
        if prints:
            self.written_date = yrdoy
        if prints or self.csv:
            # The CSV call is outside DOPRINT. It uses today's DAS and P pools,
            # but the YEAR and DOY of the last day the text routine printed.
            line = self._line(pi, self.written_date, das, amtfer_p, puptake)
            if prints:
                self.records.append(line)
            if self.csv:
                self.csv_lines.append(line)

    def seasend(
        self,
        pi: SoilPi,
        yrdoy: int,
        das: int,
        amtfer_p: float,
        napfer_p: int,
        puptake: Sequence[float],
        prints: bool,
    ) -> dict[str, float]:
        """The values of the season for ``Summary.OUT``, and the line of the last day if
        ``prints`` (``SEASEND``). That line has no labile P by layer: the routine writes it
        with a list that ends before them. The next run of a sequence dates its first lines of
        ``soilpi.csv`` with that day."""
        if self.written and prints:
            self.written_date = yrdoy
            record = self._line(pi, yrdoy, das, amtfer_p, puptake)
            for layer in range(1, 6):
                del record[f"PLAB{layer}"]
            self.records.append(record)
        return {
            "PI#M": float(napfer_p),
            "PICM": amtfer_p,
            "PUPC": self.cumuptakep,
            "SPAM": pi.spitotprof,
        }
