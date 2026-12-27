"""Potential evapotranspiration and its part that the soil could evaporate.

The simulation option ``EVAPO`` chooses the method:

| ``EVAPO`` | Routine     | Method                                                             |
| --------- | ----------- | ------------------------------------------------------------------ |
| R         | ``PETPT``   | Priestley-Taylor                                                   |
| F         | ``PETPEN``  | FAO-56 Penman-Monteith, grass reference, with the Kc of the crop   |
| S, T      | ``PETASCE`` | ASCE standardized reference (short: 12 cm grass, tall: 50 cm alfalfa) with the dual crop coefficient of FAO-56 |
| D         | ``PETDYN``  | Penman-Monteith with the leaf area and the height of the crop      |
| P         | ``PETPNO``  | FAO-24 Penman                                                      |
| M         | ``PETMEY``  | Penman as calibrated by Meyer for south-eastern Australia          |
| H         | ``PETPTH``  | Priestley-Taylor with hourly radiation and temperature             |

``EVAPO = Z`` (the hourly energy balance of ``ETPHOT``) needs the leaf-level photosynthesis of
the CROPGRO models and is not ported.

The routines are translated literally. Names are the Fortran names in lowercase.

Fortran source: ``SPAM/PET.for`` (``PET``, ``PETPT``, ``PETPEN``, ``PETASCE``, ``PETDYN``,
``PETPNO``, ``PETMEY``, ``PETPTH``, ``PSE``) and ``SPAM/SPAM.for`` (``FLOOD_EVAP``).
"""

from dataclasses import dataclass, field
from math import acos, cos, exp, log, sin, sqrt, tan

from cropsimpy.core.dates import yr_doy
from cropsimpy.weather.weathr import TS, WeatherVars, vpsat, vpslop

# The methods of PET. DSSAT-CSM stops with any other value of EVAPO.
METHODS = ("R", "F", "S", "T", "D", "P", "M", "H")

# The value of pi of ModuleDefs, which PETMEY uses.
PI = 3.14159265


@dataclass
class PetState:
    """What the evapotranspiration routines keep from one call to the next.

    The crop coefficients are those that ``PETASCE`` leaves for ``PSE``, ``TRANS`` and the
    output of ``ET.OUT``: -99 with any other method.
    """

    skc: float = 0.0  # Shape coefficient of the basal crop coefficient (species file)
    kcbmax: float = 0.0  # Maximum basal crop coefficient (species file)
    refet: float = -99.0  # ASCE standardized reference evapotranspiration, mm/d
    kcb: float = -99.0  # Basal crop coefficient
    ke: float = -99.0  # Evaporation coefficient
    kc: float = -99.0  # Crop coefficient
    # Mean temperature of the last three days (PETMEY)
    tavt: float = 0.0
    tavy1: float = 0.0
    tavy2: float = 0.0
    # Hourly potential evapotranspiration (PETPTH), mm/h. Index 0 is not used.
    et0: list[float] = field(default_factory=lambda: [0.0] * (TS + 1))


