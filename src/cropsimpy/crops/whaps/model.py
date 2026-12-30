"""WH_APSIM crop driver. WHAPS supplies its own water uptake to SPAM's XTRACT."""

from functools import partial
from types import SimpleNamespace

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import as_written, f_fmt, nint
from cropsimpy.core.fortran import single as f
from cropsimpy.core.precision import exp
from cropsimpy.crops.ceres.lignin import SenLig, senlig_ceres
from cropsimpy.crops.ceres.residues import hres_ceres
from cropsimpy.crops.mzcer.opharv import evaluate, new_plant_stres, plant_stres
from cropsimpy.crops.mzcer.pest import MaizePest
from cropsimpy.crops.opstress import OpStress
from cropsimpy.crops.opview import OpView
from cropsimpy.crops.plantp import PCeres, RootSoilVol
from cropsimpy.crops.summary import Summary
from cropsimpy.crops.whaps.growth import Growth
from cropsimpy.crops.whaps.nitrogen import GRAIN, LEAF, ROOT, SHEATH, STEM
from cropsimpy.crops.whaps.output import daily
from cropsimpy.crops.whaps.phenology import Phenology
from cropsimpy.crops.whaps.roots import total
from cropsimpy.io.genotype import scalar
from cropsimpy.soil.snow import snowfall


