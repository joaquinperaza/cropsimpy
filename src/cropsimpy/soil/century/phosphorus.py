"""Organic P in CENTURY (SOMINIT_C, IPHedley_C, CE_RATIO_C and IMMOBLIMIT_C).

Unlike N, phosphorus is shared between SOM2 and SOM3 in a single stable pool.
Concentrations in the soil profile are mg/kg and the pools and fluxes are kg/ha.
"""

from typing import TYPE_CHECKING

from cropsimpy.core.fortran import f_fmt, i_fmt, single
from cropsimpy.core.messages import info, warning
from cropsimpy.crops.crgro._power import exp_real
from cropsimpy.soil.layers import lmatch

if TYPE_CHECKING:
    from cropsimpy.soil.century.century import Century


P = 2
_GRASSES = {"BM", "BH", "BR", "G0", "G1", "GW"}
_ANNUALS = {
    "BA",
    "MZ",
    "ML",
    "RI",
    "SG",
    "WH",
    "CH",
    "CP",
    "BN",
    "FB",
    "PN",
    "SB",
    "VB",
    "CS",
    "PT",
    "TN",
    "TR",
    "LT",
    "PE",
}
_ESTIMATE = {
    "CALCAREOUS": (200.0, 1.8, 3.0, 6.0, 0.55),
    "SLIGHTLYWEATHERED": (900.0, 1.5, 10.0, 12.0, 0.1),
    "HIGHLYWEATHERED": (200.0, 1.85, 3.0, 6.0, 0.35),
}


def hedley_fractions(c: "Century") -> tuple[list[float], list[float]] | None:
    """Match Hedley measurements to soil layers, or use default initialization throughout."""
    if c.iswpho != "H":
        return None
    h = c.hedley
    s = c.soilprop
    columns = {"pfumi", "presi", "ptotl", "pobic", "ponao", "ponas", "pohch"}
    if h is not None and h.layers and not columns.intersection(h.unreadable):
        depths = [row.depth for row in h.layers]

        def matched(column: str) -> list[float]:
            values = [getattr(row, column) for row in h.layers]
            given = [-99.0 if value is None else value for value in values]
            return [0.0, *lmatch(depths, given, s.ds[1 : s.nlayr + 1])]

        fumig, total = matched("pfumi"), matched("ptotl")
        if all(max(a, b) >= -1.0e-6 for a, b in zip(fumig[1:], total[1:])):
            return fumig, total
    # The experiment file with H as the last letter of its extension (ITSA1415.SGH)
    filex = c.control.filex.rstrip()
    if "." not in filex and len(filex) >= 10:
        filex = f"{filex[:8]}.{filex[8:10]}X"
    fileh = filex[:-1] + "H"
    warning(
        "IPHEDL",
        [
            f"Error in Hedley fractionation data file, {fileh}.",
            "Use default P initialization methods.",
        ],
    )
    return None


