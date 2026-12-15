"""Dates as DSSAT-CSM stores them.

DSSAT-CSM keeps a date in one integer, ``YRDOY`` = year * 1000 + day of year (15 January 1982 is
``1982015``). cropsimpy uses `datetime.date` in its data classes and converts to ``YRDOY``
where a translated routine compares or stores dates as integers.

Fortran sources: ``Utilities/DATES.for`` (``YR_DOY``, ``YDOY``, ``INCYD``, ``TIMDIF``,
``Y4K_DOY``) and ``Utilities/CSUTS.for`` (``CSTIMDIF``, ``CSINCDAT``).
"""

from datetime import date, timedelta

# Two-digit years up to this value belong to the 2000s, the rest to the 1900s (Y4K_DOY).
CENTURY_CROSSOVER = 35


def to_yrdoy(day: date) -> int:
    """Return the ``YRDOY`` integer of a date."""
    return day.year * 1000 + day.timetuple().tm_yday


def from_yrdoy(yrdoy: int) -> date:
    """Return the date of a ``YRDOY`` integer. Two-digit years are expanded first."""
    year, doy = divmod(expand_year(yrdoy), 1000)
    return date(year, 1, 1) + timedelta(days=doy - 1)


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


def yr_doy(yrdoy: int) -> tuple[int, int]:
    """Split a ``YRDOY`` integer into ``(year, day of year)``."""
    return divmod(yrdoy, 1000)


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
    """Return the ``YRDOY`` that lies ``days`` after ``yrdoy`` (before it if negative)."""
    return to_yrdoy(from_yrdoy(yrdoy) + timedelta(days=days))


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
