"""Daily CERES-Sorghum driver, outputs, evaluation and harvest.

Fortran sources: Plant/CERES-Sorghum/SG_CERES.for and SG_OPHARV.for,
Plant/CERES-Maize/MZ_OPGROW.for and MZ_OPNIT.for, and
Plant/CERES-SharedFiles/HResCeres.for.
"""

from collections.abc import Mapping, Sequence
from typing import Any

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.ceres.environment import Environment, SoilLayers
from cropsimpy.crops.ceres.inputs import Inputs
from cropsimpy.crops.ceres.model import CeresModel
from cropsimpy.crops.ceres.output import opgrow, opnit
from cropsimpy.crops.ceres.pest import CeresPest
from cropsimpy.crops.ceres.residues import hres_ceres
from cropsimpy.crops.opstress import OpStress
from cropsimpy.crops.opview import OpView
from cropsimpy.crops.plantp import PCeres, RootSoilVol
from cropsimpy.crops.sgcer.grosub import grosub, grosub_seasinit
from cropsimpy.crops.sgcer.init import init
from cropsimpy.crops.sgcer.opharv import Evaluation, evaluate, new_plant_stres, plant_stres
from cropsimpy.crops.sgcer.phenol import phenol, phenol_seasinit
from cropsimpy.crops.sgcer.roots import rootgr, rootgr_seasinit
from cropsimpy.crops.sgcer.state import State
from cropsimpy.crops.summary import Summary

# Names of the growth stages, by their number in ``STGDOY`` (index 0 not used), as
# ``SG_OPHARV`` gives them to ``OPVIEW``: the stages that ``MgmtEvent.OUT`` reports.
STNAME = (
    "",
    "End Juveni",
    "Panicle In",
    "End Lf Gro",
    "End Pan Gr",
    "End Mn Fil",
    "Maturity  ",
    "Sowing    ",
    "Germinate ",
    "Emergence ",
    *(["          "] * 4),
    "Start Sim ",
    "End Sim   ",
    "Anthesis  ",
    *(["          "] * 3),
    "Harvest   ",
)


