"""Arithmetic at the interface between CROPGRO and the shared soil processes.

FORTRAN REAL stores 24 significant binary digits. A positive remainder after
seed and shell growth can move the root front, even when that remainder is too
small to appear in an output file. Run the shared routines with the crop's
arithmetic for the duration of each LAND phase. The context is local to the
current task, including nested and interleaved simulations.
"""

import math
from contextvars import ContextVar
from functools import wraps

from .fortran import single

_use_real = ContextVar("cropsimpy_real", default=False)
crop_real = _use_real.get


def land_precision(method):
    """Select arithmetic for construction and subsequent phases, even on errors."""

    @wraps(method)
    def scoped(land, *args, **kwargs):
        if method.__name__ == "__init__":
            from .simulation import treatment_entry

            experiment = args[0] if args else kwargs["experiment"]
            treatment = args[1] if len(args) > 1 else kwargs["treatment"]
            treatment_data = treatment_entry(experiment, treatment, kwargs.get("rotation", 0))
            entry = experiment.cultivar(treatment_data.cu)
            code = (entry.cr or "").upper() if entry else ""
        else:
            code = land.crop_code
        token = _use_real.set(code in ("SB", "CN"))
        try:
            return method(land, *args, **kwargs)
        finally:
            _use_real.reset(token)

    return scoped


def rounded(value):
    """Round a REAL while retaining exact integers, flags and record fields."""
    return single(value) if isinstance(value, float) and crop_real() else value


def power(base, exponent):
    if not crop_real():
        return base**exponent
    if isinstance(exponent, int) or exponent == 2.0:
        return rounded(rounded(base) ** exponent)
    if exponent == 0:
        return 1.0
    from cropsimpy.crops.crgro._power import pow_real

    return pow_real(base, exponent)


def total(values, start=0):
    """Fortran adds items in sequence with an assignment after each addition."""
    if not crop_real():
        return sum(values, start)
    for value in values:
        start = rounded(start + rounded(value))
    return start


def exp(x):
    if not crop_real():
        return math.exp(x)
    from cropsimpy.crops.crgro._power import exp_real

    return exp_real(x)


def atan(x):
    if not crop_real():
        return math.atan(x)
    from cropsimpy.spam._optics import atanf

    return atanf(x)


def log(x):
    if not crop_real():
        return math.log(x)
    from cropsimpy.spam._optics import logf

    return logf(x)


def sin(x):
    if not crop_real():
        return math.sin(x)
    from cropsimpy.weather._real import sinf

    return sinf(x)


def add(first: float, *remaining: float) -> float:
    """Add operands from left to right as in a Fortran expression."""
    value = rounded(first)
    for term in remaining:
        value = rounded(value + rounded(term))
    return value


# Copyright (C) 1993 by Sun Microsystems, Inc. All rights reserved.
# Developed at SunPro, a Sun Microsystems, Inc. business.
# Permission to use, copy, modify, and distribute this
# software is freely granted, provided that this notice
# is preserved.
# Reduction constants from glibc 2.36, sysdeps/ieee754/flt-32/e_log10f.c
def log10(value: float) -> float:
    """Base-ten logarithm of OXLAYER's positive urea concentration."""
    if not crop_real():
        return math.log10(value)
    from cropsimpy.spam._optics import logf

    f = single
    fraction, exponent = math.frexp(f(value))
    if exponent > 0:
        fraction *= 2.0
        exponent -= 1
    correction = f(f(exponent * f(7.9034151668e-7)) + f(f(4.3429449201e-1) * logf(fraction)))
    return f(correction + f(exponent * f(3.0102920532e-1)))
