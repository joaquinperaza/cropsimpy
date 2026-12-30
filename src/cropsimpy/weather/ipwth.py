"""The checks of the weather data and the messages of the weather input (``IPWTH``).

DSSAT-CSM checks every day of weather it reads, generates or modifies, and writes what it finds
to ``WARNING.OUT`` and ``INFO.OUT``: the headers found in a weather file, the defaults taken for
a missing annual temperature or amplitude, a radiation below 1 MJ/m2, maximum and minimum
temperatures that are nearly the same, and the errors that end a season (a missing record,
negative rain...). The routines here are those checks and messages; `cropsimpy.weather.weathr`
calls them as ``IPWTH`` and ``WEATHR`` do, `cropsimpy.weather.wgen` for generated weather and
`cropsimpy.weather.wthmod` for modified weather.

The messages name the weather file and the line of a record, as DSSAT-CSM does. DSSAT-CSM
prints the path where it found the file (``///opt/dssat/Weather/UFGA8201.WTH``); cropsimpy
prints the path the file was read from, as it was given to `Weather.from_wth`, and an empty
line for a series that was not read from a file. A generated or modified day has line 0, as in
DSSAT-CSM.

Fortran sources: ``Weather/IPWTH_alt.for`` (``IPWTH``, ``Check_Weather_Headers``,
``DailyWeatherCheck``, ``WeatherError``), ``Weather/weathr.for`` (the defaults of ``TAV`` and
``TAMP``) and ``InputModule/MAKEFILEW.f90`` (the note on the dates of the weather file).
"""

from typing import TYPE_CHECKING

from cropsimpy.core.dates import yr_doy
from cropsimpy.core.fortran import f_fmt, i_fmt, nint, single
from cropsimpy.core.messages import info, message_path, warning

if TYPE_CHECKING:
    from cropsimpy.core.control import Control

ERRKEY = "IPWTH "
# Daily headers that Check_Weather_Headers reports, and those that a weather file must have.
REPORTED = ("SRAD", "TMAX", "TMIN", "RAIN", "DEWP", "TDEW", "WIND", "PAR", "RHUM", "VAPR",
            "VPRS", "DCO2", "CO2", "OZON7")  # fmt: skip
REQUIRED = ("SRAD", "TMAX", "TMIN", "RAIN")
S0_05 = single(0.05)


def makefilew(y4k: bool) -> None:
    """Write the note of the input module on the dates of the weather file (``MAKEFILEW``).

    The input module looks in the weather file of the experiment for a ``$WEATHER`` title and
    dates of seven digits. When it finds none (any climate file, and the weather files with
    dates of five digits) it notes that the dates have five digits.
    """
    if not y4k:
        info(
            "MAKEFW",
            [
                "Y4KDOY - Weather file",
                "Not able to find 7-digits first weather date",
                "Set simulation to 5-digits first weather date",
            ],
        )


def station_defaults(tav: float, tamp: float, lat_error: bool) -> tuple[float, float]:
    """Return ``TAV`` and ``TAMP`` with IPWTH's defaults, warning about each one taken.

    ``lat_error`` is true when the latitude of the file is NaN: IPWTH warns that it
    takes zero.
    """
    if lat_error:
        warning(ERRKEY, ["Error reading latitude, value of zero will be used."])
    # 10/27/2005 CHP: LE, as STEMP did (see WEATHR).
    if tav <= 0.0:
        tav = 20.0
        warning(
            ERRKEY,
            [
                "Value of TAV, average annual soil temperature, is missing.",
                f"A default value of{tav:5.1f}°C is being used for this simulation,",
                "which may produce inaccurate results.",
            ],
        )
    if tamp <= 0.0:
        tamp = 5.0
        warning(
            ERRKEY,
            [
                "Value of TAMP, amplitude of soil temperature function, is missing.",
                f"A default value of{tamp:5.1f}°C is being used for this simulation,",
                "which may produce inaccurate results.",
            ],
        )
    return tav, tamp


