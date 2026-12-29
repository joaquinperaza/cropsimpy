"""Potential development of CERES-Sorghum from observed daily weather.

Fortran sources: Plant/CERES-Sorghum/SG_CERES.for, SG_PHENOL.for,
SG_GROSUB.for and Weather/WEATHR.for.
"""

from dataclasses import dataclass
from datetime import timedelta

from cropsimpy.core.dates import from_yrdoy, timdif, to_yrdoy
from cropsimpy.crops.ceres.environment import Environment, SoilLayers
from cropsimpy.crops.ceres.inputs import Inputs
from cropsimpy.crops.sgcer.init import init
from cropsimpy.crops.sgcer.model import Sgcer
from cropsimpy.crops.sgcer.nitrogen import nfact_seasinit
from cropsimpy.crops.sgcer.phenol import phenol_seasinit
from cropsimpy.crops.sgcer.state import State
from cropsimpy.weather import Weather
from cropsimpy.weather._real import daylen_real, twilight_real
from cropsimpy.weather.co2 import standard_co2


@dataclass(frozen=True)
class PhenologyDay:
    """Daily developmental stage, leaf number and thermal time."""

    yrdoy: int  # Year times 1000 plus day of year
    istage: int  # Internal stage after SG_PHENOL
    gstd: int  # Stage reported in PlantGro.OUT, zero before the first full leaf
    xn: float  # Leaf number (L#SD)
    dtt: float  # Daily thermal time (DTTD), degree days


@dataclass(frozen=True)
class PhenologyResult:
    """Stage dates and daily development, with -99 for dates not reached."""

    stgdoy: tuple[int, ...]  # One-based stage dates, in YRDOY
    isdate: int  # Anthesis date, in YRDOY
    mdate: int  # Maturity or crop failure date, in YRDOY
    cropstatus: int  # 1 at maturity, 12 on emergence failure, -99 while developing
    daily: tuple[PhenologyDay, ...]  # Planting through the final day, inclusive


def initialize(inputs: Inputs) -> State:
    """Initialize the coefficients and development state of a new sorghum run."""
    state = State()
    init(state, inputs)
    phenol_seasinit(state)
    nfact_seasinit(state)
    return state


def potential_phenology(inputs: Inputs, weather: Weather) -> PhenologyResult:
    """Run potential sorghum development from a fixed planting date and observed weather.

    Supply daily solar radiation and maximum and minimum temperature from planting
    onward. This calculation assumes no snow cover, no pests and no water or nutrient
    stress: inputs with one of those switches on, or without a fixed planting date
    (automatic planting), are a ``ValueError``; `cropsimpy.core.simulation.simulate` runs
    them with the soil and the management. It uses the standard monthly CO2 series. Daily growth determines
    leaf appearance and whether zero photosynthesis cuts grain filling short.
    The result contains stage dates and leaf appearance through maturity,
    emergence failure or the last weather record. Unreached dates stay at -99.

    The dates in `stgdoy` include sowing (7), germination (8), emergence (9),
    end of the juvenile period (1), panicle initiation (2), end of leaf growth (3),
    anthesis (16), start of grain filling (4) and maturity (6).
    """
    if any(
        flag != "N"
        for flag in (inputs.iswwat, inputs.iswnit, inputs.iswpho, inputs.iswpot, inputs.iswdis)
    ):
        # A crop with water, nutrients or pests needs the soil and the management of the
        # whole simulation: `cropsimpy.core.simulation.simulate` runs it.
        raise ValueError(
            "Potential sorghum phenology takes inputs with water, nutrient and pest "
            "simulation off: use cropsimpy.core.simulation.simulate for a coupled run"
        )
    if inputs.yrplt <= 0 or inputs.yrplt < inputs.yrsim:
        # Automatic planting gives no date (-99): AUTPLT finds it from the soil, in `simulate`.
        raise ValueError("Supply a fixed planting date on or after the start of the simulation")
    date = from_yrdoy(inputs.yrplt)
    if to_yrdoy(date) != inputs.yrplt:
        raise ValueError("Supply a valid planting date as YYYYDDD")
    last = weather.last_date
    if last is None or last < date:
        raise ValueError("Weather data must include the planting date")
    # With water and nutrients switched off there are no soil layers to supply.
    soil = SoilLayers(dlayr=(), ds=(), ll=(), dul=(), sat=(), shf=(), kg2ppm=())
    crop = Sgcer(inputs, soil)
    s = crop.state
    co2 = standard_co2()
    daily = []
    while date <= last:
        try:
            record = weather.day(date)
        except KeyError:
            raise ValueError(f"Missing weather on {date}") from None
        if record.srad is None or record.tmax is None or record.tmin is None:
            raise ValueError(f"SRAD, TMAX and TMIN are required on {date}")
        yrdoy = to_yrdoy(date)
        doy = yrdoy % 1000
        env = Environment(
            yrdoy=yrdoy,
            das=timdif(s.yrsim, yrdoy) + 1,
            srad=record.srad,
            tmax=record.tmax,
            tmin=record.tmin,
            rain=record.rain or 0.0,
            co2=co2.on(yrdoy),
            dayl=daylen_real(doy, weather.lat)[0],
            twilen=twilight_real(doy, weather.lat),
        )
        crop.integrate(env)
        gstd = s.istage if s.leafno > 0 else 0
        daily.append(PhenologyDay(s.yrdoy, s.istage, gstd, s.xn, s.dtt))
        if s.mdate != -99:
            break
        date += timedelta(days=1)
    return PhenologyResult(tuple(s.stgdoy), s.isdate, s.mdate, s.cropstatus, tuple(daily))
