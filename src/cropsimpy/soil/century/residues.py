"""Residues in the CENTURY model: how they are split between the litter pools, and buried.

Every residue that enters the soil or its surface, the residues of the previous crop, the
residues and organic fertilizers applied, the matter that the crop sheds and the harvest
residues of the crop of the run before, is split by ``PARTIT_C`` between the metabolic litter
pool (easily decomposed) and the structural one (its lignin to N ratio decides the split, with
its lignin in the structural pool). In the soil, residue that is poor in N first takes up some
of the mineral N of the layer (direct absorption, ``DIRABS``).

``SENESADD_C`` adds the matter that the crop sheds (on the surface and in the layers) and
updates the properties of the mulch; ``RPLACE_C`` adds the residues and organic fertilizers
applied; ``INCORPOR_C`` buries a part of the surface pools (litter and microbial organic matter)
in the layers down to a depth, on a day of tillage or of an incorporated application.

P follows the same split as N, with its own structural C:P ratio and no direct absorption.

Fortran source: ``Soil/CENTURY_OrganicMatter/PARTIT_C.for``, ``SENESADD_C.for``,
``RPLACE_C.for`` and ``INCORPOR_C.for``.
"""

from collections.abc import Sequence
from typing import TYPE_CHECKING

from cropsimpy.core.fortran import NL
from cropsimpy.core.messages import warning
from cropsimpy.core.precision import rounded as r32
from cropsimpy.core.precision import soil_kernel
from cropsimpy.soil.organic import ipsoil, ipsoil_restype, residue_types

if TYPE_CHECKING:
    from cropsimpy.management.residue import OMAData
    from cropsimpy.soil.century.century import Century
    from cropsimpy.soil.mulch import Mulch

SRFC = 0
N = 1


