"""The optional compiled primitives preserve Python's REAL arithmetic and the model API."""

import math
import os
import random
import re
import struct
import subprocess
import sys
from array import array
from pathlib import Path

import pytest

from cropsimpy.core import acceleration, fortran, precision
from cropsimpy.core.precision import rounded as r32
from cropsimpy.crops import utils
from cropsimpy.crops.crgro import _power


def test_bindings_follow_the_installed_wheel():
    native = acceleration.native
    assert acceleration.ENABLED is (native is not None)
    if native is None:
        assert fortran.single is fortran._single_python
        assert _power.exp_real is _power._exp_python
        assert utils.tabex_real is utils._tabex_python
    else:
        assert fortran.single is native.single
        assert _power.exp_real is native.exp_real
        assert utils.tabex_real is native.tabex_real
        for field in (0, True, "MZ", None, [1.0]):
            assert native.rounded(field) is field
        assert native.rounded(2.1) == fortran._single_python(2.1)


def test_disable_before_import():
    code = """
from cropsimpy.core import acceleration, fortran
from cropsimpy.crops import utils
from cropsimpy.crops.crgro import _power
assert not acceleration.ENABLED
assert fortran.single is fortran._single_python
assert utils.tabex_real is utils._tabex_python
assert _power.exp_real is _power._exp_python
"""
    subprocess.run(
        [sys.executable, "-c", code],
        env={**os.environ, "CROPSIMPY_DISABLE_NATIVE": "1"},
        check=True,
    )


def test_arm_table_in_the_extension_tracks_the_reference():
    header = Path(__file__).resolve().parents[1] / "native" / "coeff.h"
    text = header.read_text(encoding="utf-8")
    bits = re.findall(r"UINT64_C\((0x[\da-f]+)\)", text)
    poly = text.split("exp_poly[3] = {")[1].split("}")[0]
    assert tuple(int(v, 16) for v in bits) == tuple(_power._EXP_BITS)
    assert tuple(float(v) for v in poly.split(",") if v.strip()) == tuple(_power._EXP_POLY)


def _bits(value):
    return struct.pack(">d", value)


def test_rounding_and_exponential_match_by_bits(monkeypatch):
    rng = random.Random(4864)
    values = [
        0,
        -0.0,
        1.0 + 2**-24,
        1.0 + 3 * 2**-24,
        2**-150,
        -(2**-150),
        1e90,
        -1e90,
        math.inf,
        -math.inf,
        _power._EXP_MAX,
        -_power._EXP_MIN,
    ]
    values.extend(rng.uniform(-120, 95) for _ in range(5000))
    # Keep the oracle independent of the installed wheel's conversion function.
    monkeypatch.setattr(_power, "single", fortran._single_python)
    for value in values:
        assert _bits(fortran.single(value=value)) == _bits(fortran._single_python(value))
        assert _bits(_power.exp_real(value=value)) == _bits(_power._exp_python(value))
    for function in (fortran.single, _power.exp_real):
        assert math.isnan(function(math.nan))
        with pytest.raises(TypeError):
            function(1.0, value=2.0)
        with pytest.raises(TypeError):
            function(wrong=1.0)
        with pytest.raises(TypeError):
            function()


@pytest.mark.parametrize("sequence", [list, tuple, lambda a: array("d", a)])
def test_tabex_matches_on_breakpoints_extrapolation_and_general_sequences(sequence, monkeypatch):
    xs = sequence([0.0, -1.5, 0.6, 2.5, 3.0])
    ys = sequence([0.0, -2.0, 1.3, 2.5, 8.1])
    monkeypatch.setattr(utils, "single", fortran._single_python)
    for x in (-3.0, -1.5, 0.59999999, 0.6, 0.6000001, 1, 2.51, 3.0, 7.0):
        expected = utils._tabex_python(ys, xs, x, 4)
        assert _bits(utils.tabex_real(ys, xs, x, 4)) == _bits(expected)
        assert _bits(utils.tabex_real(ys, xs, dummy=x, k=4)) == _bits(expected)
    with pytest.raises(ZeroDivisionError):
        utils.tabex_real(ys, [0.0, 1.0, 1.0], 0.0, 2)
    with pytest.raises(IndexError):
        utils.tabex_real(ys, xs, 100.0, 5)


