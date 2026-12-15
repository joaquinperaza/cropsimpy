import pytest
from conftest import INPUTS

from cropsimpy.crops.cscer.init import cultivar_as_read
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species


@pytest.fixture(scope="module")
def newton() -> Cultivar:
    return Cultivar.from_cul(INPUTS / "WHCER048.CUL", "IB0488")


@pytest.fixture(scope="module")
def species() -> Species:
    return Species.from_spe(INPUTS / "WHCER048.SPE")


def test_cultivar_is_read_with_its_coefficients(newton):
    assert newton.name == "NEWTON"
    assert newton.expno == "1,6"
    assert newton.eco == "USWH01"
    assert newton.coefficients == {
        "P1V": 48.45,
        "P1D": 73.50,
        "P5": 505.0,
        "G1": 35.42,
        "G2": 22.60,
        "G3": 0.78,
        "PHINT": 95.00,
    }


def test_cultivar_name_may_contain_blanks():
    assert Cultivar.from_cul(INPUTS / "WHCER048.CUL", "KZ0001").name == "North KAZAK1"


def test_unknown_cultivar_raises_key_error():
    with pytest.raises(KeyError):
        Cultivar.from_cul(INPUTS / "WHCER048.CUL", "XX9999")


def test_cultivar_reaches_the_model_rounded_as_dssat_passes_it(newton):
    as_read = cultivar_as_read(newton)
    assert as_read["P1V"] == 48.5
    assert as_read["G1"] == 35.4
    assert as_read["G3"] == 0.78
    assert newton.coefficients["P1V"] == 48.45  # The cultivar itself is not changed.


def test_ecotype_is_read_with_its_coefficients():
    ecotype = Ecotype.from_eco(INPUTS / "WHCER048.ECO", "USWH01")
    assert ecotype.coefficients["P1"] == 400
    assert ecotype.coefficients["PARUE"] == 2.3
    assert ecotype.coefficients["KCAN"] == 0.85
    assert "PPFPE" not in ecotype.coefficients  # A species coefficient
    with pytest.raises(KeyError):
        Ecotype.from_eco(INPUTS / "WHCER048.ECO", "NOPE01")


def test_species_holds_plain_coefficients_and_those_given_by_stage(species):
    assert species.name == "WHCER048"
    assert species.coefficients["PGERM"] == [10.0]
    assert species.coefficients["TRDV1"] == [0.0, 26.0, 50.0, 60.0]
    assert species.coefficients["PTFS"] == [0.65, 0.70, 0.75, 0.80, 0.98, 0.98]
    assert len(species.coefficients["CO2RF"]) == 10


def test_species_keeps_the_first_table_when_a_code_heads_two(species):
    assert species.coefficients["LN%S"] == [8.0, 6.4, 5.3, 4.0, 3.1, 2.7, 1.5, 1.0]


def test_species_ignores_free_text_after_a_table(species):
    assert species.coefficients["LLOSN"] == [0.02]


@pytest.mark.parametrize("name", ["WHCER048", "BACER048"])
def test_genotype_survives_a_json_round_trip(name):
    species = Species.from_spe(INPUTS / f"{name}.SPE")
    assert Species.from_json(species.to_json()) == species


def test_cultivar_and_ecotype_survive_a_json_round_trip(newton):
    ecotype = Ecotype.from_eco(INPUTS / "WHCER048.ECO", "USWH01")
    assert Cultivar.from_json(newton.to_json()) == newton
    assert Ecotype.from_json(ecotype.to_json()) == ecotype
