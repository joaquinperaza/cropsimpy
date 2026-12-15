"""Drainage of the water held above the drained upper limit on a day without infiltration.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/SoilWater/SATFLO.for`` (``SATFLO``).
"""

from collections.abc import Sequence

from cropsimpy.core.fortran import NL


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
        if swtemp[layer] >= dul[layer] + 0.003:
            drmx[layer] = (swtemp[layer] - dul[layer]) * swcon * dlayr[layer]
            drmx[layer] = max(0.0, drmx[layer])

        if layer == 1:
            drn[layer] = drmx[layer]
        else:
            # A layer below its drained upper limit keeps part of what comes from above.
            hold = 0.0
            if swtemp[layer] < dul[layer]:
                hold = (dul[layer] - swtemp[layer]) * dlayr[layer]
            drn[layer] = max(drn[layer - 1] + drmx[layer] - hold, 0.0)

        if swcn[layer] > 0.0 and drn[layer] > swcn[layer] * 24.0:
            drn[layer] = swcn[layer] * 24.0

    # From the bottom up, so that a layer that cannot drain fast enough backs up the water
    # into the layers above it.
    for layer in range(nlayr, 1, -1):
        swtemp[layer] = swtemp[layer] + (drn[layer - 1] - drn[layer]) / dlayr[layer]
        oversat = (swtemp[layer] - sat[layer]) * dlayr[layer]
        if oversat > 0.0:
            if oversat > drn[layer - 1]:
                swtemp[layer] = swtemp[layer] - drn[layer - 1] / dlayr[layer]
                drn[layer - 1] = 0.0
            else:
                swtemp[layer] = sat[layer]
                drn[layer - 1] = drn[layer - 1] - oversat

    swtemp[1] = swtemp[1] - drn[1] / dlayr[1]
    drain = drn[nlayr] * 10.0
    for layer in range(1, nlayr + 1):
        swdelts[layer] = swtemp[layer] - sw[layer]
    return drain, drn, swdelts
