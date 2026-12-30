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

from typing import TYPE_CHECKING

from cropsimpy.core import precision
from cropsimpy.core.acceleration import native
from cropsimpy.core.fortran import single
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel

if TYPE_CHECKING:
    from cropsimpy.soil.century.century import Century

SRFC = 0
SOIL = 1
N = 1
NONLIG = 1
LIG = 2
RDUMMY = -99.0
REAL_MAX = 3.4028234663852886e38  # The largest REAL


def _ssum(*terms: float) -> float:
    """Add the terms from left to right in single precision, as a Fortran ``REAL`` expression."""
    total = terms[0]
    for term in terms[1:]:
        total = single(total + term)
    return total


_ssum_python = _ssum
if native is not None:
    _ssum = native.sum_real


@soil_kernel
def decrat_c(c: "Century", layer: int, st, sw) -> None:
    """The effect of the soil temperature and water on the decomposition (``DECRAT_C``).

    The surface (layer 0) takes the temperature and water of the top layer, with a lower limit
    of the water like that of the soil evaporation.
    """
    s = c.soilprop
    lay = layer
    if r32(r32(st[1 if lay < 2 else lay]) + 46.0) == 0.0:
        raise FloatingPointError(
            "DECRAT_C: division by zero with a soil temperature of -46 degrees C: DSSAT-CSM "
            "stops with a floating point exception"
        )
    if r32(lay) < 2:
        tfsom = r32(
            r32(0.32) * precision.exp(r32(r32(5.51) - r32(r32(308.56) / r32(r32(st[1]) + 46.0))))
        )
    else:
        tfsom = r32(
            r32(0.32) * precision.exp(r32(r32(5.51) - r32(r32(308.56) / r32(r32(st[lay]) + 46.0))))
        )
    if tfsom > REAL_MAX:
        # A soil between -49.7 and -46 degrees, which the hourly energy balance (EVAPO = Z) can
        # leave when it diverges: the exponential overflows a REAL and DSSAT-CSM, compiled to
        # trap it, stops here, before the energy balance of the day.
        raise FloatingPointError(
            "DECRAT_C: the temperature factor of the decomposition overflows with a soil "
            "temperature between -49.7 and -46 degrees C: DSSAT-CSM stops with a floating "
            "point exception"
        )

    tfsom = r32(max(r32(tfsom), r32(0.01)))
    tfsom = r32(min(r32(tfsom), 2.0))

    wfsom = _water_factor(c, layer, sw)
    if c.stock_pools is not None and s.stock_water and (r32(layer) > 0):
        # DEFAC is proportional to water for fixed temperature (WFSOM <= 1).
        c.stock_factor[layer] = r32(r32(_water_factor(c, layer, s.stock_water)) / r32(wfsom))
    defac = r32(r32(tfsom) * r32(wfsom))
    defac = r32(max(r32(defac), 0.0))
    defac = r32(min(r32(defac), 2.0))
    c.defac[lay] = defac


@soil_kernel
def _water_factor(c: "Century", lay: int, sw) -> float:
    """Water multiplier WFSOM in DECRAT_C, bounded away from zero."""
    s = c.soilprop
    dlayr, dul, ll, sat = s.dlayr, s.dul, s.ll, s.sat
    if c.iswwat == "Y":  # Compute water factor
        if r32(lay) < 2:  # Surface
            swl = sw[1]
            dull = dul[1]
            satl = sat[1]
            swef = r32(r32(0.9) - r32(r32(0.00038) * precision.power(r32(r32(dlayr[1]) - 30.0), 2)))
            ad = r32(r32(ll[1]) * r32(swef))
        else:  # Soil layers
            swl = sw[lay]
            dull = dul[lay]
            satl = sat[lay]
            ad = ll[lay]

        wfsom = r32(r32(r32(swl) - r32(ad)) / r32(r32(dull) - r32(ad)))

        if r32(swl) > r32(dull):
            xl = r32(r32(r32(swl) - r32(dull)) / r32(r32(satl) - r32(dull)))
            wfsom = r32(1.0 - r32(0.5 * r32(xl)))

        wfsom = r32(max(r32(wfsom), r32(0.03226)))
        wfsom = r32(min(r32(wfsom), 1.0))
    else:  # Water not simulated
        wfsom = 1.0

    return wfsom


