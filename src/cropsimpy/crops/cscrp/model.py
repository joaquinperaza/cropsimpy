"""DSSAT-CSM CROPSIM interface and crop outputs, CSCRP_Interface and CRP_Output."""

from cropsimpy.core.dates import cstimdif, yr_doy
from cropsimpy.core.fortran import one_based
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import HeldMessages, collect
from cropsimpy.core.precision import exp
from cropsimpy.crops.cscer.init import Inputs
from cropsimpy.crops.cscer.model import Cscer, Environment, SoilLayers
from cropsimpy.crops.cscer.output import GR2_TEXT, beyond_csopline
from cropsimpy.crops.summary import Summary

from .growth import growth
from .init import init
from .integrate import integrate
from .output import GRO_TEXT, N_TEXT, PRODUCTIVITY, cycle_not_completed
from .physics import canopy_layers
from .saved import carry_over


class Cscrp:
    """CROPSIM wheat and barley, reached by setting SMODEL to CSCRP048."""

    def __init__(
        self,
        inputs: Inputs,
        soil: SoilLayers,
        *,
        ppoe=-99.0,
        plme="",
        plph=-99.0,
        sprl=-99.0,
        photo="C",
        albedo=0.0,
        idetg="Y",
        frop=1,
        hdates=(),
    ):
        # CRP_SeasInit writes its warnings when PLANT starts the season, after those of the
        # weather: they are kept until then (`start_season`).
        self.held = HeldMessages()
        with collect(self.held):
            self.state = s = init(
                inputs,
                ppoe=ppoe,
                plme=plme,
                plph=plph,
                sprl=sprl,
                photo=photo,
                albedo=albedo,
                idetg=idetg,
                hdates=hdates,
            )
        s.nlayr = len(soil.dlayr)
        s.fropadj = frop  # of the first CSCRP run of a session (`saved.carry_over`)
        self.update_soil(soil)
        self.bwah_sent = -9.9
        self.reported = False  # CRP_Output wrote the end of this season (`season_end_written`)

    # Both interfaces read the same layers, including the depth of their bottom.
    update_soil = Cscer.update_soil

    @staticmethod
    def overview_preamble(run: int, exists: bool = True) -> list[str]:
        """Return the lines that CSCRP writes to ``OVERVIEW.OUT`` before the header of a run.

        ``exists`` is whether a run before of the session wrote to the file: ``CRP_Output``
        writes the title in the first run and in the run that makes the file.
        """
        return ["*SIMULATION OVERVIEW FILE", "  "] if run == 1 or not exists else ["  "]

    def start_season(self) -> None:
        """Write the warnings of CRP_SeasInit, at the SEASINIT call of PLANT."""
        self.held.release()

    def overview_lines(self) -> list[str]:
        """The part of OVERVIEW.OUT written by CRP_Output at harvest."""
        return list(self.state.overview)

    def carry_over(self, previous, season):
        """Start with what the module kept from the CSCRP crop before (see `saved`).

        CRP_VarInit resets SNO3PROFILE twice but never SNH4PROFILE: the old ammonium
        concentration is visible in SNXD from planting to the first N uptake calculation.
        It resets PARMJIC but not the partial-day radiation adjustment. CRP_Integrate:943
        adds each day's ET to a module array that it never clears: only the phase table in
        OVERVIEW carries this sum forward. And the potential areas of the leaves after the
        first are those of the crop before until CRP_Growth sets them again.
        A fresh DSSAT process starts with all of them at zero.
        """
        carry_over(previous, self.state, season)

    @property
    def writes_season_end(self) -> bool:
        """Whether CRP_Output is called at the end of a season that the model did not harvest.

        CSCRP calls it then only while its flag ``SEASENDOUT`` is not ``Y`` (CSCRP.for:230).
        CRP_Output sets the flag when it writes the end of a season, on the harvest day or in
        that last call, and only CRP_RunInit clears it: in a seasonal run (mode N), whose
        seasons follow one another without a ``RUNINIT``, it stays set after the first
        season. A later season that ends before its harvest (the weather ran out, the crop
        was never planted) writes nothing: no line in Evaluate.OUT or Plantsum.OUT, no
        overview, and nothing for Summary.OUT, which has only what OPSUM knows of the season.
        """
        return self.state.seasendout != "Y"

    def season_end_written(self) -> None:
        """CRP_Output wrote the end of the season (CRP_Output:3421, ``SEASENDOUT = 'Y'``)."""
        self.state.seasendout = "Y"
        self.reported = True

    def season_ended(self) -> None:
        """Start the last call of a season that ended before the harvest of the model.

        CRP_Output marks first what a cycle that was not completed leaves unknown, the N
        uptake among it, and writes the daily lines of the last day after that: again when
        it is one of its days, now with the N uptake missing.
        """
        cycle_not_completed(self.state)

    def rate(self, env: Environment) -> None:
        """Supply the current CSM fields, preserving yesterday's YEARDOY until CRP_Growth."""
        s = self.state
        s.year, s.doy = yr_doy(env.yeardoy)
        for name in (
            "srad",
            "tmax",
            "tmin",
            "rain",
            "co2",
            "daylt",
            "snow",
            "eo",
            "eop",
            "ep",
            "et",
            "trwup",
        ):
            setattr(s, name, f(getattr(env, name)))
        s.sw = one_based(map(f, env.sw))
        s.st = one_based(map(f, env.st))
        s.no3left = one_based(map(f, env.no3))
        s.nh4left = one_based(map(f, env.nh4))
        s.yearpltcsm = env.yrplt
        growth(s)
        s.uno3alg, s.unh4alg = s.uno3, s.unh4
        s.senlgalg = s.senlalg

    def integrate(self, sw=None, et=None) -> None:
        """Integrate after the soil and atmosphere have advanced their balances."""
        s = self.state
        if sw is not None:
            s.sw = one_based(map(f, sw))
        if et is not None:
            s.et = f(et)
        integrate(s)
        if s.lnumsg > 0:
            canopy_layers(s)
        s.das = max(0, cstimdif(s.yearsim, s.yeardoy))
        # CRP_Output:3429-3446 maintains yesterday's values even on non-printing days.
        s.cnadprev, s.cwadprev, s.daylprev = s.cnad, s.cwad, s.daylt
        s.emrgfrprev, s.gestageprev = s.emrgfr, s.gestage
        s.laiprev, s.lnumprev, s.pariprev = s.lai, s.lnum, s.pari
        s.plyeardoyprev = s.plyeardoy
        s.sradprev, s.swfrprev, s.tnumprev = s.srad, s.swfr, s.tnum

    @property
    def planted(self):
        return self.state.plyeardoy < 9999999

    @property
    def harvested(self):
        s = self.state
        return s.stgyeardoy[11] == s.yeardoy

    def prints_today(self, frop):
        """Whether today is a day of the daily outputs, by the frequency that CSCRP keeps.

        ``CRP_RunInit`` takes the frequency (``FROPADJ``) in the first run of a session with
        CSCRP and keeps it for the others: ``frop``, that of the run, is not used.
        """
        s = self.state
        return (s.das % s.fropadj == 0 and self.planted) or s.yeardoy in (
            s.plyeardoy,
            s.stgyeardoy[1],
            s.stgyeardoy[s.hstg],
            s.stgyeardoy[11],
        )

    def daily_output(self):
        """PlantGro.OUT, including the reserves in leaves, stems and chaff."""
        s = self.state
        slaout = -99.0
        if s.lfwt > f(1e-6) and s.sla > 0.0:
            slaout = f(f(f(s.pla - s.senla) - s.laphc) / f(f(s.lfwt * f(1.0 - s.lshfr)) + s.llrswt))
        row = {
            "YEAR": s.year,
            "DOY": s.doy,
            "DAS": s.das,
            "DAP": s.dap,
            "TMEAN": s.tmean,
            "TKILL": s.tkill,
            "GSTD": s.gstage,
            "L#SD": s.lnum,
            "PARID": f(1.0 - f(exp(f(-s.kcan * s.lai)))),
            "PARUD": s.pariue,
            "AWAD": min(f(999.9), f(f(s.carbobeg * s.pltpop) * 10.0)),
            "LAID": s.lai,
            "SAID": s.said,
            "CAID": s.caid,
            "TWAD": s.twad,
            "SDWAD": s.sdwad,
            "RWAD": s.rwad,
            "CWAD": s.cwad,
            "LWAD": f(s.llwad + s.llrswad),
            "SWAD": f(f(f(s.stwad + s.strswad) + s.lshwad) + s.lshrswad),
            "GWAD": s.hwad,
            "HIAD": s.hiad,
            "CHWAD": f(s.chwad + s.chrswad),
            "EWAD": s.ewad,
            "RSWAD": s.rswad,
            "SNWPD": s.sentopretaineda,
            "SNWLD": s.sentoplittera,
            "SNWSD": s.senroota,
            "RS%D": f(s.rscd * 100),
            "H#AD": s.hnumad,
            "HWUD": s.hwud,
            "T#AD": s.tnumad,
            "SLAD": slaout,
            "RDPD": f(s.rtdep / 100),
            "PTFD": s.ptf,
            "SWXD": s.h2oa,
            "WAVRD": min(f(99.9), s.wavr),
            "WUPRD": min(15.0, s.wupr),
            "WFTD": f(1 - s.wft),
            "WFPD": f(1 - s.wfp),
            "WFGD": f(1 - s.wfg),
            "NFTD": f(1 - s.nft),
            "NFPD": f(1 - s.nfp),
            "NFGD": f(1 - s.nfg),
            "NUPRD": min(2.0, s.nupratio),
            "TFPD": f(1 - s.tfp),
            "TFGD": f(1 - s.tfg),
            "VRNFD": f(1 - s.vf),
            "DYLFD": f(1 - s.dfout),
        }
        return beyond_csopline(row, GRO_TEXT)

    def daily_output_n(self):
        """PlantN.OUT."""
        s = self.state
        row = {
            "YEAR": s.year,
            "DOY": s.doy,
            "DAS": s.das,
            "DAP": s.dap,
            "TMEAN": s.tmean,
            "GSTD": s.gstage,
            "NUAC": s.nupac,
            "TNAD": s.tnad,
            "SDNAD": s.sdnad,
            "RNAD": s.rnad,
            "CNAD": s.cnad,
            "LNAD": s.llnad,
            "SNAD": s.snad,
            "HNAD": s.hnad,
            "HIND": s.hind,
            "RSNAD": s.rsnad,
            "SNNPD": s.deadnad,
            "SNN0D": s.sennal[0],
            "SNN1D": s.sennas,
            "RN%D": f(s.ranc * 100),
            "LN%D": f(s.lanc * 100),
            "SN%D": f(s.sancout * 100),
            "HN%D": min(f(9.9), f(s.hnc * 100)),
            "SDN%D": f(s.sdnc * 100),
            "VN%D": min(f(9.9), f(s.vanc * 100)),
            "LN%RD": s.lncr,
            "SN%RD": s.sncr,
            "RN%RD": s.rncr,
            "VCN%": f(s.vcnc * 100),
            "VMN%": f(s.vmnc * 100),
            "NUPRD": min(2.0, s.nupratio),
            "NDEMD": s.andem,
        }
        return beyond_csopline(row, N_TEXT)

    def daily_output_gr2(self):
        """PlantGr2.OUT."""
        s = self.state
        row = {
            "YEAR": s.year,
            "DOY": s.doy,
            "DAS": s.das,
            "DAP": s.dap,
            "TMEAN": s.tmean,
            "GSTD": s.gstage,
            "RSTD": s.rstage,
            "LAIPD": f(f(s.pla * s.pltpop) * f(0.0001)),
            "LAISD": f(f(s.senla * s.pltpop) * f(0.0001)),
            "LAID": s.lai,
            "CHTD": s.canht,
            "SDWAD": s.sdwad,
            "SNWLD": s.sentoplittera,
            "SNWSD": s.senroota,
            "H#AD": s.hnumad,
            "HWUD": s.hwud,
            "SHRTD": s.shrtd,
            "PTFD": s.ptf,
            "RDPD": f(s.rtdep / 100),
            **{f"RL{i}D": s.rlv[i] for i in range(1, 11)},
        }
        return beyond_csopline(row, GR2_TEXT)

    def daily_output_grf(self):
        """PlantGrf.OUT."""
        s = self.state
        return {
            "YEAR": s.year,
            "DOY": s.doy,
            "DAS": s.das,
            "DAP": s.dap,
            "TMEAN": s.tmean,
            "TCDIF": f(s.tcan - s.tmean) if s.yeardoy > s.plyeardoy else -99.0,
            "GSTD": s.gstage,
            "DU": s.du,
            "VRNFD": f(1 - s.vf),
            "DYLFD": f(1 - s.dfout),
            "TFPD": f(1 - s.tfp),
            "WFPD": f(1 - s.wfp),
            "NFPD": f(1 - s.nfp),
            "CO2FD": f(1 - s.co2fp),
            "RSFPD": f(1 - s.rsfp),
            "TFGD": f(1 - s.tfg),
            "WFGD": f(1 - s.wfg),
            "NFGD": f(1 - s.nfg),
            "WFTD": f(1 - s.wft),
            "NFTD": f(1 - s.nft),
            "WAVRD": min(f(99.9), s.wavr),
            "WUPRD": min(15.0, s.wupr),
            "SWXD": s.h2oa,
            "EOPD": s.eop,
            "SNXD": f(s.sno3profile + s.snh4profile),
            "LN%RD": s.lncr,
            "SN%RD": s.sncr,
            "RN%RD": s.rncr,
        }

    def summary(self, totir=0.0, harvested=True):
        """The 37 SUMVALS entries and dates/products in Summary.OUT."""
        s = self.state
        mdate = s.stgyeardoy[s.mstg]
        self.bwah_sent = f(f(s.vwam * s.hbpcf) / 100.0)
        values = {
            "PDAT": s.plyeardoy,
            "EDAT": s.eyeardoy,
            "ADAT": s.adat,
            "MDAT": mdate if mdate < 9999999 else -99,
            "DWAP": s.sdrate,
            "CWAM": s.cwam,
            "HWAM": s.hwam,
            "HWAH": f(f(s.hwam * s.hpcf) / 100),
            # (OPSUM takes less than -1, a share of the -99 of a crop without yield, as missing)
            "BWAH": f((self.bwah_sent if self.bwah_sent >= -1.0 else f(-9.9)) * 10.0),
            "HWUM": s.hwum,
            "H#AM": s.hnumam,
            "H#UM": s.hnumgm,
            "NUCM": s.nupac,  # (without a nitrogen balance: see `output.maturity_values`)
            "CNAM": s.cnam,
            "GNAM": s.gnam,
            "PWAM": f(s.hwam + f(f(s.chwt * s.pltpop) * 10)),
            "LAIX": s.laix,
            "HIAM": s.hiam,
            # OPSUM takes the environment (NDCH, TMINA...) from ESData, not from the values of
            # the same names that CSCRP sends to SUMVALS. CSCRP does not call OPSTRESS, which
            # fills ESData, and sends no N fixation: both are left to OPSUM
            # (`cropsimpy.crops.summary.Opsum`).
            "T#AM": -99.0,
            "RWAM": -99.0,
            "L#SM": -99.0,
        }
        for code in ("ED", "AD", "MD"):
            day = values[code + "AT"]
            values[code + "AP"] = cstimdif(s.plyeardoy, day) if day > 0 else -99
        # The resource productivity as CRP_Output last worked it out
        # (`cropsimpy.crops.cscrp.output.resource_productivity`): that of the crop before
        # when this one neither matured nor was harvested by the model.
        for crop, grain, name in PRODUCTIVITY:
            values[crop] = getattr(s, "dmp_" + name)
            values[grain] = getattr(s, "grp_" + name)
        return Summary(values)
