"""The initialization of the CENTURY pools: the residues of the previous crop and the soil organic
matter.

``SoilCNPinit_C`` sets, when the season starts, the litter pools (metabolic and structural) from
the residues of the previous crop of the initial conditions (on the surface, incorporated, and
the roots and nodules left in the soil), and calls ``SOMINIT_C``, which splits the organic carbon
of each layer between the three soil organic matter pools (``SOM1``, microbial; ``SOM2``,
intermediate; ``SOM3``, passive) in the fractions of ``SOMFRAC_INIT`` (measured stable carbon,
a field history, or a regression on the texture) and gives each pool its nitrogen. In a run of a
sequence after the first, it adds instead the harvest residues of the crop of the run before.

With phosphorus enabled, SOM2 and SOM3 share one pool of stable organic P.

Fortran source: ``Soil/CENTURY_OrganicMatter/SoilCNPinit_C.for`` (``SoilCNPinit_C``),
``Soil/CENTURY_OrganicMatter/SOMINIT_c.for`` (``SOMINIT_C``, ``SOMFRAC_INIT``).
"""

from importlib import resources
from typing import TYPE_CHECKING

from cropsimpy.core import precision
from cropsimpy.core.dates import incyd
from cropsimpy.core.fortran import NL, f_fmt, fit, i_fmt, nint, single
from cropsimpy.core.messages import info, message_path, warning
from cropsimpy.core.precision import rounded as r32
from cropsimpy.soil.century.parameters import SOMFR_FILE, field_histories, somfix
from cropsimpy.soil.century.residues import partit_c
from cropsimpy.soil.organic import initial_residue_p, initial_residues, ipsoil

if TYPE_CHECKING:
    from cropsimpy.soil.century.century import Century

SRFC = 0
SOIL = 1
N = 1

# The initialization works in single precision, operation by operation, as DSSAT-CSM does: the
# pools of the soil organic matter are REAL variables to which small changes are added every
# day, and the CO2 of GHG.OUT is the daily change of their total, which follows their last bits.
f = single
_R0_4 = single(0.40)
_R0_8 = single(0.8)
_R1_2 = single(1.2)
_R1E_4 = single(1.0e-4)
_R0_3_6_25 = single(single(0.3) / single(6.25))  # 0.3 / 6.25, which the compiler folds
_R0_15 = single(0.15)
_R0_69 = single(0.69)
_R0_05 = single(0.05)
_R0_98 = single(0.98)


def kg2ppm_single(s) -> list[float]:
    """``KG2PPM = 10. / (BD * DLAYR)`` of each layer, as ``SOILDYN`` computes it (``REAL``)."""
    values = [0.0] * (NL + 1)
    for layer in range(1, s.nlayr + 1):
        values[layer] = f(r32(10.0 / r32(f(r32(r32(f(s.bd[layer])) * r32(f(s.dlayr[layer])))))))
    return values


class CnpInitSaved:
    """The local arrays of ``SoilCNPinit_C`` that keep their values (``SAVE``).

    ``RESC``, ``RESE`` and ``RESCE`` hold the residues being partitioned; in a run of a
    sequence after the first ``RESC`` is added to, not set (a quirk of DSSAT-CSM: it starts with
    what the last partition left, which is zero). ``IMMOB`` is a local array, unlike the one of
    ``CENTURY``: the N that the residues absorb directly at initialization is not taken from
    the mineral N.
    """

    def __init__(self) -> None:
        self.resc = [0.0] * (NL + 1)
        self.rese = [0.0] * (NL + 1)
        self.resce = [0.0] * (NL + 1)
        self.frlres = [0.0] * (NL + 1)
        self.immob = [0.0] * (NL + 1)


