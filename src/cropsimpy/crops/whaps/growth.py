"""APSIM-NWheat growth, partitioning, tillers and senescence (WH_GROSUB.for).

Weights are in g/plant, green area in mm²/plant, density in plants/m².
WH_APSIM calls RATE only during sowing and germination. In particular the
CO2 response used after emergence is the one from the last such RATE.
"""

from cropsimpy.core.fortran import list_fmt
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.core.precision import exp, power, powf
from cropsimpy.crops.whaps.nitrogen import (
    GRAIN,
    LEAF,
    ROOT,
    SEED,
    SHEATH,
    STEM,
    Nitrogen,
    trapped,
)
from cropsimpy.crops.whaps.phenology import Phenology, alin
from cropsimpy.crops.whaps.roots import Roots, total, unit
from cropsimpy.io.genotype import scalar
from cropsimpy.soil.snow import snowfall


class Growth:
    """The physiological state of one growing season."""

    def __init__(self, phen: Phenology, soil, species, pop, nitrogen):
        self.p = phen
        self.roots = Roots(phen, soil)
        self.nitrogen = Nitrogen(self.roots, nitrogen)
        self.pop = f(pop)
        self.sp = {k: list(map(f, v)) for k, v in species.coefficients.items()}
        self.rootfr = [0.0, *self.sp["rootfr"]]
        self.weight = [0.0] * 6
        self.growth = [0.0] * 6
        self.plsc = [0.0] * 21
        self.sen_la = self.pl_la = self.lai = self.xhlai = self.stage_gpla = 0.0
        self.tiln = self.tilsw = self.sla = self.cumph = self.topsfr = 0.0
        self.gpp = self.gad2 = self.gpp_stem = self.stem_min = 0.0
        self.anth_date = 0
        self.gtmaxfac = self.gtminfac = self.rue_factor = 1.0
        self.te = f(0.006)
        self.slft = self.carbon = self.potential = self.wtncan = 0.0
        self.hardening = self.vpdf = self.canopy = 0.0
        self.nitrogen_by_part = [0.0] * 6
        self.grain_ratio = 0.0
        self.ozone = False
        self.frost_snow = 0.0
        self.disla = self.asmdot = self.clw = self.sldot = 0.0
        self.pest = None
        self.kg2ppm = list(map(f, soil.layers("kg2ppm")))

    def carry_over(self, old: "Growth") -> None:
        """Keep the saved variables that no initialization of NWheat sets.

        Each has the value that the last NWheat crop of the process left, whatever ran since:

        * ``hi`` of WH_COLD, the cold hardening, which lowers the temperature that kills tillers
          and plants;
        * ``pl_la``, the leaf area of a plant: WH_GROSUB sets that of a seedling after WH_COLD
          has looked for a frost on the day of emergence;
        * ``plwtmn`` of WH_GROSUB, the minimum weight of the stem, which the ear growth sets
          until its thermal time reaches ``FREAR`` of the stage: not at all if its first day is
          past it;
        * ``grain_nc_ratio`` of WH_GROSUB (see `_grain`);
        * ``ad_time`` of nwheats_ad_rtloss, the days of each layer under the water table: of
          those that the roots have not reached, the ones of the crop before;
        * ``DISLA`` of WH_APSIM, the diseased leaf area, which only the pests set: that of their
          last day shades the leaves of the crops without pests that follow.
        """
        self.hardening = old.hardening
        self.pl_la = old.pl_la
        self.stem_min = old.stem_min
        self.grain_ratio = old.grain_ratio
        self.roots.submerged[:] = old.roots.submerged
        self.disla = old.disla

    def read_soil(self, soil) -> None:
        """Take the layers as SOILDYN left them: WH_GROSUB copies SOILPROP on every call."""
        self.p.read_soil(soil.layers("dlayr"), soil.layers("ll"))
        self.roots.read_soil(soil)
        self.kg2ppm[:] = map(f, soil.layers("kg2ppm"))

    @property
    def green(self):
        return f(self.pl_la - self.sen_la)

    def _lai(self):
        return f(f(self.green * self.pop) / 1e6)

    def rate(self, co2, sw):
        """WH_GROSUB RATE before emergence."""
        if self.p.istage not in (8, 9):
            return
        if scalar(self.sp, "TEFAC") == 1:
            self.te = f(f(0.006) * f(1 + f(f(f(0.37) / 350) * f(co2 - 350))))
        if self.p.istage == 8 and self.p.stgdur[8] == 1:
            self.weight[SEED] = f(0.012)
        self.roots.extend(sw)
        if self.p.istage == 9:
            self.topsfr = self.roots.demand = 0.0

    def co2_response(self, high, low, co2):
        if scalar(self.sp, "RUEFAC") == 1:
            average = min(15.0, f(f(high + low) / 2.0))
            temp = f(f(163.0 - average) / f(5.0 - f(f(0.1) * average)))
            top = f(f(co2 - temp) * f(350 + f(2 * temp)))
            bottom = f(f(co2 + f(2 * temp)) * f(350 - temp))
            self.rue_factor = f(top / bottom)

    def cold_damage(self, stage, high, low, rain):
        """Hardening and frost damage during WH_COLD (before StageFlags)."""
        p = self.p
        base = p.eco["TBASE"]
        tc = p.tempcr
        hi = self.hardening
        if hi < 1.0 and tc < f(base - 1.0):
            hi = f(f(hi + f(0.1)) - f(f(f(tc - f(base + 3.5)) ** 2) / 506.0))
        if hi >= 1.0 and tc <= base:
            hi = min(2.0, f(hi + f(0.083)))
        if high >= f(base + 10.0):
            hi = f(f(hi + f(0.2)) - f(f(0.02) * high))
            if hi > 1.0:
                hi = f(f(hi + f(0.2)) - f(f(0.02) * high))
        self.hardening = hi = max(hi, 0.0)
        if not 1 <= stage <= 6 or low > scalar(self.sp, "TTHLD"):
            return
        if p.use_snow:
            self.frost_snow, _ = snowfall(self.frost_snow, high, rain)
            response = f(f(f(0.020) * hi) - f(0.10))
            temp = f(f(low * f(0.85)) + f(high * f(0.15)))
            damage = f(response * f(f(temp + 10.0) + f(0.25 * self.frost_snow)))
        else:
            damage = f(f(-low - 5.0) * scalar(self.sp, "FRSTF"))
        damage = min(f(0.96), max(0.0, damage))
        limit = max(0.0, f(self.pl_la - f(500.0 * self.tiln)))
        self.sen_la = min(limit, f(self.sen_la + f(damage * f(self.pl_la - self.sen_la))))
        if limit > 0:
            # These messages are written with list-directed output, which starts with a blank.
            warning(
                "NWheat",
                [
                    " We have frost damage on leaf area today!",
                    f" Min temp = {list_fmt(low)}",
                    f"  current sen_la ={list_fmt(self.sen_la)}",
                    f"  current pla={list_fmt(self.pl_la)}",
                ],
            )
        # WH_COLD has its own zero-initialized cumph_nw, independent of WH_GROSUB.
        for i in (1, 2):
            self.plsc[i] = f(self.plsc[i] * f(1.0 - damage))
        lethal = f(f(base - 6.0) - f(6.0 * hi))
        if lethal > tc:
            if self.tiln >= 1.0:
                self.tiln = 0.0
                warning("NWheat", ["  Killing tillers due to frost"])
            if self.tiln < 1.0:
                warning("NWheat", [" Killing tillers due to frost"])
                fraction = f(f(0.95) - f(scalar(self.sp, "CRWNT") * f(f(tc - lethal) ** 2)))
                self.pop = max(0.0, f(self.pop * fraction))
                self.tiln = 1.0

    def _initialize_stage(self):
        p, w, e = self.p, self.weight, self.p.eco
        s = p.istage
        if p.stgdur[s] <= 2:
            self.stage_gpla = self.green
        if 1 < s < 8:
            w[SEED] = 0.0
        if p.stgdur[s] == 1:
            if s == 1:
                w[ROOT], w[LEAF], w[STEM] = f(f(0.012) * 0.5), scalar(self.sp, "LFWTE"), f(0.0001)
                self.pl_la, self.tiln = 40.0, 1.0
            elif s == 5:
                self.gad2 = f(self.gpp_stem * p.cul["GRNO"])
                self.gpp = f(f(self.gad2 * self.gtmaxfac) * self.gtminfac)
                if e["STEMN"] == 0:
                    self.stem_min = f(self.stem_min + f(f(w[STEM] - self.stem_min) * e["NOMOB"]))
                w[GRAIN] = min(f(f(e["INGWT"] * f(0.001)) * self.gpp), self.stem_min)
                w[STEM] = f(w[STEM] - w[GRAIN])
                self.stem_min = f(self.stem_min - w[GRAIN])
                if e["STEMN"] > 0.0:
                    self.stem_min = f(w[STEM] * e["STEMN"])
        if s == 4 and e["STEMN"] == 0 and p.sumstgdtt[s] <= f(p.pgdd[s] * e["FREAR"]):
            self.stem_min = w[STEM]

    def _assimilate(self, high, low, srad, ozone, area_loss, assimilation_loss):
        p, e, roots = self.p, self.p.eco, self.roots
        s = p.istage
        lai = self._lai()
        healthy = f(max(0.0, f(f(lai * 10000.0) - area_loss)) / 10000.0)
        intercepted = f(f(1.0 - exp(f(-p.kvalue * healthy))) * srad)
        tops = min(f(p.rue * f(powf(srad, p.kvalue) / srad)), 2.0) if srad else 2.0
        fraction = self.rootfr[s]
        below = f(tops * f(fraction / f(1.0 - fraction))) if fraction > 0.0 else 0.0
        potential = (
            f(f(f(tops + below) * f(intercepted / self.pop)) * self.rue_factor)
            if self.pop > 0
            else 0.0
        )
        self.potential = max(0.0, f(potential - assimilation_loss))
        temp = f(f(f(0.25 * low) + f(0.75 * high)) - 18.0)
        prft = unit(f(1.0 - f(f(0.0025) * f(temp * temp)))) if low > -4.0 else 0.0
        o3 = 1.0
        if self.ozone and ozone > e["OBASE"]:
            slope = f(e["FOZ1"] / 100.0)
            o3 = max(0.0, f(f(-slope * ozone) + f(1.0 + f(slope * e["OBASE"]))))
        prfo3 = (
            min(1.0, f(f(o3 * self.rue_factor) / roots.photo)) if roots.photo >= f(0.0001) else 1.0
        )
        factor = f(min(roots.photo, self.nitrogen.factor[0], e["ADPHO"], prfo3) * prft)
        carbon = max(0.0, f(self.potential * factor))
        if s == 5:
            restriction = f(f(1.2) - f(f(f(0.8) * self.stem_min) / self.weight[STEM]))
            loss = f(f(restriction * f(p.sumstgdtt[s] + 100.0)) / f(p.pgdd[5] + 100.0))
            carbon = f(carbon * f(1.0 - loss))
        elif s > 5:
            carbon = 0.0
        self.carbon = max(carbon, f(0.0001))

    def _grain(self, high, low, mean, available, demand):
        p, e = self.p, self.p.eco
        if p.istage != 5:
            return 0.0
        if mean > 10.0:
            rate = f(f(0.0787) - f(f(0.00328) * f(high - low)))
            rate = f(f(0.65) + f(rate * power(f(mean - 10.0), f(0.8))))
        else:
            rate = f(f(0.065) * mean)
        potential = f(f(self.gpp * f(p.cul["MXFIL"] * f(0.001))) * unit(rate))
        room = f(f(f(e["MXGWT"] * f(0.001)) * self.gpp) - self.weight[GRAIN])
        increase = min(max(potential, 0.0), max(0.0, room))
        if increase > 0.0:
            # The ratio of N to carbon of a demand of 1e-6 g or less is that of the last day
            # with a greater one, which can be of the crop before (`carry_over`).
            flow = min(demand, total(available))
            if increase > f(1e-6):
                self.grain_ratio = f(flow / increase)
            self.grain_ratio = max(self.grain_ratio, f(e["MNNCR"] / 100.0))
            if self.grain_ratio > f(1e-6):
                increase = f(flow / self.grain_ratio)
        return increase

    def _partition(self, date, high, low, mean, ti, grain):
        p, e, roots, n = self.p, self.p.eco, self.roots, self.nitrogen.factor
        s = p.istage
        carbon, w = self.carbon, self.weight
        self.growth = g = [0.0] * 6
        transfer = [0.0] * 6
        leaf = sheath = 0.0
        if s == 1:
            temperature = unit(f(f(1.2) - f(f(0.0042) * f(f(mean - 17) ** 2))))
            factor = min(roots.expansion, n[1], e["ADLAI"], temperature)
            area = f(f(f(e["PLGP1"] * powf(self.cumph, e["PLGP2"])) * ti) * factor)
            area = f(area * f(f(0.3) + f(f(0.7) * self.tiln)))
            final_sla = f(e["SLAP2"] * 100.0)
            initial = f(f(p.cul["SLAP1"] * 100.0) - final_sla)
            self.sla = f(final_sla + f(initial * exp(f(-2.0 * f(p.xstag_nw - 1.0)))))
            if not self.sla:
                raise ValueError("NWheat sla_new is zero")
            leaf = max(0.0, f(area / self.sla))
            sheath = max(0.0, f(f(f(0.8) * area) / self.sla))
        max_tops = f(1.0 - self.rootfr[s])
        if s == 1:
            tops = max_tops
        elif s == 5:
            tops = f(f(0.65) + f(f(0.35) * f(self.stem_min / w[STEM])))
        else:
            tops = f(max_tops - f(f(0.1) * f(1.0 - min(roots.photo, n[1]))))
        self.topsfr = min(max(tops, 0.0), 1.0 if s == 5 else max_tops)
        root = max(0.0, f(carbon * f(1.0 - self.topsfr)))
        if s == 1:
            # Both paths of WH_GROSUB 2649–2659 split the remaining
            # assimilate equally between blade and sheath.
            left = f(f(carbon - leaf) - sheath)
            g[ROOT] = f(root + f(left - root)) if left > root else root
            g[LEAF] = g[SHEATH] = f(f(carbon - g[ROOT]) / 2.0)
        elif s == 2:
            g[ROOT] = root
            stem = min(f(f(0.15) + f(f(f(0.15) * p.sumstgdtt[s]) / p.cul["PHINT"])), f(0.85))
            g[STEM] = f(f(carbon * tops) * stem)
            g[SHEATH] = f(f(f(carbon - root) - g[STEM]) / 2.0)
            g[LEAF] = f(g[SHEATH] * min(roots.expansion, e["ADLAI"]))
            g[ROOT] = f(root + f(g[SHEATH] - g[LEAF]))
        elif s in (3, 4):
            g[ROOT], g[STEM] = root, f(carbon * tops)
            if s == 4:
                if self.anth_date == 0 and p.sumstgdtt[s] >= 80.0:
                    self.anth_date = date
                sp = self.sp
                sensitivity = unit(alin(sp["DTTPT"], sp["DTTF"], p.sumstgdtt[s]))
                hot = f(alin(sp["GTMAX"], sp["GRDUH"], high) * f(0.01))
                cold = f(alin(sp["GTMIN"], sp["GRDUL"], low) * f(0.01))
                self.gtmaxfac = f(self.gtmaxfac * f(1.0 + f(hot * sensitivity)))
                self.gtminfac = f(self.gtminfac * f(1.0 + f(cold * sensitivity)))
        elif s == 5:
            g[ROOT] = root
            g[GRAIN] = min(grain, f(carbon - root))
            g[STEM] = f(f(carbon - root) - g[GRAIN])
        g[ROOT] = min(g[ROOT], total(g[j] for j in (SHEATH, LEAF, STEM, GRAIN)))
        if s == 1 and g[LEAF] < leaf:
            transfer[LEAF] = min(f(leaf - g[LEAF]), w[SEED])
            transfer[SEED] = -transfer[LEAF]
        elif s == 5 and g[GRAIN] < grain:
            reserve = f(f(w[STEM] - self.stem_min) + g[STEM])
            transfer[GRAIN] = max(0.0, min(f(grain - g[GRAIN]), reserve))
            transfer[STEM] = -transfer[GRAIN]
        return transfer

    def _tillers(self, ti):
        p, e, n, roots = self.p, self.p.eco, self.nitrogen.factor, self.roots
        s = p.istage
        increment = 0.0
        if s == 1 and self.cumph > e["TC1P1"]:
            tc1 = f(f(e["TC1P2"] * self.cumph) - e["TC1P1"])
            density = f(self.tiln * self.pop)
            tc2 = 0.0 if density >= 800 else f(f(2.5e-7) * power(f(800 - density), 3.0))
            water = max(f(f(f(1.4) * roots.tiller) - f(0.4)), 0.0)
            nitrogen = max(f(f(f(1.4) * n[2]) - f(0.4)), 0.0)
            increment = f(f(ti * min(water, nitrogen, e["ADTIL"])) * min(tc1, tc2))
        elif s in (2, 3):
            potential = min(n[1], roots.photo, e["ADTIL"])
            max_stem, phint = p.cul["STMMX"], p.cul["PHINT"]
            if s == 2:
                rate = f(f(f(max_stem * f(0.0889)) * p.dtt) * p.sumstgdtt[s])
                rate = f(rate / f(phint * phint))
            else:
                rate = f(f(f(max_stem * p.dtt) * 0.25) / phint)
            self.tilsw = f(self.tilsw + f(rate * potential))
            mean = f(f(self.weight[STEM] + self.growth[STEM]) / self.tiln) if self.tiln > 0 else 0.0
            ratio = f(mean / self.tilsw) if self.tilsw else 1.0
            increment = f(f(p.dtt * e["DTNP1"]) * f(ratio - 1.0))
        if increment < 0.0 and f(self.tiln + increment) < 1.0:
            increment = -f(self.tiln - 1.0)
        self.tiln = f(self.tiln + increment)

    def _senescence(self, high, ozone, ti, eo, es):
        p, e, n, roots, sp = self.p, self.p.eco, self.nitrogen.factor, self.roots, self.sp
        s = p.istage
        area = f(self.growth[LEAF] * self.sla)
        self.pl_la = f(self.pl_la + area)
        self.lai = self._lai()
        i = min(int(self.cumph) + 2, 20)
        self.plsc[i] = f(self.plsc[i] + area)
        ageing = 0.0
        if s in (1, 2) and self.cumph > 5:
            self.lai = f(f(self.green * self.pop) * f(1e-6))
            if not (f(self.sen_la / self.pl_la) > f(0.4) and self.lai < 6.0):
                j = min(int(f(f(self.cumph + 2) - 5)), 20)
                ageing = f(self.plsc[j] * ti)
                self.plsc[j] = f(self.plsc[j] - ageing)
        elif s in (3, 4):
            slope = f(0.00037 if s == 3 else 0.00075)
            ageing = f(f(slope * p.dtt) * self.stage_gpla)
        elif s == 5:
            rate = f(f(f(2 * p.sumstgdtt[5]) * p.dtt) / f(p.pgdd[5] ** 2))
            ageing = f(rate * self.stage_gpla)
        ageing = min(max(0.0, ageing), self.green)
        water = min(2.0, max(1.0, f(2.0 - f(roots.photo / f(0.8)))))
        nitrogen = min(2.0, max(1.0, f(2.0 - f(n[3] / f(0.8)))))
        humidity = alin(sp["VPD"], sp["VPDF"], roots.vpd)
        slope, intercept = scalar(sp, "TCSLP"), scalar(sp, "TCINT")
        if p.water:
            transpired = total(roots.uptake[: sum(x > 0 for x in roots.rlv)])
            if not eo:
                raise FloatingPointError(
                    "NWheat, WH_GROSUB: a day without potential evapotranspiration. DSSAT-CSM "
                    "stops with a floating point exception (it divides by EO)"
                )
            slope = f(f(slope * f(es + transpired)) / eo)
        canopy = f(f(humidity * f(slope + intercept)) + high)
        self.canopy, self.vpdf = canopy, humidity
        self.slft = alin(sp["SENST"], sp["SENSF"], canopy)
        o3 = 1.0
        if self.ozone and ozone > e["OBASE"]:
            slope = f(e["SFOZ1"] / 10.0)
            o3 = f(f(slope * ozone) + f(1.0 - f(slope * e["OBASE"])))
        senesced = f(f(ageing * max(water, nitrogen, self.slft)) * o3)
        for j in range(1, i + 1):
            self.plsc[j] = max(0.0, f(self.plsc[j] - f(senesced / 4)))
        yesterday = self.sen_la
        self.sen_la = min(self.pl_la, max(0.0, f(self.sen_la + senesced)))
        if s == 3:
            self.lai = self._lai()
        if self.pest is not None:
            area = f(max(0.0, f(self.sen_la - yesterday)) / 100.0)
            self.sldot = f(f(area * self.pop) / f(self.sla / 100.0)) if self.sla else 0.0
            self._damage(self.pest)
        self.xhlai = f(max(0.0, f(f(self.lai * 10000.0) - self.disla)) / 10000.0)

    def _damage(self, a):
        """Apply the mass, N, area and stand losses of WH_GROSUB 3284–3361."""
        w, n = self.weight, self.nitrogen.pool
        if self.pop <= 0:
            return
        if self.p.stgdur[1] == 1 and self.p.istage == 1:
            self.clw = f(scalar(self.sp, "LFWTE") * self.pop)
        self.clw = f(self.clw + f(self.growth[LEAF] * self.pop))
        for j, rate in ((LEAF, a.wlidot), (STEM, a.wsidot), (ROOT, a.wridot), (GRAIN, a.swidot)):
            if rate <= 0.0:
                continue
            loss = f(rate / self.pop)
            if j == LEAF:
                if w[j] <= 0.0:
                    continue
                area = f(f(rate * f(f(self.pl_la - self.sen_la) / 100.0)) / w[j])
                if area <= 0.0:
                    continue
                self.pl_la = max(0.0, f(self.pl_la - f(f(area * 100.0) / self.pop)))
                self.lai = max(0.0, f(self.lai - f(area / 10000.0)))
            if w[j] > 0:
                n[j] = trapped(
                    f(n[j] - f(f(n[j] * loss) / w[j])),
                    "the nitrogen that the pests leave in an organ",
                )
                if j == GRAIN:
                    self.gpp = f(self.gpp - f(f(self.gpp * loss) / w[j]))
            w[j] = max(0.0, f(w[j] - loss))
            if j == GRAIN:
                w[SEED] = max(0.0, f(w[SEED] - loss))
        if a.ppltd > 0.0:
            self.pop = max(0.0, f(self.pop - f(f(self.pop * a.ppltd) / 100.0)))
            self.lai = max(0.0, f(self.lai - f(self.lai * f(a.ppltd / 100.0))))

    def integrate(self, date, high, low, srad, sw, no3, nh4, water_table, eo, es, ozone=0.0):
        """Update growth after WH_PHENOL, from emergence through maturity."""
        p, roots, n = self.p, self.roots, self.nitrogen
        if not 1 <= p.istage <= 6 or date == p.mdate:
            n.uno3 = [0.0] * len(sw)
            n.unh4 = [0.0] * len(sw)
            return
        w = self.weight
        roots.water_table = f(water_table * 10.0)
        n.concentrations()
        roots.aeration(sw, self.sp)
        roots.extend(sw)
        no3 = [f(x / ratio) for x, ratio in zip(no3, self.kg2ppm)]
        nh4 = [f(x / ratio) for x, ratio in zip(nh4, self.kg2ppm)]
        roots.grow(sw, no3, nh4, self.pop, self.growth[ROOT])
        self._initialize_stage()
        n.initialize(w)
        ti = f(p.dtt / p.cul["PHINT"]) if p.istage <= 2 else 0.0
        self.cumph = f(self.cumph + ti)
        n.stress(w)
        roots.water_stress(sw)
        mean = f(f(high + low) / 2.0)
        self._assimilate(high, low, srad, ozone, self.disla, self.asmdot)
        roots.extract(
            sw, high, low, self.te, self.carbon, self.topsfr, self.pop, self._lai(), self.cumph
        )
        demand = n.grain_demand(self.gpp, high, low)
        available = n.available(w, self.green)
        grain = self._grain(high, low, mean, available, demand)
        transfer = self._partition(date, high, low, mean, ti, grain)
        self._tillers(ti)
        g = self.growth
        n.remobilize(demand, f(g[GRAIN] + transfer[GRAIN]), available)
        n.absorb(w, g, self.potential, self.carbon, self.pop, sw, no3, nh4)
        losses = f(f(0.01) * w[ROOT])
        fraction = f(losses / w[ROOT]) if w[ROOT] > 0.0 else 0.0
        w[ROOT] = f(w[ROOT] - losses)
        n.pool[ROOT] = f(n.pool[ROOT] - f(fraction * n.pool[ROOT]))
        self.wtncan = trapped(
            f(total(n.pool[LEAF : GRAIN + 1]) * self.pop), "the nitrogen of the tops"
        )
        self.nitrogen_by_part = [
            trapped(f(x * self.pop), "the nitrogen of an organ per unit area") for x in n.pool
        ]
        for i in range(sum(x > 0 for x in roots.rlv)):
            roots.rlv[i] = f(roots.rlv[i] * f(1.0 - fraction))
        for j in range(6):
            w[j] = f(f(w[j] + g[j]) + transfer[j])
        if p.eco["GPPSS"] <= p.xstag_nw < p.eco["GPPES"]:
            self.gpp_stem = f(self.gpp_stem + g[STEM])
        self._senescence(high, ozone, ti, eo, es)