def sominit_p(c: "Century", kg2ppm: list[float]) -> None:
    """Estimate organic P and partition it within the microbial and stable C:P limits."""
    f = single
    fix, s = c.fix, c.soilprop
    # SOMINIT_C reads the fractions before it initializes the layers (see `sominit_c`).
    hedley = c.hedley_matched if hasattr(c, "hedley_matched") else hedley_fractions(c)
    pcr = (c.initial.pcr or "").strip() if c.initial else ""
    c.ces1_p[0] = fix.ces1[0][P]
    c.ces23_p[0] = fix.ces23[0][P]
    for layer in range(1, s.nlayr + 1):
        ppm2kg = f(1.0 / kg2ppm[layer])
        kind = s.soillayertype[layer].strip()
        oc, ph = f(s.oc[layer]), f(s.ph[layer])
        msg = ["Soil layer" + i_fmt(layer, 3)]
        if hedley is not None:
            fumig, total = hedley
            measured = f(fumig[layer])
            if measured <= 0.0001:
                fraction = 0.005 if pcr in _ANNUALS else 0.025 if pcr in _GRASSES else 0.01
                measured = f(f(fraction) * f(total[layer]))
            microbial = f(measured * ppm2kg)
            # IPHedley_C never reads Po_HCl. Its positive-value test in SOMINIT_C
            # therefore always selects the soil-class regression for the stable pool.
            microbial_ppm = f(microbial * kg2ppm[layer])
            organic: float | None
            if kind == "CALCAREOUS":
                organic = f(f(53.5 * oc) - f(3.3))
            elif kind == "SLIGHTLYWEATHERED":
                nconc = f(c.ssome[layer] / f(f(f(s.bd[layer]) * f(s.dlayr[layer])) * 1000))
                organic = f(f(44.4) + f(1130 * nconc))
            elif kind == "HIGHLYWEATHERED":
                organic = f(f(f(62.1) * oc) + f(63.4))
            else:
                organic = None
            if organic is None:
                # Volcanic layers, and those of an unknown class: SOMINIT_C has no regression for
                # them and does not set the stable pool (SOM23E). It stays as the last run of the
                # session with phosphorus and CENTURY left it, or zero.
                stable = c.som23e_p[layer]
            else:
                stable = f(f(organic - microbial_ppm) * ppm2kg)
            organic = f(f(microbial + stable) * kg2ppm[layer])
            msg.extend(
                [
                    "Organic P from Hedley fractionation data.",
                    "Organic P: " + f_fmt(organic, 6, 2) + " ppm",
                ]
            )
        else:
            organic = f(s.orgp[layer])
            if organic > -1.0e-5:
                organic = max(0.0, organic)
                msg.append("Organic P read from soil file: " + f_fmt(organic, 6, 2) + " ppm")
            else:
                a, b, x, width, rate = _ESTIMATE.get(kind, (520.0, 1.5, 7.0, 8.0, 0.135))
                ph_factor = exp_real(f(-f(b) * f(f(f(ph - x) / width) ** 2)))
                c_factor = f(1.0 - exp_real(f(-f(rate) * oc)))
                organic = f(f(a * ph_factor) * c_factor)
                msg.extend(
                    [
                        "Organic P estimated: " + f_fmt(organic, 6, 2) + " ppm",
                        "Organic C: " + f_fmt(oc, 6, 2) + " ppm;  pH: " + f_fmt(ph, 6, 2),
                    ]
                )
            if f(s.totp[layer]) > 1.0e-5 and organic > f(s.totp[layer]):
                organic = f(s.totp[layer])
                msg.extend(
                    [
                        "Organic P cannot be greater than Total P read from soil file.",
                        "Total P: "
                        + f_fmt(organic, 6, 2)
                        + " ppm; Organic P: "
                        + f_fmt(organic, 6, 2)
                        + " ppm",
                    ]
                )
            soil_p = f(organic * ppm2kg)
            microbial = f(f(0.06 if pcr in _GRASSES else 0.03) * soil_p)
            stable = f(soil_p - microbial)

        c.som23c[layer] = f(c.som2c[layer] + c.som3c[layer])
        lo1 = f(c.som1c[layer] / fix.ces1x[1][P])
        hi1 = f(c.som1c[layer] / fix.ces1m[1][P])
        lo23 = f(c.som23c[layer] / fix.ces23x[1][P])
        hi23 = f(c.som23c[layer] / fix.ces23m[1][P])
        amount = f(microbial + stable)
        revised = amount > f(hi1 + hi23) or amount < f(lo1 + lo23)
        if amount > f(hi1 + hi23):
            microbial, stable = hi1, hi23
            msg.append("C:P ratio below acceptable range.")
        elif amount < f(lo1 + lo23):
            microbial, stable = lo1, lo23
            msg.append("C:P ratio above acceptable range.")
        else:
            bounded = min(hi1, max(lo1, microbial))
            stable = f(stable + f(microbial - bounded))
            if bounded != microbial:
                side = "above" if microbial < lo1 else "below"
                msg.append(f"C:P ratio for microbial SOM P {side} acceptable range.")
            microbial = bounded
            if not lo23 <= stable <= hi23:
                side = "above" if stable < lo23 else "below"
                msg.append(f"C:P ratio for stable SOM P {side} acceptable range.")
                stable = min(hi23, max(lo23, stable))
        c.som1e_p[layer], c.som23e_p[layer] = microbial, stable
        c.ssome_p[layer] = f(microbial + stable)
        s.orgp[layer] = f(c.ssome_p[layer] * kg2ppm[layer])
        msg.append(("Revised " if revised else "") + "Organic P: " + f_fmt(s.orgp[layer], 6, 2))
        info("SOMINI", msg)
        c.ces1_p[layer] = f(c.som1c[layer] / microbial) if microbial > 1.0e-7 else fix.ces1x[1][P]
        c.ces23_p[layer] = f(c.som23c[layer] / stable) if stable > 1.0e-7 else fix.ces23x[1][P]


