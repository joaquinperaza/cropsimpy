"""Daily and seasonal CERES-Rice output.

Fortran sources: Plant/CERES-Rice/RICE.for, RI_Opgrow.for and RI_Opharv.for.
"""

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from cropsimpy.core.dates import timdif, yr_doy
from cropsimpy.core.fortran import NL, nint
from cropsimpy.core.fortran import single as r
from cropsimpy.crops.ceres.residues import hres_ceres
from cropsimpy.crops.mzcer.opharv import Evaluation
from cropsimpy.crops.opstress import OpStress
from cropsimpy.crops.opview import OpView
from cropsimpy.crops.ricer.grosub import grosub_output, grosub_seasend
from cropsimpy.crops.ricer.opharv import harvest, new_plant_stres, plant_stres
from cropsimpy.crops.ricer.state import State
from cropsimpy.crops.summary import Summary

if TYPE_CHECKING:
    from cropsimpy.crops.ricer.model import Environment


class RiceOutputs:
    """Report growth, nitrogen, stress and harvest for a CERES-Rice season."""

    state: State

    def start_outputs(self, growth_report: bool = True) -> None:
        """Start the RI_OPGROW accumulators and the RI_OPHARV phases at SEASINIT.

        Without the daily growth output (GROUT = N, or VBOSE = 0) RI_OPGROW returns at once, and
        GPP, the grains per panicle, which it shares with the crop, keeps the 1.0 of RI_GROSUB
        until the panicle has its own: a crop that ends before that reports H#UM = 1.
        """
        self.growth_report = growth_report
        self.plantstres = new_plant_stres()
        self.opstress = OpStress(phases=False)
        # RI_OPHARV reads the measurements (IDETO, IDETS and the run mode decide)
        self.compares_measured = True
        self.opstress.seasinit(self.plantstres)
        self.opview: OpView | None = None
        self.evaluation: Evaluation | None = None
        self.dttc = 0
        self.cumsensurf = self.cumsensoil = 0.0
        self.cumsensurfn = self.cumsensoiln = 0.0
        self.state.canht = self.state.maxlai = 0.0
        if growth_report:
            self.state.gpp = 0.0

    def report(self, ideto: str, titlet: str, run: int = 1) -> None:
        """Enable the stage records and phase summaries of OVERVIEW.OUT and EnvSum.OUT."""
        self.opstress = OpStress(phases=True)
        self.opstress.seasinit(self.plantstres, ideto)
        self.opview = OpView(self.state.stname, self.state.crop, titlet, run)

    def overview_day(self, yrdoy: int, header: list[str]) -> None:
        """Pass today's crop status and stresses to OPVIEW."""
        if self.opview is None:
            return
        s = self.state
        wtncan = r(r(s.stovn + s.grainn) * s.plants)
        self.opview.output(
            yrdoy, s.yrplt, s.yrsim, plant_stres(s, self.plantstres), s.stgdoy,
            s.pbioms, s.lai, float(s.leafno), wtncan, s.istage, header,
        )  # fmt: skip

    def _plant_n(self, day: dict[str, float], wtlf: float) -> dict[str, float]:
        """The nitrogen columns of RI_OPGROW, in kg N/ha or percent."""
        s = self.state
        wtncan = r(r(s.stovn + s.grainn) * s.pltpop)
        veg = r(s.lfwt + s.stmwt)
        wtnlf = wtnst = 0.0
        if veg > 0.0:
            wtnlf = r(r(s.stovn * r(s.lfwt / veg)) * s.pltpop)
            wtnst = r(r(s.stovn * r(s.stmwt / veg)) * s.pltpop)
        wtnsd = r(s.grainn * s.pltpop)
        pcnl = r(r(wtnlf / wtlf) * 100.0) if s.lfwt > 0.0 else 0.0
        stm = r(s.stmwt * s.pltpop)
        pcnst = r(r(wtnst / stm) * 100.0) if s.stmwt > 0.0 else 0.0
        pcnrt = r(r(s.rootn / s.rtwt) * 100.0) if s.rtwt > 0.0 else 0.0
        wtnveg = r(wtnlf + wtnst)
        pcnveg = r(r(wtnveg / r(wtlf + stm)) * 100.0) if r(wtlf + s.stmwt) > 0.0 else 0.0
        # RI_OPGROW uses the mass of the whole panicle (SDWT = PANWT).
        pcngrn = r(r(wtnsd / r(s.panwt * s.pltpop)) * 100.0) if s.panwt > r(0.001) else 0.0
        return day | {
            "CNAD": r(wtncan * 10.0),
            "GNAD": r(wtnsd * 10.0),
            "VNAD": r(wtnveg * 10.0),
            "GN%D": pcngrn,
            "VN%D": pcnveg,
            "NUPC": s.cumnuptake,
            "LNAD": r(wtnlf * 10.0),
            "SNAD": r(wtnst * 10.0),
            "LN%D": pcnl,
            "SN%D": pcnst,
            "SHND": 0.0,
            "RN%D": pcnrt,
            "SNN0C": self.cumsensurfn,
            "SNN1C": self.cumsensoiln,
        }

    def _opgrow(self, frop: int) -> tuple[dict[str, float] | None, dict[str, float] | None]:
        s = self.state
        if s.yrdoy < s.yrplt and s.yrplt > 0:
            return None, None
        self.cumsensurf = r(self.cumsensurf + s.senesce_reswt[0])
        self.cumsensurfn = r(self.cumsensurfn + s.senesce_rese[0])
        for layer in range(1, s.nlayr + 1):
            self.cumsensoil = r(self.cumsensoil + s.senesce_reswt[layer])
            self.cumsensoiln = r(self.cumsensoiln + s.senesce_rese[layer])
        self.dttc += nint(s.dtt)
        if s.das % frop and s.yrdoy not in (s.yrplt, s.mdate):
            return None, None

        wtlf = r(s.lfwt * s.pltpop)
        sla = r(r(s.lai * 10000.0) / wtlf) if wtlf > 0.0 else 0.0
        shelpc = r(r(s.grnwt * 100.0) / s.panwt) if s.panwt > r(0.1) else 0.0
        sdsize = r(r(r(s.panwt * s.pltpop) / s.gpsm) * 1000.0) if s.gpsm > 0.0 else 0.0
        hi = r(s.grnwt / s.biomas) if s.biomas > 0.0 and s.grnwt >= 0.0 else 0.0
        gm2kg = r(s.pltpop * 10.0)
        dap = max(0, timdif(s.yrplt, s.yrdoy))
        year, doy = yr_doy(s.yrdoy)
        day = {"YEAR": year, "DOY": doy, "DAS": s.das, "DAP": dap if dap <= s.das else 0}
        nitrogen = self._plant_n(day, wtlf) if s.iswnit == "Y" else None
        pcnl = s.pcnl
        if nitrogen is not None:
            pcnl = nitrogen["LN%D"]
            if self.growth_report:
                s.pcnl = pcnl
        growth = day | {
            "L#SD": float(s.leafno),
            "GSTD": s.istage if s.leafno > 0 else 0,
            "LAID": s.lai,
            "LWAD": r(wtlf * 10.0),
            "SWAD": r(s.stmwt * gm2kg),
            "GWAD": r(s.grnwt * gm2kg),
            "RWAD": r(s.rtwt * gm2kg),
            "EWAD": r(s.panwt * gm2kg),
            "CWAD": r(s.biomas * gm2kg),
            "G#AD": s.gpsm,
            "GWGD": sdsize,
            "HIAD": hi,
            "T#AD": r(r(s.tilno + 1.0) * s.pltpop),
            "WSPD": r(1.0 - s.swfac),
            "WSGD": r(1.0 - s.turfac),
            "EWSD": 0.0,
            "NSTD": r(1.0 - s.nstres),
            "KSTD": r(1.0 - s.kstres),
            "LN%D": pcnl,
            "SH%D": shelpc,
            "SLAD": sla,
            "CHTD": s.canht,
            "CWID": 0.0,
            "RDPD": r(s.rtdep / 100.0),
            **{f"RL{layer}D": s.rlv[layer] for layer in range(1, 6)},
            "SNW0C": self.cumsensurf,
            "SNW1C": self.cumsensoil,
            "DTTC": self.dttc,
        }
        return growth, nitrogen

    def output(
        self, env: "Environment", frop: int = 1
    ) -> tuple[dict[str, float] | None, dict[str, float] | None]:
        """Return PlantGro.OUT and PlantN.OUT on their reporting days (OUTPUT)."""
        s = self.state
        s.yrdoy, s.das, s.yrend = env.yrdoy, env.das, env.yrend
        grosub_output(s)
        records = self._opgrow(frop)
        s.maxlai = max(s.maxlai, s.lai)
        self.opstress.output(
            plant_stres(s, self.plantstres), env.tmax, env.tmin, env.rain, env.dayl,
            env.srad, env.co2, env.et, env.ep, env.eo, env.evap,
        )  # fmt: skip
        return records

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
        """Return Summary.OUT, retain the FileA comparison and compute harvest residues."""
        s = self.state
        grosub_seasend(s)
        compares = self.compares_measured
        values, self.evaluation = harvest(
            s, hdate, observed, trtnum, iplti, compares, first_weather_date
        )
        # RI_OPHARV gives OPSTRESS the yield that it compares with the measured one: zero, as
        # SEASINIT leaves it, if it reads no measurements.
        yield_ = s.dyield if compares else 0.0
        values.update(
            self.opstress.seasend(
                yield_, s.pbioms, totir, cep, cumnit, values["NUCM"], s.iswnit, s.iswwat,
                s.crop, errcode,
            )
        )  # fmt: skip
        s.stovwt = r(r(s.stover / s.pltpop) / 10.0) if s.pltpop > r(1e-5) else 0.0
        hres_ceres(s, getattr(self, "rnmode", "C"))
        s.senesce_reswt = [0.0] * (NL + 1)
        s.senesce_reslig = [0.0] * (NL + 1)
        s.senesce_rese = [0.0] * (NL + 1)
        s.senesce_resp = [0.0] * (NL + 1)
        return Summary(values)
