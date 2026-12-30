"""STEMP and ROOTWU with scalar Fortran REAL arithmetic."""

from collections.abc import Sequence
from math import sqrt

from cropsimpy.core.fortran import NL, nint
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real as expf
from cropsimpy.spam import rootwu, stemp
from cropsimpy.spam._optics import logf
from cropsimpy.weather._real import cosf

_SWCON1 = f(1.32e-3)
_SWCON3 = f(7.01)
_MAX_DENSITY = expf(_SWCON3)


class RootWu(rootwu.RootWu):
    """SPAM/ROOTWU.for with explicit REAL accumulators."""

    def rate(
        self,
        dlayr: Sequence[float],
        ll: Sequence[float],
        nlayr: int,
        pormin: float,
        rlv: Sequence[float],
        rwumx: float,
        sat: Sequence[float],
        sw: Sequence[float],
    ) -> tuple[list[float], float]:
        """Potential water uptake per layer and for the profile (cm/day)."""
        rwu = [0.0] * (NL + 1)
        trwup = 0.0
        pormin, rwumx = f(pormin), f(rwumx)
        for i in range(1, nlayr + 1):
            lower, water, density = f(ll[i]), f(sw[i]), f(rlv[i])
            if density <= f(0.00001) or water <= lower:
                continue
            swcon2 = 45.0 if lower > f(0.30) else f(120.0 - f(250.0 * lower))
            denominator = f(_SWCON3 - logf(_SWCON3 if density > _MAX_DENSITY else density))
            exponent = min(f(swcon2 * f(water - lower)), 40.0)
            rate = f(f(_SWCON1 * expf(exponent)) / denominator)
            air = f(f(sat[i]) - water)
            if air >= pormin or pormin < f(1.0e-6):
                self.tss[i] = 0.0
            else:
                self.tss[i] += 1.0
            swexf = min(1.0, max(0.0, f(air / pormin))) if self.tss[i] > 2.0 else 1.0
            rate = min(rate, f(rwumx * swexf), rwumx)
            rwu[i] = f(f(rate * f(dlayr[i])) * density)
            trwup = f(trwup + rwu[i])
        return rwu, trwup


class Stemp(stemp.Stemp):
    """SPAM/STEMP.for and SOILT with explicit REAL accumulators."""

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
        """Initialize the damping depth and five-day temperature series."""
        self.hday = 20.0 if xlat < 0.0 else 200.0
        self.tdl = self.cumdpt = 0.0
        coefficients = self._profile(sw, True)
        self.tma = [0.0] + [f(nint(f(f(tavg) * 10000.0)) / 10000.0)] * 5
        self.atot = f(5.0 * self.tma[1])
        for _ in range(8):
            self._day(doy, srad, tavg, tmax, tav, tamp, *coefficients)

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
        """Use today's water content, albedo and the running soil temperature."""
        self._day(doy, srad, tavg, tmax, tav, tamp, *self._profile(sw, False))

    def _profile(self, sw: Sequence[float], initial: bool) -> tuple[float, float, float, float]:
        s = self.soilprop
        tbd = tll = tsw = 0.0
        for i in range(1, s.nlayr + 1):
            if initial:
                thickness = f(s.ds[i]) if i == 1 else f(f(s.ds[i]) - f(s.ds[i - 1]))
                self.dsmid[i] = f(self.cumdpt + f(thickness * 5.0))
                self.cumdpt = f(self.cumdpt + f(thickness * 10.0))
            else:
                thickness = f(s.dlayr[i])
            tbd = f(tbd + f(f(s.bd[i]) * thickness))
            tll = f(tll + f(f(s.ll[i]) * thickness))
            tsw = f(tsw + f(f(sw[i]) * thickness))
            # STEMP only clears TDL at SEASINIT. It matters when ISWWAT is off.
            self.tdl = f(self.tdl + f(f(s.dul[i]) * thickness))
        pesw = max(0.0, f((tsw if self.iswwat == "Y" else self.tdl) - tll))
        abd = f(tbd / f(s.ds[s.nlayr]))
        fx = f(abd / f(abd + f(686.0 * expf(f(f(-5.63) * abd)))))
        dp = f(1000.0 + f(2500.0 * fx))
        ww = f(f(0.356) - f(f(0.144) * abd))
        return logf(f(500.0 / dp)), dp, pesw, ww

    def _day(
        self,
        doy: int,
        srad: float,
        tavg: float,
        tmax: float,
        tav: float,
        tamp: float,
        b: float,
        dp: float,
        pesw: float,
        ww: float,
    ) -> None:
        """SOILT, with the explicit four- and three-place NINT calls of DSSAT."""
        tma = self.tma
        tavg, tav, tamp = f(tavg), f(tav), f(tamp)
        alx = f((doy - self.hday) * f(0.0174))
        self.atot = f(self.atot - tma[5])
        tma[2:6] = tma[1:5]
        if self.metmp == "D":
            tma[1] = tavg
        else:
            albedo = f(self.soilprop.msalb)
            change = f(f(f(tmax) - tavg) * f(sqrt(f(f(srad) * f(0.03)))))
            tma[1] = f(f(f(1.0 - albedo) * f(tavg + change)) + f(albedo * tma[1]))
        tma[1] = f(nint(f(tma[1] * 10000.0)) / 10000.0)
        self.atot = f(self.atot + tma[1])
        self._started(f(ww * self.cumdpt))
        wc = f(f(max(f(0.01), pesw) / f(ww * self.cumdpt)) * 10.0)
        ratio = f(f(1.0 - wc) / f(1.0 + wc))
        dd = f(expf(f(b * f(ratio * ratio))) * dp)
        seasonal = f(f(tamp * cosf(alx)) / 2.0)
        ta = f(tav + seasonal)
        dt = f(f(self.atot / 5.0) - ta)
        if self.soilprop.stock_temperature is not None:
            self.soilprop.stock_temperature.clear()
        for i in range(1, self.soilprop.nlayr + 1):
            zd = f(-self.dsmid[i] / dd)
            amplitude = f(f(tamp / 2.0) * cosf(f(alx + zd)))
            layer = f(tav + f(f(amplitude + dt) * expf(zd)))
            self.st[i] = f(nint(f(layer * 1000.0)) / 1000.0)
        self.srftemp = f(tav + f(seasonal + dt))
