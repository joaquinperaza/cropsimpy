"""Single-precision trigonometry and light attenuation for ETPHOT.

The logarithm follows the positive path of Arm optimized-routines, MIT.
https://github.com/ARM-software/optimized-routines/blob/v23.01/math/logf.c
https://github.com/ARM-software/optimized-routines/blob/v23.01/math/logf_data.c

The inverse tangent uses fdlibm's interval reduction and polynomials.
https://github.com/bminor/glibc/blob/release/2.36/master/sysdeps/ieee754/flt-32/s_atanf.c
"""
# Copyright (c) 2017-2019, Arm Limited.
# Copyright (c) 2017-2018, Arm Limited.
# SPDX-License-Identifier: MIT
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

from math import copysign, isfinite, ldexp

from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import _BITS, _FLOAT, _LOG2

_LN2 = float.fromhex("0x1.62e42fefa39efp-1")
_LN = tuple(
    map(
        float.fromhex,
        (
            "-0x1.57bf7808caadep-2",
            "-0x1.2bef0a7c06ddbp-2",
            "-0x1.01eae7f513a67p-2",
            "-0x1.b31d8a68224e9p-3",
            "-0x1.6574f0ac07758p-3",
            "-0x1.1aa2bc79c81p-3",
            "-0x1.a4e76ce8c0e5ep-4",
            "-0x1.1973c5a611cccp-4",
            "-0x1.252f438e10c1ep-5",
            "0x0p+0",
            "0x1.aa5aa5df25984p-5",
            "0x1.c5e53aa362eb4p-4",
            "0x1.526e57720db08p-3",
            "0x1.bc2860d22477p-3",
            "0x1.1058bc8a07ee1p-2",
            "0x1.4043057b6ee09p-2",
        ),
    )
)
_LN_POLY = tuple(
    map(
        float.fromhex,
        (
            "-0x1.00ea348b88334p-2",
            "0x1.5575b0be00b6ap-2",
            "-0x1.ffffef20a4123p-2",
        ),
    )
)


def logf(value: float) -> float:
    """Natural logarithm of the canopy transmission coefficient."""
    value = f(value)
    if value <= 0.0:
        raise ValueError("nonpositive canopy transmission")
    if not isfinite(value):
        return value
    adjustment = 0
    if value < 2.0**-126:
        adjustment = -23
        value = ldexp(value, 23)
    bits = _BITS.unpack(_FLOAT.pack(value))[0]
    shifted = bits - 0x3F330000
    exponent = shifted >> 23
    i = (shifted >> 19) & 15
    residual = ldexp(value, -exponent) * _LOG2[i][0] - 1.0
    base = _LN[i] + (exponent + adjustment) * _LN2
    square = residual * residual
    a, b, c = _LN_POLY
    return f((a * square + (b * residual + c)) * square + (base + residual))


# Copyright (C) 1993 by Sun Microsystems, Inc. All rights reserved.
# Developed at SunPro, a Sun Microsystems, Inc. business.
# Permission to use, copy, modify, and distribute this
# software is freely granted, provided that this notice
# is preserved.
_ATAN_HI = tuple(map(f, (4.6364760399e-01, 7.8539812565e-01, 9.8279368877e-01, 1.5707962513)))
_ATAN_LO = tuple(map(f, (5.0121582440e-09, 3.7748947079e-08, 3.4473217170e-08, 7.5497894159e-08)))
_ATAN_BIG = f(_ATAN_HI[3] + _ATAN_LO[3])
_ATAN_COEFF = tuple(
    map(
        f,
        (
            3.3333334327e-01,
            -2.0000000298e-01,
            1.4285714924e-01,
            -1.1111110449e-01,
            9.0908870101e-02,
            -7.6918758452e-02,
            6.6610731184e-02,
            -5.8335702866e-02,
            4.9768779427e-02,
            -3.6531571299e-02,
            1.6285819933e-02,
        ),
    )
)


def _horner(x: float, coeff: tuple[float, ...]) -> float:
    result = coeff[-1]
    for v in reversed(coeff[:-1]):
        result = f(v + f(x * result))
    return result


def atanf(angle: float) -> float:
    """Scalar arctangent for the SHADOW projection, in radians."""
    x = abs(f(angle))
    if x >= 2.0**25:
        # s_atanf.c returns the sum of its last table entry: the reduction below would give
        # the number before it
        return copysign(_ATAN_BIG, angle)
    if x < 7 / 16:
        idx = -1
    elif x < 11 / 16:
        idx = 0
        x = f(f(2 * x - 1) / f(2 + x))
    elif x < 19 / 16:
        idx = 1
        x = f(f(x - 1) / f(x + 1))
    elif x < 39 / 16:
        idx = 2
        x = f(f(x - 1.5) / f(1 + f(1.5 * x)))
    else:
        idx = 3
        x = f(-1 / x)
    xx = f(x * x)
    x4 = f(xx * xx)
    even = f(xx * _horner(x4, _ATAN_COEFF[::2]))
    odd = f(x4 * _horner(x4, _ATAN_COEFF[1::2]))
    shift = f(x * f(odd + even))
    if idx < 0:
        result = f(x - shift)
    else:
        result = f(_ATAN_HI[idx] - f(f(shift - _ATAN_LO[idx]) - x))
    return copysign(result, angle)