@soil_kernel
def partit_c(
    c: "Century",
    frlres: Sequence[float],
    layer: int,
    resc: list[float],
    rese: list[float],
    resce: list[float],
    dltligc: list[float],
    dltmetabc: list[float],
    dltmetabe: list[float],
    dltstrucc: list[float],
    dltstruce: list[float],
    immob: list[float],
    added_p: float = 0.0,
    initial: bool = False,
    residue_cp: float | None = None,
) -> None:
    """Split the residue carbon ``resc[layer]`` between the metabolic and structural litter.

    The carbon and the N go to the changes of the litter pools (``dlt...``; at initialization,
    the pools themselves), the N absorbed from the mineral N of a soil layer to ``immob``. The
    residue (``resc``, ``rese``) is then zero. ``frlres`` is the lignin fraction of the residue
    and ``resce`` its C:N ratio (``PARTIT_C``).
    """
    n_elems = c.n_elems
    dlayr = c.soilprop.dlayr
    lay = layer

    if r32(resc[lay]) < r32(0.001):
        return

    # The N of the residue, from its carbon and its C:N ratio
    if r32(resce[lay]) > 0.0:
        rese[lay] = r32(r32(resc[lay]) / r32(resce[lay]))
    else:
        rese[lay] = 0.0

    if r32(lay) != r32(SRFC) and r32(n_elems) > 0:
        # Direct absorption of mineral N by residue that is poor in N
        dirabs = r32(
            r32(r32(r32(c.frdae[N]) * r32(c.aminrl[lay])) / r32(dlayr[lay]))
            * r32(min(r32(r32(r32(resc[lay]) / r32(dlayr[lay])) / r32(r32(c.resdax) / 20.0)), 1.0))
        )

        if r32(r32(rese[lay]) + r32(dirabs)) > r32(1e-05):
            resce[lay] = r32(r32(resc[lay]) / r32(r32(rese[lay]) + r32(dirabs)))
        else:
            resce[lay] = 0.0

        if r32(rese[lay]) > r32(1e-05):
            resce[lay] = r32(
                min(
                    r32(r32(resc[lay]) / r32(rese[lay])), r32(max(r32(c.cedam[N]), r32(resce[lay])))
                )
            )
        else:
            resce[lay] = r32(max(r32(c.cedam[N]), r32(resce[lay])))

        dirabs = r32(r32(r32(resc[lay]) / r32(resce[lay])) - r32(rese[lay]))

        dirabs = r32(min(r32(dirabs), r32(c.aminrl[lay])))
        dirabs = r32(max(r32(dirabs), 0.0))

        rese[lay] = r32(r32(rese[lay]) + r32(dirabs))

        immob[lay] = r32(r32(immob[lay]) + r32(dirabs))

    if r32(n_elems) > 0:
        frnres = r32(r32(rese[lay]) / r32(r32(resc[lay]) * 2.5))
    else:
        frnres = 0.0

    if r32(frnres) > r32(0.0001):
        lnres = r32(r32(frlres[lay]) / r32(frnres))
    else:
        lnres = 0.0

    frmet = r32(r32(c.frmeti) - r32(r32(c.frmets) * r32(lnres)))

    if r32(1.0 - r32(frmet)) < r32(frlres[lay]):
        frmet = r32(1.0 - r32(frlres[lay]))

    if r32(frmet) < 0.0:
        c.frmetflag = True
        frmet = r32(0.2)
    elif r32(frmet) > 1.0:
        c.frmetflag = True
        frmet = 1.0

    frmet = r32(max(r32(frmet), r32(0.2)))

    addmetabc = r32(r32(resc[lay]) * r32(frmet))
    addmetabc = r32(max(r32(addmetabc), 0.0))
    dltmetabc[lay] = r32(r32(dltmetabc[lay]) + r32(addmetabc))

    addstrucc = r32(r32(resc[lay]) - r32(addmetabc))
    addstrucc = r32(max(r32(addstrucc), 0.0))
    dltstrucc[lay] = r32(r32(dltstrucc[lay]) + r32(addstrucc))

    addligc = r32(r32(frlres[lay]) * r32(resc[lay]))
    dltligc[lay] = r32(r32(dltligc[lay]) + r32(addligc))

    elements = [(rese[lay], N, dltmetabe, dltstruce)] if n_elems else []
    if r32(n_elems) > 1:
        metabolic = c.metabe_p if initial else c.dltmetabe_p
        structural = c.struce_p if initial else c.dltstruce_p
        # PARTIT_C recomputes RESE for every element from the stored C:E
        # ratio. A redistributed residue uses the ratio of the unsplit batch.
        if residue_cp is None:
            residue_cp = r32(resc[lay] / added_p) if added_p > 0.0 else 0.0
        amount_p = r32(resc[lay] / residue_cp) if residue_cp > 0.0 else 0.0
        elements.append((amount_p, 2, metabolic, structural))
    for amount, element, metabolic, structural in elements:
        addstruce = r32(r32(addstrucc) / r32(c.cestr[element]))
        addmetabe = r32(r32(amount) - r32(addstruce))

        if r32(addmetabe) < r32(-r32(1e-06)):
            # AMFCOUNT keeps its value for the whole session: the warning comes once.
            if r32(c.memory.amfcount) < 1:
                c.addmetabeflag = True
            c.memory.amfcount = r32(r32(c.memory.amfcount) + 1)
            addmetabe = 0.0
            addstruce = amount

        structural[lay] = r32(r32(structural[lay]) + r32(addstruce))
        metabolic[lay] = r32(r32(metabolic[lay]) + r32(addmetabe))

    resc[lay] = 0.0
    if r32(n_elems) >= 1:
        rese[lay] = 0.0


class ResidueSaved:
    """The local arrays of a routine that partitions residues, kept from call to call (``SAVE``)."""

    def __init__(self) -> None:
        self.resc = [0.0] * (NL + 1)
        self.rese = [0.0] * (NL + 1)
        self.resce = [0.0] * (NL + 1)
        self.frlres = [0.0] * (NL + 1)