def _ratios(c: "Century", layer: int) -> None:
    """C:P of each receiving pool (CE_RATIO_C, final value after each override)."""
    f = single
    fix = c.fix
    zone = int(layer > 0)
    low, high = f(fix.ces1m[zone][P]), f(fix.ces1x[zone][P])
    threshold = f(fix.ces1t[zone][P])
    min23, max23 = f(fix.ces23m[zone][P]), f(fix.ces23x[zone][P])
    if not layer:
        ratio = c.ces1_p[0]
        for carbon, amount, structural in (
            (c.metabc[0], c.metabe_p[0], False),
            (c.strucc[0], c.struce_p[0], True),
        ):
            if carbon < 200.0:
                if structural or carbon > 0:
                    ratio = low
            else:
                fraction = f(amount / f(carbon * 2.5))
                if fraction >= threshold:
                    ratio = low
                elif not structural or fraction > 0.0:
                    slope = f(f(low - high) / threshold)
                    ratio = f(high + f(fraction * slope))
                    ratio = min(high, max(low, ratio))
        ceadd = f(f(220.0 + f(5.0 * ratio)) - 99.0)
        lignin = f(ratio + ceadd)
        stable = c.ces23_p[0]
        if c.som1e_p[0] > f(1.0e-6):
            scaled = f(f(f(fix.ces21s[0][P]) * c.som1c[0]) / c.som1e_p[0])
            ceadd = f(f(f(fix.ces21i[0][P]) + scaled) - low)
            stable = f(f(c.som1c[0] / c.som1e_p[0]) + ceadd)
    else:
        p = c.aminrl_p[layer]
        thickness = f(c.soilprop.dlayr[layer])
        concentration = f(p / thickness)
        # For SOM1, DSSAT checks the concentration but interpolates with the amount.
        if p <= f(1.0e-6):
            ratio = high
        elif concentration >= threshold:
            ratio = low
        else:
            slope = f(f(low - high) / threshold)
            ratio = f(high + f(slope * p))
        lignin = max23
        # CES23S is multiplied by AMINRL before division by DLAYR.
        threshold23 = f(f(fix.ces23t[1][P]) / 20.0)
        if p < f(1.0e-6):
            stable = max23
        elif concentration > threshold23:
            stable = min23
        else:
            slope = f(f(min23 - max23) / threshold23)
            stable = f(max23 + f(f(slope * p) / thickness))
    c.ces1_p[layer] = min(high, max(low, ratio))
    c.ces23_p[layer] = min(max23, max(min23, stable))
    c.ces23l_p[layer] = min(fix.ces23lx[zone][P], max(fix.ces23lm[zone][P], lignin))


class _Flow:
    """Phosphorus transferred, immobilized and mineralized for a carbon flow."""

    __slots__ = ("ef", "imm", "mnr")

    def __init__(self, values: tuple[float, float, float]) -> None:
        self.ef, self.imm, self.mnr = values

    @property
    def net(self) -> float:
        return single(self.imm - self.mnr)

    def reduce(self, factor: float) -> None:
        self.ef = single(self.ef * factor)
        self.imm = single(self.imm * factor)
        self.mnr = single(self.mnr * factor)


