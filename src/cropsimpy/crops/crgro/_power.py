"""REAL powers and exponentials for CROPGRO on the DSSAT reference image.

This reproduces the positive-input path of the Arm scalar powf and expf algorithms.
DSSAT-CSM 4.8.6.4 on the reference Linux image uses powf here. Rounding
the binary64 square root to REAL can give a different final bit.
The coefficients are hexadecimal binary64 numbers, independent of model data.

Arm optimized-routines, MIT license
https://github.com/ARM-software/optimized-routines/blob/master/math/expf.c
https://android.googlesource.com/platform/external/arm-optimized-routines/+/refs/tags/android-cts-13.0_r13/math/powf.c
https://android.googlesource.com/platform/external/arm-optimized-routines/+/89ca9c3629eb6a62c28918db929a6fe80b141825/math/powf_log2_data.c
https://android.googlesource.com/platform/external/arm-optimized-routines/+/89ca9c3629eb6a62c28918db929a6fe80b141825/math/exp2f_data.c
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

from math import isfinite, isnan, ldexp
from struct import Struct

from cropsimpy.core.acceleration import native
from cropsimpy.core.fortran import single

_FLOAT = Struct("<f")
_BITS = Struct("<I")
_DOUBLE = Struct("<d")
_WORD = Struct("<Q")

# The first four mantissa bits of the normalized argument select 1/c, log2(c).
_LOG2 = (
    (float.fromhex("0x1.661ec79f8f3bep+0"), float.fromhex("-0x1.efec65b963019p-2")),
    (float.fromhex("0x1.571ed4aaf883dp+0"), float.fromhex("-0x1.b0b6832d4fca4p-2")),
    (float.fromhex("0x1.49539f0f010bp+0"), float.fromhex("-0x1.7418b0a1fb77bp-2")),
    (float.fromhex("0x1.3c995b0b80385p+0"), float.fromhex("-0x1.39de91a6dcf7bp-2")),
    (float.fromhex("0x1.30d190c8864a5p+0"), float.fromhex("-0x1.01d9bf3f2b631p-2")),
    (float.fromhex("0x1.25e227b0b8eap+0"), float.fromhex("-0x1.97c1d1b3b7afp-3")),
    (float.fromhex("0x1.1bb4a4a1a343fp+0"), float.fromhex("-0x1.2f9e393af3c9fp-3")),
    (float.fromhex("0x1.12358f08ae5bap+0"), float.fromhex("-0x1.960cbbf788d5cp-4")),
    (float.fromhex("0x1.0953f419900a7p+0"), float.fromhex("-0x1.a6f9db6475fcep-5")),
    (float.fromhex("0x1p+0"), float.fromhex("0x0p+0")),
    (float.fromhex("0x1.e608cfd9a47acp-1"), float.fromhex("0x1.338ca9f24f53dp-4")),
    (float.fromhex("0x1.ca4b31f026aap-1"), float.fromhex("0x1.476a9543891bap-3")),
    (float.fromhex("0x1.b2036576afce6p-1"), float.fromhex("0x1.e840b4ac4e4d2p-3")),
    (float.fromhex("0x1.9c2d163a1aa2dp-1"), float.fromhex("0x1.40645f0c6651cp-2")),
    (float.fromhex("0x1.886e6037841edp-1"), float.fromhex("0x1.88e9c2c1b9ff8p-2")),
    (float.fromhex("0x1.767dcf5534862p-1"), float.fromhex("0x1.ce0a44eb17bccp-2")),
)
_LOG_POLY = (
    float.fromhex("0x1.27616c9496e0bp-2"),
    float.fromhex("-0x1.71969a075c67ap-2"),
    float.fromhex("0x1.ec70a6ca7baddp-2"),
    float.fromhex("-0x1.7154748bef6c8p-1"),
    float.fromhex("0x1.71547652ab82bp0"),
)
_EXP_POLY = (
    float.fromhex("0x1.c6af84b912394p-5"),
    float.fromhex("0x1.ebfce50fac4f3p-3"),
    float.fromhex("0x1.62e42ff0c52d6p-1"),
)
# Packed 2**(j/32) with the j contribution to its exponent removed.
_EXP_BITS = (
    0x3FF0000000000000,
    0x3FEFD9B0D3158574,
    0x3FEFB5586CF9890F,
    0x3FEF9301D0125B51,
    0x3FEF72B83C7D517B,
    0x3FEF54873168B9AA,
    0x3FEF387A6E756238,
    0x3FEF1E9DF51FDEE1,
    0x3FEF06FE0A31B715,
    0x3FEEF1A7373AA9CB,
    0x3FEEDEA64C123422,
    0x3FEECE086061892D,
    0x3FEEBFDAD5362A27,
    0x3FEEB42B569D4F82,
    0x3FEEAB07DD485429,
    0x3FEEA47EB03A5585,
    0x3FEEA09E667F3BCD,
    0x3FEE9F75E8EC5F74,
    0x3FEEA11473EB0187,
    0x3FEEA589994CCE13,
    0x3FEEACE5422AA0DB,
    0x3FEEB737B0CDC5E5,
    0x3FEEC49182A3F090,
    0x3FEED503B23E255D,
    0x3FEEE89F995AD3AD,
    0x3FEEFF76F2FB5E47,
    0x3FEF199BDD85529C,
    0x3FEF3720DCEF9069,
    0x3FEF5818DCFBA487,
    0x3FEF7C97337B9B5F,
    0x3FEFA4AFA2A490DA,
    0x3FEFD0765B6E4540,
)


def pow_half_real(value: float) -> float:
    """Evaluate powf(value, 0.5) for nonnegative REAL, as in PODS.for."""
    return pow_real(value, 0.5)


def pow_real(value: float, power: float) -> float:
    """PODS.for raises nonnegative stress factors to 0.5 and 1.3."""
    value = single(value)
    if value < 0.0:
        raise ValueError("negative PODCOMP discriminant")
    if value == 0.0:
        return 0.0
    if not isfinite(value):
        return value

    # Normalize first so that a subnormal has an explicit leading bit.
    offset = 0
    if value < 2.0**-126:
        value = ldexp(value, 23)
        offset = -23
    bits = _BITS.unpack(_FLOAT.pack(value))[0]
    shifted = bits - 0x3F330000
    exponent = shifted >> 23
    reciprocal, logarithm = _LOG2[(shifted >> 19) & 15]
    residual = ldexp(value, -exponent) * reciprocal - 1.0
    square = residual * residual
    a, b, c, d, e = _LOG_POLY
    upper = (a * residual + b) * (square * square)
    lower = (c * residual + d) * square + (e * residual + (logarithm + (exponent + offset)))
    return _exp2_real((upper + lower) * single(power))


_EXP_MAX = float.fromhex("0x1.62e42ep6")
_EXP_MIN = float.fromhex("0x1.9fe368p6")
_LOG2_E = float.fromhex("0x1.71547652b82fep+0")


def exp_real(value: float) -> float:
    """Evaluate expf for the REAL exponential responses in DEMAND and NUPTAK."""
    value = single(value)
    if isnan(value):
        return value
    if value > _EXP_MAX:
        return float("inf")
    if value < -_EXP_MIN:
        return 0.0
    return _exp2_real(value * _LOG2_E)


_exp_python = exp_real
if native is not None:
    exp_real = native.exp_real


def _exp2_real(logarithm: float) -> float:
    # Use nearest-even range reduction. All polynomial operations use
    # binary64, with a separate rounding at each multiplication and addition.
    index = round(logarithm * 32)
    z = logarithm - index / 32
    scale = _DOUBLE.unpack(_WORD.pack(_EXP_BITS[index % 32] + (index << 47)))[0]
    a, b, c = _EXP_POLY
    correction = (a * z + b) * (z * z) + (c * z + 1.0)
    return single(scale * correction)
