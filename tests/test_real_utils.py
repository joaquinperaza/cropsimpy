"""Single-precision utility functions, with results from Utilities/UTILS.for."""

from pathlib import Path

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


def test_all_curv_real_responses_match_the_dssat_grid():
    """Each ES16.8 result in the Fortran table round-trips to the original REAL."""
    table = Path(__file__).parent / "data" / "curv" / "CURV.txt"
    lines = table.read_text().splitlines()
    assert len(lines) == 15 * 26
    for line in lines:
        kind, *parameters, expected = line.split()
        args = [float(v) for v in parameters]
        for code in (kind, kind.lower()):
            assert curv_real(code, *args) == single(float(expected)), (code, args)


@pytest.mark.parametrize(
    "kind,args,expected",
    [
        # At coinciding limits SHO takes its first branch and INL its second.
        ("INL", (0, 10, 10, 0.78, 10), 0.78),
        ("SHO", (0, 10, 10, 0.78, 10), 1.0),
        ("LON", (0, 14.7, 10.25, 0.65, 12.31), 0.812022507),
        ("REV", (-3.2, 2.6, 10.7, 0.156, 2.6), 0.156),
        ("REV", (-3.2, 2.6, 10.7, 0.156, 10.7), 0.156),
        ("VOP", (1.2, 12.41, 1.7, 35.14, 21.2), 1.64091015),
        ("PWR", (0.326, 1.5905, 2.9, 0, -1.8), 0.0),
        ("PWR", (0.21, 0.0, 2.41, 0, -1.1), 0.506099999),
        ("Q10", (12.2, 2.75, 0, 0, 12.2), 2.75),
        ("Q10", (10, 1.35, -2, 0, 40), -10.8000002),
        ("LiN", (1.2, 4.31, 6.92, 8.21, 2.67), 1.0),
        ("XYZ", (1.2, 4.31, 6.92, 8.21, 2.67), 1.0),
    ],
)
def test_curv_real_boundaries(kind, args, expected):
    """Direct calls to CURV from DSSAT-CSM 4.8.6.4, Utilities/UTILS.for."""
    assert curv_real(kind, *args) == single(expected)
