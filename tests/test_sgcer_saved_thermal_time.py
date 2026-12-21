"""CERES-Sorghum keeps its thermal time through the runs of a session (``CUMDTT``).

``SG_PHASEI`` sets ``CUMDTT`` to zero at germination and at maturity, and no ``SEASINIT`` does.
A season that ends before maturity leaves its thermal time to the next run, where ``SG_ROOTGR``
reads it from the planting day to germination: over 275 degree days the roots deepen at twice
the rate.

The values are those of DSSAT-CSM 4.8.6.4 for ``ITSA1415.SGX`` with ``PBASE`` = 11.0 and
``PSAT`` = 13.5 in every line of ``SGCER048.CUL``: no treatment reaches anthesis, and every run
ends when the weather does (2015-357).
"""

import pytest
from conftest import INPUTS, arguments

from cropsimpy.core.session import Session

WEATHER = ("SMKO1401.WTH", "SMKO1501.WTH")
# RDPD of the first lines of PlantGro.OUT, as DSSAT writes it (F7.2)
FIRST_RUN = ["0.04", "0.06", "0.11", "0.16", "0.21"]
LATER_RUN = ["0.06", "0.07", "0.12", "0.17", "0.21"]


def run(session, treatment):
    kw = arguments(INPUTS / "ITSA1415.SGX", treatment, WEATHER, "CERES-SG.SOL", "SGCER048")
    kw["cultivar"].coefficients.update(PBASE=11.0, PSAT=13.5)
    (result,) = session.run(**kw)
    assert result.summary["MDAT"] == -99
    assert result.summary["HDAT"] == 2015357
    assert len(result.daily) == 549
    return [f"{row['RDPD']:.2f}" for row in result.daily[:5]]


def test_a_season_without_maturity_leaves_its_thermal_time_to_the_next_run():
    # dscsm048 SGCER048 A ITSA1415.SGX
    session = Session("A")
    assert run(session, 1) == FIRST_RUN
    assert run(session, 2) == LATER_RUN
    assert run(session, 3) == LATER_RUN


@pytest.mark.parametrize("treatment", [1, 2])
def test_the_first_run_of_a_session_starts_without_thermal_time(treatment):
    # dscsm048 SGCER048 C ITSA1415.SGX 2
    assert run(Session("C"), treatment) == FIRST_RUN
