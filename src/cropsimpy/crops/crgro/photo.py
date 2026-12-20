"""Daily soybean canopy photosynthesis (DSSAT-CSM Plant/CROPGRO/PHOTO.for)."""

from dataclasses import dataclass, field
from math import exp

from cropsimpy.core.fortran import single
from cropsimpy.crops.utils import curv_real, tabex_real

from .state import State


def _saturation(x: float) -> float:
    """Evaluate 1 - exp(-x) with the rounding of a Fortran REAL."""
    return single(1.0 - single(exp(-single(x))))


@dataclass
class CanopyPhotosynthesis:
    """One season of PHOTO, initialized with the cultivar and species data from PHOTIP."""

    parmax: float
    phtmax: float
    ccmp: float
    ccmax: float
    cceff: float
    fnpgn: list[float]
    typpgn: str
    fnpgt: list[float]
    typpgt: str
    lnref: float
    pgref: float
    xpgslw: list[float]
    ypgslw: list[float]
    phthrs10: float
    lmxstd: float
    rowspc: float
    cumstr: float = field(init=False, default=0.0)
    pglfmx: float = field(init=False, default=1.0)
    ageref: float = field(init=False)

    def __post_init__(self) -> None:
        if self.pgref > 0.0:
            self.pglfmx = single(
                _saturation(single(1.6) * self.lmxstd) / _saturation(single(1.6) * self.pgref)
            )
        self.ageref = curv_real(self.typpgn, *self.fnpgn[1:5], self.lnref)

    def rate(self, s: State, slpf: float) -> None:
        """Set leaf N response and gross assimilation in g CH₂O/m²/day after emergence."""
        ptsmax = single(self.phtmax * _saturation(single(1.0 / self.parmax) * single(s.par)))
        betn = single(s.betn)
        spacing = single(min(betn, self.rowspc) / max(betn, self.rowspc))
        kcanr = single(s.kcan - single(single(1.0 - spacing) * s.kc_slope))
        pgfac = _saturation(kcanr * single(s.xhlai))
        tpgfac = curv_real(self.typpgt, *self.fnpgt[1:5], s.tday)

        # Nitrogen affects the daily canopy less strongly than it affects a single leaf.
        s.agefac = single(curv_real(self.typpgn, *self.fnpgn[1:5], s.rnitp) / self.ageref)
        agefcc = single(_saturation(2.0 * s.agefac) / _saturation(2.0))
        e_fac = single(agefcc * s.pstres1) if agefcc >= 1.0 else min(agefcc, s.pstres1)
        slw = single(1.0 / single(s.slaad)) if s.slaad > 0.0 else single(0.0099)
        pgslw = tabex_real(self.ypgslw, self.xpgslw, slw, 10)

        cck = single(self.cceff / self.ccmax)
        offset = single(self.ccmax * _saturation(cck * self.ccmp))
        pratio = single(single(self.ccmax * _saturation(cck * single(s.co2))) - offset)
        fo3 = 1.0
        if s.iswdis == "O" and s.ozon7 > s.obase:
            slope = single(s.foz1 / 100.0)
            baseline = single(1.0 + single(slope * s.obase))
            fo3 = max(0.0, single(baseline - single(slope * s.ozon7)))
        swfac = single(s.swfac)
        prfo3 = 1.0 if swfac < 0.0001 else min(1.0, single(single(fo3 * pratio) / swfac))
        pg = single(ptsmax * single(slpf))
        for factor in (pgfac, tpgfac, e_fac, pgslw, pratio, self.pglfmx, min(swfac, prfo3)):
            pg = single(pg * factor)

        # Water deficits during seed filling reduce capacity on subsequent days, too.
        if s.das > s.nr5:
            deficit = single(single(s.dxr57) * single(1.0 - swfac))
            increment = single(single(deficit * single(s.xpod)) / self.phthrs10)
            self.cumstr = single(self.cumstr + increment)
            pg = single(pg * single(1.0 - single(single(0.3) * self.cumstr)))
        else:
            self.cumstr = 0.0
        s.pg = single(pg * single(s.excess))
