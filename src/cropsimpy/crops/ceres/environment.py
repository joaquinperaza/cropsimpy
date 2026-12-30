"""Weather and soil inputs to the CERES crop models.

Fortran sources include Plant/plant.for, MZ_CERES.for, SG_CERES.for and RICE.for.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any


@dataclass
class Environment:
    """What the other modules tell the crop on a given day.

    Per-layer values are lists with one item per soil layer, top layer first.
    """

    yrdoy: int
    das: int  # Days from the day before the start of the simulation
    srad: float  # Solar radiation, MJ m-2 d-1
    tmax: float  # deg C
    tmin: float  # deg C
    rain: float  # mm
    co2: float  # vpm
    dayl: float  # Day length, h
    twilen: float  # Day length including civil twilight, h
    snow: float = 0.0  # Snow on the ground, mm
    sw: Sequence[float] = ()  # Soil water, cm3/cm3
    no3: Sequence[float] = ()  # Nitrate, mg N per kg soil
    nh4: Sequence[float] = ()  # Ammonium, mg N per kg soil
    eo: float = 0.0  # Potential evapotranspiration, mm/d
    eop: float = 0.0  # Potential plant transpiration, mm/d
    ep: float = 0.0  # Plant transpiration, mm/d
    et: float = 0.0  # Evapotranspiration, mm/d
    evap: float = 0.0  # Evaporation from the soil and the mulch, mm/d
    trwup: float = 0.0  # Potential root water uptake, cm/d
    ozon7: float = -99.0  # Mean ozone concentration from 9:00 to 16:00, ppb
    yrend: int = -99  # Date on which the season ends, once the management module knows it
    spi_avail: Sequence[float] = ()  # Soil P available for uptake, kg/ha
    hourly: Any = None  # Hourly weather for IXIM photosynthesis
    ski_avail: Sequence[float] = ()  # Soil K available for uptake, kg/ha


@dataclass
class SoilLayers:
    """Properties of the soil layers that the crop needs. One item per layer, top first."""

    dlayr: Sequence[float]  # Thickness, cm
    ds: Sequence[float]  # Depth of the base, cm
    ll: Sequence[float]  # Lower limit, cm3/cm3
    dul: Sequence[float]  # Drained upper limit, cm3/cm3
    sat: Sequence[float]  # Saturation, cm3/cm3
    shf: Sequence[float]  # Root growth (soil hospitality) factor, 0-1
    kg2ppm: Sequence[float]  # Conversion from kg/ha to mg/kg
