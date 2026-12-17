"""SPAM water fluxes for CROPGRO, evaluated with DSSAT's scalar REAL arithmetic.

These rates couple day-to-day water and carbon balances. In particular, XTRACT
rounds the soil water after uptake before taking its difference with the input.
The shared SPAM class still owns the seasonal state, output and the EPIC method.
"""

from collections.abc import Sequence
from math import sqrt

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real, pow_real
from cropsimpy.soil.mulch import Mulch
from cropsimpy.soil.mulch import mulch_evap as mulch_evap_real
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.spam import pet as shared_pet
from cropsimpy.spam import soilev, spam
from cropsimpy.spam._optics import logf
from cropsimpy.spam._water_real import RootWu, Stemp
from cropsimpy.spam.stemp_epic import StempEpic
from cropsimpy.spam.trans import _C4_CROPS
from cropsimpy.weather._real import vpsat_real, vpslop_real
from cropsimpy.weather.weathr import WeatherVars

_SMALL = f(1.0e-6)
_MIN_ET = f(1.0e-4)
_MM_TO_CM = f(0.1)
_REF_LAI = f(0.5 * f(2.88))


def _square(x: float) -> float:
    return f(x * x)


def petpt(msalb: float, srad: float, tmax: float, tmin: float, xhlai: float) -> float:
    """Priestley-Taylor potential evapotranspiration (mm/d), PETPT in PET.for."""
    tmax, tmin, xhlai = f(tmax), f(tmin), f(xhlai)
    td = f(f(f(0.60) * tmax) + f(f(0.40) * tmin))
    albedo = f(msalb)
    if xhlai > 0.0:
        albedo = f(f(0.23) - f(f(f(0.23) - albedo) * exp_real(f(-0.75 * xhlai))))
    slang = f(f(srad) * f(23.923))
    coefficient = f(f(2.04e-4) - f(f(1.83e-4) * albedo))
    eeq = f(f(slang * coefficient) * f(td + 29.0))
    if tmax > 35.0:
        eo = f(eeq * f(f(f(tmax - 35.0) * f(0.05)) + f(1.1)))
    elif tmax < 5.0:
        eo = f(f(eeq * f(0.01)) * exp_real(f(f(0.18) * f(tmax + 20.0))))
    else:
        eo = f(eeq * f(1.1))
    return max(eo, _MIN_ET)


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
    """FAO-56 Penman-Monteith (PETPEN), returning the caller's capped LAI too."""
    tavg, tmax, tmin = f(tavg), f(tmax), f(tmin)
    xhlai, vapr = f(xhlai), f(vapr)
    shair, patm = f(0.001005), 101300.0
    lhvap = f(f(2501.0 - f(f(2.373) * tavg)) * 1000.0)
    psycon = f(f(f(shair * patm) / f(f(0.622) * lhvap)) * 1.0e6)
    esat = f(f(vpsat_real(tmax) + vpsat_real(tmin)) / 2.0)
    eair = f(vapr * 1000.0) if vapr > _SMALL else vpsat_real(tdew)
    vpd = max(0.0, f(esat - eair))
    slope = f(f(vpslop_real(tmax) + vpslop_real(tmin)) / 2.0)
    rt = f(f(8.314) * f(tavg + 273.0))
    dair = f(f(f(0.028966) * f(patm - f(f(0.387) * eair))) / rt)

    # Aerodynamic and surface resistance of the FAO-56 grass reference, d/m.
    refht = f(0.12)
    d = f(f(2.0 / 3.0) * refht)
    zom = f(f(0.123) * refht)
    zoh = f(f(0.1) * zom)
    height = f(f(windht) - d)
    windsp_m = f(f(windsp) * 1000.0)
    roughness = f(logf(f(height / zom)) * logf(f(height / zoh)))
    ra = f(roughness / f(_square(f(0.41)) * windsp_m))
    rs = f(f(100.0 / _REF_LAI) / 86400.0)

    # The reference computes the fourth power by squaring twice.
    albedo = f(msalb) if xhlai <= 0.0 else f(0.23)
    high = _square(_square(f(tmax + 273.0)))
    low = _square(_square(f(tmin + 273.0)))
    tk4 = f(f(high + low) / 2.0)
    emissivity = f(f(0.34) - f(f(0.14) * f(sqrt(f(eair / 1000.0)))))
    cloud_factor = f(f(f(1.35) * f(1.0 - f(clouds))) - f(0.35))
    radb = f(f(f(f(4.903e-9) * tk4) * emissivity) * cloud_factor)
    rnet = f(f(f(1.0 - albedo) * f(srad)) - radb)

    aerodynamic = f(f(f(dair * shair) * vpd) / ra)
    denominator = f(slope + f(psycon * f(1.0 + f(rs / ra))))
    et0 = f(f(f(slope * rnet) + aerodynamic) / denominator)
    et0 = f(et0 / f(lhvap / 1.0e6))
    xhlai = min(xhlai, 6.0)
    kc = f(1.0 + f(f(f(f(eoratio) - 1.0) * xhlai) / 6.0))
    return max(f(et0 * kc), _MIN_ET), xhlai