class Sgcer(CeresModel):
    """Run one CERES-Sorghum season with daily weather and soil conditions.

    The crop takes soil water and nutrient contents after soil integration.
    The next day the soil receives its nutrient uptake and senesced root material.
    Use the public simulate function to run this coupled system from a FileX.
    """

    def __init__(self, inputs: Inputs, soil: SoilLayers, *, defer_seasinit: bool = False) -> None:
        """Read the inputs and start the season (the ``RUNINIT`` and ``SEASINIT`` phases)."""
        self.state = s = State()
        init(s, inputs)
        s.nlayr = len(soil.dlayr)
        self.update_soil(soil)
        self.pest = None
        self._inputs = inputs
        # The plant phosphorus model (P_Ceres), with the root zone that it shares with the soil
        rootsoilvol = inputs.rootsoilvol if inputs.rootsoilvol is not None else RootSoilVol()
        s.pceres = PCeres(rootsoilvol, inputs.species, inputs.plantp_outputs)
        # SG_OPHARV: the phases and stresses that OPSTRESS sums, and the part of the crop in
        # OVERVIEW.OUT (OPVIEW), which the driver asks for with `report`.
        self.plantstres = new_plant_stres()
        self.opstress = OpStress(phases=False)
        self.opview: OpView | None = None
        self.evaluation: Evaluation | None = None  # Simulated and measured, at the end

        s.stgdoy[14] = s.yrsim
        s.mdate = -99
        phenol_seasinit(s)
        rootgr_seasinit(s)
        self.opstress.seasinit(self.plantstres)

        self._p_masses = None
        if not defer_seasinit:
            self.seasinit()

    def seasinit(self) -> None:
        """SG_GROSUB calls P_Ceres after the weather and soil seasonal initialization."""
        s = self.state
        inputs = self._inputs
        if inputs.iswdis == "Y":
            # SG_CERES calls PEST first in its SEASINIT, after the soil modules have started
            # their season: IPPROG reads the FileT, and warns of a file without pests, there.
            self.pest = CeresPest(
                inputs.path_t,
                inputs.treatment_number,
                s,
                experiment_dir=inputs.experiment_dir,
                multi=inputs.multi,
                rnmode=inputs.rnmode,
                yrdif=inputs.yrdif,
            )
        grosub_seasinit(s)
        if self._p_masses is not None:
            pp = s.pceres.pp
            pp.root_kg, pp.shel_kg, pp.seed_kg = self._p_masses

    def carry_over(self, old: "Sgcer", season: bool = False) -> None:
        """Carry the values left in SAVE storage across runs and seasonal repetitions."""
        s, prev = self.state, old.state
        # SG_GROSUB counts consecutive saturated days. MZ_OPGROW keeps the
        # days since the last output, even if a season ended before that output.
        s.tss[:] = prev.tss
        s.count_opgrow = prev.count_opgrow
        # No initialization of SG_CERES, SG_PHENOL or SG_GROSUB sets the stage, the thermal
        # time since germination or the grain N of the last maturity; SG_PHASEI sets the
        # first two when a crop matures (stage 7, zero), so they differ only after a crop
        # that was harvested before maturity. Until the next sowing, SG_OPHARV counts the
        # days in the stress phase of that stage; SG_ROOTGR deepens the roots of the sowing
        # day at the rate of a crop past 275 degree days; and a crop that does not mature
        # reports the grain N of the last one that did (GNAM).
        s.istage = prev.istage
        s.cumdtt = prev.cumdtt
        s.gnup = prev.gnup
        # The root depth and the thermal time of the last day stay until the next sowing
        # sets them: a crop that is never planted prints them on its last day.
        s.rtdep = prev.rtdep
        s.dtt = prev.dtt
        if season:
            # SG_CERES reads the population in RUNINIT only, and no RUNINIT precedes a season
            # after the first: the plants that pests destroyed (SG_GROSUB) or that a seed
            # sown too deep never gave (SG_PHENOL) are missing in the seasons that follow.
            s.pltpop = prev.pltpop
        # SG_CERES keeps RTWTO, PODWT and SDWT between runs. P_Ceres reads
        # these on SEASINIT before the new crop replaces them at emergence.
        self._p_masses = (
            f(prev.rtwto * 10.0),
            f(f(prev.podwt - prev.sdwt) * 10.0),
            f(prev.sdwt * 10.0),
        )
        pp = s.pceres.pp
        pp.root_kg, pp.shel_kg, pp.seed_kg = self._p_masses

    def report(self, ideto: str, titlet: str, run: int = 1) -> None:
        """Report the season to ``OVERVIEW.OUT`` and ``EnvSum.OUT`` (``OPVIEW``, ``OPSTRESS``).

        ``ideto`` is the overview switch, ``titlet`` the name of the treatment and ``run`` the
        number of the run. Without this call only the season is summed, for ``Summary.OUT``.
        """
        self.opstress = OpStress(phases=True)
        self.opstress.seasinit(self.plantstres, ideto)
        self.opview = OpView(list(STNAME), self.state.crop, titlet, run)

    def overview_day(self, yrdoy: int, header: list[str]) -> None:
        """Write today's lines of the crop to ``OVERVIEW.OUT`` (``SG_OPHARV`` and ``OPVIEW``).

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
        plantstres.p_grow = plantstres.p_phot = 1.0
        self.opview.output(
            yrdoy, s.yrplt, s.yrsim, plantstres, s.stgdoy, f(s.topwt * 10.0), s.xlai, s.xn,
            s.wtncan, s.istage, header,
        )  # fmt: skip

    def before_planting(self, env: Environment) -> None:
        """Count a day before planting in the stress phase of the stage left by the last crop.

        SG_CERES calls SG_OPHARV every day of the simulation (the ``OUTPUT`` phase). The
        stage is the one the crop before left (see `carry_over`): after a crop harvested in
        stages 1 to 5, ``OPSTRESS`` counts the days until sowing in the phase of that stage.
        """
        s = self.state
        if not 0 < s.istage < 6:
            return
        s.yrdoy = env.yrdoy
        self.opstress.output(
            plant_stres(s, self.plantstres), env.tmax, env.tmin, env.rain, env.dayl, env.srad,
            env.co2, env.et, env.ep, env.eo, env.evap,
        )  # fmt: skip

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
            phenol(s)

        if s.istage < 6:
            grosub(s)
        s.xlai = s.lai
        # SG_CERES calls SG_ROOTGR even before emergence and at maturity.
        rootgr(s)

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
            s.stgdoy[20] = s.yrend

        _daily_state(s)
        if s.yrdoy >= s.yrplt:
            s.pceres.output(s, frop)  # P_Ceres, at the end of SG_GROSUB's OUTPUT

        prints = s.das % frop == 0 or s.yrdoy == s.yrplt or s.yrdoy == s.mdate
        growth = opgrow(s, prints)
        nitrogen = opnit(s, prints)

        # SG_OPHARV: the maximum leaf area index and the environment and stresses of each
        # phase (OPSTRESS)
        s.maxlai = max(s.maxlai, s.xlai)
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
    ) -> Summary:
        """Return the end-of-season results (the ``SEASEND`` phase).

        ``hdate`` is the last day of the season, ``totir`` the irrigation applied during it
        (mm), ``cep`` the transpiration (mm) and ``cumnit`` the fertilizer N applied (kg/ha).
        ``observed`` holds the rows of the FileA, ``trtnum`` the treatment and ``iplti`` the
        planting option: the simulated and measured values are left in `evaluation`.
        """
        s = self.state
        s.pceres.seasend(s)
        s.topwt = s.biomas
        s.yremrg = s.stgdoy[9]

        # SG_OPHARV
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
            "IDAP": days_after_planting(s.stgdoy[2]),
            "ADAP": days_after_planting(yrnr1),
            "MDAP": days_after_planting(s.mdate),
            "CWAM": f(s.topwt * 10.0),
            "HWAM": f(sdwtam * 10.0),
            "HWAH": f(s.sdwtah * 10.0),
            "BWAH": s.bwah,  # kg/ha as printed by OPSUM after its conversion from g/m².
            "HWUM": s.skerwt,
            "H#AM": s.seedno,
            "H#UM": s.gpp,
            "NFXM": 0.0,
            "NUCM": f(s.wtnup * 10.0),
            "CNAM": f(s.wtncan * 10.0),
            "GNAM": f(f(s.gnup / 10.0) * 10.0),
            "PWAM": f(s.podwt * 10.0),
            "LAIX": s.maxlai,
            "HIAM": s.hi,
            "CRST": s.cropstatus,
        }
        # The comparison with the measurements: OPVIEW sets it in OVERVIEW.OUT and OPSUM in
        # Evaluate.OUT.
        # BWAM is a single-precision sum: the by-product of a run can fall on a half kg/ha.
        bwam = f(s.stover + stovsenes)
        self.evaluation = evaluate(s, observed, trtnum, iplti, pbioms, bwam)
        values.update(
            self.opstress.seasend(
                s.yield_, pbioms, totir, cep, cumnit, values["NUCM"], s.iswnit, s.iswwat,
                s.crop, errcode,
            )
        )  # fmt: skip

        hres_ceres(s, getattr(self, "rnmode", "C"))
        # The senesced matter is set to zero for the next season.
        s.senesce_reswt = [0.0] * (NL + 1)
        s.senesce_reslig = [0.0] * (NL + 1)
        s.senesce_rese = [0.0] * (NL + 1)
        s.senesce_resp = [0.0] * (NL + 1)
        return Summary(values)


def _daily_state(s: State) -> None:
    """Translate organ masses and N to the area basis of MZ_OPGROW and MZ_OPNIT."""
    s.dm = f(s.biomas * 10.0)
    s.stovwt = f(s.lfwt + s.stmwt)
    s.ptf = f(f(s.stovwt + s.earwt) * s.pltpop)
    s.vstage = s.xn
    s.rstage = s.istage if s.leafno > 0 else 0
    s.wtlf = f(s.lfwt * s.pltpop)
    s.stmwto = f(s.stmwt * s.pltpop)
    s.rtwto = f(s.rtwt * s.pltpop)
    s.podwt = f(s.panwt * s.pltpop)
    s.sdwt = f(s.podwt * f(0.8))
    s.gpsm = f(s.gpp * s.pltpop)
    s.seedno = s.gpsm
    s.podno = f(s.seedno / s.gpp) if s.gpp > 0.0 else 0.0
    s.sla = f(f(s.lai * 10000.0) / s.wtlf) if s.wtlf > 0.0 else 0.0
    s.topwt = s.biomas
    s.xlai = s.xhlai = s.lai
    s.shelpc = 0.0
    s.sdsize = f(f(s.sdwt / s.seedno) * 1000.0) if s.seedno > 0.0 else 0.0
    s.hi = f(s.sdwt / s.topwt) if s.topwt > 0.0 and s.sdwt >= 0.0 else 0.0
    s.hip = f(s.podwt / s.topwt) if s.topwt > 0.0 and s.podwt >= 0.0 else 0.0
    s.wtncan = f(f(s.stovn + s.grainn) * s.pltpop)
    if s.stovwt > 0.0:
        s.wtnlf = f(f(s.stovn * f(s.lfwt / s.stovwt)) * s.pltpop)
        s.wtnst = f(f(s.stovn * f(s.stmwt / s.stovwt)) * s.pltpop)
    else:
        s.wtnlf = s.wtnst = 0.0
    s.wtnsd = f(s.grainn * s.pltpop)
    s.wtnveg = f(s.wtnlf + s.wtnst)
    s.pcngrn = f(f(s.wtnsd / s.sdwt) * 100.0) if s.sdwt > 0.0 else 0.0
    if f(s.wtlf + s.stmwt) > 0.0:
        s.pcnveg = f(f(s.wtnveg / f(s.wtlf + s.stmwto)) * 100.0)
    else:
        s.pcnveg = 0.0
    s.wtnup = f(s.wtnup + f(s.trnu * s.pltpop))
    s.pcnl = f(f(s.wtnlf / s.wtlf) * 100.0) if s.lfwt > 0.0 and s.pltpop > 0.0 else 0.0
    s.pcnst = f(f(s.wtnst / s.stmwto) * 100.0) if s.stmwt > 0.0 and s.pltpop > 0.0 else 0.0
    s.pcnrt = f(f(s.rootn / s.rtwt) * 100.0) if s.rtwt > 0.0 else 0.0