@soil_kernel
def ce_ratio_c(c: "Century", layer: int) -> None:
    """The C:N ratios of the material that flows into each pool in a layer (``CE_RATIO_C``).

    On the surface they follow the N concentration of the litter and of the microbial pool, in
    the soil the mineral N of the layer. The Fortran computes ``CES1`` of a soil layer three
    times; the last one counts. It also changes ``CES21S(SOIL,N)``, a parameter, as it goes.
    """
    if r32(c.n_elems) < 1:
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

    if r32(lay) == r32(SRFC):
        # Microbial pool of the surface, from the N concentration of the metabolic litter
        if r32(c.metabc[SRFC]) > r32(1e-05):
            fremet = r32(r32(c.metabe[SRFC]) / r32(r32(c.metabc[SRFC]) * 2.5))
            if r32(fremet) >= r32(ces1t[SRFC][N]):
                ces1[SRFC] = ces1m[SRFC][N]
            else:
                ces1s = r32(r32(r32(ces1m[SRFC][N]) - r32(ces1x[SRFC][N])) / r32(ces1t[SRFC][N]))
                ces1[SRFC] = r32(r32(ces1x[SRFC][N]) + r32(r32(fremet) * r32(ces1s)))
                ces1[SRFC] = r32(max(r32(ces1[SRFC]), r32(ces1m[SRFC][N])))
                ces1[SRFC] = r32(min(r32(ces1[SRFC]), r32(ces1x[SRFC][N])))

        # ... and from that of the structural litter
        if r32(c.strucc[SRFC]) > r32(1e-05):
            frestr = r32(r32(c.struce[SRFC]) / r32(r32(c.strucc[SRFC]) * 2.5))
            if r32(frestr) >= r32(ces1t[SRFC][N]):
                ces1[SRFC] = ces1m[SRFC][N]
            else:
                ces1s = r32(r32(r32(ces1m[SRFC][N]) - r32(ces1x[SRFC][N])) / r32(ces1t[SRFC][N]))
                ces1[SRFC] = r32(r32(ces1x[SRFC][N]) + r32(r32(frestr) * r32(ces1s)))
                ces1[SRFC] = r32(max(r32(ces1[SRFC]), r32(ces1m[SRFC][N])))
                ces1[SRFC] = r32(min(r32(ces1[SRFC]), r32(ces1x[SRFC][N])))

        ceadd = r32(
            r32(ces2li[SRFC][N])
            + r32(r32(ces2ls[SRFC][N]) * r32(r32(ces1[SRFC]) - r32(ces1m[SRFC][N])))
        )
        ces2l[SRFC] = r32(r32(ces1[SRFC]) + r32(ceadd))
        ces2l[SRFC] = r32(max(r32(ces2l[SRFC]), r32(ces2lm[SRFC][N])))
        ces2l[SRFC] = r32(min(r32(ces2l[SRFC]), r32(ces2lx[SRFC][N])))

        # The flow from the microbial pool of the surface to SOM2 of the top layer
        if r32(c.som1e[SRFC]) > r32(1e-06):
            ceadd = r32(
                r32(ces21i[SRFC][N])
                + r32(
                    r32(ces21s[SRFC][N])
                    * r32(r32(r32(c.som1c[SRFC]) / r32(c.som1e[SRFC])) - r32(ces1m[SRFC][N]))
                )
            )
            ces21[SRFC] = r32(r32(r32(c.som1c[SRFC]) / r32(c.som1e[SRFC])) + r32(ceadd))
        ces21[SRFC] = r32(max(r32(ces21[SRFC]), r32(ces21m[SRFC][N])))
        ces21[SRFC] = r32(min(r32(ces21[SRFC]), r32(ces21x[SRFC][N])))
        return

    # Soil layers
    if r32(aminrl[lay]) <= r32(1e-06):
        ces1[lay] = ces1x[SOIL][N]
    elif r32(r32(aminrl[lay]) / r32(dlayr[lay])) >= r32(r32(ces1t[SOIL][N]) / 20.0):
        ces1[lay] = ces1m[SOIL][N]
    else:
        ces1s = r32(
            r32(-r32(r32(ces1x[SOIL][N]) - r32(ces1m[SOIL][N]))) / r32(r32(ces1t[SOIL][N]) / 20.0)
        )
        ces1[lay] = r32(
            r32(ces1x[SOIL][N]) + r32(r32(r32(ces1s) * r32(aminrl[lay])) / r32(dlayr[lay]))
        )
        ces1[lay] = r32(max(r32(ces1[lay]), r32(ces1m[SOIL][N])))
        ces1[lay] = r32(min(r32(ces1[lay]), r32(ces1x[SOIL][N])))

    if r32(r32(aminrl[lay]) / r32(dlayr[lay])) >= r32(r32(ces1t[SOIL][N]) / 20.0):
        ces1[lay] = ces1m[SOIL][N]
    else:
        ces1s = r32(
            r32(-r32(r32(ces1x[SOIL][N]) - r32(ces1m[SOIL][N]))) / r32(r32(ces1t[SOIL][N]) / 20.0)
        )
        ces1[lay] = r32(
            r32(ces1x[SOIL][N]) + r32(r32(r32(ces1s) * r32(aminrl[lay])) / r32(dlayr[lay]))
        )
        ces1[lay] = r32(max(r32(ces1[lay]), r32(ces1m[SOIL][N])))
        ces1[lay] = r32(min(r32(ces1[lay]), r32(ces1x[SOIL][N])))

    ceadd = r32(
        r32(ces2li[SOIL][N]) + r32(r32(ces2ls[SOIL][N]) * r32(r32(ces1[lay]) - r32(ces1m[SOIL][N])))
    )
    ces2l[lay] = r32(r32(ces1[lay]) + r32(ceadd))
    ces2l[lay] = r32(max(r32(ces2l[lay]), r32(ces2lm[SOIL][N])))
    ces2l[lay] = r32(min(r32(ces2l[lay]), r32(ces2lx[SOIL][N])))

    if r32(aminrl[lay]) <= r32(1e-06):
        ces1[lay] = ces1x[SOIL][N]
    elif r32(r32(aminrl[lay]) / r32(dlayr[lay])) >= r32(ces1t[SOIL][N]):
        ces1[lay] = ces1m[SOIL][N]
    else:
        # Not divided by the thickness of the layer, unlike the two above
        ces1s = r32(r32(-r32(r32(ces1x[SOIL][N]) - r32(ces1m[SOIL][N]))) / r32(ces1t[SOIL][N]))
        ces1[lay] = r32(r32(ces1x[SOIL][N]) + r32(r32(ces1s) * r32(aminrl[lay])))
        ces1[lay] = r32(max(r32(ces1[lay]), r32(ces1m[SOIL][N])))
        ces1[lay] = r32(min(r32(ces1[lay]), r32(ces1x[SOIL][N])))

    if r32(aminrl[lay]) <= r32(1e-06):
        ces21[lay] = ces21x[SOIL][N]
    elif r32(r32(aminrl[lay]) / r32(dlayr[lay])) > r32(r32(ces21t[SOIL][N]) / 20.0):
        ces21[lay] = ces21m[SOIL][N]
    else:
        ces21s[SOIL][N] = r32(
            r32(-r32(r32(ces21x[SOIL][N]) - r32(ces21m[SOIL][N])))
            / r32(r32(ces21t[SOIL][N]) / 20.0)
        )
        ces21[lay] = r32(
            r32(ces21x[SOIL][N])
            + r32(r32(r32(ces21s[SOIL][N]) * r32(aminrl[lay])) / r32(dlayr[lay]))
        )
        ces21[lay] = r32(max(r32(ces21[lay]), r32(ces21m[SOIL][N])))
        ces21[lay] = r32(min(r32(ces21[lay]), r32(ces21x[SOIL][N])))

    if r32(aminrl[lay]) <= r32(1e-06):
        ces3[lay] = ces3x[SOIL][N]
    elif r32(r32(aminrl[lay]) / r32(dlayr[lay])) > r32(r32(ces3t[SOIL][N]) / 20.0):
        ces3[lay] = ces3m[SOIL][N]
    else:
        ces3s = r32(
            r32(-r32(r32(ces3x[SOIL][N]) - r32(ces3m[SOIL][N]))) / r32(r32(ces3t[SOIL][N]) / 20.0)
        )
        ces3[lay] = r32(
            r32(ces3x[SOIL][N]) + r32(r32(r32(ces3s) * r32(aminrl[lay])) / r32(dlayr[lay]))
        )
        ces3[lay] = r32(max(r32(ces3[lay]), r32(ces3m[SOIL][N])))
        ces3[lay] = r32(min(r32(ces3[lay]), r32(ces3x[SOIL][N])))