class SenesAdd:
    """The matter that the crop sheds, added to the litter pools (``SENESADD_C``)."""

    def __init__(self) -> None:
        self.saved = ResidueSaved()
        self.sen_am = 0.0
        self.sen_extfac = 0.0
        self.sen_watfac = 0.0
        self.addn = 0.0
        self.senessumc = 0.0  # Carbon shed since the start of the season, kg/ha
        self.senessumn = 0.0  # Its nitrogen, kg/ha

    def seasinit(self, crop: str) -> None:
        self.senessumc = 0.0
        self.senessumn = 0.0
        sen = ipsoil(crop)
        self.sen_am = sen.am
        self.sen_watfac = sen.watfac
        self.sen_extfac = sen.extfac

    @soil_kernel
    def rate(
        self,
        c: "Century",
        crop: str,
        senwt: Sequence[float],
        senlig: Sequence[float],
        sene: Sequence[float],
        mulch: "Mulch",
        senp: Sequence[float] | None = None,
    ) -> bool:
        """Add the matter shed yesterday (``senwt``, kg/ha, index 0 the surface; ``senlig``
        its lignin and ``sene`` its N). Returns false if the routine returned early, without
        updating the cumulative senescence of the crop."""
        c.sensum = 0.0
        if crop == "FA":
            return False
        sensum = 0.0
        for value in senwt:
            sensum = r32(r32(sensum) + r32(value))
        c.sensum = sensum
        if r32(sensum) < r32(1e-10):
            return False

        n_elems = c.n_elems
        nlayr = c.soilprop.nlayr
        saved = self.saved
        resc, rese, resce, frlres = saved.resc, saved.rese, saved.resce, saved.frlres
        if senp is None:
            senp = [0.0] * (NL + 1)
        if r32(n_elems) > 1:
            for layer in range(nlayr + 1):
                c.cumsenp = r32(r32(c.cumsenp) + r32(senp[layer]))
        # RESE = SENESCE % RESE
        for layer in range(NL + 1):
            rese[layer] = sene[layer]
        addc = r32(r32(senwt[0]) * r32(0.4))  # kg[C]/ha
        addlig = senlig[0]  # kg[lignin]/ha
        if r32(n_elems) > 0:
            self.addn = sene[0]  # kg[N]/ha
        addn = self.addn

        resc[SRFC] = addc

        if r32(mulch.mulchmass) > r32(1e-06):
            total = r32(r32(mulch.mulchmass) + r32(senwt[0]))
            mulch.mulch_am = r32(
                r32(
                    r32(r32(mulch.mulch_am) * r32(mulch.mulchmass))
                    + r32(r32(self.sen_am) * r32(senwt[0]))
                )
                / r32(total)
            )
            mulch.mul_extfac = r32(
                r32(
                    r32(r32(mulch.mul_extfac) * r32(mulch.mulchmass))
                    + r32(r32(self.sen_extfac) * r32(senwt[0]))
                )
                / r32(total)
            )
            mulch.mul_watfac = r32(
                r32(
                    r32(r32(mulch.mul_watfac) * r32(mulch.mulchmass))
                    + r32(r32(self.sen_watfac) * r32(senwt[0]))
                )
                / r32(total)
            )
        else:
            mulch.mulch_am = self.sen_am
            mulch.mul_extfac = self.sen_extfac
            mulch.mul_watfac = self.sen_watfac

        if r32(addn) > r32(1e-05):
            resce[SRFC] = r32(r32(addc) / r32(addn))
        else:
            resce[SRFC] = 0.0

        if r32(addc) > r32(1e-05):
            frlres[SRFC] = r32(r32(addlig) / r32(r32(addc) * 2.5))
        else:
            frlres[SRFC] = 0.0

        partit_c(c, frlres, SRFC, resc, rese, resce, c.dltligc, c.dltmetabc, c.dltmetabe, c.dltstrucc, c.dltstruce, c.immob, senp[0] if r32(senp[0]) > r32(1e-05) else 0.0)  # fmt: skip

        self.senessumc = r32(r32(self.senessumc) + r32(addc))
        if r32(n_elems) > 0:
            self.senessumn = r32(r32(self.senessumn) + r32(addn))

        addn = 0.0
        self.addn = 0.0

        for layer in range(1, nlayr + 1):
            addc = r32(r32(senwt[layer]) * r32(0.4))  # kg[C]/ha
            addlig = senlig[layer]  # kg[lignin]/ha
            if r32(n_elems) > 0:
                addn = sene[layer]  # kg[N]/ha

            resc[layer] = addc
            if r32(addn) > r32(1e-05):
                resce[layer] = r32(r32(resc[layer]) / r32(addn))
            else:
                resce[layer] = 0.0

            if r32(addc) > r32(1e-05):
                frlres[layer] = r32(r32(addlig) / r32(r32(addc) * 2.5))
            else:
                frlres[layer] = 0.0

            partit_c(c, frlres, layer, resc, rese, resce, c.dltligc, c.dltmetabc, c.dltmetabe, c.dltstrucc, c.dltstruce, c.immob, senp[layer] if r32(senp[layer]) > r32(1e-05) else 0.0)  # fmt: skip

            self.senessumc = r32(r32(self.senessumc) + r32(addc))
            if r32(n_elems) > 0:
                self.senessumn = r32(r32(self.senessumn) + r32(addn))

            addn = 0.0
        self.addn = 0.0
        return True


