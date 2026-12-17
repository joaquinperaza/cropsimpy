"""Shared soil arithmetic must stay local to the active LAND phase."""

import inspect
from types import SimpleNamespace

import pytest

from cropsimpy.core import precision
from cropsimpy.core.fortran import single
from cropsimpy.core.precision import land_precision, soil_kernel
from cropsimpy.core.precision import rounded as r32


@soil_kernel
def _flux(value, scale=2.0, *, power=2):
    return r32(r32(value) * scale), precision.power(value, power), single(value)


@land_precision
def _phase(land, calculate):
    return calculate()


def test_unscoped_specialization_preserves_unconditional_single_and_defaults():
    native = precision._native_kernel(_flux.__wrapped__)
    assert "r32" not in native.__code__.co_names
    value = 1.0 + 2.0**-25
    assert native(value) == _flux.__wrapped__(value) == (value * 2, value**2, 1.0)
    assert native(value, 3.0, power=3) == (value * 3, value**3, 1.0)


@pytest.mark.parametrize("crop", ["SB", "CN", "MZ", "WH", "BA", "FA"])
def test_nested_crop_phases_restore_the_correct_kernel(crop):
    def other():
        assert not precision.crop_real()
        assert _flux(value) == (value * 2, value**2, 1.0)
        raise ArithmeticError

    def active():
        assert _flux(value) == (2.0, 1.0, 1.0)
        with pytest.raises(ArithmeticError):
            _phase(SimpleNamespace(crop_code=""), other)
        assert _flux(value) == (2.0, 1.0, 1.0)

    value = 1.0 + 2.0**-25
    _phase(SimpleNamespace(crop_code=crop), active)
    assert not precision.crop_real()
    assert _flux(value) == (value * 2, value**2, 1.0)


def test_source_free_installation_keeps_original_arithmetic(monkeypatch):
    def unavailable(method):
        raise OSError("no source")

    monkeypatch.setattr(inspect, "getsourcelines", unavailable)
    original = _flux.__wrapped__
    assert precision._native_kernel(original) is original
    assert soil_kernel(original)(1.1) == original(1.1)