@soil_kernel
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

    if (
        r32(ae) < r32(1e-06)
        or r32(cfab) < r32(1e-06)
        or r32(ac) < r32(1e-06)
        or (r32(ceb) < r32(1e-06))
    ):
        return efab, immob, miner

    efab = r32(r32(ae) * r32(r32(cfab) / r32(ac)))

    if r32(co2fa) < r32(-98.0):
        efco2 = 0.0
    else:
        efco2 = r32(r32(ae) * r32(r32(co2fa) / r32(ac)))

    if r32(ceb) > r32(1e-06):
        if r32(r32(cfab) / r32(efab)) > r32(ceb):
            immob = r32(r32(r32(cfab) / r32(ceb)) - r32(efab))
        else:
            miner = r32(r32(efab) - r32(r32(cfab) / r32(ceb)))
            efab = r32(r32(efab) - r32(miner))
    else:
        immob = 0.0
        miner = 0.0

    miner = r32(r32(miner) + r32(efco2))
    return efab, immob, miner


@soil_kernel
def litdec_c(c: "Century", layer: int) -> None:
    """The decomposition of the metabolic and structural litter of a layer (``LITDEC_C``).

    The structural litter decomposes more slowly the more lignin it has; its lignin goes to
    ``SOM2`` and the rest to the microbial pool. The C:N ratio of the lignin that goes to
    ``SOM2`` is that of a local array that the Fortran never sets (``CES2L``, zero): no N flows
    with it, and no N is mineralized from it.
    """
    flow = native.eflow_real if native is not None and precision.crop_real() else eflow_c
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

    if r32(lay) == r32(SRFC) and r32(metabc[SRFC]) > r32(1e-06):
        tcflow = r32(
            r32(r32(r32(metabc[SRFC]) * r32(defac[SRFC])) * r32(culmet)) * r32(fix.decmet[SRFC])
        )
        tcflow = r32(min(r32(tcflow), r32(metabc[SRFC])))
        c.co2fmet[SRFC] = r32(r32(tcflow) * r32(fix.co2met[SRFC]))
        c.cfmets1[SRFC] = r32(r32(tcflow) - r32(c.co2fmet[SRFC]))
        if r32(n_elems) > 0:
            c.efmets1[SRFC], c.immmets1[SRFC], c.mnrmets1[SRFC] = flow(
                metabc[SRFC], metabe[SRFC], c.ces1[SRFC], c.cfmets1[SRFC], c.co2fmet[SRFC]
            )

    if r32(lay) == r32(SRFC) and r32(strucc[SRFC]) > r32(1e-06):
        tcflow = r32(
            r32(
                r32(r32(r32(strucc[SRFC]) * r32(defac[SRFC])) * r32(culstr)) * r32(fix.decstr[SRFC])
            )
            * precision.exp(r32(r32(-fix.ligstr[SRFC]) * r32(frlstr[SRFC])))
        )
        tcflow = r32(min(r32(tcflow), r32(strucc[SRFC])))

        c.cfstrs2[SRFC] = r32(r32(tcflow) * r32(frlstr[SRFC]))

        if r32(c.cfstrs2[SRFC]) > r32(r32(frlstr[SRFC]) * r32(strucc[SRFC])):
            keepold = c.cfstrs2[SRFC]
            c.cfstrs2[SRFC] = r32(r32(frlstr[SRFC]) * r32(strucc[SRFC]))
            c.co2fstr[SRFC][LIG] = r32(r32(c.cfstrs2[SRFC]) * r32(fix.co2str[SRFC][LIG]))
            c.cfstrs2[SRFC] = r32(r32(c.cfstrs2[SRFC]) - r32(c.co2fstr[SRFC][LIG]))
            tcflow = r32(r32(r32(tcflow) - r32(keepold)) + r32(c.cfstrs2[SRFC]))
        else:
            c.co2fstr[SRFC][LIG] = r32(r32(c.cfstrs2[SRFC]) * r32(fix.co2str[SRFC][LIG]))
            c.cfstrs2[SRFC] = r32(r32(c.cfstrs2[SRFC]) - r32(c.co2fstr[SRFC][LIG]))

        c.cfstrs1[SRFC] = r32(r32(r32(tcflow) - r32(c.cfstrs2[SRFC])) - r32(c.co2fstr[SRFC][LIG]))
        c.co2fstr[SRFC][NONLIG] = r32(r32(c.cfstrs1[SRFC]) * r32(fix.co2str[SRFC][NONLIG]))
        c.cfstrs1[SRFC] = r32(r32(c.cfstrs1[SRFC]) - r32(c.co2fstr[SRFC][NONLIG]))

        if r32(n_elems) > 0:
            c.efstrs1[SRFC], c.immstrs1[SRFC], c.mnrstrs1[SRFC] = flow(
                strucc[SRFC], struce[SRFC], c.ces1[SRFC], c.cfstrs1[SRFC],
                c.co2fstr[SRFC][NONLIG],
            )  # fmt: skip
            c.efstrs2[SRFC], c.immstrs2[SRFC], c.mnrstrs2[SRFC] = flow(
                strucc[SRFC], struce[SRFC], ces2l_local, c.cfstrs2[SRFC], c.co2fstr[SRFC][LIG]
            )

    if r32(lay) != r32(SRFC) and r32(metabc[lay]) > r32(1e-06):
        tcflow = r32(
            r32(r32(r32(metabc[lay]) * r32(defac[lay])) * r32(fix.decmet[SOIL])) * r32(culmet)
        )
        tcflow = r32(min(r32(tcflow), r32(metabc[lay])))
        c.co2fmet[lay] = r32(r32(tcflow) * r32(fix.co2met[SOIL]))
        c.cfmets1[lay] = r32(r32(tcflow) - r32(c.co2fmet[lay]))
        if r32(n_elems) > 0:
            c.efmets1[lay], c.immmets1[lay], c.mnrmets1[lay] = flow(
                metabc[lay], metabe[lay], c.ces1[lay], c.cfmets1[lay], c.co2fmet[lay]
            )

    if r32(lay) != r32(SRFC) and r32(strucc[lay]) > r32(1e-06):
        tcflow = r32(
            r32(
                r32(r32(r32(strucc[lay]) * r32(defac[lay])) * r32(fix.decstr[SOIL]))
                * precision.exp(r32(r32(-fix.ligstr[SOIL]) * r32(frlstr[lay])))
            )
            * r32(culstr)
        )
        tcflow = r32(min(r32(tcflow), r32(strucc[lay])))

        c.cfstrs2[lay] = r32(r32(tcflow) * r32(frlstr[lay]))

        if r32(c.cfstrs2[lay]) > r32(r32(frlstr[lay]) * r32(strucc[lay])):
            keepold = c.cfstrs2[lay]
            c.cfstrs2[lay] = r32(r32(frlstr[lay]) * r32(strucc[lay]))
            c.co2fstr[lay][LIG] = r32(r32(c.cfstrs2[lay]) * r32(fix.co2str[SOIL][LIG]))
            c.cfstrs2[lay] = r32(r32(c.cfstrs2[lay]) - r32(c.co2fstr[lay][LIG]))
            tcflow = r32(r32(r32(tcflow) - r32(keepold)) + r32(c.cfstrs2[lay]))
        else:
            c.co2fstr[lay][LIG] = r32(r32(c.cfstrs2[lay]) * r32(fix.co2str[SOIL][LIG]))
            c.cfstrs2[lay] = r32(r32(c.cfstrs2[lay]) - r32(c.co2fstr[lay][LIG]))

        c.cfstrs1[lay] = r32(r32(r32(tcflow) - r32(c.cfstrs2[lay])) - r32(c.co2fstr[lay][LIG]))
        c.co2fstr[lay][NONLIG] = r32(r32(c.cfstrs1[lay]) * r32(fix.co2str[SOIL][NONLIG]))
        c.cfstrs1[lay] = r32(r32(c.cfstrs1[lay]) - r32(c.co2fstr[lay][NONLIG]))

        if r32(n_elems) > 0:
            c.efstrs1[lay], c.immstrs1[lay], c.mnrstrs1[lay] = flow(
                strucc[lay], struce[lay], c.ces1[lay], c.cfstrs1[lay], c.co2fstr[lay][NONLIG]
            )
            c.efstrs2[lay], c.immstrs2[lay], c.mnrstrs2[lay] = flow(
                strucc[lay], struce[lay], ces2l_local, c.cfstrs2[lay], c.co2fstr[lay][LIG]
            )


