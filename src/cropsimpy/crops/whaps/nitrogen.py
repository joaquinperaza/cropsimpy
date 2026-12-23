"""APSIM-NWheat nitrogen economy (WH_NFACTO, WH_NUPTAK and WH_temp).

Plant pools are grams per plant. Soil pools and layer fluxes are kg/ha. Part
order follows WH_module, shifting the indices by one for Python.
"""

from math import sqrt

from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.core.precision import exp, powf
from cropsimpy.crops.whaps.roots import Roots, total, unit

ROOT, LEAF, SHEATH, STEM, GRAIN, SEED = range(6)


def trapped(value: float, what: str) -> float:
    """Return the result of an operation, or stop if it overflowed the single precision.

    DSSAT-CSM is compiled to stop on a floating-point exception: the operation whose result
    does not fit in a REAL ends the run (SIGFPE). The nitrogen of an organ can grow that far
    under pests. WH_GROSUB takes it in the proportion of the mass that the pests take in a
    day to the mass of the organ, and that proportion has no bound: with more damage than
    mass the nitrogen changes sign and grows, day after day, in an organ that has no mass
    left but the growth of the day.
    """
    if value - value != 0.0:  # an infinity, or what follows from one
        raise FloatingPointError(
            f"NWheat: {what} does not fit in single precision. DSSAT-CSM stops here with a "
            "floating-point exception (the pests take more of the organ than there is)"
        )
    return value


