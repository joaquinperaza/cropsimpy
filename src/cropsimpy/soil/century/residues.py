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
from cropsimpy.soil.organic import ipsoil, ipsoil_restype, residue_types

if TYPE_CHECKING:
    from cropsimpy.management.residue import OMAData
    from cropsimpy.soil.century.century import Century
    from cropsimpy.soil.mulch import Mulch

SRFC = 0
N = 1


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

    if resc[lay] < 0.001:
        return

    # The N of the residue, from its carbon and its C:N ratio
    if resce[lay] > 0.0:
        rese[lay] = resc[lay] / resce[lay]
    else:
        rese[lay] = 0.0

    if lay != SRFC and n_elems > 0:
        # Direct absorption of mineral N by residue that is poor in N
        dirabs = (
            c.frdae[N]
            * c.aminrl[lay]
            / dlayr[lay]
            * min((resc[lay] / dlayr[lay]) / (c.resdax / 20.0), 1.0)
        )

        if rese[lay] + dirabs > 1.0e-5:
            resce[lay] = resc[lay] / (rese[lay] + dirabs)
        else:
            resce[lay] = 0.0

        if rese[lay] > 1.0e-5:
            resce[lay] = min(resc[lay] / rese[lay], max(c.cedam[N], resce[lay]))
        else:
            resce[lay] = max(c.cedam[N], resce[lay])

        dirabs = resc[lay] / resce[lay] - rese[lay]

        dirabs = min(dirabs, c.aminrl[lay])
        dirabs = max(dirabs, 0.0)

        rese[lay] = rese[lay] + dirabs

        immob[lay] = immob[lay] + dirabs

    if n_elems > 0:
        frnres = rese[lay] / (resc[lay] * 2.5)
    else:
        frnres = 0.0

    if frnres > 0.0001:
        lnres = frlres[lay] / frnres
    else:
        lnres = 0.0

    frmet = c.frmeti - c.frmets * lnres

    if (1.0 - frmet) < frlres[lay]:
        frmet = 1.0 - frlres[lay]

    if frmet < 0.0:
        c.frmetflag = True
        frmet = 0.20
    elif frmet > 1.0:
        c.frmetflag = True
        frmet = 1.0

    frmet = max(frmet, 0.20)

    addmetabc = resc[lay] * frmet
    addmetabc = max(addmetabc, 0.0)
    dltmetabc[lay] = dltmetabc[lay] + addmetabc

    addstrucc = resc[lay] - addmetabc
    addstrucc = max(addstrucc, 0.0)
    dltstrucc[lay] = dltstrucc[lay] + addstrucc

    addligc = frlres[lay] * resc[lay]
    dltligc[lay] = dltligc[lay] + addligc

    elements = [(rese[lay], N, dltmetabe, dltstruce)] if n_elems else []
    if n_elems > 1:
        metabolic = c.metabe_p if initial else c.dltmetabe_p
        structural = c.struce_p if initial else c.dltstruce_p
        elements.append((added_p, 2, metabolic, structural))
    for amount, element, metabolic, structural in elements:
        addstruce = addstrucc / c.cestr[element]
        addmetabe = amount - addstruce

        if addmetabe < -1.0e-6:
            # AMFCOUNT keeps its value for the whole session: the warning comes once.
            if c.memory.amfcount < 1:
                c.addmetabeflag = True
            c.memory.amfcount = c.memory.amfcount + 1
            addmetabe = 0.0
            addstruce = amount

        structural[lay] += addstruce
        metabolic[lay] += addmetabe

    resc[lay] = 0.0
    if n_elems >= 1:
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
            sensum = sensum + value
        c.sensum = sensum
        if sensum < 1.0e-10:
            return False

        n_elems = c.n_elems
        nlayr = c.soilprop.nlayr
        saved = self.saved
        resc, rese, resce, frlres = saved.resc, saved.rese, saved.resce, saved.frlres
        if senp is None:
            senp = [0.0] * (NL + 1)
        if n_elems > 1:
            for layer in range(nlayr + 1):
                c.cumsenp += senp[layer]
        # RESE = SENESCE % RESE
        for layer in range(NL + 1):
            rese[layer] = sene[layer]
        addc = senwt[0] * 0.40  # kg[C]/ha
        addlig = senlig[0]  # kg[lignin]/ha
        if n_elems > 0:
            self.addn = sene[0]  # kg[N]/ha
        addn = self.addn

        resc[SRFC] = addc

        if mulch.mulchmass > 1.0e-6:
            total = mulch.mulchmass + senwt[0]
            mulch.mulch_am = (mulch.mulch_am * mulch.mulchmass + self.sen_am * senwt[0]) / total
            mulch.mul_extfac = (
                mulch.mul_extfac * mulch.mulchmass + self.sen_extfac * senwt[0]
            ) / total
            mulch.mul_watfac = (
                mulch.mul_watfac * mulch.mulchmass + self.sen_watfac * senwt[0]
            ) / total
        else:
            mulch.mulch_am = self.sen_am
            mulch.mul_extfac = self.sen_extfac
            mulch.mul_watfac = self.sen_watfac

        if addn > 1.0e-5:
            resce[SRFC] = addc / addn
        else:
            resce[SRFC] = 0.0

        if addc > 1.0e-5:
            frlres[SRFC] = addlig / (addc * 2.5)
        else:
            frlres[SRFC] = 0.0

        partit_c(c, frlres, SRFC, resc, rese, resce, c.dltligc, c.dltmetabc, c.dltmetabe,
                 c.dltstrucc, c.dltstruce, c.immob, senp[0] if senp[0] > 1.e-5 else 0.0)  # fmt: skip

        self.senessumc = self.senessumc + addc
        if n_elems > 0:
            self.senessumn = self.senessumn + addn

        addn = 0.0
        self.addn = 0.0

        for layer in range(1, nlayr + 1):
            addc = senwt[layer] * 0.40  # kg[C]/ha
            addlig = senlig[layer]  # kg[lignin]/ha
            if n_elems > 0:
                addn = sene[layer]  # kg[N]/ha

            resc[layer] = addc
            if addn > 1.0e-5:
                resce[layer] = resc[layer] / addn
            else:
                resce[layer] = 0.0

            if addc > 1.0e-5:
                frlres[layer] = addlig / (addc * 2.5)
            else:
                frlres[layer] = 0.0

            partit_c(c, frlres, layer, resc, rese, resce, c.dltligc, c.dltmetabc, c.dltmetabe,
                     c.dltstrucc, c.dltstruce, c.immob, senp[layer] if senp[layer] > 1.e-5 else 0.0)  # fmt: skip

            self.senessumc = self.senessumc + addc
            if n_elems > 0:
                self.senessumn = self.senessumn + addn

            addn = 0.0
        self.addn = 0.0
        return True


