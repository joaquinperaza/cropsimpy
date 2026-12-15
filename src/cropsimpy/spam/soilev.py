"""Evaporation from the soil in two stages (Ritchie's method of CERES).

After the soil is wetted, evaporation proceeds at the potential rate until an amount ``u`` has
evaporated (stage 1). From then on it is limited by the soil and falls with the square root of
time (stage 2).

Fortran source: ``SPAM/SOILEV.for`` (``SOILEV``, ``ESUP``).
"""

from collections.abc import Sequence


class SoilEv:
    """Soil evaporation: the state it carries from day to day and one method per phase."""

    def __init__(self) -> None:
        self.sumes1 = 0.0  # Cumulative evaporation in stage 1, mm
        self.sumes2 = 0.0  # Cumulative evaporation in stage 2, mm
        self.t = 0.0  # Time since stage 2 began, d
        self.swef = 0.0  # Fraction of the lower limit to which the top layer can dry
        self.pmfraction = 0.0  # Fraction of the surface under a plastic mulch

    def seasinit(
        self,
        dlayr: Sequence[float],
        dul: Sequence[float],
        ll: Sequence[float],
        sw: Sequence[float],
        u: float,
        pmfraction: float = 0.0,
    ) -> None:
        """Set the stage of evaporation from the initial water content of the top layer.

        ``pmfraction`` is the fraction of the surface under a plastic mulch, which SOILEV gets
        once a season.
        """
        swr = max(0.0, (sw[1] - ll[1]) / (dul[1] - ll[1]))
        usoil = (dul[1] - sw[1]) * dlayr[1] * 10.0

        if swr >= 1.0:
            self.sumes1 = 0.0
            self.sumes2 = 0.0
            self.t = 0.0
        elif usoil <= u:
            self.sumes2 = 0.0
            self.t = 0.0
            self.sumes1 = usoil
        else:
            self.sumes2 = usoil - u
            self.sumes1 = u
            self.t = (self.sumes2 / 3.5) ** 2

        self.pmfraction = pmfraction
        self.swef = 0.9 - 0.00038 * (dlayr[1] - 30.0) ** 2

    def rate(
        self,
        dlayr: Sequence[float],
        eos: float,
        ll: Sequence[float],
        sw: Sequence[float],
        sw_avail: float,
        u: float,
        winf: float,
    ) -> float:
        """Return today's evaporation from the soil, mm.

        ``eos`` is the potential soil evaporation (mm/d), ``sw_avail`` the water content of the
        top layer after today's infiltration and flows, and ``winf`` the infiltration (mm).
        """
        if self.sumes1 >= u and winf >= self.sumes2:
            # Stage 1, with enough infiltration to make up for the stage 2 deficit.
            winfmod = winf - self.sumes2
            self.sumes1 = u - winfmod
            self.sumes2 = 0
            self.t = 0.0
            if winfmod > u:
                self.sumes1 = 0.0
            es = self._esup(eos, u)

        elif self.sumes1 >= u and winf < self.sumes2:
            # Stage 2
            self.t = self.t + 1.0
            es = 3.5 * self.t**0.5 - self.sumes2
            if winf > 0.0:
                esx = 0.8 * winf
                if esx <= es:
                    esx = es + winf
                esx = min(esx, eos)
                es = esx
            elif es > eos:
                es = eos
            self.sumes2 = self.sumes2 + es - winf
            self.t = (self.sumes2 / 3.5) ** 2

        elif winf >= self.sumes1:
            # Stage 1, the infiltration refills the stage 1 deficit.
            self.sumes1 = 0.0
            es = self._esup(eos, u)

        else:
            # Stage 1, the infiltration refills part of the stage 1 deficit.
            self.sumes1 = self.sumes1 - winf
            es = self._esup(eos, u)

        # Water that can be evaporated from the top layer, mm
        awev1 = (sw[1] - ll[1] * self.swef) * dlayr[1] * 10.0
        awev1 = max(0.0, awev1)

        if awev1 < es:
            if self.sumes1 >= u and self.sumes2 > es:
                self.sumes2 = self.sumes2 - es + awev1
                self.t = (self.sumes2 / 3.5) ** 2
                es = awev1
            elif self.sumes1 >= u and self.sumes2 < es and self.sumes2 > 0:
                self.sumes1 = self.sumes1 - (es - self.sumes2)
                self.sumes2 = max(self.sumes1 + awev1 - u, 0.0)
                self.sumes1 = min(self.sumes1 + awev1, u)
                self.t = (self.sumes2 / 3.5) ** 2
                es = awev1
            else:
                self.sumes1 = self.sumes1 - es + awev1
                es = awev1

        # The fraction of the surface under a plastic mulch does not evaporate.
        if self.pmfraction > 1.0e-6:
            es = es * (1.0 - self.pmfraction)

        # Available water after infiltration, runoff and saturated flow: evaporation cannot
        # take more than it.
        swmin = max(0.0, sw_avail - self.swef * ll[1])
        es = min(es, swmin * dlayr[1] * 10.0)
        return max(es, 0.0)

    def _esup(self, eos: float, u: float) -> float:
        """Evaporation in stage 1, and the change to stage 2 when ``u`` is exceeded."""
        self.sumes1 = self.sumes1 + eos
        if self.sumes1 > u:
            es = eos - 0.4 * (self.sumes1 - u)
            self.sumes2 = 0.6 * (self.sumes1 - u)
            self.t = (self.sumes2 / 3.5) ** 2
            self.sumes1 = u
        else:
            es = eos
        return es
