"""Hourly leaf photosynthesis and daily carbon supply of the CROPGRO crops, and their hourly
energy balance.

Fortran sources: ``SPAM/ETPHOT.for`` (ETPHOT, ETINP, ETIND, PGINP, PGIND, SOIL10 and SOIL05),
``SPAM/SPAM.for`` and ``SPAM/OPETPHOT.for``. For PHOTO = L with daily
evapotranspiration, SPAM first computes the potential transpiration and root
water uptake. ETPHOT applies their ratio to canopy assimilation and carries
the effect of water stress during seed filling from one day to the next.

With the hourly energy balance (``EVAPO = Z``) ETPHOT computes the evapotranspiration too:
every hour of the day and of the night ETPHR solves the temperature of the sunlit leaves, of
the shaded leaves and of the soil surface, the transpiration and the soil evaporation
(`cropsimpy.spam.etphr`). The crop then grows at the temperature of the canopy, the soil
temperature is that of the heat flow between the layers, and the root water uptake limits
the transpiration hour by hour. Without a water balance ETPHOT computes the photosynthesis
only, as with daily evapotranspiration, and reports no temperature of the canopy.
"""

from collections.abc import Sequence

from cropsimpy.core.dates import yr_doy
from cropsimpy.core.fortran import NL, as_written
from cropsimpy.core.fortran import single as f32
from cropsimpy.crops.crgro._power import exp_real, pow_real
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.utils import tabex_real
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.spam.etphr import Canopy, CanopyHour, LeafParameters, Zones, canopg, etphr
from cropsimpy.spam.radabs import VerticalSun, radabs, radabs_zonal
from cropsimpy.spam.rootwu import RootWu
from cropsimpy.weather._real import humidity_real, hwind_real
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


# ETINP: the heat capacity and the thermal conductivity of the solids of the soil, of the
# water and of the air, and the shape factors of the particles (De Vries, 1963)
HCAPS = f32(2.17e6)
TCONDS = f32(7.8)
VHCWAT = f32(4.18e6)
TCAIR = f32(0.025)
TCWATR = f32(0.57)
GA = f32(1.0 / 7.0)
GC = f32(1.0 - f32(2.0 * GA))
LWIDTH = f32(0.02)  # Width of the leaves, m
RCUTIC = 5000.0  # Cuticular resistance, s/m


def pgind(palbw: float, dul: Sequence[float], sw: Sequence[float]) -> float:
    """Return the PAR albedo of the top 10 cm, with SOIL10's two-layer average."""
    return _albedo(palbw, _top(dul), _top(sw))


def _top(values: Sequence[float]) -> float:
    """The value of the top 10 cm, the mean of the two first layers (SOIL10)."""
    return f32(0.5 * f32(f32(values[1]) + f32(values[2])))


def _albedo(wet: float, dul2: float, sw2: float) -> float:
    """Albedo of the soil with its water: a dry soil reflects a quarter more (PGIND, ETIND)."""
    if sw2 >= dul2:
        return wet
    dry = f32(wet * 1.25)
    return f32(dry - f32(f32(f32(dry - wet) / dul2) * sw2))


def soil10(values: Sequence[float], nlayr: int, thickness: bool = False) -> list[float]:
    """Transform the layers of 5, 15... cm into layers of 10, 10... cm (SOIL10).

    The top layer of 10 cm, which keeps ETPHOT stable, has the mean of the two first layers,
    and the second the value of the second. ``thickness`` gives the thickness of the layers
    itself (cm). The values are zero below the profile.
    """
    out = [0.0] * (NL + 1)
    if thickness:
        out[1] = out[2] = 10.0
    else:
        out[1] = _top(values)
        out[2] = f32(values[2])
    for layer in range(3, nlayr + 1):
        out[layer] = f32(values[layer])
    return out


def soil05(values: Sequence[float], nlayr: int) -> list[float]:
    """Transform the layers of 10, 10... cm back into layers of 5, 15... cm (SOIL05)."""
    out = [0.0] * (NL + 1)
    out[1] = values[1]
    out[2] = f32(f32(values[1] + f32(2.0 * values[2])) / 3.0)
    for layer in range(3, nlayr + 1):
        out[layer] = values[layer]
    return out


