"""Harvest residues of a sequenced soybean crop (Plant/CROPGRO/HRes_CGRO.for)."""

from .state import State


def harvest_residues(s: State, harvfrac: tuple[float, float]) -> None:
    """Leave unharvested material, roots and final-day litter for the next season."""
    # The soil already took up earlier senescence. The last day is still outstanding.
    mass = s.harvres_reswt = list(s.senesce_reswt)
    lignin = s.harvres_reslig = list(s.senesce_reslig)
    nitrogen = s.harvres_rese = list(s.senesce_rese)
    product, byproduct = harvfrac
    leaves = max(0.0, s.wtlf * 10.0 * (1.0 - byproduct))
    stems = max(0.0, s.stmwt * 10.0 * (1.0 - byproduct))
    seeds = max(0.0, s.sdwt * 10.0 * (1.0 - product))
    shells = max(0.0, s.shelwt * 10.0)
    shoots = leaves + stems + seeds + shells
    mass[0] += shoots
    if shoots > 1.0e-4:
        lignin[0] += leaves * s.pliglf + stems * s.pligst + seeds * s.pligsd + shells * s.pligsh
    nitrogen[0] += (
        (s.wtnlf + s.wtnst) * 10.0 * (1.0 - byproduct)
        + s.wtnsd * 10.0 * (1.0 - product)
        + s.wtnsh * 10.0
    )

    # Partition roots and nodules in proportion to root length per layer.
    layers = range(1, s.nlayr + 1)
    length = sum(s.rlv[layer] * s.dlayr[layer] for layer in layers)
    roots = s.rtwt + s.dwnod
    if length > 1.0e-6 and roots > 1.0e-6:
        for layer in layers:
            fraction = s.rlv[layer] * s.dlayr[layer] / length
            mass[layer] += 10.0 * roots * fraction
            # HRes_CGRO uses no factor of ten for belowground lignin.
            lignin[layer] += (s.rtwt * s.pligrt + s.dwnod * s.pligno) * fraction
            if s.iswnit == "Y":
                nitrogen[layer] += 10.0 * (s.wtnrt + s.wtnnod) * fraction
