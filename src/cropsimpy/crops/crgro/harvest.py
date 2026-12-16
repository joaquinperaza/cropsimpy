"""Residues passed to the next crop, from Plant/CROPGRO/HRes_CGRO.for."""

from typing import TYPE_CHECKING

from cropsimpy.core.fortran import NL, single

from .state import State

if TYPE_CHECKING:
    from .phosphorus import PCgro


def hres_cgro(s: State, harvfrac: tuple[float, float], phosphorus: "PCgro | None") -> None:
    """Compute HARVRES for a sequence or farm run, in kg/ha. Layer 0 is the surface."""
    f = single
    weight = s.harvres_reswt = [0.0] * (NL + 1)
    lignin = s.harvres_reslig = [0.0] * (NL + 1)
    nitrogen = s.harvres_rese = [0.0] * (NL + 1)
    phos = s.harvres_resp = [0.0] * (NL + 1)
    pp = phosphorus.pp if phosphorus is not None and s.iswnit == "Y" else None

    # All shells remain, even if the whole by-product is harvested.
    grain_left, stover_left = (f(1.0 - f(frac)) for frac in harvfrac)
    leaf = max(0.0, f(f(s.wtlf * 10.0) * stover_left))
    stem = max(0.0, f(f(s.stmwt * 10.0) * stover_left))
    seed = max(0.0, f(f(s.sdwt * 10.0) * grain_left))
    shell = max(0.0, f(s.shelwt * 10.0))
    weight[0] = f(f(f(leaf + stem) + seed) + shell)
    stover_n = f(f(f(s.wtnlf + s.wtnst) * 10.0) * stover_left)
    seed_n = f(f(s.wtnsd * 10.0) * grain_left)
    nitrogen[0] = f(f(stover_n + seed_n) + f(s.wtnsh * 10.0))
    if pp is not None:
        stover_p = f(f(pp.pconc_shut) * f(leaf + stem))
        seed_p = f(f(pp.pconc_seed) * seed)
        phos[0] = f(f(stover_p + seed_p) + f(f(pp.pconc_shel) * shell))
    if weight[0] > f(1.0e-4):
        stover_lig = f(f(leaf * s.pliglf) + f(stem * s.pligst))
        lignin[0] = f(f(stover_lig + f(seed * s.pligsd)) + f(shell * s.pligsh))

    # The model allocates both roots and nodules in proportion to root length.
    layers = range(1, s.nlayr + 1)
    length = 0.0
    for layer in layers:
        length = f(length + f(s.rlv[layer] * s.dlayr[layer]))
    roots = f(s.rtwt + s.dwnod)
    if length > f(1.0e-6) and roots > f(1.0e-6):
        root_n = f(s.wtnrt + s.wtnnod)
        root_lig = f(f(s.rtwt * s.pligrt) + f(s.dwnod * s.pligno))
        root_p = f(f(pp.pconc_root) * s.rtwt) if pp is not None else 0.0

        def distribute(total: float, layer: int) -> float:
            return f(f(f(total * s.rlv[layer]) * s.dlayr[layer]) / length)

        for layer in layers:
            weight[layer] = distribute(f(10.0 * roots), layer)
            # HRes_CGRO applies the factor 10 to dry matter and elements only.
            lignin[layer] = distribute(root_lig, layer)
            if s.iswnit == "Y":
                nitrogen[layer] = distribute(f(10.0 * root_n), layer)
            if pp is not None:
                phos[layer] = distribute(f(10.0 * root_p), layer)

    # The soil integrated before today's senescence. Earlier days are already in it.
    for layer in range(s.nlayr + 1):
        weight[layer] = f(weight[layer] + s.senesce_reswt[layer])
        lignin[layer] = f(lignin[layer] + s.senesce_reslig[layer])
        nitrogen[layer] = f(nitrogen[layer] + s.senesce_rese[layer])
        if phosphorus is not None:
            phos[layer] = f(phos[layer] + phosphorus.senesce_p[layer])