def pet(
    meevp: str,
    et_alb: float,
    xhlai: float,
    weather: WeatherVars,
    eoratio: float,
    canht: float,
    state: shared_pet.PetState,
    crop: str = "",
    yrsim: int = 0,
) -> tuple[float, float]:
    """Use REAL for the Priestley-Taylor and FAO-56 options of PET.for."""
    if meevp == "R":
        return petpt(et_alb, weather.srad, weather.tmax, weather.tmin, xhlai), xhlai
    if meevp == "F":
        return petpen(
            weather.clouds, eoratio, et_alb, weather.srad, weather.tavg, weather.tdew,
            weather.tmax, weather.tmin, weather.vapr, weather.windsp, weather.windht, xhlai,
        )  # fmt: skip
    return shared_pet.pet(meevp, et_alb, xhlai, weather, eoratio, canht, state, crop, yrsim)


def pse(eo: float, ksevap: float, xlai: float, ke: float = -99.0, refet: float = -99.0) -> float:
    """Potential evaporation below the canopy (mm/d), PSE in PET.for."""
    eo, ksevap, xlai = f(eo), f(ksevap), f(xlai)
    if f(ke) >= 0.0:
        eos = f(f(ke) * f(refet))
    elif ksevap > 0.0:
        eos = f(eo * exp_real(f(-ksevap * xlai)))
    elif xlai <= 1.0:
        eos = f(eo * f(1.0 - f(f(0.39) * xlai)))
    else:
        eos = f(f(eo / f(1.1)) * exp_real(f(f(-0.4) * xlai)))
    return max(eos, 0.0)


def flood_evap(xlai: float, eo: float) -> float:
    """FLOOD_EVAP in SPAM.for, mm/d."""
    xlai, eo = f(xlai), f(eo)
    if xlai > f(0.85):
        return f(f(eo / f(1.1)) * exp_real(f(f(-0.60) * xlai)))
    return f(eo * f(1.0 - f(f(0.53) * xlai)))


def _resistance(co2: float, c4: bool) -> float:
    if c4:
        denominator = f(f(f(0.0328) - f(f(5.49e-5) * co2)) + f(f(2.96e-8) * _square(co2)))
        rlf = f(f(1.0 / denominator) + 10.0)
    else:
        rlf = f(f(f(9.72) + f(f(0.0757) * co2)) + 10.0)
    return f(rlf / _REF_LAI)


def tratio(crop: str, co2: float, tavg: float, windsp: float, xhlai: float) -> float:
    """TRATIO in TRANS.for, relative transpiration compared with 330 ppm CO2."""
    if f(xhlai) < f(0.01):
        return 1.0
    tavg = f(tavg)
    c4 = crop in _C4_CROPS
    rl, rlc = _resistance(330.0, c4), _resistance(f(co2), c4)
    ra = f(208.0 / f(f(windsp) / f(86.4)))
    delta = f(vpslop_real(tavg) / 100.0)
    lhv = f(f(2500.9) - f(f(2.345) * tavg))
    gamma = f(f(1013.0 * f(1.005)) / f(lhv * f(0.622)))
    xnum = f(delta + f(gamma * f(1.0 + f(rl / ra))))
    xden = f(delta + f(gamma * f(1.0 + f(rlc / ra))))
    return f(xnum / xden)


