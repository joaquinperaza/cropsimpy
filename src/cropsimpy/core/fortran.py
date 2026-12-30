"""Fortran behaviours that the translated routines rely on.

DSSAT-CSM is written in Fortran and computes in single precision. Most of the time the Python
translation can ignore that, but a few results depend on how Fortran rounds a number or on what
a formatted ``WRITE`` leaves of it. These helpers reproduce those cases.
"""

from array import array
from functools import lru_cache
from math import copysign, isinf, isnan

from .acceleration import native

NL = 20  # Maximum number of soil layers (``NL`` of ``ModuleDefs.for``)


def nint(value: float) -> int:
    """Round to the nearest integer, halves away from zero, as Fortran's ``NINT``."""
    return int(value + 0.5) if value >= 0 else -int(-value + 0.5)


def nint4(value: float) -> int:
    """Return ``NINT`` as an ``INTEGER*4`` keeps it, for a number that may not fit in one.

    On a 64-bit Linux gfortran rounds to an integer of 64 bits and keeps its low 32 bits; what
    does not fit in 64 bits becomes -2**63, whose low bits are zero.
    """
    if -2147483648.0 <= value < 2147483648.0:
        return nint(value)
    if not -9223372036854775808.0 <= value < 9223372036854775808.0:
        return 0
    return (nint(value) + 2**31) % 2**32 - 2**31


def single_buffer() -> memoryview:
    """Return a buffer of one ``REAL``: what is stored in it is rounded to single precision.

    ``buffer[0] = x`` followed by ``buffer[0]`` gives `single` of ``x`` without the cost of a
    function call, for loops that round every operation (`cropsimpy.soil.methane`).
    """
    return memoryview(array("f", [0.0]))


_SINGLE = single_buffer()


def single(value: float) -> float:
    """Return the single-precision number nearest to a value (a Fortran ``REAL``).

    Ties go to the even number, as the processor rounds them; a value too large for a ``REAL``
    becomes an infinity, as in IEEE arithmetic.
    """
    _SINGLE[0] = value
    return _SINGLE[0]


_single_python = single
if native is not None:
    single = native.single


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


# Edit descriptors of a formatted WRITE, as the gfortran runtime that DSSAT-CSM was compiled
# with writes them. The reports of DSSAT (OVERVIEW.OUT, the balances, the messages) are text,
# and a value is reproduced only if it is written as gfortran writes it.


def f_fmt(value: float, width: int, decimals: int) -> str:
    """Write a number as ``Fw.d`` does: right-justified, ``*`` when it does not fit.

    Both gfortran and Python round to the nearest, ties to even, from the exact binary value.
    A value of magnitude below one is written with a leading zero only if the field has room
    for it (``F4.3`` writes 0.309 as ``.309``); with no decimals the number ends with a point
    (``F5.0`` writes ``"  90."``); a value that rounds to zero keeps its sign, and so does a
    negative zero (``F7.1`` writes ``"   -0.0"``). A value that is not a number is written
    ``NaN``, an infinity ``Infinity`` or ``Inf``.
    """
    # A negative zero equals zero: it is told apart here, for the cache to keep the two texts.
    return _f_fmt(value, width, decimals, value == 0.0 and copysign(1.0, value) < 0.0)


# Daily balance tables repeat the same values and field widths across
# layers. Bound the cache and retain only immutable formatted strings.
@lru_cache(maxsize=2048)
def _f_fmt(value: float, width: int, decimals: int, negative_zero: bool) -> str:
    if isnan(value):
        return "NaN".rjust(width)
    if isinf(value):
        text = "Infinity" if width >= 8 + (value < 0) else "Inf"
        return ("-" + text if value < 0 else text).rjust(width)
    text = f"{abs(value):.{decimals}f}"
    if decimals == 0:
        text = text + "."
    negative = value < 0.0 or negative_zero  # gfortran keeps the sign of what rounds to zero
    if text.startswith("0.") and len(text) + negative > width:
        text = text[1:]
    if negative:
        text = "-" + text
    if len(text) > width:
        return "*" * width
    return text.rjust(width)


def i_fmt(value: int, width: int, digits: int = 0) -> str:
    """Write an integer as ``Iw`` (or ``Iw.m``) does: right-justified, ``*`` if it does not fit."""
    value = int(value)
    if digits:
        text = f"{abs(value):0{digits}d}"
        text = "-" + text if value < 0 else text
    else:
        text = str(value)
    if len(text) > width:
        return "*" * width
    return text.rjust(width)


def list_fmt(value: float) -> str:
    """Write a REAL as a list-directed ``WRITE`` (format ``*``) of gfortran does after a text.

    It has nine significant digits, right-justified in 13 columns; a number below 0.1 or from
    1E9 on has an exponent, and 17 columns. DSSAT-CSM writes a few of its messages so.
    """
    text = f"{value:.8E}"
    exponent = int(text[text.index("E") + 1 :])
    if value != 0.0 and not -1 <= exponent <= 8:
        return text.rjust(17)
    text = f"{value:.{8 - exponent}f}"
    return (text if "." in text else text + ".").rjust(13)


def a_fmt(text: str, width: int) -> str:
    """Write a text as ``Aw`` does: right-justified when shorter, its first characters if longer."""
    if len(text) >= width:
        return text[:width]
    return text.rjust(width)


def fit(text: str, length: int) -> str:
    """Return a text in a ``CHARACTER*length`` variable: padded with blanks or cut."""
    return text[:length].ljust(length)


def tab(line: str, column: int) -> str:
    """Move to a column (counted from 1) of a line, as the ``Tn`` edit descriptor does.

    What follows is written from that column on: a longer line is cut there, a shorter one is
    padded with blanks.
    """
    if len(line) >= column - 1:
        return line[: column - 1]
    return line.ljust(column - 1)
