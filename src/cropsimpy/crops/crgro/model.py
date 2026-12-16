"""CROPGRO soybean and canola, from Plant/CROPGRO/CROPGRO.for in DSSAT-CSM.

The plant integrates after water and soil nitrogen. Leaf photosynthesis and canopy
temperatures are provided by SPAM before the plant's daily rate calculation.
"""

from typing import TYPE_CHECKING

from cropsimpy.core.fortran import NL
from cropsimpy.core.messages import message_path, warning
from cropsimpy.core.phases import Phase
from cropsimpy.crops import opstress
from cropsimpy.crops.summary import Summary

from .allocation import demand, mobil
from .balance import balance
from .growth import grow, seed_cost, senes
from .inputs import growth_inputs, incomp
from .parameters import ipphenol
from .phenol import Phenology, SeedbedLayer
from .reproductive import pods
from .root import nfix, nuptak, roots
from .state import EMERG, State
from .vegetative import veggr

if TYPE_CHECKING:
    from cropsimpy.crops.plant import PlantDay, PlantSetup


class Crgro:
    """One independent CROPGRO crop, from run initialization to harvest."""

    def __init__(self, setup: "PlantSetup") -> None:
        self.setup = setup
        if setup.mepho != "L":
            raise NotImplementedError("CROPGRO requires hourly leaf photosynthesis (PHOTO=L)")
        if setup.iswpot != "N":
            raise NotImplementedError("CROPGRO potassium balance is not enabled")
        if setup.iswpho != "N" and setup.crop_code != "SB":
            raise NotImplementedError("CROPGRO phosphorus balance requires soybean")
        plant = setup.planting
        if not plant or plant.pldp is None:
            raise ValueError("CROPGRO requires planting depth")
        genotype = setup.cultivar, setup.ecotype, setup.species
        fallback = getattr(setup.ecotype, "_fallback", None)
        if fallback is not None:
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
        if s.detach == "Y" or inputs["pods"]["iswfwt"] == "Y":
            raise NotImplementedError("CROPGRO requires dry seed weight without pod detachment")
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
        s.swfac = s.turfac = s.kstres = s.pstres1 = s.pstres2 = s.agefac = 1.0
        if s.iswdis == "Y":
            from .pest import Pest

            s.pest = Pest(setup.path_t, setup.treatment_number, setup.yrplt)
            s.pest.seasinit(s)
        demand(s, Phase.SEASINIT)
        for key, value in incomp(inputs["incomp"], s.frlf, s.frrt, s.frstm).items():
            setattr(s, key, value)
        for routine in (grow, nuptak, mobil, nfix, pods, veggr, senes, roots):
            routine(s, Phase.SEASINIT)
        self.phosphorus = None
        if s.iswpho in ("Y", "H"):
            from .phosphorus import PCgro

            self.phosphorus = PCgro(s, setup)
        self.opstress = opstress.OpStress()
        # OPSTRESS in the phase-aware driver accepts a PlStresType record.
        self.plantstres = None
        if hasattr(opstress, "PlantStres"):
            self.plantstres = opstress.PlantStres(nstages=4)
            self.plantstres.stage_name[:5] = [
                "Planting to Harvest ...",
                "Emergence -First Flower",
                "First Flower-First Seed",
                "First Seed - Phys. Mat.",
                "Emergence  - Phys. Mat.",
            ]
            self.opstress.seasinit(self.plantstres)
        else:
            self.opstress.seasinit()
        self.cumulative = [0.0] * 4
        self.stresses = [0.0] * 7
        self.count = 0
        self.plant_c = {}
        self.pest_output = {}

    def carry_over(self, old: "Crgro", season: bool = False) -> None:
        """Preserve the CROPGRO variables retained between DSSAT runs.

        GROW initializes CPFSD1 using the previous SDPROR saved by CROPGRO.
        There is no RUNINIT between seasons of a multi-season treatment.
        """
        self.state.grow.cpfsd1 = (
            old.state.grow.cpfsd1 if season else seed_cost(self.state, old.state.sdpror)
        )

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

    def _soil(self) -> None:
        s, soil = self.state, self.setup.soilprop
        s.nlayr = soil.nlayr
        s.dlayr, s.ds, s.dul = soil.dlayr, soil.ds, soil.dul
        s.ll, s.sat, s.wr = soil.ll, soil.sat, soil.wr
        s.kg2ppm = soil.kg2ppm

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
        s.eop, s.trwup = day.eop, day.trwup
        s.dayl, s.tmin, s.tavg, s.tday = w.dayl, w.tmin, w.tavg, w.tday
        s.par, s.co2, s.ozon7 = w.par, w.co2, getattr(w, "ozon7", -99.0)
        s.tgro, s.tgroav = day.tgro, day.tgroav
        s.senesce_reswt = [0.0] * (NL + 1)
        s.senesce_rese = [0.0] * (NL + 1)
        s.senesce_reslig = [0.0] * (NL + 1)
        if s.yrdoy > s.yremrg > 0 and s.iswwat == "Y":
            s.swfac = s.turfac = 1.0
            if s.eop > 0.001:
                ep1 = s.eop * 0.1
                if s.trwup / ep1 < s.rwuep1:
                    s.turfac = (1.0 / s.rwuep1) * s.trwup / ep1
                if ep1 >= s.trwup:
                    s.swfac = s.trwup / ep1
        layers = []
        if s.das < s.nveg0:
            for i in range(1, s.nlayr + 1):
                layers.append(
                    SeedbedLayer(s.dlayr[i], s.ll[i], s.dul[i], s.sat[i], day.st[i], day.sw[i])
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
            s.pg, s.agefac = day.pg, day.agefac

    def integr(self, day: "PlantDay") -> None:
        """Integrate phenology, initialize emerging plants and allocate carbon and nitrogen."""
        # SOILDYN can replace the layer arrays after RATE. CROPGRO reads
        # SOILPROP on every entry, before emergence and the N and C balances.
        self._soil()
        s = self.state
        s.yrend = day.yrend
        s.st, s.sw, s.nh4, s.no3 = day.st, day.sw, day.nh4, day.no3
        self.phenology.integrate(s.das, s.yrdoy, turfac=s.turfac, xpod=s.xpod)
        self._stages()
        if s.das == s.nveg0:
            for routine in (grow, roots, demand, pods, veggr):
                routine(s, EMERG)
            if self.phosphorus is not None:
                self.phosphorus.emerg(s)
        balance(s, self.phosphorus, day.spi_avail)
        self.phenology.stages.mdate = s.mdate
        self.phenology.stages.cropstatus = s.cropstatus

    def output(self, day: "PlantDay") -> tuple[dict[str, float] | None, dict[str, float] | None]:
        """Accumulate daily stresses and emit OPGROW records on its reporting dates."""
        from cropsimpy.core.dates import timdif
        from cropsimpy.core.fortran import nint

        s, w = self.state, day.weather
        s.yrend = day.yrend
        if s.yrdoy == s.yrend:
            s.stgdoy[16] = s.yrend
        if self.phosphorus is not None:
            self.phosphorus.output(s, self.setup.frop)
        interval = s.das % self.setup.frop == 0
        # OPPEST only writes on the regular interval. OPGROW also writes
        # on planting and maturity, even if they fall between intervals.
        self.pest_output = s.pest.output(s) if s.pest is not None and interval else {}
        active = s.yrplt <= s.yrdoy <= s.stgdoy[16]
        ps = self.plantstres
        if ps is not None:
            ps.active[0] = active
            for i, (first, last) in enumerate(((1, 5), (5, 8), (8, 10), (1, 10)), 1):
                ps.active[i] = s.stgdoy[first] < s.yrdoy <= s.stgdoy[last]
            ps.w_grow, ps.w_phot = s.turfac, s.swfac
            ps.n_grow, ps.n_phot = s.nstres, s.agefac
            ps.p_grow, ps.p_phot = s.pstres2, s.pstres1
        self.opstress.output(
            active if ps is None else ps,
            w.tmax,
            w.tmin,
            w.rain,
            w.dayl,
            w.srad,
            w.co2,
            day.et,
            day.ep,
            day.eo,
            day.evap,
        )
        year, doy = divmod(s.yrdoy, 1000)
        dap = max(0, timdif(s.yrplt, s.yrdoy))
        date = {"YEAR": year, "DOY": doy, "DAS": s.das, "DAP": dap if dap <= s.das else 0}
        self.cumulative[0] += s.senesce_reswt[0]
        self.cumulative[2] += s.senesce_rese[0]
        for l in range(1, s.nlayr + 1):
            self.cumulative[1] += s.senesce_reswt[l]
            self.cumulative[3] += s.senesce_rese[l]
        # Even when printed every third day, DSSAT averages stress over all
        # days since the last record, including the planting and maturity days.
        stress = (
            1 - s.swfac,
            1 - s.turfac,
            1 - s.nstres,
            1 - s.pstres1,
            1 - s.pstres2,
            1 - s.kstres,
            s.satfac,
        )
        self.count += 1
        for i, v in enumerate(stress):
            self.stresses[i] += v
        if not interval and s.yrdoy not in (s.yrplt, s.mdate):
            self.plant_c = {}
            return None, None
        means = dict(
            zip(
                ("WSPD", "WSGD", "NSTD", "PST1A", "PST2A", "KSTD", "EWSD"),
                (x / self.count for x in self.stresses),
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
            "LWAD": nint(s.wtlf * 10),
            "SWAD": nint(s.stmwt * 10),
            "GWAD": nint(s.sdwt * 10),
            "RWAD": nint(s.rtwt * 10),
            "VWAD": nint(s.wtlf * 10 + s.stmwt * 10),
            "CWAD": nint(s.topwt * 10),
            "G#AD": nint(s.seedno),
            "GWGD": s.sdwt / s.seedno * 1000 if s.seedno > 1e-4 else 0.0,
            "HIAD": s.sdwt / s.topwt if s.topwt > 1e-4 and s.sdwt >= 1e-4 else 0.0,
            "PWAD": nint(s.podwt * 10),
            "P#AD": nint(s.podno),
            **means,
            "LN%D": s.pcnl,
            "SH%D": min(s.sdwt * 100 / s.podwt, 99.99) if s.podwt > 0.1 else 0.0,
            "HIPD": s.podwt / s.topwt if s.topwt > 1e-4 and s.podwt >= 1e-4 else 0.0,
            "PWDD": 0,
            "PWTD": nint(s.podwt * 10),
            "SLAD": s.sla,
            "CHTD": s.canht,
            "CWID": s.canwh,
            "NWAD": s.dwnod * 10,
            "RDPD": s.rtdep / 100,
            "RLAD": nint(s.trlv),
            **{f"RL{i}D": s.rlv[i] for i in range(1, min(10, max(4, s.nlayr)) + 1)},
            "SNW0C": nint(self.cumulative[0]),
            "SNW1C": nint(self.cumulative[1]),
        }
        nveg = s.wtnlf + s.wtnst
        npod = s.wtncan - nveg if s.podwt > 1e-4 else 0.0
        nitrogen = {
            **date,
            "CNAD": s.wtncan * 10,
            "GNAD": s.wtnsd * 10,
            "VNAD": nveg * 10,
            "GN%D": s.pcnsd,
            "VN%D": nveg / (s.wtlf + s.stmwt) * 100 if s.wtlf + s.stmwt > 1e-4 else 0.0,
            "NFXC": s.wtnfx * 10,
            "NUPC": s.wtnup * 10,
            "LNAD": s.wtnlf * 10,
            "SNAD": s.wtnst * 10,
            "LN%D": s.pcnl,
            "SN%D": s.pcnst,
            "SHND": s.pcnsh,
            "RN%D": s.pcnrt,
            "NFXD": s.nfixn * 10,
            "SNN0C": self.cumulative[2],
            "SNN1C": self.cumulative[3],
            "RNAD": s.wtnrt * 10,
            "SHNAD": s.wtnsh * 10,
            "FRN%D": npod / s.podwt * 100 if s.podwt > 1e-4 else 0.0,
            "FRNAD": npod * 10,
        }
        self.plant_c = {
            **date,
            "TWAD": nint(s.totwt * 10),
            "PHAD": s.pg,
            "CMAD": s.cminea,
            "CGRD": s.growth,
            "GRAD": s.grwres,
            "MRAD": s.mainr,
            "CHAD": s.cadlf + s.cadst,
            "CL%D": s.rhol * 100,
            "CS%D": s.rhos * 100,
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
        values = {
            "PDAT": s.yrplt,
            "EDAT": s.yremrg,
            "ADAT": s.yrnr1,
            "MDAT": s.yrnr7,
            "HDAT": yrdoy,
            "DWAP": s.sdrate,
            "CWAM": s.topwt * 10,
            "HWAM": s.sdwt * 10,
            "HWAH": s.sdwt * product * 10,
            "BWAH": (s.topwt - s.podwt) * byproduct * 10,
            "HWUM": s.sdwt / s.seedno if s.seedno > 1e-4 else 0.0,
            "H#AM": s.seedno,
            "H#UM": s.seedno / s.podno if s.podno > 1e-4 else 0.0,
            "NFXM": s.wtnfx * 10,
            "NUCM": s.wtnup * 10,
            "CNAM": s.wtncan * 10,
            "GNAM": s.wtnsd * 10,
            "PWAM": s.podwt * 10,
            "LAIX": s.laimx,
            "HIAM": s.sdwt / s.topwt if s.topwt > 1e-4 and s.sdwt >= 1e-4 else 0.0,
            "EYLDH": -99.0,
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
