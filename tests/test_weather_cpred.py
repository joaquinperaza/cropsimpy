"""The cumulative precipitation of ``Weather.OUT`` (CPRED) is a REAL sum, as in ``WEATHR``.

``weathr.for`` adds the rain of the day to ``WEATHER % CPRED`` in single precision and
``OPWEATH`` writes the sum with one decimal (``F6.1``). The weather files of the guar
experiments of New Mexico give the rain with two decimals, so the exact sum often ends in half
a unit of the printed decimal: on day 249 of 2014 of ``CLNM1401`` it is 60.95, the REAL sum is
60.94999694824219 and DSSAT-CSM v4.8.6.4 writes ``60.9``.

A sum kept in binary64 stays within half a unit of the printed value, which the tolerance of
the other comparisons accepts, and would be written ``61.0``. These tests write the value as
the Fortran does and compare the text of every day.
"""

import zipfile
from decimal import ROUND_HALF_EVEN, Decimal

import pytest
from conftest import DATA, INPUTS
from reference.validate_soybean import Inputs, read_reference

from cropsimpy.core.fortran import single
from cropsimpy.management import Experiment

CASES = DATA / "crgro"
DRIVERS = INPUTS / "crgro"


def written(value: float) -> str:
    """A REAL as ``F6.1`` writes it: its exact value, with an exact half to the even digit.

    gfortran writes 358.25 as ``358.2`` and 0.75 as ``0.8``; a REAL sum is seldom an exact
    half, which is why the sum of the Fortran falls on one side of it.
    """
    return str(Decimal(value).quantize(Decimal("0.1"), rounding=ROUND_HALF_EVEN))


@pytest.mark.parametrize(("crop", "name"), [("GY", "CLNM1401")])
def test_the_cumulative_rain_is_written_as_dssat_writes_it(crop, name):
    folder = CASES / crop / name
    filex = folder / f"{name}.{crop}X"
    experiment = Experiment.from_filex(filex)
    inputs = Inputs(DRIVERS, INPUTS, crop)
    inputs.start_experiment(filex)
    with zipfile.ZipFile(CASES / crop / "reports.zip") as archive:
        reference = read_reference(folder, zipfile.Path(archive) / name)
    days = halves = 0
    for run, entry in enumerate(experiment.treatments, 1):
        result = inputs.run(experiment, entry.n)
        ours = {(row["YEAR"], row["DOY"]): row for row in result.weather}
        exact = 0.0
        for row in reference[run]["Weather"]:
            day = ours[(int(row["YEAR"]), int(row["DOY"]))]
            assert written(day["CPRED"]) == row["CPRED"], (entry.n, row["YEAR"], row["DOY"])
            assert day["CPRED"] == single(day["CPRED"])  # A REAL value
            days += 1
            # The same rain added in binary64, which is not what WEATHR does
            exact += day["PRED"]
            halves += written(exact) != row["CPRED"]
    assert days > 400
    # The experiment reaches the days on which only the REAL sum is written as in DSSAT.
    assert halves > 0
