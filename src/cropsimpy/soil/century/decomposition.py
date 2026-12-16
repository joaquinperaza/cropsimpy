"""Decomposition in the CENTURY model: the flows of carbon and nitrogen between the pools.

Each day and in each layer (the surface, layer 0, and the soil layers) the litter (``LITDEC_C``)
and the soil organic matter (``SOMDEC_C``) decompose at a rate that the soil temperature and
water content (``DECRAT_C``) and a recent tillage (``DOCULT``) modify. Part of the carbon is
respired as CO2; the rest flows to another pool, which must keep its C:N ratio (``CE_RATIO_C``):
the N that flows with the carbon is mineralized where it is more than the receiving pool needs,
and taken from the mineral N (immobilized) where it is less (``EFLOW_C``). ``IMMOBLIMIT_C``
limits the immobilization to the mineral N available, slowing down the flows that immobilize,
and adds up the changes of every pool and the mineralization and immobilization of each layer.

With P enabled, the most limiting element constrains the decomposition of C, N and P.

Fortran source: ``Soil/CENTURY_OrganicMatter/DECRAT_C.for``, ``CE_RATIO_C.for``,
``EFLOW_C.for``, ``LITDEC_C.for``, ``SOMDEC_C.for`` and ``IMMOBLIMIT_C.for``.
"""

from math import exp
from typing import TYPE_CHECKING

from cropsimpy.core.fortran import single

if TYPE_CHECKING:
    from cropsimpy.soil.century.century import Century

SRFC = 0
SOIL = 1
N = 1
NONLIG = 1
LIG = 2
RDUMMY = -99.0


def _ssum(*terms: float) -> float:
    """Add the terms from left to right in single precision, as a Fortran ``REAL`` expression."""
    total = terms[0]
    for term in terms[1:]:
        total = single(total + term)
    return total


def decrat_c(c: "Century", layer: int, st, sw) -> None:
    """The effect of the soil temperature and water on the decomposition (``DECRAT_C``).

    The surface (layer 0) takes the temperature and water of the top layer, with a lower limit
    of the water like that of the soil evaporation.
    """
    s = c.soilprop
    lay = layer
    if lay < 2:
        tfsom = 0.32 * exp(5.51 - 308.56 / (st[1] + 46.0))
    else:
        tfsom = 0.32 * exp(5.51 - 308.56 / (st[lay] + 46.0))

    tfsom = max(tfsom, 0.01)
    tfsom = min(tfsom, 2.0)

    wfsom = _water_factor(c, layer, sw)
    if c.stock_pools is not None and s.stock_water and layer > 0:
        # DEFAC is proportional to water for fixed temperature (WFSOM <= 1).
        c.stock_factor[layer] = _water_factor(c, layer, s.stock_water) / wfsom
    defac = tfsom * wfsom
    defac = max(defac, 0.0)
    defac = min(defac, 2.0)
    c.defac[lay] = defac


def _water_factor(c: "Century", lay: int, sw) -> float:
    """Water multiplier WFSOM in DECRAT_C, bounded away from zero."""
    s = c.soilprop
    dlayr, dul, ll, sat = s.dlayr, s.dul, s.ll, s.sat
    if c.iswwat == "Y":  # Compute water factor
        if lay < 2:  # Surface
            swl = sw[1]
            dull = dul[1]
            satl = sat[1]
            swef = 0.9 - 0.00038 * (dlayr[1] - 30.0) ** 2
            ad = ll[1] * swef
        else:  # Soil layers
            swl = sw[lay]
            dull = dul[lay]
            satl = sat[lay]
            ad = ll[lay]

        wfsom = (swl - ad) / (dull - ad)

        if swl > dull:
            xl = (swl - dull) / (satl - dull)
            wfsom = 1.0 - 0.5 * xl

        wfsom = max(wfsom, 0.03226)
        wfsom = min(wfsom, 1.0)
    else:  # Water not simulated
        wfsom = 1.0

    return wfsom