def weathr_defaults(tav: float, tamp: float) -> tuple[float, float]:
    """Return ``TAV`` and ``TAMP`` with WEATHR's defaults, warning about each one taken.

    WEATHR checks them again at the start of a season, for generated weather above all. Its
    format has a degree sign that the source file of DSSAT-CSM keeps as a replacement character
    (three bytes, U+FFFD): DSSAT-CSM writes it, and so does cropsimpy.
    """
    if tav <= 0.0:
        tav = 20.0
        warning(
            "WEATHR",
            [
                "Value of TAV, average annual soil temperature, is missing.",
                f"A default value of{tav:5.1f}�C is being used for this simulation,",
                "which may produce undesirable results.",
            ],
        )
    if tamp <= 0.0:
        tamp = 5.0
        warning(
            "WEATHR",
            [
                "Value of TAMP, amplitude of soil temperature function, is missing.",
                f"A default value of{tamp:5.1f}�C is being used for this simulation,",
                "which may produce undesirable results.",
            ],
        )
    return tav, tamp


def check_weather_headers(headers: list[tuple[str, int, int]], fileww: str) -> None:
    """Report the daily headers of a weather file and check the required ones.

    ``headers`` are the codes of the header line of the daily records, in upper case, with their
    first and last columns (``PARSE_HEADERS``), the date first. A weather file without one of
    the required columns stops DSSAT-CSM: ``ValueError``.
    """
    msg = [message_path(fileww), "Found daily weather data headers for:"]
    found = [False] * len(REQUIRED)
    for header, col1, col2 in headers:
        if header in REPORTED:
            msg.append(f"  {header:<15.15}Col {col1:3d} - {col2:3d}")
        for j, required in enumerate(REQUIRED):
            if header == required:
                found[j] = True
                break
    info(ERRKEY, msg)
    for j, required in enumerate(REQUIRED):
        if not found[j]:
            warning(ERRKEY, [f"{required} data not found in weather file:", fileww])
            # CALL ERROR(ERRKEY,10,FILEWW,LINWTH)
            raise ValueError(f"{fileww}: the weather file has no {required} column")


def daily_weather_check(
    control: "Control",
    errkey: str,
    fileww: str,
    rain: float,
    recnum: int,
    srad: float,
    tmax: float,
    tmin: float,
    yrdoyw: int,
) -> tuple[float, int]:
    """Check the weather of a day, observed, generated or modified (``DailyWeatherCheck``).

    Returns the solar radiation, raised to 0.1 MJ/m2 if it was below, and ``YREND``: -99, or
    the day that ends the season for an error in the data (`weather_error`). For the weather
    that initializes a season (``errkey`` "WTHINIT") an error returns its code instead, and the
    caller tries the next record.

    The comparisons are those of single precision, as the values are ``REAL`` in DSSAT-CSM.
    """
    errcode = 0
    srad_s, tmax_s, tmin_s = single(srad), single(tmax), single(tmin)
    if srad_s < 0.0:
        errcode = 2
    if srad_s > 100.0:
        errcode = 2
    # Check for negative solar radiation and extreme high values
    if single(rain) < 0.0:
        errcode = 3
    if nint(single(tmax_s * 100.0)) == 0 and nint(single(tmin_s * 100.0)) == 0:
        errcode = 4
    if tmax_s < tmin_s:
        errcode = 6
    elif single(tmax_s - tmin_s) < S0_05:
        # was ErrCode = 5
        warning(
            errkey,
            [
                "Warning: TMAX ~= TMIN",
                message_path(fileww),
                f"Line {recnum:8d}",
                f"TMAX = {f_fmt(tmax_s, 6, 2)} TMIN = {f_fmt(tmin_s, 6, 2)}",
            ],
        )

    if errcode > 0:
        # For seasonal initialization, try next weather day: ERRKEY "WTHINIT" means the weather
        # of the day before the start of the simulation.
        if "INIT" in errkey:
            warning(
                errkey,
                [
                    "Error in weather data on day before start of simulation date.",
                    "Will attempt to intitialize with data for start of simulation date.",
                ],
            )
            return srad, errcode
        warning(
            errkey,
            [
                "Error in weather data:",
                message_path(fileww),
                f"Line {i_fmt(recnum, 4)}",
                f"SRAD = {f_fmt(srad_s, 6, 2)} MJ.m-2.d-1",
                f"TMAX = {f_fmt(tmax_s, 6, 2)} oC",
                f"TMIN = {f_fmt(tmin_s, 6, 2)} oC",
                f"RAIN = {f_fmt(single(rain), 6, 2)} mm",
                "This run will stop.",
            ],
        )
        if errkey == "WTHMOD":
            errcode = errcode + 70
        if errkey == "WGEN  ":
            errcode = errcode + 80
        return srad, weather_error(control, errcode, fileww, recnum, yrdoyw)

    # Warnings: issue message, but do not end simulation
    if srad_s < 0.1:
        msg = [
            "Warning: SRAD < 0.1 MJ.m-2.d-1.",
            message_path(fileww),
            f"Line {recnum:8d}",
            f"SRAD = {f_fmt(srad_s, 6, 2)} MJ.m-2.d-1",
            "SRAD will be set equal to 0.1 MJ.m-2.d-1.",
        ]
        srad = 0.1
        warning(errkey, msg)
    elif srad_s < 1.0:
        warning(
            errkey,
            [
                "Warning: SRAD < 1 MJ.m-2.d-1.",
                message_path(fileww),
                f"Line {recnum:8d}",
                f"SRAD = {f_fmt(srad_s, 6, 2)} MJ.m-2.d-1",
            ],
        )
    return srad, -99


