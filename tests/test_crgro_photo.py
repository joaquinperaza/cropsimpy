"""Canopy photosynthesis compared with DSSAT-CSM 4.8.6.4 PHOTO.for.

Reference values are REAL outputs from gfortran (-O0 -ffp-contract=off).
PHOTO, CURV and TABEX are the original routines. A PHOTIP stub supplies
the SBGRO048.SPE coefficients, Williams IB0010 (SD-PM 32.20, LFMAX 0.97)
and a row spacing of 0.45 m. Each run calls RUNINIT, SEASINIT and RATE
in the order below. The Python side goes through the genotype reader.
"""

import pytest
from conftest import INPUTS

from cropsimpy.crops.crgro.inputs import growth_inputs
from cropsimpy.crops.crgro.photo import CanopyPhotosynthesis
from cropsimpy.crops.crgro.state import State
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Planting

# DAS, BETN, CO2, DXR57, EXCESS, OZON7, PAR, PStres1, RNITP, SLAAD, SWFAC, TDAY, XHLAI, XPOD
DAYS = [
    (54, 0.07, 410, 0.00, 1.00,  15, 39.8, 1.00, 4.900, 300.00, 1.00000, 24.0, 3.20, 0.00),
    (60, 0.55, 389, 0.07, 0.86,  41, 31.2, 0.73, 5.200,   0.00, 0.63000, 17.2, 2.30, 0.35),
    (61, 0.09, 413, 0.12, 0.87,  72, 43.2, 0.91, 4.400, 315.43, 0.74000, 37.1, 2.92, 0.43),
    (62, 0.067,391, 0.23, 0.93,  15, 36.4, 0.69, 3.163, 286.20, 0.45000, 29.0, 3.20, 0.78),
    (63, 0.09, 412, 0.33, 1.00,  10, 25.0, 1.00, 4.900, 325.00, 1.00000, 25.0, 3.20, 0.90),
    (64, 0.07, 410, 0.43, 1.00, 120, 39.8, 1.00, 4.900, 300.00, 0.00010, 24.0, 3.20, 0.95),
    (65, 0.07, 410, 0.53, 1.00, 120, 39.8, 1.00, 4.900, 300.00, 0.00009, 24.0, 3.20, 0.95),
    (66, 0.07, 410, 0.63, 1.00, 120, 39.8, 1.00, 4.900, 300.00, 0.00000, 24.0, 3.20, 0.95),
    (67, 0.09, 412, 0.75, 1.00,  10, 25.0, 1.00, 4.900, 325.00, 1.00000, 25.0, 3.20, 0.90),
]  # fmt: skip


@pytest.fixture
def coefficients():
    cultivar = Cultivar.from_cul(INPUTS / "SBGRO048.CUL", "IB0010")
    ecotype = Ecotype.from_eco(INPUTS / "SBGRO048.ECO", cultivar.eco)
    species = Species.from_spe(INPUTS / "SBGRO048.SPE")
    planting = Planting(level=1, ppop=32.0, pldp=3.0, plrs=45.0, plme="S")
    return growth_inputs(cultivar, ecotype, species, planting=planting)["photo"]


def check_rates(coefficients, iswdis, expected):
    photo = CanopyPhotosynthesis(**coefficients)
    s = State(iswdis=iswdis, foz1=1.7, obase=25.0, kcan=0.67, kc_slope=0.10, nr5=60)
    for day, reference in zip(DAYS[: len(expected)], expected, strict=True):
        (
            s.das, s.betn, s.co2, s.dxr57, s.excess, s.ozon7, s.par, s.pstres1,
            s.rnitp, s.slaad, s.swfac, s.tday, s.xhlai, s.xpod,
        ) = day  # fmt: skip
        photo.rate(s, slpf=0.94)
        assert (s.agefac, s.pg) == reference, s.das


def test_canopy_photosynthesis_across_r5(coefficients):
    # At DAS 60 AGEFAC exceeds one and SLAAD is zero. Stress only accumulates
    # after R5. On days 64 and 65 the ozone interaction changes at REAL(1e-4).
    # Days 63 and 67 have the same conditions but different cumulative stress.
    check_rates(
        coefficients,
        "O",
        [
            (1.0, 33.45095443725586),
            (1.0214285850524902, 8.443893432617188),
            (0.932539701461792, 5.926107883453369),
            (0.5951135754585266, 9.03123950958252),
            (1.0, 24.322887420654297),
            (1.0, 0.0),
            (1.0, 0.002981863683089614),
            (1.0, 0.0),
            (1.0, 23.980253219604492),
        ],
    )


def test_canopy_without_ozone_or_lfmax_scaling(coefficients):
    coefficients["pgref"] = 0.0
    check_rates(
        coefficients,
        "N",
        [
            (1.0, 34.27386474609375),
            (1.0214285850524902, 8.651618003845215),
            (0.932539701461792, 14.547165870666504),
        ],
    )
