"""Infiltration: the water that enters the soil moves down, layer by layer.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/SoilWater/INFIL.for`` (``INFIL``).
"""

from collections.abc import Sequence

from cropsimpy.core.fortran import NL
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel


@soil_kernel
def infil(
    dlayr: Sequence[float],
    ds: Sequence[float],
    dul: Sequence[float],
    nlayr: int,
    pinf: float,
    sat: Sequence[float],
    sw: Sequence[float],
    swcn: Sequence[float],
    swcon: float,
    actwtd: float,
) -> tuple[float, list[float], float, list[float]]:
    """Distribute the infiltration ``pinf`` (cm) through the profile.

    Returns the drainage out of the profile (mm), the drainage out of each layer (cm), the water
    that the profile could not take (cm) and the change of water content of each layer.
    """
    drn = [0.0] * (NL + 1)
    swdelts = [0.0] * (NL + 1)
    swtemp = list(sw)
    excs = 0.0
    tmpexcs = 0.0

    for layer in range(1, nlayr + 1):
        hold = r32(r32(r32(sat[layer]) - r32(swtemp[layer])) * r32(dlayr[layer]))
        if r32(pinf) > r32(0.0001) and r32(pinf) > r32(hold):
            # The layer cannot hold all the water that comes in: it drains at the rate of the
            # saturated layer.
            if r32(ds[layer]) > r32(actwtd) > 0.0:
                # No drainage out of a layer that lies below the water table.
                drn[layer] = 0.0
                drcm = 0.0
            else:
                if r32(layer) == 1:
                    drcm = r32(
                        r32(r32(r32(0.9) * r32(swcon)) * r32(r32(sat[layer]) - r32(dul[layer])))
                        * r32(dlayr[layer])
                    )
                else:
                    drcm = r32(
                        r32(r32(swcon) * r32(r32(sat[layer]) - r32(dul[layer]))) * r32(dlayr[layer])
                    )
                drn[layer] = r32(r32(r32(pinf) - r32(hold)) + r32(drcm))
                if r32(swcn[layer]) > 0.0 and r32(drn[layer]) > r32(r32(swcn[layer]) * 24.0):
                    drn[layer] = r32(r32(swcn[layer]) * 24.0)
                    drcm = r32(r32(r32(drn[layer]) + r32(hold)) - r32(pinf))

            swtemp[layer] = r32(
                r32(swtemp[layer]) + r32(r32(r32(pinf) - r32(drn[layer])) / r32(dlayr[layer]))
            )
            if r32(swtemp[layer]) > r32(sat[layer]):
                tmpexcs = r32(r32(r32(swtemp[layer]) - r32(sat[layer])) * r32(dlayr[layer]))
                swtemp[layer] = sat[layer]
                if r32(layer) == 1 and r32(tmpexcs) > 0.0:
                    excs = r32(r32(excs) + r32(tmpexcs))
                if r32(layer) > 1:
                    # The excess is put back in the layers above, and what does not fit in
                    # them returns to the surface.
                    for lk in range(layer - 1, 0, -1):
                        if r32(tmpexcs) < r32(0.0001):
                            break
                        hold = r32(
                            min(
                                r32(r32(r32(sat[lk]) - r32(swtemp[lk])) * r32(dlayr[lk])),
                                r32(tmpexcs),
                            )
                        )
                        swtemp[lk] = r32(r32(swtemp[lk]) + r32(r32(hold) / r32(dlayr[lk])))
                        drn[lk] = r32(max(r32(r32(drn[lk]) - r32(tmpexcs)), 0.0))
                        tmpexcs = r32(r32(tmpexcs) - r32(hold))
                        if r32(lk) == 1 and r32(tmpexcs) > 0.0:
                            excs = r32(r32(excs) + r32(tmpexcs))
            pinf = drn[layer]
        else:
            swtemp[layer] = r32(r32(swtemp[layer]) + r32(r32(pinf) / r32(dlayr[layer])))
            if (
                r32(swtemp[layer]) >= r32(r32(dul[layer]) + r32(0.003))
                and r32(ds[layer]) < r32(actwtd)
                and (r32(actwtd) > 0.0)
            ):
                # The layer is wetter than its drained upper limit: part of the excess drains.
                if r32(layer) == 1:
                    drcm = r32(
                        r32(r32(r32(0.9) * r32(r32(swtemp[layer]) - r32(dul[layer]))) * r32(swcon))
                        * r32(dlayr[layer])
                    )
                else:
                    drcm = r32(
                        r32(r32(r32(swtemp[layer]) - r32(dul[layer])) * r32(swcon))
                        * r32(dlayr[layer])
                    )
                drn[layer] = drcm
                if r32(swcn[layer]) > 0.0 and r32(drn[layer]) > r32(r32(swcn[layer]) * 24.0):
                    drn[layer] = r32(r32(swcn[layer]) * 24.0)
                    drcm = drn[layer]
                swtemp[layer] = r32(r32(swtemp[layer]) - r32(r32(drcm) / r32(dlayr[layer])))
                pinf = drcm
            else:
                pinf = 0.0
                drn[layer] = 0.0

    drain = r32(r32(pinf) * 10.0)
    for layer in range(1, nlayr + 1):
        swdelts[layer] = r32(r32(swtemp[layer]) - r32(sw[layer]))
    return drain, drn, excs, swdelts
