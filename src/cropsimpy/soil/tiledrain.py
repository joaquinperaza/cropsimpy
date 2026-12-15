"""Drainage through tile drains (DSSAT-CSM ``TILEDRAIN``).

A field with tile drains (``FLDD``, their depth, in the field of the experiment) loses water
through them when the layer of the drains, or a run of layers up from it, is saturated: the
flow is proportional to the height of that saturated zone above the drains and takes the water
that those layers hold above their drained upper limit. The spacing of the drains (``FLDS``) is
read by DSSAT-CSM but not used: the drainage rate is fixed (``ETDR`` of the soil, 0.2 per day).

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/SoilWater/TILEDRAIN.for`` (``TILEDRAIN``).
"""

from collections.abc import Sequence

from cropsimpy.core.fortran import NL, single


class TileDrain:
    """The tile drains of a field: one method per phase."""

    def __init__(self, fldd: float, nlayr: int, dlayr: Sequence[float]) -> None:
        """Find the layer of the drains (the ``RUNINIT`` phase). ``fldd`` is their depth, cm."""
        self.fldd = fldd
        self.tdfc = 0.0  # Cumulative flow through the drains, cm
        self.tdfd = 0.0  # Today's flow through the drains, cm/d
        self.swdeltt: list[float] = [0.0] * (NL + 1)  # Change of water content with it
        if fldd <= 0.0:
            # No drains
            self.tdlno = -99
        else:
            # DSSAT-CSM does not look for the drains in the top layer, and leaves the layer
            # number unset (zero) when it does not find them in the profile: drains in the
            # top layer or below the profile do nothing.
            self.tdlno = 0
            cumdep = dlayr[1]
            for layer in range(2, nlayr + 1):
                cumdep = cumdep + dlayr[layer]
                if cumdep >= fldd and cumdep - dlayr[layer] < fldd:
                    self.tdlno = layer

    def seasinit(self) -> None:
        self.tdfc = 0.0

    def rate(
        self,
        dlayr: Sequence[float],
        dul: Sequence[float],
        etdr: float,
        sat: Sequence[float],
        sw: Sequence[float],
        swdelts: Sequence[float],
        drn: list[float],
    ) -> None:
        """Compute today's flow through the drains.

        ``swdelts`` is today's change of the water content of each layer with infiltration and
        drainage and ``etdr`` the drainage rate of the drains (1/d). The flow is added to
        ``drn``, the drainage out of each layer (cm/d), from the top of the saturated zone
        down to the drains.
        """
        tdlno = self.tdlno
        swdeltt = self.swdeltt = [0.0] * (NL + 1)

        # Hydraulic head above the drains: the saturated layers from the drains up, which must
        # be continuous, and the saturated part of the first layer that is not. The water
        # available to the drains is what those layers hold above the drained upper limit.
        head = 0.0
        tdf_avail = 0.0
        topsat = tdlno
        for layer in range(tdlno, 0, -1):
            # The comparison is made in single precision, as in DSSAT-CSM: a layer can hold
            # exactly 98% of its saturation.
            if single(sw[layer]) >= single(single(0.98) * single(sat[layer])):
                head = head + dlayr[layer]
                tdf_avail = tdf_avail + (sw[layer] + swdelts[layer] - dul[layer]) * dlayr[layer]
                topsat = layer
            else:
                head = head + (sw[layer] - dul[layer]) / (sat[layer] - dul[layer]) * dlayr[layer]
                head = max(head, 0.0)
                tdf_avail = tdf_avail + (sw[layer] + swdelts[layer] - dul[layer]) * dlayr[layer]
                topsat = layer
                break

        ktile = etdr * head
        self.tdfd = 0.0

        if head > 0.0:
            self.tdfd = min(ktile, tdf_avail)

            # The water comes from the top of the saturated zone: the flow is limited by the
            # drainage rate of the drains, not by the conductivity of each layer.
            drntot = 0.0
            for layer in range(topsat, tdlno + 1):
                if drntot < self.tdfd:
                    swdeltt[layer] = -(sw[layer] + swdelts[layer] - dul[layer])
                    drntot = drntot - swdeltt[layer] * dlayr[layer]
                    drn[layer] = drn[layer] + drntot
                    if drntot > self.tdfd:
                        excess = drntot - self.tdfd
                        swdeltt[layer] = swdeltt[layer] + excess / dlayr[layer]
                        drn[layer] = drn[layer] - excess
                else:
                    # The layers below stay saturated.
                    swdeltt[layer] = 0.0
                    drn[layer] = drn[layer] + self.tdfd

            self.tdfc = self.tdfc + self.tdfd
        else:
            self.tdfd = 0.0
