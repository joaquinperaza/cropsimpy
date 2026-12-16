"""Phosphorus in the plant: demand, uptake, partitioning and stress (DSSAT-CSM Generic-PlantP).

DSSAT-CSM has one plant phosphorus model that each crop model calls through a routine of its
own: the crop translates its plant parts into four components (shoot, root, shell and seed,
in kg/ha) and its development into two fractions of physiological time (from emergence to the
second critical stage, and from it to physiological maturity), and the generic model computes
the P of each component.

The species file (section ``*PHOSPHORUS``) gives the optimum and the minimum P concentration
of each component at three stages (emergence, the second stage and maturity), the maximum and
the minimum N:P ratio of the vegetative tissue, the stress thresholds and the fraction of the
P of the vegetative tissue that can be mobilized in a day. Between the stages the
concentrations are interpolated (`pvalue`).

Each day the demand of each component is the P that it lacks to reach its optimum
concentration (``P_Demand``); a component above it builds a pool of P that can be mobilized to
the others. The plant takes up the demand from the soluble P next to its roots, in the layers
that have roots, less when the N:P ratio of its vegetative tissue is below the minimum
(`p_uptake`). The uptake goes first to the seed, then to the shell, then to the shoot and the
root in proportion to their demand; when the seed lacks it, P is mined from the vegetative
tissue (``P_Partition``). The P stress is the ratio of the concentration of the shoot above
its minimum to the range from the minimum to the optimum: below a threshold it reduces
photosynthesis (``PStres1``) and below another the growth of leaves and stems (``PStres2``).

The soil P model needs the volume of soil in contact with the roots: `RootSoilVol` computes
the fraction of each layer that the roots reach (``FracRts``), a cylinder around the roots
whose radius the species file gives. A band or a hill of fertilizer applied before the roots
reach a layer starts that volume (the soil model calls it); the routine and its memory are
shared by the plant and the soil, as in DSSAT-CSM.

CERES-Maize calls the model through `PCeres` (``P_Ceres``), which also gives the P of the
senesced leaves and roots to the soil. CROPGRO soybean uses the component masses and
physiological stages supplied by `cropsimpy.crops.crgro.phosphorus.PCgro`. The daily ``PlantP.OUT`` and the seasonal plant P
balance, ``PlantPBal.OUT``, come from ``OpPlantP`` (`OpPlantP`).

Arrays keep their Fortran indices: index 0 is not used (the surface, for the senesced matter).

Fortran source: ``Plant/Generic-PlantP/P_Plant.for`` (``P_Plant``),
``Plant/Generic-PlantP/PPlantSubs.for`` (``PValue``, ``P_Demand``, ``P_Partition``),
``Plant/Generic-PlantP/P_Uptake.for``, ``Plant/Generic-PlantP/P_IPPLNT.for``,
``Plant/Generic-PlantP/RootSoilVol.for``, ``Plant/Generic-PlantP/OpPlantP.for`` and
``Plant/Generic-PlantP/P_CERES.for`` (``P_Ceres``).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from cropsimpy.core.dates import timdif, yr_doy
from cropsimpy.core.fortran import NL, f_fmt, single
from cropsimpy.core.messages import info, warning
from cropsimpy.core.precision import crop_real
from cropsimpy.crops.genotype import Species

# The codes under which the reader of the species file keeps the rows of its *PHOSPHORUS
# section (cropsimpy.io.genotype), in the order that P_IPPLNT reads them
PHOSPHORUS_ROWS = (
    "PCSHUTOPT", "PCLEAFOPT", "PCSTEMOPT", "PCROOTOPT", "PCSHELOPT", "PCSEEDOPT",
    "PCSHUTMIN", "PCLEAFMIN", "PCSTEMMIN", "PCROOTMIN", "PCSHELMIN", "PCSEEDMIN",
    "N2PMAX", "N2PMIN",
)  # fmt: skip

_PI = single(3.14159265)  # PI of ModuleDefs, a REAL
SEASINIT, EMERG, INTEGR, OUTPUT, SEASEND = 2, 3, 4, 5, 6  # The phases of ModuleDefs


@dataclass
class PlantPParameters:
    """The phosphorus coefficients of a species (``P_IPPLNT``): concentrations in g[P]/g.

    Each concentration and N:P ratio holds the values of the three critical stages, from
    index 1 (index 0 is not used).
    """

    pcshutopt: list[float]  # Optimum concentration of the shoot
    pcleafopt: list[float]  # Optimum concentration of the leaf
    pcstemopt: list[float]  # Optimum concentration of the stem
    pcrootopt: list[float]  # Optimum concentration of the root
    pcshelopt: list[float]  # Optimum concentration of the shell
    pcseedopt: list[float]  # Optimum concentration of the seed
    pcshutmin: list[float]  # Minimum concentration of the shoot
    pcleafmin: list[float]  # Minimum concentration of the leaf
    pcstemmin: list[float]  # Minimum concentration of the stem
    pcrootmin: list[float]  # Minimum concentration of the root
    pcshelmin: list[float]  # Minimum concentration of the shell
    pcseedmin: list[float]  # Minimum concentration of the seed
    n2pmax: list[float]  # Maximum N:P ratio of the vegetative tissue
    n2pmin: list[float]  # Minimum N:P ratio of the vegetative tissue
    sratphoto: float = 0.0  # Stress ratio below which photosynthesis is reduced
    sratpart: float = 0.0  # Stress ratio below which partitioning is affected
    fracpmobil: float = 0.0  # Fraction of the vegetative P that can be mobilized in a day
    fracpuptake: float = 0.0  # Read, not used
    useshoots: bool = True  # The shoot is given, not its leaf and stem


def _empty() -> list[float]:
    return [0.0, 0.0, 0.0, 0.0]


def p_ipplnt(species: Species) -> PlantPParameters:
    """Read the phosphorus coefficients of a species (``P_IPPLNT``).

    DSSAT-CSM stops when the species file has no ``*PHOSPHORUS`` section or lacks a required
    value: so does this function, with ``ValueError``.
    """
    coefficients = species.coefficients
    if "PCSHUTOPT" not in coefficients:
        warning(
            "PPLANT",
            [
                "Phosphorus input section not found in species file.",
                "",
                "Can not simulate phosphorus for this crop. Program will stop.",
            ],
        )
        raise ValueError(
            "the species file has no *PHOSPHORUS section: DSSAT-CSM cannot simulate the "
            "phosphorus of this crop and stops"
        )

    # P_IPPLNT reads the species table as REAL. Keep the original precision
    # when PValue takes the difference between consecutive stage targets.
    f = single if crop_real() else float

    def row(code: str, size: int = 3) -> list[float]:
        values = [f(value) for value in coefficients.get(code, [])[:size]]
        return [0.0, *values, *([0.0] * (size - len(values)))]

    p = PlantPParameters(*(row(code) for code in PHOSPHORUS_ROWS))
    p.sratphoto = row("SRATPHOTO", 1)[1]
    p.sratpart = row("SRATPART", 1)[1]
    p.fracpmobil = row("FRACPMOBIL", 1)[1]
    p.fracpuptake = row("FRACPUPTAKE", 1)[1]
    missing = []
    if p.pcshutopt[1] < 0.0 or p.pcshutopt[2] < 0.0 or p.pcshutopt[3] < 0.0:
        p.useshoots = False
    if not p.useshoots and (
        min(p.pcleafopt[1:]) < 0.0 or min(p.pcstemopt[1:]) < 0.0
    ):  # fmt: skip
        missing.append(" Optimum P data missing for Leaf, Stem or Shoot.")
    if min(p.pcrootopt[1:]) < 0.0:
        missing.append(" Optimum P data missing for root.")
    if p.useshoots and min(p.pcshutmin[1:]) < 0.0:
        missing.append(" Minimum P data missing for Shoots.")
    if not p.useshoots and (min(p.pcleafmin[1:]) < 0.0 or min(p.pcstemmin[1:]) < 0.0):
        missing.append(" Minimum P data missing for Leaf or Stem.")
    if min(p.pcrootmin[1:]) < 0.0:
        missing.append(" Minimum P data missing for root.")
    if missing:
        warning("PPLANT", missing)
        raise ValueError(
            "the *PHOSPHORUS section of the species file lacks required values: DSSAT-CSM stops"
        )
    return p


class RootSoilVol:
    """The fraction of the soil of each layer in contact with roots (``RootSoilVol``).

    `fracrts` is the array ``FracRts`` that ``LAND`` passes to the plant and to the soil: the
    plant P model updates it as the roots grow, and the soil P model starts it in a layer that
    receives a band or a hill of fertilizer before the roots reach it. The other attributes are
    what the routine keeps (``SAVE``): they are set when a crop starts its season, and go on
    from one run of a session to the next (a fallow does not set them).
    """

    def __init__(self) -> None:
        self.fracrts: list[float] = [0.0] * (NL + 1)  # Fraction of each layer, 0-1
        self.plantpop = 0.0  # Plants per m2
        self.rowspc = 0.0  # Row spacing, m
        self.rootrad = 0.0  # Radius of the soil around a root from which P is taken, m
        self.first = False  # The roots have not grown yet

    def seasinit(
        self, iswpho: str, plants: float, pltpop: float, rowspc: float, species: Species | None
    ) -> None:
        """Start the season of a crop (``SEASINIT``).

        ``plants`` and ``pltpop`` are the plant populations at seeding and at emergence and
        ``rowspc`` the row spacing (cm), as the input module writes them.
        """
        fracrts = self.fracrts
        for layer in range(NL + 1):
            fracrts[layer] = 0.0
        if iswpho == "N":
            return
        self.plantpop = pltpop
        if self.plantpop < 1.0e-3:
            self.plantpop = plants
        self.rowspc = rowspc / 100.0
        self.first = True
        coefficients = species.coefficients if species is not None else {}
        if "PCSHUTOPT" not in coefficients:
            warning(
                "RTSOLV",
                [
                    "Phosphorus input section not found in species file.",
                    "",
                    "Can not simulate phosphorus for this crop. Program will stop.",
                ],
            )
            raise ValueError(
                "the species file has no *PHOSPHORUS section: DSSAT-CSM cannot simulate the "
                "phosphorus of this crop and stops"
            )
        values = coefficients.get("ROOTRAD")
        self.rootrad = values[0] if values else -99.0
        if self.rootrad < 1.0e-6:
            self.rootrad = 0.002  # Default value, 2 mm
        info(
            "RTSOLV",
            [f"Radius around root from which P can be extracted = {f_fmt(self.rootrad, 7, 4)} mm"],
        )

    def band(self, iswpho: str, layer: int, apptype: str) -> None:
        """Start the root zone of a layer that receives a band or a hill of fertilizer.

        ``apptype`` is the placement of the fertilizer (``BANDED``, ``HILL``, ``POINT``...).
        """
        if iswpho == "N":
            return
        if apptype.strip() in ("HILL", "POINT"):  # 5 cm x 5 cm square
            fracrootvol = 0.05 * 0.05 * self.plantpop
        elif self.rowspc > 1.0e-6:  # A 5 cm band
            fracrootvol = 0.05 / self.rowspc
        else:
            fracrootvol = 0.05
        fracrts = self.fracrts
        fracrts[layer] = max(fracrts[layer], fracrootvol)
        fracrts[layer] = min(fracrts[layer], 1.0)

    def grow(
        self,
        iswpho: str,
        dlayr: Sequence[float],
        ds: Sequence[float],
        nlayr: int,
        pltpop: float,
        rlv: Sequence[float],
        rtdep: float,
    ) -> None:
        """Update the root zone as the roots grow (``RATE`` or ``INTEGR`` of the plant)."""
        if iswpho == "N":
            return
        fracrts = self.fracrts
        rlvtot = 0.0
        for layer in range(1, NL + 1):
            rlvtot = rlvtot + rlv[layer]
        if rlvtot < 1.0e-5:
            self.first = True
        elif self.first:
            # The first roots: a square of 5 cm around each plant, down to the root depth
            for layer in range(1, nlayr + 1):
                if layer == 1 or ds[layer] < rtdep:
                    z = dlayr[layer]
                else:
                    z = rtdep - ds[layer - 1]
                fracrootvol = (0.05 * 0.05 * z / dlayr[layer]) * pltpop
                fracrts[layer] = max(fracrts[layer], fracrootvol)
                fracrts[layer] = min(fracrts[layer], 1.0, z / dlayr[layer] * 0.05 / self.rowspc)
                if z < dlayr[layer]:
                    break
            self.first = False
        else:
            # A cylinder around the roots
            rootrad = self.rootrad
            for layer in range(1, nlayr + 1):
                fracrootvol = rlv[layer] * _PI * rootrad * rootrad * 1.0e4
                fracrts[layer] = max(fracrootvol, fracrts[layer])
                fracrts[layer] = min(1.0, fracrts[layer])
                if fracrts[layer] > 0.99:
                    fracrts[layer] = 1.0


# Fortran stores the component masses, their target concentrations and the P pools
# as REAL. Keep that precision at these boundaries. When concentrations approach the
# optimum the daily demand is a small difference of two much larger amounts, and
# excess P is remobilized on later days.
def pvalue(phfrac1: float, phfrac2: float, parray: Sequence[float]) -> float:
    """Interpolate at the three critical stages (``PValue``)."""
    if phfrac1 < 1.0e-5:
        value = parray[1]  # Prior to emergence
    elif phfrac1 < 1.0:
        change = single(parray[1] - parray[2])
        value = single(parray[1] - single(change * phfrac1))
    elif phfrac2 < 1.0:
        change = single(parray[2] - parray[3])
        value = single(parray[2] - single(change * phfrac2))
    else:
        value = parray[3]  # From the third stage to harvest
    return max(0.0, value)


class PDemand:
    """The P demand of the plant components and their pools of mobile P (``P_Demand``).

    The pools of mobile P are what the routine keeps from one day to the next.
    """

    def __init__(self) -> None:
        self.pshutmobpool = 0.0
        self.prootmobpool = 0.0
        self.pshelmobpool = 0.0
        self.pseedmobpool = 0.0

    def seasinit(self) -> None:
        self.pshutmobpool = 0.0
        self.prootmobpool = 0.0
        self.pshelmobpool = 0.0
        self.pseedmobpool = 0.0

    def integr(self, pp: "PPlant") -> None:
        """Compute today's demands, and move the mobile P of a component to the others.

        Changes the demands and the daily changes of P of ``pp`` (a `PPlant`).
        """
        shutpmin = single(pp.shut_kg * pp.pconc_shut_min)
        rootpmin = single(pp.root_kg * pp.pconc_root_min)
        shelpmin = single(pp.shel_kg * pp.pconc_shel_min)

        shutpopt = single(pp.shut_kg * pp.pconc_shut_opt)
        rootpopt = single(pp.root_kg * pp.pconc_root_opt)
        shelpopt = single(pp.shel_kg * pp.pconc_shel_opt)
        seedpopt = single(pp.seed_kg * pp.pconc_seed_opt)

        # Shoots
        pshutdem = shutpopt - pp.pshut_kg
        if pshutdem < 0.0:
            self.pshutmobpool = self.pshutmobpool - pshutdem  # (neg. val.)
            pshutdem = 0.0
        # Roots
        prootdem = rootpopt - pp.proot_kg
        if prootdem < 0.0:
            self.prootmobpool = self.prootmobpool - prootdem
            prootdem = 0.0
        # Shell
        psheldem = shelpopt - pp.pshel_kg
        if psheldem < 0.0:
            self.pshelmobpool = self.pshelmobpool - psheldem
            psheldem = 0.0
        # Seed: no mobilization pool
        pseeddem = seedpopt - pp.pseed_kg
        pseeddem = max(0.0, pseeddem)

        # Shoots
        self.pshutmobpool = max(0.0, pp.shutmob * pp.pconc_shut) + self.pshutmobpool
        pshutmobtoday = min(self.pshutmobpool, pp.pshut_kg - shutpmin)
        if pshutdem >= pshutmobtoday:
            self.pshutmobpool = self.pshutmobpool - pshutmobtoday
            pshutdem = pshutdem - pshutmobtoday
            pshutmobtoday = 0.0
        else:
            self.pshutmobpool = self.pshutmobpool - pshutdem
            pshutmobtoday = pshutmobtoday - pshutdem
            pshutdem = 0.0
        # Roots
        self.prootmobpool = max(0.0, pp.rootmob * pp.pconc_root) + self.prootmobpool
        prootmobtoday = min(self.prootmobpool, pp.proot_kg - rootpmin)
        if prootdem >= prootmobtoday:
            self.prootmobpool = self.prootmobpool - prootmobtoday
            prootdem = prootdem - prootmobtoday
            prootmobtoday = 0.0
        else:
            self.prootmobpool = self.prootmobpool - prootdem
            prootmobtoday = prootmobtoday - prootdem
            prootdem = 0.0
        # Shell
        self.pshelmobpool = max(0.0, pp.shelmob * pp.pconc_shel) + self.pshelmobpool
        pshelmobtoday = min(self.pshelmobpool, pp.pshel_kg - shelpmin)
        if psheldem >= pshelmobtoday:
            self.pshelmobpool = self.pshelmobpool - pshelmobtoday
            psheldem = psheldem - pshelmobtoday
            pshelmobtoday = 0.0
        else:
            self.pshelmobpool = self.pshelmobpool - psheldem
            pshelmobtoday = pshelmobtoday - psheldem
            psheldem = 0.0

        if pshutmobtoday > 1.0e-5 and pseeddem > 1.0e-5:
            if pseeddem >= pshutmobtoday:
                pp.deltpseed = pp.deltpseed + pshutmobtoday
                pp.deltpshut = pp.deltpshut - pshutmobtoday
                pseeddem = pseeddem - pshutmobtoday
                pshutmobtoday = 0.0
            else:
                pp.deltpseed = pp.deltpseed + pseeddem
                pp.deltpshut = pp.deltpshut - pseeddem
                pshutmobtoday = pshutmobtoday - pseeddem
                pseeddem = 0.0
        if pshutmobtoday > 1.0e-5 and psheldem > 1.0e-5:
            if psheldem >= pshutmobtoday:
                pp.deltpshel = pp.deltpshel + pshutmobtoday
                pp.deltpshut = pp.deltpshut - pshutmobtoday
                psheldem = psheldem - pshutmobtoday
                pshutmobtoday = 0.0
            else:
                pp.deltpshel = pp.deltpshel + psheldem
                pp.deltpshut = pp.deltpshut - psheldem
                pshutmobtoday = pshutmobtoday - psheldem
                psheldem = 0.0
        if prootmobtoday > 1.0e-5 and pseeddem > 1.0e-5:
            if pseeddem >= prootmobtoday:
                pp.deltpseed = pp.deltpseed + prootmobtoday
                pp.deltproot = pp.deltproot - prootmobtoday
                pseeddem = pseeddem - prootmobtoday
                prootmobtoday = 0.0
            else:
                pp.deltpseed = pp.deltpseed + pseeddem
                pp.deltproot = pp.deltproot - pseeddem
                prootmobtoday = prootmobtoday - pseeddem
                pseeddem = 0.0
        if prootmobtoday > 1.0e-5 and psheldem > 1.0e-5:
            if psheldem >= prootmobtoday:
                pp.deltpshel = pp.deltpshel + prootmobtoday
                pp.deltproot = pp.deltproot - prootmobtoday
                psheldem = psheldem - prootmobtoday
                prootmobtoday = 0.0
            else:
                pp.deltpshel = pp.deltpshel + psheldem
                pp.deltproot = pp.deltproot - psheldem
                prootmobtoday = prootmobtoday - psheldem
                psheldem = 0.0
        if pshelmobtoday > 1.0e-5 and pseeddem > 1.0e-5:
            if pseeddem >= pshelmobtoday:
                pp.deltpseed = pp.deltpseed + pshelmobtoday
                pp.deltpshel = pp.deltpshel - pshelmobtoday
                pseeddem = pseeddem - pshelmobtoday
                pshelmobtoday = 0.0
            else:
                pp.deltpseed = pp.deltpseed + pseeddem
                pp.deltpshel = pp.deltpshel - pseeddem
                pshelmobtoday = pshelmobtoday - pseeddem
                pseeddem = 0.0

        self.pshutmobpool = self.pshutmobpool + pshutmobtoday
        self.prootmobpool = self.prootmobpool + prootmobtoday
        self.pshelmobpool = self.pshelmobpool + pshelmobtoday

        pp.pshutdem = pshutdem
        pp.prootdem = prootdem
        pp.psheldem = psheldem
        pp.pseeddem = pseeddem
        pp.ptotdem = pshutdem + prootdem + psheldem + pseeddem


def p_partition(pp: "PPlant") -> None:
    """Partition today's P uptake among the plant components (``P_Partition``).

    The seed first, mining the vegetative tissue if the uptake is not enough, then the shell,
    then the shoot and the root in proportion to their demand. Changes the daily changes of
    P of ``pp`` (a `PPlant`). The fractions of the mined P are what the routine keeps: they
    are set only when there is P to mine.
    """
    shutpmin = pp.pconc_shut_min * pp.shut_kg
    prootmin = pp.pconc_root_min * pp.root_kg
    pshelmin = pp.pconc_shel_min * pp.shel_kg

    pmine_avail = pp.pshut_kg + pp.proot_kg + pp.pshel_kg - shutpmin - prootmin - pshelmin
    p_mobil_max = max(0.0, pp.params.fracpmobil * pmine_avail)

    if pmine_avail > 0.0:
        pp.shutminefrac = (pp.pshut_kg - shutpmin) / pmine_avail
        pp.rootminefrac = (pp.proot_kg - prootmin) / pmine_avail
        pp.shelminefrac = 1.0 - pp.shutminefrac - pp.rootminefrac

    pmined = 0.0
    psupply = pp.puptakeprof  # P to be partitioned

    if 0.0 < pp.pseeddem <= psupply:
        # Supply for seeds met with some left over
        pp.deltpseed = pp.deltpseed + pp.pseeddem
        psupply = psupply - pp.pseeddem
    elif pp.pseeddem > 0.0 and pp.pseeddem > psupply:
        # P mining from vegetative tissue to meet the P demand of the seeds
        pmined = min(pp.pseeddem - psupply, p_mobil_max)
        pp.deltpseed = pp.deltpseed + psupply + pmined
        psupply = 0.0
    else:
        pp.deltpseed = pp.deltpseed + 0.0  # No demand for seed

    if pp.psheldem > 0.0 and psupply > 0.0:
        add = min(pp.psheldem, psupply)
        pp.deltpshel = pp.deltpshel + add
        psupply = psupply - add
    elif pmined > 0.0:
        # P mined from shells for seed growth
        pp.deltpshel = pp.deltpshel - pmined * pp.shelminefrac
        psupply = 0.0
    else:
        pp.deltpshel = pp.deltpshel + 0.0  # No demand for shell

    if pp.pshutdem + pp.prootdem > 0.0 and psupply > 0.0:
        # The remaining P to shoots and roots, in proportion to their demand
        demand = pp.pshutdem + pp.prootdem
        pp.deltpshut = pp.deltpshut + pp.pshutdem / demand * psupply
        pp.deltproot = pp.deltproot + pp.prootdem / demand * psupply
        psupply = 0.0
    elif pmined > 0.0:
        # The mined P, taken from the shoots and the roots
        pp.deltpshut = pp.deltpshut - pmined * pp.shutminefrac
        pp.deltproot = pp.deltproot - pmined * pp.rootminefrac
    else:
        pp.deltpshut = pp.deltpshut + 0.0
        pp.deltproot = pp.deltproot + 0.0


def p_uptake(
    pp: "PPlant",
    n2p_min: float,
    pcnveg: float,
    rlv: Sequence[float],
    spi_avail: Sequence[float],
    soilprop: Any,
) -> None:
    """Take up today's P demand from the soil (``P_Uptake``, its ``INTEGR`` phase).

    The P available in each layer with roots (``spi_avail``, kg/ha) supplies the demand; when
    the N:P ratio of the vegetative tissue (``pcnveg``, % N, over yesterday's P
    concentration) is below its minimum (``n2p_min``) the uptake is reduced, with a warning.
    Sets ``pp.puptake`` (by layer), ``pp.puptakeprof`` and ``pp.n2p``.
    """
    puptake = pp.puptake
    for layer in range(NL + 1):
        puptake[layer] = 0.0
    if pp.ptotdem < 1.0e-4:
        return

    ds = soilprop.ds
    dlayr = soilprop.dlayr
    nlayr = soilprop.nlayr

    p_supply = [0.0] * (NL + 1)
    p_supplyprof = 0.0
    for layer in range(1, nlayr + 1):
        if rlv[layer] > 1.0e-6:
            p_supply[layer] = spi_avail[layer]  # kg/ha by layer
            p_supplyprof = p_supplyprof + p_supply[layer]

    pp.puptakeprof = min(p_supplyprof, pp.ptotdem)

    if pp.puptakeprof > 1.0e-5:
        if abs(pp.puptakeprof - p_supplyprof) < 1.0e-5:
            for layer in range(NL + 1):
                puptake[layer] = p_supply[layer]
        else:
            for layer in range(1, nlayr + 1):
                puptake[layer] = p_supply[layer] * pp.puptakeprof / p_supplyprof

    # The mean root length density of the profile (not used)
    rlvtot = 0.0
    for layer in range(1, nlayr + 1):
        rlvtot = rlvtot + rlv[layer] * dlayr[layer]
    rlvtot = rlvtot / ds[nlayr]

    if pp.pconc_veg > 1.0e-6:  # PConc_Veg from yesterday
        pp.n2p = pcnveg / pp.pconc_veg  # PCNVeg from today
    else:
        pp.n2p = -99.0

    if 1.0e-6 < pp.n2p < n2p_min:
        pup_reduce = pp.n2p / n2p_min
        warning(
            "PUPTAK",
            [
                f"N:P ratio of {f_fmt(pp.n2p, 5, 1)} is below minimum of {f_fmt(n2p_min, 5, 1)}.",
                f"Daily P uptake will be reduced by a factor of {f_fmt(pup_reduce, 5, 2)}.",
            ],
        )
        for layer in range(NL + 1):
            puptake[layer] = pup_reduce * puptake[layer]
        pp.puptakeprof = pup_reduce * pp.puptakeprof


class PPlant:
    """The generic plant phosphorus model of a crop (``P_Plant``): one method per phase.

    Its attributes are the variables that ``P_Plant`` and the routines it calls keep, by their
    Fortran names in lowercase: the masses of the components (kg/ha), their P (kg/ha) and P
    concentrations (fractions), their optimum and minimum concentrations of the day, the
    demands and the stresses.
    """

    def __init__(self) -> None:
        self.params: PlantPParameters | None = None
        self.demand = PDemand()
        self.leaf_kg = self.stem_kg = self.shut_kg = 0.0
        self.root_kg = self.shel_kg = self.seed_kg = 0.0
        self.shutmob = self.rootmob = self.shelmob = 0.0  # Mobilized tissue: zero in CERES
        self.pconc_shut_opt = self.pconc_root_opt = self.pconc_shel_opt = 0.0
        self.pconc_seed_opt = 0.0
        self.pconc_shut_min = self.pconc_root_min = self.pconc_shel_min = 0.0
        self.pconc_seed_min = 0.0
        self.pconc_shut = self.pconc_root = self.pconc_shel = self.pconc_seed = 0.0
        self.pconc_plant = 0.0
        self.pconc_veg = 0.0  # P concentration of the vegetative tissue, %
        self.pshut_kg = self.proot_kg = self.pshel_kg = self.pseed_kg = 0.0
        self.pplant_kg = 0.0
        self.pshutdem = self.prootdem = self.psheldem = self.pseeddem = self.ptotdem = 0.0
        self.deltpshut = self.deltproot = self.deltpshel = self.deltpseed = 0.0
        self.shutminefrac = self.rootminefrac = self.shelminefrac = 0.0
        self.pstres1 = 1.0  # P stress of photosynthesis (1: none)
        self.pstres2 = 1.0  # P stress of partitioning (1: none)
        self.pstress_ratio = 1.0
        self.n2p = 0.0  # N:P ratio of the vegetative tissue
        self.n2p_min = 0.0
        self.n2p_max = 0.0
        self.puptake: list[float] = [0.0] * (NL + 1)  # P taken up from each layer, kg/ha/d
        self.puptakeprof = 0.0  # P taken up today, kg/ha
        self.sensoilp = 0.0  # P in the roots senesced today, kg/ha
        self.sensurfp = 0.0  # P in the leaves senesced today, kg/ha
        self.phfrac1 = 0.0
        self.phfrac2 = 0.0
        self.pestshutp = self.pestrootp = self.pestshelp = self.pestseedp = 0.0

    def seasinit(self, iswpho: str, crop: str, species: Species | None) -> None:
        """Start the season (``SEASINIT``): read the coefficients and set everything to zero."""
        if crop != "FA" and iswpho in ("Y", "H"):
            assert species is not None
            self.params = p_ipplnt(species)
        self.demand.seasinit()
        # P_Uptake
        self.puptakeprof = 0.0
        for layer in range(NL + 1):
            self.puptake[layer] = 0.0
        self.pconc_shut_opt = self.pconc_root_opt = self.pconc_shel_opt = 0.0
        self.pconc_seed_opt = 0.0
        self.pconc_shut_min = self.pconc_root_min = self.pconc_shel_min = 0.0
        self.pconc_seed_min = 0.0
        self.pconc_shut = self.pconc_root = self.pconc_shel = self.pconc_seed = 0.0
        self.pconc_plant = 0.0
        self.pshut_kg = self.proot_kg = self.pshel_kg = self.pseed_kg = 0.0
        self.pplant_kg = 0.0
        self.pshutdem = self.prootdem = self.psheldem = self.pseeddem = self.ptotdem = 0.0
        self.pstres1 = 1.0
        self.pstres2 = 1.0
        self.pstress_ratio = 1.0
        self.sensoilp = 0.0
        self.sensurfp = 0.0
        self.n2p = 0.0
        self.shut_kg = 0.0
        self.phfrac1 = 0.0
        self.phfrac2 = 0.0

    def _shoot_target(self, leaf: float, stem: float) -> float:
        """Weight each target concentration by the mass of its component."""
        leaf_p = single(leaf * self.leaf_kg)
        stem_p = single(stem * self.stem_kg)
        return single(single(leaf_p + stem_p) / self.shut_kg)

    def emerg(self) -> None:
        """Set the P of the plant at emergence, at the optimum concentrations (``EMERG``)."""
        p = self.params
        assert p is not None
        self.ptotdem = 0.0
        self.shut_kg = single(self.leaf_kg + self.stem_kg)
        if p.useshoots:
            self.pconc_shut_opt = p.pcshutopt[1]
        else:
            self.pconc_shut_opt = self._shoot_target(p.pcleafopt[1], p.pcstemopt[1])
        self.pconc_root_opt = p.pcrootopt[1]
        self.pconc_shel_opt = p.pcshelopt[1]
        self.pconc_seed_opt = p.pcseedopt[1]

        self.pconc_shut = self.pconc_shut_opt
        self.pconc_root = self.pconc_root_opt
        self.pconc_shel = self.pconc_shel_opt
        self.pconc_seed = self.pconc_seed_opt

        self.pshut_kg = single(self.pconc_shut * self.shut_kg)
        self.proot_kg = single(self.pconc_root * self.root_kg)
        self.pshel_kg = single(self.pconc_shel * self.shel_kg)
        self.pseed_kg = single(self.pconc_seed * self.seed_kg)
        # The whole-plant total tracks the external fluxes independently of the
        # slightly rounded organ pools. Accumulate in double for balance closure.
        self.pplant_kg = self.pshut_kg + self.proot_kg + self.pshel_kg + self.pseed_kg

    def integr(
        self,
        rlv: Sequence[float],
        spi_avail: Sequence[float],
        pcnveg: float,
        soilprop: Any,
        pestshut: float = 0.0,
        pestroot: float = 0.0,
        pestshel: float = 0.0,
        pestseed: float = 0.0,
    ) -> None:
        """Take up and partition today's P, and compute the P stress (``INTEGR``).

        The masses of the components (`leaf_kg`...), the fractions of physiological time
        (`phfrac1`, `phfrac2`) and the P senesced today (`sensoilp`, `sensurfp`) are set by
        the crop's routine before the call.
        """
        p = self.params
        assert p is not None
        self.shut_kg = single(self.leaf_kg + self.stem_kg)
        plant_kg = single(single(single(self.shut_kg + self.root_kg) + self.shel_kg) + self.seed_kg)

        if not p.useshoots and self.shut_kg > 0:
            for i in range(1, 4):
                p.pcshutopt[i] = self._shoot_target(p.pcleafopt[i], p.pcstemopt[i])
                p.pcshutmin[i] = self._shoot_target(p.pcleafmin[i], p.pcstemmin[i])

        self.deltpshut = 0.0
        self.deltproot = 0.0
        self.deltpshel = 0.0
        self.deltpseed = 0.0

        # Senesced plant matter: less P
        self.pshut_kg = single(self.pshut_kg - self.sensurfp)
        self.proot_kg = single(self.proot_kg - self.sensoilp)
        self.pplant_kg -= self.sensoilp + self.sensurfp

        # Pest damage
        self.pestshutp = single(pestshut * self.pconc_shut)
        self.pestrootp = single(pestroot * self.pconc_root)
        self.pestshelp = single(pestshel * self.pconc_shel)
        self.pestseedp = single(pestseed * self.pconc_seed)
        self.pshut_kg = single(self.pshut_kg - self.pestshutp)
        self.proot_kg = single(self.proot_kg - self.pestrootp)
        self.pshel_kg = single(self.pshel_kg - self.pestshelp)
        self.pseed_kg = single(self.pseed_kg - self.pestseedp)
        self.pplant_kg -= self.pestshutp + self.pestrootp + self.pestshelp + self.pestseedp

        # Optimum and minimum P concentrations of the plant tissue
        f1, f2 = self.phfrac1, self.phfrac2
        self.pconc_shut_opt = pvalue(f1, f2, p.pcshutopt)
        self.pconc_root_opt = pvalue(f1, f2, p.pcrootopt)
        self.pconc_shel_opt = pvalue(f1, f2, p.pcshelopt)
        self.pconc_seed_opt = pvalue(f1, f2, p.pcseedopt)
        self.pconc_shut_min = pvalue(f1, f2, p.pcshutmin)
        self.pconc_root_min = pvalue(f1, f2, p.pcrootmin)
        self.pconc_shel_min = pvalue(f1, f2, p.pcshelmin)
        self.pconc_seed_min = pvalue(f1, f2, p.pcseedmin)
        self.n2p_max = pvalue(f1, f2, p.n2pmax)
        self.n2p_min = pvalue(f1, f2, p.n2pmin)

        # Demands, kg/ha
        self.demand.integr(self)
        # Uptake
        p_uptake(self, self.n2p_min, pcnveg, rlv, spi_avail, soilprop)
        p_partition(self)

        # P_Partition returns REAL increments. Store them at that precision
        # before adding to the existing pools to avoid a fused rounding step.
        f = single if crop_real() else float
        self.pshut_kg = single(self.pshut_kg + f(self.deltpshut))
        self.proot_kg = single(self.proot_kg + f(self.deltproot))
        self.pshel_kg = single(self.pshel_kg + f(self.deltpshel))
        self.pseed_kg = single(self.pseed_kg + f(self.deltpseed))
        self.pplant_kg += self.puptakeprof

        # P concentrations, fractions
        self.pconc_seed = single(self.pseed_kg / self.seed_kg) if self.seed_kg > 0.0 else 0.0
        self.pconc_shel = single(self.pshel_kg / self.shel_kg) if self.shel_kg > 0.0 else 0.0
        self.pconc_shut = single(self.pshut_kg / self.shut_kg) if self.shut_kg > 0.0 else 0.0
        self.pconc_root = single(self.proot_kg / self.root_kg) if self.root_kg > 0.0 else 0.0
        self.pconc_plant = single(self.pplant_kg / plant_kg) if plant_kg > 0.0 else 0.0

        # Vegetative P concentration, for the N:P ratio
        veg_mass = f(self.shut_kg + self.root_kg)
        if veg_mass > 1.0e-6:
            shoot_p = f(self.pconc_shut * self.shut_kg)
            root_p = f(self.pconc_root * self.root_kg)
            self.pconc_veg = f(f(f(shoot_p + root_p) / veg_mass) * 100.0)

        # The P stress ratio. DSSAT-CSM, compiled to trap them, stops at a division by zero
        # (an optimum concentration equal to the minimum) and at an invalid operation.
        # Near the threshold, both subtractions affect the next day's photosynthesis.
        span = f(self.pconc_shut_opt - self.pconc_shut_min)
        if span == 0.0:
            raise FloatingPointError(
                "P_Plant: the optimum P concentration of the shoot equals its minimum "
                f"({self.pconc_shut_opt}): DSSAT-CSM stops with a floating point exception"
            )
        above_minimum = f(self.pconc_shut - self.pconc_shut_min)
        self.pstress_ratio = min(1.0, f(above_minimum / span))

        # Photosynthesis
        if self.pstress_ratio >= p.sratphoto:
            self.pstres1 = 1.0
        elif p.sratphoto > self.pstress_ratio > 1.0e-6:
            self.pstres1 = f(self.pstress_ratio / p.sratphoto)
        else:
            self.pstres1 = 0.0
        # Partitioning
        if self.pstress_ratio >= p.sratpart:
            self.pstres2 = 1.0
        elif p.sratpart > self.pstress_ratio > 1.0e-6:
            self.pstres2 = f(self.pstress_ratio / p.sratpart)
        else:
            self.pstres2 = 0.0

    def after_output(self) -> None:
        """What ``P_Plant`` sets to zero after its daily output and its summary."""
        self.sensoilp = 0.0
        self.sensurfp = 0.0
        self.puptakeprof = 0.0


@dataclass
class OpPlantP:
    """The daily ``PlantP.OUT`` and the plant P balance, ``PlantPBal.OUT`` (``OpPlantP``).

    ``daily`` is whether the balance has its daily table (verbosity ``VBOSE`` A or D). The
    records of ``PlantP.OUT`` (`records`) and of the daily table of the balance (`balance`)
    are keyed by DSSAT's column codes; `season` is the seasonal report of the balance, its
    lines from the first to the last that is not blank. ``csv`` is whether ``plantp.csv`` is
    asked for, whose routine writes a line every day (`csv_lines`).
    """

    daily: bool = False
    csv: bool = False
    records: list[dict[str, float]] = field(default_factory=list)
    balance: list[dict[str, float]] = field(default_factory=list)
    csv_lines: list[dict[str, float]] = field(default_factory=list)
    season: str = ""
    cumsensurfp: float = 0.0
    cumsensoilp: float = 0.0
    puptake_cum: float = 0.0
    pestshutcump: float = 0.0
    pestrootcump: float = 0.0
    pestshelcump: float = 0.0
    pestseedcump: float = 0.0
    pplantinit: float = 0.0
    pplant_y: float = 0.0
    ps1_av: float = 0.0
    ps2_av: float = 0.0
    count: int = 0
    year: int = 0  # The date of the last line written, which plantp.csv repeats
    doy: int = 0
    dap: int = 0

    def seasinit(self, pp: PPlant) -> None:
        self.cumsensurfp = 0.0
        self.cumsensoilp = 0.0
        self.puptake_cum = 0.0
        self.pestshutcump = self.pestrootcump = self.pestshelcump = self.pestseedcump = 0.0
        self.pplantinit = pp.pplant_kg
        if self.daily:
            self.pplant_y = self.pplantinit
        self.ps1_av = 0.0
        self.ps2_av = 0.0
        self.count = 0

    def emerg(self, pp: PPlant) -> None:
        self.pplantinit = pp.pplant_kg

    def output(self, pp: PPlant, yrdoy: int, das: int, frop: int, yrplt: int, mdate: int) -> None:
        """Add today's lines (the ``OUTPUT`` phase), from the planting day on."""
        if yrdoy < yrplt or yrplt < 0:
            return
        self.puptake_cum = self.puptake_cum + pp.puptakeprof
        self.ps1_av = self.ps1_av + (1.0 - pp.pstres1)
        self.ps2_av = self.ps2_av + (1.0 - pp.pstres2)
        self.count = self.count + 1
        self.cumsensurfp = self.cumsensurfp + pp.sensurfp
        self.cumsensoilp = self.cumsensoilp + pp.sensoilp
        self.pestshutcump = self.pestshutcump + pp.pestshutp
        self.pestrootcump = self.pestrootcump + pp.pestrootp
        self.pestshelcump = self.pestshelcump + pp.pestshelp
        self.pestseedcump = self.pestseedcump + pp.pestseedp

        if das % frop == 0 or yrdoy == yrplt or yrdoy == mdate:
            self.dap = max(0, timdif(yrplt, yrdoy))
            self.year, self.doy = yr_doy(yrdoy)
            if self.count > 0:
                self.ps1_av = self.ps1_av / self.count
                self.ps2_av = self.ps2_av / self.count
                self.count = 0
            self.records.append(self._line(pp, das))
            self.ps1_av = 0.0
            self.ps2_av = 0.0
        if self.csv:
            # The comma-separated file has a line every day, with the date of the last line of
            # PlantP.OUT and the stresses as they are summed so far.
            self.csv_lines.append(self._line(pp, das))

        if self.daily:
            cumsentot = self.cumsensurfp + self.cumsensoilp
            cumpesttot = self.pestshutcump + self.pestrootcump + self.pestshelcump
            cumpesttot = cumpesttot + self.pestseedcump
            daypestp = pp.pestshutp + pp.pestrootp + pp.pestshelp + pp.pestseedp
            daypbal = (
                pp.pplant_kg - self.pplant_y - pp.puptakeprof + pp.sensurfp + pp.sensoilp
                + daypestp
            )  # fmt: skip
            if (pp.pplant_kg - self.pplantinit) < 1.0e-6:
                daypbal = daypbal - self.pplantinit
            initplusadds = self.pplantinit + self.puptake_cum
            finalplussubs = pp.pplant_kg + cumsentot + cumpesttot
            cumbal = finalplussubs - initplusadds
            year, doy = yr_doy(yrdoy)
            self.balance.append(
                {
                    "YEAR": year,
                    "DOY": doy,
                    "DAS": das,
                    "DAP": self.dap,
                    "TOTPAD": pp.pplant_kg,
                    "SHPAD": pp.pshut_kg,
                    "RTPAD": pp.proot_kg,
                    "SLPAD": pp.pshel_kg,
                    "SDPAD": pp.pseed_kg,
                    "PUPD": pp.puptakeprof,
                    "SNP0D": pp.sensurfp,
                    "SNP1D": pp.sensoilp,
                    "PPest": daypestp,
                    "SPBAL": daypbal,
                    "CUMBAL": cumbal,
                }
            )
            self.pplant_y = pp.pplant_kg

    def _line(self, pp: PPlant, das: int) -> dict[str, float]:
        return {
            "YEAR": self.year,
            "DOY": self.doy,
            "DAS": das,
            "DAP": self.dap,
            "PSHOD": pp.pconc_shut_opt * 100.0,
            "PRTOD": pp.pconc_root_opt * 100.0,
            "PSLOD": pp.pconc_shel_opt * 100.0,
            "PSDOD": pp.pconc_seed_opt * 100.0,
            "PSHMD": pp.pconc_shut_min * 100.0,
            "PRTMD": pp.pconc_root_min * 100.0,
            "PSLMD": pp.pconc_shel_min * 100.0,
            "PSDMD": pp.pconc_seed_min * 100.0,
            "SHPPD": pp.pconc_shut * 100.0,
            "RTPPD": pp.pconc_root * 100.0,
            "SLPPD": pp.pconc_shel * 100.0,
            "SDPPD": pp.pconc_seed * 100.0,
            "PLPPD": pp.pconc_plant * 100.0,
            "SHPAD": pp.pshut_kg,
            "RTPAD": pp.proot_kg,
            "SLPAD": pp.pshel_kg,
            "SDPAD": pp.pseed_kg,
            "PPAD": pp.pplant_kg,
            "PST1A": self.ps1_av,
            "PST2A": self.ps2_av,
            "PUPD": pp.puptakeprof,
            "PUPC": self.puptake_cum,
            "SNP0C": self.cumsensurfp,
            "SNP1C": self.cumsensoilp,
            "PHFR1": pp.phfrac1,
            "PHFR2": pp.phfrac2,
            "SHWAD": round_half_away(pp.shut_kg),
            "RWAD": round_half_away(pp.root_kg),
            "SHAD": round_half_away(pp.shel_kg),
            "GWAD": round_half_away(pp.seed_kg),
            "PSTRAT": pp.pstress_ratio,
            "NTOPD": pp.n2p,
            "PTDD": pp.ptotdem,
        }

    def seasend(self, pp: PPlant) -> None:
        """Write the seasonal plant P balance (the ``SEASEND`` phase)."""
        cumsentot = self.cumsensurfp + self.cumsensoilp
        cumpesttot = self.pestshutcump + self.pestrootcump + self.pestshelcump
        cumpesttot = cumpesttot + self.pestseedcump
        finalp = pp.pshut_kg + pp.proot_kg + pp.pshel_kg + pp.pseed_kg
        pbalance = finalp - self.pplantinit - self.puptake_cum + cumsentot + cumpesttot

        def values(*numbers: float) -> str:
            return "".join(f_fmt(number, 8, 3) for number in numbers)

        lines = [
            " Seasonal Plant P balance (kg[P]/ha)",
            " " * 35 + "   Total   Shoot    Root   Shell    Seed",
            " Initial plant P (at emergence)    " + values(self.pplantinit),
            " P uptake from soil               +" + values(self.puptake_cum),
            " P losses:",
            "   Senesced / freeze damage       -"
            + values(cumsentot, self.cumsensurfp, self.cumsensoilp),
            "   Pest / disease damage          -"
            + values(
                cumpesttot,
                self.pestshutcump,
                self.pestrootcump,
                self.pestshelcump,
                self.pestseedcump,
            ),
            " P in plant tissue at harvest     ="
            + values(finalp, pp.pshut_kg, pp.proot_kg, pp.pshel_kg, pp.pseed_kg),
            "",
            " Total P balance                   " + values(pbalance),
            "",
            "*" * 80,
        ]
        self.season = "\n".join(lines)