def ce_ratio_c(c: "Century", layer: int) -> None:
    """The C:N ratios of the material that flows into each pool in a layer (``CE_RATIO_C``).

    On the surface they follow the N concentration of the litter and of the microbial pool, in
    the soil the mineral N of the layer. The Fortran computes ``CES1`` of a soil layer three
    times; the last one counts. It also changes ``CES21S(SOIL,N)``, a parameter, as it goes.
    """
    if c.n_elems < 1:
        return
    fix = c.fix
    ces1m, ces1t, ces1x = fix.ces1m, fix.ces1t, fix.ces1x
    ces21i, ces21m, ces21t, ces21x = fix.ces21i, fix.ces21m, fix.ces21t, fix.ces21x
    ces21s = c.ces21s
    ces2li, ces2lm, ces2ls, ces2lx = fix.ces2li, fix.ces2lm, fix.ces2ls, fix.ces2lx
    ces3m, ces3t, ces3x = fix.ces3m, fix.ces3t, fix.ces3x
    ces1, ces21, ces2l, ces3 = c.ces1, c.ces21, c.ces2l, c.ces3
    dlayr = c.soilprop.dlayr
    aminrl = c.aminrl
    lay = layer

    if lay == SRFC:
        # Microbial pool of the surface, from the N concentration of the metabolic litter
        if c.metabc[SRFC] > 1.0e-5:
            fremet = c.metabe[SRFC] / (c.metabc[SRFC] * 2.5)
            if fremet >= ces1t[SRFC][N]:
                ces1[SRFC] = ces1m[SRFC][N]
            else:
                ces1s = (ces1m[SRFC][N] - ces1x[SRFC][N]) / ces1t[SRFC][N]
                ces1[SRFC] = ces1x[SRFC][N] + fremet * ces1s
                ces1[SRFC] = max(ces1[SRFC], ces1m[SRFC][N])
                ces1[SRFC] = min(ces1[SRFC], ces1x[SRFC][N])

        # ... and from that of the structural litter
        if c.strucc[SRFC] > 1.0e-5:
            frestr = c.struce[SRFC] / (c.strucc[SRFC] * 2.5)
            if frestr >= ces1t[SRFC][N]:
                ces1[SRFC] = ces1m[SRFC][N]
            else:
                ces1s = (ces1m[SRFC][N] - ces1x[SRFC][N]) / ces1t[SRFC][N]
                ces1[SRFC] = ces1x[SRFC][N] + frestr * ces1s
                ces1[SRFC] = max(ces1[SRFC], ces1m[SRFC][N])
                ces1[SRFC] = min(ces1[SRFC], ces1x[SRFC][N])

        ceadd = ces2li[SRFC][N] + ces2ls[SRFC][N] * (ces1[SRFC] - ces1m[SRFC][N])
        ces2l[SRFC] = ces1[SRFC] + ceadd
        ces2l[SRFC] = max(ces2l[SRFC], ces2lm[SRFC][N])
        ces2l[SRFC] = min(ces2l[SRFC], ces2lx[SRFC][N])

        # The flow from the microbial pool of the surface to SOM2 of the top layer
        if c.som1e[SRFC] > 1.0e-06:
            ceadd = ces21i[SRFC][N] + ces21s[SRFC][N] * (
                c.som1c[SRFC] / c.som1e[SRFC] - ces1m[SRFC][N]
            )
            ces21[SRFC] = c.som1c[SRFC] / c.som1e[SRFC] + ceadd
        ces21[SRFC] = max(ces21[SRFC], ces21m[SRFC][N])
        ces21[SRFC] = min(ces21[SRFC], ces21x[SRFC][N])
        return

    # Soil layers
    if aminrl[lay] <= 1.0e-06:
        ces1[lay] = ces1x[SOIL][N]
    elif aminrl[lay] / dlayr[lay] >= ces1t[SOIL][N] / 20.0:
        ces1[lay] = ces1m[SOIL][N]
    else:
        ces1s = -(ces1x[SOIL][N] - ces1m[SOIL][N]) / (ces1t[SOIL][N] / 20.0)
        ces1[lay] = ces1x[SOIL][N] + ces1s * aminrl[lay] / dlayr[lay]
        ces1[lay] = max(ces1[lay], ces1m[SOIL][N])
        ces1[lay] = min(ces1[lay], ces1x[SOIL][N])

    if aminrl[lay] / dlayr[lay] >= ces1t[SOIL][N] / 20.0:
        ces1[lay] = ces1m[SOIL][N]
    else:
        ces1s = -(ces1x[SOIL][N] - ces1m[SOIL][N]) / (ces1t[SOIL][N] / 20.0)
        ces1[lay] = ces1x[SOIL][N] + ces1s * aminrl[lay] / dlayr[lay]
        ces1[lay] = max(ces1[lay], ces1m[SOIL][N])
        ces1[lay] = min(ces1[lay], ces1x[SOIL][N])

    ceadd = ces2li[SOIL][N] + ces2ls[SOIL][N] * (ces1[lay] - ces1m[SOIL][N])
    ces2l[lay] = ces1[lay] + ceadd
    ces2l[lay] = max(ces2l[lay], ces2lm[SOIL][N])
    ces2l[lay] = min(ces2l[lay], ces2lx[SOIL][N])

    if aminrl[lay] <= 1.0e-06:
        ces1[lay] = ces1x[SOIL][N]
    elif (aminrl[lay] / dlayr[lay]) >= ces1t[SOIL][N]:
        ces1[lay] = ces1m[SOIL][N]
    else:
        # Not divided by the thickness of the layer, unlike the two above
        ces1s = -(ces1x[SOIL][N] - ces1m[SOIL][N]) / ces1t[SOIL][N]
        ces1[lay] = ces1x[SOIL][N] + ces1s * aminrl[lay]
        ces1[lay] = max(ces1[lay], ces1m[SOIL][N])
        ces1[lay] = min(ces1[lay], ces1x[SOIL][N])

    if aminrl[lay] <= 1.0e-06:
        ces21[lay] = ces21x[SOIL][N]
    elif aminrl[lay] / dlayr[lay] > ces21t[SOIL][N] / 20.0:
        ces21[lay] = ces21m[SOIL][N]
    else:
        ces21s[SOIL][N] = -(ces21x[SOIL][N] - ces21m[SOIL][N]) / (ces21t[SOIL][N] / 20.0)
        ces21[lay] = ces21x[SOIL][N] + ces21s[SOIL][N] * aminrl[lay] / dlayr[lay]
        ces21[lay] = max(ces21[lay], ces21m[SOIL][N])
        ces21[lay] = min(ces21[lay], ces21x[SOIL][N])

    if aminrl[lay] <= 1.0e-06:
        ces3[lay] = ces3x[SOIL][N]
    elif aminrl[lay] / dlayr[lay] > ces3t[SOIL][N] / 20.0:
        ces3[lay] = ces3m[SOIL][N]
    else:
        ces3s = -(ces3x[SOIL][N] - ces3m[SOIL][N]) / (ces3t[SOIL][N] / 20.0)
        ces3[lay] = ces3x[SOIL][N] + ces3s * aminrl[lay] / dlayr[lay]
        ces3[lay] = max(ces3[lay], ces3m[SOIL][N])
        ces3[lay] = min(ces3[lay], ces3x[SOIL][N])


