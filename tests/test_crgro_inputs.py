"""DSSAT-CSM 4.8.6.4 soybean genotype, planting and tissue composition inputs."""

import pytest
from conftest import INPUTS

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.inputs import growth_inputs, incomp, ipplnt, planting_inputs
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import InitialConditions, Planting


@pytest.fixture
def evans():
    cultivar = Cultivar.from_cul(INPUTS / "SBGRO048.CUL", "IB0011")
    ecotype = Ecotype.from_eco(INPUTS / "SBGRO048.ECO", cultivar.eco)
    species = Species.from_spe(INPUTS / "SBGRO048.SPE")
    return cultivar, ecotype, species


def test_species_tables(evans):
    _, _, species = evans
    assert species.coefficients["RES30C"] == [0.00035]
    assert species.coefficients["XLMAXT"] == [0, 7.5, 40, 44, 48, 55]
    assert species.coefficients["QEREF"] == [0.0541]
    assert species.selectors["TYPPGL"] == ["QDR"]
    assert species.selectors["TYPFXA"] == ["INL"]
    assert species.coefficients["XRTFAC"] == [0, 3, 6, 30]
    assert species.coefficients["YRTFAC"] == [2.5, 2.5, 2.6, 2.6]
    assert species.coefficients["RTWTMIN"] == [0.0]
    assert species.coefficients["SENPOR"] == [0, 0, 0.12, 0.12]
    assert species.coefficients["SENMAX"] == [0, 0.2, 0.6, 0.6]


def test_optional_root_mass_and_canopy_slope(tmp_path, evans):
    _, ecotype, _ = evans
    source = (INPUTS / "SBGRO048.SPE").read_text(encoding="latin-1")
    path = tmp_path / "SBGRO048.SPE"
    root = "  0.25".ljust(44) + "RTWTMIN"
    path.write_text(
        source.replace("!*SEED AND SHELL", root + "\n!*SEED AND SHELL")
        .replace("  0.67  0.10", "  0.67      ")
        .replace("     N   6.0", "     y   6.0"),
        encoding="latin-1",
    )
    species = Species.from_spe(path)
    assert species.coefficients["RTWTMIN"] == [0.25]
    values = ipplnt(ecotype, species)
    assert values["kc_slope"] == single(0.1)
    assert values["detach"] == "Y"


def test_growth_inputs_keep_one_based_arrays_and_units(evans):
    planting = Planting(level=2, ppop=27.3, plrs=76.0, plrd=0)
    inputs = growth_inputs(*evans, planting=planting)
    assert inputs["grow"]["pltpop"] == single(27.3)
    assert inputs["grow"]["rowspc"] == 76
    assert inputs["photo"]["rowspc"] == single(0.76)
    assert inputs["grow"]["sdwtpl"] == -99
    assert inputs["ipplnt"]["pormin"] == inputs["roots"]["pormin"] == single(0.02)
    assert inputs["ipplnt"]["obase"] == 25
    assert inputs["demand"]["xfpht"] == inputs["demand"]["xfint"] == 0
    assert inputs["demand"]["slosum"] == single(single(0.908) / 100)
    assert inputs["demand"]["fnsdt"] == [0, 6, 21, 23.5, 41]
    assert inputs["pods"]["fnpdt"] == [0, 13, 21, 26.5, 40]
    assert inputs["pods"]["sdpdvr"] == single(2.2)
    assert len(inputs["demand"]["yleaf"]) == 26
    assert len(inputs["canopy"]["xvsht"]) == 16
    assert inputs["canopy"]["xvsht"][10:12] == [40, 0]
    assert inputs["poddet"]["tb"] == [0, 7, 6, -15, 0, 0]
    inputs["demand"]["yleaf"][1] = 0
    assert evans[2].coefficients["YLEAF"][0] == 0.41


def test_inputs_formatted_before_runinit(evans):
    cultivar, _, _ = evans
    cultivar.coefficients.update({"WTPSD": 0.1786, "SLAVR": 400.16, "SDPDV": 2.2156})
    planting = Planting(level=1, ppop=30.0, ppoe=16.03, plwt=55.9)
    initial = InitialConditions(level=1, icrn=0.0, icre=0.746)
    inputs = growth_inputs(*evans, planting=planting, initial=initial)
    assert inputs["grow"]["pltpop"] == 16
    assert inputs["grow"]["rowspc"] == 25
    assert inputs["grow"]["sdwtpl"] == 56
    assert inputs["grow"]["wtpsd"] == inputs["pods"]["wtpsd"] == single(0.179)
    assert inputs["demand"]["slavar"] == single(400.2)
    assert inputs["pods"]["sdpdvr"] == single(2.22)
    assert inputs["nfix"]["efinoc"] == 1
    assert inputs["nfix"]["efnfix"] == 0.75
    with pytest.raises(ValueError, match="plant population"):
        planting_inputs(Planting(level=1))


def test_incomp_seasinit(evans):
    # INCOMP with CLMO8501's EVANS, the vegetative fractions at VSTAGE 0 from DEMAND,
    # and list-directed REAL output in the order of the Fortran arguments.
    inputs = growth_inputs(*evans)
    costs = incomp(inputs["incomp"], frlf=0.41, frrt=0.5, frstm=0.09)
    expected = {
        "agrlf": 0.783989966,
        "agrnod": 0.952589989,
        "agrrt": 1.14666200,
        "agrsd1": 1.09996569,
        "agrsd2": 2.13514566,
        "agrsh1": 1.18146002,
        "agrsh2": 1.82046008,
        "agrstm": 1.08773792,
        "agrvg": 0.992663264,
        "agrvg2": 1.51781905,
        "sdpror": 9.61537566e-3,
    }
    assert costs == {code: single(value) for code, value in expected.items()}


@pytest.mark.parametrize(("code", "value"), [("XFPHT", -1), ("XFINT", 1.1)])
def test_ipdmnd_rejects_invalid_ecotype(evans, code, value):
    evans[1].coefficients[code] = value
    with pytest.raises(ValueError, match=code):
        growth_inputs(*evans)