@soil_kernel
def somdec_c(c: "Century", layer: int) -> None:
    """The decomposition of the soil organic matter pools of a layer (``SOMDEC_C``).

    On the surface only the microbial pool, which goes to ``SOM2`` of the top layer; in the soil
    ``SOM1`` goes to ``SOM2`` and ``SOM3``, ``SOM2`` to ``SOM1`` and ``SOM3``, and ``SOM3`` to
    ``SOM1``. The surface takes the decomposition factor, the effect of texture and the respired
    fraction of the top layer.
    """
    flow = native.eflow_real if native is not None and precision.crop_real() else eflow_c
    n_elems = c.n_elems
    fix = c.fix
    lay = layer
    som1c, som1e = c.som1c, c.som1e
    defac = c.defac

    c.cfs1s2[lay] = 0.0
    c.co2fs1[lay] = 0.0
    if r32(lay) > r32(SRFC):
        c.cfs1s3[lay] = 0.0
        c.cfs2s1[lay] = 0.0
        c.cfs2s3[lay] = 0.0
        c.cfs3s1[lay] = 0.0
        c.co2fs2[lay] = 0.0
        c.co2fs3[lay] = 0.0

    c.efs1s2[lay] = 0.0
    c.imms1s2[lay] = 0.0
    c.mnrs1s2[lay] = 0.0
    if r32(lay) > r32(SRFC):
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

    if r32(lay) == r32(SRFC) and r32(som1c[SRFC]) > r32(1e-06):
        tcflow = r32(
            r32(r32(r32(r32(som1c[SRFC]) * r32(defac[1])) * r32(fix.decs1[SRFC])) * r32(culs1))
            * r32(c.txs1[1])
        )
        tcflow = r32(min(r32(tcflow), r32(som1c[SRFC])))
        c.co2fs1[SRFC] = r32(r32(tcflow) * r32(c.co2s1[1]))
        c.cfs1s2[SRFC] = r32(r32(tcflow) - r32(c.co2fs1[SRFC]))
        if r32(n_elems) > 0:
            c.efs1s2[SRFC], c.imms1s2[SRFC], c.mnrs1s2[SRFC] = flow(
                som1c[SRFC], som1e[SRFC], c.ces21[SRFC], c.cfs1s2[SRFC], c.co2fs1[SRFC]
            )

    if r32(lay) != r32(SRFC) and r32(som1c[lay]) > r32(1e-06):
        tcflow = r32(
            r32(r32(r32(r32(som1c[lay]) * r32(defac[lay])) * r32(fix.decs1[SOIL])) * r32(culs1))
            * r32(c.txs1[lay])
        )
        tcflow = r32(min(r32(tcflow), r32(som1c[lay])))
        c.co2fs1[lay] = r32(r32(tcflow) * r32(c.co2s1[lay]))
        c.cfs1s3[lay] = r32(r32(tcflow) * r32(c.s1s3[lay]))
        c.cfs1s2[lay] = r32(r32(r32(tcflow) - r32(c.co2fs1[lay])) - r32(c.cfs1s3[lay]))
        if r32(n_elems) > 0:
            c.efs1s2[lay], c.imms1s2[lay], c.mnrs1s2[lay] = flow(
                som1c[lay], som1e[lay], c.ces21[lay], c.cfs1s2[lay], c.co2fs1[lay]
            )
            c.efs1s3[lay], c.imms1s3[lay], c.mnrs1s3[lay] = flow(
                som1c[lay], som1e[lay], c.ces3[lay], c.cfs1s3[lay], RDUMMY
            )

    if r32(lay) != r32(SRFC):
        som2c, som2e = c.som2c, c.som2e
        if r32(som2c[lay]) > r32(1e-06):
            tcflow = r32(
                r32(r32(r32(som2c[lay]) * r32(defac[lay])) * r32(fix.decs2[SOIL])) * r32(culs2)
            )
            tcflow = r32(min(r32(tcflow), r32(som2c[lay])))
            c.co2fs2[lay] = r32(r32(tcflow) * r32(fix.co2s2))
            c.cfs2s3[lay] = r32(r32(tcflow) * r32(c.s2s3[lay]))
            c.cfs2s1[lay] = r32(r32(r32(tcflow) - r32(c.co2fs2[lay])) - r32(c.cfs2s3[lay]))
            if r32(n_elems) > 0:
                c.efs2s1[lay], c.imms2s1[lay], c.mnrs2s1[lay] = flow(
                    som2c[lay], som2e[lay], c.ces1[lay], c.cfs2s1[lay], c.co2fs2[lay]
                )
                c.efs2s3[lay], c.imms2s3[lay], c.mnrs2s3[lay] = flow(
                    som2c[lay], som2e[lay], c.ces3[lay], c.cfs2s3[lay], RDUMMY
                )

        som3c, som3e = c.som3c, c.som3e
        if r32(som3c[lay]) > r32(1e-06):
            tcflow = r32(
                r32(r32(r32(som3c[lay]) * r32(defac[lay])) * r32(fix.decs3[SOIL])) * r32(culs3)
            )
            tcflow = r32(min(r32(tcflow), r32(som3c[lay])))
            c.co2fs3[lay] = r32(r32(tcflow) * r32(fix.co2s3))
            c.cfs3s1[lay] = r32(r32(tcflow) - r32(c.co2fs3[lay]))
            if r32(n_elems) > 0:
                c.efs3s1[lay], c.imms3s1[lay], c.mnrs3s1[lay] = flow(
                    som3c[lay], som3e[lay], c.ces1[lay], c.cfs3s1[lay], c.co2fs3[lay]
                )


