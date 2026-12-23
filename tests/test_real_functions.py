"""The REAL functions of the mathematical library of the reference executable, bit by bit.

gfortran calls the single-precision functions of the C library for the intrinsic functions of
a REAL argument (``cosf``, ``logf``, ``powf``...). The reference executable of DSSAT-CSM 4.8.6.4
is linked to glibc 2.36, whose functions do not always give the nearest single-precision
number: the function of Python rounded to single precision is another number for about one
argument in a hundred, and a model that uses it drifts from DSSAT-CSM in the last bit. The
weather generator (WGEN and SIMMETEO) did: 20 of the 814 days of three generated seasons of
Rothamsted had other bits, which moved a printed digit of the stem weight of NWheat.

``data/glibc236_real_functions.json.gz`` holds, for each function, arguments and the bits of
the result of the library (its variants for a processor with FMA, the ones the reference
executable runs): special arguments, 120 arguments for which the rounded function of Python
gives another number and 120 arguments at random. See the section "The REAL functions of the
reference library" of ``tests/data/README.md``.
"""

import gzip
import json
import math
import struct

import pytest
from conftest import DATA

from cropsimpy.core.acceleration import native
from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro import _power
from cropsimpy.spam._optics import atanf, logf
from cropsimpy.weather._real import asinf, atan2f, cosf, sinf

CASES = json.loads(gzip.decompress((DATA / "glibc236_real_functions.json.gz").read_bytes()))
# The functions of cropsimpy without the extension, and those of Python that they replace
FUNCTIONS = {
    "cosf": (cosf, math.cos),
    "sinf": (sinf, math.sin),
    "logf": (logf, math.log),
    "expf": (_power._exp_python, math.exp),
    "asinf": (asinf, math.asin),
    "atanf": (atanf, math.atan),
    "atan2f": (atan2f, math.atan2),
    "powf": (_power.pow_real, math.pow),
}


def _bits(value: float) -> str:
    return struct.pack(">f", value).hex().upper()


def _cases(name: str):
    for *arguments, expected in CASES[name]:
        yield [float.fromhex(argument) for argument in arguments], expected


def _different(name: str, function) -> list[str]:
    return [
        f"{name}({', '.join(map(repr, arguments))}): the library {expected}, {found}"
        for arguments, expected in _cases(name)
        if (found := _bits(function(*arguments))) != expected
    ]


@pytest.mark.parametrize("name", FUNCTIONS)
def test_the_function_gives_the_bits_of_the_reference_library(name):
    assert len(CASES[name]) > 240
    assert _different(name, FUNCTIONS[name][0]) == []


@pytest.mark.parametrize("name", FUNCTIONS)
def test_the_rounded_function_of_python_is_another_number(name):
    python = FUNCTIONS[name][1]
    assert len(_different(name, lambda *arguments: single(python(*arguments)))) >= 100


@pytest.mark.skipif(native is None, reason="the extension is not built")
def test_the_extension_gives_the_bits_of_the_reference_library():
    assert _different("expf", native.exp_real) == []

    def power(base, exponent):
        # The extension leaves the exponents beyond 6 to the function of Python
        value = native.pow_real(base, exponent)
        return _power.pow_real(base, exponent) if value is None else value

    assert _different("powf", power) == []
    assert sum(native.pow_real(*arguments) is not None for arguments, _ in _cases("powf")) > 150


def test_the_arctangent_of_a_number_beyond_two_to_the_25():
    # s_atanf.c returns the sum of its last table entry: the reduction of the smaller
    # arguments would give the number before it (0x3FC90FDA)
    assert _bits(atanf(2.0**25)) == _bits(atanf(1e12)) == "3FC90FDB"
    assert _bits(atanf(-(2.0**25))) == "BFC90FDB"


@pytest.mark.parametrize(
    ("y", "x", "expected"),
    [
        (0.0, -1.0, "40490FDB"),  # pi
        (-0.0, -1.0, "C0490FDB"),
        (1.0, 0.0, "3FC90FDB"),  # pi/2
        (-1.0, 0.0, "BFC90FDB"),
        (0.0, 1.0, "00000000"),
        (-1.0, -1.0, "C016CBE4"),  # -3 pi/4
        (1e20, 1e-20, "3FC90FDB"),  # the exponents differ by more than 60
        (1e-20, -1e20, "40490FDB"),
        (1e-20, 1e20, "000116C2"),  # the quotient, a subnormal number
    ],
)
def test_the_quadrants_of_the_angle_of_a_point(y, x, expected):
    assert _bits(atan2f(y, x)) == expected
