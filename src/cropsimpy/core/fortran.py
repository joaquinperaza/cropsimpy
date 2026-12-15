"""Fortran behaviours that the translated routines rely on.

DSSAT-CSM is written in Fortran and computes in single precision. Most of the time the Python
translation can ignore that, but a few results depend on how Fortran rounds a number or on what
a formatted ``WRITE`` leaves of it. These helpers reproduce those cases.
"""

import struct

NL = 20  # Maximum number of soil layers (``NL`` of ``ModuleDefs.for``)


def nint(value: float) -> int:
    """Round to the nearest integer, halves away from zero, as Fortran's ``NINT``."""
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


def single(value: float) -> float:
    """Return the single-precision number nearest to a value (a Fortran ``REAL``)."""
    return struct.unpack("f", struct.pack("f", value))[0]


def as_written(value: float, decimals: int) -> float:
    """Return a single-precision number as an ``F`` format with ``decimals`` writes it.

    DSSAT-CSM passes its inputs between modules through a temporary text file, so a value
    reaches the model rounded to the decimals of the format it was written with.
    """
    return float(f"{single(value):.{decimals}f}")


def one_based(values, fill: float = 0.0, size: int = NL) -> list:
    """Return a Fortran-style array: index 0 unused, then the values, padded to ``size``."""
    values = list(values)
    return [fill, *values] + [fill] * (size - len(values))


def anint(value: float) -> float:
    """Round to the nearest whole number, halves away from zero, as Fortran's ``ANINT``."""
    return float(nint(value))
