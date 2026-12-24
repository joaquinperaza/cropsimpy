"""The end of the season: harvest (DSSAT-CSM ``AUTHAR``).

Every day, once the crop has integrated, the management module decides whether the season
ends, according to the harvest option of the simulation controls (``HARVS``):

| Value | The season ends                                                                   |
| ----- | --------------------------------------------------------------------------------- |
| ``M`` | At the maturity that the crop model reports.                                      |
| ``R`` | On the date reported in the harvest level (the last one, if there are several). ``W``, ``X``, ``Y`` and ``Z``, which ask a forage model to mow, end the season likewise. |
| ``D`` | The reported number of days after planting.                                       |
| ``G`` | On the day the crop reaches the reported growth stage (``HSTG``).                 |
| ``A`` | Automatic: after maturity, from ``HFRST`` days after it and until ``HLAST``, on the first day in which the water of the soil is within the limits of the automatic planting; the day after ``HLAST`` if none is. |

The module also gives the crop the fractions of the product and of the by-product that are
taken from the field.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Management/AUTHAR.for`` (``AUTHAR``, ``IPAHAR``) and, for what the input
module does with the harvest level of the experiment, ``IPHAR`` in ``InputModule/IPMAN.for``
and ``InputModule/IPSIM.for``. The date shifts of seasonal and sequence runs are not
translated.
"""

from collections.abc import Sequence

from cropsimpy.core import overview
from cropsimpy.core.control import Control
from cropsimpy.core.dates import add_years, timdif, to_yrdoy, weather_century
from cropsimpy.core.fortran import as_written, single
from cropsimpy.core.messages import warning
from cropsimpy.management.experiment import AutomaticHarvest, AutomaticPlanting, Harvest

# Harvest options that end the season on the reported date.
_REPORTED = ("R", "W", "X", "Y", "Z")


