"""SOILNI and CENTURY at the CROPGRO boundary in DSSAT-CSM 4.8.6.4."""

import zipfile

import pytest
from conftest import DATA, INPUTS, arguments
from reference.validate_soybean import Inputs, read_reference

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.core.precision import crop_real
from cropsimpy.core.simulation import Land, SimulationResult
from cropsimpy.management import Experiment


def _brazil(treatment, *weather):
    filex = DATA / "soybean/LQBR1905/LQBR1905.SBX"
    files = [f"soybean/Weather/{name}.WTH" for name in weather]
    land = Land(**arguments(filex, treatment, files, "soybean/Soil/BR.SOL", "SBGRO048"))
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    return land, result


@pytest.mark.parametrize(
    "treatment, station, layer, carbon, mineralized",
    [
        (17, "EMPI1901", 1, 4031.70020, 6.56344974e-3),
        (21, "C96S1801", 5, 7047.53662, 6.52946299e-3),
    ],
)
def test_century_texture_and_first_mineralization(treatment, station, layer, carbon, mineralized):
    # SSOMC and MNR at the entrance to SOILNI on day one, before planting.
    # The first profile exercises estimated OC and the second the sand fraction.
    land, result = _brazil(treatment, station)
    land.next_day()
    land.run(Phase.RATE, result)
    assert land.century.ssomc[layer] == single(carbon)
    assert land.century.mnr[layer] == single(mineralized)
    assert not crop_real()


def test_surface_urea_and_nitrogen_available_to_roots():
    # First layer at the end of SOILNI RATE on 2019-009, after the hourly
    # hydrolysis and nitrification in OXLAYER on the fertilization day.
    land, result = _brazil(6, "PIR21801", "PIR21901")
    for day in range(1, 94):
        land.next_day()
        land.run(Phase.RATE, result)
        if day < 93:
            land.run(Phase.INTEGR, result)
            land.run(Phase.OUTPUT, result)
    assert land.soilni.nh4_plant[1] == single(91.5382843)
    assert land.soilni.no3_plant[1] == single(54.4055405)
    assert not crop_real()


@pytest.mark.parametrize("name, treatment", [("LQBR1905", 14), ("IUCA7901", 3)])
def test_seasonal_soil_balances_at_report_precision(name, treatment):
    root = DATA / "soybean"
    filex = root / name / (name + ".SBX")
    inputs = Inputs(INPUTS / "soybean", INPUTS)
    inputs.start_experiment(filex)
    result = inputs.run(Experiment.from_filex(filex), treatment)
    with zipfile.ZipFile(root / "reports.zip") as archive:
        expected = read_reference(filex.parent, zipfile.Path(archive) / name)[treatment]
    for table, column, report, digits in (
        ("SWBalSum", "CUMWBAL", result.water_balance_summary, 4),
        ("SoilNBalSum", "OrgNBal", result.n_balance, 2),
        ("SoilCBalSum", "CUMBAL", result.carbon_balance_summary, 4),
    ):
        assert round(report[column], digits) == float(expected[table][column]), column


def test_opn2o_converts_daily_fluxes_to_grams_in_real():
    from cropsimpy.core.fortran import nint
    from cropsimpy.soil.ghg import N2OData, n2o_output

    # IUCA7901 T2 on 1979-221 and LQBR1905 T13 on 2018-337. A binary64
    # conversion crosses opposite print boundaries for the two fluxes.
    fluxes = N2OData()
    fluxes.tnitrify = single(1.1925)
    fluxes.tn2d = single(0.163855)
    row = n2o_output(4, fluxes)
    assert row["NITRD"] == 1192.5
    assert nint(row["NITRD"]) == 1193
    assert f"{row['N2FLD']:.2f}" == "163.85"
