"""Daily CENTURY balances from two DSSAT-CSM 4.8.6.004 sequences in Q mode.

Use the FileX, weather and batch settings from test_rotation_n_balance with
MESOM=P, VBOSE=D and FROPT=1 in both control blocks. The fixture joins the
named OUT columns by run, year, day and DAS, retaining the printed precision.
SoilCBal has no initialization row. A dash marks that row in the joined table.
"""

import csv
from pathlib import Path

import pytest
from test_runs import genotype

from cropsimpy.core.session import simulate_sequence
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

DATA = Path(__file__).parent / "data" / "uyle80_sequence"
SITE = Path(__file__).parents[1] / "website" / "data"
BALANCES = {
    "SoilWatBal": "soil_water_balance",
    "SoilCBal": "carbon_balance",
    "SoilNiBal": "inorganic_n_balance",
    "SoilNoBal": "organic_n_balance",
}


@pytest.mark.parametrize(
    "filex,crop,model", [("UYLE8001", "SB", "SBGRO048"), ("UYLE8002", "MZ", "MZCER048")]
)
def test_daily_balances_across_harvest_and_wheat_fertilization(filex, crop, model):
    experiment = Experiment.from_filex(DATA / (filex + ".SQX"))
    for control in experiment.simulation_controls:
        control.methods.mesom = "P"
        control.outputs.vbose = "D"
    weather = Weather.from_wth(SITE / "UYLE8001.WTH", SITE / "UYLE8101.WTH")
    weather.tav, weather.amp = 16.4, 12.5
    results = simulate_sequence(
        experiment,
        weather=weather,
        soil=Soil.from_sol(SITE / "UY.SOL", "WI_PHUY047"),
        genotypes={
            crop: genotype(model, experiment.cultivar(1).ingeno),
            "WH": genotype("WHCER048", "IB0488"),
        },
        outputs={name + ".OUT" for name in BALANCES},
    )
    with (DATA / "daily_balances.txt").open() as source:
        reference = [row for row in csv.DictReader(source, delimiter=" ") if row["FILEX"] == filex]
    assert len(results) == 2
    for run, result in enumerate(results, 1):
        days = [row for row in reference if int(row["RUN"]) == run]
        assert days and int(days[0]["DAS"]) == 0
        for report, attr in BALANCES.items():
            table = getattr(result, attr)["daily"]
            expected = days[1:] if report == "SoilCBal" else days
            columns = [key for key in days[0] if key.startswith(report + ".")]
            assert columns
            for ref, actual in zip(expected, table, strict=True):
                date = tuple(int(ref[k]) for k in ("YEAR", "DOY", "DAS"))
                assert date == (actual["YEAR"], actual["DOY"], actual["DAS"]), (report, run, date)
                for key in columns:
                    value = actual[key.split(".")[1]]
                    digits = len(ref[key].partition(".")[2])
                    assert round(value, digits) == float(ref[key]), (run, date, key, value)
