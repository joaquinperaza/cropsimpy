"""APSIM-NWheat phenology from DSSAT-CSM Plant/NWHEAT/WH_PHENOL.for.

The stage numbers wrap from germination (9) to emergence (1). The degree days
written to PlantGro.OUT are those accumulated in the *current* stage. The
unadjusted SUMDTT used in allocation is a different variable.
"""

from collections.abc import Sequence

from cropsimpy.core import overview
from cropsimpy.core.fortran import as_written
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.genotype import array, scalar


def alin(x: Sequence[float], y: Sequence[float], value: float) -> float:
    """Piecewise linear interpolation, preserving the order of UTILS.for ALIN."""
    if value <= x[0]:
        return y[0]
    if value >= x[-1]:
        return y[-1]
    for i in range(1, len(x)):
        if value <= x[i]:
            product = f(f(value - x[i - 1]) * f(y[i] - y[i - 1]))
            return f(f(product / f(x[i] - x[i - 1])) + y[i - 1])
    raise ValueError("Invalid interpolation argument")


def thermal_time(
    tmax: float, tmin: float, snow: float, tbase: float, topt: float, ttop: float
) -> tuple[float, float]:
    """Return crown temperature and thermal time (WH_PHENOL, lines 725–804)."""
    scale = f(f(0.4) + f(f(0.0018) * f(f(snow - 15.0) ** 2)))
    high = f(2.0 + f(tmax * scale)) if tmax < 0.0 else tmax
    low = f(2.0 + f(tmin * scale)) if tmin < 0.0 else tmin
    mean = f(f(high + low) / 2.0)
    span = f(high - low) or 1.0
    if high < tbase:
        tt = 0.0
    elif high < topt:
        if low < tbase:
            ratio = f(f(high - tbase) / span)
            tt = f(f(f(high - tbase) / 2.0) * ratio)
        else:
            tt = f(mean - tbase)
    elif high < ttop:
        if low < topt:
            ratio = f(f(high - topt) / span)
            tt = f(f(f(f(topt - tbase) / 2.0) * f(1.0 + ratio)) + f(low / 2.0 * f(1.0 - ratio)))
        else:
            tt = f(topt - tbase)
    else:
        ratio = f(f(high - ttop) / span)
        tt = f(f(f(f(topt + ttop) - high) * ratio) + f(topt * f(1.0 - ratio)))
        if low < topt:
            ratio = f(f(topt - low) / span)
            tt = f(f(tt * f(1.0 - ratio)) + f(f(low + topt) / 2.0 * ratio))
    return mean, tt


def level(depth: float, thickness: Sequence[float]) -> int:
    """Zero-based index of the layer at depth, in mm (``nwheats_level``, WH_SW_SUBS.for).

    A tilled soil settles, and its bottom may rise above the roots that had reached it. The
    Fortran function does not set its result for a depth below the profile; as compiled, it
    is the number of layers it counted.
    """
    total, last = 0.0, -1
    for i, width in enumerate(thickness):
        if width > 0.0:
            total, last = f(total + width), i
            if depth <= f(total + f(0.01)):
                break
    return last


