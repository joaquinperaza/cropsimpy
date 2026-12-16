"""Generic pest damage at the coupling points of CERES-Maize (MZCER048.PST).

Fortran sources: Plant/Generic-Pest/{PEST,PESTCP,VEGDM,ROOTDM,SEEDDM,ASMDM,OPPEST}.for,
Plant/CERES-Maize/{MZ_CERES,MZ_GROSUB}.for. Before the crop integrates, PEST subtracts
root length and computes losses per square metre. MZ_GROSUB applies the dry matter,
population and assimilation losses and accounts for the nitrogen removed with the organs.
"""

from pathlib import Path

from cropsimpy.core.dates import timdif, yr_doy
from cropsimpy.core.fortran import nint
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.mzcer.state import State
from cropsimpy.crops.pest import ipprog


class MaizePest:
    """Daily damage from FileT, in absolute units (type 1) or percentages (type 3)."""

    def __init__(self, path_t: Path | None, treatment: int, s: State) -> None:
        if path_t is None or not path_t.is_file():
            raise ValueError("maize pest simulation requires a FileT (.MZT) observation file")
        self.curves = ipprog(path_t, treatment, s.yrplt, "MZCER048.PST")
        self.cumdep = 0.0
        for thickness in s.dlayr[1 : s.nlayr + 1]:
            self.cumdep = f(self.cumdep + thickness)
        self.cppltd = self.casm = self.csdm = 0.0
        self.laidot = self.clai = self.clfm = self.cstem = 0.0
        self.rlfdot = self.rlvdot = self.crtm = self.crlv = self.crlf = 0.0

    def damage(self, s: State) -> None:
        """Calculate the rates (RATE) and apply Generic-Pest's own updates (INTEGR)."""
        if not self.curves:
            return
        # PESTCP. Keep the absolute and percent damage separate until the plant
        # weights, reported by MZ_GROSUB per unit area, are available.
        dap = max(0, timdif(s.yrplt, s.yrdoy))
        actual: dict[str, float] = {}
        percent: dict[str, float] = {}
        s.ppltd = 0.0
        for curve in self.curves:
            level = curve.lindm(dap)
            for category, point, factor in curve.points:
                damage = f(level * factor)
                if category == 1 and point == "WPDM":
                    # PESTCP tests WPD and WPDM independently; WPDM matches both.
                    for count in range(2):
                        if s.pltpop > f(1e-4):
                            s.ppltd = min(100.0, f(s.ppltd + f(f(100.0 * damage) / s.pltpop)))
                        self.cppltd = f(self.cppltd + s.ppltd)
                        if count == 0:
                            for key in ("LMD", "SMD", "RMD"):
                                percent[key] = f(percent.get(key, 0.0) + s.ppltd)
                elif category == 3 and point == "PPLD":
                    s.ppltd = min(100.0, f(s.ppltd + damage))
                    self.cppltd = f(self.cppltd + s.ppltd)
                    percent[point] = f(percent.get(point, 0.0) + damage)
                elif category == 3 and point == "ASM":
                    previous = percent.get(point, 0.0)
                    remaining = f(f(1.0 - previous) * f(1.0 - damage))
                    percent[point] = f(1.0 - remaining)
                elif category in (1, 3) and point in ("LAD", "LMD", "SMD", "RMD", "SDM"):
                    dest = actual if category == 1 else percent
                    dest[point] = f(dest.get(point, 0.0) + damage)
                else:
                    raise NotImplementedError(f"maize pest (type {category}, {point})")

        # SEEDDM. Maize uses the total weight, not the CROPGRO pod cohorts.
        s.swidot = f(actual.get("SDM", 0.0) + f(s.sdwt * f(percent.get("SDM", 0.0) / 100.0)))
        self.csdm = f(self.csdm + s.swidot)

        # VEGDM. LAD is an area (m2/m2), while SLA is in cm2/g.
        s.wsidot = min(
            s.stmwto,
            f(
                f(f(s.stmwto * percent.get("SMD", 0.0)) / 100.0)
                + min(actual.get("SMD", 0.0), s.stmwto)
            ),
        )
        self.laidot = (
            min(actual.get("LAD", 0.0), f(f(s.wtlf * s.sla) / 10000.0)) if s.sla > 0 else 0.0
        )
        s.wlidot = f(f(self.laidot * 10000.0) / s.sla) if s.sla > 0 else 0.0
        mass = min(actual.get("LMD", 0.0), s.wtlf)
        mass = f(mass + f(s.wtlf * f(percent.get("LAD", 0.0) / 100.0)))
        mass = f(mass + f(s.wtlf * f(percent.get("LMD", 0.0) / 100.0)))
        s.wlidot = f(s.wlidot + mass)
        self.laidot = f(self.laidot + f(f(mass * s.sla) / 10000.0))
        self.clfm = f(self.clfm + s.wlidot)
        self.clai = f(self.clai + self.laidot)
        self.cstem = f(self.cstem + s.wsidot)
        s.vstage = max(0.0, s.vstage)

        self._rootdm(s, actual.get("RMD", 0.0), percent.get("RMD", 0.0), percent.get("PPLD", 0.0))

        # ASMDM acts on the previous day's net assimilation, CARBO, passed as PGAVL.
        s.asmdot = f(f(max(0.0, min(100.0, percent.get("ASM", 0.0))) * max(0.0, s.carbo)) / 100.0)
        self.casm = f(self.casm + s.asmdot)

    def _rootdm(self, s: State, weight: float, percent: float, lost_plants: float) -> None:
        """Remove lost root length from each layer in proportion to its contribution."""
        s.wridot = self.rlvdot = self.rlfdot = 0.0
        if not (weight or percent or lost_plants):
            return
        layers = range(1, s.nlayr + 1)
        total = 0.0
        for i in layers:
            total = f(total + f(s.rlv[i] * s.dlayr[i]))
        if total <= f(0.0001):
            return
        mean = f(total / self.cumdep)
        weight = min(weight, s.rtwto)
        s.wridot = max(0.0, min(s.rtwto, f(weight + f(f(percent / 100.0) * s.rtwto))))
        fraction = f(percent / 100.0)
        if weight > 0.0:
            fraction = f(fraction + f(weight / s.rtwto))
        self.rlvdot = min(mean, f(fraction * mean))
        self.rlfdot = f(self.rlvdot * self.cumdep)
        # Population damage contributes to RLVDOT only after RLFDOT was set.
        self.rlvdot = f(self.rlvdot + f(f(lost_plants / 100.0) * mean))
        for i in layers:
            rtfrac = f(f(s.rlv[i] * s.dlayr[i]) / total)
            s.rlv[i] = max(
                0.0, f(s.rlv[i] - f(f(f(self.rlvdot * self.cumdep) * rtfrac) / s.dlayr[i]))
            )
        self.crtm = f(self.crtm + s.wridot)
        self.crlv = f(self.crlv + self.rlvdot)
        self.crlf = f(self.crlf + self.rlfdot)

    def output(self, s: State, yrdoy: int, das: int) -> dict[str, float]:
        """OPPEST. The maize table has no shell or individual seed number damage."""
        year, doy = yr_doy(yrdoy)
        return {
            "YEAR": year,
            "DOY": doy,
            "DAS": das,
            "DAP": max(0, timdif(s.yrplt, yrdoy)),
            "DLA": 0,
            "DLA%": 0.0,
            "DLAI": self.laidot,
            "DLFM": nint(f(s.wlidot * 10.0)),
            "DSTM": nint(f(s.wsidot * 10.0)),
            "DSDM": nint(f(s.swidot * 10.0)),
            "DSD#": 0.0,
            "DSHM": 0.0,
            "DSH#": 0.0,
            "DRTM": f(s.wridot * 10.0),
            "DRLV": self.rlvdot,
            "DRLF": self.rlfdot,
            "DASM": s.asmdot,
            "DPO%": s.ppltd,
            "CLAI": self.clai,
            "CLFM": nint(f(self.clfm * 10.0)),
            "CSTM": nint(f(self.cstem * 10.0)),
            "CSDM": nint(f(self.csdm * 10.0)),
            "CSD#": 0,
            "CSHM": 0.0,
            "CSH#": 0,
            "CRTM": f(self.crtm * 10.0),
            "CRLV": self.crlv,
            "CRLF": self.crlf,
            "CASM": self.casm,
            "CPO%": self.cppltd,
        }
