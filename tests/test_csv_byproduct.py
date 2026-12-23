"""The by-product harvested in ``summary.csv`` (``FMOPT = C``) against DSSAT-CSM v4.8.6.4.

A crop model sends ``OPSUM`` a tenth of the by-product that it harvested, and ``OPSUM`` writes
ten times what it holds, to ``Summary.OUT`` and to ``summary.csv`` alike
(``NINT(BWAH * 10.0)``). The experiments of DSSAT harvest no by-product but for a few:
``GAGR0201`` harvests all of it (``HBPC = 100``). ``gagr0201_csv_summary`` keeps that
experiment with ``FMOPT = C`` and the ``summary.csv`` that ``dscsm048 A GAGR0201.MZX`` wrote
for its six treatments.
"""

from conftest import DATA, INPUTS
from test_runs import genotype

from cropsimpy.core.outputs import default_outputs
from cropsimpy.core.session import simulate_treatments
from cropsimpy.io.csvout import write_csv
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.weather import Weather

CASE = DATA / "gagr0201_csv_summary"
# The values that CsvOutSumOpsum writes with all the digits of a REAL, compared as numbers
REALS = {
    "HWUM", "H#UM", "HIAM", "LAIX", "EYLDH", "N2OEM", "CO2EM", "CH4EM", "DMPPM", "DMPEM",
    "DMPTM", "DMPIM", "YPPM", "YPEM", "YPTM", "YPIM", "DPNAM", "DPNUM", "YPNAM", "YPNUM", "TMAXA",
    "TMINA", "SRADA", "DAYLA", "CO2A", "PRCP", "ETCP", "ESCP", "EPCP",
}  # fmt: skip


def test_summary_csv_has_the_byproduct_harvested_once_times_ten():
    results = simulate_treatments(
        Experiment.from_filex(CASE / "GAGR0201.MZX"),
        weather=Weather.from_wth(INPUTS / "GAGR9626.WTH"),
        soil=Soil.from_sol(INPUTS / "MZ.SOL", "IBMZ910114"),
        genotypes={"MZ": genotype("MZCER048", "IB0071")},
        outputs=default_outputs() | {"summary.csv"},
    )
    expected = (CASE / "summary.csv").read_text(encoding="latin-1").splitlines()
    produced = write_csv(results, "summary.csv").splitlines()
    assert produced[0] == expected[0] and len(produced) == len(expected) == 7
    header = expected[0].split(",")
    byproduct = []
    for line, mine in zip(expected[1:], produced[1:]):
        printed, written = dict(zip(header, line.split(","))), dict(zip(header, mine.split(",")))
        assert len(printed) == len(written) == len(header)
        for code, text in printed.items():
            if code in REALS:
                assert float(written[code]) == float(text), (printed["TRNO"], code)
            else:
                assert written[code].strip() == text.strip(), (printed["TRNO"], code)
        byproduct.append(printed["BWAH"])
    # All the by-product is harvested: about the tops, which have no grain yet
    assert byproduct == ["1165", "1616", "1239", "1717", "1275", "1776"]
    # ... and the value of the summary is the one of Summary.OUT, which is not multiplied again
    assert [round(result.summary["BWAH"]) for result in results] == [int(x) for x in byproduct]
