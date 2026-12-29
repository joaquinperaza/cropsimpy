"""Soil temperature by layer.

The temperature of a layer follows the annual cycle of the air temperature, damped and delayed
with depth, and corrected with the departure of the last five days from that cycle.

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``SPAM/STEMP.for`` (``STEMP``, ``SOILT``) and the daily values that
``SPAM/OpStemp.for`` writes to ``SoilTemp.OUT``.
"""

from collections.abc import Sequence
from math import cos, exp, log, sqrt

from cropsimpy.core.dates import yr_doy
from cropsimpy.core.fortran import NL, nint, single
from cropsimpy.soil.soildyn import SoilProp


class Stemp:
    """Soil temperature: the state it carries from day to day and one method per phase."""

    def __init__(self, soilprop: SoilProp, iswwat: str, metmp: str = "D") -> None:
        self.soilprop = soilprop
        self.iswwat = iswwat
        self.metmp = metmp
        self.st: list[float] = [0.0] * (NL + 1)  # Temperature of the layers, deg C
        self.srftemp = 0.0  # Temperature of the soil surface, deg C
        self._tma_delta = [0.0] * 5  # HMET mean in REAL minus the modeled mean, after NINT
        self.tma: list[float] = [0.0] * 6  # Temperature of the last five days
        self.atot = 0.0  # Their sum
        self.cumdpt = 0.0  # Depth of the profile, mm
        self.dsmid: list[float] = [0.0] * (NL + 1)  # Depth to the middle of each layer, mm
        self.hday = 200.0  # Day of the year of the hottest day
        self.tdl = 0.0

    def _started(self, divisor: float) -> None:
        """Stop where SOILT divides by a depth of the profile that STEMP never computed.

        STEMP computes it when the first run of a sequence starts and never again. If that run
        used the hourly energy balance (``EVAPO = Z``), which computes the soil temperature
        itself, SPAM did not call STEMP then; a later run of another crop model, which goes
        back to Priestley-Taylor's method, calls it with the depth still zero, and DSSAT-CSM,
        compiled to trap the division by zero, stops on its first day.
        """
        if divisor == 0.0:
            raise FloatingPointError(
                "STEMP: the depth of the soil profile is zero because the soil temperature "
                "never started (a run of a sequence after one with the hourly energy balance, "
                "EVAPO = Z): DSSAT-CSM stops with a floating point exception (division by zero)"
            )

    def continue_from(self, previous: "Stemp") -> None:
        """Carry STEMP's saved state across a change of crop arithmetic.

        STEMP.for skips initialization after the first component in modes Q and F.
        Retain the original profile geometry and rolling totals, including the
        cumulative water term used when the water balance is off.
        """
        self.st = previous.st.copy()
        self.srftemp = previous.srftemp
        self.tma = previous.tma.copy()
        self.atot = previous.atot
        self.cumdpt = previous.cumdpt
        self.dsmid = previous.dsmid.copy()
        self.hday = previous.hday
        self.tdl = previous.tdl

    def seasinit(
        self,
        doy: int,
        srad: float,
        sw: Sequence[float],
        tavg: float,
        tmax: float,
        xlat: float,
        tav: float,
        tamp: float,
        tairhr: Sequence[float] = (),
    ) -> None:
        """Start a season, with the weather of the day that initializes it."""
        s = self.soilprop
        nlayr = s.nlayr
        swi = list(sw)
        dsi = list(s.ds)
        dli = [0.0] * (NL + 1)

        self._tma_delta = [self._hmet_delta(tavg, tairhr)] * 5
        self.hday = 20.0 if xlat < 0.0 else 200.0

        tbd = 0.0
        tll = 0.0
        tsw = 0.0
        self.tdl = 0.0
        self.cumdpt = 0.0
        for layer in range(1, nlayr + 1):
            if layer == 1:
                dli[layer] = dsi[layer]
            else:
                dli[layer] = dsi[layer] - dsi[layer - 1]
            self.dsmid[layer] = self.cumdpt + dli[layer] * 5.0  # mm depth to the midpoint
            self.cumdpt = self.cumdpt + dli[layer] * 10.0  # mm profile depth
            tbd = tbd + s.bd[layer] * dli[layer]
            tll = tll + s.ll[layer] * dli[layer]
            tsw = tsw + swi[layer] * dli[layer]
            self.tdl = self.tdl + s.dul[layer] * dli[layer]

        if self.iswwat == "Y":
            pesw = max(0.0, tsw - tll)  # cm
        else:
            pesw = max(0.0, self.tdl - tll)

        abd = tbd / dsi[nlayr]
        fx = abd / (abd + 686.0 * exp(-5.63 * abd))
        dp = 1000.0 + 2500.0 * fx
        ww = 0.356 - 0.144 * abd
        b = log(500.0 / dp)
        albedo = s.msalb

        for i in range(1, 6):
            self.tma[i] = nint(tavg * 10000.0) / 10000.0
        self.atot = self.tma[1] * 5.0

        for layer in range(1, nlayr + 1):
            self.st[layer] = tavg

        for _ in range(8):
            self._soilt(albedo, b, doy, dp, pesw, srad, tamp, tav, tavg, tmax, ww)

    def rate(
        self,
        doy: int,
        srad: float,
        sw: Sequence[float],
        tavg: float,
        tmax: float,
        tav: float,
        tamp: float,
        tairhr: Sequence[float] = (),
    ) -> None:
        """Compute today's soil temperatures."""
        s = self.soilprop
        nlayr = s.nlayr
        tbd = 0.0
        tll = 0.0
        tsw = 0.0
        for layer in range(1, nlayr + 1):
            tbd = tbd + s.bd[layer] * s.dlayr[layer]
            # Not reset: accumulates from day to day, as in STEMP. It is used only when the
            # water balance is switched off.
            self.tdl = self.tdl + s.dul[layer] * s.dlayr[layer]
            tll = tll + s.ll[layer] * s.dlayr[layer]
            tsw = tsw + sw[layer] * s.dlayr[layer]

        abd = tbd / s.ds[nlayr]
        fx = abd / (abd + 686.0 * exp(-5.63 * abd))
        dp = 1000.0 + 2500.0 * fx  # mm
        ww = 0.356 - 0.144 * abd  # Volume fraction
        b = log(500.0 / dp)
        albedo = s.msalb

        if self.iswwat == "Y":
            pesw = max(0.0, tsw - tll)  # cm
        else:
            pesw = max(0.0, self.tdl - tll)  # cm

        if s.stock_temperature is not None:
            self._tma_delta = [self._hmet_delta(tavg, tairhr), *self._tma_delta[:4]]
        self._soilt(albedo, b, doy, dp, pesw, srad, tamp, tav, tavg, tmax, ww)

    def _hmet_delta(self, tavg: float, tairhr: Sequence[float]) -> float:
        """Difference in Kimball's four-decimal TMA when HMET accumulates REAL hours."""
        if self.metmp != "D" or self.soilprop.stock_temperature is None or len(tairhr) < 2:
            return 0.0
        total = 0.0
        ordinary = 0.0
        for hourly in tairhr[1:]:
            total = single(total + single(hourly))
            ordinary += hourly
        n = len(tairhr) - 1
        # A caller may supply a daily mean without a corresponding hourly series.
        if nint(ordinary / n * 10000.0) != nint(tavg * 10000.0):
            return 0.0
        avg = single(total / n)
        return (nint(single(avg * 10000.0)) - nint(tavg * 10000.0)) / 10000.0

    def _soilt(
        self,
        albedo: float,
        b: float,
        doy: int,
        dp: float,
        pesw: float,
        srad: float,
        tamp: float,
        tav: float,
        tavg: float,
        tmax: float,
        ww: float,
    ) -> None:
        """Update the five-day memory and the temperature of each layer (``SOILT``)."""
        tma = self.tma
        alx = (float(doy) - self.hday) * 0.0174
        self.atot = self.atot - tma[5]

        for k in range(5, 1, -1):
            tma[k] = tma[k - 1]

        if self.metmp == "D":  # Kimball's method
            tma[1] = tavg
        else:  # The old equation of DSSAT
            tma[1] = (1.0 - albedo) * (tavg + (tmax - tavg) * sqrt(srad * 0.03)) + albedo * tma[1]

        # Keeps tiny differences between compilers from showing in the results.
        tma[1] = nint(tma[1] * 10000.0) / 10000.0
        self.atot = self.atot + tma[1]

        # Water content of the profile
        self._started(ww * self.cumdpt)
        wc = max(0.01, pesw) / (ww * self.cumdpt) * 10.0

        fx = exp(b * ((1.0 - wc) / (1.0 + wc)) ** 2)
        dd = fx * dp  # Damping depth, mm

        ta = tav + tamp * cos(alx) / 2.0
        dt = self.atot / 5.0 - ta
        stock_st = self.soilprop.stock_temperature
        if stock_st is not None:
            stock_st.clear()
        dt_delta = sum(self._tma_delta) / 5.0

        for layer in range(1, self.soilprop.nlayr + 1):
            zd = -self.dsmid[layer] / dd
            amplitude = tamp / 2.0 * cos(alx + zd)
            damping = exp(zd)
            temperature = tav + (amplitude + dt) * damping
            self.st[layer] = nint(temperature * 1000.0) / 1000.0
            if stock_st is not None and dt_delta:
                alternate = nint((temperature + dt_delta * damping) * 1000.0) / 1000.0
                if alternate != self.st[layer]:
                    stock_st[layer] = alternate

        self.srftemp = tav + (tamp / 2.0 * cos(alx) + dt)

    def daily_output(self, yrdoy: int, das: int) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``SoilTemp.OUT``."""
        return opstemp_record(yrdoy, das, self.srftemp, self.st, self.soilprop.nlayr)


def opstemp_layers(nlayr: int) -> int:
    """Return the number of layers of ``SoilTemp.OUT`` (``N_LYR``): at least 4, at most 10."""
    return min(10, max(4, nlayr))


def opstemp_record(
    yrdoy: int, das: int, srftemp: float, st: Sequence[float], nlayr: int,
    n_lyr: int | None = None,
) -> dict[str, float]:  # fmt: skip
    """Return the values that ``OPSTEMP`` writes to ``SoilTemp.OUT`` for a day: the temperature
    of the surface and of the first layers (``n_lyr``, which is that of the soil unless given:
    OPSTEMP keeps the one of the last heading that it wrote)."""
    year, doy = yr_doy(yrdoy)
    record = {"YEAR": year, "DOY": doy, "DAS": das, "TS0D": srftemp}
    if n_lyr is None:
        n_lyr = opstemp_layers(nlayr)
    for layer in range(1, n_lyr + 1):
        record[f"TS{layer}D" if layer < 10 or n_lyr < 10 else "TS10"] = st[layer]
    return record
