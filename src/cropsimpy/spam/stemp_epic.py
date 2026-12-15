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
puts it in the outputs of the day; only CERES-Maize calls it: the wheat and barley model never
does, and their crop does not cover the soil) and the irrigation (the irrigation module puts it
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

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``SPAM/STEMP_EPIC.for`` (``STEMP_EPIC``, ``SOILT_EPIC``) and the daily values
that ``SPAM/OpStemp.for`` writes to ``SoilTemp.OUT``.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from math import exp, log

from cropsimpy.core.fortran import NL, nint
from cropsimpy.core.messages import warning
from cropsimpy.soil.soildyn import SoilProp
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
        bd = s.bd
        dlayr = s.dlayr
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

            tbd = 0.0
            tll = 0.0
            tsw = 0.0
            self.tdl = 0.0
            self.cumdpt = 0.0
            for layer in range(1, nlayr + 1):
                self.dsmid[layer] = self.cumdpt + dlayr[layer] * 5.0  # mm depth to midpoint
                self.cumdpt = self.cumdpt + dlayr[layer] * 10.0  # mm profile depth
                tbd = tbd + bd[layer] * dlayr[layer]
                tll = tll + ll[layer] * dlayr[layer]
                tsw = tsw + swi[layer] * dlayr[layer]
                self.tdl = self.tdl + dul[layer] * dlayr[layer]

            if self.iswwat == "Y":
                pesw = max(0.0, tsw - tll)  # cm
            else:
                # Without a water balance, the water content at the drained upper limit
                pesw = max(0.0, self.tdl - tll)

            abd = tbd / s.ds[nlayr]
            fx = abd / (abd + 686.0 * exp(-5.63 * abd))
            dp = 1000.0 + 2500.0 * fx
            ww = 0.356 - 0.144 * abd
            b = log(500.0 / dp)

            tma = self.tma
            for i in range(1, 6):
                tma[i] = nint(tavg * 10000.0) / 10000.0
            self.x2_avg = tma[1] * 5.0

            for layer in range(1, nlayr + 1):
                self.st[layer] = tavg

            # Memory of the last 30 days: the fraction of wet days (rain and irrigation)
            self.wft = 0.1
            self.wetday = [0] * 31
            self.ndays = 0

            # Soil cover
            snow = self.snow
            cv = mulchmass / 1000.0  # t/ha
            bcv1 = cv / (cv + exp(5.3396 - 2.3951 * cv))
            bcv2 = snow / (snow + exp(2.303 - 0.2197 * snow))
            bcv = max(bcv1, bcv2)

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
        s = self.soilprop
        nlayr = s.nlayr
        bd = s.bd
        dlayr = s.dlayr
        tbd = 0.0
        tll = 0.0
        tsw = 0.0
        for layer in range(1, nlayr + 1):
            tbd = tbd + bd[layer] * dlayr[layer]
            # Not reset: it grows from day to day, as in STEMP_EPIC. It is used only when
            # the water balance is switched off.
            self.tdl = self.tdl + s.dul[layer] * dlayr[layer]
            tll = tll + s.ll[layer] * dlayr[layer]
            tsw = tsw + sw[layer] * dlayr[layer]

        abd = tbd / s.ds[nlayr]
        fx = abd / (abd + 686.0 * exp(-5.63 * abd))
        dp = 1000.0 + 2500.0 * fx  # mm
        ww = 0.356 - 0.144 * abd  # Volume fraction
        b = log(500.0 / dp)

        if self.iswwat == "Y":
            pesw = max(0.0, tsw - tll)  # cm
        else:
            # Without a water balance, the water content at the drained upper limit
            pesw = max(0.0, self.tdl - tll)  # cm

        # Memory of the last 30 days: the fraction of wet days (rain and irrigation)
        wetday = self.wetday
        if self.ndays == 30:
            for i in range(1, 30):
                wetday[i] = wetday[i + 1]
        else:
            self.ndays = self.ndays + 1
        if rain + depir > 1.0e-6:
            wetday[self.ndays] = 1
        else:
            wetday[self.ndays] = 0
        nwetdays = 0
        for i in range(1, 31):
            nwetdays = nwetdays + wetday[i]
        self.wft = float(nwetdays) / float(self.ndays)

        # Soil cover
        self.snow = snow
        cv = (biomas + mulchmass) / 1000.0  # t/ha
        bcv1 = cv / (cv + exp(5.3396 - 2.3951 * cv))
        bcv2 = snow / (snow + exp(2.303 - 0.2197 * snow))
        bcv = max(bcv1, bcv2)

        self._soilt(b, bcv, dp, pesw, tav, tavg, tmax, tmin, wetday[self.ndays], ww)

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
        wc = max(0.01, pesw) / (ww * self.cumdpt) * 10.0  # Ratio: cm / mm * mm/cm

        fx = exp(b * ((1.0 - wc) / (1.0 + wc)) ** 2)
        dd = fx * dp  # Damping depth, mm

        # Potter and Williams (1994): the surface temperature of a wet day (eq. 2) and of a
        # dry day (eq. 1, without its term of the surface temperature).
        if wetday > 0:
            x2 = self.wft * (tavg - tmin) + tmin
        else:
            x2 = self.wft * (tmax - tavg) + tavg + 2.0

        tma = self.tma
        tma[1] = x2
        for k in range(5, 1, -1):
            tma[k] = tma[k - 1]
        total = 0.0
        for k in range(1, 6):
            total = total + tma[k]
        self.x2_avg = total / 5.0

        # Eq. 4: the cover holds the surface at yesterday's temperature.
        x3 = (1.0 - bcv) * self.x2_avg + bcv * self.memory.x2_prev
        self.srftemp = min(self.x2_avg, x3)

        # Eq. 6 to 8
        x1 = tav - x3
        st = self.st
        dsmid = self.dsmid
        for layer in range(1, self.soilprop.nlayr + 1):
            zd = dsmid[layer] / dd
            f = zd / (zd + exp(-0.8669 - 2.0775 * zd))
            st[layer] = LAG * st[layer] + (1.0 - LAG) * (f * x1 + x3)

        self.memory.x2_prev = self.x2_avg

    def daily_output(self, yrdoy: int, das: int) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``SoilTemp.OUT``."""
        return opstemp_record(yrdoy, das, self.srftemp, self.st, self.soilprop.nlayr)