def pet(
    meevp: str,
    et_alb: float,
    xhlai: float,
    weather: WeatherVars,
    eoratio: float,
    canht: float,
    state: PetState,
    crop: str = "",
    yrsim: int = 0,
    yrdoy: int | None = None,
) -> tuple[float, float]:
    """Return the potential evapotranspiration (mm/d) with the method of the experiment.

    ``meevp`` is the evapotranspiration option (``EVAPO``), ``et_alb`` the albedo of the soil
    with the effects of mulch and soil water, ``xhlai`` the leaf area index, ``eoratio`` the
    increase of the potential evapotranspiration of the crop with its leaf area and ``canht``
    its height, as the crop model gives them. ``yrsim`` is the first day of the simulation and
    ``yrdoy`` the day, that of ``CONTROL``: it is not the date of the weather on a day without a
    weather record, which ends the season with the weather of the day before.

    The leaf area index is returned too: the FAO-56 method limits it to 6, and the limited
    value is the one the caller goes on with, as in DSSAT-CSM.
    """
    if yrdoy is None:
        yrdoy = weather.yrdoy
    doy = yr_doy(yrdoy)[1]
    if meevp == "R":
        eo = petpt(et_alb, weather.srad, weather.tmax, weather.tmin, xhlai)
    elif meevp == "F":
        eo, xhlai = petpen(
            weather.clouds, eoratio, et_alb, weather.srad, weather.tavg, weather.tdew,
            weather.tmax, weather.tmin, weather.vapr, weather.windsp, weather.windht, xhlai,
        )  # fmt: skip
    elif meevp in ("S", "T"):
        eo = petasce(
            canht, doy, et_alb, meevp, weather.notdew, weather.nowind, weather.rhum,
            weather.srad, weather.tdew, weather.tmax, weather.tmin, weather.windht,
            weather.windrun, weather.vapr, xhlai, weather.xlat, weather.xelev, state,
        )  # fmt: skip
    elif meevp == "D":
        eo = petdyn(
            canht, weather.clouds, et_alb, weather.srad, weather.tavg, weather.tdew,
            weather.tmax, weather.tmin, weather.windsp, xhlai,
        )  # fmt: skip
    elif meevp == "P":
        eo = petpno(
            weather.clouds, et_alb, weather.srad, weather.tavg, weather.tdew, weather.tmax,
            weather.tmin, weather.windsp, xhlai,
        )  # fmt: skip
    elif meevp == "M":
        eo = petmey(
            yrdoy, yrsim, crop, weather.tavg, weather.windsp, weather.srad,
            weather.tdew, xhlai, et_alb, state,
        )  # fmt: skip
    elif meevp == "H":
        eo = petpth(et_alb, weather.tmax, xhlai, weather.radhr, weather.tairhr, state.et0)
    else:
        # DSSAT-CSM stops here: "Undefined EVAPO parameter in FileX."
        raise ValueError(f"evapotranspiration method EVAPO = {meevp!r} is not one of DSSAT-CSM")
    return eo, xhlai


def petpt(msalb: float, srad: float, tmax: float, tmin: float, xhlai: float) -> float:
    """Return the potential evapotranspiration (mm/d) by the Priestley-Taylor method.

    ``msalb`` is the albedo of the soil with the effects of mulch and soil water, ``srad`` the
    solar radiation (MJ m-2 d-1) and ``xhlai`` the leaf area index.
    """
    td = 0.60 * tmax + 0.40 * tmin

    if xhlai <= 0.0:
        albedo = msalb
    else:
        albedo = 0.23 - (0.23 - msalb) * exp(-0.75 * xhlai)

    slang = srad * 23.923
    eeq = slang * (2.04e-4 - 1.83e-4 * albedo) * (td + 29.0)
    eo = eeq * 1.1

    if tmax > 35.0:
        eo = eeq * ((tmax - 35.0) * 0.05 + 1.1)
    elif tmax < 5.0:
        eo = eeq * 0.01 * exp(0.18 * (tmax + 20.0))

    return max(eo, 0.0001)


