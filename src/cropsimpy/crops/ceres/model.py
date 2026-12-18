"""Soil, weather, senescence and pest interfaces shared by two CERES crops.

Fortran sources: Plant/CERES-Maize/MZ_CERES.for and Plant/CERES-Sorghum/SG_CERES.for.
"""

from typing import Any

from cropsimpy.core.fortran import NL, one_based
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.ceres.environment import Environment, SoilLayers
from cropsimpy.crops.ceres.pest import CeresPest


class CeresModel:
    """Shared parts of the daily driver for maize and sorghum."""

    state: Any
    pest: CeresPest | None

    def update_soil(self, soil: SoilLayers) -> None:
        """Take the properties of the soil layers, which the soil module may change daily."""
        s = self.state
        s.dlayr = one_based(map(f, soil.dlayr))
        s.ds = one_based(map(f, soil.ds))
        s.ll = one_based(map(f, soil.ll))
        s.dul = one_based(map(f, soil.dul))
        s.sat = one_based(map(f, soil.sat))
        s.shf = one_based(map(f, soil.shf))
        s.kg2ppm = one_based(map(f, soil.kg2ppm))

    def _take(self, env: Environment) -> None:
        s = self.state
        s.yrdoy = env.yrdoy
        s.das = env.das
        s.srad = f(env.srad)
        s.tmax = f(env.tmax)
        s.tmin = f(env.tmin)
        s.co2 = f(env.co2)
        s.ozon7 = f(env.ozon7)
        s.dayl = f(env.dayl)
        s.twilen = f(env.twilen)
        s.snow = f(env.snow)
        s.sw = one_based(map(f, env.sw))
        s.no3 = one_based(map(f, env.no3))
        s.nh4 = one_based(map(f, env.nh4))
        s.eop = f(env.eop)
        s.trwup = f(env.trwup)
        s.yrend = env.yrend
        if env.spi_avail:
            s.spi_avail = one_based(map(f, env.spi_avail))
        if env.ski_avail:
            s.ski_avail = one_based(map(f, env.ski_avail))

    def rate(self) -> None:
        """Clear yesterday's senesced matter in the ``RATE`` phase.

        The driver (``PLANT``) sets the senesced matter to zero when the day starts, once the
        soil has taken it. The two phases of Generic-Pest run together in ``integrate``.
        """
        s = self.state
        s.senesce_reswt = [0.0] * (NL + 1)
        s.senesce_reslig = [0.0] * (NL + 1)
        s.senesce_rese = [0.0] * (NL + 1)
        s.senesce_resp = [0.0] * (NL + 1)

    def pest_output(self, yrdoy: int, das: int) -> dict[str, float]:
        """Return the Pest.OUT row, including the days before planting."""
        assert self.pest is not None
        return self.pest.output(self.state, yrdoy, das)

    @property
    def mature(self) -> bool:
        """True once the crop has reached maturity or has failed."""
        return self.state.mdate > 0
