"""The CENTURY soil organic matter model: the module and its phases (``CENTURY``).

See `cropsimpy.soil.century` for what the model does. `Century` has the interface of the CERES
module, `cropsimpy.soil.organic.SoilOrg`, so that the driver, the inorganic N, the soil
dynamics, the methane and the balances use either.

The arrays with suffix ``_p`` hold phosphorus, with one stable pool for SOM2 and SOM3.
Arrays keep their Fortran indices: index 0 is the soil
surface and layer 1 is the top layer.

Fortran source: ``Soil/CENTURY_OrganicMatter/CENTURY.for`` (``CENTURY``),
``Soil/CENTURY_OrganicMatter/TSOMLIT_C.for`` (``TSOMLIT_C``) and
``Soil/CENTURY_OrganicMatter/NCHECK_C.for`` (``NCHECK_C``, ``NWRITE_C``).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from cropsimpy.core.control import Control
from cropsimpy.core.dates import incyd_run
from cropsimpy.core.fortran import NL, f_fmt, i_fmt, single, single_buffer
from cropsimpy.core.messages import warning
from cropsimpy.core.precision import crop_real, soil_kernel
from cropsimpy.core.precision import rounded as r32
from cropsimpy.management.experiment import InitialConditions
from cropsimpy.soil.century.decomposition import (
    ce_ratio_c,
    decrat_c,
    immoblimit_c,
    litdec_c,
    somdec_c,
)
from cropsimpy.soil.century.init import CnpInitSaved, profile_carbon, soilcnpinit_c
from cropsimpy.soil.century.parameters import SomFix, somfix
from cropsimpy.soil.century.residues import RPlace, SenesAdd, incorpor_c
from cropsimpy.soil.mulch import Mulch, mulchlayer
from cropsimpy.soil.soilmixing import soilmix

if TYPE_CHECKING:
    from cropsimpy.management.residue import OMAData
    from cropsimpy.management.tillage import TillVals
    from cropsimpy.soil.soildyn import SoilProp
    from cropsimpy.soil.soilpi_init import HedleyFractions

SRFC = 0
SOIL = 1
N = 1
NONLIG = 1
LIG = 2
_R1_9 = single(1.9)  # A REAL constant
_SUM = single_buffer()  # TSOMLIT_C's sums, in single precision


@dataclass
class Residues:
    """A ``ResidueType`` of DSSAT-CSM: dry matter, lignin, N and P by layer (index 0 the surface)."""

    reswt: list[float] = field(default_factory=lambda: [0.0] * (NL + 1))  # kg/ha
    reslig: list[float] = field(default_factory=lambda: [0.0] * (NL + 1))  # kg/ha
    rese: list[float] = field(default_factory=lambda: [0.0] * (NL + 1))  # kg N/ha
    resp: list[float] = field(default_factory=lambda: [0.0] * (NL + 1))  # kg P/ha


@dataclass
class CenturyMemory:
    """What the routines of CENTURY keep for the whole session (``SAVE``, ``DATA``).

    A run after the first of a session starts with it.
    """

    amfcount: int = 0  # PARTIT_C: residues too poor in N for the structural C:N ratio
    use_default_n: bool = False  # SOMINIT_C: never set back to false once true
    firsttime: bool = True  # SOMLITPRINT_C: the initialization block of SOMLIT1.OUT
    torgn: float = 0.0  # SoilNoBal_C: the organic N of its last line or report, kg/ha
    # CENTURY: the N of the humus by layer (SSOME) of the last run that simulated nitrogen. A
    # run without nitrogen never sets it, so SoilOrg.OUT shows that of the run before (SNDD).
    ssome: list[float] | None = None
    # CENTURY: the P of the stable organic matter by layer (SOM23E), which only a run with
    # phosphorus sets. SOMINIT_C leaves it as it was in some layers (see `sominit_p`).
    som23e_p: list[float] | None = None


def _zeros() -> list[float]:
    return [0.0] * (NL + 1)


class Century:
    """The CENTURY organic matter module: one method per phase.

    Creating it is the ``RUNINIT`` phase. ``field_history`` is the field history of the
    fields of the experiment (``FLHST``, as text, and ``FHDUR``); ``memory`` what the session
    keeps from the runs before, and ``somlite`` the N of the organic matter with its litter by
    layer (``SomLitE``) that the run before left, with CENTURY or without it: it is an argument
    of both modules, that ``LAND`` keeps, and CENTURY without nitrogen never sets it.
    """

    def __init__(
        self,
        soilprop: "SoilProp",
        crop: str,
        initial: InitialConditions | None,
        iswnit: str = "N",
        iswwat: str = "Y",
        control: Control | None = None,
        field_history: tuple[str, float] = ("ERROR", -99.0),
        memory: CenturyMemory | None = None,
        somlite: Sequence[float] | None = None,
        nh4i: Sequence[float] = (),
        no3i: Sequence[float] = (),
        iswpho: str = "N",
        hedley: "HedleyFractions | None" = None,
    ) -> None:
        self.soilprop = soilprop
        self.crop = crop
        self.initial = initial
        self.iswnit = iswnit
        self.iswwat = iswwat
        self.control = control if control is not None else Control()
        self.field_history = field_history
        self.memory = memory if memory is not None else CenturyMemory()
        self.iswpho = iswpho
        self.hedley = hedley
        self.n_elems = (2 if iswpho in ("Y", "H") else 1) if iswnit == "Y" else 0
        self.sensum = self.cumsenp = 0.0
        self.tlite_p = self.tsome_p = self.tsom1e_p = self.tsom23e_p = 0.0
        self.tmetabe_p = self.tstruce_p = 0.0
        for name in (
            "metabe struce som1e som23e lite ssome somlite accmnr aminrl ces1 ces23 ces23l "
            "dltmetabe dltstruce dltsom1e dltsom23e imm mnr"
        ).split():
            setattr(self, name + "_p", _zeros())
        # The initial ammonium and nitrate of the layers, mg/kg, as the input module wrote them
        self.nh4i = list(nh4i) if nh4i else _zeros()
        self.no3i = list(no3i) if no3i else _zeros()
        self.fix: SomFix = somfix()
        self.cnpinit = CnpInitSaved()
        self.senesadd = SenesAdd()
        self.rplace = RPlace()

        # Litter and soil organic matter pools: carbon and N, kg/ha
        self.metabc = _zeros()  # Metabolic litter
        self.metabe = _zeros()
        self.strucc = _zeros()  # Structural litter
        self.struce = _zeros()
        self.ligc = _zeros()  # Lignin of the structural litter
        self.som1c = _zeros()  # Microbial (active) organic matter
        self.som1e = _zeros()
        self.som2c = _zeros()  # Intermediate organic matter (soil layers)
        self.som2e = _zeros()
        self.som3c = _zeros()  # Passive organic matter (soil layers)
        self.som3e = _zeros()
        self.som23c = _zeros()
        # Today's changes
        self.dltmetabc = _zeros()
        self.dltmetabe = _zeros()
        self.dltstrucc = _zeros()
        self.dltstruce = _zeros()
        self.dltligc = _zeros()
        self.dltsom1c = _zeros()
        self.dltsom1e = _zeros()
        self.dltsom2c = _zeros()
        self.dltsom2e = _zeros()
        self.dltsom3c = _zeros()
        self.dltsom3e = _zeros()
        self.dltsom23c = _zeros()
        # Totals and the variables that the other modules read
        self.litc = _zeros()  # Litter carbon (metabolic and structural), kg/ha
        self.lite = _zeros()
        self.ssomc = _zeros()  # Soil organic matter carbon (SOM1, SOM2 and SOM3), kg/ha
        self.ssome = _zeros()
        self.somlit = _zeros()  # Organic matter and litter of the layers, dry matter, kg/ha
        self.somlitc = _zeros()  # Their carbon, kg/ha
        self.somlite = _zeros()  # Their N, kg/ha
        saved = self.memory
        if self.n_elems >= 1:
            saved.ssome = self.ssome
        elif saved.ssome is not None:
            self.ssome = saved.ssome
        if saved.som23e_p is None:
            saved.som23e_p = self.som23e_p
        self.som23e_p = saved.som23e_p
        if self.n_elems < 1 and iswwat != "N" and somlite is not None:
            self.somlite = list(somlite)
        self.tlitc = self.tlite = 0.0
        self.tmetabc = self.tmetabe = 0.0
        self.tstrucc = self.tstruce = 0.0
        # TSOMC is a reporting stock. If initial organic C was estimated,
        # integrate the same daily fluxes with SOILDYN's REAL starting values.
        self.stock_pools: tuple[list[float], ...] | None = None
        self.tsomc = self.tsome = 0.0
        self.tsom1c = self.tsom1e = 0.0
        self.tsom2c = self.tsom2e = 0.0
        self.tsom3c = self.tsom3e = 0.0
        self.frlstr = _zeros()  # Lignin fraction of the structural litter
        self.defac = _zeros()  # Decomposition factor of temperature and water
        self.docult: list[bool] = [False] * (NL + 1)  # Disturbed by tillage in the last 30 days
        self.accco2 = [0.0, 0.0]  # CO2 respired since the start: surface, soil, kg C/ha
        self.accmnr = _zeros()  # N mineralized since the start, kg/ha
        self.aminrl = _zeros()  # Mineral N of the layers, kg/ha
        self.immob = _zeros()  # N immobilized by residues added today, kg/ha
        self.miner = _zeros()
        self.imm = _zeros()  # N immobilized today, kg/ha
        self.mnr = _zeros()  # N mineralized today, kg/ha
        self.newco2 = _zeros()  # Carbon respired today, kg/ha
        # C:N ratios of the material that flows into the pools
        self.ces1 = _zeros()
        self.ces2 = _zeros()
        self.ces3 = _zeros()
        self.ces21 = _zeros()
        self.ces2l = _zeros()
        self.ces21s = [list(row) for row in self.fix.ces21s]
        self.cedam = list(self.fix.cedam)
        self.cestr = list(self.fix.cestr)
        self.frdae = list(self.fix.frdae)
        self.frmeti = self.fix.frmeti
        self.frmets = self.fix.frmets
        self.resdax = self.fix.resdax
        # Parameters of the layers that depend on the texture
        self.co2s1 = _zeros()
        self.s1s3 = _zeros()
        self.s2s3 = _zeros()
        self.txs1 = _zeros()
        self.dsnc = 20.0  # Depth of the summary of SoilOrg.OUT, cm (IPSOIL)
        # The flows of carbon and N of today, by layer
        for name in (
            "cfmets1 cfstrs1 cfstrs2 co2fmet efmets1 efstrs1 efstrs2 immmets1 immstrs1 "
            "immstrs2 mnrmets1 mnrstrs1 mnrstrs2 cfs1s2 cfs1s3 cfs2s1 cfs2s3 cfs3s1 co2fs1 "
            "co2fs2 co2fs3 efs1s2 efs1s3 efs2s1 efs2s3 efs3s1 imms1s2 imms1s3 imms2s1 "
            "imms2s3 imms3s1 mnrs1s2 mnrs1s3 mnrs2s1 mnrs2s3 mnrs3s1"
        ).split():
            setattr(self, name, _zeros())
        self.co2fstr = [[0.0, 0.0, 0.0] for _ in range(NL + 1)]  # `[layer][NONLIG or LIG]`
        self.addmetabeflag = False
        self.frmetflag = False
        # Soil disturbances (tillage, incorporated residues): their end and depth
        self.disturbnum = 0
        self.disturbend: list[int] = [0]
        self.disturbdepth: list[float] = [0.0]
        self.disturbdepthmax = 0.0
        self.disturbendmax = 0
        self.depth = 0.0  # DEPTH of the loop of DOCULT, which the Fortran keeps
        self.tominfom = self.tominsom = self.tnimbsom = 0.0
        self.tominsom1 = self.tominsom2 = self.tominsom3 = 0.0
        # The harvest residues of the crop of the run before (HARVRES) and that crop
        self.harvres = Residues()
        self.prev_crop = "  "
        self.carry = False
        # The verbosity of the outputs (IDETL), which decides SOMLIT1.OUT, and its text of the
        # season (the blocks of the start of the season; the driver adds those of the days)
        self.idetl = "N"
        self.somlit1: list[str] = []

    # The crop's cumulative senescence (SENESCE % CumResWt and CumResE), which SENESADD_C sets
    @property
    def cumsenwt(self) -> float:
        """Dry matter shed by the crop since the start of the season, kg/ha."""
        return r32(self.senesadd.senessumc / r32(0.40))

    @property
    def cumsenn(self) -> float:
        """Its nitrogen, kg/ha."""
        return self.senesadd.senessumn

    @property
    def harvres_n(self) -> list[float]:
        return self.harvres.rese

    @property
    def harvres_p(self) -> list[float]:
        return self.harvres.resp

    def runinit_sequence(self, crop: str, iswnit: str) -> None:
        """Start a run of a sequence after the first (``RUNINIT``, run mode ``Q`` or ``F``).

        The pools go on from the run before; ``SEASINIT`` adds to them the harvest residues of
        the crop of the run before (`harvres`, set by the driver).
        """
        self.crop = crop
        self.carry = True

    def seasinit(self, mulch: Mulch, yrdoy: int) -> None:
        """Start a season (``SEASINIT``), up to the call of ``OpSoilOrg``.

        ``yrdoy`` is the day the season starts.
        """
        if self.iswwat == "N":
            return
        control = self.control
        run, rnmode = control.run, control.rnmode
        nlayr = self.soilprop.nlayr

        for name in (
            "dltmetabc dltstrucc dltligc dltsom1c dltmetabe dltstruce dltsom1e "
            "dltsom2c dltsom3c dltsom2e dltsom3e immob miner imm mnr newco2"
        ).split():
            setattr(self, name, _zeros())
        self.accco2 = [0.0, 0.0]
        self.sensum = self.cumsenp = 0.0
        if r32(self.n_elems) > 1:
            self._zero_p_changes()

        self.stock_factor = [1.0] * (NL + 1)
        if crop_real() and (r32(run) == 1 or rnmode not in ("Q", "F")):
            # SOILDYN estimates missing organic C in REAL. The same mass initializes
            # the nutrient pools and the reported stock. Keep carry-over pools intact.
            for layer, value in self.soilprop.estimated_oc_real.items():
                self.soilprop.oc[layer] = value
        soilcnpinit_c(self, mulch)
        self.round_pools()
        self.tsomlit_c(mulch)

        # SOMLIT1.OUT, with a verbosity of A or D: the first call in the first run only
        self.somlit1 = []
        if self.idetl in ("A", "D") and r32(run) == 1:
            self.somlit1.append(self.somlitprint_seasinit())

        self.senesadd.seasinit(self.crop)

        if r32(run) == 1 or rnmode not in ("Q", "F"):
            self.disturbdepthmax = 0.0
            self.disturbnum = 0
            self.disturbendmax = 0
            self.disturbend = [0] * len(self.disturbend)
            for layer in range(1, nlayr + 1):
                self.docult[layer] = False
        else:
            dnum = self.disturbnum
            dend = list(self.disturbend)
            ddep = list(self.disturbdepth)
            self.disturbnum = 0
            self.disturbend = [0] * len(dend)
            self.disturbdepth = [0.0] * len(ddep)
            for i in range(1, dnum + 1):
                if r32(dend[i]) > r32(yrdoy):
                    self.disturbnum = r32(r32(self.disturbnum) + 1)
                    self.disturbend[self.disturbnum] = dend[i]
                    self.disturbdepth[self.disturbnum] = ddep[i]

        for layer in range(nlayr + 1):
            self.metabc[layer] = r32(r32(self.metabc[layer]) + r32(self.dltmetabc[layer]))
            self.strucc[layer] = r32(r32(self.strucc[layer]) + r32(self.dltstrucc[layer]))
            self.ligc[layer] = r32(
                min(r32(r32(self.ligc[layer]) + r32(self.dltligc[layer])), r32(self.strucc[layer]))
            )
            if r32(self.n_elems) >= 1:
                self.metabe[layer] = r32(r32(self.metabe[layer]) + r32(self.dltmetabe[layer]))
                self.struce[layer] = r32(r32(self.struce[layer]) + r32(self.dltstruce[layer]))
            if r32(self.n_elems) > 1:
                self.metabe_p[layer] = r32(r32(self.metabe_p[layer]) + r32(self.dltmetabe_p[layer]))
                self.struce_p[layer] = r32(r32(self.struce_p[layer]) + r32(self.dltstruce_p[layer]))
            if r32(run) == 1 or rnmode not in ("Q", "F"):
                if r32(self.strucc[layer]) > r32(0.001):
                    self.frlstr[layer] = r32(r32(self.ligc[layer]) / r32(self.strucc[layer]))
                else:
                    self.frlstr[layer] = 0.0

        self.tsomlit_c(mulch)

        if self.idetl in ("A", "D"):
            self.somlit1.append(self.somlitprint_seasinit())

    def _zero_p_changes(self) -> None:
        self.imm_p = _zeros()
        self.mnr_p = _zeros()
        self.dltmetabe_p = _zeros()
        self.dltstruce_p = _zeros()
        self.dltsom1e_p = _zeros()
        self.dltsom23e_p = _zeros()

    @soil_kernel
    def rate(
        self,
        senwt: Sequence[float],
        sene: Sequence[float],
        nh4: Sequence[float],
        no3: Sequence[float],
        st: Sequence[float],
        sw: Sequence[float],
        mulch: Mulch,
        yrdoy: int,
        tillvals: "TillVals | None",
        omadata: "OMAData | None",
        flood: float = 0.0,
        algfon: float = 0.0,
        senlig: Sequence[float] = (),
        senp: Sequence[float] | None = None,
        spi_labile: Sequence[float] | None = None,
    ) -> None:
        """Compute today's flows and changes of the pools (``RATE``, before ``MethaneDynamics``).

        ``senwt`` is the matter that the crop shed yesterday (index 0: on the surface; then by
        layer), kg/ha, ``senlig`` its lignin and ``sene`` its N. ``nh4`` and ``no3`` are the
        ammonium and the nitrate of the layers (mg N per kg of soil), ``st`` and ``sw`` their
        temperature and water content. ``tillvals`` holds today's tillage and ``omadata`` the
        residues applied, today's if its date is ``yrdoy``. ``algfon`` is the N of the algae of
        the flood water that died today, which goes to the metabolic litter of the top layer.
        """
        if self.iswwat == "N":
            return
        s = self.soilprop
        nlayr = s.nlayr
        dlayr = s.dlayr
        kg2ppm = s.kg2ppm
        n_elems = self.n_elems

        mixdep = 0.0
        self.immob = _zeros()
        self.miner = _zeros()

        self.dltsom1c = _zeros()
        self.dltsom2c = _zeros()
        self.dltsom3c = _zeros()
        self.dltmetabc = _zeros()
        self.dltstrucc = _zeros()
        self.dltligc = _zeros()

        self.dltsom1e = _zeros()
        self.dltsom2e = _zeros()
        self.dltsom3e = _zeros()
        self.dltmetabe = _zeros()
        self.dltstruce = _zeros()

        self.dltmetabe[1] = algfon
        if r32(n_elems) > 1:
            self._zero_p_changes()
            self.aminrl_p = list(spi_labile) if spi_labile is not None else _zeros()

        for layer in range(1, nlayr + 1):
            self.aminrl[layer] = r32(r32(r32(no3[layer]) + r32(nh4[layer])) / r32(kg2ppm[layer]))

        if omadata is not None and r32(yrdoy) == r32(omadata.resdat):
            self.rplace.rate(self, omadata, mulch)
            # OMAData % ResDepth is an integer: the depth is truncated.
            resdepth = float(int(omadata.resdepth))
            resmixperc = omadata.resmixperc
        else:
            resdepth = 0.0
            resmixperc = 0.0

        if not senlig:
            senlig = _zeros()
        self.senesadd.rate(self, self.crop, senwt, senlig, sene, mulch, senp)

        if tillvals is not None and r32(yrdoy) == r32(tillvals.tildate):
            tildep = tillvals.tildep
            tillmixperc = tillvals.tilresinc
        else:
            tildep = 0.0
            tillmixperc = 0.0

        mixdep = r32(max(r32(tildep), r32(resdepth)))
        mixpct = r32(max(r32(tillmixperc), r32(resmixperc)))
        if r32(mixdep) > r32(0.001):
            self.disturbnum = r32(r32(self.disturbnum) + 1)
            while len(self.disturbend) <= r32(self.disturbnum):
                self.disturbend.append(0)
                self.disturbdepth.append(0.0)
            self.disturbend[self.disturbnum] = incyd_run(yrdoy, 30)
            self.disturbdepth[self.disturbnum] = mixdep

            incorpor_c(self, mixdep, mixpct)

            memory = s.mixing
            if self.stock_pools is not None:
                changes = self.dltsom1c, self.dltsom2c, self.dltsom3c
                # SoilMix clears its changes. Keep the model's changes for the calls below.
                for stock, change in zip(self.stock_pools, changes, strict=True):
                    soilmix(stock, change.copy(), 1, dlayr, mixpct, nlayr, mixdep, memory)
                    for layer in range(1, nlayr + 1):
                        stock[layer] = single(stock[layer])
            soilmix(self.som1c, self.dltsom1c, 0, dlayr, mixpct, nlayr, mixdep, memory)
            soilmix(self.som2c, self.dltsom2c, 1, dlayr, mixpct, nlayr, mixdep, memory)
            soilmix(self.som3c, self.dltsom3c, 1, dlayr, mixpct, nlayr, mixdep, memory)
            soilmix(self.metabc, self.dltmetabc, 0, dlayr, mixpct, nlayr, mixdep, memory)
            soilmix(self.strucc, self.dltstrucc, 0, dlayr, mixpct, nlayr, mixdep, memory)
            soilmix(self.ligc, self.dltligc, 0, dlayr, mixpct, nlayr, mixdep, memory)
            if r32(n_elems) >= 1:
                soilmix(self.som1e, self.dltsom1e, 0, dlayr, mixpct, nlayr, mixdep, memory)
                soilmix(self.som2e, self.dltsom2e, 1, dlayr, mixpct, nlayr, mixdep, memory)
                soilmix(self.som3e, self.dltsom3e, 1, dlayr, mixpct, nlayr, mixdep, memory)
                soilmix(self.metabe, self.dltmetabe, 0, dlayr, mixpct, nlayr, mixdep, memory)
                soilmix(self.struce, self.dltstruce, 0, dlayr, mixpct, nlayr, mixdep, memory)
            if r32(n_elems) > 1:
                for pool, delta, start in (
                    (self.som1e_p, self.dltsom1e_p, 0),
                    (self.som23e_p, self.dltsom23e_p, 1),
                    (self.metabe_p, self.dltmetabe_p, 0),
                    (self.struce_p, self.dltstruce_p, 0),
                ):
                    soilmix(pool, delta, start, dlayr, mixpct, nlayr, mixdep, memory)
            self.round_pools()

        for i in range(1, self.disturbnum + 1):
            if r32(yrdoy) <= r32(self.disturbend[i]):
                self.disturbdepthmax = r32(
                    max(r32(self.disturbdepthmax), r32(self.disturbdepth[i]))
                )
                self.disturbendmax = r32(max(r32(self.disturbendmax), r32(self.disturbend[i])))
            elif r32(yrdoy) > r32(self.disturbend[i]) and r32(self.disturbend[i]) != 0:
                self.disturbdepthmax = 0.0
            elif r32(self.disturbend[i]) == 0:
                break

        for layer in range(nlayr + 1):
            if r32(yrdoy) <= r32(self.disturbendmax):
                if r32(layer) == r32(SRFC):
                    self.depth = 0.0
                    self.docult[SRFC] = True
                else:
                    self.depth = r32(r32(self.depth) + r32(dlayr[layer]))
                    self.docult[layer] = r32(self.depth) <= r32(self.disturbdepthmax)
            else:
                self.docult[layer] = False

        for layer in range(nlayr + 1):
            decrat_c(self, layer, st, sw)
            ce_ratio_c(self, layer)
            litdec_c(self, layer)
            somdec_c(self, layer)

        immoblimit_c(self)
        self.ncheck_rate()

        newco2 = self.newco2
        newco2[SRFC] = r32(
            r32(
                r32(r32(self.co2fmet[SRFC]) + r32(self.co2fstr[SRFC][LIG]))
                + r32(self.co2fstr[SRFC][NONLIG])
            )
            + r32(self.co2fs1[SRFC])
        )
        for layer in range(1, nlayr + 1):
            newco2[layer] = r32(
                r32(
                    r32(
                        r32(
                            r32(r32(self.co2fmet[layer]) + r32(self.co2fstr[layer][LIG]))
                            + r32(self.co2fstr[layer][NONLIG])
                        )
                        + r32(self.co2fs1[layer])
                    )
                    + r32(self.co2fs2[layer])
                )
                + r32(self.co2fs3[layer])
            )

    @soil_kernel
    def integr(self, mulch: Mulch) -> None:
        """Integrate today's changes (``INTEGR``, before ``MethaneDynamics``)."""
        if self.iswwat == "N":
            return
        nlayr = self.soilprop.nlayr
        n_elems = self.n_elems
        # The pools are REAL variables to which small changes are added every day: they are
        # kept in single precision, as in DSSAT-CSM, whose totals (the CO2 of GHG.OUT is the
        # daily change of the total carbon of the soil organic matter) follow their last bits.
        f = single
        for layer in range(nlayr + 1):
            self.metabc[layer] = f(r32(r32(self.metabc[layer]) + r32(self.dltmetabc[layer])))
            self.strucc[layer] = f(r32(r32(self.strucc[layer]) + r32(self.dltstrucc[layer])))
            self.ligc[layer] = r32(
                min(
                    r32(f(r32(r32(self.ligc[layer]) + r32(self.dltligc[layer])))),
                    r32(self.strucc[layer]),
                )
            )
            self.som1c[layer] = f(r32(r32(self.som1c[layer]) + r32(self.dltsom1c[layer])))

            if r32(layer) != r32(SRFC):
                self.som2c[layer] = f(r32(r32(self.som2c[layer]) + r32(self.dltsom2c[layer])))
                self.som3c[layer] = f(r32(r32(self.som3c[layer]) + r32(self.dltsom3c[layer])))
                self.som23c[layer] = f(r32(r32(self.som23c[layer]) + r32(self.dltsom23c[layer])))
                # The lignin fraction of the surface is that of the start of the season.
                if r32(self.strucc[layer]) > r32(0.0001):
                    self.frlstr[layer] = r32(r32(self.ligc[layer]) / r32(self.strucc[layer]))
                else:
                    self.frlstr[layer] = 0.0

            if r32(n_elems) >= 1:
                self.metabe[layer] = f(r32(r32(self.metabe[layer]) + r32(self.dltmetabe[layer])))
                self.struce[layer] = f(r32(r32(self.struce[layer]) + r32(self.dltstruce[layer])))
                self.som1e[layer] = f(r32(r32(self.som1e[layer]) + r32(self.dltsom1e[layer])))
                if r32(layer) != r32(SRFC):
                    self.som2e[layer] = f(r32(r32(self.som2e[layer]) + r32(self.dltsom2e[layer])))
                    self.som3e[layer] = f(r32(r32(self.som3e[layer]) + r32(self.dltsom3e[layer])))

            if r32(n_elems) > 1:
                self.metabe_p[layer] = f(
                    r32(r32(self.metabe_p[layer]) + r32(self.dltmetabe_p[layer]))
                )
                self.struce_p[layer] = f(
                    r32(r32(self.struce_p[layer]) + r32(self.dltstruce_p[layer]))
                )
                self.som1e_p[layer] = f(r32(r32(self.som1e_p[layer]) + r32(self.dltsom1e_p[layer])))
                if layer:
                    self.som23e_p[layer] = f(
                        r32(r32(self.som23e_p[layer]) + r32(self.dltsom23e_p[layer]))
                    )
                self.accmnr_p[layer] = f(r32(r32(self.accmnr_p[layer]) + r32(self.mnr_p[layer])))
                if r32(layer) == 1:
                    self.accmnr_p[layer] = f(r32(r32(self.accmnr_p[layer]) - r32(self.mnr_p[SRFC])))

        if self.stock_pools is not None:
            # LITDEC_C and SOMDEC_C multiply each layer's transfers by DEFAC.
            # Use the moisture factor for the reporting stock, keeping today's
            # realized limitation by mineral nutrients from IMMOBLIMIT_C.
            changes = self.dltsom1c, self.dltsom2c, self.dltsom3c
            for stock, delta in zip(self.stock_pools, changes, strict=True):
                for layer in range(1, nlayr + 1):
                    stock[layer] = f(
                        r32(
                            r32(stock[layer])
                            + r32(f(r32(r32(delta[layer]) * r32(self.stock_factor[layer]))))
                        )
                    )

        accmnr, mnr = self.accmnr, self.mnr
        for layer in range(nlayr + 1):
            if r32(n_elems) >= 1:
                if r32(layer) == r32(SRFC):
                    accmnr[SRFC] = r32(r32(accmnr[SRFC]) + r32(mnr[SRFC]))
                elif r32(layer) == 1:
                    accmnr[1] = r32(r32(r32(accmnr[1]) + r32(mnr[1])) - r32(mnr[SRFC]))
                else:
                    accmnr[layer] = r32(r32(accmnr[layer]) + r32(mnr[layer]))
            if r32(layer) == r32(SRFC):
                self.accco2[SRFC] = r32(
                    r32(
                        r32(
                            r32(r32(self.accco2[SRFC]) + r32(self.co2fmet[SRFC]))
                            + r32(self.co2fstr[SRFC][LIG])
                        )
                        + r32(self.co2fstr[SRFC][NONLIG])
                    )
                    + r32(self.co2fs1[SRFC])
                )
            else:
                self.accco2[SOIL] = r32(
                    r32(
                        r32(
                            r32(
                                r32(
                                    r32(r32(self.accco2[SOIL]) + r32(self.co2fmet[layer]))
                                    + r32(self.co2fstr[layer][LIG])
                                )
                                + r32(self.co2fstr[layer][NONLIG])
                            )
                            + r32(self.co2fs1[layer])
                        )
                        + r32(self.co2fs2[layer])
                    )
                    + r32(self.co2fs3[layer])
                )

        self.tsomlit_c(mulch)
        self.ncheck_integr()

    # ------------------------------------------------------------------------------------------

    def round_pools(self) -> None:
        """Round the pools to single precision (``REAL``), as they are stored in DSSAT-CSM."""
        f = single
        for pool in (
            self.metabc, self.metabe, self.strucc, self.struce, self.ligc, self.som1c,
            self.som1e, self.som2c, self.som2e, self.som3c, self.som3e,
            self.metabe_p, self.struce_p, self.som1e_p, self.som23e_p,
        ):  # fmt: skip
            for layer in range(NL + 1):
                pool[layer] = f(pool[layer])

    @soil_kernel
    def tsomlit_c(self, mulch: Mulch) -> None:
        """Add up the pools: by layer, in the profile, and the mulch (``TSOMLIT_C``)."""
        nlayr = self.soilprop.nlayr
        n_elems = self.n_elems
        litc, lite, ssomc, ssome = self.litc, self.lite, self.ssomc, self.ssome
        somlit, somlitc, somlite = self.somlit, self.somlitc, self.somlite
        metabc, metabe, strucc, struce = self.metabc, self.metabe, self.strucc, self.struce
        som1c, som1e = self.som1c, self.som1e
        som2c, som2e, som3c, som3e = self.som2c, self.som2e, self.som3c, self.som3e

        tlitc = 0.0
        tmetabc = 0.0
        tstrucc = 0.0
        tsomc = 0.0
        tsom1c = 0.0
        tsom2c = 0.0
        tsom3c = 0.0
        tlite = 0.0
        tmetabe = 0.0
        tstruce = 0.0
        tsome = 0.0
        tsom1e = 0.0
        tsom2e = 0.0
        tsom3e = 0.0

        # In single precision, operation by operation, as DSSAT adds them up: the pools are
        # REALs, and the totals are printed rounded (NINT) and carried to other modules.
        f = _SUM  # f[0] = x rounds x to single precision
        f[0] = r32(r32(strucc[SRFC]) + r32(metabc[SRFC]))
        litc[SRFC] = f[0]
        ssomc[SRFC] = som1c[SRFC]
        f[0] = r32(r32(ssomc[SRFC]) + r32(litc[SRFC]))
        somlitc[SRFC] = f[0]
        if r32(n_elems) >= 1:
            f[0] = r32(r32(struce[SRFC]) + r32(metabe[SRFC]))
            lite[SRFC] = f[0]
            ssome[SRFC] = som1e[SRFC]
            f[0] = r32(r32(ssome[SRFC]) + r32(lite[SRFC]))
            somlite[SRFC] = f[0]

        for layer in range(1, nlayr + 1):
            f[0] = r32(r32(strucc[layer]) + r32(metabc[layer]))
            litc[layer] = f[0]
            f[0] = r32(r32(tmetabc) + r32(metabc[layer]))
            tmetabc = f[0]
            f[0] = r32(r32(tstrucc) + r32(strucc[layer]))
            tstrucc = f[0]
            f[0] = r32(r32(tlitc) + r32(litc[layer]))
            tlitc = f[0]
            if r32(n_elems) >= 1:
                f[0] = r32(r32(struce[layer]) + r32(metabe[layer]))
                lite[layer] = f[0]
                f[0] = r32(r32(tmetabe) + r32(metabe[layer]))
                tmetabe = f[0]
                f[0] = r32(r32(tstruce) + r32(struce[layer]))
                tstruce = f[0]
                f[0] = r32(r32(tlite) + r32(lite[layer]))
                tlite = f[0]

        for layer in range(1, nlayr + 1):
            f[0] = r32(r32(som1c[layer]) + r32(som2c[layer]))
            f[0] = r32(r32(f[0]) + r32(som3c[layer]))
            ssomc[layer] = f[0]
            f[0] = r32(r32(tsomc) + r32(ssomc[layer]))
            tsomc = f[0]
            f[0] = r32(r32(tsom1c) + r32(som1c[layer]))
            tsom1c = f[0]
            f[0] = r32(r32(tsom2c) + r32(som2c[layer]))
            tsom2c = f[0]
            f[0] = r32(r32(tsom3c) + r32(som3c[layer]))
            tsom3c = f[0]
            f[0] = r32(r32(ssomc[layer]) + r32(litc[layer]))
            somlitc[layer] = f[0]
            f[0] = r32(r32(ssomc[layer]) * r32(_R1_9))
            part = f[0]
            f[0] = r32(r32(litc[layer]) * 2.5)
            f[0] = r32(r32(part) + r32(f[0]))
            somlit[layer] = f[0]
            if r32(n_elems) >= 1:
                f[0] = r32(r32(som1e[layer]) + r32(som2e[layer]))
                f[0] = r32(r32(f[0]) + r32(som3e[layer]))
                ssome[layer] = f[0]
                f[0] = r32(r32(tsom1e) + r32(som1e[layer]))
                tsom1e = f[0]
                f[0] = r32(r32(tsom2e) + r32(som2e[layer]))
                tsom2e = f[0]
                f[0] = r32(r32(tsom3e) + r32(som3e[layer]))
                tsom3e = f[0]
                f[0] = r32(r32(tsome) + r32(ssome[layer]))
                tsome = f[0]
                f[0] = r32(r32(ssome[layer]) + r32(lite[layer]))
                somlite[layer] = f[0]

        self.tlitc, self.tmetabc, self.tstrucc = tlitc, tmetabc, tstrucc
        if self.stock_pools is not None:
            tsomc = profile_carbon(self.stock_pools, nlayr)
        self.tsomc, self.tsom1c, self.tsom2c, self.tsom3c = tsomc, tsom1c, tsom2c, tsom3c
        self.tlite, self.tmetabe, self.tstruce = tlite, tmetabe, tstruce
        self.tsome, self.tsom1e, self.tsom2e, self.tsom3e = tsome, tsom1e, tsom2e, tsom3e

        mulch.mulchmass = r32(r32(r32(ssomc[SRFC]) * r32(1.9)) + r32(r32(litc[SRFC]) * 2.5))
        mulch.mulchn = somlite[SRFC]  # kg[N]/ha
        if r32(n_elems) > 1:
            self._totals_p(mulch)
        mulchlayer(mulch)

    def _totals_p(self, mulch: Mulch) -> None:
        """Sum the P pools in single precision (TSOMLIT_C excludes surface from totals)."""
        f = single
        self.tlite_p = self.tsome_p = self.tsom1e_p = self.tsom23e_p = 0.0
        self.tmetabe_p = self.tstruce_p = 0.0
        for layer in range(self.soilprop.nlayr + 1):
            self.lite_p[layer] = f(self.metabe_p[layer] + self.struce_p[layer])
            self.ssome_p[layer] = f(self.som1e_p[layer] + self.som23e_p[layer])
            self.somlite_p[layer] = f(self.lite_p[layer] + self.ssome_p[layer])
            if layer:
                self.tlite_p = f(self.tlite_p + self.lite_p[layer])
                self.tsome_p = f(self.tsome_p + self.ssome_p[layer])
                self.tsom1e_p = f(self.tsom1e_p + self.som1e_p[layer])
                self.tsom23e_p = f(self.tsom23e_p + self.som23e_p[layer])
                self.tmetabe_p = f(self.tmetabe_p + self.metabe_p[layer])
                self.tstruce_p = f(self.tstruce_p + self.struce_p[layer])
        mulch.mulchp = self.somlite_p[SRFC]

    def ncheck_rate(self) -> None:
        """The warnings of ``NCHECK_C`` in the rates: residues out of the usual ranges."""
        if self.frmetflag:
            warning(
                "NCHECK",
                [
                    "The fraction of metabolic material in newly applied residue",
                    "or senesced biomass that was added to the soil",
                    "is <0 or >1. This may give a negative structural fraction.",
                    "This is due to an incorrect lignin or N concentration.",
                ],
            )
            self.frmetflag = False
        if self.addmetabeflag:
            warning(
                "NCHECK",
                [
                    "The carbon/nutrient ratio (C/N or C/P) of the residue",
                    "or senesced biomass that was added to the soil",
                    "is outside the common range to which the CESTR",
                    "parameter in the file SOMFX048.SDA applies. You have a",
                    "residue with an extremely low nutrient concentration.",
                    "Please check your data and/or adapt the CESTR value.",
                ],
            )
            self.addmetabeflag = False

    @soil_kernel
    def ncheck_integr(self) -> None:
        """The warnings of ``NCHECK_C`` in the integration: negative pools (``NWRITE_C``)."""
        nlayr = self.soilprop.nlayr
        for layer in range(nlayr + 1):
            if r32(self.metabc[layer]) < r32(-r32(0.001)):
                _nwrite_c(layer, self.metabc[layer], 1)
            if r32(self.strucc[layer]) < r32(-r32(0.001)):
                _nwrite_c(layer, self.strucc[layer], 2)
            if r32(self.frlstr[layer]) < r32(-r32(0.001)) or r32(self.frlstr[layer]) > 1.0:
                _nwrite_c(layer, self.frlstr[layer], 3)
            if r32(self.som1c[layer]) < r32(-r32(0.001)):
                _nwrite_c(layer, self.som1c[layer], 4)
            if r32(layer) > r32(SRFC):
                if r32(self.som2c[layer]) < r32(-r32(0.001)):
                    _nwrite_c(layer, self.som2c[layer], 5)
                if r32(self.som3c[layer]) < r32(-r32(0.001)):
                    _nwrite_c(layer, self.som3c[layer], 6)
            if r32(self.metabe[layer]) < r32(-r32(0.001)):
                _nwrite_c(layer, self.metabe[layer], 7)
            if r32(self.struce[layer]) < r32(-r32(0.001)):
                _nwrite_c(layer, self.struce[layer], 8)
            if r32(self.som1e[layer]) < r32(-r32(0.001)):
                _nwrite_c(layer, self.som1e[layer], 9)
            if r32(layer) > r32(SRFC):
                if r32(self.som2e[layer]) < r32(-r32(0.001)):
                    _nwrite_c(layer, self.som2e[layer], 10)
                if r32(self.som3e[layer]) < r32(-r32(0.001)):
                    _nwrite_c(layer, self.som3e[layer], 11)
            if r32(self.n_elems) > 1:
                if r32(self.metabe_p[layer]) < r32(-r32(0.001)):
                    _nwrite_c(layer, self.metabe_p[layer], 12)
                if r32(self.struce_p[layer]) < r32(-r32(0.001)):
                    _nwrite_c(layer, self.struce_p[layer], 13)
                if r32(self.som1e_p[layer]) < r32(-r32(0.001)):
                    _nwrite_c(layer, self.som1e_p[layer], 14)
                if layer and r32(self.som23e_p[layer]) < r32(-r32(0.001)):
                    _nwrite_c(layer, self.som23e_p[layer], 15)

    # ------------------------------------------------------------------------------------------
    # What the other modules ask of the organic matter module

    def summary(self, cumres: float = 0.0) -> dict[str, float]:
        """Return the end-of-season values that ``OpSoilOrg`` sends to ``Summary.OUT``.

        Without the water balance CENTURY does not call ``OpSoilOrg``: none (they stay -99).
        """
        if self.iswwat == "N":
            return {}
        values = {
            "RECM": cumres,
            "OCTAM": r32(r32(self.somlitc[0] + self.tsomc) + self.tlitc),
            "OCAM": r32(self.tsomc + self.tlitc),
        }
        if self.iswnit == "Y":
            values["ONTAM"] = r32(r32(self.somlite[0] + self.tsome) + self.tlite)
            values["ONAM"] = r32(self.tsome + self.tlite)
        if self.iswpho == "Y":  # OpSoilOrg: not with the Hedley fractions (PHOSP = H)
            values["OPTAM"] = r32(r32(self.somlite_p[0] + self.tsome_p) + self.tlite_p)
            values["OPAM"] = r32(self.tsome_p + self.tlite_p)
        return values

    def daily_output(
        self, cumres: float, cumresn: float, yrdoy: int, das: int, cumresp: float = 0.0
    ) -> dict[str, Any]:
        """Return the values of a line of ``SoilOrg.OUT`` (``OpSoilOrg``), as `SoilOrg` does."""
        from cropsimpy.soil.organic import soilorg_line

        return soilorg_line(self, self.dsnc, cumres, cumresn, yrdoy, das, cumresp)

    def somlitprint_seasinit(self) -> str:
        """The text of ``SOMLIT1.OUT`` at the start of the season (see `outputs`)."""
        from cropsimpy.soil.century.outputs import somlitprint_seasinit

        return somlitprint_seasinit(self)