class RPlace:
    """The residues and organic fertilizers applied, added to the litter pools (``RPLACE_C``)."""

    def __init__(self) -> None:
        self.saved = ResidueSaved()

    @soil_kernel
    def rate(self, c: "Century", omadata: "OMAData", mulch: "Mulch") -> None:
        n_elems = c.n_elems
        nlayr = c.soilprop.nlayr
        saved = self.saved
        resc, resce, frlres = saved.resc, saved.resce, saved.frlres
        restype = omadata.restype
        # ResE = OMAData % ResE: a copy, which PARTIT_C changes
        rese = list(omadata.rese)
        reswt = omadata.reswt
        reslig = omadata.reslig

        ressrf = reswt[SRFC]

        res = _ipsoil_restype(restype)
        res_am, res_watfac, extfac = res.am, res.watfac, res.extfac
        if r32(r32(mulch.mulchmass) + r32(ressrf)) > r32(1e-06):
            total = r32(r32(mulch.mulchmass) + r32(ressrf))
            mulch.mulch_am = r32(
                r32(
                    r32(r32(mulch.mulch_am) * r32(mulch.mulchmass)) + r32(r32(res_am) * r32(ressrf))
                )
                / r32(total)
            )
            mulch.mul_extfac = r32(
                r32(
                    r32(r32(mulch.mul_extfac) * r32(mulch.mulchmass))
                    + r32(r32(extfac) * r32(ressrf))
                )
                / r32(total)
            )
            mulch.mul_watfac = r32(
                r32(
                    r32(r32(mulch.mul_watfac) * r32(mulch.mulchmass))
                    + r32(r32(res_watfac) * r32(ressrf))
                )
                / r32(total)
            )
            mulch.newmulch = ressrf
        else:
            mulch.mulch_am = res_am
            mulch.mul_watfac = res_watfac
            mulch.mul_extfac = extfac
            mulch.newmulch = 0.0

        ressol = 0.0
        for layer in range(1, nlayr + 1):
            ressol = r32(r32(ressol) + r32(reswt[layer]))

        if r32(ressrf) > 0.0:
            resc[SRFC] = r32(r32(ressrf) * r32(0.4))

            if r32(n_elems) >= 1:
                if r32(rese[SRFC]) > r32(1e-06):
                    resce[SRFC] = r32(r32(resc[SRFC]) / r32(rese[SRFC]))
                else:
                    resce[SRFC] = 0.0

            frlres[SRFC] = r32(r32(reslig[SRFC]) / r32(reswt[SRFC]))

            added_p = (
                omadata.resp[0] if r32(n_elems) > 1 and r32(omadata.resp[0]) > r32(1e-06) else 0.0
            )
            partit_c(c, frlres, SRFC, resc, rese, resce, c.dltligc, c.dltmetabc, c.dltmetabe,
                     c.dltstrucc, c.dltstruce, c.immob, added_p)  # fmt: skip

        if r32(ressol) > r32(0.001):
            for layer in range(1, nlayr + 1):
                resc[layer] = r32(r32(reswt[layer]) * r32(0.4))

                if r32(n_elems) >= 1:
                    if r32(rese[layer]) > 0.0:
                        resce[layer] = r32(r32(resc[layer]) / r32(rese[layer]))
                    else:
                        resce[layer] = 0.0

                if r32(reswt[layer]) > r32(1e-05):
                    frlres[layer] = r32(r32(reslig[layer]) / r32(reswt[layer]))
                else:
                    frlres[layer] = 0.0

                partit_c(c, frlres, layer, resc, rese, resce, c.dltligc, c.dltmetabc, c.dltmetabe, c.dltstrucc, c.dltstruce, c.immob, omadata.resp[layer] if r32(n_elems) > 1 else 0.0)  # fmt: skip


