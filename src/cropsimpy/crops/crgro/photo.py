"""Daily CROPGRO canopy photosynthesis (DSSAT-CSM Plant/CROPGRO/PHOTO.for)."""

from dataclasses import dataclass, field

from cropsimpy.core.fortran import single
from cropsimpy.crops.utils import curv_real, tabex_real

from ._power import exp_real
from .state import State

_WATER_CUTOFF = single(0.0001)
_LEAF_RESPONSE = single(1.6)
_FILLING_STRESS = single(0.3)


def _saturation(x: float) -> float:
    """Evaluate 1 - exp(-x) with the rounding of a Fortran REAL."""
    return single(1.0 - exp_real(-x))


_AGE_SCALE = _saturation(2.0)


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
    cck: float = field(init=False)
    a0: float = field(init=False)

    def __post_init__(self) -> None:
        # PHOTIP reads REALs. Normalize the coefficients once when a caller
        # supplies Python floats directly, as well as when read from the files.
        self.parmax, self.phtmax = single(self.parmax), single(self.phtmax)
        self.rowspc, self.phthrs10 = single(self.rowspc), single(self.phthrs10)
        self.ccmax, self.cceff, self.ccmp = map(single, (self.ccmax, self.cceff, self.ccmp))
        self.pgref, self.lmxstd = single(self.pgref), single(self.lmxstd)
        if self.pgref > 0.0:
            self.pglfmx = single(
                _saturation(_LEAF_RESPONSE * self.lmxstd) / _saturation(_LEAF_RESPONSE * self.pgref)
            )
        # These terms in RATE depend only on the fixed species parameters.
        self.ageref = curv_real(self.typpgn, *self.fnpgn[1:5], self.lnref)
        self.cck = single(self.cceff / self.ccmax)
        self.a0 = single(-self.ccmax * _saturation(self.cck * self.ccmp))

    def rate(self, s: State, slpf: float) -> None:
        """Set leaf N response and gross assimilation in g CH₂O/m²/day after emergence."""
        ptsmax = single(self.phtmax * _saturation(single(1.0 / self.parmax) * single(s.par)))
        betn = single(s.betn)
        spacing = single(min(betn, self.rowspc) / max(betn, self.rowspc))
        kcanr = single(single(s.kcan) - single(single(1.0 - spacing) * single(s.kc_slope)))
        pgfac = _saturation(kcanr * single(s.xhlai))
        tpgfac = curv_real(self.typpgt, *self.fnpgt[1:5], s.tday)

        # Nitrogen affects the daily canopy less strongly than it affects a single leaf.
        s.agefac = single(curv_real(self.typpgn, *self.fnpgn[1:5], s.rnitp) / self.ageref)
        agefcc = single(_saturation(2.0 * s.agefac) / _AGE_SCALE)
        slaad = single(s.slaad)
        slw = single(1.0 / slaad) if slaad > 0.0 else single(0.0099)
        pgslw = tabex_real(self.ypgslw, self.xpgslw, slw, 10)

        pratio = single(self.a0 + single(self.ccmax * _saturation(self.cck * single(s.co2))))
        fo3 = 1.0
        if s.iswdis == "O" and single(s.ozon7) > single(s.obase):
            slope = single(single(s.foz1) / 100.0)
            baseline = single(1.0 + single(slope * single(s.obase)))
            fo3 = max(0.0, single(single(-slope * single(s.ozon7)) + baseline))
        swfac = single(s.swfac)
        # At exactly REAL(0.0001) PHOTO still applies the ozone interaction.
        prfo3 = 1.0 if swfac < _WATER_CUTOFF else min(1.0, single(single(fo3 * pratio) / swfac))
        pstres1 = single(s.pstres1)
        e_fac = single(agefcc * pstres1) if agefcc >= 1.0 else min(agefcc, pstres1)
        pg = single(ptsmax * single(slpf))
        for factor in (pgfac, tpgfac, e_fac, pgslw, pratio, self.pglfmx, min(swfac, prfo3)):
            pg = single(pg * factor)

        # Water deficits during seed filling reduce capacity on subsequent days, too.
        if s.das > s.nr5:
            deficit = single(single(s.dxr57) * single(1.0 - swfac))
            increment = single(single(deficit * single(s.xpod)) / self.phthrs10)
            self.cumstr = single(self.cumstr + increment)
            pg = single(pg * single(1.0 - single(_FILLING_STRESS * self.cumstr)))
        else:
            self.cumstr = 0.0
        s.pg = single(pg * single(s.excess))
