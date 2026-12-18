"""Leaf appearance and tillering in CERES-Sorghum.

Fortran source: Plant/CERES-Sorghum/SG_GROSUB.for, lines 497-547.
"""

from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real
from cropsimpy.crops.sgcer.state import State


def leaf_development(s: State) -> None:
    """Update leaf number after SG_PHENOL, for use in the next day's thermal time."""
    if s.istage >= 6:
        return
    s.dtt = max(s.dtt, 0.0)
    if s.istage > 3:
        return

    pc = 1.0
    if s.cumph < 5.0:
        pc = f(f(0.66) + f(f(0.068) * s.cumph))
    s.ti = f(s.dtt / f(s.phint * pc))
    s.cumph = f(s.cumph + s.ti)
    s.xn = s.cumph
    s.leafno = int(s.xn)
    if s.istage == 3:
        s.slw = f(f(0.0055) + f(f(0.003) * f(s.sumdtt / f(s.panth - s.p3))))
    s.gcs = f(0.33)
    s.xtn = f(f(-10.34) * exp_real(f(-s.play * s.cumph)))

    if s.sumdtt >= 120.0 and s.istage <= 2:
        if s.dtt <= 0.0:
            s.dtt = 1.0
        s.sumrtr = f(s.sumrtr + f(f(s.srad * f(23.9)) / s.dtt))
        s.tdur = f(s.tdur + 1.0)
        s.rtr = f(s.sumrtr / s.tdur)
        tc1 = f(f(1.0 / 25.0) * f(s.rtr - 27.0))
        diff = f(40.0 - f(s.pltpop * s.tiln))
        tc2 = f(f(6.25e-5) * f(f(diff * diff) * diff))
        s.tiln = f(s.tiln + f(f(s.ti * min(tc1, tc2)) * s.turfac))
        if f(s.tiln * s.pltpop) > 40.0:
            s.tiln = f(40.0 / s.pltpop)
        s.tiln = max(s.tiln, 1.0)
        if s.tilfac < 0.5:
            s.tiln = 1.0
