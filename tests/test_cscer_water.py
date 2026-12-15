"""CERES wheat and barley with the soil water balance, against DSSAT-CSM v4.8.6.4.

Each case is a treatment of an experiment distributed with DSSAT, run by DSSAT-CSM with the
simulation options WATER = Y and NITRO = N. Every day and every column of the daily output
files is compared at the precision DSSAT printed. See ``tests/data/README.md``.
"""

import pytest
from conftest import DATA, Case, check, load, printed_tolerance, read_inp, read_summary

from cropsimpy.core.simulation import SimulationResult, simulate
from cropsimpy.soil.soildyn import read_soil

# Values of Summary.OUT that cropsimpy computes: dates, yield and the water balance.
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
    "IR#M",
    "IRCM",
    "PRCM",
    "ETCM",
    "EPCM",
    "ESCM",
    "ROCM",
    "DRCM",
    "SWXM",
]


CASES = [
    Case(
        folder="ksas8101_water_trt1",
        experiment="KSAS8101.WHX",
        treatment=1,
        weather=("KSAS8101.WTH", "KSAS8201.WTH"),
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=261,
        crop_days=251,
        layers=9,
    ),
    Case(
        folder="ksas8101_water_trt4",
        experiment="KSAS8101.WHX",
        treatment=4,
        weather=("KSAS8101.WTH", "KSAS8201.WTH"),
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=261,
        crop_days=251,
        layers=9,
    ),
    Case(
        # Treatment 4 with 70% of the residues of the previous crop left on the surface.
        folder="ksas8101_water_mulch_trt4",
        experiment="KSAS8101.WHX",
        treatment=4,
        weather=("KSAS8101.WTH", "KSAS8201.WTH"),
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=261,
        crop_days=251,
        layers=9,
    ),
    Case(
        folder="swsw7501_water_trt1",
        experiment="SWSW7501.WHX",
        treatment=1,
        weather=("SWSW7501.WTH",),
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=102,
        crop_days=89,
        layers=9,
    ),
    Case(
        folder="iebr8201_water_trt1",
        experiment="IEBR8201.BAX",
        treatment=1,
        weather=("IEBR8201.WTH", "IEBR8301.WTH"),
        soil_file="IB.SOL",
        genotype="BACER048",
        days=199,
        crop_days=178,
        layers=8,
        # DSSAT printed 0.456 mm of soil evaporation and cropsimpy computes 0.45545: on the
        # day before, the top layer rounds to 0.121735 in DSSAT and to 0.121734 here.
        known={"ET.OUT": ["1983-026 ESAA"]},
    ),
    Case(
        folder="mtbo7701_water_trt1",
        experiment="MTBO7701.BAX",
        treatment=1,
        weather=("MTBO7701.WTH",),
        soil_file="IB.SOL",
        genotype="BACER048",
        days=122,
        crop_days=121,
        layers=9,
    ),
]


@pytest.fixture(scope="module", params=CASES, ids=lambda case: case.folder)
def case_and_result(request) -> tuple[Case, SimulationResult]:
    case = request.param
    return case, simulate(**load(DATA / case.folder, case))


def test_daily_growth_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "PlantGro.OUT", result.daily, case.crop_days, 49)
    assert len(codes) == 49  # Every column of PlantGro.OUT


def test_soil_water_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # One more record than days: the file starts with the initial conditions.
    codes = check(case, "SoilWat.OUT", result.soil_water, case.days + 1, 18 + case.layers)
    assert len(codes) == 18 + case.layers  # Every column of SoilWat.OUT
    assert {"SWTD", "SWXD", "ROFC", "DRNC", "PREC", "IRRC", "MWTD", "ROFD", "SW1D"} <= set(codes)


def test_evapotranspiration_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "ET.OUT", result.et, case.days, 24)
    assert len(codes) == 24  # Every column of ET.OUT
    assert {"EOAA", "EOPA", "EOSA", "ETAA", "EPAA", "ESAA", "EMAA", "ETAC"} <= set(codes)


def test_soil_temperature_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "SoilTemp.OUT", result.soil_temperature, case.days, 4 + case.layers)
    assert len(codes) == 4 + case.layers  # Every column of SoilTemp.OUT


def test_weather_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # All but VPDF, VPD, OZON7 and WDATE, which cropsimpy does not produce.
    codes = check(case, "Weather.OUT", result.weather, case.days, 19)
    assert len(codes) == 23


def test_season_results_match_dssat_summary(case_and_result):
    case, result = case_and_result
    expected = read_summary(DATA / case.folder / "Summary.OUT")
    for code in SUMMARY_CODES:
        printed = expected[code]
        assert result.summary[code] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), code


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.folder)
def test_soil_and_initial_water_are_those_dssat_passes_to_its_modules(case):
    # DSSAT48.INP holds the soil on the model's layers and the initial soil water as DSSAT's
    # input module hands them over, with the decimals that reach the model.
    sections = read_inp(DATA / case.folder / "DSSAT48.INP")
    arguments = load(DATA / case.folder, case)
    experiment = arguments["experiment"]
    treatment = experiment.treatment(case.treatment)
    soilprop, sw = read_soil(
        arguments["soil"], "2", "Y", experiment.initial_condition(treatment.ic)
    )

    layers = [line for line in sections["*SOIL"][3:] if line.strip()][: case.layers]
    assert soilprop.nlayr == len(layers) == case.layers
    for number, line in enumerate(layers, start=1):
        ds, ll, dul, sat, wr, _, bd = (float(line[a : a + 6]) for a in range(0, 48, 6) if a != 6)
        assert soilprop.ds[number] == ds
        assert soilprop.ll[number] == ll
        assert soilprop.dul[number] == dul
        assert soilprop.sat[number] == sat
        assert soilprop.wr[number] == wr
        # A bulk density that the profile does not give gets the default of SOILDYN.
        assert soilprop.bd[number] == (bd if bd >= 0.001 else 1.2)

    initial = sections["*INITIAL CONDITIONS"][1 : case.layers + 1]
    for number, line in enumerate(initial, start=1):
        expected = float(line[9:14])
        if number > 1:
            # Below the top layer, the soil starts no drier than its lower limit.
            expected = max(expected, soilprop.ll[number])
        assert sw[number] == expected


# ----------------------------------------------------------------------------------------------
# Options of the water balance that are not ported.

KSAS = CASES[0]


def ksas(**changes: str) -> dict:
    """Return the arguments of the first case with some simulation controls changed."""
    arguments = load(DATA / KSAS.folder, KSAS)
    controls = arguments["experiment"].simulation_control(1)
    for name, value in changes.items():
        for line in (controls.options, controls.methods, controls.management):
            if hasattr(line, name):
                setattr(line, name, value)
    return arguments


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("mesom", "P"),  # CENTURY organic matter
        ("irrig", "A"),  # Automatic irrigation
        ("resid", "A"),  # Automatic residue application
    ],
)
def test_an_option_that_is_not_ported_is_refused(option, value):
    with pytest.raises(NotImplementedError):
        simulate(**ksas(**{option: value}))


def test_flood_operations_are_refused():
    arguments = ksas() | {"treatment": 4}
    arguments["experiment"].irrigation(1).events[0].irop = "IR009"  # Bund height
    with pytest.raises(NotImplementedError, match="IR009"):
        simulate(**arguments)