def soilcnpinit_c(c: "Century", mulch) -> None:
    """Initialize the litter and the soil organic matter pools (``SoilCNPinit_C``)."""
    control = c.control
    rnmode = control.rnmode
    run = control.run
    multi = control.multi
    yrsim = control.yrsim
    s = c.soilprop
    nlayr = s.nlayr
    # The REAL values of the soil as the input module passes them
    bd = [f(value) for value in s.bd]
    dlayr = [f(value) for value in s.dlayr]
    ds = [f(value) for value in s.ds]
    oc = [f(value) for value in s.oc]
    kg2ppm = kg2ppm_single(s)
    depmax = ds[nlayr]
    n_elems = c.n_elems
    saved = c.cnpinit
    resc, rese, resce, frlres = saved.resc, saved.rese, saved.resce, saved.frlres

    if r32(run) == 1 or rnmode not in ("Q", "F"):
        prev_crop, icrt, icnod, icres, icren, icrip, icrid = initial_residues(c.initial, c.iswnit)
        icrt, icnod, icres, icren = f(icrt), f(icnod), f(icres), f(icren)
        icrip, icrid = f(icrip), f(icrid)
        icrt = r32(max(r32(icrt), 0.0))
        icnod = r32(max(r32(icnod), 0.0))
        if r32(icrip) < r32(0.01):
            icrip = 0.0
        if r32(icrid) < r32(0.01):
            icrid = 0.0
        if r32(icrid) < r32(0.01):
            icrip = 0.0

        # The initial ammonium and nitrate, as the input module wrote them
        if r32(n_elems) > 0:
            for layer in range(1, nlayr + 1):
                c.aminrl[layer] = f(
                    r32(
                        r32(f(r32(r32(f(c.no3i[layer])) + r32(f(c.nh4i[layer])))))
                        / r32(kg2ppm[layer])
                    )
                )

        _somfix_c(c)

        previous = ipsoil(prev_crop)
        am, extfac, watfac = previous.am, previous.extfac, previous.watfac
        prlig, rcn, scn = f(previous.prlig), f(previous.rcn), f(previous.scn)
        c.dsnc = 20.0
        for layer in range(NL + 1):
            frlres[layer] = prlig

        for layer in range(nlayr + 1):  # With the surface layer
            c.metabc[layer] = 0.0
            c.strucc[layer] = 0.0
            c.ligc[layer] = 0.0
            if r32(n_elems) >= 1:
                c.metabe[layer] = 0.0
                c.struce[layer] = 0.0
            if r32(n_elems) > 1:
                c.metabe_p[layer] = c.struce_p[layer] = 0.0
                c.som1e_p[layer] = c.som23e_p[layer] = c.accmnr_p[layer] = 0.0
        c.tlite = 0.0

        if r32(icres) > r32(0.001):
            if r32(n_elems) > 0:
                icren_file = icren
                if r32(icren) > r32(1e-06):
                    icren = r32(max(r32(icren), r32(f(r32(r32(_R0_8) * r32(scn))))))
                    icren = r32(min(r32(icren), r32(f(r32(r32(_R1_2) * r32(scn))))))
                else:
                    icren = scn
                if r32(abs(r32(r32(icren) - r32(icren_file)))) > r32(0.001) and r32(multi) < 2:
                    warning('SOILNI', ['N content of residue was changed from value in initial conditions', '  section of experiment file to maintain allowable C:N ratio.', r32('  - Previous crop code                 :    ' + r32(prev_crop)), r32('  - Recommended N content for surface residue (%):' + r32(f_fmt(scn, 6, 1))), r32(r32(r32(r32('  - Value read from file' + r32(' ' * 15)) + ':') + r32(f_fmt(icren_file, 6, 3))) + '%'), r32(r32(r32(r32('  - Value changed to    ' + r32(' ' * 15)) + ':') + r32(f_fmt(icren, 6, 3))) + '%'), 'To change allowable N content, modify SCN parameter ', '  in RESCH048.SDA file.'])  # fmt: skip
            icrep = 0.0
            if r32(n_elems) > 1:
                icrep = f(initial_residue_p(c.initial, c.iswnit))
                scp = f(previous.scp)
                original = icrep
                icrep = (
                    r32(
                        min(
                            r32(f(r32(r32(_R1_2) * r32(scp)))),
                            r32(max(r32(f(r32(r32(_R0_8) * r32(scp)))), r32(icrep))),
                        )
                    )
                    if r32(icrep) > r32(1e-06)
                    else scp
                )
                if r32(abs(r32(r32(icrep) - r32(original)))) > r32(0.001) and r32(multi) < 2:
                    warning(
                        "SOILNI",
                        [
                            "P content of residue was changed from value in initial conditions",
                            "  section of experiment file to maintain allowable C:P ratio.",
                            r32("  - Previous crop code                 :    " + r32(prev_crop)),
                            r32(
                                "  - Recommended P content for surface residue (%):"
                                + r32(f_fmt(scp, 6, 1))
                            ),
                            r32(
                                r32(
                                    "  - Value read from file               :"
                                    + r32(f_fmt(original, 6, 3))
                                )
                                + "%"
                            ),
                            r32(
                                r32(
                                    "  - Value changed to                   :"
                                    + r32(f_fmt(icrep, 6, 3))
                                )
                                + "%"
                            ),
                            "To change allowable P content, modify SCP parameter ",
                            "  in RESCH048.SDA file.",
                        ],
                    )
            ressol = f(r32(r32(f(r32(r32(icres) * r32(icrip)))) / 100.0))
            ressoln = f(r32(r32(f(r32(r32(icren) / 100.0))) * r32(ressol)))
            ressrf = f(r32(r32(icres) - r32(ressol)))
            ressrfn = f(r32(r32(f(r32(r32(icren) / 100.0))) * r32(ressrf)))  # kg[N]/ha
        else:
            ressrf = 0.0
            ressol = 0.0
            ressoln = 0.0
            ressrfn = 0.0

        if r32(ressrf) > r32(0.001):
            mulch.mulch_am = am
            mulch.mul_extfac = extfac
            mulch.mul_watfac = watfac
            mulch.mulchmass = ressrf
            mulch.mulchn = ressrfn
            ressrfp = f(r32(r32(f(r32(r32(icrep) / 100.0))) * r32(ressrf)))
            if r32(n_elems) > 1:
                mulch.mulchp = ressrfp

            resc[SRFC] = f(r32(r32(ressrf) * r32(_R0_4)))
            rese[SRFC] = ressrfn
            if r32(ressrfn) > r32(1e-06):
                resce[SRFC] = f(r32(r32(resc[SRFC]) / r32(ressrfn)))

            partit_c(c, frlres, SRFC, resc, rese, resce, c.ligc, c.metabc, c.metabe, c.strucc,
                     c.struce, saved.immob, ressrfp, initial=True)  # fmt: skip

        if r32(ressol) > r32(0.001):
            ressolp = f(r32(r32(f(r32(r32(icrep) / 100.0))) * r32(ressol)))
            resdepth = r32(max(r32(icrid), r32(ds[1])))
            # A disturbance of the soil that the next lines of CENTURY's SEASINIT forget again
            c.disturbnum = r32(r32(c.disturbnum) + 1)
            _set_disturbance(c, c.disturbnum, incyd(yrsim, 30), resdepth)

            depth = 0.0
            for layer in range(1, nlayr + 1):
                hold = depth  # Depth to top of layer
                depth = f(r32(r32(depth) + r32(dlayr[layer])))  # Depth to bottom of layer
                if r32(resdepth) <= r32(depth):
                    factor = f(r32(r32(f(r32(r32(resdepth) - r32(hold)))) / r32(resdepth)))
                else:
                    factor = f(r32(r32(dlayr[layer]) / r32(resdepth)))

                resc[layer] = f(r32(r32(f(r32(r32(ressol) * r32(factor)))) * r32(_R0_4)))
                rese[layer] = f(r32(r32(ressoln) * r32(factor)))
                if r32(n_elems) > 0:
                    resce[layer] = f(r32(r32(f(r32(r32(ressol) * r32(_R0_4)))) / r32(ressoln)))

                if r32(resc[layer]) > 0.0:
                    residue_cp = f(f(ressol * _R0_4) / ressolp) if ressolp > 0.0 else 0.0
                    partit_c(c, frlres, layer, resc, rese, resce, c.ligc, c.metabc, c.metabe,
                             c.strucc, c.struce, saved.immob, initial=True,
                             residue_cp=residue_cp)  # fmt: skip

                if r32(depth) >= r32(resdepth):
                    break

        # SoilCNPinit_C takes root C out of the measured or estimated carbon
        # before splitting it into the three pools.
        real_stocks = {
            i: f(r32(r32(f(r32(r32(value) / r32(kg2ppm[i])))) * 10000.0))
            for i, value in s.estimated_oc_real.items()
        }
        if r32(r32(icrt) + r32(icnod)) > r32(0.0001):
            icrtp = f(r32(r32(f(r32(r32(icrt) * r32(f(previous.rcp))))) / 100.0))
            nodule_p = f(r32(r32(f(r32(r32(f(r32(0.03))) / 6.25))) * r32(icnod)))
            icrtn = 0.0
            if r32(n_elems) > 0:
                icrtn = f(r32(r32(f(r32(r32(icrt) * r32(rcn)))) / 100.0))

            wrn = [0.0] * (NL + 1)
            wsum = 0.0
            depth = 0.0
            for layer in range(1, nlayr + 1):
                if r32(layer) > 1:
                    depth = f(r32(r32(ds[layer - 1]) + r32(f(r32(r32(dlayr[layer]) / 2.0)))))
                else:
                    depth = f(r32(r32(dlayr[layer]) / 2.0))
                wrn[layer] = f(
                    r32(
                        r32(
                            f(
                                r32(
                                    r32(
                                        f(
                                            precision.exp(
                                                f(
                                                    r32(
                                                        r32(f(r32(r32(-3.0) * r32(depth))))
                                                        / r32(depmax)
                                                    )
                                                )
                                            )
                                        )
                                    )
                                    * r32(bd[layer])
                                )
                            )
                        )
                        * r32(dlayr[layer])
                    )
                )
                wsum = f(r32(r32(wsum) + r32(wrn[layer])))

            for layer in range(1, nlayr + 1):
                if r32(wsum) > 0.0:
                    factor = f(r32(r32(wrn[layer]) / r32(wsum)))
                else:
                    factor = 0.0

                resc[layer] = f(
                    r32(r32(f(r32(r32(f(r32(r32(icrt) + r32(icnod)))) * r32(_R0_4)))) * r32(factor))
                )
                c.ssomc[layer] = f(
                    r32(
                        r32(f(r32(r32(f(r32(r32(oc[layer]) / r32(kg2ppm[layer])))) * 10000.0)))
                        - r32(resc[layer])
                    )
                )  # kg/ha
                c.ssomc[layer] = r32(max(0.0, r32(c.ssomc[layer])))
                if r32(layer) in r32(real_stocks):
                    real_stocks[layer] = r32(
                        max(0.0, r32(f(r32(r32(real_stocks[layer]) - r32(resc[layer])))))
                    )
                if r32(resc[layer]) > 0.0:
                    rese[layer] = f(
                        r32(
                            r32(f(r32(r32(icrtn) + r32(f(r32(r32(_R0_3_6_25) * r32(icnod)))))))
                            * r32(factor)
                        )
                    )
                    if r32(n_elems) > 0:
                        resce[layer] = f(r32(r32(resc[layer]) / r32(rese[layer])))
                    partit_c(c, frlres, layer, resc, rese, resce, c.ligc, c.metabc, c.metabe, c.strucc, c.struce, saved.immob, f(r32(r32(f(r32(r32(icrtp) + r32(nodule_p)))) * r32(factor))), initial=True)  # fmt: skip
        else:
            for layer in range(1, nlayr + 1):
                c.ssomc[layer] = f(r32(r32(f(r32(r32(oc[layer]) / r32(kg2ppm[layer])))) * 10000.0))
                c.ssomc[layer] = r32(max(0.0, r32(c.ssomc[layer])))

        # The C:E ratios of the soil layers start with the value of the file for the soil.
        for layer in range(nlayr, -1, -1):
            if r32(n_elems) >= 1 and r32(layer) != r32(SRFC):
                c.ces1[layer] = c.ces1[SOIL]
                c.ces2[layer] = c.ces2[SOIL]
                c.ces3[layer] = c.ces3[SOIL]

        sominit_c(c, real_stocks)

    else:
        # A run of a sequence after the first: the harvest residues of the crop of the run
        # before. RESC is added to (RESC of the last partition is zero).
        harvres = c.harvres
        for layer in range(nlayr + 1):
            resc[layer] = f(
                r32(r32(resc[layer]) + r32(f(r32(r32(_R0_4) * r32(f(harvres.reswt[layer]))))))
            )
            if r32(n_elems) >= 1:
                rese[layer] = f(harvres.rese[layer])
                if r32(rese[layer]) > 0.0:
                    resce[layer] = f(r32(r32(resc[layer]) / r32(rese[layer])))
                else:
                    resce[layer] = 10.0
            if r32(harvres.reswt[layer]) > 0:
                frlres[layer] = f(r32(r32(f(harvres.reslig[layer])) / r32(f(harvres.reswt[layer]))))
            else:
                frlres[layer] = 0.0

        for layer in range(nlayr + 1):
            if r32(resc[layer]) > r32(0.001):
                added_p = harvres.resp[layer] if r32(n_elems) > 1 else 0.0
                if r32(n_elems) > 1 and r32(added_p) <= 0.0:
                    added_p = f(
                        r32(r32(resc[layer]) / 100.0)
                    )  # Default C:P ratio for harvest residues
                partit_c(c, frlres, layer, resc, rese, resce, c.ligc, c.metabc, c.metabe,
                         c.strucc, c.struce, saved.immob, added_p, initial=True)  # fmt: skip


