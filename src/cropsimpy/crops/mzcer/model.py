"""The CERES-Maize model (DSSAT-CSM model ``MZCER``).

`Mzcer` is what the simulation driver talks to. It follows the phase protocol of DSSAT-CSM:
it is initialized once, and then every day it is asked to integrate and for its outputs.
The equations in this package use ``f`` (Fortran REAL) at each arithmetic operation.
Root length and leaf expansion truncate a REAL product, so rounding only the reported
values would change resource uptake and growth on subsequent days.

CERES-Maize has no rates of its own: it computes the day's growth in the ``INTEGR`` phase,
when the soil and the soil-plant-atmosphere modules have already integrated theirs.

``MZ_CERES`` runs two other models with the same phenology, roots, pests and outputs, and so
does `Mzcer`: IXIM maize (`cropsimpy.crops.mzixm`), with its own phenology and growth, and
CERES-Sweetcorn (`cropsimpy.crops.swcer`), with its own growth.

Fortran source: ``Plant/CERES-Maize/MZ_CERES.for`` and the end-of-season values written by
``MZ_OPHARV.for``. The daily values of ``MZ_OPGROW.for`` and ``MZ_OPNIT.for`` and the harvest
residues of ``Plant/CERES-SharedFiles/HResCeres.for``, which other CERES models share, are in
`cropsimpy.crops.ceres`.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import NL, one_based
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.ceres.environment import Environment, SoilLayers
from cropsimpy.crops.ceres.output import OpGrow, opgrow, opnit
from cropsimpy.crops.ceres.residues import hres_ceres
from cropsimpy.crops.mzcer.grosub import grosub, grosub_output, grosub_seasend, grosub_seasinit
from cropsimpy.crops.mzcer.init import Inputs, init
from cropsimpy.crops.mzcer.opharv import Evaluation, evaluate, new_plant_stres, plant_stres
from cropsimpy.crops.mzcer.pest import MaizePest
from cropsimpy.crops.mzcer.phenol import phenol, phenol_seasinit
from cropsimpy.crops.mzcer.roots import rootgr, rootgr_seasinit
from cropsimpy.crops.mzcer.state import State
from cropsimpy.crops.opstress import OpStress
from cropsimpy.crops.opview import OpView
from cropsimpy.crops.plantp import PCeres, RootSoilVol
from cropsimpy.crops.summary import Summary

# Names of the growth stages, by their number in ``STGDOY`` (index 0 not used), as
# ``MZ_OPHARV`` gives them to ``OPVIEW``: the stages that ``MgmtEvent.OUT`` reports.
STNAME = (
    "",
    "End Juveni",
    "Floral Ini",
    "75% Silkin",
    "Beg Gr Fil",
    "End Gr Fil",
    "Maturity  ",
    "Sowing    ",
    "Germinate ",
    "Emergence ",
    *(["          "] * 4),
    "Start Sim ",
    "End Sim   ",
    "Harvest   ",
    *(["          "] * 3),
    "Harvest   ",
)


class Mzcer:
    """CERES-Maize."""

    def __init__(self, inputs: Inputs, soil: SoilLayers) -> None:
        """Read the inputs and start the season (the ``RUNINIT`` and ``SEASINIT`` phases)."""
        self.state = s = State()
        init(s, inputs)
        self._fresh_weight = None  # SW_FreshWt, in its OUTPUT phase
        if inputs.model == "MZIXM":
            from cropsimpy.crops.mzixm import grosub as ix_growth
            from cropsimpy.crops.mzixm import init_ixim
            from cropsimpy.crops.mzixm import phenol as ix_stages

            init_ixim(s, inputs)
            self._phenol = ix_stages.phenol
            self._grosub = ix_growth.grosub
            self._growth_output = ix_growth.grosub_output
            self._growth_seasend = ix_growth.grosub_seasend
            init_stages = ix_stages.phenol_seasinit
            init_growth = ix_growth.grosub_seasinit
        elif inputs.model == "SWCER":
            from cropsimpy.crops.swcer import grosub as sw_growth
            from cropsimpy.crops.swcer import init_sweetcorn
            from cropsimpy.crops.swcer.freshwt import freshwt_output

            init_sweetcorn(s, inputs)
            self._phenol = phenol
            self._grosub = sw_growth.grosub
            # SW_GROSUB has the OUTPUT and SEASEND phases of MZ_GROSUB
            self._growth_output = grosub_output
            self._growth_seasend = grosub_seasend
            init_stages = phenol_seasinit
            init_growth = sw_growth.grosub_seasinit
            self._fresh_weight = freshwt_output
        else:
            self._phenol = phenol
            self._grosub = grosub
            self._growth_output = grosub_output
            self._growth_seasend = grosub_seasend
            init_stages = phenol_seasinit
            init_growth = grosub_seasinit
        s.nlayr = len(soil.dlayr)
        self.update_soil(soil)
        self.pest = None
        if inputs.iswdis == "Y":
            self.pest = MaizePest(
                inputs.path_t,
                inputs.treatment_number,
                s,
                experiment_dir=inputs.experiment_dir,
                multi=inputs.multi,
                rnmode=inputs.rnmode,
                yrdif=inputs.yrdif,
                first_weather_date=inputs.first_weather_date,
                model=inputs.model,
                pid=inputs.pest_pid,
            )
        # The plant phosphorus model (P_Ceres), with the root zone that it shares with the soil
        rootsoilvol = inputs.rootsoilvol if inputs.rootsoilvol is not None else RootSoilVol()
        s.pceres = PCeres(rootsoilvol, inputs.species, inputs.plantp_outputs)
        # MZ_OPHARV: the phases and stresses that OPSTRESS sums, and the part of the crop in
        # OVERVIEW.OUT (OPVIEW), which the driver asks for with `report`.
        self.plantstres = new_plant_stres()
        self.opstress = OpStress(phases=False)
        self.opview: OpView | None = None
        self.evaluation: Evaluation | None = None  # Simulated and measured, at the end
        # Today's line of FreshWt.OUT, which only sweet corn has (SW_FreshWt)
        self.fresh_output: dict[str, float] | None = None

        s.stgdoy[14] = s.yrsim
        s.mdate = -99
        init_stages(s)
        init_growth(s)
        rootgr_seasinit(s)
        # MZ_OPGROW, MZ_OPNIT
        s.cumsensurf = 0.0
        s.cumsensoil = 0.0
        s.cumsensurfn = 0.0
        s.cumsensoiln = 0.0
        # MZ_OPGROW's count of the days since its last line (COUNT). DSSAT never sets it back
        # to zero when a season starts: what a season leaves reaches the first line of the
        # next, on its planting day, where it divides the stresses of that day. The session
        # gives the count; a model on its own starts from zero, as the first run of DSSAT.
        s.opgrow = inputs.opgrow if inputs.opgrow is not None else OpGrow()
        # MZ_OPHARV: it sets the date of silking back to "not reached".
        s.maxlai_opharv = 0.0
        s.yremrg = -99
        s.isdate = -99
        self.opstress.seasinit(self.plantstres)

    def report(self, ideto: str, titlet: str, run: int = 1) -> None:
        """Report the season to ``OVERVIEW.OUT`` and ``EnvSum.OUT`` (``OPVIEW``, ``OPSTRESS``).

        ``ideto`` is the overview switch, ``titlet`` the name of the treatment and ``run`` the
        number of the run. Without this call only the season is summed, for ``Summary.OUT``.
        """
        self.opstress = OpStress(phases=True)
        self.opstress.seasinit(self.plantstres, ideto)
        self.opview = OpView(list(STNAME), self.state.crop, titlet, run)

    def overview_day(self, yrdoy: int, header: list[str]) -> None:
        """Write today's lines of the crop to ``OVERVIEW.OUT`` (``MZ_OPHARV`` and ``OPVIEW``).

        Called every day of the simulation, after `output` on the days the crop is in the
        field; ``header`` holds the header of the run, which goes to the file on the
        planting day.
        """
        s = self.state
        if self.opview is None:
            return
        plantstres = self.plantstres
        plantstres.w_grow = s.turfac
        plantstres.n_grow = s.agefac
        plantstres.p_grow = s.pstres2
        plantstres.p_phot = s.pstres1
        self.opview.output(
            yrdoy, s.yrplt, s.yrsim, plantstres, s.stgdoy, f(s.topwt * 10.0), s.xlai, s.xn,
            s.wtncan, s.istage, header,
        )  # fmt: skip

    def update_soil(self, soil: SoilLayers) -> None:
        """Take the properties of the soil layers, which the soil module may change daily."""
        s = self.state
        s.dlayr = one_based(map(f, soil.dlayr))
        s.ds = one_based(map(f, soil.ds))
        s.ll = one_based(map(f, soil.ll))
        s.dul = one_based(map(f, soil.dul))
        s.sat = one_based(map(f, soil.sat))
        s.shf = one_based(map(f, soil.shf))
        s.kg2ppm = one_based(map(f, soil.kg2ppm))

    def start_roots(self) -> None:
        """Start the roots in the layers of the soil as they are now (``MZ_ROOTGR``).

        It keeps the water that a layer can hold for the roots (``ESW``) for the season.
        """
        rootgr_seasinit(self.state)

    def _take(self, env: Environment) -> None:
        s = self.state
        s.yrdoy = env.yrdoy
        s.das = env.das
        s.srad = f(env.srad)
        s.tmax = f(env.tmax)
        s.tmin = f(env.tmin)
        s.co2 = f(env.co2)
        s.ozon7 = f(env.ozon7)
        if env.hourly is not None:
            weather = env.hourly
            s.amtrh = weather.amtrh
            s.azzon = weather.azzon
            s.beta = weather.beta
            s.frdifp = weather.frdifp
            s.parhr = weather.parhr
            s.sndn = weather.sndn
            s.snup = weather.snup
            s.tairhr = weather.tairhr
        s.dayl = f(env.dayl)
        s.twilen = f(env.twilen)
        s.snow = f(env.snow)
        s.sw = one_based(map(f, env.sw))
        s.no3 = one_based(map(f, env.no3))
        s.nh4 = one_based(map(f, env.nh4))
        s.eop = f(env.eop)
        s.trwup = f(env.trwup)
        s.yrend = env.yrend
        if env.spi_avail:
            s.spi_avail = one_based(map(f, env.spi_avail))
        if env.ski_avail:
            s.ski_avail = one_based(map(f, env.ski_avail))

    def rate(self) -> None:
        """Nothing is computed in the ``RATE`` phase; yesterday's senescence is forgotten.

        The driver (``PLANT``) sets the senesced matter to zero when the day starts, once the
        soil has taken it.
        """
        s = self.state
        s.senesce_reswt = [0.0] * (NL + 1)
        s.senesce_reslig = [0.0] * (NL + 1)
        s.senesce_rese = [0.0] * (NL + 1)
        s.senesce_resp = [0.0] * (NL + 1)

    def integrate(self, env: Environment) -> None:
        """Develop and grow the crop for a day (the ``INTEGR`` phase).

        ``env`` holds today's weather, the potential transpiration and root water uptake that
        the soil-plant-atmosphere module computed for today, and the water and the nitrogen
        of the soil after today's integration of the soil modules.
        """
        s = self.state
        self._take(env)

        # Both pest phases operate on yesterday's crop, before phenology and growth.
        if self.pest is not None:
            self.pest.damage(s)

        if s.yrdoy == s.yrplt or s.istage != 7:
            self._phenol(s)

        if s.istage > 0 and s.istage <= 6:
            self._grosub(s)
        else:
            s.uno3 = [0.0] * (NL + 1)
            s.unh4 = [0.0] * (NL + 1)
            s.puptake = [0.0] * (NL + 1)
            s.swfac = 1.0

        if s.iswwat == "Y":
            s.depmax = s.ds[s.nlayr]
            rootgr(s)

    def pest_output(self, yrdoy: int, das: int) -> dict[str, float]:
        """Return the Pest.OUT row, including the days before planting."""
        assert self.pest is not None
        return self.pest.output(self.state, yrdoy, das)

    @property
    def mature(self) -> bool:
        """True once the crop has reached maturity or has failed."""
        return self.state.mdate > 0

    def output(
        self, env: Environment, frop: int = 1
    ) -> tuple[dict[str, float] | None, dict[str, float] | None]:
        """Return today's values of ``PlantGro.OUT`` and of ``PlantN.OUT`` (``OUTPUT`` phase).

        The keys are DSSAT's output codes. Call it after `integrate`, from the planting day on,
        every day. ``frop`` is the frequency of the daily outputs (``FROPT``): ``MZ_OPGROW``
        and ``MZ_OPNIT`` write every ``frop`` days after the start of the run, on the planting
        day and on the day of maturity, and the values are ``None`` on the other days.
        """
        s = self.state
        s.yrdoy = env.yrdoy
        s.das = env.das
        s.yrend = env.yrend
        if s.yrdoy == s.yrend:
            s.stgdoy[16] = s.yrend

        if s.yrdoy >= s.yrplt:
            self._growth_output(s)
            s.pceres.output(s, frop)  # P_Ceres, at the end of MZ_GROSUB's OUTPUT
            if self._fresh_weight is not None:
                self.fresh_output = self._fresh_weight(s, frop)

        prints = s.das % frop == 0 or s.yrdoy == s.yrplt or s.yrdoy == s.mdate
        growth = opgrow(s, prints)  # MZ_OPGROW
        nitrogen = opnit(s, prints)  # MZ_OPNIT

        # MZ_OPHARV: the maximum leaf area index and the environment and stresses of each
        # phase (OPSTRESS)
        s.maxlai_opharv = max(s.maxlai_opharv, s.xlai)
        self.opstress.output(
            plant_stres(s, self.plantstres), env.tmax, env.tmin, env.rain, env.dayl, env.srad,
            env.co2, env.et, env.ep, env.eo, env.evap,
        )  # fmt: skip
        return growth, nitrogen

    def summary(
        self,
        hdate: int,
        totir: float = 0.0,
        cep: float = 0.0,
        cumnit: float = 0.0,
        observed: Sequence[Mapping[str, Any]] = (),
        trtnum: int = 1,
        iplti: str = "R",
        errcode: int = 0,
        first_weather_date: int = -99,
    ) -> Summary:
        """Return the end-of-season results (the ``SEASEND`` phase).

        ``hdate`` is the last day of the season, ``totir`` the irrigation applied during it
        (mm), ``cep`` the transpiration (mm) and ``cumnit`` the fertilizer N applied (kg/ha).
        ``observed`` holds the rows of the FileA, ``trtnum`` the treatment and ``iplti`` the
        planting option: the simulated and measured values are left in `evaluation`.
        """
        s = self.state
        self._growth_seasend(s)

        # MZ_OPHARV
        stovsenes = s.senesce_reswt[0]
        yrnr1 = s.isdate
        if s.topwt > 0.0 and s.yield_ >= 0.0:
            s.hi = f(s.yield_ / f(s.topwt * 10.0))
        else:
            s.hi = 0.0

        # Yield harvested (100% by default) and by-product harvested (none by default).
        # Senesced leaves stay on the plant and are part of the by-product.
        s.sdwt = f(s.yield_ / 10.0)
        sdwtam = s.sdwt
        s.sdwtah = f(s.sdwt * s.harvfrac[1])
        s.bwah = f(f(s.stover + stovsenes) * s.harvfrac[2])
        pbioms = f(s.topwt * 10.0)

        dnr0 = timdif(s.yrplt, s.yremrg) if s.yremrg > 0 and s.yrplt > 0 else -99
        if dnr0 <= 0 or s.yrplt <= 0:
            s.yremrg = -99

        def days_after_planting(yrdoy: int) -> int:
            return timdif(s.yrplt, yrdoy) if yrdoy > 0 and s.yrplt > 0 else -99

        values = {
            "PDAT": s.yrplt,
            "EDAT": s.yremrg,
            "ADAT": yrnr1,
            "MDAT": s.mdate,
            "HDAT": hdate,
            # Days after planting, as the wheat and barley model reports them.
            "EDAP": days_after_planting(s.yremrg),
            "ADAP": days_after_planting(yrnr1),
            "MDAP": days_after_planting(s.mdate),
            "DWAP": -99.0,
            "CWAM": f(s.topwt * 10.0),
            "HWAM": f(sdwtam * 10.0),
            "HWAH": f(s.sdwtah * 10.0),
            # MZ_OPHARV sends a tenth of the by-product and OPSUM writes ten times that
            "BWAH": f(f(s.bwah / 10.0) * 10.0),
            "HWUM": s.skerwt,
            "H#AM": s.seedno,
            "H#UM": s.gpp,
            "NFXM": 0.0,
            "NUCM": f(s.wtnup * 10.0),
            "CNAM": f(s.wtncan * 10.0),
            "GNAM": s.gnup,
            "PWAM": f(s.podwt * 10.0),
            "LAIX": s.maxlai_opharv,
            "HIAM": s.hi,
            "CRST": s.cropstatus,
        }
        # The comparison with the measurements: OPVIEW sets it in OVERVIEW.OUT and OPSUM in
        # Evaluate.OUT.
        # BWAM is a single-precision sum: the by-product of a run can fall on a half kg/ha.
        bwam = f(s.stover + stovsenes)
        self.evaluation = evaluate(
            s, observed, trtnum, iplti, pbioms, bwam, first_weather_date=first_weather_date
        )
        values.update(
            self.opstress.seasend(
                s.yield_, pbioms, totir, cep, cumnit, values["NUCM"], s.iswnit, s.iswwat,
                s.crop, errcode,
            )
        )  # fmt: skip

        # HRes_Ceres leaves residues only in a sequence: ``rnmode`` is set by the driver.
        hres_ceres(s, getattr(self, "rnmode", "C"))
        # The senesced matter is set to zero for the next season.
        s.senesce_reswt = [0.0] * (NL + 1)
        s.senesce_reslig = [0.0] * (NL + 1)
        s.senesce_rese = [0.0] * (NL + 1)
        s.senesce_resp = [0.0] * (NL + 1)
        return Summary(values)
