"""Snow on the ground.

DSSAT-CSM keeps track of snow even when the soil water balance is switched off, because winter
crops respond to it.

Fortran source: ``Soil/SoilWater/WBSUBS.for`` (``SNOWFALL``) and the call in
``Soil/SoilWater/WATBAL.for``.
"""


def snowfall(snow: float, tmax: float, rain: float) -> tuple[float, float]:
    """Update the snow pack for one day.

    Returns the new amount of snow (mm of water) and the water that reaches the soil today (mm):
    rain plus snow melt, or nothing if the precipitation falls as snow.
    """
    if tmax > 1.0 and snow <= 0.0:
        return snow, rain  # No snow on the ground and too warm for any to fall.
    if tmax > 1.0:
        melt = min(tmax + rain * 0.4, snow)
        snow -= melt
        watavl = rain + melt
    else:
        snow += rain
        watavl = 0.0
    if snow < 0.001:
        snow = 0.0
    return snow, watavl