@soil_kernel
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
    if r32(n_elems) >= 1:
        immsumnet[SRFC] = r32(
            r32(
                r32(max(r32(r32(immmets1[SRFC]) - r32(mnrmets1[SRFC])), 0.0))
                + r32(
                    max(
                        r32(
                            r32(
                                r32(r32(immstrs1[SRFC]) - r32(mnrstrs1[SRFC])) + r32(immstrs2[SRFC])
                            )
                            - r32(mnrstrs2[SRFC])
                        ),
                        0.0,
                    )
                )
            )
            + r32(max(r32(r32(imms1s2[SRFC]) - r32(mnrs1s2[SRFC])), 0.0))
        )
        for lay in range(1, nlayr + 1):
            immsumnet[lay] = r32(
                r32(
                    r32(
                        r32(
                            r32(max(r32(r32(immmets1[lay]) - r32(mnrmets1[lay])), 0.0))
                            + r32(
                                max(
                                    r32(
                                        r32(
                                            r32(r32(immstrs1[lay]) - r32(mnrstrs1[lay]))
                                            + r32(immstrs2[lay])
                                        )
                                        - r32(mnrstrs2[lay])
                                    ),
                                    0.0,
                                )
                            )
                        )
                        + r32(
                            max(
                                r32(
                                    r32(
                                        r32(r32(imms1s2[lay]) - r32(mnrs1s2[lay]))
                                        + r32(imms1s3[lay])
                                    )
                                    - r32(mnrs1s3[lay])
                                ),
                                0.0,
                            )
                        )
                    )
                    + r32(
                        max(
                            r32(
                                r32(r32(r32(imms2s1[lay]) - r32(mnrs2s1[lay])) + r32(imms2s3[lay]))
                                - r32(mnrs2s3[lay])
                            ),
                            0.0,
                        )
                    )
                )
                + r32(max(r32(r32(imms3s1[lay]) - r32(mnrs3s1[lay])), 0.0))
            )

    # The SRFC layer is not needed: it uses the mineral N of layer 1.
    for lay in range(1, nlayr + 1):
        reducfact = 1.0
        if r32(n_elems) >= 1:
            xmin = r32(0.1)
            if r32(lay) == 1:
                net_immob = r32(r32(immsumnet[SRFC]) + r32(immsumnet[1]))
            else:
                net_immob = immsumnet[lay]
            # The mineral N of the top layer, whatever the layer
            avail_min = r32(max(0.0, r32(r32(aminrl[1]) - r32(xmin))))
            if r32(net_immob) > r32(avail_min) and r32(net_immob) > r32(1e-07):
                reducfact = r32(r32(avail_min) / r32(net_immob))
            else:
                reducfact = 1.0
            reducfact = r32(max(r32(reducfact), 0.0))
            reducfact = r32(min(r32(reducfact), 1.0))
        reducfactmin[lay] = reducfact
    limit_p = False
    pflows = []
    if r32(n_elems) > 1:
        from cropsimpy.soil.century.phosphorus import PFlows

        pflows = [PFlows(c, layer) for layer in range(nlayr + 1)]
        available_p = r32(max(0.0, r32(c.aminrl_p[1])))
        for lay in range(1, nlayr + 1):
            demand = pflows[lay].demand
            if r32(lay) == 1:
                demand = r32(r32(demand) + r32(pflows[SRFC].demand))
            fraction = (
                r32(r32(available_p) / r32(demand))
                if r32(demand) > r32(max(r32(1e-07), r32(available_p)))
                else 1.0
            )
            # LIM_EL is scalar in DSSAT: the last layer chooses the element for all.
            limit_p = r32(fraction) < r32(reducfactmin[lay])
            if limit_p:
                reducfactmin[lay] = fraction

    for lay in range(nlayr + 1):
        if pflows:
            pf = pflows[lay]
        if r32(lay) == r32(SRFC) and r32(reducfactmin[1]) < 1.0:
            factor = reducfactmin[1]
            net = pf.met.net if limit_p else r32(r32(immmets1[SRFC]) - r32(mnrmets1[SRFC]))
            if r32(net) > 0.0:
                if pflows:
                    pf.met.reduce(factor)
                cfmets1[SRFC] = r32(r32(cfmets1[SRFC]) * r32(factor))
                co2fmet[SRFC] = r32(r32(co2fmet[SRFC]) * r32(factor))
                efmets1[SRFC] = r32(r32(efmets1[SRFC]) * r32(factor))
                immmets1[SRFC] = r32(r32(immmets1[SRFC]) * r32(factor))
                mnrmets1[SRFC] = r32(r32(mnrmets1[SRFC]) * r32(factor))

            net = (
                pf.structural_net
                if limit_p
                else r32(
                    r32(r32(r32(immstrs1[SRFC]) - r32(mnrstrs1[SRFC])) + r32(immstrs2[SRFC]))
                    - r32(mnrstrs2[SRFC])
                )
            )
            if r32(net) > 0.0:
                if pflows:
                    pf.reduce_structural(factor, lay)
                cfstrs1[SRFC] = r32(r32(cfstrs1[SRFC]) * r32(factor))
                cfstrs2[SRFC] = r32(r32(cfstrs2[SRFC]) * r32(factor))
                co2fstr[SRFC][NONLIG] = r32(r32(co2fstr[SRFC][NONLIG]) * r32(factor))
                co2fstr[SRFC][LIG] = r32(r32(co2fstr[SRFC][LIG]) * r32(factor))
                efstrs1[SRFC] = r32(r32(efstrs1[SRFC]) * r32(factor))
                efstrs2[SRFC] = r32(r32(efstrs2[SRFC]) * r32(factor))
                immstrs1[SRFC] = r32(r32(immstrs1[SRFC]) * r32(factor))
                immstrs2[SRFC] = r32(r32(immstrs2[SRFC]) * r32(factor))
                mnrstrs1[SRFC] = r32(r32(mnrstrs1[SRFC]) * r32(factor))
                mnrstrs2[SRFC] = r32(r32(mnrstrs2[SRFC]) * r32(factor))

            net = pf.to_stable.net if limit_p else r32(r32(imms1s2[SRFC]) - r32(mnrs1s2[SRFC]))
            if r32(net) > 0.0:
                if pflows:
                    pf.to_stable.reduce(factor)
                cfs1s2[SRFC] = r32(r32(cfs1s2[SRFC]) * r32(factor))
                co2fs1[SRFC] = r32(r32(co2fs1[SRFC]) * r32(factor))
                efs1s2[SRFC] = r32(r32(efs1s2[SRFC]) * r32(factor))
                imms1s2[SRFC] = r32(r32(imms1s2[SRFC]) * r32(factor))
                mnrs1s2[SRFC] = r32(r32(mnrs1s2[SRFC]) * r32(factor))

        elif r32(lay) != r32(SRFC) and r32(reducfactmin[lay]) < 1.0:
            factor = reducfactmin[lay]
            net = pf.met.net if limit_p else r32(r32(immmets1[lay]) - r32(mnrmets1[lay]))
            if r32(net) > 0.0:
                if pflows:
                    pf.met.reduce(factor)
                cfmets1[lay] = r32(r32(cfmets1[lay]) * r32(factor))
                co2fmet[lay] = r32(r32(co2fmet[lay]) * r32(factor))
                efmets1[lay] = r32(r32(efmets1[lay]) * r32(factor))
                immmets1[lay] = r32(r32(immmets1[lay]) * r32(factor))
                mnrmets1[lay] = r32(r32(mnrmets1[lay]) * r32(factor))

            net = (
                pf.structural_net
                if limit_p
                else r32(
                    r32(r32(r32(immstrs1[lay]) - r32(mnrstrs1[lay])) + r32(immstrs2[lay]))
                    - r32(mnrstrs2[lay])
                )
            )
            if r32(net) > 0.0:
                if pflows:
                    pf.reduce_structural(factor, lay)
                cfstrs1[lay] = r32(r32(cfstrs1[lay]) * r32(factor))
                cfstrs2[lay] = r32(r32(cfstrs2[lay]) * r32(factor))
                co2fstr[lay][NONLIG] = r32(r32(co2fstr[lay][NONLIG]) * r32(factor))
                co2fstr[lay][LIG] = r32(r32(co2fstr[lay][LIG]) * r32(factor))
                efstrs1[lay] = r32(r32(efstrs1[lay]) * r32(factor))
                immstrs1[lay] = r32(r32(immstrs1[lay]) * r32(factor))
                mnrstrs1[lay] = r32(r32(mnrstrs1[lay]) * r32(factor))
                efstrs2[lay] = r32(r32(efstrs2[lay]) * r32(factor))
                immstrs2[lay] = r32(r32(immstrs2[lay]) * r32(factor))
                mnrstrs2[lay] = r32(r32(mnrstrs2[lay]) * r32(factor))

            net = (
                pf.to_stable.net
                if limit_p
                else r32(
                    r32(r32(r32(imms1s2[lay]) - r32(mnrs1s2[lay])) + r32(imms1s3[lay]))
                    - r32(mnrs1s3[lay])
                )
            )
            if r32(net) > 0.0:
                if pflows:
                    pf.to_stable.reduce(factor)
                cfs1s2[lay] = r32(r32(cfs1s2[lay]) * r32(factor))
                cfs1s3[lay] = r32(r32(cfs1s3[lay]) * r32(factor))
                co2fs1[lay] = r32(r32(co2fs1[lay]) * r32(factor))
                efs1s2[lay] = r32(r32(efs1s2[lay]) * r32(factor))
                imms1s2[lay] = r32(r32(imms1s2[lay]) * r32(factor))
                mnrs1s2[lay] = r32(r32(mnrs1s2[lay]) * r32(factor))
                efs1s3[lay] = r32(r32(efs1s3[lay]) * r32(factor))
                imms1s3[lay] = r32(r32(imms1s3[lay]) * r32(factor))
                mnrs1s3[lay] = r32(r32(mnrs1s3[lay]) * r32(factor))

            net = (
                pf.to_microbes.net
                if limit_p
                else r32(
                    r32(r32(r32(imms2s1[lay]) - r32(mnrs2s1[lay])) + r32(imms2s3[lay]))
                    - r32(mnrs2s3[lay])
                )
            )
            if r32(net) > 0.0:
                if pflows:
                    pf.to_microbes.reduce(factor)
                cfs2s1[lay] = r32(r32(cfs2s1[lay]) * r32(factor))
                cfs2s3[lay] = r32(r32(cfs2s3[lay]) * r32(factor))
                co2fs2[lay] = r32(r32(co2fs2[lay]) * r32(factor))
                efs2s1[lay] = r32(r32(efs2s1[lay]) * r32(factor))
                imms2s1[lay] = r32(r32(imms2s1[lay]) * r32(factor))
                mnrs2s1[lay] = r32(r32(mnrs2s1[lay]) * r32(factor))
                efs2s3[lay] = r32(r32(efs2s3[lay]) * r32(factor))
                imms2s3[lay] = r32(r32(imms2s3[lay]) * r32(factor))
                mnrs2s3[lay] = r32(r32(mnrs2s3[lay]) * r32(factor))

            if not limit_p and r32(r32(imms3s1[lay]) - r32(mnrs3s1[lay])) > 0.0:
                cfs3s1[lay] = r32(r32(cfs3s1[lay]) * r32(factor))
                co2fs3[lay] = r32(r32(co2fs3[lay]) * r32(factor))
                efs3s1[lay] = r32(r32(efs3s1[lay]) * r32(factor))
                imms3s1[lay] = r32(r32(imms3s1[lay]) * r32(factor))
                mnrs3s1[lay] = r32(r32(mnrs3s1[lay]) * r32(factor))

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

        if r32(lay) == r32(SRFC):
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
            if r32(lay) == 1:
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

        if r32(lay) == r32(SRFC):
            mnr[SRFC] = r32(
                r32(r32(r32(miner[SRFC]) + r32(mnrmets1[SRFC])) + r32(mnrstrs1[SRFC]))
                + r32(mnrstrs2[SRFC])
            )
            mnr[SRFC] = r32(r32(mnr[SRFC]) + r32(mnrs1s2[SRFC]))
            tominfom = r32(
                r32(r32(r32(tominfom) + r32(mnrmets1[SRFC])) + r32(mnrstrs1[SRFC]))
                + r32(mnrstrs2[SRFC])
            )
            tominsom1 = r32(r32(tominsom1) + r32(mnrs1s2[SRFC]))
            imm[SRFC] = r32(
                r32(r32(r32(immob[SRFC]) + r32(immmets1[SRFC])) + r32(immstrs1[SRFC]))
                + r32(immstrs2[SRFC])
            )
            imm[SRFC] = r32(r32(imm[SRFC]) + r32(imms1s2[SRFC]))
            tnimbsom = r32(
                r32(
                    r32(r32(r32(tnimbsom) + r32(immmets1[SRFC])) + r32(immstrs1[SRFC]))
                    + r32(immstrs2[SRFC])
                )
                + r32(imms1s2[SRFC])
            )
        else:
            mnr[lay] = r32(
                r32(
                    r32(
                        r32(
                            r32(
                                r32(
                                    r32(
                                        r32(r32(miner[lay]) + r32(mnrmets1[lay]))
                                        + r32(mnrstrs1[lay])
                                    )
                                    + r32(mnrstrs2[lay])
                                )
                                + r32(mnrs1s2[lay])
                            )
                            + r32(mnrs1s3[lay])
                        )
                        + r32(mnrs2s1[lay])
                    )
                    + r32(mnrs2s3[lay])
                )
                + r32(mnrs3s1[lay])
            )
            tominfom = r32(
                r32(r32(r32(tominfom) + r32(mnrmets1[lay])) + r32(mnrstrs1[lay]))
                + r32(mnrstrs2[lay])
            )
            tominsom1 = r32(r32(r32(tominsom1) + r32(mnrs1s2[lay])) + r32(mnrs1s3[lay]))
            tominsom2 = r32(r32(r32(tominsom2) + r32(mnrs2s1[lay])) + r32(mnrs2s3[lay]))
            tominsom3 = r32(r32(tominsom3) + r32(mnrs3s1[lay]))
            imm[lay] = r32(
                r32(
                    r32(
                        r32(
                            r32(
                                r32(
                                    r32(
                                        r32(r32(immob[lay]) + r32(immmets1[lay]))
                                        + r32(immstrs1[lay])
                                    )
                                    + r32(immstrs2[lay])
                                )
                                + r32(imms1s2[lay])
                            )
                            + r32(imms1s3[lay])
                        )
                        + r32(imms2s1[lay])
                    )
                    + r32(imms2s3[lay])
                )
                + r32(imms3s1[lay])
            )
            tnimbsom = r32(
                r32(
                    r32(
                        r32(
                            r32(
                                r32(r32(r32(tnimbsom) + r32(immmets1[lay])) + r32(immstrs1[lay]))
                                + r32(immstrs2[lay])
                            )
                            + r32(imms1s2[lay])
                        )
                        + r32(imms2s1[lay])
                    )
                    + r32(imms1s3[lay])
                )
                + r32(imms2s3[lay])
            )

    tominsom = r32(r32(r32(r32(tominsom) + r32(tominsom1)) + r32(tominsom2)) + r32(tominsom3))

    # PUT('ORGC', ...): read by the crop models CSCAS, CSYCA and CSCRP
    c.tominfom = tominfom
    c.tominsom = tominsom
    c.tominsom1 = tominsom1
    c.tominsom2 = tominsom2
    c.tominsom3 = tominsom3
    c.tnimbsom = tnimbsom
