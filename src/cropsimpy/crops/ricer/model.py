"""CERES-Rice daily driver.

Fortran source: Plant/CERES-Rice/RICE.for. Roots grow with yesterday's thermal
time and root allocation, before phenology and above-ground growth advance.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial

from cropsimpy.core.fortran import NL, one_based
from cropsimpy.core.fortran import single as r
from cropsimpy.crops.ceres.environment import Environment as CeresEnvironment
from cropsimpy.crops.ceres.environment import SoilLayers
from cropsimpy.crops.ceres.lignin import SenLig, senlig_ceres
from cropsimpy.crops.plantp import PCeres, RootSoilVol
from cropsimpy.crops.ricer.development import DevelopmentDay, develop, water_stress
from cropsimpy.crops.ricer.grosub import grosub, grosub_seasinit
from cropsimpy.crops.ricer.init import Inputs, initialize
from cropsimpy.crops.ricer.output import RiceOutputs
from cropsimpy.crops.ricer.roots import rootgr, rootgr_seasinit
from cropsimpy.soil.floodn import FloodN


@dataclass
class Environment(CeresEnvironment):
    """Today's CERES inputs and the flood-water state shared with the soil."""

    st: Sequence[float] = ()  # Soil temperatures (°C), top layer first
    flood: float = 0.0  # Flood depth (mm)
    bunded: bool = False
    floodn: FloodN | None = None  # Mutated in place by the crop and soil


