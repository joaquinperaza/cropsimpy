"""Dates as DSSAT-CSM stores them.

DSSAT-CSM keeps a date in one integer, ``YRDOY`` = year * 1000 + day of year (15 January 1982 is
``1982015``). cropsimpy uses `datetime.date` in its data classes and converts to ``YRDOY``
where a translated routine compares or stores dates as integers.

Fortran sources: ``Utilities/DATES.for`` (``YR_DOY``, ``YDOY``, ``INCYD``, ``TIMDIF``,
``Y4K_DOY``) and ``Utilities/CSUTS.for`` (``CSTIMDIF``, ``CSINCDAT``).
"""

from datetime import date, timedelta
from functools import cache
from typing import Self

# Two-digit years up to this value belong to the 2000s, the rest to the 1900s (Y4K_DOY).
CENTURY_CROSSOVER = 35


@cache
def _before_year(year: int) -> int:
    """What the ordinal of a date of the year lacks to be its ``YRDOY``."""
    return year * 1000 - date(year, 1, 1).toordinal() + 1


class Undated(date):
    """A ``YRDOY`` that is no day of the calendar, where DSSAT-CSM counts days from a missing date.

    A simulation that starts on a date that the experiment does not give (``START = E`` without
    the emergence date) starts on -99, and its next season on 901. It comes before every date of
    the calendar.

    Two of them are the same date when they have the same ``YRDOY``, and they are ordered by it,
    as DSSAT-CSM compares the integers: the starts of the seasons of a run (-99, 901, 1901) are
    different dates and different keys of a dictionary. None of them equals a date of the
    calendar.
    """

    yrdoy: int

    def __new__(cls, yrdoy: int) -> Self:
        self = super().__new__(cls, 1, 1, 1)
        self.yrdoy = yrdoy
        return self

    def __reduce__(self) -> tuple[type["Undated"], tuple[int]]:  # type: ignore[override]
        return Undated, (self.yrdoy,)  # A date copies its year, month and day

    def __add__(self, other: timedelta) -> "Undated":  # type: ignore[override]
        return Undated(incyd_run(self.yrdoy, other.days))

    def __sub__(self, other):  # type: ignore[no-untyped-def, override]
        if isinstance(other, timedelta):
            return Undated(incyd_run(self.yrdoy, -other.days))
        return timedelta(days=timdif(to_yrdoy(other), self.yrdoy))

    def __rsub__(self, other: date) -> timedelta:
        return timedelta(days=timdif(self.yrdoy, to_yrdoy(other)))

    @property
    def year(self) -> int:  # type: ignore[override]
        return _int(self.yrdoy, 1000)

    # The comparisons of `date` look at the year, the month and the day, which are the same in
    # every instance. Python asks these first when the other side is a date of the calendar.
    def __eq__(self, other: object) -> bool:
        if isinstance(other, Undated):
            return self.yrdoy == other.yrdoy
        return False if isinstance(other, date) else NotImplemented

    def __ne__(self, other: object) -> bool:
        if isinstance(other, Undated):
            return self.yrdoy != other.yrdoy
        return True if isinstance(other, date) else NotImplemented

    def __lt__(self, other: date) -> bool:
        if isinstance(other, Undated):
            return self.yrdoy < other.yrdoy
        return True if isinstance(other, date) else NotImplemented

    def __le__(self, other: date) -> bool:
        if isinstance(other, Undated):
            return self.yrdoy <= other.yrdoy
        return True if isinstance(other, date) else NotImplemented

    def __gt__(self, other: date) -> bool:
        if isinstance(other, Undated):
            return self.yrdoy > other.yrdoy
        return False if isinstance(other, date) else NotImplemented

    def __ge__(self, other: date) -> bool:
        if isinstance(other, Undated):
            return self.yrdoy >= other.yrdoy
        return False if isinstance(other, date) else NotImplemented

    def __hash__(self) -> int:
        return hash((Undated, self.yrdoy))

    def __repr__(self) -> str:
        return f"Undated({self.yrdoy})"


def to_yrdoy(day: date) -> int:
    """Return the ``YRDOY`` integer of a date."""
    if type(day) is Undated:
        return day.yrdoy
    # Without timetuple(): a weather file of 26 years has 9,500 dates to convert
    return day.toordinal() + _before_year(day.year)


def from_yrdoy(yrdoy: int) -> date:
    """Return the date of a ``YRDOY`` integer. Two-digit years are expanded first."""
    year, doy = divmod(expand_year(yrdoy), 1000)
    return date(year, 1, 1) + timedelta(days=doy - 1)