def trans(
    co2: float,
    crop: str,
    eo: float,
    evap: float,
    ktrans: float,
    tavg: float,
    windsp: float,
    xhlai: float,
    meevp: str = "R",
    kcb: float = -99.0,
    refet: float = -99.0,
) -> float:
    """Potential transpiration limited by the evaporative demand (TRANS.for)."""
    if f(kcb) >= 0.0:
        return max(f(f(kcb) * f(refet)), 0.0)
    if meevp == "H":
        # Only CSYCA provides the hourly vapor-pressure sensitivity parameters.
        raise ValueError(
            "EVAPO = H (hourly Priestley-Taylor): the VPD sensitivity parameter PHSV is "
            f"not defined for crop {crop}; only the cassava model gives it, and DSSAT-CSM "
            "stops when the crop has leaves"
        )
    trat = tratio(crop, co2, tavg, windsp, xhlai)
    fdint = f(1.0 - exp_real(f(-f(ktrans) * f(xhlai))))
    eop = f(f(eo) * fdint)
    reduction = f(eop * f(1.0 - trat))
    eop_max = f(f(f(eo) - reduction) - f(evap))
    return max(min(f(eop * trat), eop_max), 0.0)


class SoilEv(soilev.SoilEv):
    """Two-stage soil evaporation in SOILEV.for. Both deficits persist across days."""

    def seasinit(
        self,
        dlayr: Sequence[float],
        dul: Sequence[float],
        ll: Sequence[float],
        sw: Sequence[float],
        u: float,
        pmfraction: float = 0.0,
    ) -> None:
        depth, upper, lower, water = f(dlayr[1]), f(dul[1]), f(ll[1]), f(sw[1])
        u = f(u)
        swr = max(0.0, f(f(water - lower) / f(upper - lower)))
        usoil = f(f(f(upper - water) * depth) * 10.0)
        self.t = self.sumes2 = 0.0
        if swr >= 1.0:
            self.sumes1 = 0.0
        elif usoil <= u:
            self.sumes1 = usoil
        else:
            self.sumes1 = u
            self.sumes2 = f(usoil - u)
            self.t = _square(f(self.sumes2 / 3.5))
        self.pmfraction = f(pmfraction)
        self.swef = f(f(0.9) - f(f(0.00038) * _square(f(depth - 30.0))))

    def _esup(self, eos: float, u: float) -> float:
        """Advance stage one and allocate any excess evaporation to stage two."""
        self.sumes1 = f(self.sumes1 + eos)
        if self.sumes1 <= u:
            return eos
        excess = f(self.sumes1 - u)
        self.sumes2 = f(f(0.6) * excess)
        self.t = _square(f(self.sumes2 / 3.5))
        self.sumes1 = u
        return f(eos - f(f(0.4) * excess))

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
        """Return evaporation from the top layer, limited by its water content (mm)."""
        eos, u, winf = f(eos), f(u), f(winf)
        if self.sumes1 >= u and winf >= self.sumes2:
            winfmod = f(winf - self.sumes2)
            self.sumes1 = max(0.0, f(u - winfmod))
            self.sumes2 = self.t = 0.0
            es = self._esup(eos, u)
        elif self.sumes1 >= u:
            self.t = f(self.t + 1.0)
            es = f(f(3.5 * pow_real(self.t, 0.5)) - self.sumes2)
            if winf > 0.0:
                esx = f(f(0.8) * winf)
                es = f(es + winf) if esx <= es else esx
            es = min(es, eos)
            self.sumes2 = f(f(self.sumes2 + es) - winf)
            self.t = _square(f(self.sumes2 / 3.5))
        else:
            self.sumes1 = max(0.0, f(self.sumes1 - winf))
            es = self._esup(eos, u)

        depth = f(dlayr[1])
        dry_limit = f(f(ll[1]) * self.swef)
        awev1 = max(0.0, f(f(f(f(sw[1]) - dry_limit) * depth) * 10.0))
        if awev1 < es:
            if self.sumes1 >= u and self.sumes2 > es:
                self.sumes2 = f(f(self.sumes2 - es) + awev1)
                self.t = _square(f(self.sumes2 / 3.5))
            elif self.sumes1 >= u and 0.0 < self.sumes2 < es:
                self.sumes1 = f(self.sumes1 - f(es - self.sumes2))
                self.sumes2 = max(f(f(self.sumes1 + awev1) - u), 0.0)
                self.sumes1 = min(f(self.sumes1 + awev1), u)
                self.t = _square(f(self.sumes2 / 3.5))
            else:
                self.sumes1 = f(f(self.sumes1 - es) + awev1)
            es = awev1
        if self.pmfraction > _SMALL:
            es = f(es * f(1.0 - self.pmfraction))
        swmin = max(0.0, f(f(sw_avail) - dry_limit))
        return max(0.0, min(es, f(f(swmin * depth) * 10.0)))


