"""Single-precision utility functions, with results from Utilities/UTILS.for."""

import pytest

from cropsimpy.core.fortran import single
from cropsimpy.crops.utils import curv_real, tabex_real


@pytest.mark.parametrize(
    "x,expected", [(1.45, 1.47221899), (6.7, 9.71919060), (-0.57, -5.19693565)]
)
def test_tabex_real_interpolates_and_extends(x, expected):
    xs = [0, 1.31, 1.95, 4.51]
    ys = [0, 1.01, 3.123, 6.678]
    assert tabex_real(ys, xs, x, 3) == single(expected)


@pytest.mark.parametrize(
    "kind,x,expected",
    [
        ("QDR", 2.67, 0.721921802),
        ("QDR", 7.91, 0.411033273),
        ("lin", 2.67, 0.472668827),
        ("LIN", 7.91, 0.232558310),
        ("LIN", 4.31, 1.0),
        ("QDR", 6.92, 1.0),
        ("QDR", 8.21, 0.0),
        ("NON", 9.0, 1.0),
    ],
)
def test_curv_real_shoulders(kind, x, expected):
    assert curv_real(kind, 1.2, 4.31, 6.92, 8.21, x) == single(expected)


def test_curv_real_inverse_linear():
    assert curv_real("INL", 1.2, 4.31, 6.92, 0.74, 5.23) == single(0.908352494)
    assert curv_real("INL", 1.2, 4.31, 6.92, 0.74, 6.92) == single(0.74)