def start_date(yrsim: int) -> date:
    """Return the date of the start of a season, which may be none of the calendar (`Undated`).

    The seasons after the first of a seasonal run that starts on -99 start on 901, 1901...
    """
    return from_yrdoy(yrsim) if yrsim > 99366 else Undated(yrsim)


def expand_year(yrdoy: int) -> int:
    """Turn a two-digit-year ``YYDOY`` into a four-digit-year ``YRDOY`` (``Y4K_DOY``).

    Values that already have a four-digit year, and missing values (zero or negative), are
    returned unchanged.
    """
    if 0 < yrdoy <= 99366:
        year, doy = divmod(yrdoy, 1000)
        century = 2000 if year <= CENTURY_CROSSOVER else 1900
        return (century + year) * 1000 + doy
    return yrdoy


def y4k_doy(yrdoy: int, first_weather_date: int = -99) -> int:
    """Return a date of five digits with the year that ``Y4K_DOY`` gives it.

    ``first_weather_date`` is the first date of the weather file of the run when the input
    module found it with seven digits (``FirstWeatherDate``, see
    `cropsimpy.weather.weathr.first_weather_date`): the date then lies in the hundred years that
    start on it, and DSSAT-CSM stops if it does not. Without it the year is the one of
    `expand_year`.
    """
    if first_weather_date > 0 and 0 < yrdoy <= 99366:
        new = first_weather_date // 100000 * 100000 + yrdoy
        if new < first_weather_date:
            new = (first_weather_date + 99000) // 100000 * 100000 + yrdoy
        if new < first_weather_date or new > first_weather_date + 99000:
            raise ValueError(
                f"the date {yrdoy:05d} is not in the hundred years that start on the first "
                f"date of the weather file, {first_weather_date} (Y4K_DOY)"
            )
        return new
    return expand_year(yrdoy)


def weather_century(yrdoy: int, first_weather_date: int = -99) -> int:
    """Return a date of an experiment as DSSAT-CSM reads it from its five digits in FileX.

    A FileX holds a date as ``YYDDD``. With a weather file whose dates have seven digits the
    input module puts it in the hundred years that start on the first date of that file
    (`y4k_doy`), which is another year than the one of the date when the date is before the
    weather file: 50125 is a day of 2050 with the weather of 2050, and 14125 one of 2114 with
    that of 2016. Without such a file the date is the one that the reader of the experiment
    gives (`expand_year`, also for a date of a few digits: 21 is the day 21 of 2000). A missing
    date stays as it is.
    """
    if yrdoy <= 0:
        return yrdoy
    if first_weather_date <= 0:
        return expand_year(yrdoy)
    return y4k_doy(yrdoy % 100000, first_weather_date)


def yr_doy(yrdoy: int) -> tuple[int, int]:
    """Split a ``YRDOY`` integer into ``(year, day of year)``.

    Fortran's division truncates toward zero: -99 is the day -99 of the year 0.
    """
    if yrdoy >= 0:
        return divmod(yrdoy, 1000)
    year = _int(yrdoy, 1000)
    return year, yrdoy - year * 1000


def add_years(yrdoy: int, years: int) -> int:
    """Move a ``YRDOY`` date by a number of years, keeping its day of the year.

    That is how DSSAT-CSM moves the dates of the operations in the seasons of a seasonal run
    and in the runs of a sequence: ``(YR + MULTI - 1) * 1000 + IDATE``. Day 366 stays day 366
    in a year that has 365 days, as in DSSAT.
    """
    yr = int(yrdoy / 1000)  # YR_DOY: Fortran's division, which truncates toward zero
    doy = yrdoy - yr * 1000
    return (yr + years) * 1000 + doy


def incyd(yrdoy: int, days: int) -> int:
    """Return the ``YRDOY`` that lies ``days`` after a date of the calendar (before it if negative).

    A date of five digits (``YYDDD``) gets its four-digit year first, as in `from_yrdoy`: the
    day after 81365 is 1982001. A missing date (zero or negative) is no day of the calendar and
    is advanced as `incyd_run` does.
    """
    if yrdoy > 0:
        return to_yrdoy(from_yrdoy(yrdoy) + timedelta(days=days))
    return incyd_run(yrdoy, days)


