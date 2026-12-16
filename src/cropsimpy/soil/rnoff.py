"""Runoff by the curve number method of the Soil Conservation Service.

Fortran source: ``Soil/SoilWater/RNOFF.for`` (``RNOFF``).
"""

from collections.abc import Sequence

from cropsimpy.core import precision
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel
from cropsimpy.soil.mulch import Mulch

MAXIABS = 0.6  # Largest initial abstraction ratio, reached under a full mulch cover


@soil_kernel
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
    smx = r32(254.0 * r32(r32(100.0 / r32(cn)) - 1.0))

    # Initial abstraction ratio: runoff is related to the average water content of the top
    # two layers of soil.
    swabi = r32(
        r32(0.15)
        * r32(
            r32(r32(r32(sat[1]) - r32(sw[1])) / r32(r32(sat[1]) - r32(r32(ll[1]) * 0.5)))
            + r32(r32(r32(sat[2]) - r32(sw[2])) / r32(r32(sat[2]) - r32(r32(ll[2]) * 0.5)))
        )
    )
    swabi = r32(max(0.0, r32(swabi)))

    if meinf in ("R", "S", "M"):
        # Mulch increases the initial abstraction.
        iabs = r32(r32(swabi) + r32(r32(r32(MAXIABS) - r32(swabi)) * r32(mulch.mulchcover)))
        iabs = r32(max(r32(swabi), r32(iabs)))
    else:
        iabs = swabi

    pb = r32(r32(watavl) - r32(r32(iabs) * r32(smx)))

    if r32(watavl) > r32(0.001):
        runoff = (
            r32(precision.power(pb, 2) / r32(r32(watavl) + r32(r32(1.0 - r32(iabs)) * r32(smx))))
            if r32(pb) > 0
            else 0.0
        )
    else:
        runoff = 0.0

    if r32(pmfraction) > r32(1e-06):
        runoff = r32(
            r32(r32(watavl) * r32(pmfraction)) + r32(r32(runoff) * r32(1 - r32(pmfraction)))
        )
    return runoff
