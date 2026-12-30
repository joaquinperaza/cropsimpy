"""CROPGRO, from Plant/CROPGRO/CROPGRO.for, Opgrow.for and OPHARV.for in DSSAT-CSM.

The plant integrates after water and soil nitrogen. SPAM provides the canopy
temperature and hourly leaf photosynthesis (PHOTO=L). For PHOTO=C, CROPGRO
calculates daily canopy assimilation after phenology and pest damage.
"""

from typing import TYPE_CHECKING

from cropsimpy.core.dates import yr_doy
from cropsimpy.core.fortran import NL, single
from cropsimpy.core.messages import message_path, warning
from cropsimpy.core.phases import Phase
from cropsimpy.crops import opstress
from cropsimpy.crops.summary import Summary

from .allocation import demand, mobil
from .balance import balance
from .evaluate import economic_yield
from .freshwt import freshwt
from .growth import grow, seed_cost, senes
from .inputs import growth_inputs, incomp
from .parameters import ipphenol
from .phenol import Phenology, SeedbedLayer
from .photo import CanopyPhotosynthesis
from .poddet import PoddetState, poddet
from .reproductive import pods
from .root import nfix, nuptak, roots
from .state import EMERG, State
from .vegetative import veggr

if TYPE_CHECKING:
    from cropsimpy.crops.plant import PlantDay, PlantSetup

# The crops whose environment and stress summary has the phases of flowering and seed (OPHARV)
_FLOWERING_CROPS = (
    "AM", "BC", "BG", "BN", "CH", "CI", "CM", "CN", "CO", "CP", "CU", "FB", "FX", "GB", "GY",
    "HM", "LT", "ON", "PE", "PN", "PP", "PR", "RD", "QU", "SB", "SF", "SR", "SU", "TM", "VB",
)  # fmt: skip


