"""CERES-Sorghum keeps its growth stage through the runs of a session (``ISTAGE``).

``SG_CERES`` sets ``ISTAGE`` to 7 on the planting day and ``SG_PHASEI`` moves it on from there;
no ``SEASINIT`` sets it (``MZ_PHENOL`` and ``RI_PHENOL`` set theirs). A season that ends in
phase 2, before the panicle initiation, leaves a 2 to the next run. ``LAND`` calls the crop
model for its outputs every day, also before the planting day, and ``SG_OPHARV`` marks the
phase of ``ISTAGE`` as active: ``OPSTRESS`` sums the days from the start of the simulation to
the planting day of the next run in phase 2, for ``EnvSum.OUT`` and for the table of the
phases of ``OVERVIEW.OUT``.

The values are those of DSSAT-CSM 4.8.6.4 for ``ITSA1415.SGX`` with ``PBASE`` = 11.0 and
``PSAT`` = 13.5 in every line of ``SGCER048.CUL``: no treatment reaches the panicle initiation,
and every run ends when the weather does (2015-357). The simulation starts on 2014-121 and
the crop is planted on 2014-174: 53 days that the runs after the first sum in phase 2.
"""

from datetime import datetime

import pytest
from conftest import INPUTS, arguments

from cropsimpy.core.session import Session
from cropsimpy.crops.summary import env_summary_text

WEATHER = ("SMKO1401.WTH", "SMKO1501.WTH")
CODES = ["NDCH2", "TMIN2", "TAVG2", "TMAX2", "SRAD2", "PRCP2", "PETP2", "ETCP2", "ESCP2",
         "EPCP2", "WSGA2", "NSTA2"]  # fmt: skip
# The phase 2 of EnvSum.OUT (End Juvenil-Panicle Ini), as DSSAT writes it.
ENVSUM = {
    # dscsm048 SGCER048 A ITSA1415.SGX: the runs 1, 2 and 3
    "first": ["522", "19.4", "28.2", "37.0", "18.5", "2003.8", "2977.8", "1285.8", "388.7",
              "897.0", "0.41", "0.05"],
    "second": ["580", "19.8", "28.3", "36.9", "18.6", "2392.6", "3354.3", "1645.0", "705.1",
               "939.9", "0.37", "0.00"],
    "third": ["580", "19.8", "28.3", "36.9", "18.6", "2392.6", "3354.5", "1645.0", "706.1",
              "938.9", "0.37", "0.00"],
}  # fmt: skip
# The same phase in the table of OVERVIEW.OUT
OVERVIEW = {
    "first": (
        " End Juvenil-Panicle Ini  522  37.0  19.4  28.2  18.5  11.96  400.3   2004   1286"
        "   2978    0    0  508  479  407  146  0.400  0.412  0.017  0.052  0.000  0.000"
    ),
    "second": (
        " End Juvenil-Panicle Ini  580  36.9  19.8  28.3  18.6  12.03  400.1   2393   1645"
        "   3354    0    0  563  529  449  172  0.365  0.373  0.000  0.000  0.000  0.000"
    ),
}
# Treatment 2 alone (dscsm048 SGCER048 C ITSA1415.SGX 2): its 527 days, without the 53
ALONE = ["527", "19.4", "28.2", "36.9", "18.5", "2009.9", "3015.1", "1436.9", "496.9",
         "939.9", "0.41", "0.00"]  # fmt: skip


def run(session, treatment):
    kw = arguments(INPUTS / "ITSA1415.SGX", treatment, WEATHER, "CERES-SG.SOL", "SGCER048")
    kw["cultivar"].coefficients.update(PBASE=11.0, PSAT=13.5)
    (result,) = session.run(**kw)
    assert result.summary["MDAT"] == -99
    assert result.summary["HDAT"] == 2015357
    return result


def phase_2(*results):
    """The values of phase 2 in ``EnvSum.OUT``, as written, of the last of some runs.

    The file has its headings once, before the line of the first run with the crop.
    """
    lines = [
        line
        for result in results
        for line in env_summary_text(result.env_summary, datetime.now()).splitlines()
    ]
    (head,) = [line for line in lines if line.startswith("@")]
    values = dict(zip(head[1:].split(), lines[-1].split(), strict=True))
    return [values[code] for code in CODES]


def phase_2_of_overview(result):
    (line,) = [x for x in result.overview.splitlines() if x.startswith(" End Juvenil-Panicle")]
    return line.rstrip()


def test_a_season_that_ends_in_phase_2_counts_the_days_to_the_next_planting_in_it():
    session = Session("A")
    first, second, third = (run(session, treatment) for treatment in (1, 2, 3))
    assert phase_2(first) == ENVSUM["first"]
    assert phase_2(first, second) == ENVSUM["second"]
    assert phase_2(first, second, third) == ENVSUM["third"]
    assert phase_2_of_overview(first) == OVERVIEW["first"]
    assert phase_2_of_overview(second) == OVERVIEW["second"]


@pytest.mark.parametrize(("treatment", "expected"), [(1, ENVSUM["first"]), (2, ALONE)])
def test_the_first_run_of_a_session_counts_no_day_before_planting(treatment, expected):
    assert phase_2(run(Session("C"), treatment)) == expected
