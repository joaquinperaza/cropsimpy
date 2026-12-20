"""Nitrogen of the maize plant: stress factors.

A line-by-line translation: variable names are the Fortran names in lowercase and arrays keep
their Fortran indices. The uptake of nitrogen and of potassium, which other CERES models
share (``MZ_NUPTAK``, ``MZ_KUPTAK``), is in `cropsimpy.crops.ceres.nitrogen` and
`cropsimpy.crops.ceres.potassium`.

Fortran source: ``Plant/CERES-Maize/MZ_NFACTO.for``.
"""

from cropsimpy.core.fortran import single as f
from cropsimpy.crops.mzcer.state import State


def nfacto_seasinit(s: State) -> None:
    """Start the season without nitrogen stress (``MZ_NFACTO``, ``SEASINIT``)."""
    s.nstres = 1.0
    s.agefac = 1.0
    s.ndef3 = 1.0
    s.nfac = 1.0


def nfacto(s: State) -> None:
    """Compute the nitrogen stress factors from the N concentration of the tops (``MZ_NFACTO``).

    The stress grows as the concentration ``tanc`` falls from the critical one ``tcnp`` towards
    the minimum ``tmnc``.
    """
    s.nfac = f(1.0 - f(f(s.tcnp - s.tanc) / f(s.tcnp - s.tmnc)))
    s.nfac = min(s.nfac, 1.0)
    s.nfac = max(s.nfac, f(0.001))

    # Factor that reduces leaf expansion
    s.agefac = 1.0
    s.agefac = s.nfac
    s.agefac = min(s.agefac, 1.0)

    # The number of grains per plant is less sensitive to N stress.
    s.ndef3 = 1.0
    if s.nfac < f(0.8):
        s.ndef3 = f(f(0.2) + s.nfac)
    s.ndef3 = min(s.ndef3, 1.0)

    # Factor that reduces photosynthesis
    s.nstres = 1.0
    s.nstres = f(f(s.nfac * f(1.2)) + f(0.2))
    if s.nfac > 0.5:
        s.nstres = f(f(s.nfac * f(0.4)) + f(0.6))