class Ricer(RiceOutputs):
    """CERES-Rice, from sowing or transplanting to harvest."""

    def __init__(self, inputs: Inputs, soil: SoilLayers, *, defer_seasinit: bool = False) -> None:
        self.state = s = initialize(inputs)
        self.pest = None
        self.iswpho = inputs.iswpho
        s.nlayr = len(soil.dlayr)
        self.update_soil(soil)
        # The stock RICER switches disable plant P and K (`seasinit`). HRes_Ceres
        # still reads the plant P concentrations at the end of the season.
        s.pceres = PCeres(RootSoilVol(), inputs.species)
        memory = inputs.senlig if inputs.senlig is not None else SenLig()
        s.senlig = partial(senlig_ceres, memory, s.crop, inputs.species.coefficients)
        # Restore the seasonal state before carry_over reinstates the original
        # root geometry and saved values from the previous run.
        rootgr_seasinit(s)
        grosub_seasinit(s)
        self.start_outputs(inputs.growth_report)
        if not defer_seasinit:
            self.seasinit()

    def seasinit(self) -> None:
        """RI_GROSUB calls SenLig_Ceres on SEASINIT, after weather and soil."""
        s = self.state
        if self.iswpho != "N":
            # IPSIM does not let a rice crop ask for phosphorus, but a rotation keeps the
            # switch of its first crop: RootSoilVol stops, since RICER048.SPE has no *PHOSP
            s.pceres.rootsoilvol.seasinit(self.iswpho, s.pltpop, s.pltpop, 0.0, s.pceres.species)
            raise ValueError("cropsimpy does not simulate the phosphorus of CERES-Rice")
        lignin = s.senlig("PLIGLF", "PLIGRT")
        s.pliglf = lignin["PLIGLF"]
        s.pligrt = lignin["PLIGRT"]

    def start_roots(self) -> None:
        """Keep for the season the thickness of the layers and their depth as they are now.

        RI_ROOTGR takes them when the season starts, after SOILDYN has set the layers again:
        without the puddling and the compaction of the season before. The other properties
        reach it every day (`update_soil`).
        """
        s = self.state
        s.root_dlayr = s.dlayr.copy()
        s.depmax = s.ds[s.nlayr]

    def carry_over(self, old: "Ricer", season: bool = False) -> None:
        """Keep the saved variables that RICE does not reset at SEASINIT."""
        s = self.state
        previous = old.state
        s.p3 = previous.p3
        s.p4 = previous.p4
        # RI_PHENOL computes P8, the thermal time of the germination, on the day that a sown
        # seed germinates (TRNSPL_PHENOL, on the day of a transplanting) and nothing sets it
        # when a run starts. A pregerminated crop (PLME = P) starts with its thermal time less
        # P8 (RI_Phenol.for:216): that of the last rice crop of the process, and none (0) when
        # it is the first.
        s.p8 = previous.p8
        s.isdate = previous.isdate
        # RI_OPHARV sets YREMRG only where it reads the measurements: another run reports the
        # emergence date of the last crop that did (`cropsimpy.crops.ricer.opharv.harvest`).
        s.yremrg = previous.yremrg
        # RI_PHENOL sets TSGRWT, the mean temperature of the grain filling, when it ends. A
        # crop that does not germinate goes to maturity without it: RI_GROSUB sizes its grain
        # (GSIZE, SKERWT) with that of the last crop that filled grain.
        s.tsgrwt = previous.tsgrwt
        # RI_GROSUB sets SKERWT when the grain filling starts and ends, and nothing clears it:
        # RI_OPHARV reports the grain weight of the last crop, and the seed rate that it
        # derives from it (DWAP), for a season that ends before its own crop fills any grain.
        s.skerwt = previous.skerwt
        s.root_l1 = previous.root_l1
        s.till_b = previous.till_b
        s.ti = previous.ti
        # RI_GROSUB computes the factors of the leaf senescence (SLFW, SLFT, SLFN) at the end
        # of each day of growth and nothing sets them when a run starts. RI_TILLSUB reads
        # them before that, for the tillers that die after the panicle initiation
        # (RI_Tillsub.for:119): seedlings transplanted past it have, on their first day, the
        # factors of the last day of the last rice crop of the process, and none (0, which
        # leaves them no tiller that day) when they are the first.
        s.slfw, s.slft, s.slfn = previous.slfw, previous.slft, previous.slfn
        # RI_OPGROW computes PCNL, the N concentration of the leaves, for PlantN.OUT, and prints
        # it in PlantGro.OUT also when the nitrogen is not simulated: that of the last line of
        # the last rice crop with the nitrogen balance.
        s.pcnl = previous.pcnl
        # TCARB1, the assimilate that the tillers left the day before, is zero through the
        # days before the panicle initiation and the assimilate of the day while the main
        # culm fills its grain (RI_Grosub.for:839, 899, 947). The same seedlings add it to
        # their leaf and their stem on their first day (lines 842-847).
        s.tcarb1 = previous.tcarb1
        # CALCSHK, with the method of Salaam (SHME = 2 of the species file), starts the shock of
        # the transplanting (SHOCK, SHOCKLAI) and its last date (LYRDOY) on that day, and takes
        # the thermal time of each day from them until they end, of any crop: a sown rice has
        # what was left of the shock of the last one, if its season ended before.
        s.shock, s.shockd, s.shocklai = previous.shock, previous.shockd, previous.shocklai
        s.lyrdoy = previous.lyrdoy
        # RI_PHENOL computes TNSOIL, the soil temperature of the night, on the days that are not
        # below TBASE. Seedlings transplanted past the panicle initiation on one that is add to
        # CUMTMP that of the last rice crop, and none (0) when they are the first.
        s.tnsoil = previous.tnsoil

    def update_soil(self, soil: SoilLayers) -> None:
        """Refresh soil properties after today's change of layer thickness or density."""
        s = self.state
        s.dlayr = one_based(map(r, soil.dlayr))
        s.ds = one_based(map(r, soil.ds))
        s.ll = one_based(map(r, soil.ll))
        s.dul = one_based(map(r, soil.dul))
        s.sat = one_based(map(r, soil.sat))
        s.shf = one_based(map(r, soil.shf))
        s.kg2ppm = one_based(map(r, soil.kg2ppm))

    def rate(self) -> None:
        """Clear yesterday's residues after the soil has received them."""
        s = self.state
        s.senesce_reswt = [0.0] * (NL + 1)
        s.senesce_reslig = [0.0] * (NL + 1)
        s.senesce_rese = [0.0] * (NL + 1)
        s.senesce_resp = [0.0] * (NL + 1)

    def integrate(self, env: Environment) -> None:
        """Advance roots, phenology and biomass once (RICE, INTEGR)."""
        s = self.state
        s.yrdoy, s.das, s.yrend = env.yrdoy, env.das, env.yrend
        s.srad, s.tmax, s.tmin = r(env.srad), r(env.tmax), r(env.tmin)
        s.co2, s.ozon7 = r(env.co2), r(env.ozon7)
        s.sw = one_based(map(r, env.sw))
        s.st = one_based(map(r, env.st))
        s.nh4 = one_based(map(r, env.nh4))
        s.no3 = one_based(map(r, env.no3))
        s.flood = r(env.flood)
        if env.floodn is not None:
            s.floodn = env.floodn
        s.unh4 = [0.0] * (NL + 1)
        s.uno3 = [0.0] * (NL + 1)
        s.puptake = [0.0] * (NL + 1)
        s.kuptake = [0.0] * (NL + 1)

        day = DevelopmentDay(
            s.yrdoy, s.tmax, s.tmin, s.srad, r(env.dayl), r(env.twilen),
            s.leafno, s.biomas, s.lai, s.tilno, s.tgrogrn, s.agefac, s.nstres,
            r(env.eop), r(env.trwup), s.flood, env.bunded,
        )  # fmt: skip
        if s.iswwat == "Y":
            water_stress(s, day)
            rootgr(s)
        develop(s, day, dlayr=s.dlayr, sw=s.sw, ll=s.ll)
        grosub(s)
        s.floodn.ndat = s.ndat
        s.xlai = s.lai
        s.topwt = r(s.biomas * s.plants)
        s.yield_ = s.dyield

    @property
    def mature(self) -> bool:
        """True once the crop has matured or failed."""
        return self.state.mdate > 0
