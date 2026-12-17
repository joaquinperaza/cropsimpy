"""FileT damage observations, coefficient tables and progress curves shared by crop models.

Fortran sources: Plant/Generic-Pest/IPPARM.for, IPPROG.for and LINDM.for.
"""

from dataclasses import dataclass, field
from importlib import resources
from os import PathLike
from pathlib import Path

from cropsimpy.core.dates import timdif, to_yrdoy
from cropsimpy.core.fortran import single
from cropsimpy.io.observed import read_observed


def _ipparm(
    path_p: str | PathLike[str] | None, file_p: str
) -> dict[str, list[tuple[int, str, float]]]:
    """Read the damage type, coupling points and factors in IPPARM formats 50 and 60."""
    source = Path(path_p) if path_p is not None else resources.files("cropsimpy") / "data" / file_p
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
class Progress:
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


def ipprog(
    path_t: str | PathLike[str],
    treatment_number: int,
    yrplt: int,
    file_p: str,
    path_p: str | PathLike[str] | None = None,
) -> list[Progress]:
    """Select the pest columns and their nonmissing observations for one treatment."""
    pests = _ipparm(path_p, file_p)
    curves: dict[str, Progress] = {}
    for row in read_observed(path_t):
        if row.get("TRNO") != treatment_number or not row.get("DATE"):
            continue
        dapp = timdif(yrplt, to_yrdoy(row["DATE"]))
        for pid, value in row.items():
            if pid not in pests:
                continue
            if pid not in curves:
                if len(curves) >= 6:
                    raise ValueError("DSSAT FileT supports at most six damage columns")
                curves[pid] = Progress(pests[pid])
            if value is not None:
                curves[pid].observe(dapp, single(value))
    return list(curves.values())
