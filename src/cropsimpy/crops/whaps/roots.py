"""Root extension, distribution and water extraction of APSIM-NWheat.

Fortran sources: Plant/NWHEAT/WH_ROOTS.for, WH_SW_SUBS.for and the calls in
WH_GROSUB.for. The model keeps root depth in mm and root length in mm/mm³.
All vectors here start with the top layer at index zero.
"""

from collections.abc import Sequence

from cropsimpy.core.fortran import single as f
from cropsimpy.core.precision import exp, log
from cropsimpy.crops.utils import tabex_real
from cropsimpy.crops.whaps.phenology import Phenology, level
from cropsimpy.soil.soildyn import SoilProp


def total(values) -> float:
    """WH_SW_SUBS sum_real_array adds sequentially in REAL."""
    out = 0.0
    for value in values:
        out = f(out + value)
    return out


def unit(value: float) -> float:
    return max(0.0, min(value, 1.0))


def svp(temp: float) -> float:
    """Saturation vapour pressure in kPa (nwheats_cwdmd)."""
    pressure = exp(f(f(f(17.269) * temp) / f(f(237.3) + temp)))
    return f(f(f(6.1078) * pressure) * f(0.1))


class Roots:
    """Soil constraints and the current NWheat root system."""

    def __init__(self, phen: Phenology, soil: SoilProp):
        self.phen = phen
        self.width = phen.width
        self.ll = phen.ll
        self.dul: list[float] = []
        self.sat: list[float] = []
        self.wr: list[float] = []
        self.fac: list[float] = []
        self.read_soil(soil)
        self.depth = f(phen.sdepth * 10.0)
        self.rlv = [0.0] * len(self.width)
        self.uptake = [0.0] * len(self.width)
        self.adf = [1.0] * len(self.width)
        self.submerged = [0] * 20  # NL, the layers of DSSAT-CSM: those of the next soil may be more
        self.photo = self.expansion = self.tiller = 1.0
        self.water_table = self.demand = self.vpd = 0.0

    def read_soil(self, soil: SoilProp) -> None:
        """Take the layers as they are today, after `Phenology.read_soil`.

        WH_GROSUB copies SOILPROP on every call and nwheats_fac reads its bulk density, so
        that the layers follow what SOILDYN does to them during the season.
        """
        self.dul[:] = map(f, soil.layers("dul"))
        self.sat[:] = map(f, soil.layers("sat"))
        self.wr[:] = map(f, soil.layers("wr"))
        self.fac[:] = [f(100.0 / f(f(bd) * w)) for bd, w in zip(soil.layers("bd"), self.width)]
        self.bottom = total(self.width[: sum(x > 0 for x in self.wr)])

    def _fraction(self, i: int) -> float:
        """Portion rooted in the deepest layer."""
        part = f(self.width[i] - f(total(self.width[: i + 1]) - self.depth))
        return f(min(max(part, 0.0), self.width[i]) / self.width[i])

    def _available(self, i: int, sw: Sequence[float]) -> float:
        """nwheats_swafc, also used by root length growth."""
        if self.ll[i] >= self.dul[i]:
            return -1e6
        critical = f(0.25 * f(self.dul[i] - self.ll[i]))
        return unit(f(f(sw[i] - self.ll[i]) / critical)) if critical else 1.0

    def _swf(self, i: int, sw: Sequence[float]) -> float:
        """nwheats_rtdp_swf uses the current layer in *both* terms."""
        if sw[i] <= self.ll[i]:
            return 0.0
        capacity = f(self.dul[i] - self.ll[i])
        fraction = f(f(sw[i] - self.ll[i]) / capacity) if capacity > 0 else 0.0
        if i + 1 < len(self.width):
            weight = self._fraction(i)
            fraction = f(f(weight * fraction) + f(f(1.0 - weight) * fraction))
        return unit(f(fraction / 0.25))

    def aeration(self, sw, sp):
        """nwheats_set_adf and the depth returned by nwheats_ad_rtloss.

        WH_ROOTS keeps PLTPOP and RLV local to ad_rtloss. Its plant and N
        arrays are local to set_adf, so the caller only sees the new depth
        and the layer factors used by nwheats_rtlv.
        """
        table = [0.0, *sp["p_adf"]]
        grid = [0.0, *sp["p_fdsw"]]
        for i, water in enumerate(sw):
            interval = f(self.sat[i] - self.dul[i])
            excess = unit(f(f(water - self.dul[i]) / interval)) if interval > 0.0 else 0.0
            self.adf[i] = tabex_real(table, grid, excess, 3)
        limit = f(self.water_table + self.phen.eco["P3AF"])
        n = level(self.depth, self.width) + 1
        bottom = 0.0
        for i in range(n):
            bottom = f(bottom + self.width[i])
            self.submerged[i] = self.submerged[i] + 1 if limit < bottom else 0
        if 0.0 < limit < self.depth and max(self.submerged[:n]) >= self.phen.eco["P4AF"]:
            kill = level(limit, self.width)
            for i in range(kill, n):
                if i != kill or kill == n - 1 or limit <= total(self.width[:i]):
                    self.submerged[i] = 0
            self.depth = limit

    def extend(self, sw: Sequence[float]) -> None:
        """nwheats_rtdp. Called in RATE before emergence and INTEGR thereafter."""
        p, e = self.phen, self.phen.eco
        if p.istage == 9:
            increase = p.dtt
        elif 1 <= p.istage <= 5:
            i = level(self.depth, self.width)
            stress = f(2.0 * self.photo) if e["RTDP2"] == 0 else 1.0
            water = self._available(i, sw) if e["RTDP1"] == 0 else self._swf(i, sw)
            ratio = min(stress, water, self.wr[i])
            increase = f(f(f(2.2) * ratio) * p.dtt)
        elif p.istage == 6:
            # RTRATE(mature) is zero: the roots only follow the bottom of the profile, which
            # WH_GROSUB still bounds them with on the day of maturity.
            increase = 0.0
        elif p.istage == 8:
            # RTRATE(sowing) is zero too, and WH_GROSUB bounds the depth as on any other day:
            # the roots of a seed sown below the root zone are at its bottom from the day
            # after sowing. nwheats_rtdp sets the depth again on the first day of the stage.
            if p.stgdur[8] == 1:
                self.depth = f(p.sdepth * 10.0)
            increase = 0.0
        else:
            return
        new_depth = min(f(self.depth + increase), f(self.water_table + e["P3AF"]))
        delta = max(0.0, f(new_depth - self.depth))
        self.depth = f(self.depth + min(delta, f(self.bottom - self.depth)))

    def grow(self, sw, no3, nh4, pop: float, growth: float) -> None:
        """nwheats_rtlv uses yesterday's root growth, except on emergence."""
        p = self.phen
        n = level(self.depth, self.width) + 1
        if not self.depth:
            raise ValueError("NWheat root depth is zero at emergence")
        emergence = p.istage == 1 and p.stgdur[1] == 1
        length = f(f(105000.0 * (f(0.06) if emergence else growth)) * f(pop / 1e6))
        weights = [0.0] * n
        bottom = 0.0
        for i in range(n):
            width = self.width[i]
            bottom = f(bottom + width)
            if emergence:
                weights[i] = f(self.wr[i] * f(width / self.depth))
                continue
            if self.adf[i] < p.eco["P2AF"] and bottom > p.eco["P3AF"]:
                break
            nitrogen = f(f(no3[i] * self.fac[i]) + f(nh4[i] * self.fac[i]))
            rnfac = max(f(0.1), unit(f(1.0 - f(f(1.17) * exp(f(f(-0.15) * nitrogen))))))
            factor = min(self._available(i, sw), rnfac)
            weights[i] = f(f(f(self.wr[i] * factor) * width) / self.depth)
        part = f(self.width[n - 1] - f(total(self.width[:n]) - self.depth))
        part = min(max(0.0, part), self.width[n - 1])
        weights[-1] = f(f(weights[-1] * part) / self.width[n - 1])
        scale = total(weights)
        if not scale:
            weights[0], scale = f(1.014), 1.0
        bottom = 0.0
        for i in range(n):
            bottom = f(bottom + self.width[i])
            added = f(f(f(weights[i] / scale) * length) / self.width[i])
            if bottom > 1150.0:
                maximum = max(self.rlv[i], f(f(0.00377) - f(f(0.0000015) * bottom)))
                added = min(added, f(maximum - self.rlv[i]))
            self.rlv[i] = f(self.rlv[i] + added)

    def water_stress(self, sw: Sequence[float]) -> None:
        """set_swdef_new for the 'calc' uptake source used by WH_GROSUB."""
        if not self.phen.water or self.phen.istage == 9:
            self.photo = self.expansion = self.tiller = 1.0
            return
        if not 1 <= self.phen.istage <= 5:
            return
        last = level(self.depth, self.width)
        water, capacity = 0.0, 0.0
        for i in range(last + 1):
            part = self._fraction(i) if i == last else 1.0
            water = f(water + max(0.0, f(f(sw[i] - self.ll[i]) * part)))
            capacity = f(capacity + f(f(self.dul[i] - self.ll[i]) * part))
        available = f(water / capacity) if capacity > 0 else 0.0
        self.photo = unit(f(available / 0.25))
        self.expansion = unit(f(f(available / f(0.3)) - 0.5))
        # Lines 222–223 apply MAX(depth,0,400) then MIN(result,0,400).
        # The tillering depth is thus zero, and so is top_fesw.
        self.tiller = 0.0

    def extract(self, sw, tmax, tmin, te, carbon, topsfr, pop, lai, phyllochrons) -> None:
        """nwheats_cwdmd, nwheats_cwpot and nwheats_watup_new."""
        self.vpd = f(0.75 * f(svp(tmax) - svp(tmin)))
        efficiency = f(f(te / self.vpd) / f(0.001)) if self.vpd > 0.0 else 0.0
        self.demand = f(f(f(carbon * topsfr) * pop) / efficiency) if efficiency > 0.0 else 0.0
        potential = [0.0] * len(sw)
        for i in range(sum(x > 0 for x in self.rlv)):
            if sw[i] <= self.ll[i]:
                continue
            if self.rlv[i] <= 0.0:
                # The layers with roots are counted, not looked for: a layer among the first
                # of them can have no root density, or a negative one.
                raise FloatingPointError(
                    f"NWheat, nwheats_cwpot: the root length density of layer {i + 1} is "
                    f"{self.rlv[i]:g} mm/mm3, and DSSAT-CSM stops with a floating point "
                    "exception (the logarithm of a number that is not positive)"
                )
            available = f(sw[i] - self.ll[i])
            density = f(self.rlv[i] * 100.0)
            water = f(available / self.width[i])
            rate = f(f(f(0.00267) * exp(f(62.0 * water))) / f(f(6.68) - log(density)))
            rate = f(f(f(min(f(0.03), rate) * self.width[i]) * f(0.1)) * density)
            rate = f(rate * f(f(0.18) + f(f(0.00272) * f(f(density - 18.0) ** 2))))
            if phyllochrons < 4.0 and lai < 1.0:
                rate = f(rate * f(3.0 - f(2.0 * lai)))
            potential[i] = min(available, max(0.0, f(rate / f(0.1))))
        self.uptake = [0.0] * len(sw)
        n = self.uptake_layers = sum(x > 0.0 for x in potential)
        amount = total(potential[:n])
        if amount <= 0.0 or self.demand <= 0.0:
            return
        for i in range(n):
            requested = f(self.demand * f(potential[i] / amount))
            available = max(0.0, f(f(sw[i] - self.ll[i]) * self.width[i]))
            self.uptake[i] = min(max(0.0, requested), available)