def _set_disturbance(c: "Century", number: int, end: int, depth: float) -> None:
    """Set a disturbance of the soil (``DISTURBEND``, ``DISTURBDEPTH``), growing the arrays."""
    while len(c.disturbend) <= r32(number):
        c.disturbend.append(0)
        c.disturbdepth.append(0.0)
    c.disturbend[number] = end
    c.disturbdepth[number] = depth


def _somfix_c(c: "Century") -> None:
    """Read the fixed parameters of the model (``SOMFIX_C``) into the variables of ``CENTURY``."""
    fix = somfix()
    c.fix = fix
    c.cedam = list(fix.cedam)
    c.cestr = list(fix.cestr)
    c.frdae = list(fix.frdae)
    # The C:E ratios of the pools: the values of the file, for the surface (layer 0) and the
    # soil (layer 1, from which SoilCNPinit_C copies them to the other layers)
    c.ces1[SRFC] = fix.ces1[0][N]
    c.ces1[SOIL] = fix.ces1[1][N]
    c.ces2[SOIL] = fix.ces2[1][N]
    c.ces3[SOIL] = fix.ces3[1][N]
    # CE_RATIO_C changes CES21S(SOIL,N): SOMFIX_C reads it again each season.
    c.ces21s = [list(row) for row in fix.ces21s]
    c.co2s1[SRFC] = fix.co2s1_0
    c.frmeti = fix.frmeti
    c.frmets = fix.frmets
    c.resdax = fix.resdax