def esr_soilevap(
    eos: float, soilprop: SoilProp, sw: Sequence[float], swdelts: Sequence[float]
) -> tuple[float, list[float], list[float], list[float]]:
    """Suleiman-Ritchie evaporation, by layer, in ESR_SoilEvap.for."""
    nlayr = soilprop.nlayr
    pmfraction = f(soilprop.pmfraction)
    swad = [0.0] * (NL + 1)
    meandep = [0.0] * (NL + 1)
    swtemp = [0.0] * (NL + 1)
    es_lyr = [0.0] * (NL + 1)
    swdeltu = [0.0] * (NL + 1)

    # Dry by default, wet when the drained upper limit is exceeded in the top metre.
    profiletype = 3
    for i in range(1, nlayr + 1):
        swad[i] = f(f(0.30) * f(soilprop.ll[i]))
        meandep[i] = f(f(soilprop.ds[i]) - f(f(soilprop.dlayr[i]) / 2.0))
        flow = f(swdelts[i])
        swtemp[i] = f(f(sw[i]) + (f(0.5 * flow) if flow > 0.0 else flow))
        if meandep[i] < 100.0 and swtemp[i] > f(soilprop.dul[i]):
            profiletype = 1
    if profiletype == 1:
        # The upper layer can be in transition even in a wet profile.
        dul = f(soilprop.dul[1])
        linear = f(f(0.275) * dul)
        quadratic = f(f(f(1.165) * dul) * dul)
        depth_term = f(f(f(1.2) * pow_real(dul, 3.75)) * meandep[1])
        if swtemp[1] < f(f(linear + quadratic) + depth_term):
            profiletype = 2

    es = 0.0
    for i in range(1, nlayr + 1):
        if profiletype == 3:
            dul = f(soilprop.dul[i])
            a = f(0.5 + f(f(0.24) * dul))
            b = f(f(-2.04) + f(f(0.20) * dul))
            es_coef = f(a * pow_real(meandep[i], b))
        elif profiletype == 2:
            es_coef = f(0.011)
        else:
            es_coef = f(f(0.26) * pow_real(meandep[i], f(-0.70)))

        delta = f(-f(swtemp[i] - swad[i]) * es_coef)
        if pmfraction > _SMALL:
            delta = f(delta * f(1.0 - pmfraction))
        available = f(f(f(sw[i]) + f(swdelts[i])) - swad[i])
        swdeltu[i] = min(0.0, max(-available, delta))
        es_lyr[i] = f(f(-swdeltu[i] * f(soilprop.dlayr[i])) * 10.0)
        es = f(es + es_lyr[i])
    if es > f(eos):
        redfac = f(f(eos) / es)
        for i in range(1, nlayr + 1):
            es_lyr[i] = f(es_lyr[i] * redfac)
            swdeltu[i] = f(swdeltu[i] * redfac)
        es = f(eos)

    upflow = [0.0] * (NL + 1)
    upflow[nlayr] = f(es_lyr[nlayr] / 10.0)
    for i in range(nlayr - 1, 0, -1):
        upflow[i] = f(upflow[i + 1] + f(es_lyr[i] / 10.0))
    return es, es_lyr, swdeltu, upflow