def eflow_c(
    ac: float, ae: float, ceb: float, cfab: float, co2fa: float
) -> tuple[float, float, float]:
    """The N that flows with carbon from pool A to pool B (``EFLOW_C``).

    ``ac`` and ``ae`` are the carbon and the N of pool A, ``ceb`` the C:N ratio that pool B
    needs, ``cfab`` the carbon that flows and ``co2fa`` the carbon respired (-99: none counted).
    Returns the N that flows (``EFAB``), the N immobilized (``IMMOB``) and the N mineralized
    (``MINER``, with that of the carbon respired).
    """
    efab = 0.0
    efco2 = 0.0
    miner = 0.0
    immob = 0.0

    if ae < 1.0e-6 or cfab < 1.0e-6 or ac < 1.0e-6 or ceb < 1.0e-6:
        return efab, immob, miner

    efab = ae * (cfab / ac)

    if co2fa < -98.0:
        efco2 = 0.0
    else:
        efco2 = ae * (co2fa / ac)

    if ceb > 1.0e-6:
        if cfab / efab > ceb:
            immob = cfab / ceb - efab
        else:
            miner = efab - cfab / ceb
            efab = efab - miner
    else:
        immob = 0.0
        miner = 0.0

    miner = miner + efco2
    return efab, immob, miner


def litdec_c(c: "Century", layer: int) -> None:
    """The decomposition of the metabolic and structural litter of a layer (``LITDEC_C``).

    The structural litter decomposes more slowly the more lignin it has; its lignin goes to
    ``SOM2`` and the rest to the microbial pool. The C:N ratio of the lignin that goes to
    ``SOM2`` is that of a local array that the Fortran never sets (``CES2L``, zero): no N flows
    with it, and no N is mineralized from it.
    """
    n_elems = c.n_elems
    fix = c.fix
    lay = layer
    metabc, metabe, strucc, struce = c.metabc, c.metabe, c.strucc, c.struce
    frlstr = c.frlstr
    defac = c.defac

    c.cfmets1[lay] = 0.0
    c.cfstrs1[lay] = 0.0
    c.cfstrs2[lay] = 0.0

    c.co2fmet[lay] = 0.0
    c.co2fstr[lay][LIG] = 0.0
    c.co2fstr[lay][NONLIG] = 0.0

    c.efmets1[lay] = 0.0
    c.efstrs1[lay] = 0.0
    c.efstrs2[lay] = 0.0
    c.immmets1[lay] = 0.0
    c.immstrs1[lay] = 0.0
    c.immstrs2[lay] = 0.0
    c.mnrmets1[lay] = 0.0
    c.mnrstrs1[lay] = 0.0
    c.mnrstrs2[lay] = 0.0

    if c.docult[lay]:
        culmet = fix.culmetq
        culstr = fix.culstrq
    else:
        culmet = 1.0
        culstr = 1.0

    # CES2L of LITDEC_C: a local array, never set
    ces2l_local = 0.0

    if lay == SRFC and metabc[SRFC] > 1.0e-06:
        tcflow = metabc[SRFC] * defac[SRFC] * culmet * fix.decmet[SRFC]
        tcflow = min(tcflow, metabc[SRFC])
        c.co2fmet[SRFC] = tcflow * fix.co2met[SRFC]
        c.cfmets1[SRFC] = tcflow - c.co2fmet[SRFC]
        if n_elems > 0:
            c.efmets1[SRFC], c.immmets1[SRFC], c.mnrmets1[SRFC] = eflow_c(
                metabc[SRFC], metabe[SRFC], c.ces1[SRFC], c.cfmets1[SRFC], c.co2fmet[SRFC]
            )

    if lay == SRFC and strucc[SRFC] > 1.0e-06:
        tcflow = (
            strucc[SRFC]
            * defac[SRFC]
            * culstr
            * fix.decstr[SRFC]
            * exp(-fix.ligstr[SRFC] * frlstr[SRFC])
        )
        tcflow = min(tcflow, strucc[SRFC])

        c.cfstrs2[SRFC] = tcflow * frlstr[SRFC]

        if c.cfstrs2[SRFC] > frlstr[SRFC] * strucc[SRFC]:
            keepold = c.cfstrs2[SRFC]
            c.cfstrs2[SRFC] = frlstr[SRFC] * strucc[SRFC]
            c.co2fstr[SRFC][LIG] = c.cfstrs2[SRFC] * fix.co2str[SRFC][LIG]
            c.cfstrs2[SRFC] = c.cfstrs2[SRFC] - c.co2fstr[SRFC][LIG]
            tcflow = tcflow - keepold + c.cfstrs2[SRFC]
        else:
            c.co2fstr[SRFC][LIG] = c.cfstrs2[SRFC] * fix.co2str[SRFC][LIG]
            c.cfstrs2[SRFC] = c.cfstrs2[SRFC] - c.co2fstr[SRFC][LIG]

        c.cfstrs1[SRFC] = tcflow - c.cfstrs2[SRFC] - c.co2fstr[SRFC][LIG]
        c.co2fstr[SRFC][NONLIG] = c.cfstrs1[SRFC] * fix.co2str[SRFC][NONLIG]
        c.cfstrs1[SRFC] = c.cfstrs1[SRFC] - c.co2fstr[SRFC][NONLIG]

        if n_elems > 0:
            c.efstrs1[SRFC], c.immstrs1[SRFC], c.mnrstrs1[SRFC] = eflow_c(
                strucc[SRFC], struce[SRFC], c.ces1[SRFC], c.cfstrs1[SRFC],
                c.co2fstr[SRFC][NONLIG],
            )  # fmt: skip
            c.efstrs2[SRFC], c.immstrs2[SRFC], c.mnrstrs2[SRFC] = eflow_c(
                strucc[SRFC], struce[SRFC], ces2l_local, c.cfstrs2[SRFC], c.co2fstr[SRFC][LIG]
            )

    if lay != SRFC and metabc[lay] > 1.0e-06:
        tcflow = metabc[lay] * defac[lay] * fix.decmet[SOIL] * culmet
        tcflow = min(tcflow, metabc[lay])
        c.co2fmet[lay] = tcflow * fix.co2met[SOIL]
        c.cfmets1[lay] = tcflow - c.co2fmet[lay]
        if n_elems > 0:
            c.efmets1[lay], c.immmets1[lay], c.mnrmets1[lay] = eflow_c(
                metabc[lay], metabe[lay], c.ces1[lay], c.cfmets1[lay], c.co2fmet[lay]
            )

    if lay != SRFC and strucc[lay] > 1.0e-06:
        tcflow = (
            strucc[lay]
            * defac[lay]
            * fix.decstr[SOIL]
            * exp(-fix.ligstr[SOIL] * frlstr[lay])
            * culstr
        )
        tcflow = min(tcflow, strucc[lay])

        c.cfstrs2[lay] = tcflow * frlstr[lay]

        if c.cfstrs2[lay] > frlstr[lay] * strucc[lay]:
            keepold = c.cfstrs2[lay]
            c.cfstrs2[lay] = frlstr[lay] * strucc[lay]
            c.co2fstr[lay][LIG] = c.cfstrs2[lay] * fix.co2str[SOIL][LIG]
            c.cfstrs2[lay] = c.cfstrs2[lay] - c.co2fstr[lay][LIG]
            tcflow = tcflow - keepold + c.cfstrs2[lay]
        else:
            c.co2fstr[lay][LIG] = c.cfstrs2[lay] * fix.co2str[SOIL][LIG]
            c.cfstrs2[lay] = c.cfstrs2[lay] - c.co2fstr[lay][LIG]

        c.cfstrs1[lay] = tcflow - c.cfstrs2[lay] - c.co2fstr[lay][LIG]
        c.co2fstr[lay][NONLIG] = c.cfstrs1[lay] * fix.co2str[SOIL][NONLIG]
        c.cfstrs1[lay] = c.cfstrs1[lay] - c.co2fstr[lay][NONLIG]

        if n_elems > 0:
            c.efstrs1[lay], c.immstrs1[lay], c.mnrstrs1[lay] = eflow_c(
                strucc[lay], struce[lay], c.ces1[lay], c.cfstrs1[lay], c.co2fstr[lay][NONLIG]
            )
            c.efstrs2[lay], c.immstrs2[lay], c.mnrstrs2[lay] = eflow_c(
                strucc[lay], struce[lay], ces2l_local, c.cfstrs2[lay], c.co2fstr[lay][LIG]
            )


