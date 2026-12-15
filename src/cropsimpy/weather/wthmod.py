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
``InputModule/optempy2k.for``. The date shifts of seasonal and sequence runs are not
translated.
"""

from math import atan, sin, tan
from typing import TYPE_CHECKING

from cropsimpy.core.dates import to_yrdoy
from cropsimpy.core.fortran import nint, single
from cropsimpy.management.experiment import EnvironmentModifications

if TYPE_CHECKING:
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

    def __init__(self, level: EnvironmentModifications | None) -> None:
        """Read the modifications of the experiment (the ``RUNINIT`` phase)."""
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
            self.wmdate.append(to_yrdoy(record.odate))
            self.factors.append(factors)
            self.amounts.append(amounts)
        self.nev = len(self.wmdate)

    def rate(self, yyddd: int, v: "WeatherVars") -> None:
        """Change the weather of a day, before the variables derived from it are computed."""
        if self.nev == 0:
            return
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
            return

        def changed(vnum: int) -> bool:
            return abs(wthadj[vnum][0]) > 0.001 or abs(wthadj[vnum][1] - 1.0) > 0.0001

        # Day length. The declination is the one that gives it, so that sunrise, sunset and
        # the hourly values agree with it; the day length with twilight changes likewise.
        if changed(0):
            v.dayl = wthadj[0][0] + v.dayl * wthadj[0][1]
            v.snup = 12.0 - v.dayl / 2.0
            v.sndn = 12.0 + v.dayl / 2.0
            v.dec = decl(v.dayl, v.xlat)
            v.twilen = wthadj[0][0] + v.twilen * wthadj[0][1]

        # Radiation: PAR and SRAD are adjusted together.
        if changed(1):
            hold = wthadj[1][0] + v.srad * wthadj[1][1]
            hold = max(0.05, hold)
            if v.par > 0.0:
                v.par = v.par * hold / v.srad
            v.srad = hold

        # Maximum and minimum temperature
        if changed(2):
            v.tmax = wthadj[2][0] + v.tmax * wthadj[2][1]
        if changed(3):
            v.tmin = wthadj[3][0] + v.tmin * wthadj[3][1]

        # Precipitation
        if changed(4):
            v.rain = wthadj[4][0] + v.rain * wthadj[4][1]
            v.rain = max(v.rain, 0.0)

        # CO2
        if changed(5):
            v.co2 = wthadj[5][0] + v.co2 * wthadj[5][1]

        # Humidity (dew point)
        if changed(6):
            v.tdew = wthadj[6][0] + v.tdew * wthadj[6][1]

        # Wind speed
        if changed(7):
            v.windsp = wthadj[7][0] + v.windsp * wthadj[7][1]

        # DailyWeatherCheck
        if (
            v.srad < 0.0
            or v.srad > 100.0
            or v.rain < 0.0
            or (nint(v.tmax * 100.0) == 0 and nint(v.tmin * 100.0) == 0)
            or v.tmax < v.tmin
        ):
            raise ValueError(
                f"error in the weather data of {yyddd} after the environmental modifications: "
                f"SRAD {v.srad}, TMAX {v.tmax}, TMIN {v.tmin}, RAIN {v.rain}"
            )
        if v.srad < 0.1:
            v.srad = 0.1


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
    if typec == "M" and abs(amount - 1.0) > 1.0e-5:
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
