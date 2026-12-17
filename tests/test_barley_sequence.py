"""DSSAT-CSM 4.8.6.004 in Q mode, using the site from test_rotation_n_balance.

For the Fortran reference, use the three components built below (SQ=1,2,3),
the 1980-82 series at UYLE and NYERS=2. Values come from Summary, PlantGro,
SoilNiBal and the three BalSum reports. The barley is A.Abiad (IB0101).
barley_daily.txt contains each PlantGro row for the BA runs in Summary.
"""

import csv
from dataclasses import replace
from datetime import date

import pytest
from conftest import DATA
from test_runs import genotype

from cropsimpy.core.dates import timdif
from cropsimpy.core.fortran import nint
from cropsimpy.core.session import simulate_sequence
from cropsimpy.management import Experiment, FertilizerApplication
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

SITE = DATA.parents[1] / "website" / "data"


def _rotation(filex):
    exp = Experiment.from_filex(DATA / "uyle80_sequence" / (filex + ".SQX"))
    exp.simulation_control(1).general.nyers = 2
    exp.cultivars.append(
        replace(exp.cultivar(2), level=3, cr="BA", ingeno="IB0101", cname="A.Abiad (2)")
    )
    exp.plantings.append(replace(exp.planting(2), level=3, pdate=date(1982, 6, 15)))
    exp.treatments.append(replace(exp.treatments[1], r=3, mp=3))
    # Alternate cereals in both orders, sharing the planting density and management.
    barley = exp.treatments[1 if exp.cultivar(1).cr == "SB" else 2]
    barley.cu, barley.tname = 3, "BA"
    exp.fertilizer(1).applications = [
        FertilizerApplication(
            fday=dap, fmcd="FE004", facd="AP009", fdep=20, famn=amount, famp=0, famk=0
        )
        for dap, amount in [(0, 40), (30, 60)]
    ]
    for tr in exp.treatments:
        control = exp.simulation_control(tr.sm)
        control.methods.mesom = "P"
        control.outputs.vbose = "D"
        tr.mf = int(exp.cultivar(tr.cu).cr != "SB")
        control.management.ferti = "D" if tr.mf else "N"
    return exp


@pytest.mark.parametrize(
    "filex,crops,harvests,anthesis,carryover",
    [
        (
            "UYLE8001",
            ["SB", "BA", "WH"],
            [(2260, 3447), (2983, 8276), (6126, 13857)],
            (1981264, 4696, 503, 2.63),
            (246.01, 174.19, 29.95, 2334.75),
        ),
        (
            "UYLE8002",
            ["MZ", "WH", "BA"],
            [(10384, 22753), (8939, 19030), (2486, 6678)],
            (1982266, 3670, 411, 2.30),
            (195.19, 15.69, 63.06, 4715.48),
        ),
    ],
    ids=["soy-barley-wheat", "maize-wheat-barley"],
)
def test_switch_cereal_species_in_sequence(filex, crops, harvests, anthesis, carryover):
    exp = _rotation(filex)
    weather = Weather.from_wth(SITE / "UYLE8001.WTH", SITE / "UYLE8101.WTH", SITE / "UYLE8201.WTH")
    weather.tav, weather.amp = 16.4, 12.5
    model = "SBGRO048" if crops[0] == "SB" else "MZCER048"
    runs = simulate_sequence(
        exp,
        weather=weather,
        soil=Soil.from_sol(SITE / "UY.SOL", "WI_PHUY047"),
        genotypes={
            crops[0]: genotype(model, exp.cultivar(1).ingeno),
            "WH": genotype("WHCER048", "IB0488"),
            "BA": genotype("BACER048", "IB0101"),
        },
        outputs={
            "Summary.OUT",
            "PlantGro.OUT",
            "SoilNiBal.OUT",
            "SWBalSum.OUT",
            "SoilCBalSum.OUT",
            "SoilNBalSum.OUT",
        },
    )
    assert [r.summary["CR"] for r in runs] == crops
    assert [(nint(r.summary["HWAM"]), nint(r.summary["CWAM"])) for r in runs] == harvests
    for r in runs:
        assert r.summary["IRCM"] == 0
        applications = [
            (timdif(r.summary["PDAT"], d["YEAR"] * 1000 + d["DOY"]), d["AFERT"])
            for d in r.inorganic_n_balance["daily"]
            if d["AFERT"]
        ]
        assert applications == ([] if r.summary["CR"] == "SB" else [(0, 40), (30, 60)])

    barley = runs[crops.index("BA")]
    assert barley.summary["ADAT"] == anthesis[0]
    (day,) = [d for d in barley.daily if d["YEAR"] * 1000 + d["DOY"] == anthesis[0]]
    assert (nint(day["CWAD"]), nint(day["RWAD"]), round(day["LAID"], 2)) == anthesis[1:]

    with (DATA / "uyle80_sequence" / "barley_daily.txt").open() as source:
        refs = [r for r in csv.DictReader(source, delimiter=" ") if r["FILEX"] == filex]
    assert refs
    for d, ref in zip(barley.daily, refs, strict=True):
        assert barley.summary["CR"] == ref["CR"]
        for key in ("YEAR", "DOY", "DAS", "DAP"):
            assert d[key] == int(ref[key])
        for key in ("CWAD", "RWAD"):
            assert nint(d[key]) == int(ref[key]), (ref["DOY"], key)
        assert round(d["LAID"], 2) == float(ref["LAID"]), ref["DOY"]

    _, first, second = runs
    water, mineral_n, residue_n, residue_c = carryover
    assert (
        round(first.water_balance_summary["SWTD"], 2)
        == round(second.water_balance_summary["SWTDi"], 2)
        == water
    )
    assert round(first.n_balance["NIAD"], 2) == round(second.n_balance["NIADi"], 2) == mineral_n
    assert round(second.n_balance["HRNH"], 2) == residue_n
    assert round(second.carbon_balance_summary["HRCH"], 2) == residue_c
