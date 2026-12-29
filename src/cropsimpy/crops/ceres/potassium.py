"""Potassium uptake and stress of the CERES crops (``MZ_KUPTAK``).

``MZ_GROSUB`` calls it, and so do ``TEFF_GROSUB`` and ``RI_GROSUB``. Rice calls ``MZ_KUPTAK`` in
``INTEGR`` and ``RI_KUPTAK``, which holds the same statements under another name, once in
``SEASINIT``: rice runs this function in both.

Fortran source: ``Plant/CERES-Maize/MZ_KUPTAK.for``.
"""

from typing import Any

from cropsimpy.core.fortran import NL
from cropsimpy.core.fortran import single as f


def kuptak(s: Any) -> None:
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