_ERRORS = {
    1: "Header section not found in weather file.",
    2: "Solar radiation data error on YR DOY: ",
    3: "Precipitation data error on YR DOY: ",
    4: "Tmax and Tmin are both set to 0 on YR DOY: ",
    5: "Tmax and Tmin have identical values on YR DOY: ",
    6: "Tmax is less than Tmin on YR DOY: ",
    8: "Non-sequential data in file: ",
    10: "Weather record not found for YR DOY:",
    29: "Weather file not found.",
    30: "Error opening weather file.",
    59: "Invalid format in weather file.",
    64: "Syntax error.",
}
_DATED = {2, 3, 4, 5, 6, 8, 10}


def weather_error(control: "Control", errcode: int, fileww: str, lnum: int, yrdoyw: int) -> int:
    """End the season for an error in the weather data (``WeatherError``).

    Writes the warning, sets the error code and the crop status (200) of the control variable
    and returns ``YREND``, the day being simulated. In a sequence or a yield forecast the error
    stops DSSAT-CSM: ``ValueError``.

    ``control`` is the control variable that the caller got. IPWTH, and WGEN at the start of a
    season, get a copy from WEATHR (``CONTROL2``): the error code then stays out of the control
    variable of the main program, and the season ends as any other for ``Evaluate.OUT``, the
    overview and the end of the run. WeatherError stores the variable it changed (``PUT``)
    before it warns, so its warning is written even with ``VBOSE = 0``.
    """
    yry, doyy = yr_doy(yrdoyw)
    code = errcode - 80 if errcode > 80 else errcode - 70 if errcode > 70 else errcode
    text = _ERRORS.get(code, "")
    msg = [f"{text}{yry:5d}{doyy:4d}" if code in _DATED else text]
    if errcode > 80:
        msg.append("Generated weather data")
    elif errcode > 70:
        msg.append("Modified weather data")
    msg.append("  " + message_path(fileww.rstrip(), 76))
    msg.append("Simulation will end.")
    yrend = control.yrdoy
    control.errcode = errcode
    control.cropstatus = 200
    warning(ERRKEY, msg, errcode=errcode)
    if control.rnmode in ("F", "Q", "Y"):
        # CALL ERROR(ERRKEY,ErrCode,FILEWW(J:I),LNUM): the run stops.
        raise ValueError(f"error {errcode} in the weather data: {msg[0]} ({fileww}, line {lnum})")
    return yrend