# The messages of NWRITE_C: the routine and the line of the value
_NWRITE = {
    1: ("CCHECK", "Metabolic carbon (METABC) = ", " kg[C]/ha"),
    2: ("CCHECK", "Structural carbon (STRUCC) = ", " kg[C]/ha"),
    3: ("CCHECK", "Structural lignin (FRLSTR) = ", "%"),
    4: ("CCHECK", "SOM1 carbon (SOM1C) = ", " kg[C]/ha"),
    5: ("CCHECK", "SOM2 carbon (SOM2C) = ", "kg[C]/ha"),
    6: ("CCHECK", "SOM3 carbon (SOM3C) = ", "kg[C]/ha"),
    7: ("NCHECK", "Metabolic Nitrogen (METABE(N)) = ", "kg[N]/ha"),
    8: ("NCHECK", "Structural Nitrogen (STRUCE(N)) = ", "kg[N]/ha"),
    9: ("NCHECK", "SOM1 Nitrogen (SOM1E(N)) = ", "kg[N]/ha"),
    10: ("NCHECK", "SOM2 Nitrogen (SOM2E(N)) = ", "kg[N]/ha"),
    11: ("NCHECK", "SOM3 Nitrogen (SOM3E(N)) = ", "kg[N]/ha"),
    12: ("PCHECK", "Metabolic Phosphorus (METABE(P)) = ", "kg[P]/ha"),
    13: ("PCHECK", "Structural Phosphorus (STRUCE(P)) = ", "kg[P]/ha"),
    14: ("PCHECK", "SOM1 Phosphorus (SOM1E(P)) = ", "kg[P]/ha"),
    15: ("PCHECK", "SOM2&3 Phosphorus (SOM23E(P)) = ", "kg[P]/ha"),
}


def _nwrite_c(layer: int, value: float, code: int) -> None:
    """Report a negative pool, or a lignin fraction out of range (``NWRITE_C``)."""
    errkey, name, unit = _NWRITE[code]
    if code == 3 and value > 1:
        first = "Lignin fraction > 1 in layer " + i_fmt(layer, 3)
    else:
        first = "Negative SOM/residue value in layer " + i_fmt(layer, 3)
    warning(errkey, [first, name + f_fmt(value, 10, 3) + unit])