def petpen(
    clouds: float,
    eoratio: float,
    msalb: float,
    srad: float,
    tavg: float,
    tdew: float,
    tmax: float,
    tmin: float,
    vapr: float,
    windsp: float,
    windht: float,
    xhlai: float,
) -> tuple[float, float]:
    """Return the potential evapotranspiration (mm/d) by the FAO-56 Penman-Monteith method.

    It is the evapotranspiration of the grass reference (0.12 m tall, leaf area index 2.88)
    times a crop coefficient that goes from 1 without leaves to ``eoratio`` at a leaf area
    index of 6. ``windsp`` is the wind run at 2 m (km/d) and ``windht`` the height at which the
    wind was measured, which the routine uses although the wind has already been brought to
    2 m. ``vapr`` is the vapor pressure (kPa), used instead of the dew point when it was
    measured.

    The leaf area index, limited to 6, is returned too: in DSSAT-CSM the routine changes the
    variable of its caller.
    """
    shair = 0.001005  # MJ/kg/K
    patm = 101300.0
    sbzcon = 4.903e-9  # MJ/K4/m2/d

    # Air properties
    lhvap = (2501.0 - 2.373 * tavg) * 1000.0  # J/kg
    psycon = shair * patm / (0.622 * lhvap) * 1000000  # Pa/K

    esat = (vpsat(tmax) + vpsat(tmin)) / 2.0  # Pa
    eair = vpsat(tdew)  # Pa

    # If the actual vapor pressure is available, use it.
    if vapr > 1.0e-6:
        eair = vapr * 1000.0

    vpd = max(0.0, esat - eair)  # Pa
    s = (vpslop(tmax) + vpslop(tmin)) / 2.0  # Pa/K
    rt = 8.314 * (tavg + 273.0)  # N.m/mol
    dair = 0.028966 * (patm - 0.387 * eair) / rt  # kg/m3

    # Aerodynamic resistance, d/m
    refht = 0.12
    windsp_m = windsp * 1000.0  # km/d to m/d
    k = 0.41  # von Karman's constant
    d = (2.0 / 3.0) * refht
    zom = 0.123 * refht
    zoh = 0.1 * zom
    ra = (log((windht - d) / zom) * log((windht - d) / zoh)) / ((k**2) * windsp_m)

    # Surface resistance: that of the leaf over half the leaf area of the reference
    rl = 100.0
    rs = rl / (0.5 * 2.88)
    rs = rs / 86400  # s/m to d/m

    # Net radiation, MJ/m2/d
    g = 0.0
    if xhlai <= 0.0:
        albedo = msalb
    else:
        albedo = 0.23

    tk4 = ((tmax + 273.0) ** 4 + (tmin + 273.0) ** 4) / 2.0
    radb = sbzcon * tk4 * (0.34 - 0.14 * sqrt(eair / 1000)) * (1.35 * (1.0 - clouds) - 0.35)
    rnet = (1.0 - albedo) * srad - radb

    # Penman-Monteith
    rnetmg = rnet - g
    et0 = (s * rnetmg + (dair * shair * vpd) / ra) / (s + psycon * (1 + rs / ra))  # MJ/m2/d
    et0 = et0 / (lhvap / 1000000.0)  # mm/d
    xhlai = min(xhlai, 6.0)
    kc = 1.0 + (eoratio - 1.0) * xhlai / 6.0
    eo = et0 * kc
    eo = max(eo, 0.0)
    eo = max(eo, 0.0001)
    return eo, xhlai