def _thermal_tables(
    bd2: Sequence[float], dul2: Sequence[float], nlayr: int
) -> tuple[list[list[float]], list[list[float]], list[list[float]]]:
    """Water content, heat capacity and thermal conductivity of each layer when it is dry, at
    the drained upper limit and saturated (ETINP, after De Vries): the tables that ETIND
    interpolates with the water of the day."""
    hcaps = [0.0] * (NL + 1)
    tconds = [0.0] * (NL + 1)
    for layer in range(1, nlayr + 1):
        hcaps[layer], tconds[layer] = HCAPS, TCONDS
    hcaps2 = soil10(hcaps, nlayr)
    tcnds2 = soil10(tconds, nlayr)
    xsw, yshcap, yscond = [], [], []
    for layer in range(1, nlayr + 1):
        tcnds = tcnds2[layer]
        xsoil = f32(bd2[layer] / f32(2.65))
        xpore = f32(1.0 - xsoil)
        xs, yh, yc = [0.0] * 4, [0.0] * 4, [0.0] * 4
        for j in range(1, 4):
            if j == 1:  # Dry soil
                xair, xwater, fluid, corrn = xpore, 0.0, TCAIR, 1.25
            elif j == 2:  # At the drained upper limit
                xair, xwater, fluid, corrn = f32(xpore - dul2[layer]), dul2[layer], TCWATR, 1.0
            else:  # Saturated
                xair, xwater, fluid, corrn = 0.0, xpore, TCWATR, 1.0
            ratio = f32(f32(tcnds / fluid) - 1.0)
            ksoil = f32(
                f32(f32(2.0 / f32(1.0 + f32(ratio * GA))) + f32(1.0 / f32(1.0 + f32(ratio * GC))))
                / 3.0
            )
            solids = f32(ksoil * xsoil)
            xs[j] = xwater
            yh[j] = f32(f32(hcaps2[layer] * xsoil) + f32(VHCWAT * xwater))
            heat = f32(f32(f32(solids * tcnds) + f32(xwater * TCWATR)) + f32(xair * TCAIR))
            yc[j] = f32(f32(heat / f32(f32(solids + xwater) + xair)) * corrn)
        xsw.append(xs)
        yshcap.append(yh)
        yscond.append(yc)
    return xsw, yshcap, yscond


class EtphotMemory:
    """What ETPHOT keeps from one run of the session to the next (its ``SAVE`` variables).

    ``salb`` is the albedo of the soil that the energy balance computed on its last day (zero
    until a run with ``EVAPO = Z``): PGINP takes the albedo of the photosynthetically active
    radiation of the next runs from it, ``palbw``, when a run starts. ``tcan``, ``tcanav``
    and ``tcandy`` are the temperatures of the canopy of the last call, which ETPHOT gives to
    the crop when a season starts with the energy balance, before it computes those of its
    first day: without the energy balance they are those of the air and no mean (zero).
    ``leaf`` and ``palb`` are the parameters of the leaf photosynthesis that PGINP read in
    the last run with ``PHOTO = L`` and the albedo of the PAR that PGIND computed on its
    last day, which a run with ``PHOTO = C`` under the energy balance does not set again.
    ``srftemp`` is the temperature of the soil surface that the energy balance last had (that
    of noon of its last day), which the end of a fallow prints again. ``stemp_open`` says
    whether ``SoilTemp.OUT`` is open: ETPHOT has OPSTEMP open it when a season starts with the
    energy balance and close it when one ends, but SPAM makes that last call for
    ``PHOTO = L`` only, so that a crop with ``PHOTO = C`` leaves it open. ``stemp_layers`` is
    the number of layers of the last heading of that file (``N_LYR`` of OPSTEMP, which the
    start of a season sets with STEMP or with ETPHOT, and a fallow with the energy balance
    has neither): the line of the end of such a fallow has the layers of the run before.
    """

    __slots__ = (
        "leaf", "palb", "palbw", "salb", "srftemp", "stemp_layers", "stemp_open", "tcan",
        "tcanav", "tcandy",
    )  # fmt: skip

    def __init__(self) -> None:
        self.leaf: LeafParameters | None = None
        self.palb = 0.0
        self.palbw = 0.0
        self.salb = 0.0
        self.srftemp = 0.0
        self.stemp_layers = 0
        self.stemp_open = False
        self.tcan = [0.0] * (TS + 1)
        self.tcanav = 0.0
        self.tcandy = 0.0


