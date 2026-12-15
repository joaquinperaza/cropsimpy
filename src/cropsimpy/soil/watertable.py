"""A water table that is kept at a managed depth (DSSAT-CSM ``WaterTable``, ``CapFringe``).

The user gives the depth of the water table: its initial value with the initial conditions of
the experiment (``ICWD``) and, if it changes, with irrigation operations (``IR007``). Every day
the module works out the water that has to flow into or out of the profile sideways to keep the
water table there: the layers below it are saturated, and those above it hold at least the
water of the capillary fringe, which follows from the water retention curve of each layer and
its height above the water table. A water table below the bottom of the profile has no effect.

The water content that the module gives a layer does not depend on the weather: it is the same
day after day, and the water balance rounds it to six decimals every day. A value that lies
close to a rounding boundary would therefore be rounded to the other side than in DSSAT-CSM for
the whole season if it were computed in double precision. The arithmetic of this module is
rounded to single precision operation by operation, as the Fortran computes it.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Soil/SoilWater/WaterTable.f90`` (``WaterTable``) and
``Soil/SoilWater/CapFringe.f90`` (``CapFringe``).
"""

from collections.abc import Sequence
from math import isnan

from cropsimpy.core.fortran import NL, single
from cropsimpy.soil.soildyn import SoilProp

TOL = 0.5  # Tolerance for the target water table depth, cm
KD = 0.5  # Drawdown coefficient, fraction per day


