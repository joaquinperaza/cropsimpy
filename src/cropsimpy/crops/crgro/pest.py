"""Cumulative leaf and stem damage from the soybean FileT observations.

Fortran sources: `Plant/Generic-Pest/PEST.for`, `IPPARM.for`, `IPPROG.for`, `LINDM.for`,
`PESTCP.for`, `VEGDM.for` and `OPPEST.for`. These are the type 2 coupling points of
`SBGRO048.PST`. The soybean experiments use CEW6 (corn earworm) and PCLA (defoliation).
"""

from dataclasses import dataclass, field
from importlib import resources
from os import PathLike
from pathlib import Path

from cropsimpy.core.dates import timdif, to_yrdoy, yr_doy
from cropsimpy.core.fortran import nint, single
from cropsimpy.io.observed import read_observed

from .state import NCOHORTS, State


def _ipparm(path_p: str | PathLike[str] | None) -> dict[str, list[tuple[int, str, float]]]:
    """Read the damage type, coupling points and factors in IPPARM formats 50 and 60."""
    source = (
        Path(path_p)
        if path_p is not None
        else resources.files("cropsimpy") / "data" / "SBGRO048.PST"
    )
    pests: dict[str, list[tuple[int, str, float]]] = {}
    for line in source.read_text(encoding="latin-1").splitlines():
        if not line.strip() or line[0] in "!*@?$":
            continue
        if line[:2].strip():
            pid = line[3:8].strip()
            pctid = int(line[30])
            pests[pid] = []
        pcpid = line[32:37].strip()
        factor = line[38:48]
        pdcf1 = single(float(factor) if "." in factor else float(factor) / 1.0e5)
        pests[pid].append((pctid, pcpid, pdcf1))
    return pests


@dataclass
class _Progress:
    """One pest progress curve, with the row pointer and daily level saved by LINDM."""

    points: list[tuple[int, str, float]]
    idap: list[int] = field(default_factory=lambda: [0])
    ypl: list[float] = field(default_factory=lambda: [0.0])
    rep: int = 1
    row: int = 1
    pl: float = 0.0

    def observe(self, dapp: int, cdata: float) -> None:
        """Accumulate repeated observations on one day as a running mean (IPPROG)."""
        if dapp <= 0 or cdata < 0.0:
            return
        if dapp == self.idap[-1]:
            self.rep += 1
            total = single(single(self.ypl[-1] * (self.rep - 1)) + cdata)
            self.ypl[-1] = single(total / self.rep)
        else:
            self.idap.append(dapp)
            self.ypl.append(cdata)
            self.rep = 1

    def lindm(self, dap: int) -> float:
        """Advance the interpolation one day, returning zero outside the observation period."""
        if dap <= 1:
            self.pl = 0.0
            self.row = 1
        if self.row < len(self.idap) and dap > self.idap[self.row]:
            self.row += 1

        if len(self.idap) == 1 or dap < self.idap[1] or self.row >= len(self.idap):
            self.pl = 0.0
        elif dap == self.idap[1]:
            self.pl = self.ypl[self.row]
            self.row += 1
        elif self.row > 1:
            # LINDM adds a REAL increment each day. At an observation this can differ
            # from the tabulated value by several ulps, enough to affect final leaf mass.
            rise = single(self.ypl[self.row] - self.ypl[self.row - 1])
            runn = self.idap[self.row] - self.idap[self.row - 1]
            self.pl = single(self.pl + single(rise / runn))
        return self.pl


def _ipprog(
    path_t: str | PathLike[str],
    treatment_number: int,
    yrplt: int,
    path_p: str | PathLike[str] | None,
) -> list[_Progress]:
    """Select the pest columns and their nonmissing observations for one treatment."""
    pests = _ipparm(path_p)
    curves: dict[str, _Progress] = {}
    for row in read_observed(path_t):
        if row.get("TRNO") != treatment_number or not row.get("DATE"):
            continue
        dapp = timdif(yrplt, to_yrdoy(row["DATE"]))
        for pid, value in row.items():
            if pid not in pests:
                continue
            if pid not in curves:
                for pctid, pcpid, _ in pests[pid]:
                    if pctid != 2 or pcpid not in ("LAD", "LMD", "SMD"):
                        raise NotImplementedError(f"soybean pest {pid} (type {pctid}, {pcpid})")
                curves[pid] = _Progress(pests[pid])
            if value is not None:
                curves[pid].observe(dapp, single(value))
    return list(curves.values())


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
        self.curves = _ipprog(path_t, treatment_number, yrplt, path_p)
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