class ETPhot:
    """Leaf photosynthesis of a crop, from sowing to harvest.

    Supply row spacing in cm and row azimuth in degrees as in the planting
    record. The soil object supplies the current fertility factor and the
    drained upper limit of the soil layers. With ``iswdis`` ``"O"`` (``DISES = O``) the
    ozone of the weather reduces the photosynthesis of the day, by the sensitivity of the
    ecotype (``FOZ1``, ``OBASE``).

    ``meevp`` is the evapotranspiration method: with ``"Z"`` and a water balance (``iswwat``)
    `rate` computes the energy balance of every hour, and leaves the evapotranspiration of
    the day (``eop``, ``ep``, ``es``, mm), the potential root water uptake (``rwu``,
    ``trwup``, cm), the temperatures of the canopy (``tcan`` of the 24 hours, their mean
    ``tcanav`` and that of the daylight hours ``tcandy``) and of the soil surface at noon
    (``srftemp``). ``memory`` is what ETPHOT keeps from the runs before in the session, and
    ``runinit`` says that the run starts (false in the seasons after the first of a seasonal
    run, which keep the albedo that the first one read).

    ``mepho`` is the photosynthesis method. A run of a sequence keeps the evapotranspiration
    method of the first one and has its own photosynthesis method: with ``"C"`` under a
    kept ``"Z"`` ETPHOT still solves the energy balance, but for the daylight hours of a
    canopy (see `etphr`), and computes no photosynthesis (``pg`` stays zero; the crop has
    that of PHOTO).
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
        meevp: str = "R",
        iswwat: str = "Y",
        memory: EtphotMemory | None = None,
        runinit: bool = True,
        mepho: str = "L",
    ) -> None:
        self.p = LeafParameters(cultivar, species)
        self.soilprop = soilprop
        self.meevp = meevp
        self.leaf = mepho == "L"
        if not self.leaf and meevp != "Z":
            raise ValueError("ETPHOT is not called with PHOTO = C but for the energy balance")
        # ETPHOT works without the energy balance when the water balance is off.
        self.zonal = meevp == "Z" and iswwat == "Y"
        self.memory = memory if memory is not None else EtphotMemory()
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
        if runinit and self.leaf:
            self.memory.palbw = f32(f32(0.6) * self.memory.salb)
        self.palbw = self.memory.palbw
        if self.leaf:
            # (Without it the session has had a run with PHOTO = L, which EVAPO = Z needs in
            # the first run: `memory.leaf` has the parameters that PGINP read then.)
            self.memory.leaf = self.p
        self.scvir = f32(4.0 * self.p.scvp)  # Scattering of the infrared by the leaves
        self.vertical = VerticalSun()
        self.zones = Zones([0.0] * (NL + 1))
        self.tcan = self.memory.tcan
        self.tcanav, self.tcandy = self.memory.tcanav, self.memory.tcandy
        self.eop = self.ep = self.es = 0.0
        self.rwu: list[float] = [0.0] * (NL + 1)
        self.trwup = 0.0
        self.srftemp = 0.0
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

    def seasinit_zonal(self, ta: float, st: list[float], rootwu: RootWu) -> None:
        """Start the season of the energy balance (ETPHOT's ``SEASINIT`` with ``EVAPO = Z``).

        The layers of the soil start at the normal temperature of the day, ``ta``; ``st`` is
        the soil temperature that SPAM gives to the other modules, changed in place.
        """
        tshr = self.zones.tshr
        for layer in range(1, self.soilprop.nlayr + 1):
            tshr[layer] = st[layer] = ta
        self.eop = self.ep = self.es = 0.0
        self.srftemp = self.memory.srftemp = ta
        rootwu.seasinit()
        self.rwu = [0.0] * (NL + 1)
        self.trwup = 0.0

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
        rlv: Sequence[float] = (),
        pormin: float = 0.0,
        rwumx: float = 0.0,
        rootwu: RootWu | None = None,
        st: list[float] | None = None,
    ) -> None:
        """Calculate today's gross photosynthesis (``pg``, g carbohydrate m⁻² d⁻¹).

        The canopy, leaf N (%), specific leaf area (cm²/g), population and
        development are those available at the start of the day. Supply
        potential transpiration in mm/d and potential root water uptake in cm/d.

        With the energy balance (``EVAPO = Z``) the day has no potential transpiration to
        start with: ``eop`` and ``trwup`` are not read, and the roots (``rlv``, ``pormin``,
        ``rwumx``, with SPAM's ``rootwu``) give the uptake that limits the transpiration of
        each hour. ``st`` is SPAM's soil temperature, which is changed in place.
        """
        self.tgon = weather.tairhr[TS // 2]
        self.tgroav = weather.tgroav
        if self.meevp == "Z" and not self.zonal:
            # Without a water balance ETPHR leaves the canopy at the temperature of the air,
            # and ETPHOT adds up no mean: zero is what it gives to the crop.
            self.tcan[1:] = weather.tairhr[1 : TS + 1]
            self.tcanav = self.tcandy = 0.0
            self._remember()
        # SPAM skips the RATE call until living leaf area is positive, but with the energy
        # balance. OUTPUT still reads today's temperatures from WEATHER on those days.
        if self.meevp != "Z" and (xlai if xhlai is None else xhlai) <= 0.0:
            return
        if self.meevp != "Z":
            # ETPHOT sets its means of the canopy to zero and ETPHR leaves each hour of the
            # canopy at the temperature of the air: what the next run with the energy balance
            # of the session gives to its crop when it starts.
            self.tcan[1:] = weather.tairhr[1 : TS + 1]
            self.tcanav = self.tcandy = 0.0
            self._remember()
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
        if self.leaf:
            palb = self.memory.palb = pgind(self.palbw, self.soilprop.dul, sw)
        else:
            palb = self.memory.palb  # PGIND is not called: that of its last day
        betamx = _disease_factor(pdla, betals)
        daypar = dyabsp = dyintp = pgday = 0.0
        tincr = 24.0 / TS
        if self.zonal:
            assert rootwu is not None and st is not None
            try:
                pgday, daypar, dyabsp, dyintp = self._energy_balance(
                    weather, sw, xlai, canht, canwh, betn, rnitp, slaad, co2, tmin, betamx,
                    palb, rlv, pormin, rwumx, rootwu, st,
                )  # fmt: skip
            except ZeroDivisionError as error:
                # DSSAT-CSM is compiled to stop on a division by zero.
                raise FloatingPointError(
                    "division by zero in the hourly energy balance (ETPHOT, EVAPO = Z): "
                    "DSSAT-CSM stops with a floating point exception"
                ) from error
            eop, trwup = self.eop, self.trwup
        if not self.leaf:
            return
        for h in range(1, TS + 1) if not self.zonal else ():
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
        if not self.zonal:
            # The energy balance has already reduced the photosynthesis of each hour with the
            # conductance of the leaves: ETPHOT applies no factor of the day to it.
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

    def _remember(self) -> None:
        """Keep the temperatures of the canopy for the next run of the session."""
        self.memory.tcanav, self.memory.tcandy = self.tcanav, self.tcandy

    def _energy_balance(
        self,
        weather: WeatherVars,
        sw: Sequence[float],
        xlai: float,
        canht: float,
        canwh: float,
        betn: float,
        rnitp: float,
        slaad: float,
        co2: float,
        tmin: float,
        betamx: float,
        palb: float,
        rlv: Sequence[float],
        pormin: float,
        rwumx: float,
        rootwu: RootWu,
        st: list[float],
    ) -> tuple[float, float, float, float]:
        """The 24 hours of a day with the energy balance (ETPHOT's ``RATE``, ``EVAPO = Z``).

        Returns the photosynthesis of the day (g CO2/m2), its PAR (mol/m2) and the PAR that
        the canopy absorbed and intercepted, and leaves the evapotranspiration, the root water
        uptake and the temperatures in the object.
        """
        p = self.p
        s = self.soilprop
        nlayr = s.nlayr
        zones = self.zones

        # ETINP: the layers of 10 cm, the water of the evaporation zone at its limits and the
        # thermal properties of the soil, which change with the tillage.
        dlayr2 = soil10(s.dlayr, nlayr, thickness=True)
        ll2 = soil10(s.ll, nlayr)
        dul2 = soil10(s.dul, nlayr)
        bd2 = soil10(s.bd, nlayr)
        dule = f32(f32(dul2[1] * dlayr2[1]) * 10.0)
        lle = f32(f32(ll2[1] * dlayr2[1]) * 10.0)
        xsw, yshcap, yscond = _thermal_tables(bd2, dul2, nlayr)

        # ETIND: the water of the evaporation zone, the thermal properties and the albedo of
        # the day.
        sw2 = soil10(sw, nlayr)
        zones.swe = f32(f32(sw2[1] * dlayr2[1]) * 10.0)
        dryness = f32(f32(f32(dule - zones.swe) / f32(dule - lle)) * 100.0)
        zones.cen = min(max(dryness, 0.0), 100.0)
        shcap = [0.0] * (NL + 1)
        stcond = [0.0] * (NL + 1)
        for layer in range(1, nlayr + 1):
            xc = xsw[layer - 1]
            shcap[layer] = tabex_real(yshcap[layer - 1], xc, sw2[layer], 3)
            stcond[layer] = tabex_real(yscond[layer - 1], xc, sw2[layer], 3)
        salb = self.memory.salb = _albedo(f32(s.salb), dul2[1], sw2[1])

        # Potential root water uptake of the day, whatever the leaf area
        self.rwu, self.trwup = rootwu.rate(s.dlayr, s.ll, nlayr, pormin, rlv, rwumx, s.sat, sw)
        uptake = f32(self.trwup * 10.0)

        # The hours of high transpiration against the 24 of the daily uptake: two hours of the
        # day, early in the morning, are humid.
        dayratio = f32(24.0 / f32(f32(weather.dayl) - 2.0))
        srad = f32(f32(weather.srad) * 1.0e6)
        rhumhr = humidity_real(weather.tdew, weather.tairhr)
        windhr = hwind_real(
            weather.dayl, weather.sndn, weather.snup, weather.windsp, weather.refht,
            weather.windht,
        )  # fmt: skip
        canopy = Canopy(
            canht, 0.0, f32(weather.clouds), dlayr2, dule, lle, LWIDTH, nlayr, RCUTIC,
            f32(weather.refht), shcap, stcond, f32(weather.ta),
        )  # fmt: skip
        tcan = self.tcan
        tshr = zones.tshr
        st2 = [0.0] * (NL + 1)
        eday = tday = eop = tcanav = tcandy = 0.0
        daypar = dyabsp = dyintp = pgday = 0.0
        nhour = 0
        for h in range(1, TS + 1):
            daytim = weather.snup < h < weather.sndn
            parhr, radhr = f32(weather.parhr[h]), f32(weather.radhr[h])
            light = radabs_zonal(
                self.vertical, h, daytim, self.azir, f32(weather.azzon[h]),
                f32(weather.beta[h]), betn, canht, canwh, f32(weather.frdifp[h]),
                f32(weather.frdifr[h]), p.lfangd, palb, parhr, radhr, self.rowspc, salb,
                self.scvir, p.scvp, xlai,
            )  # fmt: skip
            # The uptake of the day in proportion to the radiation of the hour, mm
            rwuh = f32(f32(uptake * f32(f32(radhr * 3600.0) / srad)) * dayratio)
            canopy.rhumhr, canopy.tairhr = rhumhr[h], f32(weather.tairhr[h])
            canopy.windhr = windhr[h]
            hour = etphr(
                p if self.leaf else self.memory.leaf, canopy, zones, light, daytim, xlai, co2,
                rnitp, slaad, tmin, rwuh, betamx, self.leaf,
            )  # fmt: skip
            tcan[h] = hour.tcan
            self.agefac = hour.agefac
            pgday = f32(pgday + f32(f32(hour.pghr * 44.0) * MOL_PER_HOUR))
            eday = f32(eday + hour.ehr)
            tday = f32(tday + hour.thr)
            eop = f32(eop + hour.t0hr)
            for layer in range(1, nlayr + 1):
                st2[layer] = f32(st2[layer] + tshr[layer])
            tcanav = f32(tcanav + hour.tcan)
            if daytim:
                tcandy = f32(tcandy + hour.tcan)
                nhour += 1
            daypar = f32(daypar + f32(parhr * MOL_PER_HOUR))
            dyabsp = f32(dyabsp + f32(f32(light.pcabsp * parhr) * MOL_PER_HOUR_PERCENT))
            dyintp = f32(dyintp + f32(f32(light.pcintp * parhr) * MOL_PER_HOUR_PERCENT))
            if h == TS // 2:
                if self.leaf:
                    self._noon(hour.leaves, light.pcintp)
                self.srftemp = self.memory.srftemp = zones.tsurf[3]

        # The means of the day: the soil temperature of the other modules is that of the 24
        # hours, in the layers of the soil profile.
        for layer in range(1, nlayr + 1):
            st2[layer] = f32(st2[layer] / TS)
        st[:] = soil05(st2, nlayr)
        self.tcanav = f32(tcanav / TS)
        self.tcandy = f32(tcandy / nhour) if nhour > 0 else 0.0
        self._remember()
        self.eop = eop
        self.ep = max(tday, 0.0)
        self.es = max(eday, 0.0)
        return pgday, daypar, dyabsp, dyintp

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

    ``last`` is the last crop of the session if it had the leaf photosynthesis, whose values
    ``ETPHOT`` keeps (zero without one, and after a crop with ``PHOTO = C`` under a kept energy
    balance, whose start set them to zero). The temperatures are those of the last day of
    the fallow.
    """
    year, doy = yr_doy(yrdoy)
    if last is None:
        names = ("LI%D", "PHAD", "PHAN", "LI%N", "SLLN", "SLHN", "N%LN", "N%HN", "LMLN", "LMHN")
        record = dict.fromkeys(names, 0.0)
    else:
        record = last.daily_output(yrdoy, das)
    dated = {"YEAR": year, "DOY": doy, "DAS": das} | record
    return dated | {"TGON": weather.tairhr[TS // 2], "TGAV": weather.tgroav}
