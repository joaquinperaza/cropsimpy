"""Godwin harvest transfers in La Estanzuela, DSSAT-CSM 4.8.6.004 in Q mode.

Each SQX uses a batch with TRTNO=RP=1, SQ=1 then 2 and OP=CO=0. The weather
and WI_PHUY047 soil come from the IDE data (use WI.SOL in DSSAT). Give the
station its four-letter code UYLE and the TAV/AMP below in both WTH headers.
The reference numbers are from the second rows of SoilNBalSum.OUT and
SoilCBalSum.OUT and the second seasonal report of SoilNoBal.OUT.
"""

from pathlib import Path

import pytest
from test_runs import genotype

from cropsimpy.core.session import simulate_sequence
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TESTS = Path(__file__).parent
SITE = TESTS.parent / "website" / "data"


@pytest.mark.parametrize(
    "filex,crop,model,surface,litter,harvest_n,harvest_c,yield_kg",
    [
        ("UYLE8001.SQX", "SB", "SBGRO048", 21.58, 25.02, 14.66, 678.20, 6104),
        ("UYLE8002.SQX", "MZ", "MZCER048", 0.00, 28.84, 78.67, 5234.70, 5580),
    ],
)
def test_godwin_harvest_n_is_an_input_not_initial_litter(
    filex, crop, model, surface, litter, harvest_n, harvest_c, yield_kg
):
    experiment = Experiment.from_filex(TESTS / "data" / "uyle80_sequence" / filex)
    weather = Weather.from_wth(SITE / "UYLE8001.WTH", SITE / "UYLE8101.WTH")
    # Monthly temperature means from the 1966-1992 series at this station.
    weather.tav, weather.amp = 16.4, 12.5
    prior, wheat = simulate_sequence(
        experiment,
        weather=weather,
        soil=Soil.from_sol(SITE / "UY.SOL", "WI_PHUY047"),
        genotypes={
            crop: genotype(model, experiment.cultivar(1).ingeno),
            "WH": genotype("WHCER048", "IB0488"),
        },
        outputs={
            "Summary.OUT",
            "SoilNBalSum.OUT",
            "SoilNoBal.OUT",
            "SoilCBalSum.OUT",
            "MgmtEvent.OUT",
        },
    )
    assert [
        (event["DOY"], event["QUANTITY"])
        for event in wheat.management_events
        if event["OPERATION"] == "Fertilizer"
    ] == [(166, 40.0), (222, 60.0)]
    assert prior.n_balance["HRNH"] == 0.0
    for column, expected in (
        ("SN0Di", surface),
        ("LNTDi", litter),
        ("HRNH", harvest_n),
        ("OrgNBal", 0.0),
        ("InNBal", 0.0),
        ("SNBAL", 0.0),
    ):
        assert round(wheat.n_balance[column], 2) == expected, column
    assert round(wheat.carbon_balance_summary["HRCH"], 2) == harvest_c
    assert round(wheat.summary["HWAM"]) == yield_kg
    report = wheat.organic_n_balance["season"].splitlines()
    (line,) = [s for s in report if "N in Harvest Residues from Previous Crop" in s]
    assert float(line.split()[-1]) == harvest_n


def test_blank_sequence_title_uses_the_filename_in_run_reports(tmp_path):
    source = TESTS / "data" / "uyle80_sequence" / "UYLE8002.SQX"
    path = tmp_path / "UYLECM11.SQX"
    path.write_bytes(b"*EXP.DETAILS: \n" + source.read_bytes().split(b"\n", 1)[1])
    experiment = Experiment.from_filex(path)
    original = experiment.to_filex()
    weather = Weather.from_wth(SITE / "UYLE8001.WTH", SITE / "UYLE8101.WTH")
    # Monthly temperature means from the 1966-1992 series at this station.
    weather.tav, weather.amp = 16.4, 12.5
    maize, wheat = simulate_sequence(
        experiment,
        weather=weather,
        soil=Soil.from_sol(SITE / "UY.SOL", "WI_PHUY047"),
        genotypes={
            "MZ": genotype("MZCER048", experiment.cultivar(1).ingeno),
            "WH": genotype("WHCER048", "IB0488"),
        },
        outputs={
            "Summary.OUT",
            "SWBalSum.OUT",
            "SoilNBalSum.OUT",
            "SoilNoBal.OUT",
            "SoilCBalSum.OUT",
            "MgmtEvent.OUT",
        },
    )
    for run in (maize, wheat):
        assert run.summary["EXNAME"] == path.stem
        assert run.run_list["FILEX"] == path.name
        assert run.carbon_balance_summary["FILEX"] == path.name
        assert run.water_balance_summary["FILEX"] == path.name
    assert experiment.name == ""
    assert experiment.to_filex() == original
