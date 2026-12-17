"""Cumulative leaf and stem damage from the soybean FileT observations.

Fortran sources: `Plant/Generic-Pest/PEST.for`, `IPPARM.for`, `IPPROG.for`, `LINDM.for`,
`PESTCP.for`, `VEGDM.for` and `OPPEST.for`. These are the type 2 coupling points of
`SBGRO048.PST`. The soybean experiments use CEW6 (corn earworm) and PCLA (defoliation).
"""

from os import PathLike

from cropsimpy.core.dates import timdif, yr_doy
from cropsimpy.core.fortran import nint, single
from cropsimpy.crops.pest import ipprog

from .state import NCOHORTS, State


class Pest:
    """Observed cumulative damage to the soybean canopy in one growing season.

    The dates in FileT are converted to days after planting. Call `rate` once per
    day from planting, followed by `integrate` on days when the plant is growing.
    """

    def __init__(
        self,
        path_t: str | PathLike[str] | None,
        treatment_number: int,
        yrplt: int,
        *,
        path_p: str | PathLike[str] | None = None,
    ) -> None:
        if path_t is None:
            raise ValueError("soybean pest simulation requires a FileT (.SBT) observation file")
        self.yrplt = yrplt
        self.curves = ipprog(path_t, treatment_number, yrplt, "SBGRO048.PST", path_p)
        for curve in self.curves:
            for pctid, pcpid, _ in curve.points:
                if pctid != 2 or pcpid not in ("LAD", "LMD", "SMD"):
                    raise NotImplementedError(f"soybean pest (type {pctid}, {pcpid})")
        self.pclmt = self.pcstmd = 0.0
        self.clsen = self.clfrz = 0.0
        self.clai = self.clfm = self.cstem = 0.0
        self.laidot = 0.0

    @staticmethod
    def seasinit(s: State) -> None:
        """Initialize damage variables shared with CROPGRO, also when pests are disabled."""
        s.asmdot = s.disla = s.npltd = s.ppltd = 0.0
        s.wlidot = s.wridot = s.wsidot = 0.0
        s.swidot = s.wshidt = s.sdidot = 0.0
        s.sddes = [0.0] * (NCOHORTS + 1)

    def rate(self, s: State) -> None:
        """Compute today's additional loss after senescence and freezing (PESTCP and VEGDM)."""
        if not self.curves:
            return
        dap = max(0, timdif(self.yrplt, s.yrdoy))
        self.pclmt = self.pcstmd = 0.0
        for curve in self.curves:
            pl = curve.lindm(dap)
            for _, pcpid, pdcf1 in curve.points:
                dam = single(pl * pdcf1)
                if pcpid in ("LMD", "LAD"):
                    self.pclmt = single(self.pclmt + dam)
                if pcpid == "SMD":
                    self.pcstmd = single(self.pcstmd + dam)

        # SEEDDM and ROOTDM have no seed, shell or root damage for these coupling points.
        s.swidot = s.wshidt = s.wridot = 0.0
        s.wsidot = s.wlidot = s.disla = self.laidot = 0.0
        if self.pcstmd > 0.0:
            dstem = single(s.csw * single(1.0 - single(self.pcstmd / 100.0)))
            sdam = single(single(s.stmwt - s.ssdot) - dstem)
            s.wsidot = min(max(0.0, sdam), s.stmwt)
        if self.pclmt >= single(0.0001):
            pwtlf = single(s.clw * single(1.0 - single(self.pclmt / 100.0)))
            ldam = single(single(single(s.wtlf - s.sldot) - s.wlfdot) - pwtlf)
            if ldam > 0.0:
                s.wlidot = ldam
                self.laidot = single(single(ldam * s.sla) / 10000.0)

    def integrate(self, s: State) -> None:
        """Update accumulated losses. GROW subtracts the daily rates from plant mass."""
        if not self.curves:
            return
        s.asmdot = 0.0
        if s.sldot > 0.0:
            self.clsen = single(self.clsen + s.sldot)
        if s.wlfdot > 0.0:
            self.clfrz = single(self.clfrz + s.wlfdot)
        self.clfm = single(self.clfm + s.wlidot)
        self.clai = single(self.clai + self.laidot)
        self.cstem = single(self.cstem + s.wsidot)
        s.vstage = max(0.0, s.vstage)

    def output(self, s: State) -> dict[str, float]:
        """Return OPPEST output codes for a reporting day, converting mass to kg/ha."""
        year, doy = yr_doy(s.yrdoy)
        return {
            "YEAR": year,
            "DOY": doy,
            "DAS": s.das,
            "DAP": max(0, timdif(self.yrplt, s.yrdoy)),
            "DLA": nint(s.disla),
            "DLA%": 0.0,
            "DLAI": self.laidot,
            "DLFM": nint(single(s.wlidot * 10.0)),
            "DSTM": nint(single(s.wsidot * 10.0)),
            "DSDM": nint(single(s.swidot * 10.0)),
            "DSD#": 0.0,
            "DSHM": single(s.wshidt * 10.0),
            "DSH#": 0.0,
            "DRTM": single(s.wridot * 10.0),
            "DRLV": 0.0,
            "DRLF": 0.0,
            "DASM": s.asmdot,
            "DPO%": s.ppltd,
            "CLAI": self.clai,
            "CLFM": nint(single(self.clfm * 10.0)),
            "CSTM": nint(single(self.cstem * 10.0)),
            "CSDM": 0.0,
            "CSD#": 0.0,
            "CSHM": 0.0,
            "CSH#": 0.0,
            "CRTM": 0.0,
            "CRLV": 0.0,
            "CRLF": 0.0,
            "CASM": 0.0,
            "CPO%": 0.0,
        }
