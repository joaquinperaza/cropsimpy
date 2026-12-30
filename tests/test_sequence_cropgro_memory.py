"""CROPGRO keeps its variables while another crop model, or a fallow, runs in a sequence.

``CROPGRO`` saves its variables (``SAVE``) and DSSAT-CSM calls it only for the crops it
simulates, so what one of its crops leaves is still there when the next one starts, whatever ran
in between. The visible case is the respiration cost of the seed: ``GROW`` computes ``CPFSD1``
when a run starts (``RUNINIT``) with ``SDPROR``, which ``INCOMP`` only sets later, at the
start of the season. The soybean of a soybean and barley rotation therefore starts every year
with the ``SDPROR`` of the soybean of the year before, not with zero, and so does the soybean
that follows a fallow, for which CROPGRO skips its routines.

Without it the growth respiration (``GRAD`` of ``PlantC.OUT``) of every soybean after the
first is 0.4 % too high from the first seed on: 4.6453 instead of the 4.6273 g/m2/d that
DSSAT-CSM v4.8.6.4 writes on day 49 of 1968, and nothing else changes.

The references are two sequences of ``dscsm048 Q BATCH.v48`` at La Estanzuela from 1966, with
``NYERS = 3`` (see ``tests/data/README.md``); every value of ``PlantC.OUT`` is compared as
DSSAT writes it.
"""

from decimal import ROUND_HALF_EVEN, Decimal

import pytest
from conftest import DATA
from reference.validate_soybean import read_reference
from test_runs import genotype

from cropsimpy.core.session import simulate_sequence
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

SITE = DATA.parents[1] / "website" / "data"
CASES = DATA / "uyle66_sequence_cropgro"


def written(value: float, text: str) -> Decimal:
    """A value with the decimals of ``text``, as Fortran writes it (an exact half to even)."""
    digits = len(text.partition(".")[2])
    return Decimal(value).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_EVEN)


@pytest.mark.parametrize(
    "folder,filex,crops",
    [
        ("soybean_barley", "UYLE6607", ["SB", "BA", "SB", "BA", "SB", "BA", "SB"]),
        ("soybean_fallow", "UYLE6701", ["SB", "FA", "SB", "FA", "SB", "FA"]),
    ],
)
def test_a_soybean_starts_with_what_the_soybean_before_left(folder, filex, crops):
    experiment = Experiment.from_filex(CASES / folder / f"{filex}.SQX")
    weather = Weather.from_wth(*(SITE / f"UYLE{year}01.WTH" for year in range(66, 71)))
    weather.tav, weather.amp = 16.4, 12.5
    runs = simulate_sequence(
        experiment,
        weather=weather,
        soil=Soil.from_sol(SITE / "UY.SOL", "WI_PHUY047"),
        genotypes={
            "SB": genotype("SBGRO048", "IB0011"),
            "BA": genotype("BACER048", "IB0101"),
        },
        outputs={"Summary.OUT", "PlantC.OUT"},
    )
    assert [run.summary["CR"] for run in runs] == crops

    reference = read_reference(CASES / folder, None)
    assert sorted(reference) == list(range(1, len(crops) + 1))
    seasons = respirations = 0
    for number, (run, crop) in enumerate(zip(runs, crops, strict=True), 1):
        expected = reference[number].get("PlantC", [])
        if crop != "SB":
            assert not expected and not run.plant_c
            continue
        seasons += 1
        assert len(run.plant_c) == len(expected) > 80
        for day, row in zip(run.plant_c, expected, strict=True):
            where = (number, row["YEAR"], row["DOY"])
            assert (day["YEAR"], day["DOY"], day["DAS"]) == tuple(
                int(row[key]) for key in ("YEAR", "DOY", "DAS")
            )
            for column, text in row.items():
                assert written(day[column], text) == Decimal(text), (*where, column)
            respirations += float(row["GRAD"]) > 0.0
    assert seasons == crops.count("SB")
    assert respirations >= 50 * seasons
