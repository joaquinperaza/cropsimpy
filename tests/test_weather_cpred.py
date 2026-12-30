"""The rain of ``Weather.OUT`` (PRED) and its sum (CPRED) are REAL values, as in ``WEATHR``.

``IPWTH`` reads the rain of the day into a REAL, ``weathr.for`` adds it to
``WEATHER % CPRED`` in single precision and ``OPWEATH`` writes both with one decimal
(``F6.1``). The weather files of the guar experiments of New Mexico give the rain with two
decimals, so a value often ends in half a unit of the printed decimal:

- on day 266 of 2015 (``CLNM1501``) the rain is 41.15 mm, which is 41.150001525878906 as a
  REAL, and DSSAT-CSM v4.8.6.4 writes ``41.2`` (41.15 in binary64 is just below the half);
- on day 249 of 2014 (``CLNM1401``) the sum is 60.95, the REAL sum is 60.94999694824219 and
  DSSAT writes ``60.9``.

A value kept in binary64 stays within half a unit of the printed one, which the tolerance of
the other comparisons accepts, and would be written with another last digit. This test writes
the values as the Fortran does and compares the text of every day.
"""

import zipfile
from decimal import ROUND_HALF_EVEN, Decimal

from conftest import DATA, INPUTS
from reference.validate_soybean import Inputs, read_reference

from cropsimpy.core.fortran import single
from cropsimpy.management import Experiment

CASES = DATA / "crgro"
DRIVERS = INPUTS / "crgro"


def written(value: float) -> str:
    """A REAL as ``F6.1`` writes it: its exact value, with an exact half to the even digit.

    gfortran writes 358.25 as ``358.2`` and 0.75 as ``0.8``; a REAL read from two decimals or
    summed is seldom an exact half, which is why it falls on one side of it.
    """
    return str(Decimal(value).quantize(Decimal("0.1"), rounding=ROUND_HALF_EVEN))


def test_the_rain_and_its_sum_are_written_as_dssat_writes_them():
    crop = "GY"
    days = rains = sums = 0
    with zipfile.ZipFile(CASES / crop / "reports.zip") as archive:
        for name in ("CLNM1401", "CLNM1501"):
            folder = CASES / crop / name
            filex = folder / f"{name}.{crop}X"
            experiment = Experiment.from_filex(filex)
            inputs = Inputs(DRIVERS, INPUTS, crop)
            inputs.start_experiment(filex)
            reference = read_reference(folder, zipfile.Path(archive) / name)
            for run, entry in enumerate(experiment.treatments, 1):
                result = inputs.run(experiment, entry.n)
                ours = {(row["YEAR"], row["DOY"]): row for row in result.weather}
                exact = 0.0
                for row in reference[run]["Weather"]:
                    where = (name, entry.n, row["YEAR"], row["DOY"])
                    day = ours[(int(row["YEAR"]), int(row["DOY"]))]
                    assert written(day["PRED"]) == row["PRED"], where
                    assert written(day["CPRED"]) == row["CPRED"], where
                    # REAL values
                    assert day["PRED"] == single(day["PRED"])
                    assert day["CPRED"] == single(day["CPRED"])
                    days += 1
                    # The rain as the file gives it (two decimals) and its sum, in binary64:
                    # what WEATHR does not do.
                    given = float(f"{day['PRED']:.2f}")
                    exact += given
                    rains += written(given) != row["PRED"]
                    sums += written(exact) != row["CPRED"]
    assert days > 800
    # The experiments reach the days on which only the REAL values are written as in DSSAT.
    assert rains > 0
    assert sums > 0