def profile_carbon(pools: tuple[list[float], ...], nlayr: int) -> float:
    """Sum the three soil pools (kg C/ha), layer by layer as in TSOMLIT_C."""
    som1, som2, som3 = pools
    total = 0.0
    for i in range(1, nlayr + 1):
        layer_c = f(r32(r32(f(r32(r32(som1[i]) + r32(som2[i])))) + r32(som3[i])))
        total = f(r32(r32(total) + r32(layer_c)))
    return total


def sominit_c(c: "Century", real_stocks: dict[int, float] | None = None) -> None:
    """Split the organic matter of the soil between the three pools, with their N (``SOMINIT_C``)."""
    fix = c.fix
    s = c.soilprop
    nlayr = s.nlayr
    n_elems = c.n_elems
    clay = [f(value) for value in s.clay]
    sand = [f(value) for value in s.sand]
    totn, totorgn = s.totn, [f(value) for value in s.totorgn]

    som1frac, som2frac, som3frac = somfrac_init(c)
    # SOMINIT_C reads the Hedley fractions (IPHedley_C) before it initializes the layers:
    # its warning of a file that cannot be used comes before theirs.
    from cropsimpy.soil.century.phosphorus import hedley_fractions

    c.hedley_matched = hedley_fractions(c)

    c.accmnr = [0.0] * (NL + 1)
    c.accco2 = [0.0, 0.0]

    c.som1c = [0.0] * (NL + 1)
    c.som1e = [0.0] * (NL + 1)
    c.som2e = [0.0] * (NL + 1)
    c.som3e = [0.0] * (NL + 1)

    som1n_default = [0.0] * (NL + 1)
    som2n_default = [0.0] * (NL + 1)
    som3n_default = [0.0] * (NL + 1)
    ssomn_default = [0.0] * (NL + 1)

    for layer in range(1, nlayr + 1):
        c.som1c[layer] = f(r32(r32(c.ssomc[layer]) * r32(som1frac[layer])))
        c.som2c[layer] = f(r32(r32(c.ssomc[layer]) * r32(som2frac[layer])))
        c.som3c[layer] = f(r32(r32(c.ssomc[layer]) * r32(som3frac[layer])))

        c.txs1[layer] = f(
            r32(
                r32(f(fix.txs1i))
                + r32(f(r32(r32(f(r32(r32(f(fix.txs1s)) * r32(sand[layer])))) / 100.0)))
            )
        )
        c.co2s1[layer] = f(
            r32(
                r32(f(fix.co2s1i))
                + r32(f(r32(r32(f(r32(r32(f(fix.co2s1s)) * r32(sand[layer])))) / 100.0)))
            )
        )
        c.s1s3[layer] = f(
            r32(
                r32(f(fix.s1s3i))
                + r32(f(r32(r32(f(r32(r32(f(fix.s1s3s)) * r32(clay[layer])))) / 100.0)))
            )
        )
        c.s2s3[layer] = f(
            r32(
                r32(f(fix.s2s3i))
                + r32(f(r32(r32(f(r32(r32(f(fix.s2s3s)) * r32(clay[layer])))) / 100.0)))
            )
        )

        if r32(n_elems) > 0:
            som1n_default[layer] = f(r32(r32(c.som1c[layer]) / r32(c.ces1[layer])))
            som2n_default[layer] = f(r32(r32(c.som2c[layer]) / r32(c.ces2[layer])))
            som3n_default[layer] = f(r32(r32(c.som3c[layer]) / r32(c.ces3[layer])))
            ssomn_default[layer] = f(
                r32(
                    r32(f(r32(r32(som1n_default[layer]) + r32(som2n_default[layer]))))
                    + r32(som3n_default[layer])
                )
            )

    # OpGHG differences two REAL stocks (kg C/ha) and scales the result to g C/ha.
    # Keep a separate account only when rounding the estimated OC changes the
    # starting mass. The nutrient and methane models retain the simulated pools.
    c.stock_pools = None
    s.stock_water = None
    if real_stocks:
        pools = c.som1c, c.som2c, c.som3c
        estimated = tuple(pool.copy() for pool in pools)
        for i, carbon in real_stocks.items():
            estimated[0][i] = f(r32(r32(carbon) * r32(som1frac[i])))
            estimated[1][i] = f(r32(r32(carbon) * r32(som2frac[i])))
            estimated[2][i] = f(r32(r32(carbon) * r32(som3frac[i])))
        if r32(profile_carbon(estimated, nlayr)) != r32(profile_carbon(pools, nlayr)):
            c.stock_pools = estimated
            s.stock_water = []

    if r32(n_elems) > 0:
        # UseDefaultN is a local variable that is never initialized: with SAVE, it keeps the
        # value of the last call (false the first time).
        use_default_n = c.memory.use_default_n
        diff = 0.0
        for layer in range(1, nlayr + 1):
            if r32(totorgn[layer]) >= r32(0.001):
                c.ssome[layer] = totorgn[layer]  # kg/ha
                if r32(ssomn_default[layer]) > r32(1e-06):
                    ratio = f(r32(r32(totorgn[layer]) / r32(ssomn_default[layer])))
                else:
                    ratio = 0.0
                c.som1e[layer] = f(r32(r32(som1n_default[layer]) * r32(ratio)))
                c.som2e[layer] = f(r32(r32(som2n_default[layer]) * r32(ratio)))
                c.som3e[layer] = f(r32(r32(som3n_default[layer]) * r32(ratio)))

                max_som1e = f(r32(r32(c.som1c[layer]) / r32(fix.ces1m[SOIL][N])))
                max_som2e = f(r32(r32(c.som2c[layer]) / r32(fix.ces21m[SOIL][N])))
                max_som3e = f(r32(r32(c.som3c[layer]) / r32(fix.ces3m[SOIL][N])))
                max_ssome = f(r32(r32(f(r32(r32(max_som1e) + r32(max_som2e)))) + r32(max_som3e)))

                min_som1e = f(r32(r32(c.som1c[layer]) / r32(fix.ces1x[SOIL][N])))
                min_som2e = f(r32(r32(c.som2c[layer]) / r32(fix.ces21x[SOIL][N])))
                min_som3e = f(r32(r32(c.som3c[layer]) / r32(fix.ces3x[SOIL][N])))
                min_ssome = f(r32(r32(f(r32(r32(min_som1e) + r32(min_som2e)))) + r32(min_som3e)))

                if r32(c.ssome[layer]) > r32(max_ssome) or r32(c.ssome[layer]) < r32(min_ssome):
                    use_default_n = True
                    break
                if r32(c.som1e[layer]) < r32(min_som1e):
                    diff = f(r32(r32(c.som1e[layer]) - r32(min_som1e)))
                    c.som1e[layer] = min_som1e
                elif r32(c.som1e[layer]) > r32(max_som1e):
                    diff = f(r32(r32(c.som1e[layer]) - r32(max_som1e)))
                    c.som1e[layer] = max_som1e
                else:
                    diff = 0.0

                c.som2e[layer] = f(r32(r32(c.som2e[layer]) + r32(diff)))
                if r32(c.som2e[layer]) < r32(min_som2e):
                    diff = f(r32(r32(c.som2e[layer]) - r32(min_som2e)))
                    c.som2e[layer] = min_som2e
                elif r32(c.som2e[layer]) > r32(max_som2e):
                    diff = f(r32(r32(c.som2e[layer]) - r32(max_som2e)))
                    c.som2e[layer] = max_som2e
                else:
                    diff = 0.0

                c.som3e[layer] = f(r32(r32(c.som3e[layer]) + r32(diff)))
                if r32(c.som3e[layer]) < r32(min_som3e):
                    diff = f(r32(r32(c.som3e[layer]) - r32(min_som3e)))
                    c.som3e[layer] = min_som3e
                elif r32(c.som3e[layer]) > r32(max_som3e):
                    diff = f(r32(r32(c.som3e[layer]) - r32(max_som3e)))
                    c.som3e[layer] = max_som3e
                else:
                    diff = 0.0
                c.ssome[layer] = f(
                    r32(
                        r32(f(r32(r32(c.som1e[layer]) + r32(c.som2e[layer])))) + r32(c.som3e[layer])
                    )
                )

                if r32(abs(r32(diff))) > r32(0.001):
                    warning(
                        "SOMINI",
                        [
                            r32(
                                r32(
                                    r32(
                                        r32(
                                            "Reported initial value of total N ("
                                            + r32(f_fmt(totn[layer], 5, 2))
                                        )
                                        + "% in layer"
                                    )
                                    + r32(i_fmt(layer, 2))
                                )
                                + ") was not used "
                            ),
                            "because resulting C:N ratios were not within range of acceptable values.",
                        ],
                    )
            else:
                use_default_n = True
        c.memory.use_default_n = use_default_n

        for layer in range(1, nlayr + 1):
            if use_default_n:
                c.som1e[layer] = som1n_default[layer]
                c.som2e[layer] = som2n_default[layer]
                c.som3e[layer] = som3n_default[layer]
            else:
                c.ces1[layer] = f(r32(r32(c.som1c[layer]) / r32(c.som1e[layer])))
                c.ces2[layer] = f(r32(r32(c.som2c[layer]) / r32(c.som2e[layer])))
                c.ces3[layer] = f(r32(r32(c.som3c[layer]) / r32(c.som3e[layer])))
            c.ssome[layer] = f(
                r32(r32(f(r32(r32(c.som1e[layer]) + r32(c.som2e[layer])))) + r32(c.som3e[layer]))
            )

            if r32(c.som1e[layer]) < 0.0 or r32(c.som2e[layer]) < 0.0 or r32(c.som3e[layer]) < 0.0:
                warning(
                    "SOMINI",
                    [
                        "SOM1/2/3 < 0, probably due to an imbalance",
                        "between SLOC and SLNI in the SOIL.SOL file.",
                    ],
                )
    if r32(n_elems) > 1:
        from cropsimpy.soil.century.phosphorus import sominit_p

        sominit_p(c, kg2ppm_single(s))