class AutHar:
    """The harvest module: its inputs and the ``INTEGR`` phase."""

    def __init__(
        self,
        level: Harvest | None,
        automatic: AutomaticHarvest | None,
        ihari: str,
        yrsim: int,
        planting: AutomaticPlanting | None = None,
        first_weather_date: int = -99,
    ) -> None:
        """Read the harvest of the experiment (the ``SEASINIT`` phase).

        ``level`` is the harvest level of the treatment, if it has one, ``automatic`` the
        harvest line of the automatic management, ``ihari`` the harvest option of the
        simulation controls and ``yrsim`` the start of the simulation. ``planting`` is the
        planting line of the automatic management: the automatic harvest uses its limits of
        soil water. ``first_weather_date`` is the first date of the weather file when its dates
        have seven digits: the input module takes the century of the reported dates and of the
        latest date of the automatic harvest from it (``Y4K_DOY``).
        """
        if ihari not in ("M", "D", "G", "A", *_REPORTED):
            # DSSAT-CSM stops on the first day: invalid harvest code.
            raise ValueError(f"harvest option HARVS = {ihari!r} is not one of DSSAT-CSM")
        self.ihari = ihari
        self.hdate: list[int] = []  # Harvest dates, YRDOY, or days after planting
        self.hstg: list[int] = []  # Growth stages at harvest, numbers of their codes
        hpc: list[float] = []  # Product harvested, %
        hbpc: list[float] = []  # By-product harvested, %
        self.yrend = -99  # Last day of the season, once it is known
        # 1: harvest at maturity; 2: on the reported date; 3: at the reported growth stage;
        # 6: automatic harvest within its window; 11: after its window
        self.cropstatus = -99
        self.hearly = 0  # First day of the window of the automatic harvest, YRDOY
        # Multi-harvest: the index of the next reported harvest (NPHAR) and the flag that the
        # day reached it (MHARVEST % HARVF), which the fresh weight routine of CROPGRO reads
        # the day after. Only the options of reported dates set the flag: with any other it
        # keeps the value that the run before left (`Land` hands it on).
        self.nphar = 1
        self.harvf = 0

        if level is None and ihari not in ("M", "A"):
            raise ValueError(f"harvest option HARVS = {ihari} needs a harvest level")
        # Input module (IPHAR): the harvests before the start of the simulation are dropped,
        # the product harvested defaults to 100% and the by-product to none.
        for event in level.events if level is not None else []:
            if ihari == "D":
                # The reported value is a number of days after planting. IPHAR reads the
                # cell as a number whatever it looks like: one that the reader of the file
                # took for a date (00200) is the number of its five digits.
                if event.hday is not None:
                    date = event.hday
                elif event.hdate is not None:
                    date = to_yrdoy(event.hdate) % 100000
                else:
                    raise ValueError(
                        "harvest on days after planting (HARVS = D) needs a number of days"
                    )
            elif event.hdate is None:
                if ihari in _REPORTED:
                    raise ValueError("a harvest has no date")
                date = -99 if event.hday is None else event.hday
            else:
                date = to_yrdoy(event.hdate)
            if ihari in _REPORTED:
                date = weather_century(date, first_weather_date)
            if ihari in _REPORTED and date < yrsim:
                continue
            percent = -99.0 if event.hpc is None else event.hpc
            if percent < -1.0e-4:
                percent = 100.0
            by_product = -99.0 if event.hbpc is None else event.hbpc
            if by_product < 1.0e-4:
                by_product = 0.0
            self.hdate.append(date)
            # IPAHAR reads the last two characters of the stage code as a number.
            code = (event.hstg or "").strip()
            try:
                self.hstg.append(int(code[3:5]))
            except ValueError:
                self.hstg.append(-99)
            # The percentages reach the module without decimals.
            hpc.append(as_written(percent, 0))
            hbpc.append(as_written(by_product, 0))
        if ihari in _REPORTED and not self.hdate:
            raise ValueError(f"harvest on the reported date (HARVS = {ihari}) needs a harvest date")
        if ihari == "G" and not (level.events[0].hstg or "").strip():
            raise ValueError("harvest at a growth stage (HARVS = G) needs the stage (HSTG)")

        # Input module (IPSIM): the automatic harvest, with its defaults. The earliest day
        # is a number of days after maturity and the latest a date, which is only read when
        # the harvest is automatic.
        hdlay = -99 if automatic is None or automatic.hfrst is None else automatic.hfrst
        hpp = -99.0 if automatic is None or automatic.hpcnp is None else automatic.hpcnp
        hrp = -99.0 if automatic is None or automatic.hpcnr is None else automatic.hpcnr
        if hpp < 0.0:
            hpp = 100.0
        hrp = max(hrp, 0.0)
        self.hdlay = hdlay
        self.hlate = -99
        if ihari == "A":
            if automatic is None or automatic.hlast is None:
                raise ValueError("automatic harvest (HARVS = A) needs its latest date (HLAST)")
            self.hlate = weather_century(to_yrdoy(automatic.hlast), first_weather_date)

        def limit(name: str) -> float:
            given = getattr(planting, name) if planting is not None else None
            return as_written(-99.0 if given is None else given, 0)

        self.swpltl = limit("ph2ol")
        self.swplth = limit("ph2ou")
        self.swpltd = limit("ph2od")

        # IPAHAR: without a harvest level the percentages are those of the automatic harvest.
        if not self.hdate:
            hpc = [as_written(hpp, 0)]
            hbpc = [as_written(hrp, 0)]
        if hpc[0] < 0.0:
            hpc[0] = 100.0
        hbpc[0] = max(hbpc[0], 0.0)
        # Fractions of the product and of the by-product harvested
        self.harvfrac = (hpc[0] / 100.0, hbpc[0] / 100.0)

    def move_dates(self, control: Control) -> None:
        """Move the harvest dates to the season of a seasonal run or to a run of a sequence.

        ``AUTHAR``'s ``INIT`` phase: a year a season in the seasons after the first of a
        seasonal run; by the years of the sequence (``CONTROL % YRDIF``) in a sequence or farm
        run, if the first date is before the start of the run.
        """
        multi = control.multi
        nhar = len(self.hdate)
        if multi > 1:
            if nhar > 0 and self.ihari != "D":
                self.hdate = [add_years(date, multi - 1) for date in self.hdate]
            if self.ihari == "A":
                self.hlate = add_years(self.hlate, multi - 1)
        if control.rnmode in ("F", "Q"):
            yrsim, yrdif = control.yrsim, control.yrdif
            if nhar > 0 and self.hdate[0] < yrsim and self.ihari != "D":
                self.hdate = [add_years(date, yrdif) for date in self.hdate]
            if self.ihari == "A" and self.hlate < yrsim:
                self.hlate = add_years(self.hlate, yrdif)

    def integr(
        self,
        yrdoy: int,
        mdate: int,
        cropstatus: int,
        yrplt: int = -99,
        stgdoy: Sequence[int] = (),
        iswwat: str = "Y",
        dlayr: Sequence[float] = (),
        dul: Sequence[float] = (),
        ll: Sequence[float] = (),
        sw: Sequence[float] = (),
    ) -> int:
        """Return the last day of the season, or -99 while it is not known.

        ``mdate`` is the maturity date that the crop model reports (-99 before maturity),
        ``cropstatus`` its status (12 and 13 are a crop that failed to germinate or emerge),
        ``yrplt`` the planting date and ``stgdoy`` the dates of the growth stages of the crop.
        The automatic harvest looks at the water content of the layers, ``sw``.
        """
        if yrdoy == self.yrend:
            return self.yrend

        # The simulation stops if the crop failed to germinate or to emerge.
        if cropstatus in (12, 13):
            self.yrend = yrdoy
            return self.yrend

        ihari = self.ihari
        if ihari == "M":
            # Harvest at maturity
            self.yrend = mdate
            self.cropstatus = 1
        elif ihari in _REPORTED:
            # Harvest on the reported date
            if yrdoy >= self.hdate[-1]:
                self.yrend = self.hdate[-1]
                self.cropstatus = 2
            self.harvf = 0
            if yrdoy >= self.hdate[self.nphar - 1]:
                self.harvf = 1
                if self.nphar < len(self.hdate):
                    self.nphar = self.nphar + 1
        elif ihari == "D":
            # Harvest on the reported day after planting
            dap = max(0, timdif(yrplt, yrdoy))
            if dap >= self.hdate[0]:
                self.yrend = yrdoy
                self.cropstatus = 2
        elif ihari == "G":
            # Harvest at the reported growth stage
            for i in range(1, 14):
                if self.hstg[0] == i and i < len(stgdoy) and yrdoy == stgdoy[i]:
                    self.yrend = yrdoy
                    self.cropstatus = 3
                    return self.yrend
        elif ihari == "A":
            # Harvest within the window if the conditions are met
            if yrdoy < mdate or mdate == -99:
                # Harvest maturity is not reached yet.
                return self.yrend
            if yrdoy == mdate:
                # Reached today: the earliest harvest day. The days are added to the
                # number of the date, as in DSSAT-CSM.
                self.hearly = yrdoy + self.hdlay
            elif yrdoy > mdate:
                if yrdoy < self.hearly:
                    return self.yrend  # Too early
                if yrdoy > self.hlate:
                    # Too late: the harvest is taken to happen on the first day after the
                    # window, to end the simulation.
                    yrearly, dearly = divmod(self.hearly, 1000)
                    yr, idate = divmod(self.hlate, 1000)
                    message = [
                        "Conditions not met during defined window for harvesting",
                        f"between DAY {yrearly:4d} {dearly:3d} and DAY {yr:4d} {idate:3d}",
                    ]
                    warning("AUTHAR", message)
                    # Format 120 to OVERVIEW.OUT
                    overview.write("", f"     {message[0]:78s}", f"     {message[1]:78s}", "")
                    self.yrend = yrdoy
                    self.cropstatus = 11
                    return self.yrend
                # Today is within the harvest window.
                if iswwat == "Y":
                    # Average soil moisture as a percentage, with REAL variables
                    f = single
                    i = 1
                    xdep = 0.0
                    cumsw = 0.0
                    while xdep < self.swpltd:
                        xdepl = xdep
                        thickness = f(dlayr[i])
                        xdep = f(xdep + thickness)
                        dtry = min(thickness, f(self.swpltd - xdepl))
                        available = max(f(f(sw[i]) - f(ll[i])), 0.0)
                        capacity = f(f(dul[i]) - f(ll[i]))
                        cumsw = f(cumsw + f(f(dtry * available) / capacity))
                        i = i + 1
                    avgsw = f(f(cumsw / self.swpltd) * 100.0)
                    if avgsw >= self.swpltl and avgsw <= self.swplth:
                        self.yrend = yrdoy
                        self.cropstatus = 6
                else:
                    # Soil water is not simulated: the conditions are taken as met.
                    self.yrend = yrdoy
                    self.cropstatus = 6
        return self.yrend
