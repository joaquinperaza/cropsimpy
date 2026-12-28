"""The CERES wheat and barley model (DSSAT-CSM module ``CSCER``).

`Cscer` is what the simulation driver talks to. It follows the phase protocol of
DSSAT-CSM: it is initialized once, and then every day it is asked for its rates and, when all
modules have computed theirs, to integrate them.

Fortran source: ``Plant/CERES-Wheat_Barley/CSCER.for`` and ``CSCERES_Interface.for``, and the
daily and end-of-season values written by ``CER_Output.for`` (the other files of
``CER_Output`` are in `cropsimpy.crops.cscer.output`).
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from cropsimpy.core.dates import yr_doy
from cropsimpy.core.fortran import one_based, single
from cropsimpy.crops.cscer import output
from cropsimpy.crops.cscer.growth import growth
from cropsimpy.crops.cscer.init import Inputs, init
from cropsimpy.crops.cscer.integrate import integrate
from cropsimpy.crops.cscer.state import NOT_REACHED, State
from cropsimpy.crops.summary import Summary


@dataclass
class Environment:
    """What the other modules tell the crop on a given day.

    Per-layer values are lists with one item per soil layer, top layer first.
    """

    yeardoy: int
    srad: float  # Solar radiation, MJ m-2 d-1
    tmax: float  # deg C
    tmin: float  # deg C
    rain: float  # mm
    co2: float  # vpm
    daylt: float  # Day length including civil twilight, h
    snow: float = 0.0  # Snow on the ground, mm
    sw: Sequence[float] = ()  # Soil water, cm3/cm3
    st: Sequence[float] = ()  # Soil temperature, deg C
    no3: Sequence[float] = ()  # Nitrate, mg N per kg soil
    nh4: Sequence[float] = ()  # Ammonium, mg N per kg soil
    eo: float = 0.0  # Potential evapotranspiration, mm/d
    eop: float = 0.0  # Potential plant transpiration, mm/d
    ep: float = 0.0  # Plant transpiration, mm/d
    et: float = 0.0  # Evapotranspiration, mm/d
    trwup: float = 0.0  # Potential root water uptake, cm/d
    yrplt: int = -99  # Planting date decided by the management module


@dataclass
class SoilLayers:
    """Properties of the soil layers that the crop needs. One item per layer, top first."""

    dlayr: Sequence[float]  # Thickness, cm
    ll: Sequence[float]  # Lower limit, cm3/cm3
    dul: Sequence[float]  # Drained upper limit, cm3/cm3
    sat: Sequence[float]  # Saturation, cm3/cm3
    bd: Sequence[float]  # Bulk density, g/cm3
    shf: Sequence[float]  # Root growth (soil hospitality) factor, 0-1
    depmax: float | None = None  # Depth of the bottom of the profile, DS(NLAYR), cm


class Cscer:
    """CERES wheat and barley."""

    def __init__(
        self,
        inputs: Inputs,
        soil: SoilLayers,
        memory: output.CerOutputMemory | None = None,
    ) -> None:
        self.state = s = State()
        init(s, inputs)
        s.nlayr = len(soil.dlayr)
        self.update_soil(soil)
        self.bwah_sent = -9.9  # By-product harvested sent to OPSUM, kg/ha
        # Whether CER_Output works out the productivity of the resources: for OVVEW = Y, E or
        # N, or VBOSE = A. DSSAT-CSM takes other codes too, D among them, and then sends to
        # Summary.OUT the values that the module holds (`output.CerOutputMemory`).
        self.productivity = True
        # The end-of-season files, once CER_Output has written them
        self.harvest_files: output.CerHarvest | None = None
        self.use_memory(memory if memory is not None else output.CerOutputMemory())

    def use_memory(self, memory: output.CerOutputMemory) -> None:
        """Take what ``CER_Output`` keeps from the runs before of a session.

        Call it before the first day: the runs of a session share one
        `output.CerOutputMemory`.
        """
        self.memory = memory

    def update_soil(self, soil: SoilLayers) -> None:
        """Take the properties of the soil layers, which the soil module may change daily."""
        s = self.state
        # Soil profile fields arrive as decimal inputs. The roots consume REALs
        # before any differences or ratios of layer water limits are evaluated.
        s.dlayr = one_based(map(single, soil.dlayr))
        s.ll = one_based(map(single, soil.ll))
        s.dul = one_based(map(single, soil.dul))
        s.sat = one_based(map(single, soil.sat))
        s.bd = one_based(map(single, soil.bd))
        s.shf = one_based(map(single, soil.shf))
        # CSCERES_Interface takes DS(NLAYR) directly. When called without
        # that soil state, accumulate the layers in REAL as SOILDYN does.
        if soil.depmax is None:
            s.depmax = 0.0
            for layer in range(1, s.nlayr + 1):
                s.depmax = single(s.depmax + s.dlayr[layer])
        else:
            s.depmax = single(soil.depmax)

    def rate(self, env: Environment) -> None:
        """Compute today's rates (the ``RATE`` phase)."""
        s = self.state
        s.yeardoy = env.yeardoy
        s.srad = env.srad
        s.tmax = env.tmax
        s.tmin = env.tmin
        s.rain = single(env.rain)
        s.co2 = env.co2
        s.daylt = env.daylt
        s.snow = env.snow
        s.sw = one_based(env.sw)
        s.st = one_based(env.st)
        s.no3left = one_based(env.no3)
        s.nh4left = one_based(env.nh4)
        s.eo = env.eo
        s.eop = env.eop
        s.ep = env.ep
        s.et = env.et
        s.trwup = env.trwup
        s.yearpltcsm = env.yrplt
        growth(s)

    def integrate(self, sw: Sequence[float] | None = None, et: float | None = None) -> None:
        """Update the state with today's rates (the ``INTEGR`` phase).

        With a soil water balance, ``sw`` is the water content of the layers and ``et`` the
        evapotranspiration after the soil and the soil-plant-atmosphere modules have integrated
        today's rates: in DSSAT-CSM they do so before the crop, which then sees their new values.
        """
        s = self.state
        if sw is not None:
            s.sw = one_based(sw)
        if et is not None:
            s.et = et
        integrate(s)

    @property
    def planted(self) -> bool:
        return self.state.yearplt < NOT_REACHED

    @property
    def harvested(self) -> bool:
        """True from the day the crop is harvested, which ends the season."""
        return self.state.stgdoy[11] == self.state.yeardoy

    def daily_output(self) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``PlantGro.OUT``.

        The keys are DSSAT's output codes. Call it after `integrate`.
        """
        s = self.state
        year, doy = yr_doy(s.yeardoy)
        # SLAOUT keeps the value of the last line for a crop with some leaves, but not 1e-6 g
        if s.lfwt > 1.0e-6:
            leaf = single(single(s.lfwt * single(1.0 - s.lshfr)) + s.llrswt)
            s.slaout = single(single(s.pla - s.senla) / leaf)
        if s.sla <= 0.0:
            s.slaout = -99.0
        saidout = single(s.said + s.lshai)
        stem = single(single(single(s.stwad + s.strswad) + s.lshwad) + s.lshrswad)
        row = {
            "YEAR": year,
            "DOY": doy,
            "DAS": s.das,
            "DAP": s.dap,
            "TMEAN": s.tmean,
            "TKILL": s.tkill,
            "GSTD": s.zstage,
            "L#SD": s.lnumsd,
            "PARID": s.pari,
            "PARUD": s.parued,
            "AWAD": min(999.9, s.carboa),
            "LAID": s.lai,
            "SAID": saidout,
            "CAID": single(s.lai + saidout),
            "TWAD": s.twad,
            "SDWAD": s.sdwad,
            "RWAD": s.rwad,
            "CWAD": s.cwad,
            "LWAD": max(0.0, single(s.llwad + s.llrswad)),
            "SWAD": max(0.0, stem),
            "HWAD": s.gwad,
            "HIAD": s.hiad,
            "CHWAD": max(0.0, single(s.chwad + s.chrswad)),
            "EWAD": s.ewad,
            "RSWAD": s.rswad,
            "SNWPD": s.dwad,
            "SNWLD": s.senwal[0],
            "SNWSD": s.senwas,
            "RS%D": single(s.rscd * 100.0),
            "H#AD": s.grnumad,
            "HWUD": s.gwud,
            "T#AD": s.tnumad,
            "SLAD": s.slaout,
            "RDPD": single(s.rtdep / 100.0),
            "PTFD": s.ptf,
            "SWXD": s.h2oa,
            "WAVRD": min(99.9, s.wavr),
            "WUPRD": min(15.0, s.wupr),
            "WFTD": single(1.0 - s.wft),
            "WFPD": single(1.0 - s.wfp),
            "WFGD": single(1.0 - s.wfg),
            "NFTD": single(1.0 - s.nft),
            "NFPD": single(1.0 - s.nfp),
            "NFGD": single(1.0 - s.nfg),
            "NUPRD": min(2.0, s.nupr),
            "TFPD": single(1.0 - s.tfp),
            "TFGD": single(1.0 - s.tfg),
            "VRNFD": single(1.0 - s.vf),
            "DYLFD": single(1.0 - s.df),
        }
        return output.beyond_csopline(row, output.GRO_TEXT)

    def daily_output_n(self) -> dict[str, float]:
        """Return today's values of the variables DSSAT writes to ``PlantN.OUT``.

        The keys are DSSAT's output codes. Call it after `integrate`.
        """
        s = self.state
        year, doy = yr_doy(s.yeardoy)
        row = {
            "YEAR": year,
            "DOY": doy,
            "DAS": s.das,
            "DAP": s.dap,
            "TMEAN": s.tmean,
            "GSTD": s.zstage,
            "NUAC": s.nuad,
            "TNAD": s.tnad,
            "SDNAD": s.sdnad,
            "RNAD": s.rnad,
            "CNAD": s.cnad,
            "LNAD": s.llnad,
            "SNAD": s.snad,
            "HNAD": s.gnad,
            "HIND": s.hind,
            "RSNAD": s.rsnad,
            "SNNPD": s.dnad,
            "SNN0D": s.sennal[0],
            "SNN1D": s.sennas,
            "RN%D": single(s.ranc * 100.0),
            "LN%D": single(s.lanc * 100.0),
            "SN%D": single(s.sanc * 100.0),
            "HN%D": single(s.grainanc * 100.0),
            "SDN%D": single(s.sdnc * 100.0),
            "VN%D": single(s.vanc * 100.0),
            "LN%RD": s.lcnf,
            "SN%RD": s.scnf,
            "RN%RD": s.rcnf,
            "VCN%": single(s.vcnc * 100.0),
            "VMN%": single(s.vmnc * 100.0),
            "NUPRD": min(2.0, s.nupr),
            "NDEMD": s.andem,
        }
        return output.beyond_csopline(row, output.N_TEXT)

    def daily_output_gr2(self) -> dict[str, float]:
        """Return today's values of ``PlantGr2.OUT`` (see `output.daily_gr2`)."""
        return output.daily_gr2(self.state)

    def daily_output_grf(self) -> dict[str, float]:
        """Return today's values of ``PlantGrf.OUT``, the growth factors (`output.daily_grf`)."""
        return output.daily_grf(self.state)

    def prints_today(self, frop: int) -> bool:
        """Whether DSSAT writes the daily files of the crop today (`output.prints_today`).

        ``frop`` is the frequency of the daily outputs (``FROPT``).
        """
        return output.prints_today(self.state, frop)

    def harvest_output(
        self,
        *,
        seasend: bool,
        totir: float,
        run: int,
        rnmode: str,
        rotnum: int,
        switches: Any,
        observed: Sequence[Mapping[str, Any]] | None = None,
        observed_daily: Sequence[Mapping[str, Any]] | None = None,
        first_weather_date: int = -99,
        wants: Callable[[str], bool] = lambda name: True,
    ) -> output.CerHarvest:
        """Compute the end-of-season files of ``CER_Output`` (`output.harvest_outputs`).

        Call it on the day the crop is harvested, after `integrate` and `daily_output`, or at
        the end of a season that the management module ended (``seasend``). ``switches`` are
        the output switches of the run (`cropsimpy.core.outputs.OutputSwitches`), ``observed``
        and ``observed_daily`` the rows of the FileA and the FileT, ``first_weather_date`` gives
        the century of the dates of the FileA (`cropsimpy.core.dates.y4k_doy`) and ``wants``
        tells which files are asked for. The files are kept in ``harvest_files``.
        """
        self.harvest_files = output.harvest_outputs(
            self.state,
            seasend=seasend,
            totir=totir,
            run=run,
            rnmode=rnmode,
            rotnum=rotnum,
            idetg=switches.idetg,
            idetl=switches.idetl,
            ideto=switches.ideto,
            observed=observed,
            observed_daily=observed_daily,
            first_weather_date=first_weather_date,
            memory=self.memory,
            wants=wants,
        )
        return self.harvest_files

    def overview_lines(self) -> list[str]:
        """Return the lines that CSCER writes to ``OVERVIEW.OUT`` after its header.

        They start with the two blank lines before "*SIMULATED CROP AND SOIL STATUS AT MAIN
        DEVELOPMENT STAGES" and end with the line of asterisks after the yield: the stages, the
        main variables simulated and measured, the environment and the stresses of each phase,
        the productivity of the resources and the yield. Before the header (``HEADER`` of
        ``OPHEAD``, with the summary of the inputs of ``OPGEN``) CSCER writes
        ``*SIMULATION OVERVIEW FILE`` in the first run of a session and a line with two blanks
        (`overview_preamble`). Empty until `harvest_output` has run, and for a crop that was
        never sown.

        In a run after the first ``CER_Output`` opens the file only if it exists. Without it
        (no run before wrote to it: a fallow, or runs with ``OVVEW = N``) the unit stays
        closed and these lines go to the file that the compiler gives a unit without one
        (``fort.505`` with gfortran): ``OVERVIEW.OUT`` does not have them, nor is it made
        (`cropsimpy.core.outputs.cscer_overview_written`).
        """
        return list(self.harvest_files.overview) if self.harvest_files else []

    @staticmethod
    def overview_preamble(run: int, exists: bool = True) -> list[str]:
        """Return the lines that CSCER writes to ``OVERVIEW.OUT`` before the header of a run.

        ``exists`` is whether a run before of the session wrote to the file: ``CER_Output``
        writes the title in the first run only, whether the file exists or not.
        """
        return ["*SIMULATION OVERVIEW FILE", "  "] if run == 1 else ["  "]

    def summary(self, totir: float = 0.0, harvested: bool = True) -> Summary:
        """Return the end-of-season results (``CER_Output``, and ``OPSUM`` for ``BWAH``).

        ``totir`` is the irrigation applied during the season, mm. ``harvested`` is false
        when the season ended without the crop harvesting itself (the management module
        ended it, on a date or at a growth stage): ``CER_Output`` then writes its harvest
        outputs at the end of the season, and with harvest at maturity (``HARVS = M``) it
        writes most of the yield and its components as missing.
        """
        s = self.state

        def date(yeardoy: int) -> int:
            return yeardoy if 0 < yeardoy < NOT_REACHED else -99

        def dapcalc(yeardoy: int) -> tuple[int, int]:
            """The days after planting of a date, and the date as CER_Output leaves it.

            A stage that comes on the day of planting is a day of the year (289 and not
            1981289), which DSSAT takes for one of the next year: 365 days.
            """
            if date(yeardoy) < 0:
                return -99, -99
            return output.dapcalc(yeardoy, yr_doy(s.yearplt)[0], yr_doy(s.yearplt)[1])

        vwam = s.vwad
        cwam = s.cwad
        gwam = s.gwad
        gwum = s.gwud
        hnumam = s.grnumad
        hnumgm = single(s.grnumad / s.tnumad) if s.tnumad > 0.0 else -99.0
        hiam = s.hiad
        tnumam = s.tnumad
        laix = s.laix
        rwam = s.rwad
        lnumsm = s.lnumsd
        cnam = s.cnad
        gnam = s.gnad
        # The N variables are missing when N is not simulated.
        if s.iswnit == "N":
            cnam = gnam = -99.0
        # Check that -99 is not multiplied or divided.
        if hnumgm < 0.0:
            hnumgm = -99.0
        if hnumam < 0.0:
            hnumam = -99.0
        if not harvested and s.ihari == "M":
            # The end of a season in which the crop did not reach maturity.
            laix = gwam = gwum = hnumam = hnumgm = hiam = lnumsm = tnumam = -99.0
            cwam = vwam = rwam = cnam = gnam = -99.0

        # Productivity of the resources: dry matter and yield per unit of rain,
        # evapotranspiration, transpiration, irrigation, N applied and N taken up.
        def per(resource: float) -> tuple[float, float]:
            if resource > 1.0e-3:
                return single(cwam / resource), single(gwam / resource)
            return -99.0, -99.0

        if self.productivity:
            nitrogen = s.iswnit != "N"
            self.memory.productivity = (
                *per(s.raincp[0]),
                *per(s.etc[0]),
                *per(s.epc[0]),
                *per(totir),
                *per(s.amtnit if nitrogen else 0.0),
                *per(s.nuad if nitrogen else 0.0),
            )
        dmp_rain, grp_rain, dmp_et, grp_et, dmp_ep, grp_ep = self.memory.productivity[:6]
        dmp_irr, grp_irr, dmp_napp, grp_napp, dmp_nupt, grp_nupt = self.memory.productivity[6:]
        bwah = single(single(vwam * s.hbpc) / 100.0)
        self.bwah_sent = bwah  # What CSCER sends to OPSUM, which keeps it for MgmtEvent.OUT
        return Summary(
            {
                "DMPPM": dmp_rain,
                "DMPEM": dmp_et,
                "DMPTM": dmp_ep,
                "DMPIM": dmp_irr,
                "DPNAM": dmp_napp,
                "DPNUM": dmp_nupt,
                "YPPM": grp_rain,
                "YPEM": grp_et,
                "YPTM": grp_ep,
                "YPIM": grp_irr,
                "YPNAM": grp_napp,
                "YPNUM": grp_nupt,
                "DWAP": s.sdrate,
                "PDAT": date(s.yearplt),
                "EDAT": dapcalc(s.stgdoy[9])[1],
                "ADAT": dapcalc(s.adat)[1],
                "MDAT": dapcalc(s.stgdoy[5])[1],
                "EDAP": dapcalc(s.stgdoy[9])[0],
                "ADAP": dapcalc(s.adat)[0],
                "MDAP": dapcalc(s.stgdoy[5])[0],
                "CWAM": cwam,
                "HWAM": gwam,
                "HWAH": gwam * s.hpc / 100.0,
                # OPSUM prints the by-product harvested times 10, as if it were in g/m2,
                # which CSCER gives in kg/ha.
                "BWAH": (bwah if bwah >= -1.0 else -9.9) * 10.0,
                "PWAM": single(s.gwad + s.chwad),
                "HWUM": gwum,
                "H#AM": hnumam,
                "H#UM": hnumgm,
                "T#AM": tnumam,
                "LAIX": laix,
                "HIAM": hiam,
                "RWAM": rwam,
                "L#SM": lnumsm,
                "NUCM": s.nuad,
                "CNAM": cnam,
                "GNAM": gnam,
                # CSCER sends no N fixation and none of the environment from planting to
                # harvest, which are left to OPSUM (`cropsimpy.crops.summary.Opsum`).
            }
        )
