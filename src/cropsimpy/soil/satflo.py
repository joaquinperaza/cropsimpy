"""Drainage of the water held above the drained upper limit on a day without infiltration.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/SoilWater/SATFLO.for`` (``SATFLO``).
"""

from collections.abc import Sequence

from cropsimpy.core.fortran import NL
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel


@soil_kernel
def satflo(
    dlayr: Sequence[float],
    dul: Sequence[float],
    nlayr: int,
    sat: Sequence[float],
    sw: Sequence[float],
    swcn: Sequence[float],
    swcon: float,
) -> tuple[float, list[float], list[float]]:
    """Return the drainage out of the profile (mm), the drainage out of each layer (cm) and
    the change of water content of each layer.
    """
    drn = [0.0] * (NL + 1)
    drmx = [0.0] * (NL + 1)
    swdelts = [0.0] * (NL + 1)
    swtemp = list(sw)

    for layer in range(1, nlayr + 1):
        drn[layer] = 0.0
        drmx[layer] = 0.0
        if r32(swtemp[layer]) >= r32(r32(dul[layer]) + r32(0.003)):
            drmx[layer] = r32(
                r32(r32(r32(swtemp[layer]) - r32(dul[layer])) * r32(swcon)) * r32(dlayr[layer])
            )
            drmx[layer] = r32(max(0.0, r32(drmx[layer])))

        if r32(layer) == 1:
            drn[layer] = drmx[layer]
        else:
            # A layer below its drained upper limit keeps part of what comes from above.
            hold = 0.0
            if r32(swtemp[layer]) < r32(dul[layer]):
                hold = r32(r32(r32(dul[layer]) - r32(swtemp[layer])) * r32(dlayr[layer]))
            drn[layer] = r32(max(r32(r32(r32(drn[layer - 1]) + r32(drmx[layer])) - r32(hold)), 0.0))

        if r32(swcn[layer]) > 0.0 and r32(drn[layer]) > r32(r32(swcn[layer]) * 24.0):
            drn[layer] = r32(r32(swcn[layer]) * 24.0)

    # From the bottom up, so that a layer that cannot drain fast enough backs up the water
    # into the layers above it.
    for layer in range(nlayr, 1, -1):
        swtemp[layer] = r32(
            r32(swtemp[layer]) + r32(r32(r32(drn[layer - 1]) - r32(drn[layer])) / r32(dlayr[layer]))
        )
        oversat = r32(r32(r32(swtemp[layer]) - r32(sat[layer])) * r32(dlayr[layer]))
        if r32(oversat) > 0.0:
            if r32(oversat) > r32(drn[layer - 1]):
                swtemp[layer] = r32(
                    r32(swtemp[layer]) - r32(r32(drn[layer - 1]) / r32(dlayr[layer]))
                )
                drn[r32(r32(layer) - 1)] = 0.0
            else:
                swtemp[layer] = sat[layer]
                drn[r32(r32(layer) - 1)] = r32(r32(drn[layer - 1]) - r32(oversat))

    swtemp[1] = r32(r32(swtemp[1]) - r32(r32(drn[1]) / r32(dlayr[1])))
    drain = r32(r32(drn[nlayr]) * 10.0)
    for layer in range(1, nlayr + 1):
        swdelts[layer] = r32(r32(swtemp[layer]) - r32(sw[layer]))
    return drain, drn, swdelts
