"""The planting date: reported, automatic or forced (DSSAT-CSM ``AUTPLT``).

The planting option of the simulation controls (``PLANT``) says how the planting date is
decided:

| Value | Planting                                                                          |
| ----- | --------------------------------------------------------------------------------- |
| ``R`` | On the date reported in the planting level of the experiment.                     |
| ``A`` | Automatic: on the first day of the planting window in which the soil temperature at 10 cm and the available water of the management depth are within their limits. If none is, the crop is not planted and the season ends. |
| ``F`` | Forced: as ``A``, but on the last day of the window the crop is planted anyway.   |

Any other value is taken as ``R``, as in DSSAT-CSM. A fallow is "planted" on the first day of
the simulation.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Management/AUTPLT.for`` (``AUTPLT``, ``IPAPLT``), its calls in
``Management/MgmtOps.for`` and, for what the input module does with the planting line of the
automatic management, ``InputModule/IPSIM.for`` and FORMAT 930 of
``InputModule/optempy2k.for``. The delay of five days after puddling of transplanted rice and
the date shifts of seasonal and sequence runs are not translated.
"""

from collections.abc import Sequence

from cropsimpy.core.dates import timdif, to_yrdoy
from cropsimpy.core.fortran import as_written
from cropsimpy.management.experiment import AutomaticPlanting


class AutPlt:
    """The planting module: its inputs and the ``RATE`` phase."""

    def __init__(
        self,
        automatic: AutomaticPlanting | None,
        iplti: str,
        crop: str,
        yrplt: int,
        yrsim: int,
    ) -> None:
        """Read the planting window of the experiment (the ``SEASINIT`` phase).

        ``automatic`` is the planting line of the automatic management, ``iplti`` the planting
        option of the simulation controls, ``crop`` the crop code, ``yrplt`` the reported
        planting date (-99 if there is none) and ``yrsim`` the start of the simulation.
        """
        self.iplti = iplti
        self.crop = crop
        self.cropstatus = -99  # 11: the crop could not be planted in the window
        self.mdate = -99  # The day on which the planting was given up

        def value(name: str) -> float:
            given = getattr(automatic, name) if automatic is not None else None
            # The temporary file of the input module holds them without decimals.
            return as_written(-99.0 if given is None else given, 0)

        if iplti in ("A", "F"):
            # Input module (IPSIM): the window must lie in the simulated period.
            if automatic is None or automatic.pfrst is None or automatic.plast is None:
                raise ValueError("automatic planting (PLANT = A or F) needs a planting window")
            self.pwdinf = to_yrdoy(automatic.pfrst)
            self.pwdinl = to_yrdoy(automatic.plast)
            if self.pwdinf < yrsim or self.pwdinl < yrsim:
                raise ValueError("the planting window starts before the simulation")
            if self.pwdinf > self.pwdinl:
                raise ValueError("the planting window ends before it starts")
        else:
            self.pwdinf = -99
            self.pwdinl = -99
        self.swpltl = value("ph2ol")  # Lowest and highest soil water, % of the available
        self.swplth = value("ph2ou")
        self.swpltd = value("ph2od")  # Depth of the soil whose water is checked, cm
        self.ptx = value("pstmx")  # Highest and lowest soil temperature, deg C
        self.pttn = value("pstmn")

        if crop == "FA":
            self.yrplt = yrsim
        elif iplti in ("A", "F"):
            self.yrplt = -9999999
        else:
            self.yrplt = yrplt

    def rate(
        self,
        yrdoy: int,
        iswwat: str,
        dlayr: Sequence[float],
        dul: Sequence[float],
        ll: Sequence[float],
        st: Sequence[float],
        sw: Sequence[float],
    ) -> int:
        """Return the planting date as it is known today (``MgmtOps`` and ``AUTPLT``).

        Until the crop is planted the date is not a day of the simulation: it is negative or,
        once the window has been looked at, 9999999. ``st`` and ``sw`` are the temperature
        and the water content of the soil layers.
        """
        if self.yrplt < 0:
            dap = 0
        else:
            dap = max(0, timdif(self.yrplt, yrdoy)) if self.yrplt < 9000000 else 0
        if not (dap == 0 and self.iplti in ("A", "F") and self.crop != "FA"):
            return self.yrplt

        # Initialize soil temperature and soil water variables.
        tsdep = 0.0
        avgsw = 0.0
        self.yrplt = 9999999
        # Check the window for automatic planting, PWDINF < YRPLT < PWDINL.
        if yrdoy < self.pwdinf:
            return self.yrplt  # Too early
        if yrdoy > self.pwdinl:
            return self.yrplt  # Too late

        # Within the planting window. Soil temperature at 10 cm depth:
        i = 1
        xdep = 0.0
        while xdep < 10.0:
            xdep = xdep + dlayr[i]
            tsdep = st[i]
            i = i + 1

        if iswwat != "N":
            # Average soil moisture as a percentage
            i = 1
            xdep = 0.0
            cumsw = 0.0
            while xdep < self.swpltd:
                xdepl = xdep
                xdep = xdep + dlayr[i]
                if dlayr[i] <= 0.0:
                    # The soil is shallower than the management depth.
                    xdep = self.swpltd
                    continue
                dtry = min(dlayr[i], self.swpltd - xdepl)
                cumsw = cumsw + dtry * max(sw[i] - ll[i], 0.0) / (dul[i] - ll[i])
                i = i + 1
            avgsw = (cumsw / self.swpltd) * 100.0

        # The planting date, according to soil temperature and soil moisture
        if (
            tsdep >= self.pttn
            and tsdep <= self.ptx
            and ((avgsw >= self.swpltl and avgsw <= self.swplth) or iswwat == "N")
        ):
            # Both are within their ranges: plant today.
            self.yrplt = yrdoy

        # Forced planting: if the conditions are not met, plant on the last day of the window.
        if self.iplti == "F" and yrdoy == self.pwdinl:
            self.yrplt = yrdoy

        # Too late: the conditions were not met during the window.
        if yrdoy >= self.pwdinl and self.yrplt != yrdoy:
            self.yrplt = -99
            self.mdate = yrdoy
            self.cropstatus = 11  # Failure to plant
        return self.yrplt