class Nitrogen:
    """Living N, critical and minimum concentrations, demand and uptake."""

    def __init__(self, roots: Roots, enabled: bool):
        self.roots = roots
        self.enabled = enabled
        self.pool = [0.0] * 6
        self.critical = [0.0] * 6
        self.minimum = [0.0] * 6
        self.factor = [1.0] * 4
        self.uptake = 0.0
        self.uno3 = [0.0] * len(roots.width)
        self.unh4 = [0.0] * len(roots.width)

    def concentrations(self) -> None:
        """nwheats_set_nconc; WH_GROSUB applies the same scaling as WH_PHENOL."""
        p = self.roots.phen
        stage, z = p.xstag_nw, p.zstage
        cc, mn = self.critical, self.minimum
        if stage <= 0:
            cc[:] = mn[:] = [0.0] * 6
            return
        root = f(sqrt(z))
        cc[ROOT] = f(f(f(2.10) - f(f(0.14) * root)) / 100.0)
        mn[ROOT] = f(0.75 * cc[ROOT]) if p.istage == 5 else f(f(0.45) / 100.0)
        if p.vsen >= f(0.03):
            a, b, c, d = -5.01124, 6.35067, 14.9578, 0.223819
        else:
            a, b, c, d = 7.45318, 1.79078, 0.60928, 0.0933967
        shoot = f(f(f(f(a) - f(f(b) * z)) + f(f(c) * root)) + f(f(d) * f(z * z)))
        if z > 6.0:
            shoot = f(shoot - f(f(z - 6.0) * f(0.14)))
        cc[LEAF] = cc[SHEATH] = cc[STEM] = f(shoot / 100.0)
        mn[LEAF] = mn[SHEATH] = mn[STEM] = max(
            f(0.0025), f(f(f(2.97) - f(f(0.455) * stage)) / 100.0)
        )

    def initialize(self, weight) -> None:
        """nwheats_plnin on emergence and at the onset of grain filling."""
        p, pool = self.roots.phen, self.pool
        if p.stgdur[p.istage] != 1:
            return
        if p.istage == 1:
            for j in (ROOT, STEM, LEAF):
                pool[j] = f(f(0.045) * weight[j])
            pool[SHEATH], pool[GRAIN] = pool[LEAF], 0.0
        elif p.istage == 5:
            available = [max(f(pool[j] - f(self.minimum[j] * weight[j])), 0.0) for j in range(4)]
            residual = p.eco["MNRTN"]
            available[ROOT] = (
                max(0.0, f(pool[ROOT] - f(f(residual / 1000) * weight[ROOT])))
                if residual > 0
                else 0.0
            )
            limit = total(available[j] for j in (LEAF, SHEATH, STEM, ROOT))
            pool[GRAIN] = min(f(p.eco["INGNC"] * weight[GRAIN]), limit)
            remaining = pool[GRAIN]
            for j in (STEM, SHEATH, LEAF):
                pool[j] = f(pool[j] - min(available[j], max(remaining, 0.0)))
                remaining = f(remaining - available[j])
            pool[ROOT] = f(pool[ROOT] - max(0.0, remaining))

    def stress(self, weight) -> None:
        """nwheats_set_nfact computes the four effects of nitrogen stress."""
        p = self.roots.phen
        if not self.enabled or p.istage == 9:
            self.factor = [1.0] * 4
            return
        if not 1 <= p.istage < 6:
            return
        if not weight[STEM]:
            raise ValueError("NWheat plant top wt is zero")
        shoot = (LEAF, STEM, SHEATH)
        top = total(weight[j] for j in shoot)
        actual = f(total(self.pool[j] for j in shoot) / top)
        critical = f(total(f(self.critical[j] * weight[j]) for j in shoot) / top)
        minimum = f(total(f(self.minimum[j] * weight[j]) for j in shoot) / top)
        ratio = unit(f(f(actual - minimum) / f(critical - minimum))) if p.xstag_nw > f(1.1) else 1.0
        self.factor = [unit(f(1.5 * ratio)), ratio, f(ratio * ratio), f(ratio * ratio)]

    def available(self, weight, green) -> list[float]:
        """GrN_Ptl: N that may be remobilized to grain today."""
        lo, hi = f(0.15), f(0.35)
        opt = f(lo + f(f(hi - lo) * self.factor[1]))
        if green <= 0.0:
            return [0.0] * 4
        return [
            f(opt * max(0.0, f(self.pool[j] - f(self.minimum[j] * weight[j])))) for j in range(4)
        ]

    def grain_demand(self, gpp, high, low) -> float:
        """nwheats_gndmd, expressed in g N per plant."""
        p = self.roots.phen
        if p.istage != 5:
            return 0.0
        mean = f(f(high + low) / 2.0)
        if mean > 10.0:
            rate = f(f(4.829666) - f(f(3.2488) * p.dtt))
            rate = f(f(rate + f(f(0.2503) * f(high - low))) + f(f(4.3067) * mean))
        else:
            rate = f(f(0.49) * mean)
        return f(f(max(rate, 0.0) * gpp) * f(1e-6))

    def remobilize(self, demand, carbon, available) -> None:
        """nwheats_grnit, including the round-off check on each remobilized pool."""
        p = self.roots.phen
        ratio = f(demand / carbon) if carbon > 0.0 else 0.0
        demand = f(min(ratio, p.eco["MXNCR"]) * carbon)
        if demand <= 0.0:
            return
        all_n = total(available)
        above = f(all_n - available[ROOT])
        uptake = min(demand, all_n)
        if uptake >= above:
            moved = available.copy()
            moved[ROOT] = f(uptake - above)
        else:
            moved = [0.0] + [f(f(uptake * available[j]) / above) for j in (LEAF, SHEATH, STEM)]
        for j in range(4):
            if moved[j] < 0.0:
                raise ValueError("NWheat pnout bound check <0 error")
            if moved[j] > available[j]:
                warning("NWGRNI", ["pnout bound check >navl error"])
                moved[j] = available[j]
            self.pool[j] = f(self.pool[j] - moved[j])
        self.pool[GRAIN] = f(self.pool[GRAIN] + total(moved))

    def absorb(self, weight, growth, potential, carbon, pop, sw, no3, nh4) -> None:
        """nwheats_ndmd, nwheats_nsupply and nwheats_nuptk."""
        roots = self.roots
        p, e = roots.phen, roots.phen.eco
        demand = [0.0] * 6
        for j in range(6):
            if weight[j] <= 0.0:
                continue
            increase = min(potential, max(0.0, f(potential * f(growth[j] / carbon))))
            if p.xstag_nw <= f(1.2) and j in (LEAF, SHEATH, STEM):
                increase = 0.0
            deficit = f(f(weight[j] * self.critical[j]) - self.pool[j])
            demand[j] = max(0.0, f(deficit + f(increase * self.critical[j])))
        required = total(demand)
        capped = min(required, f(e["MXNUP"] / pop)) if pop > 0 else 0.0
        self.uno3 = [0.0] * len(sw)
        self.unh4 = [0.0] * len(sw)
        n = sum(x > 0 for x in roots.rlv)
        for i in range(n):
            low, mid, high = roots.ll[i], roots.dul[i], roots.sat[i]
            if sw[i] <= mid:
                fraction = f(f(sw[i] - low) / f(mid - low))
            else:
                fraction = f(f(high - sw[i]) / f(high - mid))
            moisture = powf(unit(fraction), e["WFNU"])
            length = f(f(f(roots.rlv[i] * roots.width[i]) / f(1e-6)) / f(1e-4))
            for pool, ion, flux in ((no3, "NO3", self.uno3), (nh4, "NH4", self.unh4)):
                concentration = f(f(pool[i] * roots.fac[i]) - e["MN" + ion])
                response = unit(f(1.0 - exp(f(-f(e["EX" + ion] / 100.0) * concentration))))
                amount = f(f(f(length * response) * moisture) * f(e["PNUPR"] / 1e6))
                flux[i] = min(f(amount * f(0.001)), pool[i])
        supply = f(total(self.uno3[:n]) + total(self.unh4[:n]))
        scale = (
            unit(f(capped / f(f(f(supply / 10000) / f(0.001)) / pop)))
            if supply > 0 and pop > 0
            else 0.0
        )
        uptake = 0.0
        for i in range(n):
            self.uno3[i] = f(self.uno3[i] * scale)
            self.unh4[i] = f(self.unh4[i] * scale)
            uptake = f(f(uptake + self.uno3[i]) + self.unh4[i])
        # WH_GROSUB counts only the layers left in NRLAYR by nwheats_watup_new
        # here. The organ fluxes above use the length of the living root system.
        count = roots.uptake_layers
        self.uptake = f(f(self.uptake + total(self.uno3[:count])) + total(self.unh4[:count]))
        for j in range(6):
            share = f(demand[j] / required) if required >= f(1e-6) else 0.0
            added = f(f(f(f(uptake * share) / 10000.0) / f(0.001)) / pop) if pop > 0.0 else 0.0
            self.pool[j] = f(self.pool[j] + added)