class RPlace:
    """The residues and organic fertilizers applied, added to the litter pools (``RPLACE_C``)."""

    def __init__(self) -> None:
        self.saved = ResidueSaved()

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
        if mulch.mulchmass + ressrf > 1.0e-6:
            total = mulch.mulchmass + ressrf
            mulch.mulch_am = (mulch.mulch_am * mulch.mulchmass + res_am * ressrf) / total
            mulch.mul_extfac = (mulch.mul_extfac * mulch.mulchmass + extfac * ressrf) / total
            mulch.mul_watfac = (mulch.mul_watfac * mulch.mulchmass + res_watfac * ressrf) / total
            mulch.newmulch = ressrf
        else:
            mulch.mulch_am = res_am
            mulch.mul_watfac = res_watfac
            mulch.mul_extfac = extfac
            mulch.newmulch = 0.0

        ressol = 0.0
        for layer in range(1, nlayr + 1):
            ressol = ressol + reswt[layer]

        if ressrf > 0.0:
            resc[SRFC] = ressrf * 0.40

            if n_elems >= 1:
                if rese[SRFC] > 1.0e-6:
                    resce[SRFC] = resc[SRFC] / rese[SRFC]
                else:
                    resce[SRFC] = 0.0

            frlres[SRFC] = reslig[SRFC] / reswt[SRFC]

            added_p = omadata.resp[0] if n_elems > 1 and omadata.resp[0] > 1.0e-6 else 0.0
            partit_c(c, frlres, SRFC, resc, rese, resce, c.dltligc, c.dltmetabc, c.dltmetabe,
                     c.dltstrucc, c.dltstruce, c.immob, added_p)  # fmt: skip

        if ressol > 0.001:
            for layer in range(1, nlayr + 1):
                resc[layer] = reswt[layer] * 0.40

                if n_elems >= 1:
                    if rese[layer] > 0.0:
                        resce[layer] = resc[layer] / rese[layer]
                    else:
                        resce[layer] = 0.0

                if reswt[layer] > 1.0e-5:
                    frlres[layer] = reslig[layer] / reswt[layer]
                else:
                    frlres[layer] = 0.0

                partit_c(c, frlres, layer, resc, rese, resce, c.dltligc, c.dltmetabc,
                         c.dltmetabe, c.dltstrucc, c.dltstruce, c.immob, omadata.resp[layer] if n_elems > 1 else 0.0)  # fmt: skip


