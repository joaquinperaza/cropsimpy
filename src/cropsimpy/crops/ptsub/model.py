"""SUBSTOR-Potato daily driver.

Fortran source: ``Plant/SUBSTOR-Potato/PT_SUBSTOR.for``. The roots grow with the thermal time
and the root allocation of the day before, and then the phenology and the growth advance.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial

from cropsimpy.core.fortran import NL, one_based
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.ceres.environment import Environment as CeresEnvironment
from cropsimpy.crops.ceres.environment import SoilLayers
from cropsimpy.crops.ceres.lignin import SenLig, senlig_ceres
from cropsimpy.crops.plantp import PCeres, RootSoilVol
from cropsimpy.crops.ptsub.grosub import grosub
from cropsimpy.crops.ptsub.init import Inputs, initialize
from cropsimpy.crops.ptsub.output import PotatoOutputs
from cropsimpy.crops.ptsub.phenol import phenol
from cropsimpy.crops.ptsub.roots import rootgr


@dataclass
class Environment(CeresEnvironment):
    """Today's CERES inputs and the temperature of the soil, which the sprout follows."""

    st: Sequence[float] = ()  # Soil temperatures (°C), top layer first


class Ptsub(PotatoOutputs):
    """SUBSTOR-Potato, from planting to harvest."""

    def __init__(self, inputs: Inputs, soil: SoilLayers) -> None:
        self.state = s = initialize(inputs)
        self.pest = None  # PT_SUBSTOR has no pest damage
        s.nlayr = len(soil.dlayr)
        self.update_soil(soil)
        self.start_roots()
        # PT_SUBSTOR gives HRes_Ceres no phosphorus: the concentrations stay on zero
        s.pceres = PCeres(RootSoilVol(), inputs.species)
        memory = inputs.senlig if inputs.senlig is not None else SenLig()
        s.senlig = partial(senlig_ceres, memory, s.crop, inputs.species.coefficients)
        self.start_outputs(inputs.growth_report)

    def start_roots(self) -> None:
        """Keep for the season the depth of the soil, the deepest that the roots get."""
        s = self.state
        s.depmax = s.ds[s.nlayr]

    def carry_over(self, old: "Ptsub", season: bool = False) -> None:
        """Keep the saved variables that PT_SUBSTOR does not reset at SEASINIT."""
        s, previous = self.state, old.state
        # PT_ROOTGR sets TRLV when the roots grow and nothing clears it: until the crop has
        # roots, PlantGro.OUT gives the root length that the last potato crop ended with, and
        # it does all the season without the water balance, which PT_ROOTGR needs.
        s.trlv = previous.trlv
        # PT_OPHARV sets YREMRG only where it reads the measurements: another run reports the
        # emergence date of the last crop that did (`cropsimpy.crops.ptsub.opharv.harvest`).
        s.yremrg = previous.yremrg

    def update_soil(self, soil: SoilLayers) -> None:
        """Refresh soil properties after today's change of layer thickness or density."""
        s = self.state
        s.dlayr = one_based(map(f, soil.dlayr))
        s.ds = one_based(map(f, soil.ds))
        s.ll = one_based(map(f, soil.ll))
        s.dul = one_based(map(f, soil.dul))
        s.sat = one_based(map(f, soil.sat))
        s.shf = one_based(map(f, soil.shf))
        s.kg2ppm = one_based(map(f, soil.kg2ppm))

    def rate(self) -> None:
        """Clear yesterday's residues after the soil has received them."""
        s = self.state
        s.senesce_reswt = [0.0] * (NL + 1)
        s.senesce_reslig = [0.0] * (NL + 1)
        s.senesce_rese = [0.0] * (NL + 1)
        s.senesce_resp = [0.0] * (NL + 1)

    def _water_stress(self) -> None:
        """Compute the stress factors of the growth (TURFAC) and the photosynthesis (SWFAC)."""
        s = self.state
        s.swfac = s.turfac = 1.0
        if s.iswwat == "Y" and s.eop > 0.0:
            ep1 = f(s.eop * f(0.1))
            if f(s.trwup / ep1) < s.rwuep1:
                s.turfac = f(f(f(1.0 / s.rwuep1) * s.trwup) / ep1)
            if ep1 >= s.trwup:
                s.swfac = f(s.trwup / ep1)

    def integrate(self, env: Environment) -> None:
        """Advance the roots, the phenology and the growth by one day (INTEGR)."""
        s = self.state
        s.yrdoy, s.das, s.yrend = env.yrdoy, env.das, env.yrend
        s.srad, s.tmax, s.tmin = f(env.srad), f(env.tmax), f(env.tmin)
        s.twilen, s.co2 = f(env.twilen), f(env.co2)
        s.eop, s.trwup = f(env.eop), f(env.trwup)
        s.sw = one_based(map(f, env.sw))
        s.st = one_based(map(f, env.st))
        s.nh4 = one_based(map(f, env.nh4))
        s.no3 = one_based(map(f, env.no3))

        self._water_stress()
        if s.iswwat == "Y" and s.grort > 0.0:
            rootgr(s)
        if s.yrdoy == s.yrplt or s.istage != 5:
            phenol(s)
        if s.istage < 5:
            grosub(s)
        else:
            s.uno3 = [0.0] * (NL + 1)
            s.unh4 = [0.0] * (NL + 1)

    @property
    def mature(self) -> bool:
        """Always false: SUBSTOR reports no maturity date and the management ends the season."""
        return self.state.mdate > 0
