"""OM_Place in the IUAM9001 and OHWO9001 residue treatments."""

from datetime import date

import pytest

from cropsimpy.management.experiment import Residue, ResidueApplication
from cropsimpy.management.residue import OmPlace


@pytest.mark.parametrize(
    "date_applied, yrdoy, depth, thickness, mass, nitrogen",
    [
        (
            date(1990, 5, 8),
            1990128,
            25.0,
            [5.0, 10.0, 2.0, 12.0],
            [800.0, 1600.0, 320.0, 1280.0],
            [4.240000247955322, 8.480000495910645, 1.6959999799728394, 6.783999919891357],
        ),
        (
            date(1990, 4, 30),
            1990120,
            15.0,
            [5.0, 10.0, 10.0],
            [1333.3333740234375, 2666.666748046875, 0.0],
            [7.066667079925537, 14.133334159851074, 0.0],
        ),
    ],
)
def test_incorporation_real(date_applied, yrdoy, depth, thickness, mass, nitrogen):
    application = ResidueApplication(
        rdate=date_applied, ramt=4000.0, resn=0.53, rcod="IB001", rdep=depth
    )
    management = OmPlace(Residue(1, [application]), None, "R", yrdoy, "Y")
    layers = len(thickness)
    data = management.rate(yrdoy, yrdoy, layers, [0.0, *thickness], real=True)
    assert data.cumresn == 21.200000762939453
    assert data.reswt[: layers + 1] == [0.0, *mass]
    assert data.rese[: layers + 1] == [0.0, *nitrogen]
