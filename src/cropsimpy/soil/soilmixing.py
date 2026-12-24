"""Mixing of the soil by tillage (DSSAT-CSM ``SoilMixing`` and ``SoilMix``).

A tillage operation mixes a part (its mixing efficiency) of what the layers hold down to the
tillage depth: that part is pooled and given back to the layers in proportion to their
thickness. Every soil module calls these routines for its own state variables, as amounts per
layer: the water, the sand, silt and clay, the organic matter and the inorganic nitrogen.

Arrays keep their Fortran indices: layer 1 is the top layer.

Fortran source: ``Soil/SoilUtilities/SoilMixing.for`` (``SoilMixing`` and, of the module
``ModSoilMix``, ``SoilMix_1D``; ``SoilMix_2D`` does the same with one column of a
two-dimensional array).
"""

from collections.abc import Sequence

from cropsimpy.core.fortran import NL
from cropsimpy.core.precision import rounded as r32


class MixingMemory:
    """What ``SoilMixing`` keeps from one call to the next (``SAVE``).

    The number of layers within the tillage depth is set only when the depth lies within the
    profile. When it is deeper, the routine uses the number of its previous call, whichever
    module made it and whatever its depth was; before any call it is zero, and no layer is
    changed. One memory is shared by all the modules of a simulation, as in DSSAT-CSM.
    """

    def __init__(self) -> None:
        self.nlayrt = 0


def soilmixing(
    dlayr: Sequence[float],
    mixpct: float,
    nlayr: int,
    tdep: float,
    value_in: Sequence[float],
    memory: MixingMemory | None = None,
) -> list[float]:
    """Return the amounts of the layers after mixing the soil down to ``tdep`` (cm).

    ``dlayr`` is the thickness of the layers (cm), ``mixpct`` the part of the soil that is
    mixed (%) and ``value_in`` the amount that each layer holds. ``memory`` is what the
    routine keeps between calls: needed when the tillage depth is deeper than the profile.
    """
    if memory is None:
        memory = MixingMemory()
    value_mixed = list(value_in)
    amt_2b_mixed = [0.0] * (NL + 1)
    amt_unmixed = [0.0] * (NL + 1)
    zlyr = [0.0] * (NL + 1)

    # The soil layers within the tillage depth
    cumdep = 0.0
    summixed = 0.0
    for layer in range(1, nlayr + 1):
        cumdep = r32(r32(cumdep) + r32(dlayr[layer]))
        zlyr[layer] = dlayr[layer]
        if r32(cumdep) < r32(tdep):
            amt_2b_mixed[layer] = r32(r32(r32(value_in[layer]) * r32(mixpct)) / 100.0)
            amt_unmixed[layer] = r32(r32(value_in[layer]) - r32(amt_2b_mixed[layer]))
            summixed = r32(r32(summixed) + r32(amt_2b_mixed[layer]))
        elif r32(abs(r32(r32(tdep) - r32(cumdep)))) < 0.5 or r32(tdep) < r32(cumdep):
            zlyr[layer] = r32(r32(zlyr[layer]) - r32(r32(cumdep) - r32(tdep)))
            amt_2b_mixed[layer] = r32(
                r32(
                    r32(r32(r32(value_in[layer]) * r32(zlyr[layer])) / r32(dlayr[layer]))
                    * r32(mixpct)
                )
                / 100.0
            )
            amt_unmixed[layer] = r32(r32(value_in[layer]) - r32(amt_2b_mixed[layer]))
            summixed = r32(r32(summixed) + r32(amt_2b_mixed[layer]))
            memory.nlayrt = layer
            break

    # The mixed part goes back to each layer.
    # Below a tillage depth deeper than the profile the routine has not set the number of
    # tilled layers: it keeps that of its previous call.
    for layer in range(1, memory.nlayrt + 1):
        value_mixed[layer] = r32(
            r32(r32(r32(summixed) * r32(zlyr[layer])) / r32(tdep)) + r32(amt_unmixed[layer])
        )

    return value_mixed


def soilmix(
    var: list[float],
    dltvar: list[float],
    lb: int,
    dlayr: Sequence[float],
    mixpct: float,
    nlayr: int,
    tilldepth: float,
    memory: MixingMemory | None = None,
) -> None:
    """Add today's changes to a state variable of the layers and mix it (``SoilMix_1D``).

    ``var`` is the state variable and ``dltvar`` its change of today, which becomes zero: the
    modules add their rates after mixing. ``lb`` is the lower bound of the arrays in Fortran:
    0 for those that also have a value for the soil surface, which is not mixed. ``memory``
    is what ``SoilMixing`` keeps between calls.
    """
    cval = [0.0] * (NL + 1)
    for layer in range(1, nlayr + 1):
        # Pseudo-integration
        cval[layer] = r32(var[layer] + dltvar[layer])

    cval_mixed = soilmixing(dlayr, mixpct, nlayr, tilldepth, cval, memory)

    for layer in range(1, nlayr + 1):
        var[layer] = cval_mixed[layer]
        dltvar[layer] = 0.0

    if lb == 0:
        var[0] = r32(var[0] + dltvar[0])
        dltvar[0] = 0.0
