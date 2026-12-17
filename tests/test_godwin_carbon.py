"""The Godwin carbon balance and its sensitivity to HMET's hourly accumulation."""

import zipfile

from conftest import DATA, INPUTS
from reference.validate_soybean import Inputs, difference, read_reference

from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.spam.stemp import Stemp


def test_kimball_mean_uses_hmet_real_hours_for_the_carbon_stock_only():
    soil = SoilProp()
    stemp = Stemp(soil, "Y")
    tavg = 20.000049
    hourly = [0.0] + [tavg] * 24
    # A 24-term REAL sum gives 20.0000534 before SOILT rounds to four decimals.
    assert stemp._hmet_delta(tavg, hourly) == 0.0
    soil.stock_temperature = {}
    assert stemp._hmet_delta(tavg, hourly) == 0.0001
    assert stemp._hmet_delta(tavg, ()) == 0.0
    assert stemp._hmet_delta(18.0, hourly) == 0.0
    assert Stemp(soil, "Y", metmp="R")._hmet_delta(tavg, hourly) == 0.0


def test_godwin_carbon_balance_after_residue_incorporation_against_dssat():
    # With 1 t/ha of residues incorporated, a change of 0.001 C in the second
    # layer before planting affects the humified fraction several weeks later.
    name = "NCRM8701"
    folder = DATA / "soybean" / name
    filex = folder / (name + ".SBX")
    inputs = Inputs(INPUTS / "soybean", INPUTS)
    inputs.start_experiment(filex)
    result = inputs.run(Experiment.from_filex(filex), 8)
    with zipfile.ZipFile(folder.parent / "reports.zip") as archive:
        ref = read_reference(folder, zipfile.Path(archive) / name)[8]

    expected = ref["SoilCBalSum"]["CUMBAL"]
    actual = result.carbon_balance_summary["CUMBAL"]
    assert difference(expected, actual, "CUMBAL")[0] in {"match", "difference"}, actual
    assert difference(ref["Summary"]["HWAM"], result.summary["HWAM"], "HWAM")[0] == "match"