def xtract(
    nlayr: int,
    dlayr: Sequence[float],
    ll: Sequence[float],
    sw: Sequence[float],
    sw_avail: Sequence[float],
    trwup: float,
    uh2o: Sequence[float],
    ep: float,
    rwu: list[float],
) -> tuple[float, list[float], float]:
    """XTRACT in SPSUBS.for. Replace potential root uptake by actual uptake (cm/d)."""
    swdeltx = [0.0] * (NL + 1)
    total_plant = 0.0
    for uptake in uh2o:
        total_plant = f(total_plant + f(uptake))
    from_plant = total_plant > _SMALL
    ep, trwup = f(ep), f(trwup)
    if not from_plant and ep <= 0.0:
        rwu[:] = [0.0] * len(rwu)
        return 0.0, swdeltx, 0.0

    demand = f(_MM_TO_CM * ep)
    wuf = f(demand / trwup) if not from_plant and demand <= trwup else 1.0
    trwu = 0.0
    for i in range(1, nlayr + 1):
        water, lower, depth = f(sw[i]), f(ll[i]), f(dlayr[i])
        if from_plant:
            rwu[i] = f(f(uh2o[i]) / 10.0)
        elif water > lower:
            available = max(0.0, f(f(sw_avail[i]) - lower))
            rwu[i] = f(f(rwu[i]) * wuf)
            if f(rwu[i] / depth) > available:
                rwu[i] = f(available * depth)
        else:
            continue
        # SWTEMP is a separate REAL array in XTRACT. This subtraction and the
        # one below cannot be collapsed into a single change in water content.
        swtemp = f(water - f(rwu[i] / depth))
        swdeltx[i] = f(swtemp - water)
        trwu = f(trwu + rwu[i])
    return f(trwu * 10.0), swdeltx, trwu


