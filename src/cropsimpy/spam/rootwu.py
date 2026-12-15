"""Potential uptake of water by the roots of each layer.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``SPAM/ROOTWU.for`` (``ROOTWU``).
"""

from collections.abc import Sequence
from math import exp, log

from cropsimpy.core.fortran import NL

SWCON1 = 1.32e-3
SWCON3 = 7.01


class RootWu:
    """Root water uptake: the state it carries from day to day and one method per phase."""

    def __init__(self) -> None:
        self.tss: list[float] = [0.0] * (NL + 1)  # Days that each layer has been saturated

    def seasinit(self) -> None:
        self.tss = [0.0] * (NL + 1)

    def rate(
        self,
        dlayr: Sequence[float],
        ll: Sequence[float],
        nlayr: int,
        pormin: float,
        rlv: Sequence[float],
        rwumx: float,
        sat: Sequence[float],
        sw: Sequence[float],
    ) -> tuple[list[float], float]:
        """Return the potential uptake from each layer and from the profile, cm/d.

        ``rlv`` is the root length density (cm/cm3), ``rwumx`` the maximum uptake per unit root
        length (cm3/cm d) and ``pormin`` the pore space that roots need to work at their best.
        """
        rwu = [0.0] * (NL + 1)
        trwup = 0.0
        for layer in range(1, nlayr + 1):
            swcon2 = 120.0 - 250.0 * ll[layer]
            if ll[layer] > 0.30:
                swcon2 = 45.0

            if rlv[layer] <= 0.00001 or sw[layer] <= ll[layer]:
                rwu[layer] = 0.0
            else:
                if rlv[layer] > exp(SWCON3):
                    denominator = SWCON3 - log(SWCON3)
                else:
                    denominator = SWCON3 - log(rlv[layer])
                rwu[layer] = SWCON1 * exp(min(swcon2 * (sw[layer] - ll[layer]), 40.0)) / denominator

                # Excess water reduces the uptake once the layer has been saturated for more
                # than two days.
                if (sat[layer] - sw[layer]) >= pormin or pormin < 1.0e-6:
                    self.tss[layer] = 0.0
                else:
                    self.tss[layer] = self.tss[layer] + 1.0
                if self.tss[layer] > 2.0:
                    swexf = (sat[layer] - sw[layer]) / pormin
                    swexf = max(swexf, 0.0)
                else:
                    swexf = 1.0
                swexf = min(swexf, 1.0)
                rwu[layer] = min(rwu[layer], rwumx * swexf)
                rwu[layer] = min(rwu[layer], rwumx)
            rwu[layer] = rwu[layer] * dlayr[layer] * rlv[layer]
            trwup = trwup + rwu[layer]  # cm/d
        return rwu, trwup