def _ipsoil_restype(restype: str):
    """``IPSOIL`` with a residue material: warns when the material is not in the file."""
    if restype != "     " and all(kind.restype != restype for kind in residue_types()):
        warning("IPSOIL", [f"Residue type: {restype[:5]:5s} not valid.",
                           "Default residue characteristics will be used."])  # fmt: skip
    return ipsoil_restype(restype)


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
    if n_elems > 1:
        elements.append(
            (c.metabe_p, c.struce_p, c.som1e_p, c.dltmetabe_p, c.dltstruce_p, c.dltsom1e_p)
        )
    erramt = 0.0

    if mixdep < 0.001:
        return
    if mixpct < 0.001:
        return

    depth = 0.0
    iout = 1
    fr = 0.0
    for layer in range(1, nlayr + 1):
        hold = depth
        depth = depth + dlayr[layer]

        if mixdep <= depth:
            if mixdep > 1.0e-4:
                fr = (mixdep - hold) / mixdep
            iout = 2
        elif mixdep > 1.0e-4:
            fr = dlayr[layer] / mixdep

        dltmetabc[layer] = dltmetabc[layer] + metabc[SRFC] * fr * mixpct / 100.0
        dltstrucc[layer] = dltstrucc[layer] + strucc[SRFC] * fr * mixpct / 100.0
        dltligc[layer] = dltligc[layer] + ligc[SRFC] * fr * mixpct / 100.0
        dltsom1c[layer] = dltsom1c[layer] + som1c[SRFC] * fr * mixpct / 100.0

        for metabe, struce, som1e, dltmetabe, dltstruce, dltsom1e in elements:
            dltmetabe[layer] = dltmetabe[layer] + metabe[SRFC] * fr * mixpct / 100.0
            # The Fortran tests the surface here, and corrects the layer
            if dltmetabe[SRFC] + metabe[SRFC] < -1.0e-4:
                erramt = erramt + dltmetabe[layer] + metabe[layer]
                dltmetabe[layer] = -metabe[layer]

            dltstruce[layer] = dltstruce[layer] + struce[SRFC] * fr * mixpct / 100.0
            if dltstruce[layer] + struce[layer] < -1.0e-4:
                erramt = erramt + dltstruce[layer] + struce[layer]
                dltstruce[layer] = -struce[layer]

            dltsom1e[layer] = dltsom1e[layer] + som1e[SRFC] * fr * mixpct / 100.0
            if dltsom1e[layer] + som1e[layer] < -1.0e-4:
                erramt = erramt + dltsom1e[layer] + som1e[layer]
                dltsom1e[layer] = -som1e[layer]

        if iout == 2:
            break

    dltmetabc[SRFC] = dltmetabc[SRFC] - metabc[SRFC] * mixpct / 100.0
    dltstrucc[SRFC] = dltstrucc[SRFC] - strucc[SRFC] * mixpct / 100.0
    dltligc[SRFC] = dltligc[SRFC] - ligc[SRFC] * mixpct / 100.0
    dltsom1c[SRFC] = dltsom1c[SRFC] - som1c[SRFC] * mixpct / 100.0

    for metabe, struce, som1e, dltmetabe, dltstruce, dltsom1e in elements:
        dltmetabe[SRFC] = dltmetabe[SRFC] - metabe[SRFC] * mixpct / 100.0
        if dltmetabe[SRFC] + metabe[SRFC] < -1.0e-4:
            erramt = erramt + dltmetabe[SRFC] + metabe[SRFC]
            dltmetabe[SRFC] = -metabe[SRFC]

        dltstruce[SRFC] = dltstruce[SRFC] - struce[SRFC] * mixpct / 100.0
        if dltstruce[SRFC] + struce[SRFC] < -1.0e-4:
            erramt = erramt + dltstruce[SRFC] + struce[SRFC]
            dltstruce[SRFC] = -struce[SRFC]

        dltsom1e[SRFC] = dltsom1e[SRFC] - som1e[SRFC] * mixpct / 100.0
        if dltsom1e[SRFC] + som1e[SRFC] < -1.0e-4:
            erramt = erramt + dltsom1e[SRFC] + som1e[SRFC]
            dltsom1e[SRFC] = -som1e[SRFC]