def petasce(
    canht: float,
    doy: int,
    msalb: float,
    meevp: str,
    notdew: bool,
    nowind: bool,
    rhum: float,
    srad: float,
    tdew: float,
    tmax: float,
    tmin: float,
    windht: float,
    windrun: float,
    vapr: float,
    xhlai: float,
    xlat: float,
    xelev: float,
    state: PetState,
) -> float:
    """Return the potential evapotranspiration (mm/d) by the ASCE standardized method.

    The reference evapotranspiration of the short (``meevp`` S) or the tall (T) reference crop
    is multiplied by the dual crop coefficient of FAO-56: a basal coefficient that grows with
    the leaf area index, with the parameters ``state.skc`` and ``state.kcbmax`` of the species
    file, and an evaporation coefficient for the soil that the canopy does not cover. The
    reference evapotranspiration and the coefficients are left in ``state``.

    ``windrun`` is the wind run at the height of the measurements ``windht`` (km/d), ``rhum``
    the relative humidity (%), ``vapr`` the vapor pressure (kPa) and ``xelev`` the elevation
    (m): -99 when the weather file does not have them. The elevation is used as it comes.
    """
    # Average temperature, ASCE (2005) Eq. 2
    tavg = (tmax + tmin) / 2.0  # deg C

    # Atmospheric pressure, Eq. 3
    patm = 101.3 * ((293.0 - 0.0065 * xelev) / 293.0) ** 5.26  # kPa

    # Psychrometric constant, Eq. 4
    psycon = 0.000665 * patm  # kPa/deg C

    # Slope of the saturation vapor pressure-temperature curve, Eq. 5
    udelta = 2503.0 * exp(17.27 * tavg / (tavg + 237.3)) / (tavg + 237.3) ** 2.0  # kPa/deg C

    # Saturation vapor pressure, Eqs. 6 and 7
    emax = 0.6108 * exp((17.27 * tmax) / (tmax + 237.3))  # kPa
    emin = 0.6108 * exp((17.27 * tmin) / (tmin + 237.3))  # kPa
    es = (emax + emin) / 2.0  # kPa

    # Actual vapor pressure, Table 3
    if vapr > 1.0e-6:
        ea = vapr  # kPa
    elif not notdew:
        # Eq. 8
        ea = 0.6108 * exp((17.27 * tdew) / (tdew + 237.3))  # kPa
    elif rhum > 1.0e-6:
        # The relative humidity is that at the minimum temperature. Eq. 12
        ea = emin * rhum / 100.0  # kPa
    else:
        # Appendix E: the dew point is taken as the minimum temperature less 2 degrees.
        ea = 0.6108 * exp((17.27 * (tmin - 2.0)) / ((tmin - 2.0) + 237.3))  # kPa

    # Minimum relative humidity, Eq. 13, with the limits of FAO-56 Eq. 70
    rhmin = max(20.0, min(80.0, ea / emax * 100.0))

    # Net shortwave radiation, Eq. 16
    if xhlai <= 0.0:
        albedo = msalb
    else:
        albedo = 0.23
    rns = (1.0 - albedo) * srad  # MJ/m2/d

    # Extraterrestrial radiation, Eqs. 21, 23, 24 and 27
    pie = 3.14159265359
    dr = 1.0 + 0.033 * cos(2.0 * pie / 365.0 * doy)
    ldelta = 0.409 * sin(2.0 * pie / 365.0 * doy - 1.39)
    ws = acos(-1.0 * tan(xlat * pie / 180.0) * tan(ldelta))
    ra1 = ws * sin(xlat * pie / 180.0) * sin(ldelta)
    ra2 = cos(xlat * pie / 180.0) * cos(ldelta) * sin(ws)
    ra = 24.0 / pie * 4.92 * dr * (ra1 + ra2)  # MJ/m2/d

    # Clear sky solar radiation, Eq. 19
    rso = (0.75 + 2e-5 * xelev) * ra  # MJ/m2/d

    # Net longwave radiation, Eqs. 17 and 18
    ratio = srad / rso
    if ratio < 0.3:
        ratio = 0.3
    elif ratio > 1.0:
        ratio = 1.0
    fcd = 1.35 * ratio - 0.35
    tk4 = ((tmax + 273.16) ** 4.0 + (tmin + 273.16) ** 4.0) / 2.0
    rnl = 4.901e-9 * fcd * (0.34 - 0.14 * sqrt(ea)) * tk4  # MJ/m2/d

    # Net radiation, Eq. 15
    rn = rns - rnl  # MJ/m2/d

    # Soil heat flux, Eq. 30
    g = 0.0  # MJ/m2/d

    # Wind speed, Eq. 33 and Appendix E
    if nowind:
        wind2m = 2.0  # m/s
    else:
        windsp = windrun * 1000.0 / 24.0 / 60.0 / 60.0  # m/s
        wind2m = windsp * (4.87 / log(67.8 * windht - 5.42))

    # Aerodynamic roughness and surface resistance constants of the daily time step, Table 1
    if meevp == "S":  # Short reference crop (12 cm grass)
        cn = 900.0  # K mm s3 Mg-1 d-1
        cd = 0.34  # s m-1
    else:  # Tall reference crop (50 cm alfalfa)
        cn = 1600.0
        cd = 0.38

    # Standardized reference evapotranspiration, Eq. 1
    refet = 0.408 * udelta * (rn - g) + psycon * (cn / (tavg + 273.0)) * wind2m * (es - ea)
    refet = refet / (udelta + psycon * (1.0 + cd * wind2m))  # mm/d
    refet = max(0.0001, refet)

    # The dual crop coefficient of FAO-56, with the parameters of the species.
    skc = state.skc
    kcbmin = 0.0
    kcbmax = state.kcbmax

    # Basal crop coefficient: zero without leaves (DeJonge and Thorp, 2017).
    if xhlai <= 0.0:
        kcb = 0.0
    else:
        kcb = max(0.0, kcbmin + (kcbmax - kcbmin) * (1.0 - exp(-1.0 * skc * xhlai)))

    # Maximum crop coefficient (FAO-56 Eq. 72)
    wnd = max(1.0, min(wind2m, 6.0))
    cht = max(0.001, canht)
    if meevp == "S":
        kcmax = max(
            (1.2 + (0.04 * (wnd - 2.0) - 0.004 * (rhmin - 45.0)) * (cht / 3.0) ** (0.3)),
            kcb + 0.05,
        )
    else:
        kcmax = max(1.0, kcb + 0.05)

    # Effective canopy cover (FAO-56 Eq. 76)
    if kcb <= kcbmin:
        fc = 0.0
    else:
        fc = ((kcb - kcbmin) / (kcmax - kcbmin)) ** (1.0 + 0.5 * canht)

    # Exposed and wetted soil fraction (FAO-56 Eq. 75). The wetted fraction is 1.
    fw = 1.0
    few = min(1.0 - fc, fw)

    # Potential evaporation coefficient (after FAO-56 Eq. 71)
    ke = max(0.0, min(1.0 * (kcmax - kcb), few * kcmax))

    # Potential crop coefficient (FAO-56 Eqs. 58 and 69)
    kc = kcb + ke

    # Potential evapotranspiration (FAO-56 Eq. 69)
    eo = (kcb + ke) * refet

    eo = max(eo, 0.0001)

    state.refet = refet
    state.kcb = kcb
    state.ke = ke
    state.kc = kc
    return eo


