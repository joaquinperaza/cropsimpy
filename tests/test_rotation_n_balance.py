"""Godwin and CENTURY harvest transfers in La Estanzuela, DSSAT-CSM 4.8.6.004 in Q mode.

Each SQX uses a batch with TRTNO=RP=1, SQ=1 then 2 and OP=CO=0. The weather
and WI_PHUY047 soil come from the IDE data (use WI.SOL in DSSAT). Give the
station its four-letter code UYLE and the TAV/AMP below in both WTH headers.
For CENTURY, set MESOM=P, VBOSE=D and FROPT=1 in both control blocks.
daily_plants.txt joins the listed PlantGro, PlantN, PlantC, PlantGr2 and
PlantGrf columns on the run and date. A dash marks a field DSSAT does
not print for the crop.
"""

import csv
from pathlib import Path

import pytest
from test_runs import genotype

from cropsimpy.core.fortran import nint
from cropsimpy.core.session import simulate_sequence
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

TESTS = Path(__file__).parent
SITE = TESTS.parent / "website" / "data"


def _run(experiment, crop, model):
    weather = Weather.from_wth(SITE / "UYLE8001.WTH", SITE / "UYLE8101.WTH")
    # Monthly temperature means from the 1966-1992 series at this station.
    weather.tav, weather.amp = 16.4, 12.5
    return simulate_sequence(
        experiment,
        weather=weather,
        soil=Soil.from_sol(SITE / "UY.SOL", "WI_PHUY047"),
        genotypes={
            crop: genotype(model, experiment.cultivar(1).ingeno),
            "WH": genotype("WHCER048", "IB0488"),
        },
        outputs={
            "Summary.OUT",
            "SWBalSum.OUT",
            "SoilNBalSum.OUT",
            "SoilNoBal.OUT",
            "SoilCBalSum.OUT",
            "MgmtEvent.OUT",
            "PlantGro.OUT",
            "PlantN.OUT",
            "PlantC.OUT",
            "PlantGr2.OUT",
            "PlantGrf.OUT",
        },
    )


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
    prior, wheat = _run(experiment, crop, model)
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
    maize, wheat = _run(experiment, "MZ", "MZCER048")
    for run in (maize, wheat):
        assert run.summary["EXNAME"] == path.stem
        assert run.run_list["FILEX"] == path.name
        assert run.carbon_balance_summary["FILEX"] == path.name
        assert run.water_balance_summary["FILEX"] == path.name
    assert experiment.name == ""
    assert experiment.to_filex() == original


@pytest.mark.parametrize(
    "filex,crop,model,prior_yield,prior_balance,harvest_n,harvest_c,uptake,loss,n_bal,c_bal,w_bal,wheat_yield",
    [
        (
            "UYLE8001.SQX",
            "SB",
            "SBGRO048",
            2260,
            0.27,
            18.29,
            593.47,
            272.45,
            58.09,
            0.00,
            -0.0735,
            -0.0033,
            9168,
        ),
        (
            "UYLE8002.SQX",
            "MZ",
            "MZCER048",
            10277,
            0.00,
            97.79,
            6134.15,
            217.36,
            25.31,
            -0.01,
            -0.0523,
            -0.0009,
            7806,
        ),
    ],
)
def test_century_harvest_and_fertilized_wheat(
    filex,
    crop,
    model,
    prior_yield,
    prior_balance,
    harvest_n,
    harvest_c,
    uptake,
    loss,
    n_bal,
    c_bal,
    w_bal,
    wheat_yield,
):
    experiment = Experiment.from_filex(TESTS / "data" / "uyle80_sequence" / filex)
    for control in experiment.simulation_controls:
        control.methods.mesom = "P"
        control.outputs.vbose = "D"
    prior, wheat = _run(experiment, crop, model)
    _check_daily_plants(Path(filex).stem, (prior, wheat))
    assert round(prior.summary["HWAM"]) == prior_yield
    # SoilNoBal_C subtracts last-day senescence. HRes_CGRO transfers it at harvest.
    # Check DSSAT's reported residual instead of assuming a zero balance.
    assert round(prior.n_balance["SNBAL"], 2) == prior_balance
    for code, expected in (
        ("HRNH", harvest_n),
        ("NICM", 100.0),
        ("NUCM", uptake),
        ("NLCM", loss),
        ("SNBAL", n_bal),
    ):
        assert round(wheat.n_balance[code], 2) == expected, code
    assert round(wheat.carbon_balance_summary["HRCH"], 2) == harvest_c
    assert round(wheat.carbon_balance_summary["CUMBAL"], 4) == c_bal
    assert round(wheat.water_balance_summary["CUMWBAL"], 4) == w_bal
    assert round(wheat.summary["HWAM"]) == wheat_yield


def _check_daily_plants(filex, runs):
    with (TESTS / "data/uyle80_sequence/daily_plants.txt").open() as source:
        reference = [row for row in csv.DictReader(source, delimiter=" ") if row["FILEX"] == filex]
    for n, result in enumerate(runs, 1):
        days = [row for row in reference if int(row["RUN"]) == n]
        assert days
        for table, fields in (
            (result.daily, ("CWAD", "RWAD", "LAID", "PTFD", "TKILL")),
            (result.plant_n, ("CNAD", "NFXD", "NFXC")),
            (result.plant_c, ("TWAD",)),
            (result.plant_gr2, ("LAIPD",)),
            (result.plant_grf, ("SNXD",)),
        ):
            if days[0][fields[0]] == "-":
                assert not table
                continue
            for ref, actual in zip(days, table, strict=True):
                date = ("YEAR", "DOY", "DAS", "DAP")
                assert [actual[k] for k in date] == [int(ref[k]) for k in date]
                for code in fields:
                    text = ref[code]
                    if text == "-":
                        assert code not in actual
                        continue
                    value = actual[code]
                    shown = (
                        round(value, len(text.partition(".")[2])) if "." in text else nint(value)
                    )
                    assert shown == float(text), (filex, n, ref["DOY"], code, value)


@pytest.mark.parametrize(
    "yield_kg,uptake,printed",
    [(3414, 120, "28.5"), (5754, 280, "20.5"), (476, 80, "5.9")],
)
def test_ypnum_uses_real_division_before_printing(yield_kg, uptake, printed):
    """Q-mode Summary.OUT for UYLETS22, UYLECS11 and UYLETM22, respectively."""
    from cropsimpy.crops.opstress import OpStress

    stress = OpStress()
    stress.nnr[0] = 1
    result = stress.seasend(
        yield_=yield_kg, biomas=9000, totir=10, cep=125, cumnit=0, nucm=uptake, iswnit="Y"
    )
    assert f"{result['YPNUM']:.1f}" == printed