class Phenology:
    """One season of WH_PHENOL, starting on the planting day.

    Layer inputs omit the dummy index zero. Stage vectors retain Fortran
    indices. SW and LL are volumetric, DLAYR and SDEPTH in cm.
    """

    def __init__(
        self,
        cultivar: Cultivar,
        ecotype: Ecotype,
        species: Species,
        sdepth: float,
        dlayr: Sequence[float],
        ll: Sequence[float],
        water: bool,
    ):
        # OPTEMPY2K 1850 writes DSSAT48.INP. The F6.0 read in WH_PHENOL
        # therefore sees e.g. 1.25 and 3.78 for NEWTON, not 1.254 and 3.778.
        decimals = {
            "VSEN": 2,
            "PPSEN": 2,
            "P1": 1,
            "P5": 1,
            "PHINT": 1,
            "GRNO": 1,
            "MXFIL": 2,
            "STMMX": 2,
            "SLAP1": 1,
        }
        self.cul = c = {k: f(as_written(cultivar.coefficients[k], d)) for k, d in decimals.items()}
        self.eco = e = {k: f(x) for k, x in ecotype.coefficients.items()}
        self.tsen = e.get("TSEN", 6.0)
        if self.tsen < f(1e-6):
            self.tsen = 6.0
        self.cday = int(e.get("CDAY", 15))
        if self.cday < 0:
            self.cday = 15
        self.vsen = f(f(c["VSEN"] * f(0.0054545)) + f(0.0003))
        self.ppsen = f(c["PPSEN"] * f(0.002))
        sp = species.coefficients
        self.istageno = list(map(f, array(sp, "istageno", 7)))
        self.dc = list(map(f, array(sp, "dc_code", 7)))
        self.xs = list(map(f, array(sp, "xs", 6)))
        self.zs = list(map(f, array(sp, "zs", 6)))
        self.dsgt = f(scalar(sp, "DSGT"))
        self.dget = f(scalar(sp, "DGET"))
        self.swcg = f(scalar(sp, "SWCG"))
        self.use_snow = scalar(sp, "SNOW") == 1
        self.water = water
        self.sdepth = f(sdepth)
        self.dlayr: list[float] = []
        self.ll: list[float] = []
        self.width: list[float] = []
        self.read_soil(dlayr, ll)
        self.l0 = self._seed_layer()
        self.pgdd = [
            0.0,
            c["P1"],
            f(c["PHINT"] * 3),
            f(c["PHINT"] * 2),
            e["DSGFT"],
            c["P5"],
            0.0,
            0.0,
            0.0,
            f(40.0 + f(e["GDDE"] * self.sdepth)),
        ]
        self.sumstgdtt = [0.0] * 10
        self.stgdoy = [9999999] * 21
        self.stgdur = [0] * 10
        self.pstag = [0.0] * 10
        self.istage = 7
        self.yremrg = self.mdate = -99
        self.isdate = self.grf_date = self.mat_date = 0
        self.status = self.ndas = self.idurp = 0
        self.vfac = self.ppfac = self.cumvd = 0.0
        self.dtt = self.cumdtt = self.sumdtt = self.tempcr = 0.0
        self.fstage = self.xstag_nw = self.zstage = self.dc_code = 0.0
        self.xstage = 0.1
        self.vegfrac = self.seedfrac = self.sind = 0.0
        self.rue, self.kvalue = e["RUE1"], e["KVAL1"]

    def read_soil(self, dlayr: Sequence[float], ll: Sequence[float]) -> None:
        """Take the layers as they are today.

        WH_APSIM copies SOILPROP on every call, and SOILDYN changes the thickness and the
        water limits of a layer whose organic matter grows, or that is tilled. The lists
        are updated in place: `Roots` shares them.
        """
        self.dlayr[:] = map(f, dlayr)
        self.ll[:] = map(f, ll)
        self.width[:] = [f(x * 10) for x in self.dlayr]

    def _seed_layer(self) -> int:
        """The layer of the seed, L0 (from 0): WH_PHENOL finds it on the planting day.

        A seed below the profile is in the layer after the last one, where the DO loop ends.
        """
        total = 0.0
        for index, thickness in enumerate(self.dlayr):
            total = f(total + thickness)
            if self.sdepth < total:
                return index
        return len(self.dlayr)

    def _layer_water(self, sw: Sequence[float], index: int) -> tuple[float, float]:
        """SW and LL of a layer (from 0), as WH_PHENOL reads them for the germination.

        A layer that the profile does not have (the one after the seed's, or the seed's own)
        holds no water and has the lower limit of -99 that SOILDYN starts every layer with.
        """
        if index >= len(self.ll):
            return 0.0, f(-99.0)
        return f(sw[index]), self.ll[index]

    def _cold(self, high: float, low: float) -> None:
        """Vernalization and de-vernalization in WH_COLD.for."""
        vreq = self.eco["VREQ"]
        if self.cumvd < vreq and self.istage in (1, 9):
            if low < 15.0 and high > 0.0:
                vd1 = f(f(1.4) - f(f(0.0778) * self.tempcr))
                vd2 = f(0.5 + f(f(f(13.44) / f(f(f(high - low) + 3.0) ** 2)) * self.tempcr))
                self.cumvd = f(self.cumvd + max(0.0, min(vd1, vd2)))
            if high > 30.0 and self.cumvd < 10.0:
                self.cumvd = max(0.0, f(self.cumvd - f(0.5 * f(high - 30.0))))
        self.vfac = 1.0
        if self.istage in (1, 2):
            self.vfac = max(0.0, f(1.0 - f(self.vsen * f(vreq - self.cumvd))))

    def _flags(self) -> None:
        """StageFlags, including the boundary between germination and emergence."""
        s = self.istage
        gdd, target = self.sumstgdtt, self.pgdd
        self.pstag[s] = max(f(gdd[s] / target[s]), 0.0) if target[s] > 0 else 0.0
        if self.pstag[s] >= 1.0:
            previous, s = s, 1 if s == 9 else s + 1
            gdd[s] = f(gdd[previous] - target[previous])
            gdd[previous] = target[previous]
        self.istage = s
        self.stgdur[s] += 1
        # StageFlags keeps FSTAGE from one day to the next, and only a stage with a duration gives
        # it a value here. An ecotype with DSGFT = 0 starts stage 4 with the value of the day
        # before, 3 and a fraction, that is, at its end.
        frac = f(gdd[s] / target[s]) if target[s] > 0 else self.fstage
        frac = max(0.0, min(1.0, frac))
        self.xstag_nw = {6: 0.0, 7: 8.0, 8: 9.0}.get(s, f(s + frac))
        self.zstage = alin(self.xs, self.zs, self.xstag_nw) if 1 <= self.xstag_nw <= 6 else 0.0
        if s == 9:
            self.fstage = frac if target[s] > 0 else 0.0
            self.dc_code = f(self.fstage * self.dc[0])
        elif s <= 6:
            self.fstage = f(s + frac) if s < 6 and target[s] > f(0.001) else float(s)
            self.dc_code = alin(self.istageno, self.dc, self.fstage)
        else:
            self.fstage = self.dc_code = 0.0

    def _germinates(self, sw: Sequence[float]) -> bool:
        """WH_temp.for nwheats_germn, which tests extractable water per mm."""
        if not self.stgdur[8]:
            return False
        # WH_temp passes SDEPTH unscaled alongside DLAYR*10.
        i = level(self.sdepth, self.width)
        here = f(f(f(sw[i]) - self.ll[i]) / self.width[i])
        below = f(f(f(sw[i + 1]) - self.ll[i + 1]) / self.width[i + 1])
        weighted = f(f(here * f(0.65)) + f(below * f(1.0 - f(0.65))))
        return here > 0.0 or weighted >= f(0.02)

    def step(
        self,
        yrdoy: int,
        tmax: float,
        tmin: float,
        twilen: float,
        sw: Sequence[float],
        *,
        snow: float = 0.0,
    ) -> None:
        """Integrate one day, using the day's water content and snow cover."""
        if self.mdate > 0:
            raise ValueError("NWheat season has ended")
        high, low = f(tmax), f(tmin)
        e = self.eco
        self.tempcr, tt = thermal_time(
            high, low, f(snow) if self.use_snow else 0.0, e["TBASE"], e["TOPT"], e["TTOP"]
        )
        self.dtt = tt
        self.sumdtt = f(self.sumdtt + tt)
        self.cumdtt = f(self.cumdtt + tt)
        s, gdd, target = self.istage, self.sumstgdtt, self.pgdd
        if s != 1:
            self.ppfac = 1.0
        if s == 7:
            gdd[s] = f(gdd[s] + tt)
            self._flags()
            self.istage, self.stgdoy[8], self.sumdtt = 8, yrdoy, 0.0
            self.l0 = self._seed_layer()
            return
        if s == 8:
            if self._germinates(sw):
                self.istage = s = 9
                self._cold(high, low)
            gdd[s] = f(gdd[s] + tt)
            self._flags()
            here, limit = self._layer_water(sw, self.l0)
            if self.water and here <= limit:
                below, limit_below = self._layer_water(sw, self.l0 + 1)
                swsd = f(f(f(here - limit) * f(0.65)) + f(f(below - limit_below) * f(0.35)))
                self.ndas += 1
                if self.ndas >= self.dsgt:
                    self.istage, self.mdate, self.status = 6, yrdoy, 12
                    # FORMAT 3500 of WH_PHENOL, which names its own number of days
                    message = "Crop failure because of lack of germination within 15 days of sowing"
                    warning("MZPHEN", [message])
                    overview.write(message)
                    return
                if swsd < self.swcg:
                    return
            if self.istage == 9:
                self.stgdoy[9] = yrdoy
            self.cumdtt = self.sumdtt = 0.0
            return
        if s == 6:
            gdd[s] = f(gdd[s] + tt)
            self._flags()
            self.stgdoy[6] = self.mdate = yrdoy
            self.istage, self.cumdtt = 7, 0.0
            return
        self.ndas += 1
        if s == 9:
            gdd[s] = f(gdd[s] + tt)
            if gdd[s] >= target[s]:
                self.istage = 1
                gdd[1] = f(f(gdd[s] - target[s]) * min(self.vfac, self.ppfac))
            self._cold(high, low)
            self._flags()
            if gdd[s] < target[s]:
                return
            if target[s] > self.dget:
                self.istage, self.mdate, self.status = 6, yrdoy, 12
                message = " " * 10 + "Seed ran out of metabolite due to deep planting"
                warning("WHPHEN", [message])
                overview.write(message)
                return
            self.stgdoy[1] = self.yremrg = yrdoy
            self.sumdtt = f(self.sumdtt - target[9])
            return
        if s == 1:
            self.ppfac = max(0.0, min(1.0, f(1.0 - f(self.ppsen * f(f(20.0 - f(twilen)) ** 2)))))
            self._cold(high, low)
            self.vfac = min(self.vfac, 1.0)
            tt = f(tt * min(self.vfac, self.ppfac))
            self.xstage = f(self.sumdtt / target[1])
        elif s == 2:
            self.xstage = f(1.0 + f(0.5 * self.sind))
        elif s == 3:
            self.xstage = f(1.5 + f(f(3.0 * self.sumdtt) / target[3]))
        elif s == 4:
            self.idurp += 1
            self.xstage = f(4.5 + f(f(5.5 * self.sumdtt) / f(target[5] * f(0.95))))
            self.seedfrac = f(self.sumdtt / target[5])
        else:
            self.rue, self.kvalue = e["RUE2"], e["KVAL2"]
            self.xstage = f(4.5 + f(f(5.5 * self.sumdtt) / target[5]))
        gdd[s] = f(gdd[s] + tt)
        if gdd[s] >= target[s]:
            self.istage += 1
            gdd[s + 1] = f(gdd[s] - target[s])
            gdd[s] = target[s]
        self._flags()
        if gdd[s] < target[s]:
            return
        self.stgdoy[self.istage] = yrdoy
        if s == 1:
            self.sumdtt = self.sind = 0.0
        elif s == 2:
            self.vegfrac = max(
                self.vegfrac, f(self.sumdtt / f(f(self.sumdtt + target[3]) + target[4]))
            )
            self.sumdtt = 0.0
        elif s == 3:
            self.isdate = yrdoy
            self.sumdtt = f(self.sumdtt - target[3])
            self.idurp = 0
        elif s == 4:
            self.grf_date = yrdoy
        elif s == 5:
            self.mat_date = yrdoy
