"""Nitrogen concentrations and deficiency factors of CERES-Sorghum.

Fortran sources: Plant/CERES-Sorghum/SG_NFACT.for and its calls in SG_GROSUB.for.
"""

from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real
from cropsimpy.crops.sgcer.state import State


def nfact_seasinit(s: State) -> None:
    """Set the four stress factors at RUNINIT and SEASINIT."""
    s.nstres = s.agefac = s.ndef3 = s.nfac = 1.0


def nfact(s: State) -> None:
    """Compute critical and minimum N concentrations and daily stress factors."""
    if s.iswnit == "N":
        nfact_seasinit(s)
        return
    s.tcnp = f(f(5.05) - f(f(0.62) * s.xstage))
    if s.xstage >= 4.0:
        s.tcnp = f(f(5.05) - f(f(0.7) * s.xstage))
    if s.xstage >= 6.0:
        s.tcnp = f(f(1.78) - f(f(0.158) * s.xstage))
    s.tmnc = f(f(1.62) - f(f(0.22) * s.xstage))
    if s.xstage >= 4.0:
        s.tmnc = f(f(0.8) - f(f(0.05) * s.xstage))
    if s.tcnp <= s.tmnc:
        s.tcnp = f(s.tmnc + f(0.05))
    s.tcnp = f(s.tcnp * f(0.01))
    s.tmnc = f(s.tmnc * f(0.01))
    s.rcnp = f(f(1.06) / 100.0)
    if s.xstage < f(0.15):
        s.tanc = s.tcnp
        s.ranc = s.rcnp
    s.nfac = f(1.0 - f(f(s.tcnp - s.tanc) / f(s.tcnp - s.tmnc)))
    s.nfac = min(s.nfac, 1.0)
    if s.istage in (3, 4):
        s.nfac = f(1.0 - f(2.0 * exp_real(f(-3.5 * s.nfac))))
    s.nfac = max(min(s.nfac, 1.0), f(0.001))
    s.agefac = s.nfac
    s.nstres = f(f(s.nfac * f(1.2)) + f(0.2))
    s.ndef3 = f(f(0.15) + f(s.nfac * f(0.85)))
    s.nstres = min(s.nstres, 1.0)
    s.agefac = min(s.agefac, 1.0)
    s.ndef3 = min(s.ndef3, 1.0)