def petdyn(
    canht: float,
    clouds: float,
    msalb: float,
    srad: float,
    tavg: float,
    tdew: float,
    tmax: float,
    tmin: float,
    windsp: float,
    xhlai: float,
) -> float:
    """Return the potential evapotranspiration (mm/d) by the dynamic Penman-Monteith method.

    The aerodynamic and the surface resistances follow the height ``canht`` (m) and the leaf
    area index of the crop, weighted with those of the bare soil.

    The routine takes the height in metres. The wheat and barley model gives its height in
    centimetres, and DSSAT-CSM passes it on as it is: above 13.33 the logarithm of a negative
    number is asked for, and DSSAT-CSM stops with a floating point exception. So does this
    function, with a ``ValueError``.
    """
    shair = 0.001005  # MJ/kg/K
    patm = 101300.0
    sbzcon = 4.903e-9  # MJ/K4/m2/d

    # Air properties
    lhvap = (2501.0 - 2.373 * tavg) * 1000.0  # J/kg
    psycon = shair * patm / (0.622 * lhvap) * 1000000  # Pa/K
    esat = (vpsat(tmax) + vpsat(tmin)) / 2.0  # Pa
    eair = vpsat(tdew)  # Pa
    vpd = esat - eair  # Pa
    s = (vpslop(tmax) + vpslop(tmin)) / 2.0  # Pa/K
    rt = 8.314 * (tavg + 273.0)  # N.m/mol
    dair = 0.028966 * (patm - 0.387 * eair) / rt  # kg/m3

    windsp_m = windsp * (1000.0) / 86400.0  # km/d to m/s
    k = 0.41  # von Karman's constant

    if canht <= 0.10:
        zcrop = 2.0 + 0.10
        # The coefficients of Steiner et al.
        dcrop = 0.75 * 0.10
        zomc = 0.25 * (0.10 - dcrop)
        zovc = 0.1 * zomc
    else:
        zcrop = 2.0 + canht
        dcrop = 0.75 * canht
        zomc = 0.25 * (canht - dcrop)
        zovc = 0.1 * zomc

    if (10.0 - dcrop) / zomc <= 0.0:
        raise ValueError(
            f"EVAPO = D (dynamic Penman-Monteith): a canopy height of {canht:g} m is beyond "
            "what the method can take; DSSAT-CSM stops here with a floating point exception "
            "(the wheat and barley model gives its height in cm)"
        )

    # Aerodynamic resistance 2 m above the crop (Steiner et al., 1991): the wind is taken up
    # to 10 m and back down to 2 m above the crop. The grass of the station is 0.10 m tall.
    wind2c = (
        windsp_m
        * log((10.0 - 0.075) / 0.00625)
        * log((zcrop - dcrop) / zomc)
        / (log((10.0 - dcrop) / zomc) * log((2.0 - 0.075) / 0.00625))
    )

    ra = ((log((zcrop - dcrop) / zomc) * log((zcrop - dcrop) / zovc)) / ((k**2) * wind2c)) / 86400

    # Aerodynamic resistance of the bare soil, with an effective height of 0.13 m.
    hts = 0.13
    rasoil = (
        (log((2.0 - 2 * hts / 3.0) / (0.123 * hts)) * log((2.0 - 2 * hts / 3.0) / (0.1 * 0.123 * hts)))
        / ((k**2) * windsp_m)
    ) / 86400  # fmt: skip

    # Boundary layer resistance of the bare, wet soil (Jagtap and Jones, 1989).
    zos = 0.01
    maxht = 1.0
    rb = ((log(2.0 / zos) * log((0.83 * maxht) / zos)) / ((k**2) * windsp_m)) / 86400

    ac = 1 - exp(-0.50 * xhlai)
    as_ = 1 - ac

    raero = ac * ra + as_ * rasoil

    # Surface resistance of the crop, from its sunlit leaf area
    rl = 100.0
    if xhlai >= 0.1:
        rs = rl / ((1 / 0.5) * (1.0 - exp(-0.5 * xhlai)))
    else:
        rs = rl / (0.5 * 0.1)

    rs = rs / 86400  # s/m to d/m

    rtot = ac * rs + as_ * rb

    # Net radiation, MJ/m2/d
    g = 0.0
    if xhlai <= 0.0:
        albedo = msalb
    else:
        albedo = 0.23 - (0.23 - msalb) * exp(-0.75 * xhlai)

    tk4 = ((tmax + 273.0) ** 4 + (tmin + 273.0) ** 4) / 2.0
    radb = sbzcon * tk4 * (0.34 - 0.14 * sqrt(eair / 1000)) * (1.35 * (1.0 - clouds) - 0.35)
    rnet = (1.0 - albedo) * srad - radb

    # Penman-Monteith
    rnetmg = rnet - g
    eo = (s * rnetmg + (dair * shair * vpd) / raero) / (s + psycon * (1 + rtot / raero))
    eo = eo / (lhvap / 1000000.0)  # MJ/m2/d to mm/d
    return max(eo, 0.0001)


