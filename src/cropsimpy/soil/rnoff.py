"""Runoff by the curve number method of the Soil Conservation Service.

Fortran source: ``Soil/SoilWater/RNOFF.for`` (``RNOFF``).
"""

from collections.abc import Sequence

from cropsimpy.soil.mulch import Mulch

MAXIABS = 0.6  # Largest initial abstraction ratio, reached under a full mulch cover


def rnoff(
    cn: float,
    ll: Sequence[float],
    meinf: str,
    mulch: Mulch,
    sat: Sequence[float],
    sw: Sequence[float],
    watavl: float,
    pmfraction: float = 0.0,
) -> float:
    """Return today's runoff (mm) of the water available for infiltration ``watavl`` (mm).

    ``pmfraction`` is the fraction of the surface under a plastic mulch, from which all the
    water runs off.
    """
    smx = 254.0 * (100.0 / cn - 1.0)

    # Initial abstraction ratio: runoff is related to the average water content of the top
    # two layers of soil.
    swabi = 0.15 * (
        (sat[1] - sw[1]) / (sat[1] - ll[1] * 0.5) + (sat[2] - sw[2]) / (sat[2] - ll[2] * 0.5)
    )
    swabi = max(0.0, swabi)

    if meinf in ("R", "S", "M"):
        # Mulch increases the initial abstraction.
        iabs = swabi + (MAXIABS - swabi) * mulch.mulchcover
        iabs = max(swabi, iabs)
    else:
        iabs = swabi

    pb = watavl - iabs * smx

    if watavl > 0.001:
        runoff = pb**2 / (watavl + (1.0 - iabs) * smx) if pb > 0 else 0.0
    else:
        runoff = 0.0

    if pmfraction > 1.0e-6:
        runoff = watavl * pmfraction + runoff * (1 - pmfraction)
    return runoff
