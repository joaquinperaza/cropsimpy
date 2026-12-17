"""Precision of the carbon flows exchanged between CENTURY and SoilCBal."""

import zipfile

from conftest import DATA, INPUTS
from reference.validate_soybean import Inputs, difference, read_reference

from cropsimpy.core.fortran import NL
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.century.century import Century
from cropsimpy.soil.mulch import Mulch
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.soil.watbal import Watbal


def test_estimated_stock_changes_the_balance_but_leaves_the_model_profile_intact():
    soil = SoilProp()
    soil.nlayr = 1
    soil.dlayr[1] = soil.ds[1] = 30.0
    soil.bd[1] = 1.56
    soil.clay[1], soil.silt[1], soil.sand[1] = 38.0, 7.0, 55.0
    # SOILDYN: (0.15 * (38 + 7) + 0.69) / 10, in double and REAL respectively.
    soil.oc[1] = 0.744
    soil.estimated_oc_real[1] = 0.7440000772476196
    c = Century(soil, "SB", None)
    c.seasinit(Mulch(), 2001001)
    assert c.tsomc == 34819.203125
    assert c.ssomc[1] == 34819.19921875
    assert soil.stock_water == []

    # With measured carbon there is only one profile, even after reinitialization.
    soil.estimated_oc_real.clear()
    c.seasinit(Mulch(), 2001001)
    assert c.tsomc == c.ssomc[1] == 34819.19921875
    assert soil.stock_water is None


def test_real_profile_uses_the_same_water_flux_once_without_changing_crop_water():
    soil = SoilProp()
    soil.nlayr = 1
    soil.dlayr[1] = soil.ds[1] = 30.0
    soil.stock_water = []
    initial = [0.0] * (NL + 1)
    initial[1] = 0.315994
    water = Watbal(soil, initial, "Y")
    water.actwtd = 1.0
    water.swdelts[1] = 0.00010049
    # The REAL intermediate depths in mm put this value on the other side
    # of the six-decimal ANINT boundary in WATBAL.
    water.integr(0.0, 0.0, [0.0] * (NL + 1), Mulch())
    assert water.sw[1] == 0.316094
    assert soil.stock_water[1] == 0.316095
    assert water.tsw == water.sw[1] * soil.dlayr[1]


def test_century_net_carbon_against_dssat_preplant_and_seasonal():
    """A profile with missing SLOC. GHG reports daily g C/ha and cumulative kg C/ha."""
    name = "LQBR1905"
    root = DATA / "soybean"
    filex = root / name / (name + ".SBX")
    inputs = Inputs(INPUTS / "soybean", INPUTS)
    inputs.start_experiment(filex)
    result = inputs.run(Experiment.from_filex(filex), 23)
    with zipfile.ZipFile(root / "reports.zip") as archive:
        expected = read_reference(filex.parent, zipfile.Path(archive) / name)[23]["GHG"]

    preplant = 0
    for ref, row in zip(expected, result.ghg, strict=True):
        date = int(ref["YEAR"]) * 1000 + int(ref["DOY"])
        assert date == row["YEAR"] * 1000 + row["DOY"]
        for key in ("CO2ENC", "CCEQC"):
            assert difference(ref[key], row[key], key)[0] == "match", (date, key)
        if date < result.summary["PDAT"]:
            preplant += 1
            assert difference(ref["CO2END"], row["CO2END"], "CO2END")[0] == "match", date
    assert preplant == 30
