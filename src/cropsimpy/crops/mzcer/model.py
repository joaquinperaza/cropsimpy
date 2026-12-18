"""The CERES-Maize model (DSSAT-CSM model ``MZCER``).

`Mzcer` is what the simulation driver talks to. It follows the phase protocol of DSSAT-CSM:
it is initialized once, and then every day it is asked to integrate and for its outputs.
The equations in this package use ``f`` (Fortran REAL) at each arithmetic operation.
Root length and leaf expansion truncate a REAL product, so rounding only the reported
values would change resource uptake and growth on subsequent days.

CERES-Maize has no rates of its own: it computes the day's growth in the ``INTEGR`` phase,
when the soil and the soil-plant-atmosphere modules have already integrated theirs.

Fortran source: ``Plant/CERES-Maize/MZ_CERES.for``, the daily and end-of-season values written
by ``MZ_OPGROW.for``, ``MZ_OPNIT.for`` and ``MZ_OPHARV.for``, and
``Plant/CERES-SharedFiles/HResCeres.for`` (``HRes_Ceres``).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import NL, one_based
from cropsimpy.core.fortran import single as f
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


@dataclass
class Environment:
    """What the other modules tell the crop on a given day.

    Per-layer values are lists with one item per soil layer, top layer first.
    """

    yrdoy: int
    das: int  # Days from the day before the start of the simulation
    srad: float  # Solar radiation, MJ m-2 d-1
    tmax: float  # deg C
    tmin: float  # deg C
    rain: float  # mm
    co2: float  # vpm
    dayl: float  # Day length, h
    twilen: float  # Day length including civil twilight, h
    snow: float = 0.0  # Snow on the ground, mm
    sw: Sequence[float] = ()  # Soil water, cm3/cm3
    no3: Sequence[float] = ()  # Nitrate, mg N per kg soil
    nh4: Sequence[float] = ()  # Ammonium, mg N per kg soil
    eo: float = 0.0  # Potential evapotranspiration, mm/d
    eop: float = 0.0  # Potential plant transpiration, mm/d
    ep: float = 0.0  # Plant transpiration, mm/d
    et: float = 0.0  # Evapotranspiration, mm/d
    evap: float = 0.0  # Evaporation from the soil and the mulch, mm/d
    trwup: float = 0.0  # Potential root water uptake, cm/d
    ozon7: float = -99.0  # Mean ozone concentration from 9:00 to 16:00, ppb
    yrend: int = -99  # Date on which the season ends, once the management module knows it
    spi_avail: Sequence[float] = ()  # Soil P available for uptake, kg/ha
    ski_avail: Sequence[float] = ()  # Soil K available for uptake, kg/ha


@dataclass
class SoilLayers:
    """Properties of the soil layers that the crop needs. One item per layer, top first."""

    dlayr: Sequence[float]  # Thickness, cm
    ds: Sequence[float]  # Depth of the base, cm
    ll: Sequence[float]  # Lower limit, cm3/cm3
    dul: Sequence[float]  # Drained upper limit, cm3/cm3
    sat: Sequence[float]  # Saturation, cm3/cm3
    shf: Sequence[float]  # Root growth (soil hospitality) factor, 0-1
    kg2ppm: Sequence[float]  # Conversion from kg/ha to mg/kg


class Mzcer:
    """CERES-Maize."""

    def __init__(self, inputs: Inputs, soil: SoilLayers) -> None:
        """Read the inputs and start the season (the ``RUNINIT`` and ``SEASINIT`` phases)."""
        self.state = s = State()
        init(s, inputs)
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

        s.stgdoy[14] = s.yrsim
        s.mdate = -99
        phenol_seasinit(s)
        grosub_seasinit(s)
        rootgr_seasinit(s)
        # MZ_OPGROW, MZ_OPNIT
        s.cumsensurf = 0.0
        s.cumsensoil = 0.0
        s.cumsensurfn = 0.0
        s.cumsensoiln = 0.0
        # MZ_OPGROW's count of the days since its last line (COUNT). DSSAT never sets it back
        # to zero when a season starts: what a season leaves reaches the first line of the
        # next, on its planting day, where it divides stresses that are zero then.
        s.count_opgrow = 0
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

    def _take(self, env: Environment) -> None:
        s = self.state
        s.yrdoy = env.yrdoy
        s.das = env.das
        s.srad = f(env.srad)
        s.tmax = f(env.tmax)
        s.tmin = f(env.tmin)
        s.co2 = f(env.co2)
        s.ozon7 = f(env.ozon7)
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
            phenol(s)

        if s.istage > 0 and s.istage <= 6:
            grosub(s)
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
            grosub_output(s)
            s.pceres.output(s, frop)  # P_Ceres, at the end of MZ_GROSUB's OUTPUT

        prints = s.das % frop == 0 or s.yrdoy == s.yrplt or s.yrdoy == s.mdate
        growth = self._opgrow(prints)
        nitrogen = self._opnit(prints)

        # MZ_OPHARV: the maximum leaf area index and the environment and stresses of each
        # phase (OPSTRESS)
        s.maxlai_opharv = max(s.maxlai_opharv, s.xlai)
        self.opstress.output(
            plant_stres(s, self.plantstres), env.tmax, env.tmin, env.rain, env.dayl, env.srad,
            env.co2, env.et, env.ep, env.eo, env.evap,
        )  # fmt: skip
        return growth, nitrogen

    def _opgrow(self, prints: bool = True) -> dict[str, float] | None:
        """Return the variables of ``PlantGro.OUT`` (``MZ_OPGROW``), ``None`` if not ``prints``.

        ``MZ_OPGROW`` means to print the stresses averaged over the days since its last line,
        but it sets their sums back to zero every day: what it prints are the stresses of the
        day divided by the number of days since its last line. With a line every day they
        are the stresses of the day.
        """
        s = self.state
        nlayr = s.nlayr
        year, doy = divmod(s.yrdoy, 1000)
        podwtd = 0.0
        dap = max(0, timdif(s.yrplt, s.yrdoy))
        if dap > s.das:
            dap = 0

        # Cumulative senescence
        s.cumsensurf = f(s.cumsensurf + s.senesce_reswt[0])
        for layer in range(1, nlayr + 1):
            s.cumsensoil = f(s.cumsensoil + s.senesce_reswt[layer])

        s.count_opgrow = s.count_opgrow + 1
        if not prints:
            return None
        count = s.count_opgrow
        s.count_opgrow = 0

        if s.seedno > 0.0:
            sdsize = f(f(s.sdwt / s.seedno) * 1000.0)
        else:
            sdsize = 0.0

        record = {
            "YEAR": year,
            "DOY": doy,
            "DAS": s.das,
            "DAP": dap,
            "L#SD": s.vstage,
            "GSTD": s.rstage,
            "LAID": s.xlai,
            "LWAD": f(s.wtlf * 10.0),
            "SWAD": f(s.stmwto * 10.0),
            "GWAD": f(s.sdwt * 10.0),
            "RWAD": f(f(s.rtwt * 10.0) * s.pltpop),
            "VWAD": f(f(s.wtlf * 10.0) + f(s.stmwto * 10.0)),
            "CWAD": f(s.topwt * 10.0),
            "G#AD": s.seedno,
            "GWGD": sdsize,
            "HIAD": s.hi,
            "PWAD": f(s.podwt * 10.0),
            "P#AD": s.podno,
            # The stresses of the day over the days since the last line (see above)
            "WSPD": f(f(1.0 - s.swfac) / count),
            "WSGD": f(f(1.0 - s.turfac) / count),
            "NSTD": f(f(1.0 - s.nstres) / count),
            "EWSD": f(s.satfac / count),
            "PST1A": f(f(1.0 - s.pstres1) / count),
            "PST2A": f(f(1.0 - s.pstres2) / count),
            "KSTD": f(f(1.0 - s.kstres) / count),
            "LN%D": s.pcnl,
            "SH%D": s.shelpc,
            "HIPD": s.hip,
            "PWDD": f(podwtd * 10.0),
            "PWTD": f(f(podwtd + s.podwt) * 10.0),
            "SLAD": s.sla,
            "CHTD": s.canht,
            "CWID": s.canwh,
            "RDPD": f(s.rtdep / 100.0),
        }
        # Root length density of the first layers: at least 4 and at most 10.
        for layer in range(1, min(10, max(4, nlayr)) + 1):
            record[f"RL{layer}D"] = s.rlv[layer]
        record.update(
            {
                "CDAD": f(s.wtco * 10.0),
                "LDAD": f(s.wtlo * 10.0),
                "SDAD": f(s.wtso * 10.0),
                "SNW0C": s.cumsensurf,
                "SNW1C": s.cumsensoil,
                "DTTD": s.dtt,
            }
        )
        return record

    def _opnit(self, prints: bool = True) -> dict[str, float] | None:
        """Return the variables of ``PlantN.OUT`` (``MZ_OPNIT``), ``None`` if not ``prints``."""
        s = self.state
        year, doy = divmod(s.yrdoy, 1000)

        # Cumulative N senesced
        s.cumsensurfn = f(s.cumsensurfn + s.senesce_rese[0])
        for layer in range(1, s.nlayr + 1):
            s.cumsensoiln = f(s.cumsensoiln + s.senesce_rese[layer])

        if not prints:
            return None
        return {
            "YEAR": year,
            "DOY": doy,
            "DAS": s.das,
            "DAP": max(0, timdif(s.yrplt, s.yrdoy)),
            "CNAD": f(s.wtncan * 10.0),
            "GNAD": f(s.wtnsd * 10.0),
            "VNAD": f(s.wtnveg * 10.0),
            "GN%D": s.pcngrn,
            "VN%D": s.pcnveg,
            "NUPC": f(s.wtnup * 10.0),
            "LNAD": f(s.wtnlf * 10.0),
            "SNAD": f(s.wtnst * 10.0),
            "LN%D": s.pcnl,
            "SN%D": s.pcnst,
            "RN%D": s.pcnrt,
            "SNN0C": s.cumsensurfn,
            "SNN1C": s.cumsensoiln,
        }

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
        grosub_seasend(s)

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
            "CWAM": f(s.topwt * 10.0),
            "HWAM": f(sdwtam * 10.0),
            "HWAH": f(s.sdwtah * 10.0),
            "BWAH": s.bwah,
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
        self.evaluation = evaluate(s, observed, trtnum, iplti, pbioms, bwam)
        values.update(
            self.opstress.seasend(
                s.yield_, pbioms, totir, cep, cumnit, values["NUCM"], s.iswnit, s.iswwat,
                s.crop, errcode,
            )
        )  # fmt: skip

        self._hres_ceres()
        # The senesced matter is set to zero for the next season.
        s.senesce_reswt = [0.0] * (NL + 1)
        s.senesce_reslig = [0.0] * (NL + 1)
        s.senesce_rese = [0.0] * (NL + 1)
        s.senesce_resp = [0.0] * (NL + 1)
        return Summary(values)

    def _hres_ceres(self) -> None:
        """Compute the residues that the crop leaves at harvest (``HRes_Ceres``).

        DSSAT-CSM computes them only in a sequence or farm run (run modes ``Q`` and ``F``), for
        the next crop of the rotation: what is not harvested of the stover, the grain and the
        cob, the roots, and the matter that senesced on the last day. Elsewhere a season leaves
        none to the soil. Index 0 is the surface. ``rnmode`` is set by the driver.
        """
        s = self.state
        nlayr = s.nlayr
        hreswt = [0.0] * (NL + 1)
        hreslig = [0.0] * (NL + 1)
        hrese = [0.0] * (NL + 1)
        hresp = [0.0] * (NL + 1)  # HResE(L,P)
        pp = s.pceres.pp  # The P concentrations of the plant parts (P_Ceres)
        n_elems = 1 if s.iswnit == "Y" else 0  # CONTROL % N_ELEMS
        if n_elems == 1 and s.iswpho in ("Y", "H"):
            n_elems = 2
        if getattr(self, "rnmode", "C") in ("Q", "F"):
            harvfrac = s.harvfrac
            # Stover, grain and cob not harvested, kg/ha
            topres = max(0.0, f(f(f(s.stovwt * s.pltpop) * 10.0) * f(1.0 - harvfrac[2])))
            grnres = max(0.0, f(f(f(s.grnwt * s.pltpop) * 10.0) * f(1.0 - harvfrac[1])))
            cobres = max(0.0, f(f(s.podwt - f(s.grnwt * s.pltpop)) * 10.0))
            cobres = f(cobres * f(1.0 - harvfrac[2]))
            hreswt[0] = f(f(topres + grnres) + cobres)
            hreslig[0] = f(f(f(topres * s.pliglf) + f(grnres * s.pligsd)) + f(cobres * s.pligsh))
            if s.stovwt > f(1.0e-5):
                hrese[0] = f(
                    f(f(s.stovn * topres) / s.stovwt) + f(f(s.wtnsd * 10.0) * f(1.0 - harvfrac[1]))
                )
            else:
                hrese[0] = f(f(s.wtnsd * 10.0) * f(1.0 - harvfrac[1]))
            if n_elems > 1:
                hresp[0] = f(
                    f(f(pp.pconc_shut * topres) + f(pp.pconc_seed * grnres))
                    + f(pp.pconc_shel * cobres)
                )
            # The roots, distributed as their length
            trlv = 0.0
            for layer in range(1, nlayr + 1):
                trlv = f(trlv + f(s.rlv[layer] * s.dlayr[layer]))
            trtres = f(f(s.rtwt * s.pltpop) * 10.0)  # kg/ha
            trtrese = f(f(s.rootn * s.pltpop) * 10.0)  # kg N/ha
            trtresp = f(pp.pconc_root * trtres)  # kg P/ha
            if trlv > f(1.0e-6):
                for layer in range(1, nlayr + 1):
                    hreswt[layer] = f(f(f(trtres * s.rlv[layer]) * s.dlayr[layer]) / trlv)
                    hreslig[layer] = f(hreswt[layer] * s.pligrt)
                    if n_elems >= 1:
                        hrese[layer] = f(f(f(trtrese * s.rlv[layer]) * s.dlayr[layer]) / trlv)
                    if n_elems >= 2:
                        hresp[layer] = f(f(f(trtresp * s.rlv[layer]) * s.dlayr[layer]) / trlv)
            # The matter that senesced on the last day, which the soil has not taken up
            hreswt[0] = f(hreswt[0] + f(s.senesce_reswt[0] * f(1.0 - harvfrac[2])))
            hreslig[0] = f(hreslig[0] + f(s.senesce_reslig[0] * f(1.0 - harvfrac[2])))
            hrese[0] = f(hrese[0] + f(s.senesce_rese[0] * f(1.0 - harvfrac[2])))
            hresp[0] = f(hresp[0] + f(s.senesce_resp[0] * f(1.0 - harvfrac[2])))
            for layer in range(1, nlayr + 1):
                hreswt[layer] = f(hreswt[layer] + s.senesce_reswt[layer])
                hreslig[layer] = f(hreslig[layer] + s.senesce_reslig[layer])
                hrese[layer] = f(hrese[layer] + s.senesce_rese[layer])
                hresp[layer] = f(hresp[layer] + s.senesce_resp[layer])
        s.harvres_reswt = hreswt
        s.harvres_reslig = hreslig
        s.harvres_rese = hrese
        s.harvres_resp = hresp