class WaterTable:
    """The managed water table: one method per phase."""

    def __init__(self, soilprop: SoilProp) -> None:
        self.soilprop = soilprop
        self.actwtd = 1000.0  # Actual depth of the water table, cm (1000: none)
        self.adjwtd = 1000.0  # Managed depth, adjusted for the height of a raised bed, cm
        self.targetwtd = 1000.0  # Today's target on the way to the managed depth, cm
        self.bedadjust = 0.0  # Adjustment for a constructed bed: there is none
        self.minwtd = 0.0  # The water table is not allowed above this depth, cm

    def seasinit(self, sw: Sequence[float], icwd: float) -> tuple[float, list[float]]:
        """Start a season with the water table at its initial depth ``icwd`` (cm).

        ``sw`` is the initial water content of the layers. Returns the net lateral flow that
        the initial water table stands for (mm) and the change of water content of each layer:
        saturation below the water table and the capillary fringe above it.
        """
        s = self.soilprop
        nlayr = s.nlayr
        netlatflow = 0.0
        swdeltw = [0.0] * (NL + 1)
        sw_temp = list(sw)

        mgmtwtd = single(icwd)
        self.bedadjust = 0.0
        self.minwtd = 0.0
        # A negative or zero value means that there is no managed water table.
        if mgmtwtd < 1.0e-6:
            mgmtwtd = 1000.0
            self.bedadjust = 0.0

        self.adjwtd = max(mgmtwtd + self.bedadjust, self.minwtd)
        self.actwtd = self.adjwtd
        self.targetwtd = self.adjwtd

        if self.adjwtd < single(s.ds[nlayr]):
            # Initial water content with the water table, from the bottom of the profile.
            for layer in range(nlayr, 0, -1):
                top = 0.0 if layer == 1 else single(s.ds[layer - 1])
                bottom = single(s.ds[layer])
                if self.adjwtd > bottom:
                    # The layer is above the water table: its water content is left as read.
                    break
                if self.adjwtd > top:
                    # Partly in the water table: saturated below it, at the drained upper
                    # limit above it.
                    thick = single(bottom - self.adjwtd)
                    sw_temp[layer] = single(
                        single(
                            single(single(s.sat[layer]) * thick)
                            + single(single(s.dul[layer]) * single(single(s.dlayr[layer]) - thick))
                        )
                        / single(s.dlayr[layer])
                    )
                    sw_temp[layer] = max(sw_temp[layer], single(sw[layer]))
                else:
                    sw_temp[layer] = single(s.sat[layer])

        return self._capillary_rise(sw, sw_temp, swdeltw, netlatflow)

    def rate(self, sw: Sequence[float], mgmtwtd: float) -> tuple[float, list[float]]:
        """Move the water table towards the managed depth ``mgmtwtd`` (cm; none if not 0-999).

        Returns today's net lateral flow (mm, positive into the profile) and the change of
        water content of each layer.
        """
        s = self.soilprop
        nlayr = s.nlayr
        netlatflow = 0.0
        swdeltw = [0.0] * (NL + 1)
        sw_temp = list(sw)

        mgmtwtd = single(mgmtwtd)
        # Depth measured from the top of the bed
        if mgmtwtd > 0 and mgmtwtd < 999.0:
            self.adjwtd = max(mgmtwtd + self.bedadjust, self.minwtd)
        else:
            self.adjwtd = 1000.0

        bottom = single(s.ds[nlayr])
        if self.adjwtd > bottom and self.actwtd > bottom:
            return netlatflow, swdeltw

        # The water table moves halfway to the managed depth every day until it is within
        # the tolerance: with the exact depth the other processes make it unstable.
        if self.actwtd - self.adjwtd > TOL:
            # The water table has been raised: the layers below today's target are saturated
            # with lateral inflow.
            self.targetwtd = single(single(single(self.actwtd - self.adjwtd) * KD) + self.adjwtd)
            for layer in range(nlayr, 0, -1):
                top = 0.0 if layer == 1 else single(s.ds[layer - 1])
                bottom = single(s.ds[layer])
                if self.targetwtd > bottom:
                    break  # Above the target water table
                if self.targetwtd > top:
                    thick = single(bottom - self.targetwtd)
                else:
                    thick = single(s.dlayr[layer])

                if single(sw[layer]) < single(s.sat[layer]):
                    swdeltw[layer] = single(
                        single(single(single(s.sat[layer]) - single(sw[layer])) * thick)
                        / single(s.dlayr[layer])
                    )
                else:
                    swdeltw[layer] = 0.0

        elif self.adjwtd - self.actwtd > TOL and self.adjwtd < 999.0:
            # The water table has been lowered: the soil above today's target drains to the
            # drained upper limit with lateral outflow. The capillary rise then resets the
            # water content just above the water table.
            self.targetwtd = single(single(single(self.actwtd - self.adjwtd) * KD) + self.adjwtd)
            for layer in range(1, nlayr + 1):
                top = 0.0 if layer == 1 else single(s.ds[layer - 1])
                bottom = single(s.ds[layer])
                if self.targetwtd > bottom:
                    thick = single(s.dlayr[layer])
                elif self.targetwtd > top:
                    thick = single(self.targetwtd - top)
                else:
                    break  # It was in the water table yesterday too

                if single(sw[layer]) > single(s.dul[layer]):
                    swdeltw[layer] = single(
                        single(-single(single(sw[layer]) - single(s.dul[layer])) * thick)
                        / single(s.dlayr[layer])
                    )
                else:
                    swdeltw[layer] = 0.0

        else:
            self.targetwtd = self.adjwtd

        self.actwtd = self.targetwtd

        # Pseudo-integration: the water balance does the real one.
        for layer in range(1, nlayr + 1):
            sw_temp[layer] = single(single(sw_temp[layer]) + swdeltw[layer])

        return self._capillary_rise(sw, sw_temp, swdeltw, netlatflow)

    def _capillary_rise(
        self, sw: Sequence[float], sw_temp: list[float], swdeltw: list[float], netlatflow: float
    ) -> tuple[float, list[float]]:
        """The end of ``WaterTable``, common to both phases: the capillary fringe."""
        s = self.soilprop
        nlayr = s.nlayr
        # A water table below the bottom of the profile has no effect.
        if self.actwtd >= single(s.ds[nlayr]):
            return netlatflow, swdeltw

        thetacap = capfringe(self.actwtd, s)

        for layer in range(1, nlayr + 1):
            sw_temp[layer] = single(sw_temp[layer])
            deltasw = max(0.0, single(thetacap[layer] - sw_temp[layer]))
            sw_temp[layer] = single(sw_temp[layer] + deltasw)
            swdeltw[layer] = single(sw_temp[layer] - single(sw[layer]))
            # Net lateral flow (+ inflow, - outflow)
            netlatflow = single(
                netlatflow + single(single(swdeltw[layer] * single(s.dlayr[layer])) * 10.0)
            )
        return netlatflow, swdeltw