def somfrac_init(c: "Century") -> tuple[list[float], list[float], list[float]]:
    """Return the fractions of the soil organic carbon in ``SOM1``, ``SOM2`` and ``SOM3``.

    The stable fraction (``SOM3``) is that of the soil analysis (stable organic carbon,
    ``SASC``), or that of the field history of the fields of the experiment (``FLHST`` and
    ``FHDUR``, from ``SOMFR048.SDA``, in the top 40 cm), or a regression on the clay and silt
    contents (``SOMFRAC_INIT``). It writes the fractions of each layer to ``INFO.OUT``.
    """
    s = c.soilprop
    nlayr = s.nlayr
    ds = [f(value) for value in s.ds]
    dlayr = [f(value) for value in s.dlayr]
    kg2ppm = kg2ppm_single(s)
    clay = [f(value) for value in s.clay]
    oc = [f(value) for value in s.oc]
    sasc = [f(value) for value in s.sasc]
    silt = [f(value) for value in s.silt]
    texture = s.texture

    som1frac = [0.0] * (NL + 1)
    som2frac = [0.0] * (NL + 1)
    som3frac = [-99.0] * (NL + 1)
    som_tot = [0.0] * (NL + 1)
    method = [""] * (NL + 1)
    done = True

    for layer in range(1, nlayr + 1):
        som_tot[layer] = f(
            r32(r32(f(r32(r32(c.ssomc[layer]) * r32(kg2ppm[layer])))) * r32(_R1E_4))
        )  # g/100g
        if r32(sasc[layer]) > 0.0:
            stablec = sasc[layer]  # g/100g
            som3frac[layer] = f(r32(r32(stablec) / r32(som_tot[layer])))
            som3frac[layer] = r32(min(r32(som3frac[layer]), r32(_R0_98)))
            method[layer] = "Measured data "
        else:
            done = False

    if not done:
        fldhist, fhdur_real = c.field_history
        if r32(fhdur_real) < 0:
            fldhist = "ERROR"
        tex: list[str] = []
        s3a: list[float] = []
        s3b: list[float] = []
        if fldhist != "ERROR":
            fhdur = nint(fhdur_real)
            msg = ["Field history for initial soil organic matter composition."]
            # DSSAT-CSM names the file where it found it (///opt/dssat/StandardData/...),
            # cropsimpy the file of the package that it read.
            sompf = str(resources.files("cropsimpy") / "data" / SOMFR_FILE)
            history = field_histories().get(fldhist)
            if history is None:
                msg.append(f"Field history code, {fldhist} not found in file:")
                fldhist = "ERROR"
            else:
                for row in history.values:
                    values = [(f(x), f(y)) for x, y in row]
                    if r32(fhdur) <= 0:  # Use column 1
                        a, b = values[0]
                    else:
                        # Interpolate between two columns: 0, 5, 10, 20 and 60 years
                        if r32(fhdur) <= 5:
                            j, frac = (0, f(r32(r32(float(fhdur)) / 5.0)))
                        elif r32(fhdur) <= 10:
                            j, frac = (1, f(r32(r32(f(r32(r32(float(fhdur)) - 5.0))) / 5.0)))
                        elif r32(fhdur) <= 20:
                            j, frac = (2, f(r32(r32(f(r32(r32(float(fhdur)) - 10.0))) / 10.0)))
                        elif r32(fhdur) <= 60:
                            j, frac = (3, f(r32(r32(f(r32(r32(float(fhdur)) - 20.0))) / 40.0)))
                        elif r32(fhdur) <= 100:
                            j, frac = (4, f(r32(r32(f(r32(r32(float(fhdur)) - 60.0))) / 40.0)))
                        else:
                            j, frac = -1, 0.0
                        if r32(j) < 0:  # Use column 6
                            a, b = values[5]
                        else:
                            a = f(
                                r32(
                                    r32(values[j][0])
                                    + r32(
                                        f(
                                            r32(
                                                r32(frac)
                                                * r32(
                                                    f(
                                                        r32(
                                                            r32(values[j + 1][0])
                                                            - r32(values[j][0])
                                                        )
                                                    )
                                                )
                                            )
                                        )
                                    )
                                )
                            )
                            b = f(
                                r32(
                                    r32(values[j][1])
                                    + r32(
                                        f(
                                            r32(
                                                r32(frac)
                                                * r32(
                                                    f(
                                                        r32(
                                                            r32(values[j + 1][1])
                                                            - r32(values[j][1])
                                                        )
                                                    )
                                                )
                                            )
                                        )
                                    )
                                )
                            )
                    s3a.append(a)
                    s3b.append(b)
                tex = history.textures
            msg.append("File: " + message_path(sompf, 72))
            if fldhist == "ERROR":
                msg.append("Default intial SOM fractions will be used.")
            else:
                msg.append(
                    r32(
                        r32(r32("Field history code: " + r32(fldhist)) + " ")
                        + r32(history.description)
                    )
                )
                msg.append(r32(r32("Duration: " + r32(i_fmt(fhdur, 3))) + " years"))
            info("SOMINI", msg)

        for layer in range(1, nlayr + 1):
            if r32(som3frac[layer]) < 0 and fldhist != "ERROR" and (r32(ds[layer]) <= 40.0):
                for i in range(len(tex)):
                    if r32(texture[layer].ljust(12)) == r32(tex[i]):
                        if r32(ds[layer]) <= 20.0:
                            som3frac[layer] = s3a[i]
                        elif r32(layer) > 1:
                            if r32(ds[layer - 1]) < 20.0:
                                som3frac[layer] = f(
                                    r32(
                                        r32(
                                            f(
                                                r32(
                                                    r32(
                                                        f(
                                                            r32(
                                                                r32(s3a[i])
                                                                * r32(
                                                                    f(
                                                                        r32(
                                                                            20.0
                                                                            - r32(ds[layer - 1])
                                                                        )
                                                                    )
                                                                )
                                                            )
                                                        )
                                                    )
                                                    + r32(
                                                        f(
                                                            r32(
                                                                r32(s3b[i])
                                                                * r32(f(r32(r32(ds[layer]) - 20.0)))
                                                            )
                                                        )
                                                    )
                                                )
                                            )
                                        )
                                        / r32(dlayr[layer])
                                    )
                                )
                            else:
                                som3frac[layer] = s3b[i]
                        else:
                            som3frac[layer] = f(
                                r32(
                                    r32(
                                        f(
                                            r32(
                                                r32(f(r32(r32(s3a[i]) * 20.0)))
                                                + r32(
                                                    f(
                                                        r32(
                                                            r32(s3b[i])
                                                            * r32(f(r32(r32(ds[layer]) - 20.0)))
                                                        )
                                                    )
                                                )
                                            )
                                        )
                                    )
                                    / r32(dlayr[layer])
                                )
                            )
                        break
                method[layer] = "Field history "

            if r32(som3frac[layer]) < 0.0:
                if r32(som_tot[layer]) > r32(1e-06):
                    stablec = f(
                        r32(
                            r32(
                                f(
                                    r32(
                                        r32(_R0_15)
                                        * r32(f(r32(r32(clay[layer]) + r32(silt[layer]))))
                                    )
                                )
                            )
                            + r32(_R0_69)
                        )
                    )  # g/kg
                    stablec = f(r32(r32(stablec) / 10.0))  # g/100g
                    som3frac[layer] = f(r32(r32(stablec) / r32(som_tot[layer])))
                    method[layer] = "Regression eqn"
                else:
                    som3frac[layer] = _R0_98
                    method[layer] = "Zero Organic C"

    msg = [
        "Initial SOM fractions (fraction of total soil organic matter):",
        r32(r32(" " * 21) + "SAND   TOC  FOMC  SOMC  SOM1  SOM2  SOM3"),
        " Lyr Dep Texture       %     %     %     %   frac  frac  frac Method",
    ]
    for layer in range(1, nlayr + 1):
        som3frac[layer] = r32(min(r32(som3frac[layer]), r32(_R0_98)))
        som1frac[layer] = f(r32(r32(_R0_05) * r32(f(r32(1.0 - r32(som3frac[layer]))))))
        som2frac[layer] = f(r32(r32(f(r32(1.0 - r32(som1frac[layer])))) - r32(som3frac[layer])))
        fomc = f(r32(r32(oc[layer]) - r32(som_tot[layer])))
        # FORMAT (I3,I4,1X,A,F5.1,6F6.3,1X,A)
        msg.append(
            r32(
                r32(
                    r32(
                        r32(
                            r32(
                                r32(
                                    r32(
                                        r32(
                                            r32(
                                                r32(
                                                    r32(
                                                        r32(
                                                            r32(i_fmt(layer, 3))
                                                            + r32(i_fmt(nint(ds[layer]), 4))
                                                        )
                                                        + " "
                                                    )
                                                    + r32(fit(texture[layer], 12))
                                                )
                                                + r32(f_fmt(s.sand[layer], 5, 1))
                                            )
                                            + r32(f_fmt(oc[layer], 6, 3))
                                        )
                                        + r32(f_fmt(fomc, 6, 3))
                                    )
                                    + r32(f_fmt(som_tot[layer], 6, 3))
                                )
                                + r32(f_fmt(som1frac[layer], 6, 3))
                            )
                            + r32(f_fmt(som2frac[layer], 6, 3))
                        )
                        + r32(f_fmt(som3frac[layer], 6, 3))
                    )
                    + " "
                )
                + r32(method[layer])
            )
        )
    info("SOMINI", msg)
    return som1frac, som2frac, som3frac