def somdec_c(c: "Century", layer: int) -> None:
    """The decomposition of the soil organic matter pools of a layer (``SOMDEC_C``).

    On the surface only the microbial pool, which goes to ``SOM2`` of the top layer; in the soil
    ``SOM1`` goes to ``SOM2`` and ``SOM3``, ``SOM2`` to ``SOM1`` and ``SOM3``, and ``SOM3`` to
    ``SOM1``. The surface takes the decomposition factor, the effect of texture and the respired
    fraction of the top layer.
    """
    n_elems = c.n_elems
    fix = c.fix
    lay = layer
    som1c, som1e = c.som1c, c.som1e
    defac = c.defac

    c.cfs1s2[lay] = 0.0
    c.co2fs1[lay] = 0.0
    if lay > SRFC:
        c.cfs1s3[lay] = 0.0
        c.cfs2s1[lay] = 0.0
        c.cfs2s3[lay] = 0.0
        c.cfs3s1[lay] = 0.0
        c.co2fs2[lay] = 0.0
        c.co2fs3[lay] = 0.0

    c.efs1s2[lay] = 0.0
    c.imms1s2[lay] = 0.0
    c.mnrs1s2[lay] = 0.0
    if lay > SRFC:
        c.efs1s3[lay] = 0.0
        c.efs2s1[lay] = 0.0
        c.efs2s3[lay] = 0.0
        c.efs3s1[lay] = 0.0
        c.imms1s3[lay] = 0.0
        c.imms2s1[lay] = 0.0
        c.imms2s3[lay] = 0.0
        c.imms3s1[lay] = 0.0
        c.mnrs1s3[lay] = 0.0
        c.mnrs2s1[lay] = 0.0
        c.mnrs2s3[lay] = 0.0
        c.mnrs3s1[lay] = 0.0

    if c.docult[lay]:
        culs1 = fix.culs1q
        culs2 = fix.culs2q
        culs3 = fix.culs3q
    else:
        culs1 = 1.0
        culs2 = 1.0
        culs3 = 1.0

    if lay == SRFC and som1c[SRFC] > 1.0e-06:
        tcflow = som1c[SRFC] * defac[1] * fix.decs1[SRFC] * culs1 * c.txs1[1]
        tcflow = min(tcflow, som1c[SRFC])
        c.co2fs1[SRFC] = tcflow * c.co2s1[1]
        c.cfs1s2[SRFC] = tcflow - c.co2fs1[SRFC]
        if n_elems > 0:
            c.efs1s2[SRFC], c.imms1s2[SRFC], c.mnrs1s2[SRFC] = eflow_c(
                som1c[SRFC], som1e[SRFC], c.ces21[SRFC], c.cfs1s2[SRFC], c.co2fs1[SRFC]
            )

    if lay != SRFC and som1c[lay] > 1.0e-06:
        tcflow = som1c[lay] * defac[lay] * fix.decs1[SOIL] * culs1 * c.txs1[lay]
        tcflow = min(tcflow, som1c[lay])
        c.co2fs1[lay] = tcflow * c.co2s1[lay]
        c.cfs1s3[lay] = tcflow * c.s1s3[lay]
        c.cfs1s2[lay] = tcflow - c.co2fs1[lay] - c.cfs1s3[lay]
        if n_elems > 0:
            c.efs1s2[lay], c.imms1s2[lay], c.mnrs1s2[lay] = eflow_c(
                som1c[lay], som1e[lay], c.ces21[lay], c.cfs1s2[lay], c.co2fs1[lay]
            )
            c.efs1s3[lay], c.imms1s3[lay], c.mnrs1s3[lay] = eflow_c(
                som1c[lay], som1e[lay], c.ces3[lay], c.cfs1s3[lay], RDUMMY
            )

    if lay != SRFC:
        som2c, som2e = c.som2c, c.som2e
        if som2c[lay] > 1.0e-06:
            tcflow = som2c[lay] * defac[lay] * fix.decs2[SOIL] * culs2
            tcflow = min(tcflow, som2c[lay])
            c.co2fs2[lay] = tcflow * fix.co2s2
            c.cfs2s3[lay] = tcflow * c.s2s3[lay]
            c.cfs2s1[lay] = tcflow - c.co2fs2[lay] - c.cfs2s3[lay]
            if n_elems > 0:
                c.efs2s1[lay], c.imms2s1[lay], c.mnrs2s1[lay] = eflow_c(
                    som2c[lay], som2e[lay], c.ces1[lay], c.cfs2s1[lay], c.co2fs2[lay]
                )
                c.efs2s3[lay], c.imms2s3[lay], c.mnrs2s3[lay] = eflow_c(
                    som2c[lay], som2e[lay], c.ces3[lay], c.cfs2s3[lay], RDUMMY
                )

        som3c, som3e = c.som3c, c.som3e
        if som3c[lay] > 1.0e-06:
            tcflow = som3c[lay] * defac[lay] * fix.decs3[SOIL] * culs3
            tcflow = min(tcflow, som3c[lay])
            c.co2fs3[lay] = tcflow * fix.co2s3
            c.cfs3s1[lay] = tcflow - c.co2fs3[lay]
            if n_elems > 0:
                c.efs3s1[lay], c.imms3s1[lay], c.mnrs3s1[lay] = eflow_c(
                    som3c[lay], som3e[lay], c.ces1[lay], c.cfs3s1[lay], c.co2fs3[lay]
                )


