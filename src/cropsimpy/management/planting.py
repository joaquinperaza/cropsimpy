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

For rice with planting method ``T`` or ``N``, the first day in the window with suitable soil
temperature and more than 25 mm of flood water sets a planting date five days later. The crop
must be planted **before** the last day of the window for automatic planting to succeed.
Forced planting still takes place on that last day if necessary.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Management/AUTPLT.for`` (``AUTPLT``, ``IPAPLT``), its calls in
``Management/MgmtOps.for`` and, for what the input module does with the planting line of the
automatic management, ``InputModule/IPSIM.for`` and FORMAT 930 of
``InputModule/optempy2k.for``. The planting details: ``InputModule/ipexp.for`` (``IPPLNT_Inp``).
"""

from collections.abc import Sequence
from typing import Any

from cropsimpy.core import overview
from cropsimpy.core.control import Control
from cropsimpy.core.dates import add_years, timdif, to_yrdoy, weather_century
from cropsimpy.core.fortran import as_written, f_fmt, single
from cropsimpy.core.messages import warning
from cropsimpy.management.experiment import AutomaticPlanting


def check_planting(planting: Any, crop: str) -> None:
    """Stop at the planting details that stop DSSAT-CSM (``IPPLNT_Inp``).

    ``planting`` is a planting level, or the inputs of a crop model with its fields. The input
    module checks the level of every treatment that has one, whatever its crop, also that of a
    fallow, with the values as they are in FileX: before it rounds them for the crop models and
    without changing the planting method to capitals.
    """
    ppop, ppoe, plrd, pldp, plwt = (
        -99.0 if value is None else single(value)
        for value in (planting.ppop, planting.ppoe, planting.plrd, planting.pldp, planting.plwt)
    )
    if ppop <= 0.0 and ppoe <= 0.0:
        raise ValueError("the plant population of the planting details is missing")
    if -90.0 < plrd < 0.0 or plrd > 99999.0:
        raise ValueError("invalid row direction (PLRD)")
    if not 0.0 < pldp <= 100.0:
        raise ValueError("the planting depth must be positive and at most 100 cm")
    if crop == "PT":  # Potato grows from the seed piece and its sprout
        if planting.sprl is None or single(planting.sprl) <= 0.0:
            raise ValueError("potato needs the length of the sprout at planting (SPRL)")
        if plwt <= 0.0:
            raise ValueError("potato needs the weight of the seed piece (PLWT)")
    method = planting.plme or ""
    if len(method) != 1 or method not in "TSPNRCBHIV":
        raise ValueError(f"invalid planting method {method!r} (PLME)")
    if method == "T" and crop != "RI" and plwt < 0.0:
        raise ValueError("transplant weight (PLWT) must be nonnegative")


class AutPlt:
    """The planting module: its inputs and the ``RATE`` phase."""

    def __init__(
        self,
        automatic: AutomaticPlanting | None,
        iplti: str,
        crop: str,
        yrplt: int,
        yrsim: int,
        *,
        plme: str | None = None,
        pudltime: int = 0,
        first_weather_date: int = -99,
        sdate: int | None = None,
        ideto: str = "Y",
    ) -> None:
        """Read the planting window of the experiment (the ``SEASINIT`` phase).

        ``automatic`` is the planting line of the automatic management, ``iplti`` the planting
        option of the simulation controls, ``crop`` the crop code, ``yrplt`` the reported
        planting date (-99 if there is none) and ``yrsim`` the start of the simulation.
        ``plme`` is the method in the planting details. AUTPLT saves ``pudltime`` across
        runs in the same session, even through a season of a different crop.
        ``first_weather_date`` is the first date of the weather file when its dates have seven
        digits: IPSIM takes the century of the window from it (``Y4K_DOY``), so that a window
        written before the weather file is one of a hundred years later. ``sdate`` is the date
        of the simulation controls (SDATE; -99 if there is none), with which IPSIM compares the
        window whatever the option of the start: a run that starts on the reported planting
        date (START = P) may have a window that opens before it. ``yrsim`` by default. With any
        overview switch (``ideto``) but ``Y`` the overview does not say that the window was
        missed, even if the crop model writes one.
        """
        self.ideto = ideto
        self.iplti = iplti
        self.crop = crop
        self.plme = plme
        self.pudltime = pudltime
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
            self.pwdinf = weather_century(to_yrdoy(automatic.pfrst), first_weather_date)
            self.pwdinl = weather_century(to_yrdoy(automatic.plast), first_weather_date)
            first = yrsim if sdate is None else sdate
            if self.pwdinf < first or self.pwdinl < first:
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
        self._reported = yrplt  # The planting date that the input module passes (IPAPLT)

    def move_dates(self, control: Control) -> None:
        """Move the dates to the season of a seasonal run or to the run of a sequence.

        The end of ``AUTPLT``'s ``INIT`` phase: in the seasons after the first of a seasonal
        run the dates move by a year a season; in a sequence (run mode ``Q``) the planting date
        moves to the first year that puts it on or after the start of the run, which sets the
        years by which the other operations move (``CONTROL % YRDIF``).
        """
        multi, yrsim, yrdif = control.multi, control.yrsim, control.yrdif
        yrplt = self._reported
        if multi > 1:
            if yrplt > 0:
                yrplt = add_years(yrplt, multi - 1)
            if self.pwdinf > 1:
                self.pwdinf = add_years(self.pwdinf, multi - 1)
            if self.pwdinl > 1:
                self.pwdinl = add_years(self.pwdinl, multi - 1)
        if self.crop == "FA":
            yrplt = yrsim
        elif self.iplti in ("A", "F"):
            yrplt = -9999999
        if control.rnmode == "Q":
            if yrplt > 0 and self.crop != "FA":
                yr = int(yrsim / 1000)
                yro = int(yrplt / 1000)
                iplt = yrplt - yro * 1000
                yrdif = yr - yro
                yrplt = (yro + yrdif) * 1000 + iplt
                if yrplt < yrsim:
                    yrdif = yrdif + 1
                    yrplt = (yro + yrdif) * 1000 + iplt
                yrplt = max(yrplt, yrsim)
                control.yrdif = yrdif
            if self.iplti == "R" or (self.iplti in ("A", "F") and yrplt > 0):
                if self.pwdinf < yrsim:
                    self.pwdinf = (int(self.pwdinf / 1000) + yrdif) * 1000 + _doy(self.pwdinf)
                if self.pwdinl < yrsim:
                    self.pwdinl = (int(self.pwdinl / 1000) + yrdif) * 1000 + _doy(self.pwdinl)
            elif self.iplti in ("A", "F") and yrplt < 0:
                # The years come from the end of the planting window; they are not passed on.
                yro = int(self.pwdinl / 1000)
                yrdif = int(yrsim / 1000) - yro
                idate = _doy(self.pwdinl)
                self.pwdinl = (yro + yrdif) * 1000 + idate
                if self.pwdinl < yrsim:
                    yrdif = yrdif + 1
                    self.pwdinl = (yro + yrdif) * 1000 + idate
                self.pwdinf = (int(self.pwdinf / 1000) + yrdif) * 1000 + _doy(self.pwdinf)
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
        *,
        flood: float = 0.0,
    ) -> int:
        """Return the planting date as it is known today (``MgmtOps`` and ``AUTPLT``).

        Until the crop is planted the date is not a day of the simulation: it is negative or,
        once the window has been looked at, 9999999. ``st`` and ``sw`` are the temperature
        and the water content of the soil layers. ``flood`` is the flood depth in mm
        at the start of the day, before irrigation.
        """
        if self.yrplt < 0:
            dap = 0
        else:
            dap = max(0, timdif(self.yrplt, yrdoy))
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

        # Within the planting window. Soil temperature at 10 cm depth. The variables of AUTPLT
        # are REAL: a day at the exact threshold is in or out by their last bit.
        f = single
        i = 1
        xdep = 0.0
        while xdep < 10.0:
            xdep = f(xdep + f(dlayr[i]))
            tsdep = f(st[i])
            i = i + 1

        if iswwat != "N":
            # Average soil moisture as a percentage
            i = 1
            xdep = 0.0
            cumsw = 0.0
            while xdep < self.swpltd:
                xdepl = xdep
                thickness = f(dlayr[i])
                xdep = f(xdep + thickness)
                if thickness <= 0.0:
                    # The soil is shallower than the management depth.
                    xdep = self.swpltd
                    continue
                dtry = min(thickness, f(self.swpltd - xdepl))
                available = max(f(f(sw[i]) - f(ll[i])), 0.0)
                capacity = f(f(dul[i]) - f(ll[i]))
                cumsw = f(cumsw + f(f(dtry * available) / capacity))
                i = i + 1
            avgsw = f(f(cumsw / self.swpltd) * 100.0)

        # The planting date, according to soil temperature and soil moisture
        transplanted = self.crop == "RI" and self.plme in ("T", "N")
        soiltok = self.pttn <= tsdep <= self.ptx
        soilwok = transplanted or self.swpltl <= avgsw <= self.swplth or iswwat == "N"
        if soiltok:
            if transplanted:
                if f(flood) > 25.0 and self.pudltime == 0:
                    # AUTPLT adds to YYYYDDD directly, even across New Year.
                    self.pudltime = 5 + yrdoy
            elif soilwok:
                self.yrplt = yrdoy

        # Forced planting: if the conditions are not met, plant on the last day of the window.
        if self.iplti == "F" and yrdoy == self.pwdinl:
            self.yrplt = yrdoy

        # Too late: the conditions were not met during the window.
        if yrdoy >= self.pwdinl and self.yrplt != yrdoy:
            self.yrplt = -99
            self.mdate = yrdoy
            self.cropstatus = 11  # Failure to plant
            pwdyr, pwdplt = divmod(self.pwdinf, 1000)
            yr, iplt = divmod(self.pwdinl, 1000)
            message = [
                "Conditions not met during defined window for planting",
                f"between DAY {pwdyr:4d} {pwdplt:3d} and DAY {yr:4d} {iplt:3d}",
            ]
            if not soiltok:
                message += [
                    "  ",  # WRITE(MESSAGE(3),*) ' '
                    f"  Soil temperature in management depth: {f_fmt(tsdep, 5, 1)} \xb0C",
                    (
                        f"  not within range of {f_fmt(self.pttn, 5, 1)} and "
                        f"{f_fmt(self.ptx, 5, 1)} \xb0C."
                    ),
                ]
            elif not soilwok:
                message += [
                    "  ",
                    f"  Soil water in management depth: {f_fmt(avgsw, 6, 2)} %ESW",
                    (
                        f"  not within range of {f_fmt(self.swpltl, 6, 2)} and "
                        f"{f_fmt(self.swplth, 6, 2)} %ESW"
                    ),
                ]
            warning("AUTPLT", message)
            if self.ideto == "Y":
                # Format 140 to OVERVIEW.OUT
                overview.write("", f"     {message[0]:78s}", f"     {message[1]:78s}", "")
            return self.yrplt

        # AUTPLT checks for failure first. The scheduled day itself need not
        # meet either temperature or flood conditions again.
        if transplanted and yrdoy == self.pudltime:
            self.yrplt = yrdoy
        return self.yrplt


def _doy(yrdoy: int) -> int:
    """The day of the year of a ``YRDOY``, as ``YR_DOY`` gives it (Fortran's division)."""
    return yrdoy - int(yrdoy / 1000) * 1000