def petpno(
    clouds: float,
    msalb: float,
    srad: float,
    tavg: float,
    tdew: float,
    tmax: float,
    tmin: float,
    windsp: float,
    xhlai: float,
) -> float:
    """Return the potential evapotranspiration (mm/d) by the FAO-24 Penman method."""
    shair = 1005.0
    patm = 101300.0
    sbzcon = 4.903e-9  # MJ/K4/m2/d

    # Air properties
    lhvap = (2501.0 - 2.373 * tavg) * 1000.0  # J/kg
    psycon = shair * patm / (0.622 * lhvap)  # Pa/K
    esat = (vpsat(tmax) + vpsat(tmin)) / 2.0  # Pa
    eair = vpsat(tdew)  # Pa
    vpd = esat - eair  # Pa
    s = (vpslop(tmax) + vpslop(tmin)) / 2.0  # Pa/K

    # Net radiation, MJ/m2/d. The constants of the thermal radiation are those of Jensen et
    # al. (1989) for semi-humid conditions.
    g = 0.0
    if xhlai <= 0.0:
        albedo = msalb
    else:
        albedo = 0.23 - (0.23 - msalb) * exp(-0.75 * xhlai)

    tk4 = ((tmax + 273.0) ** 4 + (tmin + 273.0) ** 4) / 2.0
    radb = sbzcon * tk4 * (0.4 - 0.005 * sqrt(eair)) * (1.1 * (1.0 - clouds) - 0.1)
    rnet = (1.0 - albedo) * srad - radb

    # The wind function of FAO, with the vapor pressure deficit in Pa.
    wfnfao = 0.0027 * (1.0 + 0.01 * windsp)
    rnetmg = (rnet - g) / lhvap * 1.0e6  # MJ/m2/d to mm/d
    eo = (s * rnetmg + psycon * wfnfao * vpd) / (s + psycon)
    return max(eo, 0.0001)