class Spam(spam.Spam):
    """SPAM.for rates for CROPGRO, with the same interface as the shared SPAM."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        if self.metmp != "E":
            self.stemp = Stemp(self.soilprop, self.iswwat, self.metmp)
        self.rootwu = RootWu()
        self.soilev = SoilEv()

    def rate(
        self,
        doy: int,
        ksevap: float,
        ktrans: float,
        mulch: Mulch,
        pormin: float,
        rlv: Sequence[float],
        rwumx: float,
        sw: Sequence[float],
        swdelts: Sequence[float],
        swdeltu: list[float],
        uh2o: Sequence[float],
        weather: WeatherVars,
        winf: float,
        xhlai: float,
        xlai: float,
        plant: bool = True,
        canht: float = 0.0,
        eoratio: float = 1.0,
        flood: float = 0.0,
        snow: float = 0.0,
        depir: float = 0.0,
        biomas: float = 0.0,
    ) -> None:
        """Compute daily water fluxes and update SWDELTU in place for MESEV = S."""
        xhlai, xlai, flood = f(xhlai), f(xlai), f(flood)
        s = self.soilprop
        nlayr = s.nlayr
        self.swdeltx = [0.0] * (NL + 1)

        stemp = self.stemp
        if isinstance(stemp, StempEpic):
            stemp.rate(
                sw, weather.tavg, weather.tmax, weather.tmin, weather.tav, weather.rain, depir,
                biomas, mulch.mulchmass, snow,
            )  # fmt: skip
        else:
            stemp.rate(
                doy, weather.srad, sw, weather.tavg, weather.tmax, weather.tav, weather.tamp,
                weather.tairhr,
            )  # fmt: skip

        if self.iswwat != "Y":
            return

        sw_avail = [0.0] * (NL + 1)
        for layer in range(1, nlayr + 1):
            sw_avail[layer] = max(0.0, f(f(f(sw[layer]) + f(swdelts[layer])) + f(swdeltu[layer])))

        # Potential root water uptake
        if xhlai > 0.0:
            self.rwu, self.trwup = self.rootwu.rate(
                s.dlayr, s.ll, nlayr, pormin, rlv, rwumx, s.sat, sw
            )
        else:
            self.rwu = [0.0] * (NL + 1)
            self.trwup = 0.0

        # Potential evapotranspiration and potential soil evaporation. Under flood water the
        # albedo is 0.05.
        et_alb = f(0.05) if flood > 0.0 else f(s.msalb)
        # The FAO-56 method limits the leaf area index to 6, and in DSSAT-CSM it does so in
        # the variable of its callers: the rest of this routine goes on with the limited
        # value. (So would the other modules, but the crop sets it again before they read it.)
        petstate = self.petstate
        self.eo, xhlai = pet(
            self.meevp, et_alb, xhlai, weather, eoratio, canht, petstate, self.crop, self.yrsim
        )
        self.eos = pse(self.eo, ksevap, xlai, petstate.ke, petstate.refet)

        self.es = 0.0
        self.em = 0.0
        self.ef = 0.0
        self.evap = 0.0
        self.upflow = [0.0] * (NL + 1)
        self.es_lyr = [0.0] * (NL + 1)

        # The evaporative demand is met first from the flood water.
        if flood > _MIN_ET:
            self.ef = flood_evap(xlai, self.eo)
            if self.ef > flood:
                # Not enough flood water: the soil evaporates the rest.
                eos_soil = min(f(self.ef - flood), self.eos)
                self.ef = flood
            else:
                eos_soil = 0.0
        else:
            eos_soil = self.eos

        # Evaporation from the mulch. MULCH_EVAP already takes it off what is left for the
        # soil, and SPAM subtracts it again.
        if eos_soil > _SMALL and self.meinf in ("R", "S", "M"):
            self.em, eos_soil = mulch_evap_real(mulch, eos_soil)
            if eos_soil > self.em:
                eos_soil = f(eos_soil - self.em)
            else:
                eos_soil = 0.0

        # Evaporation from the soil
        if eos_soil > _SMALL:
            if self.mesev == "S":
                # Suleiman-Ritchie. Unlike the other method, it computes the upward flow.
                self.es, self.es_lyr, swdeltu[:], self.upflow = esr_soilevap(
                    eos_soil, s, sw, swdelts
                )
            else:
                self.es = self.soilev.rate(s.dlayr, eos_soil, s.ll, sw, sw_avail[1], s.u, winf)

        # Total evaporation from the soil, the mulch and the flood
        self.evap = f(f(self.es + self.em) + self.ef)

        # Potential transpiration
        if xhlai > _SMALL:
            self.eop = trans(
                weather.co2, self.crop, self.eo, self.evap, ktrans, weather.tavg, weather.windsp,
                xhlai, self.meevp, petstate.kcb, petstate.refet,
            )  # fmt: skip
        else:
            self.eop = 0.0

        # Transpiration: the smaller of the demand and what the roots can take up
        if xhlai > _MIN_ET and self.eop > _MIN_ET:
            self.ep = min(self.eop, f(self.trwup * 10.0))
        else:
            self.ep = 0.0

        if plant:
            # Take the evaporation off the water that the roots can extract: from the top
            # layer, or from every layer with the Suleiman-Ritchie method.
            count = 1 if self.mesev == "R" else nlayr
            for layer in range(1, count + 1):
                es = self.es if self.mesev == "R" else self.es_lyr[layer]
                loss = f(f(_MM_TO_CM * es) / f(s.dlayr[layer]))
                sw_avail[layer] = max(0.0, f(sw_avail[layer] - loss))
            self.ep, self.swdeltx, self.trwu = xtract(
                nlayr, s.dlayr, s.ll, sw, sw_avail, self.trwup, uh2o, self.ep, self.rwu
            )

    def integr(self) -> None:
        """Accumulate seasonal fluxes as separate REAL sums (SPAM.for, INTEGR)."""
        if self.iswwat == "Y":
            self.et = f(self.evap + self.ep)
            self.cef = f(self.cef + self.ef)
            self.cem = f(self.cem + self.em)
            self.ceo = f(self.ceo + self.eo)
            self.cep = f(self.cep + self.ep)
            self.ces = f(self.ces + self.es)
            self.cevap = f(self.cevap + self.evap)
            self.cet = f(self.cet + self.et)
