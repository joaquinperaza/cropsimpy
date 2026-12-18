"""Nitrogen of the maize plant: stress factors and uptake.

A line-by-line translation: variable names are the Fortran names in lowercase and arrays keep
their Fortran indices.

Fortran source: ``Plant/CERES-Maize/MZ_NFACTO.for``, ``MZ_NUPTAK.for`` and ``MZ_KUPTAK.for``.
"""

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.ceres.uptake import nuptak
from cropsimpy.crops.mzcer.state import State

__all__ = ["kuptak", "nfacto", "nfacto_seasinit", "nuptak"]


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


def kuptak(s: State) -> None:
    """The potassium uptake and stress of the crop (``MZ_KUPTAK``).

    The crop takes up as much K from each layer as N, if the soil has it; the stress is the
    K taken up over the N taken up. Without the potassium model (``ISWPOT`` not Y) there is
    no uptake and no stress. DSSAT-CSM v4.8.6.4 stops every run that asks for potassium
    (`cropsimpy.core.simulation`), so the uptake is never computed in a run of DSSAT.
    """
    s.kuptake = [0.0] * (NL + 1)
    if s.iswpot != "Y":
        s.kstres = 1.0
        return
    for layer in range(1, s.nlayr + 1):
        s.kuptake[layer] = min(f(s.unh4[layer] + s.uno3[layer]), s.ski_avail[layer])
        s.kuptake[layer] = max(s.kuptake[layer], 0.0)
    # SUM of the arrays, over all of their elements
    kuptake_tot = 0.0
    nh4_tot = 0.0
    no3_tot = 0.0
    for layer in range(1, NL + 1):
        kuptake_tot = f(kuptake_tot + s.kuptake[layer])
        nh4_tot = f(nh4_tot + s.unh4[layer])
        no3_tot = f(no3_tot + s.uno3[layer])
    nuptake_tot = f(nh4_tot + no3_tot)
    if nuptake_tot > f(1.0e-6):
        s.kstres = f(kuptake_tot / nuptake_tot)
    else:
        s.kstres = 1.0
