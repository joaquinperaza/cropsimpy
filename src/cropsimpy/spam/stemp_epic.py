"""Soil temperature by layer, EPIC method (simulation option ``METMP = E``).

The method of Potter and Williams (1994), from the EPIC model. The temperature of the soil
surface follows that of the air over the last days, shifted towards the maximum or the minimum
by the fraction of wet days of the last 30 (days with rain or irrigation), and held back by
the cover of the soil: the crop, the mulch or the snow keep it near the temperature of the day
before. Each layer moves halfway every day towards a temperature between that of the surface
and the mean annual temperature of the air, nearer the latter the deeper the layer, at a depth
scale that depends on the bulk density and the water content of the profile.

The routine reads what other modules put in DSSAT-CSM's ``ModuleData``, as they put it last:
the mass of the mulch (``SoilOrg`` puts it when the season starts and every day in its
integration), the snow (the water balance puts it in its rates, and only with the water
balance switched on; zero when a run starts), the dry matter of the tops of the crop (``OPVIEW``
puts it in the outputs of the day; CROPGRO and the CERES models of maize, sorghum, rice and
NWheat call it, CSCER and CSCRP never do, and their crop does not cover the soil) and the irrigation (the irrigation module puts it
in its integration: the routine sees yesterday's). The driver passes those values.

DSSAT's quirks, reproduced:

- The five-day memory of the surface temperature gets each day's value twice: it is stored in
  its first place before the others are shifted, so the first two places hold today's.
- The water held in the profile at its drained upper limit, used without a water balance, is
  not reset in the rates: it grows every day.
- The depth of the layers is taken when the season starts: a soil whose layers change keeps
  the depths of the first day.
- The initial water content is read from the temporary file of the input module, as written,
  and raised to the lower limit where it is below it.
- ``SOILT_EPIC`` keeps the mean surface temperature of its last call (``X2_PREV``) from one run
  of a session to the next: `SoiltEpicMemory`.

Every operation is rounded to a REAL as the Fortran stores it, with the REAL exponential and
logarithm: the balances of the soil print small differences of large sums, where the last bits
of the temperature of a layer show.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``SPAM/STEMP_EPIC.for`` (``STEMP_EPIC``, ``SOILT_EPIC``) and the daily values
that ``SPAM/OpStemp.for`` writes to ``SoilTemp.OUT``.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from cropsimpy.core.fortran import NL, nint
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.crops.crgro._power import exp_real as expf
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.spam._optics import logf
from cropsimpy.spam.stemp import opstemp_record

ERRKEY = "EPIC S"  # "EPIC STEMP", in the six characters of its declaration
LAG = 0.5  # Weight of yesterday's temperature of a layer


@dataclass
class SoiltEpicMemory:
    """What ``SOILT_EPIC`` keeps (``SAVE``) from one run of a session to the next."""

    x2_prev: float = 0.0  # Mean surface temperature of the last call, deg C (X2_PREV)


class StempEpic:
    """Soil temperature, EPIC method: the state it carries from day to day and one method per
    phase."""

    def __init__(
        self, soilprop: SoilProp, iswwat: str, memory: SoiltEpicMemory | None = None
    ) -> None:
        self.soilprop = soilprop
        self.iswwat = iswwat
        self.memory = memory if memory is not None else SoiltEpicMemory()
        self.st: list[float] = [0.0] * (NL + 1)  # Temperature of the layers, deg C
        self.srftemp = 0.0  # Temperature of the soil surface, deg C
        self.tma: list[float] = [0.0] * 6  # Surface temperature of the last five days
        self.x2_avg = 0.0  # Their mean
        self.cumdpt = 0.0  # Depth of the profile, mm
        self.dsmid: list[float] = [0.0] * (NL + 1)  # Depth to the middle of each layer, mm
        self.tdl = 0.0  # Water in the profile at the drained upper limit, cm
        self.wft = 0.0  # Fraction of wet days (rain or irrigation) of the last 30
        self.wetday: list[int] = [0] * 31  # Which of the last 30 days were wet (WetDay(30))
        self.ndays = 0  # Days in that memory
        # The snow as the routine last read it (ModuleData's WATER SNOW): the water balance
        # puts zero when a run starts, and the routine reads it again when a season starts.
        self.snow = 0.0

    def seasinit(
        self,
        run: int,
        rnmode: str,
        swi: Sequence[float],
        tavg: float,
        tmax: float,
        tmin: float,
        tav: float,
        mulchmass: float,
    ) -> None:
        """Start a season, with the weather of the day that initializes it.

        ``run`` and ``rnmode`` are the run and the run mode of the control variable: a run of
        a sequence after the first goes on with the temperatures of the run before. ``swi``
        is the initial water content of the layers that the water balance starts from (that
        of the temporary file of the input module, raised to air-dry soil in the top layer and
        to the lower limit below it), and ``mulchmass`` the mass of the mulch (kg/ha) when the
        season starts.
        """
        s = self.soilprop
        nlayr = s.nlayr
        ll = s.ll
        dul = s.dul

        if run == 1 or rnmode not in ("Q", "F"):
            if self.iswwat != "N":
                # STEMP_EPIC reads the initial soil water from the temporary file and raises it
                # to the lower limit. The water balance raised the same values to air-dry soil
                # in the top layer and to the lower limit below it: raised to the lower limit,
                # they are those of STEMP_EPIC. (Not for a value above saturation, which
                # SOILDYN lowers to saturation, and so does the water balance of cropsimpy.)
                swi = [max(swi[layer], ll[layer]) if layer else 0.0 for layer in range(NL + 1)]
            else:
                swi = list(dul)

            self.tdl = 0.0
            self.cumdpt = 0.0
            for layer in range(1, nlayr + 1):
                thickness = f(s.dlayr[layer])
                self.dsmid[layer] = f(self.cumdpt + f(thickness * 5.0))  # mm depth to midpoint
                self.cumdpt = f(self.cumdpt + f(thickness * 10.0))  # mm profile depth
            b, dp, pesw, ww = self._profile(swi)

            for i in range(1, 6):
                self.tma[i] = f(nint(f(f(tavg) * 10000.0)) / 10000.0)
            self.x2_avg = f(self.tma[1] * 5.0)

            for layer in range(1, nlayr + 1):
                self.st[layer] = f(tavg)

            # Memory of the last 30 days: the fraction of wet days (rain and irrigation)
            self.wft = f(0.1)
            self.wetday = [0] * 31
            self.ndays = 0

            bcv = self._cover(f(mulchmass))
            for _ in range(8):
                self._soilt(b, bcv, dp, pesw, tav, tavg, tmax, tmin, 0, ww)

        warning(
            ERRKEY,
            [
                "Running EPIC soil temperature routine.",
                "Start simulation at least 30 days early to initialize",
                "  soil temperature parameters.",
            ],
        )

    def rate(
        self,
        sw: Sequence[float],
        tavg: float,
        tmax: float,
        tmin: float,
        tav: float,
        rain: float,
        depir: float,
        biomas: float,
        mulchmass: float,
        snow: float,
    ) -> None:
        """Compute today's soil temperatures.

        ``rain`` is today's rain and ``depir`` the irrigation of yesterday (mm), ``biomas``
        the dry matter of the tops of the crop and ``mulchmass`` the mass of the mulch
        (kg/ha), and ``snow`` the snow on the ground (mm), as DSSAT's ``ModuleData`` holds
        them (see the module).
        """
        b, dp, pesw, ww = self._profile(sw)

        # Memory of the last 30 days: the fraction of wet days (rain and irrigation)
        wetday = self.wetday
        if self.ndays == 30:
            for i in range(1, 30):
                wetday[i] = wetday[i + 1]
        else:
            self.ndays = self.ndays + 1
        if f(f(rain) + f(depir)) > f(1.0e-6):
            wetday[self.ndays] = 1
        else:
            wetday[self.ndays] = 0
        nwetdays = 0
        for i in range(1, 31):
            nwetdays = nwetdays + wetday[i]
        self.wft = f(nwetdays / self.ndays)

        self.snow = snow
        bcv = self._cover(f(f(biomas) + f(mulchmass)))

        self._soilt(b, bcv, dp, pesw, tav, tavg, tmax, tmin, wetday[self.ndays], ww)

    def _profile(self, sw: Sequence[float]) -> tuple[float, float, float, float]:
        """The scale of the damping depth (``B``, ``DP``), the water (``PESW``) and ``WW``."""
        s = self.soilprop
        tbd = tll = tsw = 0.0
        for layer in range(1, s.nlayr + 1):
            thickness = f(s.dlayr[layer])
            tbd = f(tbd + f(f(s.bd[layer]) * thickness))
            tll = f(tll + f(f(s.ll[layer]) * thickness))
            tsw = f(tsw + f(f(sw[layer]) * thickness))
            # Not reset in the rates: it grows from day to day, as in STEMP_EPIC. It is used only
            # when the water balance is switched off.
            self.tdl = f(self.tdl + f(f(s.dul[layer]) * thickness))
        # Without a water balance, the water content at the drained upper limit
        pesw = max(0.0, f((tsw if self.iswwat == "Y" else self.tdl) - tll))  # cm
        abd = f(tbd / f(s.ds[s.nlayr]))
        fx = f(abd / f(abd + f(686.0 * expf(f(f(-5.63) * abd)))))
        dp = f(1000.0 + f(2500.0 * fx))  # mm
        ww = f(f(0.356) - f(f(0.144) * abd))  # Volume fraction
        return logf(f(500.0 / dp)), dp, pesw, ww

    def _cover(self, mass: float) -> float:
        """The cover of the soil (``BCV``), of the dry matter on it (kg/ha) or of the snow."""
        cv = f(mass / 1000.0)  # t/ha
        bcv1 = f(cv / f(cv + expf(f(f(5.3396) - f(f(2.3951) * cv)))))
        snow = f(self.snow)
        bcv2 = f(snow / f(snow + expf(f(f(2.303) - f(f(0.2197) * snow)))))
        return max(bcv1, bcv2)

    def _soilt(
        self,
        b: float,
        bcv: float,
        dp: float,
        pesw: float,
        tav: float,
        tavg: float,
        tmax: float,
        tmin: float,
        wetday: int,
        ww: float,
    ) -> None:
        """Update the five-day memory and the temperature of each layer (``SOILT_EPIC``)."""
        tav, tavg = f(tav), f(tavg)
        if f(ww * self.cumdpt) == 0.0:
            # STEMP_EPIC, like STEMP, starts in the first run of a sequence only: SPAM did not
            # call it there with the hourly energy balance (see `Stemp._started`).
            raise FloatingPointError(
                "STEMP_EPIC: the depth of the soil profile is zero because the soil "
                "temperature never started (a run of a sequence after one with the hourly "
                "energy balance, EVAPO = Z): DSSAT-CSM stops with a floating point exception "
                "(division by zero)"
            )
        # Ratio: cm / mm * mm/cm
        wc = f(f(max(f(0.01), pesw) / f(ww * self.cumdpt)) * 10.0)

        ratio = f(f(1.0 - wc) / f(1.0 + wc))
        dd = f(expf(f(b * f(ratio * ratio))) * dp)  # Damping depth, mm

        # Potter and Williams (1994): the surface temperature of a wet day (eq. 2) and of a
        # dry day (eq. 1, without its term of the surface temperature).
        if wetday > 0:
            x2 = f(f(self.wft * f(tavg - f(tmin))) + f(tmin))
        else:
            x2 = f(f(f(self.wft * f(f(tmax) - tavg)) + tavg) + 2.0)

        tma = self.tma
        tma[1] = x2
        for k in range(5, 1, -1):
            tma[k] = tma[k - 1]
        total = 0.0
        for k in range(1, 6):
            total = f(total + tma[k])
        self.x2_avg = f(total / 5.0)

        # Eq. 4: the cover holds the surface at yesterday's temperature.
        x3 = f(f(f(1.0 - bcv) * self.x2_avg) + f(bcv * self.memory.x2_prev))
        self.srftemp = min(self.x2_avg, x3)

        # Eq. 6 to 8
        x1 = f(tav - x3)
        st = self.st
        dsmid = self.dsmid
        for layer in range(1, self.soilprop.nlayr + 1):
            zd = f(dsmid[layer] / dd)
            share = f(zd / f(zd + expf(f(f(-0.8669) - f(f(2.0775) * zd)))))
            st[layer] = f(f(LAG * st[layer]) + f(f(1.0 - LAG) * f(f(share * x1) + x3)))

        self.memory.x2_prev = self.x2_avg

    def daily_output(self, yrdoy: int, das: int) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``SoilTemp.OUT``."""
        return opstemp_record(yrdoy, das, self.srftemp, self.st, self.soilprop.nlayr)