def incyd_run(yrdoy: int, days: int) -> int:
    """Return the date of a run that lies ``days`` after ``yrdoy`` (``INCYD``).

    The date of a run with a start that the experiment does not give is none of the calendar
    (`Undated`): it goes -99, 901, 2170, numbers of up to five digits that are not ``YYDDD``
    dates. They are advanced with a literal translation of ``INCYD``, which adds no century
    (the day after 81365 is 82001). A date with a four-digit year gives what `incyd` gives.
    """
    if yrdoy > 99366:
        return to_yrdoy(from_yrdoy(yrdoy) + timedelta(days=days))
    yr = _int(yrdoy, 1000)
    doy = yrdoy - yr * 1000 + days
    while not 0 < doy <= _endyr(yr):
        if doy > 0:
            doy -= _endyr(yr)
            yr += 1
        else:
            yr -= 1
            doy += _endyr(yr)
    return yr * 1000 + doy


def incdat(yrdoy: int, days: int) -> int:
    """Return the ``YRDOY`` that lies ``days`` after ``yrdoy`` (``INCDAT``).

    `incyd` gives the same day before a date of the calendar. Past the end of a year this one
    counts every year with the days of the first: the day before 901 is 2168, not 2169.
    """
    yr = _int(yrdoy, 1000)
    doy = yrdoy - yr * 1000 + days
    ndyr = _endyr(yr)
    while doy > ndyr:
        yr += 1
        doy -= ndyr
    while doy <= 0:
        yr -= 1
        doy += _endyr(yr)
    return yr * 1000 + doy


def _endyr(yr: int) -> int:
    """Return the days of a year (``ENDYR``)."""
    return 366 if yr % 4 == 0 and (yr % 100 != 0 or yr % 400 == 0) else 365


def doyc(yr: int, doy: int) -> int:
    """Return the day of the century of a year and a day of the year (``DOYC``).

    Every fourth year counts as a leap year, with no exception for century years.
    """
    nleap = _int(yr - 1, 4)
    return nleap * 366 + (yr - nleap - 1) * 365 + doy


def timdif(yrdoy1: int, yrdoy2: int) -> int:
    """Return the number of days from ``yrdoy1`` to ``yrdoy2`` (``TIMDIF``).

    A literal translation: DSSAT-CSM calls it with placeholder dates too (-99 for a date that
    is not known, 9999999 for a planting that has not happened yet), and the management
    modules rely on what it returns for them: days since the year 0 for the first, a negative
    number for the second.
    """
    difference = yrdoy2 - yrdoy1
    # If the time difference involves a change of year, use the days of the century.
    if difference > 365 or difference < -365:
        yr1 = _int(yrdoy1, 1000)
        yr2 = _int(yrdoy2, 1000)
        difference = doyc(yr2, yrdoy2 - yr2 * 1000) - doyc(yr1, yrdoy1 - yr1 * 1000)
    return difference


def _int(numerator: int, denominator: int) -> int:
    """Return ``INT(numerator / denominator)`` of integers: truncated toward zero."""
    quotient = abs(numerator) // denominator
    return quotient if numerator >= 0 else -quotient


def cstimdif(yrdoy1: int, yrdoy2: int) -> int:
    """Return the number of days from ``yrdoy1`` to ``yrdoy2`` as ``CSTIMDIF`` computes it.

    This is a literal translation, kept because the CROPSIM modules call it with placeholder
    dates (``9999999`` for "not reached yet") and rely on the sign of what comes back.
    """
    difference = yrdoy2 - yrdoy1
    if -365 <= difference <= 365:
        return difference
    return _day_of_century(yrdoy2, after=yrdoy1) - _day_of_century(yrdoy1)


def _day_of_century(yrdoy: int, after: int | None = None) -> int:
    def strip_century(value: int) -> int:
        if value > 2000000:
            value -= 2000000
        if value > 1900000:
            value -= 1900000
        return value

    year, doy = divmod(strip_century(yrdoy), 1000)
    leap_years = (year - 1) // 4 if year >= 1 else -((1 - year) // 4)  # Fortran truncates
    day = leap_years * 366 + (year - leap_years - 1) * 365 + doy
    if after is not None and year < strip_century(after) // 1000:
        day += 36524
    return day


def csincdat(yrdoy: int, days: int) -> int:
    """Return the ``YRDOY`` that lies ``days`` after ``yrdoy`` as ``CSINCDAT`` computes it.

    Every fourth year counts as a leap year, with no exception for century years.
    """

    def days_in(year: int) -> int:
        return 366 if year % 4 == 0 else 365

    year, doy = divmod(yrdoy, 1000)
    doy += days
    while doy > days_in(year):
        doy -= days_in(year)
        year += 1
    while doy <= 0:
        year -= 1
        doy += days_in(year)
    return year * 1000 + doy