class PFlows:
    """The five P pathways of LITDEC_C and SOMDEC_C in a layer."""

    __slots__ = ("lignin", "met", "struct", "to_microbes", "to_stable")

    def __init__(self, c: "Century", layer: int) -> None:
        from cropsimpy.soil.century.decomposition import eflow_c

        _ratios(c, layer)
        cp = c.ces1_p[layer]
        self.met = _Flow(
            eflow_c(
                c.metabc[layer],
                c.metabe_p[layer],
                cp,
                c.cfmets1[layer],
                c.co2fmet[layer],
            )
        )
        self.struct = _Flow(
            eflow_c(
                c.strucc[layer],
                c.struce_p[layer],
                cp,
                c.cfstrs1[layer],
                c.co2fstr[layer][1],
            )
        )
        self.lignin = _Flow(
            eflow_c(
                c.strucc[layer],
                c.struce_p[layer],
                c.ces23l_p[layer],
                c.cfstrs2[layer],
                c.co2fstr[layer][2],
            )
        )
        self.to_stable = _Flow(
            eflow_c(
                c.som1c[layer],
                c.som1e_p[layer],
                c.ces23_p[layer],
                single(c.cfs1s2[layer] + c.cfs1s3[layer]),
                c.co2fs1[layer],
            )
        )
        # SOMDEC_C calculates MNRS1S23 as a local variable, omitted from
        # its argument list. CENTURY therefore passes zero to IMMOBLIMIT_C.
        self.to_stable.mnr = 0.0
        self.to_microbes = _Flow(
            eflow_c(
                c.som23c[layer],
                c.som23e_p[layer],
                cp,
                single(c.cfs2s1[layer] + c.cfs3s1[layer]),
                single(c.co2fs2[layer] + c.co2fs3[layer]),
            )
        )

    @property
    def structural_net(self) -> float:
        """Net immobilization of the two flows of the structural litter, term by term."""
        total = single(self.struct.net + self.lignin.imm)
        return single(total - self.lignin.mnr)

    @property
    def demand(self) -> float:
        total = single(max(self.met.net, 0.0) + max(self.structural_net, 0.0))
        total = single(total + max(self.to_stable.net, 0.0))
        return single(total + max(self.to_microbes.net, 0.0))

    def reduce_structural(self, factor: float, layer: int) -> None:
        self.struct.reduce(factor)
        # IMMOBLIMIT_C reads STRS2(P) instead of STRS23(P) for IMM and MNR,
        # and at the surface for EF too. STRS2 holds N only, so these are zero.
        self.lignin.ef = single(self.lignin.ef * factor) if layer else 0.0
        self.lignin.imm = self.lignin.mnr = 0.0

    def changes(self, c: "Century", layer: int, surface: "PFlows") -> None:
        """Accumulate pool changes, including surface losses received in soil layer 1."""
        from cropsimpy.soil.century.decomposition import _ssum

        m, s, t = self.met, self.struct, self.lignin
        a, b = self.to_stable, self.to_microbes
        c.dltmetabe_p[layer] = _ssum(c.dltmetabe_p[layer], -m.ef, -m.mnr)
        c.dltstruce_p[layer] = _ssum(c.dltstruce_p[layer], -s.ef, -t.ef, -s.mnr, -t.mnr)
        c.dltsom1e_p[layer] = _ssum(
            c.dltsom1e_p[layer],
            m.ef,
            s.ef,
            -a.ef,
            b.ef,
            -a.mnr,
            m.imm,
            s.imm,
            b.imm,
        )
        if layer == 1:
            ts, sa = surface.lignin, surface.to_stable
            c.dltsom23e_p[1] = _ssum(
                c.dltsom23e_p[1],
                ts.ef,
                t.ef,
                sa.ef,
                a.ef,
                -b.ef,
                -b.mnr,
                ts.imm,
                t.imm,
                sa.imm,
                a.imm,
            )
        elif layer:
            c.dltsom23e_p[layer] = _ssum(
                c.dltsom23e_p[layer],
                t.ef,
                a.ef,
                -b.ef,
                -b.mnr,
                t.imm,
                a.imm,
            )
        c.mnr_p[layer] = _ssum(m.mnr, s.mnr, t.mnr, a.mnr, b.mnr)
        c.imm_p[layer] = _ssum(m.imm, s.imm, t.imm, a.imm, b.imm)