def test_real_kernel_retains_integer_fields_and_source_free_fallback(monkeypatch):
    from test_soil_kernel import _flux

    original = _flux.__wrapped__
    token = precision._use_real.set(True)
    try:
        kernel = precision._native_kernel(original, real=True)
        assert kernel(0.7, 2.3, power=3) == original(0.7, 2.3, power=3)
        assert (kernel is not original) == acceleration.ENABLED

        def unavailable(method):
            raise OSError("no Python source")

        monkeypatch.setattr("inspect.getsourcelines", unavailable)
        assert precision._native_kernel(original, real=True) is original
    finally:
        precision._use_real.reset(token)


@precision.soil_kernel
def _layer_math(a, b):
    return (
        r32(r32(a) + r32(b)),
        r32(r32(a) - r32(b)),
        r32(r32(a) * r32(b)),
        r32(r32(a) / r32(b)),
        r32(r32(r32(a) * r32(b)) - r32(1.00000003)),
    )


def test_real_layer_expressions_round_operands_and_result(monkeypatch):
    monkeypatch.setattr(precision, "crop_real", lambda: True)
    pairs = [(1.0 + 2**-25, 1.0 - 2**-26), (7, 3), (True, 2), (1.0, 3), (-0.0, -1.0)]
    rng = random.Random(48)
    pairs.extend((rng.random(), rng.random()) for _ in range(2000))
    for a, b in pairs:
        expected = _layer_math.__wrapped__(a, b)
        actual = _layer_math(a, b)
        assert tuple(map(_bits, actual)) == tuple(map(_bits, expected))
        assert tuple(map(type, actual)) == tuple(map(type, expected))
    with pytest.raises(ZeroDivisionError):
        _layer_math(1.0, 1e-90)


def test_soil_power_and_daycent_diffusion_follow_portable_real(monkeypatch):
    from types import SimpleNamespace

    from cropsimpy.soil import ghg

    rng = random.Random(4864)
    monkeypatch.setattr(precision, "crop_real", lambda: True)
    cases = [(2.0**-140, 0.5), (-0.0, 0.5), (0.1, 20.5), (1e10, -5.9)]
    cases.extend((2 ** rng.uniform(-140, 120), rng.uniform(-4, 4)) for _ in range(5000))
    for x, exponent in cases:
        assert _bits(precision.power(x, exponent)) == _bits(_power.pow_real(x, exponent))
    # Even with positive DUL, REAL porosity minus DUL can round to 1.
    # Defer to the portable denominator check in a degenerate layer.
    singular = SimpleNamespace(nlayr=1, dul=[0.0, 1.0e-8], poros=[0.0, 1.0])
    with pytest.raises(ZeroDivisionError):
        ghg.daycent_diffusivity([0.0, 0.0], singular)
    samples = []
    for _ in range(150):
        limits = [0.0] + [rng.uniform(0.1, 0.45) for _ in range(20)]
        poros = [0.0] + [rng.uniform(0.46, 0.7) for _ in range(20)]
        water = [0.0] + [rng.uniform(0, poros[i]) for i in range(1, 21)]
        water[1:4] = [0.0, limits[2], poros[3]]
        soil = SimpleNamespace(nlayr=20, dul=limits, poros=poros)
        samples.append((soil, water, ghg.daycent_diffusivity(water, soil)))
    monkeypatch.setattr(ghg, "native", None)
    monkeypatch.setattr(precision, "_accelerator", None)
    for soil, water, result in samples:
        assert result == ghg.daycent_diffusivity.__wrapped__(water, soil)


def test_century_transfers_and_cancellation_follow_portable_real(monkeypatch):
    from cropsimpy.soil.century import decomposition as dec

    monkeypatch.setattr(precision, "crop_real", lambda: True)
    rng = random.Random(1234)
    flow = acceleration.native.eflow_real if acceleration.ENABLED else dec.eflow_c
    for i in range(3000):
        pool = rng.uniform(0.1, 10000.0)
        ratio = [1.0e-7, 1.0e-6, 10.0, 50.0][i % 4]
        args = (pool, pool / 30, ratio, rng.random(), -99.0 if i % 2 else rng.random())
        assert flow(*args) == dec.eflow_c.__wrapped__(*args)
        terms = (pool, rng.random(), -pool, 1.0e-6)
        assert dec._ssum(*terms) == dec._ssum_python(*terms)