def round_half_away(value: float) -> int:
    """``NINT``: the nearest integer, halves away from zero."""
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


class PCeres:
    """The plant P model as CERES-Maize calls it (``P_Ceres``).

    It translates the plant parts of the crop (g/m2) into the components of the generic model
    (kg/ha), gives it the fractions of physiological time of the crop, and computes the P of
    the matter that senesces: the leaves that senesce stay on the plant, and their P leaves the
    shoot; the P of the senesced roots goes to the soil with them. ``rootsoilvol`` is the
    `RootSoilVol` that the plant and the soil share, ``species`` the species of the crop and
    ``op`` the `OpPlantP` of the outputs (``None`` when they are not produced).
    """

    def __init__(
        self, rootsoilvol: RootSoilVol, species: Species | None, op: OpPlantP | None = None
    ) -> None:
        self.pp = PPlant()
        self.rootsoilvol = rootsoilvol
        self.species = species
        self.op = op
        self.iswpho = "N"
        self.cumsensurfp = 0.0  # P of the leaves senesced since the start of the season
        self.cumleafsenesy = 0.0  # Yesterday's cumulative leaf senescence, kg/ha
        self.sensurf = 0.0
        self.sensoil = 0.0

    def _masses(self, s: Any) -> None:
        """The masses of the components, kg/ha, from those of the crop, g/m2."""
        pp = self.pp
        shelwt = single(s.podwt - s.sdwt)  # g/m2
        pp.leaf_kg = single(s.wtlf * 10.0)
        pp.stem_kg = single(s.stmwto * 10.0)
        pp.shut_kg = single(pp.leaf_kg + pp.stem_kg)
        pp.root_kg = single(s.rtwto * 10.0)
        pp.shel_kg = single(shelwt * 10.0)
        pp.seed_kg = single(s.sdwt * 10.0)
        if s.stem2ear > 1.0e-6:
            # First growth of ears: the mass transferred from the stem takes its P along.
            transfer = single(s.stem2ear * 10.0)
            movep = single(transfer * pp.pconc_shut)
            pp.pshut_kg = single(pp.pshut_kg - movep)
            pp.pshel_kg = single(pp.pshel_kg + single(movep * single(pp.shel_kg / transfer)))
            pp.pseed_kg = single(pp.pseed_kg + single(movep * single(pp.seed_kg / transfer)))
            s.stem2ear = 0.0

    def _phases(self, s: Any) -> None:
        self.pp.phfrac1 = s.vegfrac
        self.pp.phfrac2 = s.seedfrac

    def seasinit(self, s: Any) -> None:
        """Start the season (``SEASINIT``), whether phosphorus is simulated or not.

        ``s`` is the state of CERES-Maize (`cropsimpy.crops.mzcer.state.State`). Its
        senesced P is set to zero, with its senesced N (``SENESCE % ResE``).
        """
        self.iswpho = iswpho = s.iswpho
        species = self.species
        crop = s.crop
        pp = self.pp
        # The populations and the row spacing as the input module writes them (the population
        # at seeding counts only without one at emergence, which the input module gives)
        self.rootsoilvol.seasinit(iswpho, s.pltpop, s.pltpop, s.rowspc, species)
        pp.leaf_kg = pp.stem_kg = pp.shut_kg = 0.0
        pp.root_kg = pp.shel_kg = pp.seed_kg = 0.0
        s.senesce_rese = [0.0] * (NL + 1)
        s.senesce_resp = [0.0] * (NL + 1)
        pp.sensoilp = 0.0
        pp.sensurfp = 0.0
        self.cumsensurfp = 0.0
        pp.shutmob = pp.rootmob = pp.shelmob = 0.0
        self.cumleafsenesy = 0.0
        self._masses(s)
        self._phases(s)
        pp.seasinit(iswpho, crop, species)
        if iswpho == "N":
            return
        if self.op is not None:
            self.op.seasinit(pp)

    def emerg(self, s: Any) -> None:
        """The P of the plant at emergence (``EMERG``)."""
        if self.iswpho == "N":
            return
        self._masses(s)
        self._phases(s)
        self.pp.emerg()
        if self.op is not None:
            self.op.emerg(self.pp)

    def integr(self, s: Any, soilprop: Any) -> None:
        """Take up and partition today's P (``INTEGR``), and give the senesced P to the soil.

        ``soilprop`` holds the soil layers of the day (`cropsimpy.soil.soildyn.SoilProp`).
        """
        if self.iswpho == "N":
            return
        pp = self.pp
        self._masses(s)
        self.rootsoilvol.grow(
            self.iswpho, soilprop.dlayr, soilprop.ds, soilprop.nlayr, s.pltpop, s.rlv, s.rtdep
        )
        # The leaves senesced today, which have not dropped from the plant and so are not in
        # the senesced matter given to the soil
        self.sensurf = single(s.cumleafsenes - self.cumleafsenesy)  # kg[dry matter]/ha
        pp.sensurfp = single(self.sensurf * pp.pconc_shut)
        self.cumsensurfp = single(self.cumsensurfp + pp.sensurfp)
        self.cumleafsenesy = s.cumleafsenes
        # The senesced roots, already in the senesced matter given to the soil
        self.sensoil = 0.0
        pp.sensoilp = 0.0
        for layer in range(1, soilprop.nlayr + 1):
            self.sensoil = single(self.sensoil + s.senesce_reswt[layer])
            s.senesce_resp[layer] = single(s.senesce_reswt[layer] * pp.pconc_root)
            pp.sensoilp = single(pp.sensoilp + s.senesce_resp[layer])  # kg/ha
        # (P_Ceres adds it to SENESCE % CumResE(P), which the driver keeps.)
        # Pest damage, kg/ha
        pestshut = single(single(s.wlidot + s.wsidot) * 10.0)
        pestroot = single(s.wridot * 10.0)
        pestseed = single(s.swidot * 10.0)
        self._phases(s)
        pp.integr(s.rlv, s.spi_avail, s.pcnveg, soilprop, pestshut, pestroot, 0.0, pestseed)
        s.pstres1 = pp.pstres1
        s.pstres2 = pp.pstres2
        s.puptake = list(pp.puptake)

    def output(self, s: Any, frop: int) -> None:
        """The daily outputs (``OUTPUT``)."""
        if self.iswpho == "N":
            return
        self._phases(s)
        if self.op is not None:
            self.op.output(self.pp, s.yrdoy, s.das, frop, s.yrplt, s.mdate)
        self.pp.after_output()

    def seasend(self, s: Any) -> None:
        """The seasonal plant P balance (``SEASEND``), and the P of the senesced leaves."""
        if self.iswpho == "N":
            return
        self._phases(s)
        if self.op is not None:
            self.op.seasend(self.pp)
        self.pp.after_output()
        s.senesce_resp[0] = self.cumsensurfp