def capfringe(actwtd: float, soilprop: SoilProp) -> list[float]:
    """Return the water content of each layer in the capillary fringe of a water table.

    ``actwtd`` is the depth of the water table (cm). The water content is that of the water
    retention curve of the layer (van Genuchten) at the height of its midpoint above the water
    table. Because the layers have different curves the fringe is worked out piecewise from the
    water table up, keeping the normalized water content continuous at the boundaries.
    """
    s = soilprop
    nlayr = s.nlayr
    alphavg = s.alphavg
    mvg = s.mvg
    nvg = s.nvg
    se_mid = [0.0] * (NL + 1)
    se_top = [0.0] * (NL + 1)

    thetacap = [single(value) for value in s.dul]
    # No water table
    if actwtd < 1.0e-6 or actwtd > 9999.0:
        return thetacap
    for layer in range(1, nlayr + 1):
        if isnan(alphavg[layer]) or isnan(mvg[layer]) or isnan(nvg[layer]):
            raise ArithmeticError(
                f"the water retention curve of soil layer {layer} could not be fitted: its "
                "lower limit, drained upper limit and saturation give no van Genuchten "
                "parameters, which a water table needs"
            )
    actwtd = single(actwtd)
    se_boundary = -99.0
    h_equiv = 0.0
    for layer in range(nlayr, 0, -1):
        top = 0.0 if layer == 1 else single(s.ds[layer - 1])
        bottom = single(s.ds[layer])
        midpt = single(single(top + bottom) / 2.0)
        sat = single(s.sat[layer])
        wcr = single(s.wcr[layer])

        if actwtd > bottom:
            # The layer is above the water table.
            if se_boundary < 0.0:  # Lowest layer only
                # Height of the midpoint of the layer above the water table
                h_mid = single(actwtd - midpt)
                h_equiv = single(h_mid - single(bottom - midpt))
            else:
                # Height above the water table at which a homogeneous soil like this layer
                # has the normalized water content of the boundary.
                h_equiv = single(
                    _pow(
                        single(single(1.0 / _pow(se_boundary, single(1.0 / mvg[layer]))) - 1.0),
                        single(1.0 / nvg[layer]),
                    )
                    / alphavg[layer]
                )
                h_mid = single(h_equiv + single(bottom - midpt))
            se_mid[layer] = _se(alphavg[layer], mvg[layer], nvg[layer], h_mid)
            thetacap[layer] = single(wcr + single(se_mid[layer] * single(sat - wcr)))

            h_top = single(h_equiv + single(s.dlayr[layer]))
            se_top[layer] = _se(alphavg[layer], mvg[layer], nvg[layer], h_top)
            se_boundary = se_top[layer]

        elif actwtd > top:
            # The layer is partly within the water table.
            if actwtd <= midpt:
                thetacap[layer] = sat
                se_mid[layer] = 1.0
            else:
                h_mid = single(actwtd - midpt)
                se_mid[layer] = _se(alphavg[layer], mvg[layer], nvg[layer], h_mid)
                thetacap[layer] = single(wcr + single(se_mid[layer] * single(sat - wcr)))
            h_top = single(actwtd - top)
            se_top[layer] = _se(alphavg[layer], mvg[layer], nvg[layer], h_top)
            se_boundary = se_top[layer]

        else:
            # The layer is within the water table.
            se_mid[layer] = 1.0
            se_top[layer] = 1.0
            thetacap[layer] = sat
    return thetacap


def _pow(base: float, exponent: float) -> float:
    """A single-precision number to the power of another, in single precision."""
    return single(base**exponent)


def _se(alphavg: float, mvg: float, nvg: float, h: float) -> float:
    """Normalized water content of the van Genuchten curve at the height ``h`` (cm)."""
    return _pow(single(1.0 / single(1.0 + _pow(single(alphavg * h), nvg))), mvg)