def petmey(
    yrdoy: int,
    yrsim: int,
    crop: str,
    meantemp: float,
    dailywindrun: float,
    solarirradiance: float,
    meandewpt: float,
    xhlai: float,
    msalb: float,
    state: PetState,
) -> float:
    """Return the potential evapotranspiration (mm/d) by the method of Meyer (1993).

    "Standard reference evaporation calculation for inland south eastern Australia": a Penman
    combination equation with coefficients fitted there. The soil heat flux comes from the
    mean temperature of today and of the two days before, which ``state`` keeps. The first
    three days after ``yrsim`` start it again; the day that a season without a date of start
    runs is years after its ``yrsim`` (`cropsimpy.core.dates.Undated`), and takes the
    temperatures that the run before it left.
    """
    jday = yr_doy(yrdoy)[1]

    # Mean temperature of three days: today's, for the first days of the simulation.
    tav = meantemp
    if yrdoy <= yrsim + 3:
        state.tavt = tav
        state.tavy2 = tav
        state.tavy1 = tav
    else:
        state.tavy2 = state.tavy1
        state.tavy1 = state.tavt
        state.tavt = tav
    t3day = (state.tavy2 + state.tavy1 + tav) / 3.0

    # Albedo
    if crop == "RI":
        albedo = 0.23 - (0.23 - 0.05) * exp(-0.75 * xhlai)
    else:
        albedo = 0.23 - (0.23 - msalb) * exp(-0.75 * xhlai)

    coeff_a = 0.92
    coeff_b = 0.08
    coeff_c = 0.34
    coeff_d = -0.139
    coeff_winda = 17.8636
    coeff_windb = 0.0440
    stefboltz = 4.896e-09

    # Latent heat of vaporization, MJ/m2/mm
    latheatvap = 2.50025 - 0.002365 * meantemp

    # Slope of the saturation curve, kPa/deg C
    delta = 0.1 * exp(21.255 - (5304 / (meantemp + 273.1))) * (5304 / (meantemp + 273.1) ** 2)

    # Proportioning term
    dodpg = delta / (delta + 0.066)

    # Solar irradiance of a clear day, fitted to data of south-eastern Australia, MJ/m2/d
    radj = (float(jday) / 365.25) * PI * 2.0
    maxirradiance = 22.357 + (11.0947 * cos(radj)) - (2.3594 * sin(radj))

    vpsat_ = 0.611 * exp((17.27 * meantemp) / (meantemp + 237.3))
    vpdew = 0.611 * exp((17.27 * meandewpt) / (meandewpt + 237.3))
    vpdew = min(vpdew, vpsat_)
    vpd = vpsat_ - vpdew

    # Outgoing longwave radiation, MJ/m2/d
    netemissivity = coeff_c + (coeff_d * sqrt(vpdew))
    fac1 = (coeff_a * (solarirradiance / maxirradiance)) + coeff_b
    radlon = fac1 * netemissivity * stefboltz * (meantemp + 273.0) ** 4.0

    # Net radiation, MJ/m2
    netrad = ((1.0 - albedo) * solarirradiance) - radlon

    # Soil heat flux, MJ/m2
    gflux = (meantemp - t3day) * 0.12

    # Aerodynamic term
    windfunc = coeff_winda + (coeff_windb * dailywindrun)

    # Potential evapotranspiration by the combination method, mm/d
    eo = (dodpg * (netrad - gflux) + (1.0 - dodpg) * windfunc * vpd) / latheatvap

    return max(eo, 0.0)


