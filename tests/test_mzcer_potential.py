"""CERES-Maize without water or nitrogen limitation, against DSSAT-CSM v4.8.6.4.

Each case is a treatment of a maize experiment distributed with DSSAT, run by DSSAT-CSM with the
simulation options WATER and NITRO set to N. Every day and every column of the daily output
files is compared at the precision DSSAT printed. See ``tests/data/README.md``.
"""

import pytest
from conftest import DATA, INPUTS, Case, check, load, printed_tolerance, read_inp, read_summary

from cropsimpy.core.fortran import single
from cropsimpy.core.simulation import Land, SimulationResult, simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.mzcer.init import cultivar_as_read
from cropsimpy.crops.plant import crop_model
from cropsimpy.crops.utils import curv, tabex

# Values of Summary.OUT that cropsimpy computes without a water balance: dates, yield and its
# components, the productivity of the rain, the environment from planting to harvest and how
# the crop ended. The nitrogen of the crop is zero and what needs a water balance is -99.
SUMMARY_CODES = [
    "PDAT",
    "EDAT",
    "ADAT",
    "MDAT",
    "HDAT",
    "CWAM",
    "HWAM",
    "HWAH",
    "BWAH",
    "PWAM",
    "HWUM",
    "H#AM",
    "H#UM",
    "HIAM",
    "LAIX",
    "NFXM",
    "NUCM",
    "CNAM",
    "GNAM",
    "DMPPM",
    "DMPEM",
    "DMPTM",
    "DMPIM",
    "YPPM",
    "YPEM",
    "YPTM",
    "YPIM",
    "DPNAM",
    "DPNUM",
    "YPNAM",
    "YPNUM",
    "NDCH",
    "TMAXA",
    "TMINA",
    "SRADA",
    "DAYLA",
    "CO2A",
    "PRCP",
    "ETCP",
    "ESCP",
    "EPCP",
    "CRST",
    "CH4EM",  # -99: no methane without the nitrogen balance
]

CASES = [
    Case(
        # Gainesville, Florida, 1982. Without water or nitrogen limitation the six treatments
        # of the experiment are the same run.
        folder="ufga8201_potential",
        experiment="UFGA8201.MZX",
        treatment=1,
        weather=("UFGA8201.WTH",),
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=130,
        crop_days=129,
        layers=9,
    ),
    Case(
        # Waipio, Hawaii, planted on 30 November: short days and another cultivar.
        folder="ibwa8301_potential_trt4",
        experiment="IBWA8301.MZX",
        treatment=4,
        weather=("IBWA8302.WTH",),
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=142,
        crop_days=134,
        layers=9,
    ),
    Case(
        # Zaragoza, Spain, 1995: long days, 8 plants per m2 and a soil of 7 layers.
        folder="siaz9501_potential_trt1",
        experiment="SIAZ9501.MZX",
        treatment=1,
        weather=("SIAZ9501.WTH",),
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=143,
        crop_days=142,
        layers=7,
    ),
]


@pytest.fixture(scope="module", params=CASES, ids=lambda case: case.folder)
def case_and_result(request) -> tuple[Case, SimulationResult]:
    case = request.param
    return case, simulate(**load(DATA / case.folder, case))


def test_daily_growth_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # 40 columns and the root length density of the layers. Without a water balance there
    # are no roots: the densities are zero.
    columns = 40 + case.layers
    codes = check(case, "PlantGro.OUT", result.daily, case.crop_days, columns)
    assert len(codes) == columns  # Every column of PlantGro.OUT
    assert {"L#SD", "GSTD", "LAID", "CWAD", "GWAD", "G#AD", "HIAD", "SLAD", "DTTD"} <= set(codes)


def test_plant_nitrogen_is_zero_as_in_dssat(case_and_result):
    # CERES-Maize writes PlantN.OUT without a nitrogen balance too.
    case, result = case_and_result
    codes = check(case, "PlantN.OUT", result.plant_n, case.crop_days, 17)
    assert len(codes) == 17  # Every column of PlantN.OUT
    assert all(day["CNAD"] == day["NUPC"] == day["LN%D"] == 0.0 for day in result.plant_n)


def test_season_results_match_dssat_summary(case_and_result):
    case, result = case_and_result
    expected = read_summary(DATA / case.folder / "Summary.OUT")
    for code in SUMMARY_CODES:
        printed = expected[code]
        assert result.summary[code] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), code
    # What needs a water balance is missing, in DSSAT and here.
    assert expected["DMPEM"] == expected["ETCP"] == "-99"
    assert result.soil_water == result.et == result.soil_n == []


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.folder)
def test_cultivar_and_planting_are_those_dssat_passes_to_the_module(case):
    # DSSAT48.INP holds the cultivar coefficients and the planting details as DSSAT's input
    # module hands them over, rounded.
    sections = read_inp(DATA / case.folder / "DSSAT48.INP")
    values = load(DATA / case.folder, case)
    land = Land(values.pop("experiment"), values.pop("treatment"), **values)
    state = land.plant.mzcer.state

    line = sections["*CULTIVAR"][0]
    coefficients = [single(float(line[31 + 6 * i : 37 + 6 * i])) for i in range(6)]
    assert [state.p1, state.p2, state.p5, state.g2, state.g3, state.phint] == coefficients

    line = sections["*PLANTING DETAILS"][0]
    assert state.yrplt == int(line[3:10])
    assert state.pltpop == single(float(line[24:30]))  # Plants per m2 at emergence
    assert state.rowspc == single(float(line[42:48]))
    assert state.sdepth == single(float(line[55:60]))


# ----------------------------------------------------------------------------------------------
# The genotype files of CERES-Maize


