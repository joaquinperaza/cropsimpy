"""The products that the evaluation of the CERES models rounds are single precision.

``MZ_OPHARV`` (and ``WH_OPHARV``, of NWheat) writes ``NINT(CANWAA*10)``, ``NINT(CANNAA*10)``
and ``NINT(WTNCAN*10.)`` in the simulated column of ``Evaluate.OUT`` and of the table of
``OVERVIEW.OUT``, and ``OPVIEW`` writes ``NINT(WTNCAN*10.)`` in the line of each growth
stage. Each product is a REAL. The single nearest to the exact product may be a half, which
``NINT`` rounds away from zero, when the exact product is just below it.

BRPI0202 with IXIM and automatic planting from the start of the simulation (window 2002-060 to
2002-105) has the case: the tops of treatment 1 weigh 568.3499755859375 g/m2 at anthesis,
ten times that is 5683.499755859375, the single nearest to it is 5683.5, and DSSAT-CSM writes
5684 kg/ha.

The reference is ``dscsm048 MZIXM048 A BRPI0202.MZX`` (DSSAT-CSM v4.8.6.4, with the ecotype
file of ``inputs/mzixm_corrected``; see ``tests/data/README.md``). Every value of
``Summary.OUT`` and of ``Evaluate.OUT`` of the eight treatments is compared as DSSAT writes it.
"""

from functools import cache

from conftest import DATA, as_written
from reference.validate_soybean import difference, read_reference
from test_mzixm import inputs

from cropsimpy.core.dates import from_yrdoy
from cropsimpy.core.fortran import nint, single
from cropsimpy.core.session import Session

CASE = DATA / "brpi0202_ixim_autoplant"
TREATMENTS = 8


@cache
def runs():
    session = Session("A")
    results = []
    for treatment in range(1, TREATMENTS + 1):
        kw = inputs("BRPI0202", treatment)
        experiment = kw["experiment"]
        controls = experiment.simulation_control(experiment.treatment(treatment).sm)
        controls.management.plant = "A"
        controls.planting.pfrst = from_yrdoy(2002060)
        controls.planting.plast = from_yrdoy(2002105)
        results.extend(session.run(**kw))
    return results, read_reference(CASE)


def test_the_product_is_rounded_as_a_real():
    canwaa = float.fromhex("0x1.1c2ccc0000000p+9")  # CANWAA of treatment 1, a REAL
    assert canwaa == single(canwaa) == 568.3499755859375
    assert canwaa * 10.0 == 5683.499755859375
    assert nint(canwaa * 10.0) == 5683
    assert single(canwaa * 10.0) == 5683.5
    assert nint(single(canwaa * 10.0)) == 5684


def test_the_tops_at_anthesis_are_those_of_dssat():
    results, reference = runs()
    assert reference[1]["Evaluate"]["CWAAS"] == "5684"
    assert reference[1]["Summary"]["PDAT"] == "2002060"
    first = results[0]
    assert first.summary["PDAT"] == 2002060
    assert first.evaluate["CWAAS"] == 5684
    (line,) = [x for x in first.overview.splitlines() if "Tops weight at anthesis" in x]
    assert line.split()[-2:] == ["5684", "-99"]


def test_every_value_of_the_evaluation_is_the_one_of_dssat():
    results, reference = runs()
    assert sorted(reference) == list(range(1, TREATMENTS + 1))
    compared = 0
    for number, run in enumerate(results, 1):
        for report, row in (("Summary", run.summary), ("Evaluate", run.evaluate)):
            for code, text in reference[number][report].items():
                value = row.get(code)
                assert difference(text, value, code)[0] == "match", (
                    number,
                    report,
                    code,
                    text,
                    value,
                )
                assert as_written(text, value), (number, report, code, text, value)
                compared += 1
    assert compared > 900
