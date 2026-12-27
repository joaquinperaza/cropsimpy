"""Hourly leaf photosynthesis and daily carbon supply for CROPGRO soybean.

Fortran sources: ``SPAM/ETPHOT.for`` (ETPHOT, ETINP, PGINP, PGIND and SOIL10),
``SPAM/SPAM.for`` and ``SPAM/OPETPHOT.for``. For PHOTO = L with daily
evapotranspiration, SPAM first computes the potential transpiration and root
water uptake. ETPHOT applies their ratio to canopy assimilation and carries
the effect of water stress during seed filling from one day to the next.
"""

from collections.abc import Sequence

from cropsimpy.core.dates import yr_doy
from cropsimpy.core.fortran import as_written
from cropsimpy.core.fortran import single as f32
from cropsimpy.crops.crgro._power import exp_real, pow_real
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.spam.etphr import CanopyHour, LeafParameters, canopg
from cropsimpy.spam.radabs import radabs
from cropsimpy.weather.weathr import TS, WeatherVars

# Conversion from µmol per second over the hour to mol, and the same for a
# fraction given in percent. The literal factors are REAL in ETPHOT.
MOL_PER_HOUR = f32(0.0036)
MOL_PER_HOUR_PERCENT = f32(0.000036)
MG_PER_UMOL_CO2 = f32(0.044)


def _disease_factor(pdla: float, betals: float) -> float:
    """Return the effect of the diseased leaf area on LFMAX and QEFF (``BETAMX`` of PGLFEQ).

    ``BETAMX = (1.0-PDLA/100.)**BETALS`` is a REAL power with a REAL exponent: the compiled
    DSSAT-CSM calls ``powf``, whose result is not always the power in double precision
    rounded to REAL (`cropsimpy.crops.crgro._power`).
    """
    base = f32(1.0 - f32(f32(pdla) / 100.0))
    betals = f32(betals)
    if betals == 0.0 or base == 1.0:
        return 1.0
    if base < 0.0:
        if betals != int(betals):
            raise FloatingPointError(
                f"a diseased leaf area of {pdla} % (PDLA) gives a negative number to a "
                "fractional power (BETAMX of PGLFEQ): DSSAT-CSM stops with a floating point "
                "exception"
            )
        power = pow_real(-base, betals)
        return -power if int(betals) % 2 else power
    return pow_real(base, betals)


def pgind(palbw: float, dul: Sequence[float], sw: Sequence[float]) -> float:
    """Return the PAR albedo of the top 10 cm, with SOIL10's two-layer average."""
    dul2 = 0.5 * (dul[1] + dul[2])
    sw2 = 0.5 * (sw[1] + sw[2])
    if sw2 >= dul2:
        return palbw
    palbd = palbw * 1.25
    return palbd - (palbd - palbw) / dul2 * sw2