def test_maize_cultivar_reaches_the_model_rounded_as_dssat_passes_it():
    cultivar = Cultivar.from_cul(INPUTS / "MZCER048.CUL", "IB0035")
    assert cultivar.name == "McCurdy 84aa"
    assert cultivar.eco == "IB0001"
    assert cultivar.coefficients == {
        "P1": 259.0,
        "P2": 1.193,
        "P5": 947.1,
        "G2": 924.3,
        "G3": 8.168,
        "PHINT": 43.0,
    }
    assert cultivar_as_read(cultivar)["G3"] == 8.17
    assert cultivar.coefficients["G3"] == 8.168  # The cultivar itself is not changed.


def test_maize_ecotype_is_read_by_columns_because_its_name_has_blanks():
    ecotype = Ecotype.from_eco(INPUTS / "MZCER048.ECO", "IB0001")  # "GENERIC MIDWEST1"
    assert ecotype.coefficients == {
        "TBASE": 8.0,
        "TOPT": 34.0,
        "ROPT": 34.0,
        "P20": 12.5,
        "DJTI": 4.0,
        "GDDE": 6.0,
        "DSGFT": 170.0,
        "RUE": 4.2,
        "KCAN": 0.85,
        "TSEN": 6.0,
        "CDAY": 15.0,
        "FOZ1": 0.0,
        "SFOZ1": 0.0,
        "OBASE": 25.0,
    }
    assert Ecotype.from_eco(INPUTS / "MZCER048.ECO", "IB0002").coefficients["RUE"] == 4.5
    with pytest.raises(KeyError):
        Ecotype.from_eco(INPUTS / "MZCER048.ECO", "NOPE01")


def test_maize_species_is_read_with_one_coefficient_per_line():
    species = Species.from_spe(INPUTS / "MZCER048.SPE")
    coefficients = species.coefficients
    assert species.name == "MZCER048 MODEL"
    assert coefficients["PRFTC"] == [6.2, 16.5, 33.0, 44.0]
    assert coefficients["RGFIL"] == [5.5, 16.0, 27.0, 35.0]  # Not the line that is a comment
    assert coefficients["CO2X"][:4] == [0.0, 220.0, 280.0, 330.0]
    assert len(coefficients["CO2Y"]) == 10
    assert coefficients["SDSZ"] == [0.275]
    assert coefficients["PORM"] == [0.05]
    assert coefficients["PLIGSH"] == [0.28]
    # The tables of the phosphorus section have no names: they are not kept.
    assert all(not code[0].isdigit() for code in coefficients)
    # The species file of wheat, with its header lines, is still read in its own layout.
    assert Species.from_spe(INPUTS / "WHCER048.SPE").coefficients["PGERM"] == [10.0]


def test_a_species_without_a_coefficient_of_the_model_is_refused():
    values = load(DATA / CASES[0].folder, CASES[0])
    del values["species"].coefficients["RLWR"]
    with pytest.raises(ValueError, match="RLWR"):
        simulate(**values)


# ----------------------------------------------------------------------------------------------
# The choice of the crop model, and the functions shared by the CERES models


def test_the_crop_model_follows_the_crop_or_the_experiment():
    assert crop_model("MZ", None) == "MZCER"
    assert crop_model("MZ", "MZCER048") == "MZCER"
    assert crop_model("WH", None) == crop_model("BA", "  ") == "CSCER"
    with pytest.raises(NotImplementedError, match="MZIXM"):
        crop_model("MZ", "MZIXM048")  # The other maize model of DSSAT
    assert crop_model("SB", None) == crop_model("SB", "CRGRO048") == "CRGRO"
    assert crop_model("PN", None) == crop_model("BR", "CRGRO048") == "CRGRO"
    with pytest.raises(NotImplementedError, match="RI"):
        crop_model("RI", None)
    # DSSATPRO.L48 gives bahia and brachiaria to the FORAGE model unless the experiment names one.
    with pytest.raises(NotImplementedError, match="PRFRM"):
        crop_model("BR", None)
    with pytest.raises(NotImplementedError, match="does not simulate"):
        crop_model("WH", "MZCER048")


def test_tabex_interpolates_and_extends_the_first_and_last_segments():
    x = [0.0, 0.0, 220.0, 330.0, 9999.0]
    y = [0.0, 0.0, 0.85, 1.0, 1.08]
    assert tabex(y, x, 275.0, 4) == pytest.approx(0.925)
    assert tabex(y, x, 330.0, 4) == 1.0
    assert tabex(y, x, -110.0, 4) == pytest.approx(-0.425)  # Extended, not clipped


def test_curv_is_a_trapezoid_between_four_cardinal_values():
    assert curv("LIN", 6.2, 16.5, 33.0, 44.0, 6.2) == 0.0
    assert curv("LIN", 6.2, 16.5, 33.0, 44.0, 11.35) == pytest.approx(0.5)
    assert curv("lin", 6.2, 16.5, 33.0, 44.0, 25.0) == 1.0
    assert curv("LIN", 6.2, 16.5, 33.0, 44.0, 38.5) == pytest.approx(0.5)
    assert curv("LIN", 6.2, 16.5, 33.0, 44.0, 50.0) == 0.0
    assert curv("NON", 6.2, 16.5, 33.0, 44.0, 50.0) == 1.0
    assert curv("QDR", 6.2, 16.5, 33.0, 44.0, 20.0) == 1.0
    assert curv("QDR", 6.2, 16.5, 33.0, 44.0, 11.35) == pytest.approx(0.75)
    # A type in mixed case is none of DSSAT's: no response.
    assert curv("Lin", 6.2, 16.5, 33.0, 44.0, 50.0) == 1.0
