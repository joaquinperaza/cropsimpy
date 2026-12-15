"""Movement of nitrate and urea between soil layers with the water (DSSAT-CSM ``NFLUX``).

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/Inorganic_N/NFLUX.for`` (``NFLUX``).
"""

from collections.abc import Sequence
from math import inf

from cropsimpy.core.fortran import NL

UREA = 1  # Sources of nitrogen that move with the water (``NSOURCE``)
NITRATE = 2


def nflux(
    adcoef: Sequence[float],
    bd: Sequence[float],
    dlayr: Sequence[float],
    drn: Sequence[float],
    dul: Sequence[float],
    upflow: Sequence[float],
    nlayr: int,
    norig: Sequence[float],
    nsource: int,
    sw: Sequence[float],
    dltn: list[float],
    tdfc: float = 0.0,
    tdlno: int = -99,
) -> tuple[float, float]:
    """Add to ``dltn`` the change of each layer with the flow of water, kg N/ha.

    ``norig`` is the nitrate or the urea of the layers before the flow, ``drn`` the drainage out
    of each layer and ``upflow`` the unsaturated flow out of its top (cm/d, positive upward).
    ``tdlno`` is the layer of the tile drains, if the field has them, and ``tdfc`` the flow
    through them: DSSAT-CSM passes the flow accumulated since the start of the season (cm),
    not today's, so the drains take N every day once they have flowed.
    Returns the N that leaves the profile at its bottom and through the tile drains, kg N/ha.
    """
    ndown = [0.0] * (NL + 1)
    ndown_sat = [0.0] * (NL + 1)
    ndown_unsat = [0.0] * (NL + 1)
    nup = [0.0] * (NL + 2)
    frac_soln = [0.0] * (NL + 1)
    ntiledr = 0.0

    for layer in range(1, nlayr + 1):
        # Fraction of the N of the layer that is in solution and moves with the water: the
        # anion adsorption coefficient retards nitrate.
        if nsource == UREA:
            frac_soln[layer] = 1.0
        else:
            frac_soln[layer] = 1.0 / (1.0 + bd[layer] * adcoef[layer] / dul[layer])

        # Flow with the saturated flow of water. What comes from above is added first, so
        # that N can cross several layers in a day after a big rain.
        if layer == 1:
            ntemp = norig[layer]
        else:
            ntemp = norig[layer] + ndown_sat[layer - 1]

        if (sw[layer] * dlayr[layer] + drn[layer]) > 0.001:
            ndown_sat[layer] = (
                max(ntemp * frac_soln[layer], 0.0)
                * drn[layer]
                / (sw[layer] * dlayr[layer] + drn[layer])
            )
        else:
            ndown_sat[layer] = 0.0

        # Flow with the unsaturated flow of water, downward or upward.
        if upflow[layer] < 0.0:
            ndown_unsat[layer] = (
                max(norig[layer] * frac_soln[layer], 0.0)
                * abs(upflow[layer])
                / (sw[layer] * dlayr[layer] + abs(upflow[layer]))
            )
        elif upflow[layer] > 0 and layer > 1:
            nup[layer] = (
                max(norig[layer] * frac_soln[layer], 0.0)
                * upflow[layer]
                / (sw[layer] * dlayr[layer] + upflow[layer])
            )

        ndown[layer] = ndown_sat[layer] + ndown_unsat[layer]

        # The flow out of the layer is limited to what is there, less what other processes
        # already removed.
        norig_avail = norig[layer] + min(dltn[layer], 0.0)
        if layer == tdlno:
            # The layer of the tile drains also loses N to them.
            ntiledr = (
                max(norig[layer] * frac_soln[layer], 0.0) * tdfc / (sw[layer] * dlayr[layer] + tdfc)
            )
            if ndown[layer] + nup[layer] + ntiledr > norig_avail:
                # Unlike for the other layers, DSSAT-CSM does not check that something flows
                # before it divides. If nothing does and the layer has less than no nitrogen
                # (rounding), Fortran divides by zero and goes on with numbers that are not
                # numbers: so does this.
                if ndown[layer] + nup[layer] + ntiledr == 0.0:
                    redfact = -inf
                else:
                    redfact = norig_avail / (ndown[layer] + nup[layer] + ntiledr)
                ndown[layer] = ndown[layer] * redfact
                nup[layer] = nup[layer] * redfact
                ntiledr = ntiledr * redfact
        elif ndown[layer] + nup[layer] > norig_avail and ndown[layer] + nup[layer] > 1.0e-6:
            redfact = norig_avail / (ndown[layer] + nup[layer])
            ndown[layer] = ndown[layer] * redfact
            nup[layer] = nup[layer] * redfact

    for layer in range(1, nlayr + 1):
        if layer == 1:  # There is no flow up out of the top layer.
            dltn[layer] = dltn[layer] - ndown[layer] + nup[layer + 1]
        elif layer == nlayr:
            dltn[layer] = dltn[layer] - ndown[layer] - nup[layer] + ndown[layer - 1]
        else:
            dltn[layer] = (
                dltn[layer] - ndown[layer] - nup[layer] + ndown[layer - 1] + nup[layer + 1]
            )
        if layer == tdlno:
            dltn[layer] = dltn[layer] - ntiledr

    # N leached below the profile, and N lost to the tile drains
    return ndown[nlayr], ntiledr