class ETPhot:
    """Leaf photosynthesis of a crop, from sowing to harvest.

    Supply row spacing in cm and row azimuth in degrees as in the planting
    record. The soil object supplies the current fertility factor and the
    drained upper limit of the soil layers. With ``iswdis`` ``"O"`` (``DISES = O``) the
    ozone of the weather reduces the photosynthesis of the day, by the sensitivity of the
    ecotype (``FOZ1``, ``OBASE``).
    """

    def __init__(
        self,
        cultivar: Cultivar,
        species: Species,
        rowspc: float,
        azir: float | None,
        soilprop: SoilProp,
        ecotype: Ecotype | None = None,
        iswdis: str = "N",
    ) -> None:
        self.p = LeafParameters(cultivar, species)
        self.soilprop = soilprop
        # PGINP: the CO2 response of the species (second line of its photosynthesis section)
        # and the ozone parameters of the ecotype, for the ozone damage (DISES = O)
        self.iswdis = iswdis
        spe = species.coefficients
        self.ccmp, self.ccmax, self.cceff = (
            f32(spe[name][0]) if name in spe else 0.0 for name in ("CCMP", "CCMAX", "CCEFF")
        )
        eco = ecotype.coefficients if ecotype is not None else {}
        self.foz1 = f32(eco.get("FOZ1", 0.0))
        self.obase = f32(eco.get("OBASE", 0.0))
        self.rowspc = f32(as_written(rowspc, 0) / 100.0)
        self.azir = as_written(azir, 0) if azir is not None else -99.0
        self.phthrs10 = f32(as_written(cultivar.coefficients["SD-PM"], 2))
        # PGINP overwrites ETINP's PALBW with 0.6 * SALB. Its argument is
        # ETPHOT's saved SALB, initialized to zero and only set by ETIND
        # when EVAPO = Z. It does not receive the soil's SALBW here.
        self.palbw = 0.0
        self.seasinit()

    def seasinit(self) -> None:
        """Reset the accumulated seed-filling stress and daily output."""
        self.cumstr = 0.0
        self.swfac = self.agefac = 1.0
        self.pg = self.pgco2 = self.pgnoon = self.pgday = 0.0
        self.pcinpd = self.pcinpn = self.pcabpd = 0.0
        self.slwsln = self.slwshn = 0.0
        self.pnlsln = self.pnlshn = 0.0
        self.lmxsln = self.lmxshn = 0.0
        self.tgon = self.tgroav = 0.0

    def rate(
        self,
        weather: WeatherVars,
        sw: Sequence[float],
        das: int,
        xlai: float,
        canht: float,
        canwh: float,
        pltpop: float,
        rnitp: float,
        slaad: float,
        excess: float,
        nr5: int,
        dxr57: float,
        xpod: float,
        eop: float,
        trwup: float,
        iswwat: str,
        pstres1: float = 1.0,
        *,
        xhlai: float | None = None,
        pdla: float = 0.0,
        betals: float = 0.0,
    ) -> None:
        """Calculate today's gross photosynthesis (``pg``, g carbohydrate m⁻² d⁻¹).

        The canopy, leaf N (%), specific leaf area (cm²/g), population and
        development are those available at the start of the day. Supply
        potential transpiration in mm/d and potential root water uptake in cm/d.
        """
        self.tgon = weather.tairhr[TS // 2]
        self.tgroav = weather.tgroav
        # SPAM skips the RATE call until living leaf area is positive. OUTPUT
        # still reads today's temperatures from WEATHER on those days.
        if (xlai if xhlai is None else xhlai) <= 0.0:
            return
        p = self.p
        # CANOPY caps width at the row spacing. Both are REAL when SHADOW
        # decides whether the ground is fully shaded (e.g. a 0.18 m row).
        xlai, canht, canwh = f32(xlai), f32(canht), f32(canwh)
        rnitp, slaad, pltpop = f32(rnitp), f32(slaad), f32(pltpop)
        co2, tmin = f32(weather.co2), f32(weather.tmin)
        if self.rowspc > 0.0 and pltpop > 0.0:
            betn = f32(1.0 / f32(self.rowspc * pltpop))
        else:
            betn = 0.0
        palb = pgind(self.palbw, self.soilprop.dul, sw)
        betamx = _disease_factor(pdla, betals)
        daypar = dyabsp = dyintp = pgday = 0.0
        tincr = 24.0 / TS
        for h in range(1, TS + 1):
            hs = h * tincr
            if not weather.snup < hs < weather.sndn:
                # ETPHR resets AGEFAC on *every* call, even at midnight.
                self.agefac = 1.0
                if h == TS // 2:
                    self._noon(CanopyHour(), 0.0)
                continue

            parhr = f32(weather.parhr[h])
            light = radabs(
                self.azir,
                f32(weather.azzon[h]),
                f32(weather.beta[h]),
                betn,
                canht,
                canwh,
                f32(weather.frdifp[h]),
                p.lfangd,
                palb,
                parhr,
                self.rowspc,
                p.scvp,
                xlai,
            )
            hour = canopg(p, light, co2, rnitp, slaad, f32(weather.tairhr[h]), tmin, betamx)
            self.agefac = hour.agefac
            # The daily total passes through a REAL after each hour. This
            # affects PG, which is carried forward through the crop's mass balance.
            pgday = f32(pgday + f32(f32(tincr * hour.pghr * 44.0) * MOL_PER_HOUR))
            daypar = f32(daypar + f32(tincr * parhr * MOL_PER_HOUR))
            dyabsp = f32(dyabsp + f32(f32(tincr * light.pcabsp * parhr) * MOL_PER_HOUR_PERCENT))
            dyintp = f32(dyintp + f32(f32(tincr * light.pcintp * parhr) * MOL_PER_HOUR_PERCENT))
            if h == TS // 2:
                self._noon(hour, light.pcintp)

        if daypar > 0.0:
            self.pcabpd = f32(f32(dyabsp / daypar) * 100.0)
            self.pcinpd = f32(f32(dyintp / daypar) * 100.0)
        else:
            self.pcabpd = self.pcinpd = 0.0
        self.pgday = pgday
        slpf = f32(self.soilprop.slpf)
        self.pg = f32(f32(f32(pgday / 44.0) * 30.0) * slpf)
        self.pgco2 = f32(pgday * slpf)
        self.swfac = 1.0
        eop, trwup, pstres1 = f32(eop), f32(trwup), f32(pstres1)
        if eop > f32(1.0e-4) and iswwat == "Y":
            demand = f32(eop * f32(0.1))
            if demand >= trwup:
                self.swfac = f32(trwup / demand)

        # Ozone stress on photosynthesis: FO3 between 0 (maximum stress) and 1 (none). It
        # interacts with the CO2 (PRATIO, as in PHOTO, with a reference of 330 ppm) and with
        # the water stress: the smaller of SWFAC and PRFO3 reduces the photosynthesis.
        prfo3 = 1.0
        if self.iswdis == "O":
            ozon7 = f32(getattr(weather, "ozon7", -99.0))
            if ozon7 > self.obase:
                slope = f32(self.foz1 / 100.0)
                fo3 = f32(f32(-slope * ozon7) + f32(1.0 + f32(slope * self.obase)))
                fo3 = max(fo3, 0.0)
            else:
                fo3 = 1.0
            cck = f32(self.cceff / self.ccmax)
            a0 = f32(-self.ccmax * f32(1.0 - exp_real(f32(-cck * self.ccmp))))
            pratio = f32(a0 + f32(self.ccmax * f32(1.0 - exp_real(f32(-cck * co2)))))
            if self.swfac > 0.0:
                prfo3 = min(1.0, f32(f32(fo3 * pratio) / self.swfac))
        factor = min(self.swfac, prfo3)
        self.pg = f32(f32(self.pg * factor) * pstres1)
        self.pgco2 = f32(f32(self.pgco2 * factor) * pstres1)
        self.lmxsln = f32(f32(self.lmxsln * factor) * pstres1)
        self.lmxshn = f32(f32(self.lmxshn * factor) * pstres1)
        self.pgnoon = f32(f32(self.pgnoon * factor) * pstres1)
        if das > nr5:
            stress = f32(f32(dxr57) * f32(1.0 - self.swfac))
            self.cumstr = f32(self.cumstr + f32(f32(stress * f32(xpod)) / self.phthrs10))
            self.pg = f32(self.pg * f32(1.0 - f32(f32(0.3) * self.cumstr)))
        else:
            self.cumstr = 0.0
        self.pg = f32(self.pg * f32(excess))

    def _noon(self, hour: CanopyHour, pcintp: float) -> None:
        self.lmxsln = f32(hour.lfmxsl * MG_PER_UMOL_CO2)
        self.lmxshn = f32(hour.lfmxsh * MG_PER_UMOL_CO2)
        self.pcinpn = pcintp
        self.pgnoon = f32(hour.pghr * MG_PER_UMOL_CO2)
        self.pnlsln = hour.pcnlsl
        self.pnlshn = hour.pcnlsh
        self.slwsln = f32(hour.slwsl * 1000.0)
        self.slwshn = f32(hour.slwsh * 1000.0)

    def daily_output(self, yrdoy: int, das: int) -> dict[str, float]:
        """Return the daily and solar-noon variables of ``ETPhot.OUT``."""
        year, doy = yr_doy(yrdoy)
        return {
            "YEAR": year,
            "DOY": doy,
            "DAS": das,
            "LI%D": self.pcinpd,
            "PHAD": self.pg,
            "PHAN": self.pgnoon,
            "LI%N": self.pcinpn,
            "SLLN": self.slwsln,
            "SLHN": self.slwshn,
            "N%LN": self.pnlsln,
            "N%HN": self.pnlshn,
            "LMLN": self.lmxsln,
            "LMHN": self.lmxshn,
            "TGON": self.tgon,
            "TGAV": self.tgroav,
        }


def fallow_output(
    last: ETPhot | None, yrdoy: int, das: int, weather: WeatherVars
) -> dict[str, float]:
    """Return the line that ``OPETPHOT`` writes when a fallow with ``PHOTO = L`` ends.

    ``last`` is the last crop of the session with leaf photosynthesis, whose values ``ETPHOT``
    keeps (zero without one). The temperatures are those of the last day of the fallow.
    """
    year, doy = yr_doy(yrdoy)
    if last is None:
        names = ("LI%D", "PHAD", "PHAN", "LI%N", "SLLN", "SLHN", "N%LN", "N%HN", "LMLN", "LMHN")
        record = dict.fromkeys(names, 0.0)
    else:
        record = last.daily_output(yrdoy, das)
    dated = {"YEAR": year, "DOY": doy, "DAS": das} | record
    return dated | {"TGON": weather.tairhr[TS // 2], "TGAV": weather.tgroav}