def immoblimit_c(c: "Century") -> None:
    """Limit the immobilization to the mineral N available and add up the changes of the pools.

    Where the flows of a layer would immobilize more N than the mineral N of the top layer
    holds (less 0.1 kg/ha), the flows that immobilize are reduced in proportion. Then the
    changes of every pool, and the mineralization (``MNR``) and immobilization (``IMM``) of each
    layer, are added up (``IMMOBLIMIT_C``).
    """
    nlayr = c.soilprop.nlayr
    n_elems = c.n_elems
    aminrl = c.aminrl
    immob, miner = c.immob, c.miner

    cfmets1, cfstrs1, cfstrs2, co2fmet, co2fstr = (
        c.cfmets1, c.cfstrs1, c.cfstrs2, c.co2fmet, c.co2fstr
    )  # fmt: skip
    efmets1, efstrs1, efstrs2 = c.efmets1, c.efstrs1, c.efstrs2
    immmets1, immstrs1, immstrs2 = c.immmets1, c.immstrs1, c.immstrs2
    mnrmets1, mnrstrs1, mnrstrs2 = c.mnrmets1, c.mnrstrs1, c.mnrstrs2
    cfs1s2, cfs1s3, cfs2s1, cfs2s3, cfs3s1 = c.cfs1s2, c.cfs1s3, c.cfs2s1, c.cfs2s3, c.cfs3s1
    co2fs1, co2fs2, co2fs3 = c.co2fs1, c.co2fs2, c.co2fs3
    efs1s2, efs1s3, efs2s1, efs2s3, efs3s1 = c.efs1s2, c.efs1s3, c.efs2s1, c.efs2s3, c.efs3s1
    imms1s2, imms1s3, imms2s1, imms2s3, imms3s1 = (
        c.imms1s2, c.imms1s3, c.imms2s1, c.imms2s3, c.imms3s1
    )  # fmt: skip
    mnrs1s2, mnrs1s3, mnrs2s1, mnrs2s3, mnrs3s1 = (
        c.mnrs1s2, c.mnrs1s3, c.mnrs2s1, c.mnrs2s3, c.mnrs3s1
    )  # fmt: skip
    dltmetabc, dltstrucc, dltligc, dltsom1c = c.dltmetabc, c.dltstrucc, c.dltligc, c.dltsom1c
    dltsom2c, dltsom3c, dltsom23c = c.dltsom2c, c.dltsom3c, c.dltsom23c
    dltmetabe, dltstruce, dltsom1e = c.dltmetabe, c.dltstruce, c.dltsom1e
    dltsom2e, dltsom3e = c.dltsom2e, c.dltsom3e
    imm, mnr = c.imm, c.mnr

    reducfactmin = [1.0] * (nlayr + 1)
    tominfom = 0.0
    tominsom = 0.0
    tominsom1 = 0.0
    tominsom2 = 0.0
    tominsom3 = 0.0
    tnimbsom = 0.0

    immsumnet = [0.0] * (nlayr + 1)
    if n_elems >= 1:
        immsumnet[SRFC] = (
            max(immmets1[SRFC] - mnrmets1[SRFC], 0.0)
            + max(immstrs1[SRFC] - mnrstrs1[SRFC] + immstrs2[SRFC] - mnrstrs2[SRFC], 0.0)
            + max(imms1s2[SRFC] - mnrs1s2[SRFC], 0.0)
        )
        for lay in range(1, nlayr + 1):
            immsumnet[lay] = (
                max(immmets1[lay] - mnrmets1[lay], 0.0)
                + max(immstrs1[lay] - mnrstrs1[lay] + immstrs2[lay] - mnrstrs2[lay], 0.0)
                + max(imms1s2[lay] - mnrs1s2[lay] + imms1s3[lay] - mnrs1s3[lay], 0.0)
                + max(imms2s1[lay] - mnrs2s1[lay] + imms2s3[lay] - mnrs2s3[lay], 0.0)
                + max(imms3s1[lay] - mnrs3s1[lay], 0.0)
            )

    # The SRFC layer is not needed: it uses the mineral N of layer 1.
    for lay in range(1, nlayr + 1):
        reducfact = 1.0
        if n_elems >= 1:
            xmin = 0.1
            if lay == 1:
                net_immob = immsumnet[SRFC] + immsumnet[1]
            else:
                net_immob = immsumnet[lay]
            # The mineral N of the top layer, whatever the layer
            avail_min = max(0.0, aminrl[1] - xmin)
            if net_immob > avail_min and net_immob > 1.0e-7:
                reducfact = avail_min / net_immob
            else:
                reducfact = 1.0
            reducfact = max(reducfact, 0.0)
            reducfact = min(reducfact, 1.0)
        reducfactmin[lay] = reducfact
    limit_p = False
    pflows = []
    if n_elems > 1:
        from cropsimpy.soil.century.phosphorus import PFlows

        pflows = [PFlows(c, layer) for layer in range(nlayr + 1)]
        available_p = max(0.0, c.aminrl_p[1])
        for lay in range(1, nlayr + 1):
            demand = pflows[lay].demand
            if lay == 1:
                demand += pflows[SRFC].demand
            fraction = available_p / demand if demand > max(1.0e-7, available_p) else 1.0
            # LIM_EL is scalar in DSSAT: the last layer chooses the element for all.
            limit_p = fraction < reducfactmin[lay]
            if limit_p:
                reducfactmin[lay] = fraction

    for lay in range(nlayr + 1):
        if pflows:
            pf = pflows[lay]
        if lay == SRFC and reducfactmin[1] < 1.0:
            factor = reducfactmin[1]
            net = pf.met.net if limit_p else (immmets1[SRFC] - mnrmets1[SRFC])
            if net > 0.0:
                if pflows:
                    pf.met.reduce(factor)
                cfmets1[SRFC] = cfmets1[SRFC] * factor
                co2fmet[SRFC] = co2fmet[SRFC] * factor
                efmets1[SRFC] = efmets1[SRFC] * factor
                immmets1[SRFC] = immmets1[SRFC] * factor
                mnrmets1[SRFC] = mnrmets1[SRFC] * factor

            net = (
                pf.struct.net + pf.lignin.net
                if limit_p
                else (immstrs1[SRFC] - mnrstrs1[SRFC] + immstrs2[SRFC] - mnrstrs2[SRFC])
            )
            if net > 0.0:
                if pflows:
                    pf.reduce_structural(factor, lay)
                cfstrs1[SRFC] = cfstrs1[SRFC] * factor
                cfstrs2[SRFC] = cfstrs2[SRFC] * factor
                co2fstr[SRFC][NONLIG] = co2fstr[SRFC][NONLIG] * factor
                co2fstr[SRFC][LIG] = co2fstr[SRFC][LIG] * factor
                efstrs1[SRFC] = efstrs1[SRFC] * factor
                efstrs2[SRFC] = efstrs2[SRFC] * factor
                immstrs1[SRFC] = immstrs1[SRFC] * factor
                immstrs2[SRFC] = immstrs2[SRFC] * factor
                mnrstrs1[SRFC] = mnrstrs1[SRFC] * factor
                mnrstrs2[SRFC] = mnrstrs2[SRFC] * factor

            net = pf.to_stable.net if limit_p else (imms1s2[SRFC] - mnrs1s2[SRFC])
            if net > 0.0:
                if pflows:
                    pf.to_stable.reduce(factor)
                cfs1s2[SRFC] = cfs1s2[SRFC] * factor
                co2fs1[SRFC] = co2fs1[SRFC] * factor
                efs1s2[SRFC] = efs1s2[SRFC] * factor
                imms1s2[SRFC] = imms1s2[SRFC] * factor
                mnrs1s2[SRFC] = mnrs1s2[SRFC] * factor

        elif lay != SRFC and reducfactmin[lay] < 1.0:
            factor = reducfactmin[lay]
            net = pf.met.net if limit_p else (immmets1[lay] - mnrmets1[lay])
            if net > 0.0:
                if pflows:
                    pf.met.reduce(factor)
                cfmets1[lay] = cfmets1[lay] * factor
                co2fmet[lay] = co2fmet[lay] * factor
                efmets1[lay] = efmets1[lay] * factor
                immmets1[lay] = immmets1[lay] * factor
                mnrmets1[lay] = mnrmets1[lay] * factor

            net = (
                pf.struct.net + pf.lignin.net
                if limit_p
                else (immstrs1[lay] - mnrstrs1[lay] + immstrs2[lay] - mnrstrs2[lay])
            )
            if net > 0.0:
                if pflows:
                    pf.reduce_structural(factor, lay)
                cfstrs1[lay] = cfstrs1[lay] * factor
                cfstrs2[lay] = cfstrs2[lay] * factor
                co2fstr[lay][NONLIG] = co2fstr[lay][NONLIG] * factor
                co2fstr[lay][LIG] = co2fstr[lay][LIG] * factor
                efstrs1[lay] = efstrs1[lay] * factor
                immstrs1[lay] = immstrs1[lay] * factor
                mnrstrs1[lay] = mnrstrs1[lay] * factor
                efstrs2[lay] = efstrs2[lay] * factor
                immstrs2[lay] = immstrs2[lay] * factor
                mnrstrs2[lay] = mnrstrs2[lay] * factor

            net = (
                pf.to_stable.net
                if limit_p
                else (imms1s2[lay] - mnrs1s2[lay] + imms1s3[lay] - mnrs1s3[lay])
            )
            if net > 0.0:
                if pflows:
                    pf.to_stable.reduce(factor)
                cfs1s2[lay] = cfs1s2[lay] * factor
                cfs1s3[lay] = cfs1s3[lay] * factor
                co2fs1[lay] = co2fs1[lay] * factor
                efs1s2[lay] = efs1s2[lay] * factor
                imms1s2[lay] = imms1s2[lay] * factor
                mnrs1s2[lay] = mnrs1s2[lay] * factor
                efs1s3[lay] = efs1s3[lay] * factor
                imms1s3[lay] = imms1s3[lay] * factor
                mnrs1s3[lay] = mnrs1s3[lay] * factor

            net = (
                pf.to_microbes.net
                if limit_p
                else (imms2s1[lay] - mnrs2s1[lay] + imms2s3[lay] - mnrs2s3[lay])
            )
            if net > 0.0:
                if pflows:
                    pf.to_microbes.reduce(factor)
                cfs2s1[lay] = cfs2s1[lay] * factor
                cfs2s3[lay] = cfs2s3[lay] * factor
                co2fs2[lay] = co2fs2[lay] * factor
                efs2s1[lay] = efs2s1[lay] * factor
                imms2s1[lay] = imms2s1[lay] * factor
                mnrs2s1[lay] = mnrs2s1[lay] * factor
                efs2s3[lay] = efs2s3[lay] * factor
                imms2s3[lay] = imms2s3[lay] * factor
                mnrs2s3[lay] = mnrs2s3[lay] * factor

            if not limit_p and imms3s1[lay] - mnrs3s1[lay] > 0.0:
                cfs3s1[lay] = cfs3s1[lay] * factor
                co2fs3[lay] = co2fs3[lay] * factor
                efs3s1[lay] = efs3s1[lay] * factor
                imms3s1[lay] = imms3s1[lay] * factor
                mnrs3s1[lay] = mnrs3s1[lay] * factor

        if pflows:
            pf.changes(c, lay, pflows[SRFC])
        dltmetabc[lay] = _ssum(dltmetabc[lay], -cfmets1[lay], -co2fmet[lay])
        dltstrucc[lay] = _ssum(
            dltstrucc[lay],
            -cfstrs1[lay],
            -cfstrs2[lay],
            -co2fstr[lay][NONLIG],
            -co2fstr[lay][LIG],
        )
        dltligc[lay] = _ssum(dltligc[lay], -cfstrs2[lay], -co2fstr[lay][LIG])
        dltmetabe[lay] = _ssum(dltmetabe[lay], -efmets1[lay], -mnrmets1[lay])
        dltstruce[lay] = _ssum(
            dltstruce[lay],
            -efstrs1[lay],
            -efstrs2[lay],
            -mnrstrs1[lay],
            -mnrstrs2[lay],
        )

        if lay == SRFC:
            dltsom1c[SRFC] = _ssum(
                dltsom1c[SRFC],
                cfmets1[SRFC],
                cfstrs1[SRFC],
                -cfs1s2[SRFC],
                -co2fs1[SRFC],
            )
            dltsom1e[SRFC] = _ssum(
                dltsom1e[SRFC],
                efmets1[SRFC],
                efstrs1[SRFC],
                -efs1s2[SRFC],
                -mnrs1s2[SRFC],
                immmets1[SRFC],
                immstrs1[SRFC],
            )
        else:
            dltsom1c[lay] = _ssum(
                dltsom1c[lay],
                cfmets1[lay],
                cfstrs1[lay],
                -cfs1s2[lay],
                -cfs1s3[lay],
                -co2fs1[lay],
                cfs2s1[lay],
                cfs3s1[lay],
            )
            dltsom1e[lay] = _ssum(
                dltsom1e[lay],
                efmets1[lay],
                efstrs1[lay],
                -efs1s2[lay],
                -efs1s3[lay],
                efs2s1[lay],
                efs3s1[lay],
                -mnrs1s2[lay],
                -mnrs1s3[lay],
                immmets1[lay],
                immstrs1[lay],
                imms2s1[lay],
                imms3s1[lay],
            )
            if lay == 1:
                dltsom2c[lay] = _ssum(
                    dltsom2c[lay],
                    cfstrs2[SRFC],
                    cfstrs2[lay],
                    cfs1s2[SRFC],
                    cfs1s2[lay],
                    -cfs2s1[lay],
                    -cfs2s3[lay],
                    -co2fs2[lay],
                )
                dltsom2e[1] = _ssum(
                    dltsom2e[1],
                    efstrs2[SRFC],
                    efstrs2[1],
                    efs1s2[SRFC],
                    efs1s2[1],
                    -efs2s1[1],
                    -efs2s3[1],
                    -mnrs2s1[1],
                    -mnrs2s3[1],
                    immstrs2[SRFC],
                    immstrs2[1],
                    imms1s2[SRFC],
                    imms1s2[1],
                )
            else:
                dltsom2c[lay] = _ssum(
                    dltsom2c[lay],
                    cfstrs2[lay],
                    cfs1s2[lay],
                    -cfs2s1[lay],
                    -cfs2s3[lay],
                    -co2fs2[lay],
                )
                dltsom2e[lay] = _ssum(
                    dltsom2e[lay],
                    efstrs2[lay],
                    efs1s2[lay],
                    -efs2s1[lay],
                    -efs2s3[lay],
                    -mnrs2s1[lay],
                    -mnrs2s3[lay],
                    immstrs2[lay],
                    imms1s2[lay],
                )
            dltsom3c[lay] = _ssum(
                dltsom3c[lay],
                cfs1s3[lay],
                cfs2s3[lay],
                -cfs3s1[lay],
                -co2fs3[lay],
            )
            dltsom3e[lay] = _ssum(
                dltsom3e[lay],
                efs1s3[lay],
                efs2s3[lay],
                -efs3s1[lay],
                -mnrs3s1[lay],
                imms1s3[lay],
                imms2s3[lay],
            )
            dltsom23c[lay] = _ssum(dltsom2c[lay], dltsom3c[lay])

        if lay == SRFC:
            mnr[SRFC] = miner[SRFC] + mnrmets1[SRFC] + mnrstrs1[SRFC] + mnrstrs2[SRFC]
            mnr[SRFC] = mnr[SRFC] + mnrs1s2[SRFC]
            tominfom = tominfom + mnrmets1[SRFC] + mnrstrs1[SRFC] + mnrstrs2[SRFC]
            tominsom1 = tominsom1 + mnrs1s2[SRFC]
            imm[SRFC] = immob[SRFC] + immmets1[SRFC] + immstrs1[SRFC] + immstrs2[SRFC]
            imm[SRFC] = imm[SRFC] + imms1s2[SRFC]
            tnimbsom = tnimbsom + immmets1[SRFC] + immstrs1[SRFC] + immstrs2[SRFC] + imms1s2[SRFC]
        else:
            mnr[lay] = (
                miner[lay]
                + mnrmets1[lay]
                + mnrstrs1[lay]
                + mnrstrs2[lay]
                + mnrs1s2[lay]
                + mnrs1s3[lay]
                + mnrs2s1[lay]
                + mnrs2s3[lay]
                + mnrs3s1[lay]
            )
            tominfom = tominfom + mnrmets1[lay] + mnrstrs1[lay] + mnrstrs2[lay]
            tominsom1 = tominsom1 + mnrs1s2[lay] + mnrs1s3[lay]
            tominsom2 = tominsom2 + mnrs2s1[lay] + mnrs2s3[lay]
            tominsom3 = tominsom3 + mnrs3s1[lay]
            imm[lay] = (
                immob[lay]
                + immmets1[lay]
                + immstrs1[lay]
                + immstrs2[lay]
                + imms1s2[lay]
                + imms1s3[lay]
                + imms2s1[lay]
                + imms2s3[lay]
                + imms3s1[lay]
            )
            tnimbsom = (
                tnimbsom
                + immmets1[lay]
                + immstrs1[lay]
                + immstrs2[lay]
                + imms1s2[lay]
                + imms2s1[lay]
                + imms1s3[lay]
                + imms2s3[lay]
            )

    tominsom = tominsom + tominsom1 + tominsom2 + tominsom3

    # PUT('ORGC', ...): read by the crop models CSCAS, CSYCA and CSCRP
    c.tominfom = tominfom
    c.tominsom = tominsom
    c.tominsom1 = tominsom1
    c.tominsom2 = tominsom2
    c.tominsom3 = tominsom3
    c.tnimbsom = tnimbsom
