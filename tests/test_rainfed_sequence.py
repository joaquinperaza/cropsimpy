"""DSSAT-CSM 4.8.6.004, Q mode, UYLE8001/2 as in test_rotation_n_balance.

For CENTURY use FE004, AP009 at 20 cm on maize and wheat, with either
56 kg N/ha at planting or 40 at planting and 60 at 30 days after planting.
Reference values come from Summary, SoilNiBal, PlantN and the three BalSum reports.
"""

import pytest
from conftest import DATA
from test_runs import genotype

from cropsimpy.core.fortran import nint
from cropsimpy.core.session import simulate_sequence
from cropsimpy.management import Experiment, FertilizerApplication
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

SITE = DATA.parents[1] / "website" / "data"


@pytest.mark.parametrize(
    "filex,crop,model,schedule,harvests,applications,transfer,closures",
    [
        (
            "UYLE8001",
            "SB",
            "SBGRO048",
            [(0, 56)],
            [(2260, 3447), (9171, 19377)],
            [(1981, 166, 56.0, 154.732, 62.195)],
            (257.77, 81.15, 18.29, 593.47),
            (-0.0020, 0.00, -0.0411),
        ),
        (
            "UYLE8002",
            "MZ",
            "MZCER048",
            [(0, 56)],
            [(10429, 22799), (7190, 16579)],
            [(1980, 320, 56.0, 145.992, 62.213), (1981, 166, 56.0, 62.364, 62.238)],
            (170.03, 40.74, 105.39, 6143.03),
            (-0.0016, -0.01, -0.0696),
        ),
        (
            "UYLE8001",
            "SB",
            "SBGRO048",
            [(0, 40), (30, 60)],
            [(2260, 3447), (9207, 19640)],
            [(1981, 166, 40.0, 154.732, 46.195), (1981, 196, 60.0, 205.869, 65.602)],
            (257.77, 81.15, 18.29, 593.47),
            (-0.0029, 0.00, -0.0510),
        ),
        (
            "UYLE8002",
            "MZ",
            "MZCER048",
            [(0, 40), (30, 60)],
            [(10384, 22753), (8939, 19030)],
            [
                (1980, 320, 40.0, 145.992, 46.213),
                (1980, 350, 60.0, 197.123, 65.395),
                (1981, 166, 40.0, 96.990, 46.276),
                (1981, 196, 60.0, 144.081, 65.653),
            ],
            (170.53, 77.41, 109.64, 6142.61),
            (-0.0024, -0.01, -0.0380),
        ),
    ],
    ids=["soy-wheat-single", "maize-wheat-single", "soy-wheat-split", "maize-wheat-split"],
)
def test_rainfed_n_applications(
    filex, crop, model, schedule, harvests, applications, transfer, closures
):
    exp = Experiment.from_filex(DATA / "uyle80_sequence" / (filex + ".SQX"))
    exp.fertilizer(1).applications = [
        FertilizerApplication(
            fday=dap, fmcd="FE004", facd="AP009", fdep=20, famn=amount, famp=0, famk=0
        )
        for dap, amount in schedule
    ]
    for tr in exp.treatments:
        control = exp.simulation_control(tr.sm)
        control.methods.mesom = "P"
        control.outputs.vbose = "D"
        tr.mf = int(exp.cultivar(tr.cu).cr != "SB")
        control.management.ferti = "D" if tr.mf else "N"
    weather = Weather.from_wth(SITE / "UYLE8001.WTH", SITE / "UYLE8101.WTH")
    weather.tav, weather.amp = 16.4, 12.5
    runs = simulate_sequence(
        exp,
        weather=weather,
        soil=Soil.from_sol(SITE / "UY.SOL", "WI_PHUY047"),
        genotypes={
            crop: genotype(model, exp.cultivar(1).ingeno),
            "WH": genotype("WHCER048", "IB0488"),
        },
        outputs={
            "Summary.OUT",
            "MgmtEvent.OUT",
            "SoilNiBal.OUT",
            "SoilWatBal.OUT",
            "PlantN.OUT",
            "SWBalSum.OUT",
            "SoilNBalSum.OUT",
            "SoilCBalSum.OUT",
        },
    )
    prior, wheat = runs
    assert [(nint(r.summary["HWAM"]), nint(r.summary["CWAM"])) for r in runs] == harvests
    total = sum(amount for _, amount in schedule)
    assert [r.summary["NICM"] for r in runs] == [0 if crop == "SB" else total, total]
    for r in runs:
        events = [
            (e["DAP"], e["QUANTITY"]) for e in r.management_events if e["OPERATION"] == "Fertilizer"
        ]
        assert events == ([] if r.summary["CR"] == "SB" else schedule)
    assert all(r.summary["IRCM"] == 0 for r in runs)
    assert all(d["IRRD"] == 0 for r in runs for d in r.soil_water_balance["daily"])
    assert [
        (d["YEAR"], d["DOY"], d["AFERT"], round(d["NO3"], 3), round(d["NH4"], 3))
        for r in runs
        for d in r.inorganic_n_balance["daily"]
        if d["AFERT"]
    ] == applications
    if crop == "SB":
        assert round(prior.plant_n[-1]["NFXC"], 1) == 1.2
    water, mineral_n, residue_n, residue_c = transfer
    assert (
        round(prior.water_balance_summary["SWTD"], 2)
        == round(wheat.water_balance_summary["SWTDi"], 2)
        == water
    )
    assert round(prior.n_balance["NIAD"], 2) == round(wheat.n_balance["NIADi"], 2) == mineral_n
    assert round(wheat.n_balance["HRNH"], 2) == residue_n
    assert round(wheat.carbon_balance_summary["HRCH"], 2) == residue_c
    assert (
        round(wheat.water_balance_summary["CUMWBAL"], 4),
        round(wheat.n_balance["SNBAL"], 2),
        round(wheat.carbon_balance_summary["CUMBAL"], 4),
    ) == closures
