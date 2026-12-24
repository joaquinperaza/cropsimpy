"""Environmental modifications: changes of the daily weather that the experiment asks for.

A level of environmental modifications (treatment factor ``ME``) holds dated records. From its
date on, and until the date of the next one, a record changes the day length, the solar
radiation, the maximum and the minimum temperature, the rain, the CO2 concentration, the dew
point and the wind of every day: each one by adding an amount to the value of the weather
file (``A``), subtracting it (``S``), multiplying the value by it (``M``) or replacing the
value with it (``R``).

Fortran source: ``Weather/WTHMOD.for`` (``WTHMOD``, ``WTHSET``), its calls in
``Weather/weathr.for``, ``DECL`` of ``Weather/SOLAR.for``, ``DailyWeatherCheck`` of
``Weather/IPWTH_alt.for`` and, for what the input module does with the level of the
experiment, ``InputModule/IPENV.for`` and the formats 90 to 94 of
``InputModule/optempy2k.for``. In the seasons of a seasonal run after the first, and in the
runs of a sequence, the dates of the records move to the year of the season (`WthMod.seasinit`).
"""

from math import atan, sin, tan
from typing import TYPE_CHECKING

from cropsimpy.core.dates import to_yrdoy, weather_century, yr_doy
from cropsimpy.core.fortran import single
from cropsimpy.management.experiment import EnvironmentModifications
from cropsimpy.weather.ipwth import daily_weather_check

if TYPE_CHECKING:
    from cropsimpy.core.control import Control
    from cropsimpy.weather.weathr import WeatherVars

RAD = 3.14159 / 180.0  # DECL has its own value of pi.
# The variables, in the order of WTHADJ: their field in the records of the experiment.
_VARIABLES = ("eday", "erad", "emax", "emin", "erain", "eco2", "edew", "ewind")


def decl(dayl: float, xlat: float) -> float:
    """Return the solar declination (degrees) that gives a day length at a latitude."""
    if xlat >= 0.0 and xlat < 0.1:
        xlat1 = 0.1
        dl = 12.00573
    elif xlat < 0.0 and xlat > -0.1:
        xlat1 = -0.1
        dl = 11.99427
    else:
        dl = dayl
        xlat1 = xlat
    sc = sin((dl - 12.0) / 24.0 * 3.14159)
    xlat1 = tan(RAD * xlat1)
    return atan(sc / xlat1) / RAD


def _written(value: float, decimals: int) -> float:
    """Return an amount as the temporary file of the input module holds it, in four characters.

    A value that does not fit in the field stops DSSAT-CSM, which cannot read it back.
    """
    text = f"{single(value):.{decimals}f}"
    if decimals == 0:
        text = text + "."  # Fortran writes the point of an F4.0.
    if len(text) > 4:
        raise ValueError(
            f"environmental modification: the amount {value} does not fit in the four "
            "characters that DSSAT-CSM keeps of it"
        )
    return float(text)