class Whaps:
    """State shared by WH_APSIM RATE, INTEGR, OUTPUT and SEASEND."""

    stage_names = (
        "",
        "Emergence ",
        "End Juveni",
        "End Veg   ",
        "End Ear Gr",
        "Beg Gr Fil",
        "Maturity  ",
        "Fallow    ",
        "Sowing    ",
        "Germinate ",
        "",
        "",
        "",
        "End Gr Fil",
        "Start Sim ",
        "End Sim   ",
        "Harvest   ",
        "",
        "",
        "Failure   ",
        "Harvest   ",
    )
    pest = None
    # The layer properties that WH_APSIM, WH_GROSUB and nwheats_fac copy from SOILPROP.
    soil_properties = ("dlayr", "ll", "dul", "sat", "wr", "bd", "kg2ppm")

    @property
    def state(self):
        """The CERES reporting interface uses the driver as its shared state."""
        return self

    @property
    def mdate(self):
        return self.phen.mdate

    @mdate.setter
    def mdate(self, value):
        self.phen.mdate = value

    def __init__(self, setup):
        self.setup = setup
        soil, planting = setup.soilprop, setup.planting
        if setup.ecotype is None or setup.species is None:
            raise ValueError("WHAPS requires its ecotype and species coefficients")
        self.yrplt = setup.yrplt
        # The population at emergence, or at seeding if it is not positive (IPPLNT_Inp), and the
        # depth, as OPTEMPY2K writes them: whole populations with more than 9999 seeds per m2
        ppop, ppoe = f(planting.ppop or 0.0), f(planting.ppoe or 0.0)
        pltpop = ppoe if ppoe > 0.0 else ppop
        pltpop = f(nint(pltpop) if ppop > 9999.0 else as_written(pltpop, 1))
        self.phen = p = Phenology(
            setup.cultivar,
            setup.ecotype,
            setup.species,
            f(as_written(planting.pldp, 1)),
            soil.layers("dlayr"),
            soil.layers("ll"),
            setup.iswwat == "Y",
        )
        p.stgdoy[7] = setup.yrsim
        self.growth = g = Growth(p, soil, setup.species, pltpop, setup.iswnit == "Y")
        g.ozone = setup.iswdis == "O"
        g.swfac = 1.0
        self.soil_seen = [soil.layers(name) for name in self.soil_properties]
        self.snow = self.canht = self.maxlai = self.topwt = 0.0
        self.n = soil.nlayr
        self.kep = f(f(f(0.85) / f(1.0 - f(0.07))) * f(1.0 - f(0.25)))
        self.pormin = scalar(g.sp, "PORM")
        self.rwumx = scalar(g.sp, "RWMX")
        self.yrsim = setup.yrsim
        self.stgdoy = p.stgdoy
        self.turfac = self.swfac = self.agefac = self.nstres = 1.0
        self.pstres1 = self.pstres2 = 1.0
        self.tmnc = scalar(g.sp, "TMNC")
        self.istage = p.istage
        self.cannaa = self.canwaa = 0.0
        # The days since the last line of WH_OPGROW (COUNT), which no initialization sets to
        # zero: those that a season leaves after its last line divide the first of the next
        # (`Land._carry_crop`)
        self.count = 0
        self.plantstres = new_plant_stres()
        self.opstress = OpStress(phases=False)
        self.opstress.seasinit(self.plantstres)
        self.opview = self.evaluation = None
        # WH_GROSUB calls P_Ceres when the season starts and at emergence, and not again: the
        # crop takes up no phosphorus and its roots mark no soil (FracRts), and what it leaves
        # at harvest has the concentrations of the emergence.
        self.pceres = PCeres(
            setup.rootsoilvol or RootSoilVol(), setup.species, setup.plantp_outputs
        )
        self.pceres.seasinit(self._phosphorus_state())

        if setup.iswdis == "Y":
            if setup.path_t is None or not setup.path_t.is_file():
                raise ValueError("WHAPS pest simulation requires a FileT (.WHT) observation file")
            self.pest = MaizePest(
                setup.path_t,
                setup.treatment_number,
                self._pest_state(self.yrsim, 0),
                experiment_dir=setup.experiment_dir,
                multi=setup.multi,
                rnmode=setup.rnmode,
                yrdif=setup.yrdif,
                first_weather_date=setup.first_weather_date,
                model="WHAPS",
                pid=setup.pest_pid,
            )

    def _pest_state(self, date, das):
        """WH_APSIM supplies the same arguments as MZ_CERES, with CLW and SLDOT."""
        g = self.growth
        return SimpleNamespace(
            crop="WH",
            yrdoy=date,
            das=das,
            yrplt=self.yrplt,
            nlayr=self.n,
            dlayr=[0.0, *self.setup.soilprop.layers("dlayr")],
            rlv=[0.0, *g.roots.rlv],
            arealf=f(g.lai * 10000.0),
            sla=f(g.sla / 100.0),
            wtlf=f(g.weight[LEAF] * g.pop),
            topwt=self.topwt,
            carbo=g.carbon,
            rtwto=getattr(self, "rtwto", 0.0),
            stmwto=f(g.weight[STEM] * g.pop),
            sdwt=f(g.weight[GRAIN] * g.pop),
            pltpop=g.pop,
            vstage=0.0,
        )

    def _phosphorus_state(self, leaf=0.0, stem=0.0, root=0.0):
        """The arguments of P_Ceres: the masses (g/m2) that WH_GROSUB has set by then."""
        spacing = self.setup.planting.plrs
        return SimpleNamespace(
            crop="WH",
            iswpho=self.setup.iswpho,
            pltpop=self.growth.pop,
            rowspc=spacing if spacing is not None else -99.0,
            wtlf=leaf,
            stmwto=stem,
            rtwto=root,
            podwt=0.0,
            sdwt=0.0,
            stem2ear=0.0,
            vegfrac=0.0,
            seedfrac=0.0,
        )

    def pest_output(self, yrdoy, das):
        return self.pest.output(self, yrdoy, das)

    def report(self, ideto, titlet, run=1):
        """Initialize the phase summaries shared with CERES-Maize."""
        self.opstress = OpStress(phases=True)
        self.opstress.seasinit(self.plantstres, ideto)
        self.opview = OpView(list(self.stage_names), "WH", titlet, run)

    def overview_day(self, yrdoy, header):
        """WH_OPHARV passes XN (zero), not the Zadoks stage, as leaf number."""
        if self.opview is not None:
            self.opview.output(
                yrdoy,
                self.yrplt,
                self.yrsim,
                self.plantstres,
                self.stgdoy,
                f(self.topwt * 10.0),
                self.growth.lai,
                0.0,
                self.growth.wtncan,
                self.istage,
                header,
            )

    def stresses(self, day):
        """WH_GROSUB and WH_NFACTO report the old CERES factors to OPSTRESS.

        The four NWheat nitrogen factors and the two water factors driving
        growth are different. WH_OPGROW uses those for the daily files.
        """
        g, p = self.growth, self.phen
        sp = g.sp
        self.istage = p.istage
        if not 1 <= p.istage <= 6:
            # WH_APSIM, when WH_GROSUB is not called (before emergence, and from the maturity
            # day on, whose stage is 7 once WH_PHENOL has run): SWFAC = 1.0, and the other
            # factors keep the values of the last day of growth
            self.swfac = 1.0
            return
        if day.yrdoy == self.mdate:
            return
        if day.yrdoy == self.stgdoy[3]:
            self.canwaa = scalar(sp, "STMWTE")
            if self.setup.iswnit != "N":
                self.cannaa = f(f(self.canwaa * scalar(sp, "TANCE")) * g.pop)
        self.agefac = self.nstres = 1.0
        if p.xstag_nw < 4.0:
            self.tmnc = f(f(1.25 - f(f(0.2) * p.xstag_nw)) / 100.0)
        if self.setup.iswnit != "N" and p.istage < 7:
            a, b = (scalar(sp, name) for name in ("CTCNP1", "CTCNP2"))
            if min(a, b) < 1e-6:
                a, b = f(1.52), f(0.160)
            critical = f(f(exp(f(a - f(b * p.xstage)))) / 100.0)
            if critical > self.tmnc:
                frac = f(f(critical - scalar(sp, "TANCE")) / f(critical - self.tmnc))
                self.agefac = max(f(0.001), min(1.0, f(1.0 - frac)))
            slope, offset = (0.4, 0.6) if self.agefac > 0.5 else (1.2, 0.2)
            self.nstres = f(f(self.agefac * f(slope)) + f(offset))
        self.turfac = self.swfac = 1.0
        if p.water and day.eop > 0.0:
            ep1 = f(day.eop * f(0.1))
            self.swfac = min(1.0, f(day.trwup / ep1))
            threshold = scalar(sp, "RWUEP1")
            if f(day.trwup / ep1) < threshold:
                stress = f(f(f(1.0 / threshold) * day.trwup) / ep1)
                self.turfac = f(int(f(stress * 1000)) / 1000.0)

    def read_soil(self):
        """Give the crop today's soil layers.

        The NWheat routines copy SOILPROP on every call. SOILDYN changes the thickness, the
        bulk density and the water limits of a layer when its organic matter grows or when
        it is tilled, so the values of the first day do not hold for the season.
        """
        soil = self.setup.soilprop
        layers = [soil.layers(name) for name in self.soil_properties]
        if layers != self.soil_seen:
            self.soil_seen = layers
            self.growth.read_soil(soil)

    def rate(self, day):
        p, g, w = self.phen, self.growth, day.weather
        if p.istage in (8, 9):
            self.read_soil()
            g.rate(f(w.co2), day.sw[1 : self.n + 1])
            g.co2_response(f(w.tmax), f(w.tmin), f(w.co2))

    def integr(self, day):
        p, g, w = self.phen, self.growth, day.weather
        date = day.yrdoy
        if date != self.yrplt and p.istage == 7:
            return
        self.read_soil()
        end = self.n + 1
        sw = list(map(f, day.sw[1:end]))
        high, low = f(w.tmax), f(w.tmin)
        if p.use_snow:
            self.snow, _ = snowfall(day.snow, high, w.rain)
        if self.pest is not None:
            state = self._pest_state(date, day.das)
            a = self.pest.a
            a.clw, a.sldot = g.clw, g.sldot
            self.pest.damage(state)
            g.pest = a
            g.asmdot, g.disla = a.asmdot, a.disla
            g.roots.rlv = state.rlv[1:]
        stage = p.istage
        p.step(date, high, low, w.twilen, sw, snow=self.snow)
        if stage in (1, 9) or stage == 8 and p.istage == 9:
            g.cold_damage(1 if stage == 1 else p.istage, high, low, w.rain)
        if date == p.yremrg:
            self.rtwto = f(scalar(g.sp, "RTWTE") * g.pop)
            leaf, stem = (f(scalar(g.sp, name) * g.pop) for name in ("LFWTE", "STMWTE"))
            self.pceres.emerg(self._phosphorus_state(leaf, stem, self.rtwto))
        if p.status == 12:
            # No germination or no emergence (WH_PHENOL): PLTPOP = 0.00 and GPP = 1.0
            g.pop = 0.0
            g.gpp = 1.0
        elif p.mdate == date and g.pop != 0.0 and g.gpp <= 0.0:
            # WH_PHENOL gives a grain to every plant that has none on its day of maturity
            g.gpp = 1.0
        self.stresses(day)
        g.swfac = self.swfac
        try:
            g.integrate(
                date,
                high,
                low,
                f(w.srad),
                sw,
                day.no3[1:end],
                day.nh4[1:end],
                day.wtdep,
                day.eo,
                day.es,
                w.ozon7,
            )
        except (FloatingPointError, ValueError) as stop:
            # Where DSSAT-CSM stops (`nitrogen.trapped`, and its error 99): say on which day
            raise type(stop)(f"{stop}, on day {date}") from None
        self.topwt = max(0.0, total(f(x * g.pop) for x in g.weight[LEAF : GRAIN + 1]))
        self.maxlai = max(self.maxlai, g.lai)
        if 1 <= p.istage <= 6 and date != p.mdate:
            # WH_GROSUB returns before these on the day that WH_PHENOL ends a crop that did
            # not germinate or emerge (IF (MDATE == YRDOY) RETURN): the weather keeps its own
            # temperature of that day and the VPD reports of the last day of growth.
            w.tgroav, w.vpdf, w.vpd_transp = g.canopy, g.vpdf, g.roots.vpd

    def output(self, day, frop):
        date = day.yrdoy
        self.yrdoy = date
        if date == day.yrend:
            self.stgdoy[16] = date
        w = day.weather
        self.opstress.output(
            plant_stres(self, self.plantstres),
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
        reports = self.setup.idetg != "N"  # WH_OPGROW returns at once if not
        if reports:
            self.count += 1
        if day.das % frop != 0 and date not in (self.yrplt, self.phen.mdate):
            return None, None
        dap = max(0, timdif(self.yrplt, date))
        try:
            grow, nitrogen = daily(
                self.growth, date, day.das, dap if dap <= day.das else 0,
                self.setup.nitrogen_report, self.canht,
            )  # fmt: skip
        except FloatingPointError as stop:
            raise FloatingPointError(f"{stop}, on day {date}") from None
        # WH_OPGROW resets all accumulators *outside* the print block
        # (lines 257–266). Only COUNT persists between two printed days.
        if reports:
            for key in ("WSPD", "NSTD", "WSGD", "KSTD"):
                grow[key] = f(grow[key] / self.count)
            self.count = 0
        return grow, nitrogen

    def residues(self):
        """Supply the harvest pools passed by WH_APSIM to HRes_Ceres.

        WH_GROSUB updates RTWT and PODWT at output. STOVWT, STOVN and ROOTN
        retain their values from emergence. GRNWT remains zero.
        """
        g, setup = self.growth, self.setup
        enabled = setup.iswnit != "N" and self.phen.yremrg > 0
        stem = scalar(g.sp, "STMWTE") if self.phen.yremrg > 0 else 0.0
        zeros = [0.0] * (self.n + 1)
        s = SimpleNamespace(
            crop="WH",
            nlayr=self.n,
            iswpho=setup.iswpho,
            iswnit=setup.iswnit,
            pceres=self.pceres,
            harvfrac=[0.0, *setup.harvfrac],
            dlayr=[0.0, *setup.soilprop.layers("dlayr")],
            pltpop=g.pop,
            rlv=[0.0, *g.roots.rlv],
            rtwt=g.weight[ROOT],
            stovwt=stem,
            grnwt=0.0,
            podwt=f(g.weight[SHEATH] * g.pop),
            wtnsd=g.nitrogen_by_part[GRAIN],
            rootn=f(scalar(g.sp, "RANCE") * scalar(g.sp, "RTWTE")) if enabled else 0.0,
            stovn=f(scalar(g.sp, "TANCE") * stem) if enabled else 0.0,
            senlig=partial(senlig_ceres, setup.senlig or SenLig(), "WH", g.sp),
            senesce_rese=zeros,
            senesce_resp=zeros,
            senesce_reswt=zeros,
            senesce_reslig=zeros,
        )
        hres_ceres(s, setup.rnmode)
        return s

    def summary(
        self, hdate, totir, cep, cumnit, observed=(), trtnum=1, iplti="R", errcode=0,
        first_weather_date=-99,
    ):  # fmt: skip
        """WH_OPHARV values sent to SUMVALS."""
        g, p = self.growth, self.phen
        yield_ = f(f(g.weight[GRAIN] * g.pop) * 10.0)
        seed_weight = f(yield_ / 10.0)
        number = f(g.gpp * g.pop)
        canopy = f(self.topwt * 10.0)
        self.yield_ = yield_
        # WH_GROSUB works out the N of the grain (GNUP and XGNP) on the maturity day, in
        # whatever phase it is called: a crop harvested before maturity has none
        matured = p.mdate > 0
        values = {
            "PDAT": self.yrplt,
            "HDAT": hdate,
            "CRST": p.status,
            "ADAT": p.isdate,
            "MDAT": p.mdate,
            "EDAT": p.yremrg,
            "DWAP": -99.0,
            "CWAM": canopy,
            "HWAM": f(seed_weight * 10.0),
            "HWAH": f(f(seed_weight * self.setup.harvfrac[0]) * 10.0),
            "BWAH": 0.0,
            "HWUM": f(f(seed_weight / number) * 1000.0) if number > 0 else 0.0,
            "H#AM": number,
            "H#UM": g.gpp,
            "NFXM": 0.0,
            "NUCM": f(f(g.nitrogen.uptake / 10.0) * 10.0),
            "CNAM": f(g.wtncan * 10.0),
            "GNAM": f(f(g.nitrogen.pool[GRAIN] * g.pop) * 10.0) if matured else 0.0,
            "PWAM": f(f(g.weight[SHEATH] * g.pop) * 10.0),
            "LAIX": self.maxlai,
            "HIAM": f(yield_ / canopy) if canopy > 0 else 0.0,
        }
        for key in ("ED", "AD", "MD"):
            when = values[key + "AT"]
            values[key + "AP"] = timdif(self.yrplt, when) if when > 0 and self.yrplt > 0 else -99
        state = SimpleNamespace(
            yrsim=self.yrsim,
            yrplt=self.yrplt,
            isdate=p.isdate,
            mdate=p.mdate,
            yremrg=p.yremrg,
            yield_=yield_,
            gpsm=number,
            skerwt=values["HWUM"],
            gpp=g.gpp,
            maxlai_opharv=self.maxlai,
            hi=values["HIAM"],
            gnup=values["GNAM"],
            wtncan=g.wtncan,
            aptnup=0.0,
            xgnp=f(f(g.nitrogen.pool[GRAIN] * 100) / g.weight[GRAIN])
            if matured and g.weight[GRAIN] > 0
            else 0.0,
            canwaa=self.canwaa,
            cannaa=self.cannaa,
            xn=0.0,
        )
        self.evaluation = evaluate(
            state, observed, trtnum, iplti, canopy, 0.0, first_weather_date=first_weather_date
        )
        # WH_OPHARV writes mg per kernel, while maize uses g.
        self.evaluation.simulated[8] = f_fmt(state.skerwt, 8, 1)
        values.update(
            self.opstress.seasend(
                yield_,
                canopy,
                totir,
                cep,
                cumnit,
                values["NUCM"],
                self.setup.iswnit,
                self.setup.iswwat,
                "WH",
                errcode,
            )
        )
        return Summary(values=values)
