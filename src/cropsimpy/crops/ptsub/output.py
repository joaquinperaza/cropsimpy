"""Daily and seasonal outputs of SUBSTOR-Potato.

Fortran sources: ``Plant/SUBSTOR-Potato/PT_OPGROW.for`` and ``PT_OPHARV.for``, and the
``SEASEND`` section of ``PT_SUBSTOR.for``.
"""

from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

from cropsimpy.core.dates import timdif, yr_doy
from cropsimpy.core.fortran import NL, nint
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.ceres.residues import hres_ceres
from cropsimpy.crops.mzcer.opharv import Evaluation
from cropsimpy.crops.opstress import OpStress
from cropsimpy.crops.opview import OpView
from cropsimpy.crops.ptsub.opharv import harvest, new_plant_stres, plant_stres
from cropsimpy.crops.ptsub.state import State
from cropsimpy.crops.summary import Summary

if TYPE_CHECKING:
    from cropsimpy.crops.ceres.environment import Environment


class PotatoOutputs:
    """Report growth, nitrogen, stress and harvest for a season of potato."""

    state: State

    def start_outputs(self, growth_report: bool = True) -> None:
        """Start the sums of PT_OPGROW and the phases of PT_OPHARV (SEASINIT)."""
        self.growth_report = growth_report
        self.plantstres = new_plant_stres()
        self.opstress = OpStress(phases=False)
        # PT_OPHARV reads the measurements (IDETO, IDETS and the run mode decide)
        self.compares_measured = True
        self.opstress.seasinit(self.plantstres)
        self.opview: OpView | None = None
        self.evaluation: Evaluation | None = None
        self.cumsensurf = self.cumsensoil = 0.0
        self.cumsensurfn = self.cumsensoiln = 0.0
        # The lines of PlantGro.csv and PlantN.csv, which PT_OPGROW writes every day
        self.keeps_csv = False
        self.csv_rows: tuple[dict[str, float], dict[str, float] | None] | None = None

    def report(self, ideto: str, titlet: str, run: int = 1) -> None:
        """Keep the stage records and phase summaries of OVERVIEW.OUT and EnvSum.OUT."""
        self.opstress = OpStress(phases=True)
        self.opstress.seasinit(self.plantstres, ideto)
        self.opview = OpView(self.state.stname, self.state.crop, titlet, run)

    def overview_day(self, yrdoy: int, header: list[str]) -> None:
        """Pass today's crop status and stresses to OPVIEW.

        PT_OPHARV gives it the nitrogen of the plant already in kg/ha, and OPVIEW multiplies it
        by ten once more: the overview has ten times the nitrogen of the crop.
        """
        if self.opview is None:
            return
        s = self.state
        self.opview.output(
            yrdoy, s.yrplt, s.yrsim, plant_stres(s, self.plantstres), s.stgdoy,
            f(s.biomas * 10.0), s.xlai, 0.0, f(s.wtncan * 10.0), s.istage, header,
        )  # fmt: skip

    def _plant_n(self, wtlf: float) -> dict[str, float]:
        """The nitrogen columns of PT_OPGROW, in kg N/ha or percent."""
        s = self.state
        stm = f(s.stmwt * s.pltpop)
        wtnlf = wtnst = pcnl = pcnst = pcnveg = pcngrn = pcnrt = 0.0
        haulm = f(s.lfwt + s.stmwt)
        if haulm > 0.0:
            wtnlf = f(f(s.stovn * f(s.lfwt / s.stovwt)) * s.pltpop)
            wtnst = f(f(s.stovn * f(s.stmwt / haulm)) * s.pltpop)
        if s.lfwt > 0.0:
            pcnl = f(f(wtnlf / wtlf) * 100.0)
        if s.stmwt > 0.0:
            pcnst = f(f(wtnst / stm) * 100.0)
        if s.rtwt > 0.0:
            pcnrt = f(f(s.rootn / s.rtwt) * 100.0)
        wtnveg = f(wtnlf + wtnst)
        if f(wtlf + s.stmwt) > 0.0:
            pcnveg = f(f(wtnveg / f(wtlf + stm)) * 100.0)
        if s.tubwt > 0.0:
            pcngrn = f(f(s.tubn * 100.0) / s.tubwt)
        return {
            "TUNA": f(s.wtncan * 10.0),
            "UNAD": f(f(s.grainn * s.pltpop) * 10.0),
            "VNAD": f(wtnveg * 10.0),
            "UN%D": pcngrn,
            "VN%D": pcnveg,
            "NUPC": s.wtnup,
            "LNAD": f(wtnlf * 10.0),
            "SNAD": f(wtnst * 10.0),
            "LN%D": pcnl,
            "SN%D": pcnst,
            "RN%D": pcnrt,
            "SNN0C": self.cumsensurfn,
            "SNN1C": self.cumsensoiln,
        }

    def _opgrow(self, frop: int) -> tuple[dict[str, float] | None, dict[str, float] | None]:
        s = self.state
        self.csv_rows = None
        if s.yrdoy < s.yrplt and s.yrplt > 0:
            return None, None
        self.cumsensurf = f(self.cumsensurf + s.senesce_reswt[0])
        self.cumsensurfn = f(self.cumsensurfn + s.senesce_rese[0])
        for layer in range(1, s.nlayr + 1):
            self.cumsensoil = f(self.cumsensoil + s.senesce_reswt[layer])
            self.cumsensoiln = f(self.cumsensoiln + s.senesce_rese[layer])
        prints = s.das % frop == 0 or s.yrdoy in (s.yrplt, s.mdate)
        if not prints and not self.keeps_csv:
            return None, None

        wtlf = f(s.lfwt * s.pltpop)
        gm2kg = f(s.pltpop * 10.0)
        nitrogen = self._plant_n(wtlf)
        dap = max(0, timdif(s.yrplt, s.yrdoy))
        year, doy = yr_doy(s.yrdoy)
        day = {"YEAR": year, "DOY": doy, "DAS": s.das, "DAP": dap if dap <= s.das else 0}
        leaves, stems = f(wtlf * 10.0), f(s.stmwt * gm2kg)
        growth = day | {
            "GSTD": s.istage,
            "LAID": s.xlai,
            "UYAD": f(f(f(f(s.tubwt * 10.0) * s.pltpop) / 1000.0) / f(0.2)),
            "LWAD": leaves,
            "SWAD": stems,
            "UWAD": f(s.tubwt * gm2kg),
            "RWAD": f(s.rtwt * gm2kg),
            # The sum of the two whole numbers; PlantGro.csv has that of the two masses
            "VWAD": nint(leaves) + nint(stems),
            "CWAD": f(s.biomas * 10.0),
            "DWAD": f(s.deadlf * gm2kg),
            "HIAD": f(f(s.tubwt * s.pltpop) / s.biomas) if s.biomas > 0.0 else 0.0,
            "EWAD": 0.0,
            "E#AD": 0.0,
            "WSPD": f(1.0 - s.swfac),
            "WSGD": f(1.0 - s.turfac),
            "EWSD": 0.0,
            "NSTD": f(1.0 - s.nstres),
            "LN%D": nitrogen["LN%D"],
            "SH%D": 0.0,
            "SLAD": f(f(s.xlai * 10000.0) / wtlf) if wtlf > 0.0 else 0.0,
            "CHTD": 0.0,
            "CWID": 0.0,
            "RDPD": f(s.rtdep / 100.0),
            "RLAD": s.trlv,
            **{f"RL{layer}D": s.rlv[layer] for layer in range(1, 6)},
            "SNW0C": self.cumsensurf,
            "SNW1C": self.cumsensoil,
        }
        records = growth, day | nitrogen if s.iswnit == "Y" else None
        if self.keeps_csv:
            self.csv_rows = records
        return records if prints else (None, None)

    def output(
        self, env: "Environment", frop: int = 1
    ) -> tuple[dict[str, float] | None, dict[str, float] | None]:
        """Return the rows of PlantGro.OUT and PlantN.OUT on their reporting days (OUTPUT)."""
        s = self.state
        s.yrdoy, s.das, s.yrend = env.yrdoy, env.das, env.yrend
        if s.yrdoy == s.yrend:
            s.stgdoy[20] = s.yrend
        records = self._opgrow(frop)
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
        """Return the values of Summary.OUT and compute the harvest residues (SEASEND)."""
        s = self.state
        s.yield_ = f(f(s.tubwt * 10.0) * s.pltpop)
        values, self.evaluation = harvest(
            s, hdate, observed, trtnum, iplti, self.compares_measured, first_weather_date
        )
        values.update(
            self.opstress.seasend(
                nint(s.yield_), f(s.biomas * 10.0), totir, cep, cumnit, values["NUCM"],
                s.iswnit, s.iswwat, s.crop, errcode,
            )
        )  # fmt: skip
        # PT_SUBSTOR gives HRes_Ceres the yield in kg/ha as the grain weight, which it takes in
        # g/plant: tubers left in the field leave more residue than they weigh.
        s.podwt = 0.0
        s.grnwt = s.yield_
        hres_ceres(s, getattr(self, "rnmode", "C"))
        s.senesce_reswt = [0.0] * (NL + 1)
        s.senesce_reslig = [0.0] * (NL + 1)
        s.senesce_rese = [0.0] * (NL + 1)
        return Summary(values)