def petpth(
    msalb: float,
    tmax: float,
    xhlai: float,
    radhr: list[float],
    tairhr: list[float],
    et0: list[float],
) -> float:
    """Return the potential evapotranspiration (mm/d) by the hourly Priestley-Taylor method.

    ``radhr`` is the solar radiation of each hour (J m-2 s-1) and ``tairhr`` its temperature.
    The evapotranspiration of each hour (mm/h) is left in ``et0``.
    """
    if xhlai <= 0.0:
        albedo = msalb
    else:
        albedo = 0.23 - (0.23 - msalb) * exp(-0.75 * xhlai)

    eo = 0.0
    for hour in range(1, TS + 1):
        slang = (radhr[hour] * 3.6 / 1000.0) * 23.923
        eeq = slang * (2.04e-4 - 1.83e-4 * albedo) * (tairhr[hour] + 29.0)
        et0[hour] = eeq * 1.1
        if tmax > 35.0:
            et0[hour] = eeq * ((tmax - 35.0) * 0.05 + 1.1)
        elif tmax < 5.0:
            et0[hour] = eeq * 0.01 * exp(0.18 * (tmax + 20.0))
        eo = eo + et0[hour]

    return max(eo, 0.0001)


def pse(eo: float, ksevap: float, xlai: float, ke: float = -99.0, refet: float = -99.0) -> float:
    """Return the potential soil evaporation (mm/d) under a canopy of leaf area index ``xlai``.

    With the ASCE methods it is the reference evapotranspiration ``refet`` times the
    evaporation coefficient ``ke`` (both -99 with the other methods). Otherwise ``ksevap`` is
    the extinction coefficient that the crop model gives for it; if it gives none (a value that
    is not positive) the original function of CERES is used.
    """
    if ke >= 0.0:
        eos = ke * refet
    elif ksevap <= 0.0:
        if xlai <= 1.0:
            eos = eo * (1.0 - 0.39 * xlai)
        else:
            eos = eo / 1.1 * exp(-0.4 * xlai)
    else:
        eos = eo * exp(-ksevap * xlai)
    return max(eos, 0.0)


def flood_evap(xlai: float, eo: float) -> float:
    """Return the potential evaporation of the flood water, mm/d (``FLOOD_EVAP`` of ``SPAM.for``).

    It is the potential evapotranspiration less what the canopy intercepts: linearly with the
    leaf area index up to 0.85, exponentially above it (without a discontinuity).
    """
    ef = eo * (1.0 - 0.53 * xlai)
    if xlai > 0.85:
        ef = eo / 1.1 * exp(-0.60 * xlai)
    return ef
