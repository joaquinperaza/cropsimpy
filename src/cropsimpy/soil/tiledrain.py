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

from cropsimpy.core.fortran import NL, f_fmt, single


class TileDrain:
    """The tile drains of a field: one method per phase."""

    def __init__(
        self,
        fldd: float,
        nlayr: int,
        dlayr: Sequence[float],
        flds: float = -99.0,
        before: "TileDrain | None" = None,
    ) -> None:
        """Find the layer of the drains (the ``RUNINIT`` phase).

        ``fldd`` is their depth (cm) and ``flds`` their spacing (m). Both reach the module
        through the temporary file of the input module (``OPTEMPY2K``), and DSSAT-CSM stops
        when one does not fit in its field, with or without a water balance.

        ``before`` are the drains of the run before of the session, whose variables DSSAT-CSM
        does not set again: a field without drains reports as its flow of every day that of the
        last day of the last field that had them (``TDFD``), a loss of water that its balance
        does not have.
        """
        for name, value, decimals in (("FLDD", fldd, 0), ("FLDS", flds, 1)):
            if "*" in f_fmt(value, 5, decimals):
                raise ValueError(
                    f"tile drains: {name} = {value:g} does not fit in its field of the file that "
                    f"the input module writes for the model (F5.{decimals}): DSSAT-CSM stops when "
                    "it reads the asterisks"
                )
        self.fldd = fldd = single(fldd)
        self.tdfc = 0.0  # Cumulative flow through the drains, cm
        # Today's flow through the drains, cm/d
        self.tdfd = before.tdfd if before is not None else 0.0
        self.swdeltt: list[float] = [0.0] * (NL + 1)  # Change of water content with it
        if fldd <= 0.0:
            # No drains
            self.tdlno = -99
        else:
            # DSSAT-CSM does not look for the drains in the top layer, and leaves the layer
            # number unset (zero, or that of the run before) when it does not find them in the
            # profile: drains in the top layer or below the profile do nothing in the first run.
            self.tdlno = before.tdlno if before is not None else 0
            cumdep = single(dlayr[1])
            for layer in range(2, nlayr + 1):
                cumdep = single(cumdep + single(dlayr[layer]))
                if cumdep >= fldd and single(cumdep - single(dlayr[layer])) < fldd:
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
        # TILEDRAIN accumulates head and flow as REAL. DRN is also the
        # transport flux in the soil N balance, even when SW prints unchanged.
        f = single
        tdlno = self.tdlno
        swdeltt = self.swdeltt = [0.0] * (NL + 1)

        # Hydraulic head above the drains: the saturated layers from the drains up, which must
        # be continuous, and the saturated part of the first layer that is not. The water
        # available to the drains is what those layers hold above the drained upper limit.
        head = 0.0
        tdf_avail = 0.0
        topsat = tdlno
        for layer in range(tdlno, 0, -1):
            water = f(sw[layer])
            upper, saturated = f(dul[layer]), f(sat[layer])
            thickness = f(dlayr[layer])
            topsat = layer
            available = f(f(water + f(swdelts[layer])) - upper)
            tdf_avail = f(tdf_avail + f(available * thickness))
            if water >= f(f(0.98) * saturated):
                head = f(head + thickness)
            else:
                fraction = f(f(water - upper) / f(saturated - upper))
                head = max(f(head + f(fraction * thickness)), 0.0)
                break

        ktile = f(f(etdr) * head)
        self.tdfd = 0.0

        if head > 0.0:
            self.tdfd = min(ktile, tdf_avail)

            # The water comes from the top of the saturated zone: the flow is limited by the
            # drainage rate of the drains, not by the conductivity of each layer.
            drntot = 0.0
            for layer in range(topsat, tdlno + 1):
                if drntot < self.tdfd:
                    swdeltt[layer] = -f(f(f(sw[layer]) + f(swdelts[layer])) - f(dul[layer]))
                    drntot = f(drntot - f(swdeltt[layer] * f(dlayr[layer])))
                    drn[layer] = f(drn[layer] + drntot)
                    if drntot > self.tdfd:
                        excess = f(drntot - self.tdfd)
                        swdeltt[layer] = f(swdeltt[layer] + f(excess / f(dlayr[layer])))
                        drn[layer] = f(drn[layer] - excess)
                else:
                    # The layers below stay saturated.
                    swdeltt[layer] = 0.0
                    drn[layer] = f(drn[layer] + self.tdfd)

            self.tdfc = f(self.tdfc + self.tdfd)
        else:
            self.tdfd = 0.0