class Crgro:
    """One independent CROPGRO crop, from run initialization to harvest."""

    def __init__(self, setup: "PlantSetup") -> None:
        self.setup = setup
        # Photosynthesis option: CROPGRO takes PG from ETPHOT with L and from PHOTO with C.
        # IPSIM accepts any other letter, and the crop then assimilates nothing.
        # Phosphorus and potassium: IPSIM stops the runs that ask for the phosphorus of a
        # crop other than soybean, peanut, tomato and green bean, and every run that asks for
        # potassium (`cropsimpy.core.simulation._check_phosphorus_potassium`). A rotation
        # whose first crop simulates phosphorus goes on with it in any crop whose species file
        # has its coefficients (`cropsimpy.crops.plantp.RootSoilVol` stops the others).
        if setup.iswpot != "N":
            raise ValueError("the potassium model is not enabled for CROPGRO: DSSAT-CSM stops")
        plant = setup.planting
        if not plant or plant.pldp is None:
            raise ValueError("CROPGRO requires planting depth")
        genotype = setup.cultivar, setup.ecotype, setup.species
        fallback = getattr(setup.ecotype, "_fallback", None)
        if fallback is not None and setup.runinit:  # IPPLNT reads the genotype once a run
            requested, path = fallback
            warning(
                "IPPLNT",
                [
                    f"Ecotype {requested:6.6s} not found in file:",
                    "  " + message_path(path, 76),
                    "Default ecotype parameters will be used.",
                ],
            )
        inputs = growth_inputs(
            *genotype, crop=setup.crop_code, planting=plant, initial=setup.initial
        )
        self.photo = CanopyPhotosynthesis(**inputs["photo"]) if setup.mepho == "C" else None
        p = ipphenol(
            *genotype,
            crop=setup.crop_code,
            sdepth=plant.pldp,
            plme=plant.plme or "S",
            sdage=plant.page if plant.page is not None else -99.0,
            atemp=plant.penv if plant.penv is not None else -99.0,
        )
        self.phenology = Phenology(
            p, setup.yrsim, setup.yrplt, isimi=setup.isimi, iswwat=setup.iswwat
        )
        self.state = s = State()
        self._soil()
        s.yrsim, s.yrplt = setup.yrsim, setup.yrplt
        s.iswwat, s.iswnit, s.iswsym = setup.iswwat, setup.iswnit, setup.iswsym
        s.iswdis, s.iswpho = setup.iswdis, setup.iswpho
        s.ihari = setup.management.harvs
        s.phthrs = p.phthrs
        self._stages()
        # IPPLNT, IPGROW and the other crop-specific sections of the genotype files.
        for name, value in inputs["ipplnt"].items():
            setattr(s, name, value)
        if s.detach == "Y":
            s.poddet = PoddetState(**inputs["poddet"])
            poddet(s, Phase.RUNINIT)
        s.idetl, s.frop = setup.idetl, setup.frop
        s.ktrans, s.ksevap = s.kep, -99.0
        for name in (
            "demand",
            "grow",
            "nuptak",
            "nfix",
            "pods",
            "podcomp",
            "veggr",
            "canopy",
            "senes",
            "roots",
        ):
            local = getattr(s, name)
            for key, value in inputs[name].items():
                # IPGROW passes these fields directly to the parent CROPGRO routine.
                if name == "grow" and key in (
                    "pltpop",
                    "rowspc",
                    "pliglf",
                    "pligno",
                    "pligrt",
                    "pligsd",
                    "pligsh",
                    "pligst",
                ):
                    setattr(s, key, value)
                else:
                    setattr(local, key, value)
        pods(s, Phase.RUNINIT)
        roots(s, Phase.RUNINIT)
        grow(s, Phase.RUNINIT)

        s.rproav = s.rfixn
        s.swfac = s.turfac = s.kstres = s.pstres1 = s.pstres2 = 1.0
        if setup.mepho in ("C", "L"):  # Nothing sets AGEFAC with another method
            s.agefac = 1.0
        if s.iswdis == "Y":
            from .pest import Pest

            s.pest = Pest(
                setup.path_t,
                setup.treatment_number,
                setup.yrplt,
                crop=setup.crop_code,
                model=setup.model,
                experiment_dir=setup.experiment_dir,
                multi=setup.multi,
                rnmode=setup.rnmode,
                yrdif=setup.yrdif,
                first_weather_date=setup.first_weather_date,
                stages=self.phenology.stages,
                pid=setup.pest_pid,
            )
            s.pest.seasinit(s)
        demand(s, Phase.SEASINIT)
        for key, value in incomp(inputs["incomp"], s.frlf, s.frrt, s.frstm).items():
            setattr(s, key, value)
        for routine in (grow, nuptak, mobil, nfix, pods, veggr, senes, roots):
            routine(s, Phase.SEASINIT)
        self.phosphorus = None
        if s.iswpho in ("Y", "H"):
            from .phosphorus import PCgro

            self.phosphorus = PCgro(setup)
        self.opstress = opstress.OpStress()
        # OPSTRESS in the phase-aware driver accepts a PlStresType record.
        self.plantstres = None
        if hasattr(opstress, "PlantStres"):
            # OPHARV: the number and the names of the phases of the environment and stress
            # summary depend on the crop. Cabbage has four phases without names, of which
            # only the first (planting to harvest) is ever active; the grasses have one.
            ps = self.plantstres = opstress.PlantStres()
            ps.stage_name = ["......................."] * len(ps.stage_name)
            if s.crop in _FLOWERING_CROPS:
                ps.nstages = 4
                ps.stage_name[1:5] = [
                    "Emergence -First Flower",
                    "First Flower-First Seed",
                    "First Seed - Phys. Mat.",
                    "Emergence  - Phys. Mat.",
                ]
            elif s.crop == "CB":
                ps.nstages = 4
            elif s.crop in ("BM", "BH", "BR", "C3", "C4", "NP", "CV"):
                ps.nstages = 1
                ps.stage_name[1] = "Emergence  - Phys. Mat."
            else:
                ps.nstages = 0
            ps.stage_name[0] = "Planting to Harvest ..."
            self.opstress.seasinit(self.plantstres)
        else:
            self.opstress.seasinit()
        self.cumulative = [0.0] * 4
        self.stresses = [0.0] * 7
        self.count = 0
        self.plant_c = {}
        # What plantgro.csv has and PlantGro.OUT does not (CsvOut_crgro), of the last record
        self.csv_growth: dict[str, float] = {}
        self.pest_output = {}
        self.fresh_output = None
        # OPHARV compares with the measurements (IDETO, IDETS and the run mode decide)
        self.compares_measured = True

    def carry_over(self, old: "Crgro", season: bool = False) -> None:
        """Preserve the CROPGRO variables retained between DSSAT runs.

        GROW initializes CPFSD1 using the previous SDPROR saved by CROPGRO.
        There is no RUNINIT between seasons of a multi-season treatment.
        """
        self.state.grow.cpfsd1 = (
            old.state.grow.cpfsd1 if season else seed_cost(self.state, old.state.sdpror)
        )
        if season:
            # ROOTS takes the depth of the profile (DEPMAX = DS(NLAYR)) in RUNINIT only: the
            # later seasons of a seasonal run keep that of the first, whatever tillage and
            # the organic matter did to the layers since.
            self.state.roots.depmax = old.state.roots.depmax

        # CROPGRO saves these variables across RUNINIT and SEASINIT.
        # POTCAR and POTLIP still enter the daily cost of seed growth (AGRSD2)
        # until DEMAND calls SDCOMP on the day after NR2.
        for name in (
            "wtnew",
            "rnitp",
            "xfrt",
            "grrat1",
            "crussh",
            "gdmsd",
            "cdmrep",
            "sdnpl",
            "ndmold",
            "potcar",
            "potlip",
        ):
            setattr(self.state, name, getattr(old.state, name))
        if self.setup.mepho not in ("C", "L"):
            # Neither PHOTO nor ETPHOT gives the photosynthesis and the effect of the leaf N:
            # CROPGRO keeps those of the last day of the run before, or zero in the first run.
            self.state.pg, self.state.agefac = old.state.pg, old.state.agefac
        if self.state.poddet is not None and old.state.poddet is not None:
            # PODDET never sets the leaf mass of its last ten days to zero.
            self.state.poddet.tdlm = list(old.state.poddet.tdlm)
        if self.state.pods.iswfwt != "Y" or self.state.idetl in ("N", "0"):
            # FRESHWT leaves the season initialization before its assignments for a crop
            # without fresh weights, and when the detailed outputs are off: its totals, the
            # last in-season harvest and the weights harvested (HPODWT, HSDWT, HSHELWT) keep
            # the values of the run before. A crop without fresh weights never sets them, and
            # GROW takes the seeds and the shells that a tomato gave on its last day from the
            # peanut after it, every day.
            self.state.fresh = old.state.fresh
            for name in ("hpodwt", "hsdwt", "hshelwt"):
                setattr(self.state, name, getattr(old.state, name))

    def _soil(self) -> None:
        s, soil = self.state, self.setup.soilprop
        s.nlayr = soil.nlayr
        for field in ("dlayr", "ds", "dul", "ll", "sat", "wr", "kg2ppm"):
            setattr(s, field, list(map(single, getattr(soil, field))))

    def _stages(self) -> None:
        s, phen = self.state, self.phenology
        for name in ("drpp", "dtx", "dxr57", "fracdn", "tdumx", "tdumx2"):
            setattr(s, name, getattr(phen, name))
        for name in (
            "cropstatus",
            "mdate",
            "ndleaf",
            "ndset",
            "nr1",
            "nr2",
            "nr5",
            "nr7",
            "nveg0",
            "rstage",
            "rvstge",
            "stgdoy",
            "seedfrac",
            "vegfrac",
            "vstage",
            "yremrg",
            "yrnr1",
            "yrnr2",
            "yrnr3",
            "yrnr5",
            "yrnr7",
        ):
            setattr(s, name, getattr(phen.stages, name))

    def rate(self, day: "PlantDay") -> None:
        """Use the seedbed before emergence and the previous canopy's water supply after it."""
        self._soil()
        s, w = self.state, day.weather
        s.yrdoy, s.das, s.yrend = day.yrdoy, day.das, day.yrend
        s.eop, s.trwup = single(day.eop), single(day.trwup)
        s.dayl, s.tmin, s.tavg, s.tday = (
            single(w.dayl),
            single(w.tmin),
            single(w.tavg),
            single(w.tday),
        )
        s.par, s.co2, s.ozon7 = single(w.par), single(w.co2), single(getattr(w, "ozon7", -99.0))
        s.tgro, s.tgroav = list(map(single, day.tgro)), single(day.tgroav)
        s.senesce_reswt = [0.0] * (NL + 1)
        s.senesce_rese = [0.0] * (NL + 1)
        s.senesce_reslig = [0.0] * (NL + 1)
        if s.yrdoy > s.yremrg > 0 and s.iswwat == "Y":
            s.swfac = s.turfac = 1.0
            if s.eop > single(0.001):
                ep1 = single(s.eop * single(0.1))
                if single(s.trwup / ep1) < s.rwuep1:
                    s.turfac = single(single(single(1.0 / s.rwuep1) * s.trwup) / ep1)
                if ep1 >= s.trwup:
                    s.swfac = single(s.trwup / ep1)
        layers = []
        if s.das < s.nveg0:
            for i in range(1, s.nlayr + 1):
                layers.append(
                    SeedbedLayer(
                        s.dlayr[i],
                        s.ll[i],
                        s.dul[i],
                        s.sat[i],
                        single(day.st[i]),
                        single(day.sw[i]),
                    )
                )
        self.phenology.rate(
            s.das,
            s.yrdoy,
            dayl=s.dayl,
            tmin=s.tmin,
            tgro=s.tgro[1:25],
            layers=layers,
            swfac=s.swfac,
            nstres=s.nstres,
            pstres2=s.pstres2,
        )
        self._stages()
        if s.pest is not None:
            s.pest.rate(s)
        if s.das > s.nveg0:
            if self.photo is not None:
                self.photo.rate(s, self.setup.soilprop.slpf)
            elif self.setup.mepho == "L":
                s.pg, s.agefac = single(day.pg), single(day.agefac)

    def integr(self, day: "PlantDay") -> None:
        """Integrate phenology, initialize emerging plants and allocate carbon and nitrogen."""
        # SOILDYN can replace the layer arrays after RATE. CROPGRO reads
        # SOILPROP on every entry, before emergence and the N and C balances.
        self._soil()
        s = self.state
        s.yrend = day.yrend
        s.harvf = getattr(day, "harvf", 0)
        s.st, s.sw, s.nh4, s.no3 = (
            list(map(single, a)) if a else a for a in (day.st, day.sw, day.nh4, day.no3)
        )
        self.phenology.integrate(s.das, s.yrdoy, turfac=s.turfac, xpod=s.xpod)
        self._stages()
        if s.das == s.nveg0:
            for routine in (grow, roots, demand, pods, veggr):
                routine(s, EMERG)
            if self.phosphorus is not None:
                self.phosphorus.emerg(s)
        if s.detach == "Y" and s.das <= s.nveg0 + 1:
            poddet(s, EMERG)
        balance(s, self.phosphorus, day.spi_avail)
        self.phenology.stages.mdate = s.mdate
        self.phenology.stages.cropstatus = s.cropstatus

    def before_planting(self, day: "PlantDay") -> None:
        """A day before the planting day (``OUTPUT`` phase), on which LAND calls CROPGRO too.

        OPHARV gives OPSTRESS the phases of the day. That of cabbage starts after the planting
        stage, whose date is -9999999 until an automatic planting happens (AUTPLT): every day
        before it belongs to that phase, which has no name in ``OVERVIEW.OUT``. No other crop
        has a phase before its planting day.
        """
        if self.state.crop == "CB":
            self._opharv(day, day.yrdoy)

    def _opharv(self, day: "PlantDay", yrdoy: int) -> None:
        """Give OPSTRESS today's environment and the phases it belongs to (OPHARV, OUTPUT)."""
        s, w = self.state, day.weather
        planted = s.stgdoy[15]  # The planting date, which RSTAGES sets on the planting day
        active = planted <= yrdoy <= s.stgdoy[16] and planted > -99
        ps = self.plantstres
        if ps is not None:
            ps.active = [False] * len(ps.active)
            ps.active[0] = active
            if s.crop in _FLOWERING_CROPS:
                for i, (first, last) in enumerate(((1, 5), (5, 8), (8, 10), (1, 10)), 1):
                    ps.active[i] = s.stgdoy[first] < yrdoy <= s.stgdoy[last]
            elif s.crop == "CB":
                ps.active[1] = planted < yrdoy <= s.stgdoy[16]
            elif s.crop in ("BM", "BH", "BR", "NP", "CV"):
                ps.active[1] = s.stgdoy[1] < yrdoy <= s.stgdoy[16]
            ps.w_grow, ps.w_phot = s.turfac, s.swfac
            ps.n_grow, ps.n_phot = s.nstres, s.agefac
            ps.p_grow, ps.p_phot = s.pstres2, s.pstres1
        self.opstress.output(
            active if ps is None else ps,
            w.tmax,
            single(w.tmin),
            w.rain,
            single(w.dayl),
            w.srad,
            single(w.co2),
            day.et,
            day.ep,
            day.eo,
            day.evap,
        )

    def output(self, day: "PlantDay") -> tuple[dict[str, float] | None, dict[str, float] | None]:
        """Accumulate daily stresses and emit OPGROW records on its reporting dates."""
        from cropsimpy.core.dates import timdif
        from cropsimpy.core.fortran import nint

        s = self.state
        s.yrend = day.yrend
        if s.yrdoy == s.yrend:
            s.stgdoy[16] = s.yrend
        if self.phosphorus is not None:
            self.phosphorus.output(s, self.setup.frop)
        interval = s.das % self.setup.frop == 0
        # PODS, OUTPUT phase: FRESHWT writes its record once the first seed has been reached.
        self.fresh_output = None
        if s.yrdoy >= s.yrnr2 > 0:
            self.fresh_output = freshwt(s, Phase.OUTPUT, idetl=s.idetl, frop=s.frop)
        # OPPEST only writes on the regular interval. OPGROW also writes
        # on planting and maturity, even if they fall between intervals.
        self.pest_output = s.pest.output(s) if s.pest is not None and interval else {}
        self._opharv(day, s.yrdoy)
        year, doy = yr_doy(s.yrdoy)
        dap = max(0, timdif(s.yrplt, s.yrdoy))
        date = {"YEAR": year, "DOY": doy, "DAS": s.das, "DAP": dap if dap <= s.das else 0}
        self.cumulative[0] = single(self.cumulative[0] + s.senesce_reswt[0])
        self.cumulative[2] = single(self.cumulative[2] + s.senesce_rese[0])
        for l in range(1, s.nlayr + 1):
            self.cumulative[1] = single(self.cumulative[1] + s.senesce_reswt[l])
            self.cumulative[3] = single(self.cumulative[3] + s.senesce_rese[l])
        # Even when printed every third day, DSSAT averages stress over all
        # days since the last record, including the planting and maturity days.
        stress = (
            single(1 - s.swfac),
            single(1 - s.turfac),
            single(1 - s.nstres),
            single(1 - s.pstres1),
            single(1 - s.pstres2),
            single(1 - s.kstres),
            s.satfac,
        )
        if s.crop == "CO" and s.sdwt > 0.0:
            s.lintp = single(single(s.lintw * 100.0) / s.sdwt)
        self.count += 1
        for i, v in enumerate(stress):
            self.stresses[i] = single(self.stresses[i] + v)
        if not interval and s.yrdoy not in (s.yrplt, s.mdate):
            self.plant_c = {}
            return None, None
        means = dict(
            zip(
                ("WSPD", "WSGD", "NSTD", "PST1A", "PST2A", "KSTD", "EWSD"),
                (single(x / self.count) for x in self.stresses),
                strict=True,
            )
        )
        self.stresses = [0.0] * 7
        self.count = 0
        growth = {
            **date,
            "L#SD": s.vstage,
            "GSTD": s.rstage,
            "LAID": s.xlai,
            "LWAD": nint(single(s.wtlf * 10)),
            "SWAD": nint(single(s.stmwt * 10)),
            "GWAD": nint(single(s.sdwt * 10)),
            # Cotton: the lint and its percentage of the seed cotton
            **({"LIWAM": nint(single(s.lintw * 10)), "LINTP": s.lintp} if s.crop == "CO" else {}),
            "RWAD": nint(single(s.rtwt * 10)),
            "VWAD": nint(single(single(s.wtlf * 10) + single(s.stmwt * 10))),
            "CWAD": nint(single(s.topwt * 10)),
            "G#AD": nint(s.seedno),
            "GWGD": single(single(s.sdwt / s.seedno) * 1000) if s.seedno > single(0.0001) else 0.0,
            "HIAD": single(s.sdwt / s.topwt)
            if s.topwt > single(0.0001) and s.sdwt >= single(0.0001)
            else 0.0,
            "PWAD": nint(single(s.podwt * 10)),
            "P#AD": nint(s.podno),
            **means,
            "LN%D": s.pcnl,
            "SH%D": min(single(single(s.sdwt * 100) / s.podwt), single(99.99))
            if s.podwt > single(0.1)
            else 0.0,
            "HIPD": single(s.podwt / s.topwt)
            if s.topwt > single(0.0001) and s.podwt >= single(0.0001)
            else 0.0,
            "PWDD": nint(single(s.podwtd * 10)),
            "PWTD": nint(single(single(s.podwtd + s.podwt) * 10)),
            "SLAD": s.sla,
            "CHTD": s.canht,
            "CWID": s.canwh,
            "NWAD": single(s.dwnod * 10),
            "RDPD": single(s.rtdep / 100),
            "RLAD": nint(s.trlv),
            **{f"RL{i}D": s.rlv[i] for i in range(1, min(10, max(4, s.nlayr)) + 1)},
            "SNW0C": nint(self.cumulative[0]),
            "SNW1C": nint(self.cumulative[1]),
        }
        # CsvOut_crgro writes the lint of every crop (zero but in cotton), and the root length
        # and the senesced matter as REAL where PlantGro.OUT has their NINT.
        self.csv_growth = {
            "LIWAM": nint(single(s.lintw * 10)),
            "LINTP": s.lintp,
            "RLAD": s.trlv,
            "SNW0C": self.cumulative[0],
            "SNW1C": self.cumulative[1],
        }
        nveg = single(s.wtnlf + s.wtnst)
        npod = single(s.wtncan - nveg) if s.podwt > single(0.0001) else 0.0
        nitrogen = {
            **date,
            "CNAD": single(s.wtncan * 10),
            "GNAD": single(s.wtnsd * 10),
            "VNAD": single(nveg * 10),
            "GN%D": s.pcnsd,
            "VN%D": single(single(nveg / single(s.wtlf + s.stmwt)) * 100)
            if single(s.wtlf + s.stmwt) > single(0.0001)
            else 0.0,
            "NFXC": single(s.wtnfx * 10),
            "NUPC": single(s.wtnup * 10),
            "LNAD": single(s.wtnlf * 10),
            "SNAD": single(s.wtnst * 10),
            "LN%D": s.pcnl,
            "SN%D": s.pcnst,
            "SHND": s.pcnsh,
            "RN%D": s.pcnrt,
            "NFXD": single(s.nfixn * 10),
            "SNN0C": self.cumulative[2],
            "SNN1C": self.cumulative[3],
            "RNAD": single(s.wtnrt * 10),
            "SHNAD": single(s.wtnsh * 10),
            "FRN%D": single(single(npod / s.podwt) * 100) if s.podwt > single(0.0001) else 0.0,
            "FRNAD": single(npod * 10),
        }
        self.plant_c = {
            **date,
            "TWAD": nint(single(s.totwt * 10)),
            "PHAD": s.pg,
            "CMAD": s.cminea,
            "CGRD": s.growth,
            "GRAD": s.grwres,
            "MRAD": s.mainr,
            "CHAD": single(s.cadlf + s.cadst),
            "CL%D": single(s.rhol * 100),
            "CS%D": single(s.rhos * 100),
            "TGNN": s.tgro[12],
            "TGAV": s.tgroav,
            "GN%D": s.pcnsd,
            "GL%D": s.pclsd,
            "GC%D": s.pccsd,
        }
        return growth, nitrogen

    def summary(self, yrdoy: int, totir: float, cep: float, cumnit: float) -> Summary:
        """Seasonal yield, composition and resource use from OPHARV.for and OPSTRESS."""
        from cropsimpy.core.dates import timdif

        s = self.state
        product, byproduct = self.setup.harvfrac
        fresh_fruit = s.crop in ("TM", "PR", "CU", "SR")
        if self.compares_measured:
            # OPHARV, where it reads the measured data: a stage that was not reached after
            # planting has no date (-99). A transplant emerges on its planting day, so it has
            # no emergence date in Summary.OUT.
            for name in ("yrnr1", "yrnr3", "yrnr5", "yrnr7"):
                if timdif(s.yrplt, getattr(s, name)) <= 0:
                    setattr(s, name, -99)
            if timdif(s.yrplt, s.yremrg) <= 0 or s.yrplt <= 0:
                s.yremrg = -99
        values = {
            "PDAT": s.yrplt,
            "EDAT": s.yremrg,
            "ADAT": s.yrnr1,
            "MDAT": s.yrnr7,
            "HDAT": yrdoy,
            "DWAP": s.sdrate,
            "CWAM": single(s.topwt * 10),
            # OPHARV: the pods are the harvested product of the fruits sold fresh.
            "HWAM": single(s.podwt * 10) if fresh_fruit else single(s.sdwt * 10),
            "HWAH": single(s.podwt * 10) if fresh_fruit else single(single(s.sdwt * product) * 10),
            "BWAH": single(single(single(s.topwt - s.podwt) * byproduct) * 10),
            "HWUM": single(s.sdwt / s.seedno) if s.seedno > single(0.0001) else 0.0,
            "H#AM": s.seedno,
            "H#UM": single(s.seedno / s.podno) if s.podno > single(0.0001) else 0.0,
            "NFXM": single(s.wtnfx * 10),
            "NUCM": single(s.wtnup * 10),
            "CNAM": single(s.wtncan * 10),
            "GNAM": single(s.wtnsd * 10),
            "PWAM": single(s.podwt * 10),
            "LAIX": s.laimx,
            "HIAM": single(s.sdwt / s.topwt)
            if s.topwt > single(0.0001) and s.sdwt >= single(0.0001)
            else 0.0,
            "EYLDH": economic_yield(s)[0],
            "CRST": s.cropstatus,
        }
        for date in ("EDAT", "ADAT", "MDAT"):
            values[date[:3] + "P"] = timdif(s.yrplt, values[date]) if values[date] > 0 else -99
        values.update(
            self.opstress.seasend(
                values["HWAH"],
                values["CWAM"],
                totir,
                cep,
                cumnit,
                values["NUCM"],
                s.iswnit,
                **({"iswwat": s.iswwat, "crop": s.crop} if self.plantstres is not None else {}),
            )
        )
        return Summary(values)
