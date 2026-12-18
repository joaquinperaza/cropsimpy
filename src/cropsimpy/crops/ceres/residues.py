"""Harvest residues from Plant/CERES-SharedFiles/HResCeres.for."""

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as f


def hres_ceres(s, rnmode: str) -> None:
    """Compute the residues that the crop leaves at harvest (``HRes_Ceres``).

    DSSAT-CSM computes them only in a sequence or farm run (run modes ``Q`` and ``F``), for
    the next crop of the rotation: what is not harvested of the stover, the grain and the
    cob, the roots, and the matter that senesced on the last day. Elsewhere a season leaves
    none to the soil. Index 0 is the surface. ``rnmode`` is set by the driver.
    """
    nlayr = s.nlayr
    hreswt = [0.0] * (NL + 1)
    hreslig = [0.0] * (NL + 1)
    hrese = [0.0] * (NL + 1)
    hresp = [0.0] * (NL + 1)  # HResE(L,P)
    pp = s.pceres.pp  # The P concentrations of the plant parts (P_Ceres)
    n_elems = 1 if s.iswnit == "Y" else 0  # CONTROL % N_ELEMS
    if n_elems == 1 and s.iswpho in ("Y", "H"):
        n_elems = 2
    if rnmode in ("Q", "F"):
        harvfrac = s.harvfrac
        # Stover, grain and cob not harvested, kg/ha
        topres = max(0.0, f(f(f(s.stovwt * s.pltpop) * 10.0) * f(1.0 - harvfrac[2])))
        grnres = max(0.0, f(f(f(s.grnwt * s.pltpop) * 10.0) * f(1.0 - harvfrac[1])))
        cobres = max(0.0, f(f(s.podwt - f(s.grnwt * s.pltpop)) * 10.0))
        cobres = f(cobres * f(1.0 - harvfrac[2]))
        hreswt[0] = f(f(topres + grnres) + cobres)
        hreslig[0] = f(f(f(topres * s.pliglf) + f(grnres * s.pligsd)) + f(cobres * s.pligsh))
        if s.stovwt > f(1.0e-5):
            hrese[0] = f(
                f(f(s.stovn * topres) / s.stovwt) + f(f(s.wtnsd * 10.0) * f(1.0 - harvfrac[1]))
            )
        else:
            hrese[0] = f(f(s.wtnsd * 10.0) * f(1.0 - harvfrac[1]))
        if n_elems > 1:
            hresp[0] = f(
                f(f(pp.pconc_shut * topres) + f(pp.pconc_seed * grnres)) + f(pp.pconc_shel * cobres)
            )
        # The roots, distributed as their length
        trlv = 0.0
        for layer in range(1, nlayr + 1):
            trlv = f(trlv + f(s.rlv[layer] * s.dlayr[layer]))
        trtres = f(f(s.rtwt * s.pltpop) * 10.0)  # kg/ha
        trtrese = f(f(s.rootn * s.pltpop) * 10.0)  # kg N/ha
        trtresp = f(pp.pconc_root * trtres)  # kg P/ha
        if trlv > f(1.0e-6):
            for layer in range(1, nlayr + 1):
                hreswt[layer] = f(f(f(trtres * s.rlv[layer]) * s.dlayr[layer]) / trlv)
                hreslig[layer] = f(hreswt[layer] * s.pligrt)
                if n_elems >= 1:
                    hrese[layer] = f(f(f(trtrese * s.rlv[layer]) * s.dlayr[layer]) / trlv)
                if n_elems >= 2:
                    hresp[layer] = f(f(f(trtresp * s.rlv[layer]) * s.dlayr[layer]) / trlv)
        # The matter that senesced on the last day, which the soil has not taken up
        hreswt[0] = f(hreswt[0] + f(s.senesce_reswt[0] * f(1.0 - harvfrac[2])))
        hreslig[0] = f(hreslig[0] + f(s.senesce_reslig[0] * f(1.0 - harvfrac[2])))
        hrese[0] = f(hrese[0] + f(s.senesce_rese[0] * f(1.0 - harvfrac[2])))
        hresp[0] = f(hresp[0] + f(s.senesce_resp[0] * f(1.0 - harvfrac[2])))
        for layer in range(1, nlayr + 1):
            hreswt[layer] = f(hreswt[layer] + s.senesce_reswt[layer])
            hreslig[layer] = f(hreslig[layer] + s.senesce_reslig[layer])
            hrese[layer] = f(hrese[layer] + s.senesce_rese[layer])
            hresp[layer] = f(hresp[layer] + s.senesce_resp[layer])
    s.harvres_reswt = hreswt
    s.harvres_reslig = hreslig
    s.harvres_rese = hrese
    s.harvres_resp = hresp