class WthMod:
    """The environmental modifications of a run: its inputs and the ``RATE`` phase."""

    def __init__(
        self, level: EnvironmentModifications | None, first_weather_date: int = -99
    ) -> None:
        """Read the modifications of the experiment (the ``RUNINIT`` phase).

        ``first_weather_date`` gives the century of the dates
        (`cropsimpy.core.dates.weather_century`).
        """
        self.wmdate: list[int] = []  # Dates from which each record applies, YRDOY
        self.factors: list[list[str]] = []  # A, S, M or R, by record and variable
        self.amounts: list[list[float]] = []
        # Offset and multiplier of each variable. They keep their values from one day to the
        # next, as in DSSAT-CSM.
        self.wthadj: list[list[float]] = [[0.0, 1.0] for _ in _VARIABLES]
        for record in level.modifications if level is not None else []:
            if record.odate is None:
                raise ValueError("an environmental modification has no date")
            factors = []
            amounts = []
            for name in _VARIABLES:
                factor = getattr(record, name + "c") or " "
                amount = getattr(record, name)
                # IPENV: a missing amount is zero.
                amount = 0.0 if amount is None or amount <= -90.0 else amount
                factors.append(factor)
                amounts.append(amount)
            # The temporary file: one decimal, or two for a multiplier of the day length, the
            # radiation or the rain (the first of them that has one) and none for
            # temperatures replaced with -10 or less; the CO2 without decimals, truncated.
            decimals = [1] * 8
            if factors[0] == "M" and amounts[0] <= 10.0:
                decimals[0] = 2
            elif factors[1] == "M" and amounts[1] <= 10.0:
                decimals[1] = 2
            elif factors[4] == "M" and amounts[4] <= 10.0:
                decimals[4] = 2
            elif (factors[2] == "R" and amounts[2] <= -10.0) or (
                factors[3] == "R" and amounts[3] <= -10.0
            ):
                decimals[2] = decimals[3] = 0
            for i in range(8):
                if i == 5:
                    # An integer of four characters
                    if not -999 <= int(amounts[i]) <= 9999:
                        raise ValueError(
                            f"environmental modification: the CO2 amount {amounts[i]} does not "
                            "fit in the four characters that DSSAT-CSM keeps of it"
                        )
                    amounts[i] = float(int(amounts[i]))
                else:
                    amounts[i] = _written(amounts[i], decimals[i])
            self.wmdate.append(weather_century(to_yrdoy(record.odate), first_weather_date))
            self.factors.append(factors)
            self.amounts.append(amounts)
        self.nev = len(self.wmdate)
        self.wmdate_read = list(self.wmdate)  # The dates as the input module writes them

    def seasinit(self, control: "Control") -> None:
        """Read the modifications again at the start of a season (the ``SEASINIT`` phase).

        The dates are those of the experiment, moved to the year of the season in the seasons of
        a seasonal run after the first, and to the year of the start in a sequence, when the
        first of them is before the start of the simulation. No weather changes that day.
        """
        self.wmdate = list(self.wmdate_read)
        nev = self.nev
        yrsim = control.yrsim
        # Adjust for multi year runs
        if control.multi > 1 and nev > 0 and self.wmdate[0] < yrsim:
            for i in range(nev):
                yr, wdate = yr_doy(self.wmdate[i])
                self.wmdate[i] = (yr + control.multi - 1) * 1000 + wdate
        # Adjust for crop rotations
        if control.rnmode == "Q" and nev > 0 and self.wmdate[0] < yrsim:
            yrs, _isim = yr_doy(yrsim)
            yr, _wdate = yr_doy(self.wmdate[0])
            wyrdif = yrs - yr
            for i in range(nev):
                yr, wdate = yr_doy(self.wmdate[i])
                self.wmdate[i] = (yr + wyrdif) * 1000 + wdate

    def rate(
        self,
        yyddd: int,
        v: "WeatherVars",
        fileww: str = "",
        control: "Control | None" = None,
        *,
        real: bool = False,
    ) -> int:
        """Change the weather of a day, before the variables derived from it are computed.

        Returns -99, or the day if the modified weather has errors (``DailyWeatherCheck``):
        DSSAT-CSM then ends the season on that day, and the day goes on with the modified
        weather. ``fileww`` is the weather file the messages name.
        """
        if self.nev == 0:
            return -99
        wmodb = "N"
        # The last record whose date is not after today.
        i = 1
        while i <= self.nev and yyddd >= self.wmdate[i - 1]:
            i = i + 1
        i = i - 1
        wthadj = self.wthadj
        if i >= 1 and i <= self.nev:
            for vnum in range(8):
                if _wthset(self.amounts[i - 1][vnum], self.factors[i - 1][vnum], wthadj[vnum]):
                    wmodb = "Y"
        if wmodb != "Y":
            return -99

        def changed(vnum: int) -> bool:
            return abs(wthadj[vnum][0]) > 0.001 or abs(single(wthadj[vnum][1] - 1.0)) > 0.0001

        def adjust(vnum: int, value: float) -> float:
            # WTHADJ(1,I) + X * WTHADJ(2,I), in REAL for the crops simulated in REAL: 19.7
            # minus 4 is then 15.700001, not the REAL nearest to 15.7.
            if real:
                return single(
                    single(wthadj[vnum][0]) + single(single(value) * single(wthadj[vnum][1]))
                )
            return wthadj[vnum][0] + value * wthadj[vnum][1]

        # Day length. The declination is the one that gives it, so that sunrise, sunset and
        # the hourly values agree with it; the day length with twilight changes likewise.
        if changed(0):
            v.dayl = adjust(0, v.dayl)
            if real:
                v.snup = single(12.0 - single(v.dayl / 2.0))
                v.sndn = single(12.0 + single(v.dayl / 2.0))
            else:
                v.snup = 12.0 - v.dayl / 2.0
                v.sndn = 12.0 + v.dayl / 2.0
            if real:
                from cropsimpy.weather._real import decl_real

                v.dec = decl_real(v.dayl, v.xlat)
            else:
                v.dec = decl(v.dayl, v.xlat)
            v.twilen = adjust(0, v.twilen)

        # Radiation: PAR and SRAD are adjusted together.
        if changed(1):
            hold = adjust(1, v.srad)
            hold = max(0.05, hold)
            if v.par > 0.0:
                if real:
                    v.par = single(single(single(v.par) * hold) / single(v.srad))
                else:
                    v.par = v.par * hold / v.srad
            v.srad = hold

        # Maximum and minimum temperature
        if changed(2):
            v.tmax = adjust(2, v.tmax)
        if changed(3):
            v.tmin = adjust(3, v.tmin)

        # Precipitation
        if changed(4):
            v.rain = adjust(4, v.rain)
            v.rain = max(v.rain, 0.0)

        # CO2
        if changed(5):
            v.co2 = adjust(5, v.co2)

        # Humidity (dew point)
        if changed(6):
            v.tdew = adjust(6, v.tdew)

        # Wind speed
        if changed(7):
            v.windsp = adjust(7, v.windsp)

        # DailyWeatherCheck: an error (WeatherError 72 to 76) ends the season today.
        if control is None:
            from cropsimpy.core.control import Control

            control = Control(yrdoy=yyddd)
        v.srad, yrend = daily_weather_check(
            control, "WTHMOD", fileww, v.rain, 0, v.srad, v.tmax, v.tmin, yyddd
        )
        return yrend


def _wthset(amount: float, typec: str, wthadj: list[float]) -> bool:
    """Set the offset and the multiplier of a variable (``WTHSET``). True if it changes."""
    if typec == "A" and abs(amount) > 1.0e-5:
        # Add the amount to the weather value.
        wthadj[0] = amount
        wthadj[1] = 1.0
        return True
    if typec == "S" and abs(amount) > 1.0e-5:
        # Subtract it.
        wthadj[0] = -amount
        wthadj[1] = 1.0
        return True
    if typec == "M" and abs(single(amount - 1.0)) > 1.0e-5:
        # Multiply the weather value by the amount.
        wthadj[0] = 0.0
        wthadj[1] = amount
        return True
    if typec == "R":
        # Replace the weather value with the amount.
        wthadj[0] = amount
        wthadj[1] = 0.0
        return True
    # No change to the weather value
    wthadj[0] = 0.0
    wthadj[1] = 1.0
    return False