def _ipsoil_restype(restype: str):
    """``IPSOIL`` with a residue material: warns when the material is not in the file."""
    if restype != "     " and all(kind.restype != restype for kind in residue_types()):
        warning("IPSOIL", [f"Residue type: {restype[:5]:5s} not valid.",
                           "Default residue characteristics will be used."])  # fmt: skip
    return ipsoil_restype(restype)


@soil_kernel
def incorpor_c(
    c: "Century",
    mixdep: float,
    mixpct: float,
) -> None:
    """Bury ``mixpct`` percent of the surface litter and microbial pools down to ``mixdep`` cm.

    The material goes to the layers in proportion to the part of each one within the depth
    (``INCORPOR_C``), through the changes of the pools of today.
    """
    n_elems = c.n_elems
    dlayr = c.soilprop.dlayr
    nlayr = c.soilprop.nlayr
    metabc, strucc, ligc, som1c = c.metabc, c.strucc, c.ligc, c.som1c
    metabe, struce, som1e = c.metabe, c.struce, c.som1e
    dltmetabc, dltstrucc, dltligc, dltsom1c = c.dltmetabc, c.dltstrucc, c.dltligc, c.dltsom1c
    dltmetabe, dltstruce, dltsom1e = c.dltmetabe, c.dltstruce, c.dltsom1e

    elements = []
    if n_elems:
        elements.append((metabe, struce, som1e, dltmetabe, dltstruce, dltsom1e))
    if r32(n_elems) > 1:
        elements.append(
            (c.metabe_p, c.struce_p, c.som1e_p, c.dltmetabe_p, c.dltstruce_p, c.dltsom1e_p)
        )
    erramt = 0.0

    if r32(mixdep) < r32(0.001):
        return
    if r32(mixpct) < r32(0.001):
        return

    depth = 0.0
    iout = 1
    fr = 0.0
    for layer in range(1, nlayr + 1):
        hold = depth
        depth = r32(r32(depth) + r32(dlayr[layer]))

        if r32(mixdep) <= r32(depth):
            if r32(mixdep) > r32(0.0001):
                fr = r32(r32(r32(mixdep) - r32(hold)) / r32(mixdep))
            iout = 2
        elif r32(mixdep) > r32(0.0001):
            fr = r32(r32(dlayr[layer]) / r32(mixdep))

        dltmetabc[layer] = r32(
            r32(dltmetabc[layer]) + r32(r32(r32(r32(metabc[SRFC]) * r32(fr)) * r32(mixpct)) / 100.0)
        )
        dltstrucc[layer] = r32(
            r32(dltstrucc[layer]) + r32(r32(r32(r32(strucc[SRFC]) * r32(fr)) * r32(mixpct)) / 100.0)
        )
        dltligc[layer] = r32(
            r32(dltligc[layer]) + r32(r32(r32(r32(ligc[SRFC]) * r32(fr)) * r32(mixpct)) / 100.0)
        )
        dltsom1c[layer] = r32(
            r32(dltsom1c[layer]) + r32(r32(r32(r32(som1c[SRFC]) * r32(fr)) * r32(mixpct)) / 100.0)
        )

        for metabe, struce, som1e, dltmetabe, dltstruce, dltsom1e in elements:
            dltmetabe[layer] = r32(
                r32(dltmetabe[layer])
                + r32(r32(r32(r32(metabe[SRFC]) * r32(fr)) * r32(mixpct)) / 100.0)
            )
            # The Fortran tests the surface here, and corrects the layer
            if r32(r32(dltmetabe[SRFC]) + r32(metabe[SRFC])) < r32(-r32(0.0001)):
                erramt = r32(r32(r32(erramt) + r32(dltmetabe[layer])) + r32(metabe[layer]))
                dltmetabe[layer] = -metabe[layer]

            dltstruce[layer] = r32(
                r32(dltstruce[layer])
                + r32(r32(r32(r32(struce[SRFC]) * r32(fr)) * r32(mixpct)) / 100.0)
            )
            if r32(r32(dltstruce[layer]) + r32(struce[layer])) < r32(-r32(0.0001)):
                erramt = r32(r32(r32(erramt) + r32(dltstruce[layer])) + r32(struce[layer]))
                dltstruce[layer] = -struce[layer]

            dltsom1e[layer] = r32(
                r32(dltsom1e[layer])
                + r32(r32(r32(r32(som1e[SRFC]) * r32(fr)) * r32(mixpct)) / 100.0)
            )
            if r32(r32(dltsom1e[layer]) + r32(som1e[layer])) < r32(-r32(0.0001)):
                erramt = r32(r32(r32(erramt) + r32(dltsom1e[layer])) + r32(som1e[layer]))
                dltsom1e[layer] = -som1e[layer]

        if r32(iout) == 2:
            break

    dltmetabc[SRFC] = r32(r32(dltmetabc[SRFC]) - r32(r32(r32(metabc[SRFC]) * r32(mixpct)) / 100.0))
    dltstrucc[SRFC] = r32(r32(dltstrucc[SRFC]) - r32(r32(r32(strucc[SRFC]) * r32(mixpct)) / 100.0))
    dltligc[SRFC] = r32(r32(dltligc[SRFC]) - r32(r32(r32(ligc[SRFC]) * r32(mixpct)) / 100.0))
    dltsom1c[SRFC] = r32(r32(dltsom1c[SRFC]) - r32(r32(r32(som1c[SRFC]) * r32(mixpct)) / 100.0))

    for metabe, struce, som1e, dltmetabe, dltstruce, dltsom1e in elements:
        dltmetabe[SRFC] = r32(
            r32(dltmetabe[SRFC]) - r32(r32(r32(metabe[SRFC]) * r32(mixpct)) / 100.0)
        )
        if r32(r32(dltmetabe[SRFC]) + r32(metabe[SRFC])) < r32(-r32(0.0001)):
            erramt = r32(r32(r32(erramt) + r32(dltmetabe[SRFC])) + r32(metabe[SRFC]))
            dltmetabe[SRFC] = -metabe[SRFC]

        dltstruce[SRFC] = r32(
            r32(dltstruce[SRFC]) - r32(r32(r32(struce[SRFC]) * r32(mixpct)) / 100.0)
        )
        if r32(r32(dltstruce[SRFC]) + r32(struce[SRFC])) < r32(-r32(0.0001)):
            erramt = r32(r32(r32(erramt) + r32(dltstruce[SRFC])) + r32(struce[SRFC]))
            dltstruce[SRFC] = -struce[SRFC]

        dltsom1e[SRFC] = r32(r32(dltsom1e[SRFC]) - r32(r32(r32(som1e[SRFC]) * r32(mixpct)) / 100.0))
        if r32(r32(dltsom1e[SRFC]) + r32(som1e[SRFC])) < r32(-r32(0.0001)):
            erramt = r32(r32(r32(erramt) + r32(dltsom1e[SRFC])) + r32(som1e[SRFC]))
            dltsom1e[SRFC] = -som1e[SRFC]
