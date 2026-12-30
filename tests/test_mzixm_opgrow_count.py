"""The days that ``MZ_OPGROW`` counts since its last line go on from one run to the next.

``MZ_OPGROW`` divides the stresses of the day by ``COUNT``, the days since its last line, and
no season sets ``COUNT`` back to zero. IXIM never sets ``KSTRES``, so ``KSTD`` is one over that
count: it shows the days that the season before left after its last line.

The values are those of DSSAT-CSM 4.8.6.4 for ``GAGR0201.MZX`` with ``MZIXM048``, the corrected
ecotype file and ``FROPT`` = 5 in its simulation controls: every season prints nine lines, the
last one four days before the season ends.
"""

import pytest
from test_mzixm import inputs

from cropsimpy.core.session import Session

DAS = [30, 35, 40, 45, 50, 55, 60, 65, 70]
# KSTD of PlantGro.OUT, as DSSAT writes it (F7.3)
FIRST_RUN = ["1.000"] + ["0.200"] * 8
LATER_RUN = ["0.200"] * 9


def run(session, treatment):
    kw = inputs("GAGR0201", treatment)
    for controls in kw["experiment"].simulation_controls:
        controls.outputs.fropt = 5
    (result,) = session.run(**kw)
    assert [row["DAS"] for row in result.daily] == DAS
    return [f"{row['KSTD']:.3f}" for row in result.daily]


def test_the_first_line_of_a_season_counts_the_days_left_by_the_season_before():
    # dscsm048 MZIXM048 A GAGR0201.MZX
    session = Session("A")
    assert run(session, 1) == FIRST_RUN
    for treatment in range(2, 7):
        assert run(session, treatment) == LATER_RUN, treatment


@pytest.mark.parametrize("treatment", [1, 2])
def test_the_first_run_of_a_session_starts_the_count(treatment):
    # dscsm048 MZIXM048 C GAGR0201.MZX 2
    assert run(Session("C"), treatment) == FIRST_RUN
