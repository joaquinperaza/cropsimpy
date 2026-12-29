"""Inorganic nitrogen of the soil: ammonium, nitrate and urea (DSSAT-CSM ``SoilNi``).

Every day the module adds the fertilizer applied and the nitrogen that the organic matter
mineralizes, takes what the organic matter immobilizes and what the crop took up the day
before, hydrolyses urea, nitrifies ammonium, denitrifies nitrate, works out the N2O, N2 and NO
that both processes produce, and moves nitrate and urea with the water that drains or rises
between layers. The changes are added to the state in the ``INTEGR`` phase. On the day of a
tillage operation the nitrate, the ammonium and the urea of the tilled layers are mixed, with
the fertilizer applied that day.

In a field with bunds the flood water holds nitrogen too (`cropsimpy.soil.floodn`): the
fertilizer that is not mixed into the soil goes to it, and under flood water the organic
matter and the urea work at their wet rates and the soil does not nitrify, but for a lag
that follows the flood. The denitrification is computed by the method of the simulation
option ``MEGHG``: 0, CERES's (`cropsimpy.soil.ghg.DenitCeres`, the default), or 1, DayCent's
(`cropsimpy.soil.denit_daycent.DenitDayCent`). The nitrogen switch of the simulation controls (``NSWIT``) can turn off the nitrification
(5), the denitrification (6), the loss of ammonia from the flood water (7) or from the
oxidized layer of a soil that is not flooded (8), or the loss of N with the water over the
bunds (10). No routine looks for the other values (9 was meant to turn off the leaching): the
model then simulates every process.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/Inorganic_N/SOILNI.for`` (``SoilNi``),
``Soil/Inorganic_N/SoilNi_init.for`` (``SoilNi_init``), ``Soil/Inorganic_N/NCHECK_inorg.for``
(``NCHECK_inorg``) and the daily and end-of-season values that
``Soil/Inorganic_N/OPSOILNI.for`` writes to ``SoilNi.OUT`` and ``Summary.OUT``. What the input
module does with the initial conditions is in `cropsimpy.soil.soildyn.initial_nitrogen`.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from cropsimpy.core import precision
from cropsimpy.core.dates import incdat, incyd_run, yr_doy
from cropsimpy.core.fortran import NL, nint, single
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel
from cropsimpy.management.experiment import InitialConditions
from cropsimpy.management.fertilizer import FertData
from cropsimpy.management.flood import FloodWat
from cropsimpy.management.tillage import TillVals
from cropsimpy.soil.denit_daycent import DenitDayCent
from cropsimpy.soil.floodn import FloodChem, FloodSoil
from cropsimpy.soil.ghg import (
    DenitCeres,
    N2OData,
    N2OEmit,
    NoxPulse,
    daycent_diffusivity,
    n2o_output,
)
from cropsimpy.soil.nflux import NITRATE, UREA, nflux
from cropsimpy.soil.oxlayer import OxLayer
from cropsimpy.soil.soildyn import SoilProp, initial_nitrogen
from cropsimpy.soil.soilmixing import soilmix

PI = single(3.14159265)  # ``PI`` of ``ModuleDefs.for``, a single-precision number
PN2ONITRIF = 0.001  # Proportion of the nitrified N that becomes N2O


def _layers() -> list[float]:
    return [0.0] * (NL + 1)


@dataclass
class MineralN:
    """The nitrate and the ammonium that DSSAT-CSM keeps from one run of a session to the next.

    ``SOIL`` keeps those of the soil (``NO3`` and ``NH4``, with ``SAVE``) and ``LAND`` those that
    it gives to the crop (``NO3_plant`` and ``NH4_plant``), whatever the switch of the nitrogen
    balance of the run. Without it (``ISWNIT = N``) ``SoilNi`` gives the soil 0.1 mg N/kg in every
    layer when the run starts, and returns before it sets what the crop finds: a crop model that
    looks at it (NWheat: its roots grow where they find N) has what the last run with the
    balance left on its last day, and zero when none ran before.

    With the balance a run sets the layers of its own soil. ``SoilNi.OUT`` prints four layers at
    least: the fourth of a soil of three is that of the run before.
    """

    no3: list[float] = field(default_factory=_layers)  # Of the soil, mg N/kg
    nh4: list[float] = field(default_factory=_layers)
    no3_plant: list[float] = field(default_factory=_layers)  # What the crop finds, mg N/kg
    nh4_plant: list[float] = field(default_factory=_layers)

    def carry_over(self, old: "MineralN", soilni: "SoilNi | None") -> None:
        """Take what the run before left: ``soilni`` is its nitrogen module, if it had one."""
        last = old if soilni is None else soilni
        self.no3, self.nh4 = list(last.no3), list(last.nh4)
        self.no3_plant, self.nh4_plant = list(last.no3_plant), list(last.nh4_plant)

    def without_balance(self, run: int, rnmode: str) -> None:
        """Start a run without the nitrogen balance (``SoilNi_init``)."""
        if run == 1 or rnmode not in ("Q", "F"):
            self.no3 = [single(0.1)] * (NL + 1)
            self.nh4 = [single(0.1)] * (NL + 1)


class SoilNi:
    """The inorganic nitrogen module: one method per phase."""

    def __init__(
        self,
        soilprop: SoilProp,
        initial: InitialConditions | None,
        iswwat: str,
        nswitch: int,
        yrsim: int,
    ) -> None:
        """Set up the module.

        ``initial`` holds the initial conditions of the experiment, if it has them, ``nswitch``
        is the nitrogen switch of the simulation controls and ``yrsim`` the start of the
        simulation.
        """
        if r32(nswitch) <= 0:
            nswitch = 1
        self.soilprop = soilprop
        self.nswitch = nswitch
        self.yrsim = yrsim
        # Initial concentrations, as read from the temporary file of the input module.
        self.nh4_init, self.no3_init = initial_nitrogen(initial, soilprop.input_depths, iswwat, "Y")

        self.nh4: list[float] = [0.0] * (NL + 1)  # Ammonium, mg N per kg of soil
        self.no3: list[float] = [0.0] * (NL + 1)  # Nitrate, mg N per kg of soil
        self.snh4: list[float] = [0.0] * (NL + 1)  # Ammonium, kg N/ha
        self.sno3: list[float] = [0.0] * (NL + 1)  # Nitrate, kg N/ha
        self.urea: list[float] = [0.0] * (NL + 1)  # Urea, kg N/ha
        # Ammonium and nitrate that the crop finds today, mg N per kg of soil
        self.nh4_plant: list[float] = [0.0] * (NL + 1)
        self.no3_plant: list[float] = [0.0] * (NL + 1)
        self.dltsnh4: list[float] = [0.0] * (NL + 1)  # Today's changes, kg N/ha
        self.dltsno3: list[float] = [0.0] * (NL + 1)
        self.dlturea: list[float] = [0.0] * (NL + 1)
        self.nitrif: list[float] = [0.0] * (NL + 1)  # Nitrification, kg N/ha/d
        self.n2onitrif: list[float] = [0.0] * (NL + 1)  # N2O from it
        self.noflux: list[float] = [0.0] * (NL + 1)  # NO from both processes
        self.no_n2o_ratio: list[float] = [0.0] * (NL + 1)
        self.swef = 0.0
        self.iuon = False  # There is urea in the soil
        self.iuof = 0  # Day of the year when all the urea has hydrolysed
        self.lfd10 = 0  # Tenth day after the last fertilizer application
        self.xmin = 0.0  # Ammonium and nitrate that cannot be immobilized, kg N/ha

        # Today's totals of the profile, kg N/ha
        self.tminern = 0.0  # Mineralization
        self.timmobn = 0.0  # Immobilization
        self.tnitrify = 0.0  # Nitrification
        self.tleachd = 0.0  # Leaching
        self.tnofluxd = 0.0  # NO
        self.tn2onitrifd = 0.0  # N2O from nitrification
        self.tnh4 = 0.0
        self.tno3 = 0.0
        self.turea = 0.0
        self.tnh4no3 = 0.0
        # Totals since the start of the season, kg N/ha
        self.cminern = 0.0
        self.cimmobn = 0.0
        self.cnetminrn = 0.0
        self.cnitrify = 0.0
        self.cnuptake = 0.0
        self.cleach = 0.0
        self.cntiledr = 0.0  # Loss to tile drains
        self.cn2onitrif = 0.0
        self.cnoflux = 0.0
        self.cumsumfert = 0.0
        self.wtnup = 0.0  # N uptake, g/m2

        self.n2o = N2OData()
        # The denitrification method (MEGHG of the simulation controls, as the input module
        # leaves it): "0", CERES, or "1", DayCent. The driver sets it.
        self.meghg = "0"
        self.denit = DenitCeres()
        self.denit_daycent = DenitDayCent()
        self.n2oemit = N2OEmit()
        self.nox_pulse = NoxPulse()
        self.oxlayr = OxLayer()
        # The N of the flood water of a field with bunds
        self.floodchem = FloodChem(self.oxlayr, nswitch)
        self.nbund = 0  # Number of bund heights: a flooded field
        # Yesterday's soil temperature factor of the nitrification (days since the layer
        # started to nitrify), for the lag of the nitrification of a field with bunds
        self.tfnity: list[float] = [0.0] * (NL + 1)

    def keep_deeper_layers(self, kept: MineralN) -> None:
        """Leave in the layers below the profile what the runs before left there."""
        first = self.soilprop.nlayr + 1
        self.no3[first:] = kept.no3[first:]
        self.nh4[first:] = kept.nh4[first:]

    def seasinit(
        self,
        sw: Sequence[float],
        yrdoy: int,
        das: int,
        st: Sequence[float] = (),
        nbund: int = 0,
        carry: bool = False,
    ) -> dict[str, float]:
        """Start a season. Returns the first record of ``SoilNi.OUT``: the initial conditions.

        ``carry`` is a run of a sequence after the first: the ammonium, the nitrate and the
        urea of the layers, the oxidized layer and the gases of the soil go on from the run
        before (``SoilNi_init``, ``OXLAYER``, ``N2Oemit`` and ``nox_pulse`` initialize them only
        in the first), and yesterday's temperature factor of the nitrification is zero.

        ``sw`` is the water content of the layers and ``yrdoy`` the first day of the season.
        ``st`` is the soil temperature of the layers as SoilNi finds it when the season starts
        (that of the end of the previous season: zero for the first) and ``nbund`` the number
        of bund heights of the irrigation level (a field with bunds if positive).
        """
        s = self.soilprop
        nlayr = s.nlayr
        n2o = self.n2o

        self.tminern = 0.0
        self.timmobn = 0.0
        self.tnitrify = 0.0
        self.tleachd = 0.0

        self.cminern = 0.0
        self.cimmobn = 0.0
        self.cnetminrn = 0.0
        self.cnitrify = 0.0
        self.cnuptake = 0.0
        self.cleach = 0.0
        self.cntiledr = 0.0
        self.wtnup = 0.0

        self.cn2onitrif = 0.0
        self.cnoflux = 0.0
        self.cumsumfert = 0.0

        self.nitrif = [0.0] * (NL + 1)
        n2o.wfps = [0.0] * (NL + 1)

        self.iuof = 0
        self.iuon = False

        for layer in range(1, nlayr + 1):
            self.dltsno3[layer] = 0.0
            self.dltsnh4[layer] = 0.0
            self.dlturea[layer] = 0.0
            n2o.wfps[layer] = r32(min(1.0, r32(r32(sw[layer]) / r32(s.poros[layer]))))

        # SoilNi_init: yesterday's temperature factor of the nitrification, and the initial
        # ammonium and nitrate of each layer.
        for layer in range(1, nlayr + 1):
            temperature = r32(st[layer]) if layer < len(st) and not carry else 0.0
            # SoilNi_init.for multiplies left to right. Rounding the first product
            # affects the lag of nitrification on the next day in fields with bunds.
            self.tfnity[layer] = (
                0.0 if temperature < 5.0 else r32(r32(r32(0.0009766) * temperature) * temperature)
            )
        for layer in range(1, nlayr + 1):
            if carry:
                break
            self.nh4[layer] = self.nh4_init[layer]
            self.no3[layer] = self.no3_init[layer]
            self.no3[layer] = r32(max(r32(self.no3[layer]), r32(1e-06)))
            self.nh4[layer] = r32(max(r32(self.nh4[layer]), r32(1e-06)))
            # Concentrations to kg N/ha
            self.sno3[layer] = r32(r32(self.no3[layer]) / r32(s.kg2ppm[layer]))
            self.snh4[layer] = r32(r32(self.nh4[layer]) / r32(s.kg2ppm[layer]))
            self.urea[layer] = 0.0

        self._ncheck()

        self.swef = r32(
            r32(0.9) - r32(r32(0.00038) * precision.power(r32(r32(s.dlayr[1]) - 30.0), 2))
        )

        # The flood N (and the ammonia lost), then the oxidized layer
        self.nbund = nbund
        self.floodchem.seasinit(s, nbund)
        self.oxlayr.seasinit(s, self.snh4, self.sno3, self.urea, carry)
        self.lfd10 = self.yrsim

        # The denitrification routine of the method
        if self.meghg == "1":
            self.denit_daycent.seasinit(s, n2o)
        else:
            self.denit.seasinit(n2o)
        self.n2oemit.seasinit(n2o, carry)
        if not carry:
            self.nox_pulse.seasinit()

        # The integration of the season's start adds to the cumulative N2O and NO of the
        # nitrification those of the last day before (N2ONITRIF and TNOFLUXD, which SOILNI
        # does not reset): zero in the first run of a session, those of the last day of the run
        # or season before in the others.
        self._integrate()

        # The initial conditions are dated the day before the season starts.
        year, doy = yr_doy(incdat(yrdoy, -1))
        record = self._record(0, 0)
        for code in ("NMNC", "NITC", "NDNC", "NIMC", "AMLC", "NNMNC", "NUCM", "NLCC", "TDNC"):
            record[code] = 0.0
        return {"YEAR": year, "DOY": doy, "DAS": das, **record}

    @soil_kernel
    def rate(
        self,
        yrdoy: int,
        drn: Sequence[float],
        es: float,
        fertdata: FertData,
        imm: Sequence[float],
        litc: Sequence[float],
        mnr: Sequence[float],
        rain: float,
        snow: float,
        srad: float,
        ssomc: Sequence[float],
        st: Sequence[float],
        sw: Sequence[float],
        tmax: float,
        tmin: float,
        unh4: Sequence[float],
        uno3: Sequence[float],
        upflow: Sequence[float],
        xhlai: float,
        tillvals: TillVals | None = None,
        tdfc: float = 0.0,
        tdlno: int = -99,
        floodwat: FloodWat | None = None,
        newco2: Sequence[float] | None = None,
    ) -> None:
        """Compute today's changes of the ammonium, the nitrate and the urea of the layers.

        ``drn`` and ``upflow`` are the drainage and the unsaturated flow of each layer (cm/d),
        ``es`` the evaporation from the soil (mm/d), ``imm`` and ``mnr`` the N that the organic
        matter immobilizes and mineralizes and ``litc`` and ``ssomc`` the carbon of the fresh
        organic matter and of the humus (index 0: the surface). ``unh4`` and ``uno3`` are what
        the crop took up yesterday, kg N/ha. ``tillvals`` holds today's tillage, if the soil is
        tilled today. ``tdlno`` is the layer of the tile drains, if the
        field has them, and ``tdfc`` the flow through them since the start of the season (cm).
        ``floodwat`` holds the flood water of a field with bunds. ``newco2`` is the carbon that
        the decomposition of the organic matter released today as CO2 (kg/ha; index 0: the
        surface), which the DayCent denitrification reads.
        """
        if floodwat is None:
            floodwat = FloodWat()
        flood = floodwat.flood
        floodn = self.floodchem.floodn
        s = self.soilprop
        nlayr = s.nlayr
        n2o = self.n2o
        dul = s.dul
        kg2ppm = s.kg2ppm
        ll = s.ll
        ph = s.ph
        sat = s.sat
        snh4 = self.snh4
        sno3 = self.sno3
        urea = self.urea
        nh4 = self.nh4
        no3 = self.no3

        dlturea = self.dlturea = [0.0] * (NL + 1)
        dltsno3 = self.dltsno3 = [0.0] * (NL + 1)
        dltsnh4 = self.dltsnh4 = [0.0] * (NL + 1)

        for layer in range(1, nlayr + 1):
            # Yesterday's uptake by the crop
            sno3[layer] = r32(r32(sno3[layer]) - r32(uno3[layer]))
            snh4[layer] = r32(r32(snh4[layer]) - r32(unh4[layer]))
            no3[layer] = r32(r32(sno3[layer]) * r32(kg2ppm[layer]))
            nh4[layer] = r32(r32(snh4[layer]) * r32(kg2ppm[layer]))
            self.wtnup = r32(
                r32(self.wtnup) + r32(r32(r32(uno3[layer]) + r32(unh4[layer])) / 10.0)
            )  # g[N]/m2

        # Fertilizer applied today
        if r32(fertdata.fertday) == r32(yrdoy) or r32(fertdata.nactivesr) > 0:
            sumfert = 0.0
            for layer in range(1, nlayr + 1):
                dltsno3[layer] = r32(r32(dltsno3[layer]) + r32(fertdata.addsno3[layer]))
                dltsnh4[layer] = r32(r32(dltsnh4[layer]) + r32(fertdata.addsnh4[layer]))
                dlturea[layer] = r32(r32(dlturea[layer]) + r32(fertdata.addurea[layer]))
                if r32(fertdata.addurea[layer]) > r32(0.0001):
                    # All the urea is taken to have hydrolysed 21 days from now.
                    self.iuon = True
                    self.iuof = yr_doy(incyd_run(yrdoy, 21))[1]
                sumfert = r32(
                    r32(
                        r32(r32(sumfert) + r32(fertdata.addsno3[layer]))
                        + r32(fertdata.addsnh4[layer])
                    )
                    + r32(fertdata.addurea[layer])
                )
            self.cumsumfert = r32(r32(self.cumsumfert) + r32(sumfert))

            # Fertilizer added directly to the flood water
            if r32(flood) > r32(0.0001):
                floodn.dltfnh4 = r32(r32(floodn.dltfnh4) + r32(fertdata.addfnh4))
                floodn.dltfno3 = r32(r32(floodn.dltfno3) + r32(fertdata.addfno3))
                floodn.dltfurea = r32(r32(floodn.dltfurea) + r32(fertdata.addfurea))
                if r32(fertdata.addfurea) > r32(0.0001):
                    self.iuon = True
                    self.iuof = yr_doy(incyd_run(yrdoy, 21))[1]

            self.oxlayr.dailycalc = False
            self.lfd10 = incyd_run(yrdoy, 10)

        # Tillage today: the inorganic N of the layers, with what was added to it today, is
        # mixed down to the tillage depth.
        if (
            tillvals is not None
            and r32(tillvals.ntil) > 0
            and (r32(yrdoy) == r32(tillvals.tildate))
        ):
            mixpct = tillvals.tilmix
            tdep = tillvals.tildep
            soilmix(sno3, dltsno3, 1, s.dlayr, mixpct, nlayr, tdep, s.mixing)
            soilmix(snh4, dltsnh4, 1, s.dlayr, mixpct, nlayr, tdep, s.mixing)
            soilmix(urea, dlturea, 1, s.dlayr, mixpct, nlayr, tdep, s.mixing)

        # The flood N and its exchange with the top layer
        if r32(self.nbund) > 0:
            self.floodchem.rate(
                floodwat,
                FloodSoil(
                    s,
                    yrdoy,
                    sw,
                    sno3,
                    snh4,
                    urea,
                    dltsno3,
                    dltsnh4,
                    dlturea,
                    srad,
                    tmax,
                    tmin,
                    xhlai,
                ),
                self.lfd10,
            )

        # Oxidized layer at the surface of a soil that is not flooded
        if r32(flood) <= 0.0:
            self.oxlayr.rate(
                yrdoy,
                es,
                fertdata.addoxh4,
                fertdata.addoxn3,
                fertdata.addoxu,
                fertdata.fertype,
                fertdata.uninco,
                self.lfd10,
                self.nswitch,
                snh4,
                sno3,
                s,
                srad,
                st,
                sw,
                tmax,
                tmin,
                urea,
                xhlai,
                dltsnh4,
                dltsno3,
                dlturea,
            )

        # On the day set at the application, all the urea left hydrolyses.
        doy = yr_doy(yrdoy)[1]
        if r32(doy) == r32(self.iuof):
            for layer in range(1, nlayr + 1):
                dltsnh4[layer] = r32(r32(dltsnh4[layer]) + r32(urea[layer]))
                dlturea[layer] = r32(r32(dlturea[layer]) - r32(urea[layer]))
            if r32(flood) > r32(0.0001):
                floodn.dltfnh4 = r32(r32(floodn.dltfnh4) + r32(floodn.fldu))
                floodn.dltfurea = r32(r32(floodn.dltfurea) - r32(floodn.fldu))
            self.iuon = False

        # Multiplier of the NO flux after rain, and diffusivity of the gases (DayCent)
        krainno = self.nox_pulse.rate(rain, snow)
        dd0 = daycent_diffusivity(sw, s)

        nnom = 0.0
        self.tnitrify = 0.0
        nitrif = self.nitrif = [0.0] * (NL + 1)
        n2onitrif = self.n2onitrif = [0.0] * (NL + 1)
        self.tnofluxd = 0.0
        noflux = self.noflux = [0.0] * (NL + 1)
        nnoflux = [0.0] * (NL + 1)
        dnoflux = [0.0] * (NL + 1)

        for layer in range(1, nlayr + 1):
            # Water factor
            if r32(sw[layer]) <= r32(dul[layer]):
                # The top layer can dry below the lower limit, to air-dry.
                ad = r32(r32(ll[layer]) * r32(self.swef)) if r32(layer) == 1 else ll[layer]
                wfsom = r32(r32(r32(sw[layer]) - r32(ad)) / r32(r32(dul[layer]) - r32(ad)))
            else:
                # Excess water as a fraction of the maximum excess (at saturation).
                xl = r32(
                    r32(r32(sw[layer]) - r32(dul[layer])) / r32(r32(sat[layer]) - r32(dul[layer]))
                )
                wfsom = r32(1.0 - r32(0.5 * r32(xl)))
            # Under flood water (from the rice model)
            if r32(flood) > 0.0:
                wfsom = 0.75
            wfsom = r32(max(r32(min(r32(wfsom), 1.0)), 0.0))

            # Temperature factor of the hydrolysis of urea
            tfurea = r32(r32(r32(st[layer]) / 40.0) + r32(0.2))
            tfurea = r32(max(r32(min(r32(tfurea), 1.0)), 0.0))

            # Water-filled pore space
            n2o.wfps[layer] = r32(min(1.0, r32(r32(sw[layer]) / r32(s.poros[layer]))))

            # ------------------------------------------------------------------------------
            # Hydrolysis of urea
            if self.iuon:
                # Maximum rate, from the organic carbon and the pH of the layer.
                ak = r32(
                    r32(
                        r32(
                            r32(-r32(1.12))
                            + r32(
                                r32(r32(r32(1.31) * r32(ssomc[layer])) * r32(0.0001))
                                * r32(kg2ppm[layer])
                            )
                        )
                        + r32(r32(0.203) * r32(ph[layer]))
                    )
                    - r32(
                        r32(
                            r32(r32(r32(0.155) * r32(ssomc[layer])) * r32(0.0001))
                            * r32(kg2ppm[layer])
                        )
                        * r32(ph[layer])
                    )
                )
                ak = r32(max(r32(ak), 0.25))

                # If a urease inhibitor is active, the hydrolysis is slower.
                if r32(yrdoy) < r32(fertdata.uiend) and r32(layer) <= r32(fertdata.uilyr):
                    ak = r32(r32(ak) * r32(1.0 - r32(r32(fertdata.uieff) / 100.0)))

                if r32(flood) > 0.0:
                    wfurea = 1.0
                else:
                    wfurea = r32(r32(wfsom) + r32(0.2))
                    wfurea = r32(max(r32(min(r32(wfurea), 1.0)), 0.0))

                uhydr = r32(
                    r32(r32(ak) * r32(min(r32(wfurea), r32(tfurea))))
                    * r32(r32(urea[layer]) + r32(dlturea[layer]))
                )
                uhydr = r32(min(r32(uhydr), r32(r32(urea[layer]) + r32(dlturea[layer]))))

                dlturea[layer] = r32(r32(dlturea[layer]) - r32(uhydr))
                dltsnh4[layer] = r32(r32(dltsnh4[layer]) + r32(uhydr))

            # ------------------------------------------------------------------------------
            # Net mineralization. The top layer takes that of the surface too; what a layer
            # could not immobilize is carried to the next one.
            if r32(layer) == 1:
                nnom = r32(r32(r32(r32(mnr[0]) + r32(mnr[1])) - r32(imm[0])) - r32(imm[1]))
            else:
                nnom = r32(r32(r32(nnom) + r32(mnr[layer])) - r32(imm[layer]))

            if r32(nnom) >= 0.0:
                # Mineralization: the N released goes to the ammonium.
                dltsnh4[layer] = r32(r32(dltsnh4[layer]) + r32(nnom))
                nnom = 0.0
            elif r32(abs(r32(nnom))) > r32(
                r32(r32(snh4[layer]) + r32(dltsnh4[layer])) - r32(self.xmin)
            ):
                # Immobilization of more than the ammonium there is: all of it is taken, and
                # the rest comes from the nitrate.
                nnom_a = -r32(r32(r32(snh4[layer]) - r32(self.xmin)) + r32(dltsnh4[layer]))
                nnom_b = r32(r32(nnom) - r32(nnom_a))

                dltsnh4[layer] = -r32(r32(snh4[layer]) - r32(self.xmin))
                nnom = nnom_b

                sno3_avail = r32(r32(sno3[layer]) + r32(dltsno3[layer]))
                if r32(abs(r32(nnom))) > r32(
                    r32(r32(sno3_avail) + r32(dltsno3[layer])) - r32(self.xmin)
                ):
                    # Not enough nitrate either: what is missing is left for the next layer.
                    dltsno3[layer] = r32(
                        r32(r32(dltsno3[layer]) + r32(self.xmin)) - r32(sno3_avail)
                    )
                    nnom = r32(r32(r32(nnom) + r32(sno3_avail)) - r32(self.xmin))
                else:
                    dltsno3[layer] = r32(r32(dltsno3[layer]) + r32(nnom))
                    nnom = 0.0
            else:
                # Immobilization: the N comes from the ammonium (NNOM is negative).
                dltsnh4[layer] = r32(r32(dltsnh4[layer]) + r32(nnom))
                nnom = 0.0

            # ------------------------------------------------------------------------------
            # Nitrification (Gilmour)
            tkelvin = r32(r32(st[layer]) + 273.0)
            tfactor = precision.exp(r32(r32(r32(-6572) / r32(tkelvin)) + r32(21.4)))
            wfpl = r32(r32(sw[layer]) / r32(sat[layer]))
            if r32(sw[layer]) > r32(dul[layer]):
                wf2 = r32(r32(r32(-2.5) * r32(wfpl)) + r32(2.55))
            elif r32(wfpl) > r32(0.4):
                wf2 = 1.0
            else:
                wf2 = r32(r32(r32(3.15) * r32(wfpl)) - r32(0.1))
            wf2 = r32(max(r32(wf2), 0.0))
            wf2 = r32(min(1.0, r32(wf2)))

            phfact = r32(min(1.0, r32(r32(r32(0.33) * r32(ph[layer])) - r32(1.36))))

            # Under flood water the soil does not nitrify, and the lag starts again.
            if r32(flood) > 0.0:
                phfact = 1.0
                wf2 = 0.0
                self.tfnity[layer] = 0.0

            # The lag of the nitrification, in a field with bunds only
            t2 = r32(max(0.0, r32(r32(self.tfnity[layer]) - 1.0)))
            tlag = r32(r32(0.075) * precision.power(t2, 2))
            tlag = r32(min(r32(tlag), 1.0))
            if r32(self.nbund) <= 0.0:
                tlag = 1.0
            nfac = r32(
                max(
                    0.0,
                    r32(min(1.0, r32(r32(r32(r32(tfactor) * r32(wf2)) * r32(phfact)) * r32(tlag)))),
                )
            )

            # If a nitrification inhibitor is active, the rate is lower.
            if r32(yrdoy) < r32(fertdata.niend) and r32(layer) <= r32(fertdata.nilyr):
                nfac = r32(r32(nfac) * r32(1.0 - r32(r32(fertdata.nieff) / 100.0)))

            nitrifppm = r32(r32(nfac) * r32(nh4[layer]))
            if r32(self.nswitch) == 5:
                nitrif[layer] = 0.0  # Nitrification switched off
            else:
                nitrif[layer] = r32(r32(nitrifppm) / r32(kg2ppm[layer]))  # kg/ha

            if r32(nh4[layer]) <= r32(0.01):
                self.tfnity[layer] = 0.0
            elif r32(sw[layer]) < r32(sat[layer]):
                self.tfnity[layer] = r32(r32(self.tfnity[layer]) + 1.0)

            self.xmin = 0.0
            snh4_avail = r32(
                max(0.0, r32(r32(r32(snh4[layer]) + r32(dltsnh4[layer])) - r32(self.xmin)))
            )
            nitrif[layer] = r32(min(r32(nitrif[layer]), r32(snh4_avail)))
            dltsnh4[layer] = r32(r32(dltsnh4[layer]) - r32(nitrif[layer]))

            # N2O and NO from nitrification
            if r32(nitrif[layer]) > r32(1e-06):
                # N2O is a proportion of the nitrification (original DayCent).
                n2onitrif[layer] = r32(r32(PN2ONITRIF) * r32(nitrif[layer]))
                nitrif_remaining = r32(r32(nitrif[layer]) - r32(n2onitrif[layer]))

                # NO flux; the ratio is halved for agricultural systems.
                self.no_n2o_ratio[layer] = r32(
                    8.0
                    + r32(
                        r32(
                            18.0
                            * r32(
                                precision.atan(
                                    r32(
                                        r32(0.75 * r32(PI))
                                        * r32(r32(10 * r32(dd0[layer])) - r32(1.86))
                                    )
                                )
                            )
                        )
                        / r32(PI)
                    )
                )
                self.no_n2o_ratio[layer] = r32(r32(self.no_n2o_ratio[layer]) * 0.5)
                potential_noflux = r32(
                    r32(r32(self.no_n2o_ratio[layer]) * r32(krainno)) * r32(n2onitrif[layer])
                )

                if r32(potential_noflux) <= r32(nitrif_remaining):
                    nitrif_to_no = potential_noflux
                    nh4_to_no = 0.0
                    nitrif_remaining = r32(r32(nitrif_remaining) - r32(nitrif_to_no))
                else:
                    # All that is left of the nitrification; none is taken from the ammonium.
                    nitrif_to_no = nitrif_remaining
                    nh4_to_no = 0.0
                    nitrif_remaining = 0.0

                nnoflux[layer] = r32(max(r32(r32(nitrif_to_no) + r32(nh4_to_no)), 0.0))
                nitrif[layer] = r32(r32(nitrif[layer]) + r32(nh4_to_no))
            else:
                # Too little to work out gases: it leaves the ammonium and is not added to
                # the nitrate, as in DSSAT-CSM.
                self.no_n2o_ratio[layer] = 0.0
                n2onitrif[layer] = 0.0
                noflux[layer] = 0.0
                nh4_to_no = 0.0
                nitrif_remaining = 0.0

            dltsno3[layer] = r32(r32(dltsno3[layer]) + r32(nitrif_remaining))
            dltsnh4[layer] = r32(r32(dltsnh4[layer]) - r32(nh4_to_no))
            self.tnitrify = r32(r32(self.tnitrify) + r32(nitrif[layer]))

        n2o.nitrif = nitrif
        n2o.n2onitrif = n2onitrif
        n2o.noflux = noflux

        # ----------------------------------------------------------------------------------
        # Denitrification
        # With the denitrification switched off DSSAT-CSM does not call the routine: its
        # results stay as the start of the season left them (zero with the CERES method, and
        # what the DayCent routine kept from the last day it ran with the other).
        if r32(self.nswitch) != 6:
            if self.meghg in ("1", "2"):
                if newco2 is None:
                    newco2 = [0.0] * (NL + 1)
                self.denit_daycent.rate(dd0, newco2, no3, sno3, s, dltsno3, n2o)
            else:
                self.denit.rate(s, litc, no3, ssomc, sno3, st, sw, dltsno3, n2o)
        n2odenit = n2o.n2odenit

        # NO from denitrification: it is taken from the ammonium that is left.
        for layer in range(1, nlayr + 1):
            potential_noflux = r32(
                r32(r32(self.no_n2o_ratio[layer]) * r32(n2odenit[layer]))
                * r32(min(1.0, r32(krainno)))
            )
            snh4_avail = r32(
                max(0.0, r32(r32(r32(snh4[layer]) + r32(dltsnh4[layer])) - r32(self.xmin)))
            )

            if r32(potential_noflux) <= r32(snh4_avail):
                dnoflux[layer] = potential_noflux
                dltsnh4[layer] = r32(r32(dltsnh4[layer]) - r32(potential_noflux))
            else:
                dnoflux[layer] = snh4_avail
                dltsnh4[layer] = r32(r32(dltsnh4[layer]) - r32(snh4_avail))

        # Total NO of the day
        for layer in range(1, nlayr + 1):
            noflux[layer] = r32(r32(nnoflux[layer]) + r32(dnoflux[layer]))
            self.tnofluxd = r32(r32(self.tnofluxd) + r32(noflux[layer]))

        n2o.noflux = noflux

        # Gases that reach the atmosphere
        self.n2oemit.rate(nlayr, dd0, n2o)

        # ----------------------------------------------------------------------------------
        # Movement of urea and nitrate with the water
        self.tleachd = 0.0
        if self.iuon:
            leached, ntiledr = nflux(
                s.adcoef,
                s.bd,
                s.dlayr,
                drn,
                dul,
                upflow,
                nlayr,
                urea,
                UREA,
                sw,
                dlturea,
                tdfc,
                tdlno,
            )
            self.cleach = r32(r32(self.cleach) + r32(leached))
            self.tleachd = r32(r32(self.tleachd) + r32(leached))
            self.cntiledr = r32(r32(self.cntiledr) + r32(ntiledr))

        leached, ntiledr = nflux(
            s.adcoef,
            s.bd,
            s.dlayr,
            drn,
            dul,
            upflow,
            nlayr,
            sno3,
            NITRATE,
            sw,
            dltsno3,
            tdfc,
            tdlno,
        )
        self.cleach = r32(r32(self.cleach) + r32(leached))
        self.tleachd = r32(r32(self.tleachd) + r32(leached))
        self.cntiledr = r32(r32(self.cntiledr) + r32(ntiledr))

        # What the crop finds: today's state with today's changes.
        for layer in range(1, nlayr + 1):
            self.no3_plant[layer] = r32(
                r32(r32(sno3[layer]) + r32(dltsno3[layer])) * r32(kg2ppm[layer])
            )
            self.nh4_plant[layer] = r32(
                r32(r32(snh4[layer]) + r32(dltsnh4[layer])) * r32(kg2ppm[layer])
            )

    @soil_kernel
    def integr(
        self, imm: Sequence[float], mnr: Sequence[float], floodwat: FloodWat | None = None
    ) -> None:
        """Update the ammonium, the nitrate and the urea of the layers.

        ``imm`` and ``mnr`` are today's immobilization and mineralization, for the totals, and
        ``floodwat`` holds the flood water of a field with bunds.
        """
        if r32(self.nbund) > 0:
            self.floodchem.integr(floodwat if floodwat is not None else FloodWat())
        self.oxlayr.integr()
        self._integrate(imm, mnr)

    @soil_kernel
    def _integrate(
        self, imm: Sequence[float] | None = None, mnr: Sequence[float] | None = None
    ) -> None:
        """The integration, also carried out at the start of the season."""
        s = self.soilprop
        nlayr = s.nlayr
        n2o = self.n2o
        for layer in range(1, nlayr + 1):
            self.sno3[layer] = r32(r32(self.sno3[layer]) + r32(self.dltsno3[layer]))
            self.snh4[layer] = r32(r32(self.snh4[layer]) + r32(self.dltsnh4[layer]))
            self.urea[layer] = r32(r32(self.urea[layer]) + r32(self.dlturea[layer]))

            self.no3[layer] = r32(r32(self.sno3[layer]) * r32(s.kg2ppm[layer]))
            self.nh4[layer] = r32(r32(self.snh4[layer]) * r32(s.kg2ppm[layer]))

        self._ncheck()

        # Totals of the profile
        self.tnh4 = 0.0
        self.tno3 = 0.0
        self.turea = 0.0
        self.tn2onitrifd = 0.0
        self.tminern = 0.0
        self.timmobn = 0.0
        for layer in range(1, nlayr + 1):
            self.tnh4 = r32(r32(self.tnh4) + r32(self.snh4[layer]))
            self.tno3 = r32(r32(self.tno3) + r32(self.sno3[layer]))
            self.turea = r32(r32(self.turea) + r32(self.urea[layer]))
            self.tn2onitrifd = r32(r32(self.tn2onitrifd) + r32(self.n2onitrif[layer]))
            if mnr is not None and imm is not None:
                if r32(layer) == 1:
                    self.tminern = r32(r32(mnr[0]) + r32(mnr[1]))
                    self.timmobn = r32(r32(imm[0]) + r32(imm[1]))
                else:
                    self.tminern = r32(r32(self.tminern) + r32(mnr[layer]))
                    self.timmobn = r32(r32(self.timmobn) + r32(imm[layer]))

        self.tnh4no3 = r32(r32(self.tnh4) + r32(self.tno3))

        # Totals of the season
        self.cminern = r32(r32(self.cminern) + r32(self.tminern))
        self.cimmobn = r32(r32(self.cimmobn) + r32(self.timmobn))
        self.cnetminrn = r32(r32(self.cminern) - r32(self.cimmobn))

        self.cnitrify = r32(r32(self.cnitrify) + r32(self.tnitrify))
        self.cn2onitrif = r32(r32(self.cn2onitrif) + r32(self.tn2onitrifd))
        self.cnoflux = r32(r32(self.cnoflux) + r32(self.tnofluxd))

        self.cnuptake = r32(r32(self.wtnup) * 10.0)

        n2o.nitrif = self.nitrif
        n2o.tnitrify = self.tnitrify
        n2o.cnitrify = self.cnitrify

        n2o.n2onitrif = self.n2onitrif
        n2o.tn2onitrifd = self.tn2onitrifd
        n2o.cn2onitrif = self.cn2onitrif

        n2o.noflux = self.noflux
        n2o.tnofluxd = self.tnofluxd
        n2o.cnoflux = self.cnoflux

        self.no3_plant = list(self.no3)
        self.nh4_plant = list(self.nh4)

    @soil_kernel
    def _ncheck(self) -> None:
        """Set to zero the negative values of the state (``NCHECK_inorg``)."""
        for layer in range(1, self.soilprop.nlayr + 1):
            if r32(self.sno3[layer]) < 0.0:
                self.sno3[layer] = 0.0
                self.no3[layer] = 0.0
            if r32(self.snh4[layer]) < 0.0:
                self.snh4[layer] = 0.0
                self.nh4[layer] = 0.0
            self.urea[layer] = r32(max(r32(self.urea[layer]), 0.0))

    def daily_output(self, yrdoy: int, das: int, fertdata: FertData) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``SoilNi.OUT``."""
        year, doy = yr_doy(yrdoy)
        return {
            "YEAR": year,
            "DOY": doy,
            "DAS": das,
            **self._record(nint(fertdata.amtfer), fertdata.napfer),
        }

    def _record(self, napc: int, napfer: int) -> dict[str, float]:
        record: dict[str, float] = {
            "NAPC": napc,
            "NI#M": napfer,
            "NIAD": self.tnh4no3,
            "NITD": self.tno3,
            "NHTD": self.tnh4,
            "NURTD": self.turea,
            "NMNC": self.cminern,
            "NITC": self.cnitrify,
            "NDNC": self.n2o.cnox,
            "NIMC": self.cimmobn,
            "AMLC": self.oxlayr.totaml,
            "NNMNC": self.cnetminrn,
            "NUCM": self.cnuptake,
            "NLCC": self.cleach,
            "TDNC": self.cntiledr,
        }
        n_lyr = min(10, max(4, self.soilprop.nlayr))
        for code, values in (("NI", self.no3), ("NH", self.nh4)):
            for layer in range(1, n_lyr + 1):
                record[f"{code}{layer}D" if layer < 10 else f"{code}10"] = values[layer]
        for layer in range(1, n_lyr + 1):
            record[f"NT{layer}D" if layer < 10 else "NT10"] = r32(self.no3[layer] + self.nh4[layer])
        return record

    def n2o_output(self, yrdoy: int, das: int) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``N2O.OUT``."""
        year, doy = yr_doy(yrdoy)
        return {"YEAR": year, "DOY": doy, "DAS": das, **n2o_output(self.soilprop.nlayr, self.n2o)}

    def summary(self, fertdata: FertData) -> dict[str, float]:
        """Return the end-of-season values of the module in ``Summary.OUT``."""
        return {
            "NI#M": fertdata.napfer,
            "NICM": fertdata.amtfer,
            "NLCM": self.cleach,
            "NIAM": self.tnh4no3,
            "NMINC": self.cnetminrn,
        }
