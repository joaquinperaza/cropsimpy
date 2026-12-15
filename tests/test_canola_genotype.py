"""Canola genotype files of DSSAT-CSM 4.8.6.4, used by IPPHENOL and IPDMND."""

import pytest
from conftest import INPUTS

from cropsimpy.crops.genotype import Cultivar, Ecotype, Species


@pytest.mark.parametrize(
    "identifier, name, ppsen, em_fl, sd_pm, slavr",
    [
        ("CA0001", "Invigor5440", -0.011, 28.5, 26.5, 300.0),
        ("OT0001", "KABEL (11)", -0.006, 45.0, 33.5, 235.0),
    ],
)
def test_canola_cultivars(identifier, name, ppsen, em_fl, sd_pm, slavr):
    cultivar = Cultivar.from_cul(INPUTS / "CNGRO048.CUL", identifier)
    assert cultivar.name == name
    assert cultivar.eco == "CN0001"
    assert len(cultivar.coefficients) == 18
    assert cultivar.coefficients["PPSEN"] == ppsen
    assert cultivar.coefficients["EM-FL"] == em_fl
    assert cultivar.coefficients["SD-PM"] == sd_pm
    assert cultivar.coefficients["SLAVR"] == slavr
    assert cultivar.coefficients["WTPSD"] == 0.003
    assert cultivar.coefficients["SDLIP"] == 0.48


def test_canola_ecotype_uses_three_columns_each_for_mg_and_tm():
    eco = Ecotype.from_eco(INPUTS / "CNGRO048.ECO", "CN0001")
    assert eco.coefficients["MG"] == eco.coefficients["TM"] == 1
    assert eco.coefficients["PL-EM"] == 2.2
    assert eco.coefficients["TRIFL"] == 0.35
    assert eco.coefficients["RHGHT"] == 1.6
    assert eco.coefficients["R1PPO"] == 0.0
    fallback = Ecotype.from_eco(INPUTS / "CNGRO048.ECO", "XX9999")
    assert fallback.id == "DFAULT"
    assert fallback.coefficients["PL-EM"] == 3.6


def test_canola_species_keeps_long_day_phases_and_temperature_curves():
    species = Species.from_spe(INPUTS / "CNGRO048.SPE")
    assert species.name == "CNGRO048"
    assert species.selectors["DLTYP"] == ["NON"] * 3 + ["LON"] * 2 + ["NON"] * 8
    assert species.coefficients["TB"] == [5, 0, 0]
    # The fourth and fifth F6.0 fields in IPDMND contain embedded spaces.
    assert species.coefficients["XSLATM"] == [-50, 0, 10, 20, 60]
    assert species.coefficients["YSLATM"] == [0.25, 0.25, 0.80, 1.0, 1.0]
    assert species.coefficients["RTWTMIN"] == [0.0]
    assert species.coefficients["TKCBMAX"] == [0.92]
    assert Species.from_json(species.to_json()) == species
