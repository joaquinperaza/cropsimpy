"""CERES-Maize with the soil water balance, against DSSAT-CSM v4.8.6.4.

Each case is a treatment of a maize experiment distributed with DSSAT, run by DSSAT-CSM with the
simulation options WATER = Y and NITRO = N. Every day and every column of the daily output
files is compared at the precision DSSAT printed. See ``tests/data/README.md``.
"""

from datetime import date

import pytest
from conftest import DATA, Case, check, load, printed_tolerance, read_inp, read_summary

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.core.simulation import Land, SimulationResult, simulate
from cropsimpy.management.experiment import AutomaticHarvest, Harvest, HarvestEvent
from cropsimpy.management.harvest import AutHar

# Values of Summary.OUT that cropsimpy computes with a water balance and without a nitrogen
# balance: dates, yield and its components, the water balance, the organic matter of the
# soil, the productivity of the water, the environment from planting to harvest and how the
# crop ended.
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
    "NFXM",
    "NUCM",
    "CNAM",
    "GNAM",
    "RECM",
    "OCTAM",
    "OCAM",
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
        # Rainfed: severe water stress.
        folder="ufga8201_water_trt1",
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
        # Sixteen irrigations.
        folder="ufga8201_water_trt4",
        experiment="UFGA8201.MZX",
        treatment=4,
        weather=("UFGA8201.WTH",),
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=130,
        crop_days=129,
        layers=9,
    ),
    Case(
        # Soil evaporation by the Suleiman-Ritchie method, and a third of the irrigation: the
        # crop matures early because its grain stops filling.
        folder="siaz9501_water_trt3",
        experiment="SIAZ9501.MZX",
        treatment=3,
        weather=("SIAZ9501.WTH",),
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=104,
        crop_days=103,
        layers=7,
    ),
    Case(
        # Rainfed, with the simulation started 12 days before planting.
        folder="brpi0202_water_trt1",
        experiment="BRPI0202.MZX",
        treatment=1,
        weather=("BRPI0201.WTH",),
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=131,
        crop_days=119,
        layers=8,
    ),
]


@pytest.fixture(scope="module", params=CASES, ids=lambda case: case.folder)
def case_and_result(request) -> tuple[Case, SimulationResult]:
    case = request.param
    return case, simulate(**load(DATA / case.folder, case))


def test_daily_growth_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # 40 columns and the root length density of the layers.
    columns = 40 + case.layers
    codes = check(case, "PlantGro.OUT", result.daily, case.crop_days, columns)
    assert len(codes) == columns  # Every column of PlantGro.OUT
    assert {"WSPD", "WSGD", "EWSD", "RDPD", "RL1D", "SNW1C"} <= set(codes)


def test_soil_water_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # One more record than days: the file starts with the initial conditions.
    codes = check(case, "SoilWat.OUT", result.soil_water, case.days + 1, 18 + case.layers)
    assert len(codes) == 18 + case.layers  # Every column of SoilWat.OUT
    assert {"SWTD", "SWXD", "ROFC", "DRNC", "PREC", "IRRC", "MWTD", "ROFD", "SW1D"} <= set(codes)


def test_evapotranspiration_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # With the Suleiman-Ritchie method the file also has the evaporation of each layer and
    # the root water uptake, actual and potential.
    by_layer = case.layers + 2 if "ES1D" in result.et[0] else 0
    codes = check(case, "ET.OUT", result.et, case.days, 24 + by_layer)
    assert len(codes) == 24 + by_layer  # Every column of ET.OUT
    assert {"EOAA", "EOPA", "EOSA", "ETAA", "EPAA", "ESAA", "EMAA", "ETAC"} <= set(codes)
    assert bool(by_layer) == (case.folder == "siaz9501_water_trt3")
    if by_layer:
        assert {"ES1D", f"ES{case.layers}D", "TRWUD", "TWUPD"} <= set(codes)
        for day in result.et:
            # Suleiman-Ritchie accumulates ES in REAL. When potential evaporation
            # caps ES, DSSAT assigns EOS to ES and scales each layer separately.
            # The layer values and EOS have already been checked against ET.OUT.
            total = 0.0
            for layer in range(1, case.layers + 1):
                total = single(total + day[f"ES{layer}D"])
            assert day["ESAA"] <= day["EOSA"]
            if day["ESAA"] < day["EOSA"]:
                assert day["ESAA"] == total


def test_soil_temperature_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "SoilTemp.OUT", result.soil_temperature, case.days, 4 + case.layers)
    assert len(codes) == 4 + case.layers  # Every column of SoilTemp.OUT


def test_mulch_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "Mulch.OUT", result.mulch, case.days + 1, 7)
    assert len(codes) == 7  # Every column of Mulch.OUT


def test_season_results_match_dssat_summary(case_and_result):
    case, result = case_and_result
    expected = read_summary(DATA / case.folder / "Summary.OUT")
    for code in SUMMARY_CODES:
        printed = expected[code]
        assert result.summary[code] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), code


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.folder)
def test_methods_and_harvest_are_those_dssat_passes_to_its_modules(case):
    # DSSAT48.INP holds the simulation controls as DSSAT's input module hands them over.
    sections = read_inp(DATA / case.folder / "DSSAT48.INP")
    values = load(DATA / case.folder, case)
    land = Land(values.pop("experiment"), values.pop("treatment"), **values)
    methods = sections["*SIMULATION CONTROL"][2].split()
    assert land.spam.meevp == methods[3] == "R"
    assert land.spam.mesev == methods[9]
    # No harvest level: all the grain and none of the by-product are harvested, at maturity.
    assert sections["*HARVEST"] == []
    assert land.authar.ihari == sections["*SIMULATION CONTROL"][3].split()[4] == "M"
    assert land.authar.harvfrac == (1.0, 0.0)
    assert land.plant.model == "MZCER"
    # The crop gives its extinction coefficient to the soil-plant-atmosphere module.
    kcan = values["ecotype"].coefficients["KCAN"]
    land.run(Phase.SEASINIT, SimulationResult())
    assert (
        land.plant.ktrans == land.plant.ksevap == single(single(single(kcan) / single(0.93)) * 0.75)
    )
    assert land.plant.pormin == single(0.05)
    assert land.plant.rwumx == single(0.03)


# ----------------------------------------------------------------------------------------------
# The end of the season (AUTHAR)


def harvest(day: date, hpc: float | None = None, hbpc: float | None = None) -> Harvest:
    return Harvest(level=1, events=[HarvestEvent(hdate=day, hpc=hpc, hbpc=hbpc)])


def test_harvest_at_maturity_ends_the_season_on_the_day_the_crop_matures():
    authar = AutHar(None, AutomaticHarvest(hpcnp=100.0, hpcnr=0.0), "M", 1982056)
    assert authar.harvfrac == (1.0, 0.0)
    assert authar.integr(1982100, -99, -99) == -99
    assert authar.integr(1982185, 1982185, 1) == 1982185
    assert authar.cropstatus == 1


def test_harvest_on_the_reported_date_ends_the_season_then_mature_or_not():
    authar = AutHar(harvest(date(1999, 10, 31), None, 40.0), None, "R", 1999115)
    # The product harvested defaults to all of it. HARVFRAC is a REAL.
    assert authar.harvfrac == (1.0, single(0.4))
    assert authar.integr(1999302, 1999302, 1) == -99  # Mature, and waiting for the harvest
    assert authar.integr(1999304, 1999302, 1) == 1999304
    assert authar.cropstatus == 2


def test_a_crop_that_fails_to_germinate_or_emerge_ends_the_season():
    for status in (12, 13):
        authar = AutHar(None, None, "M", 1982056)
        assert authar.integr(1982080, 1982080, status) == 1982080


def test_harvest_options_need_their_data():
    with pytest.raises(ValueError, match="HLAST"):
        AutHar(None, None, "A", 1982056)
    for option in ("D", "G", "R"):
        with pytest.raises(ValueError, match="harvest level"):
            AutHar(None, None, option, 1982056)
    with pytest.raises(ValueError, match="harvest date"):
        AutHar(Harvest(level=1, events=[]), None, "R", 1982056)


# ----------------------------------------------------------------------------------------------
# Options that are not ported for maize.

UFGA = CASES[0]


def ufga(**changes: str) -> dict:
    """Return the arguments of the first case with some simulation controls changed."""
    values = load(DATA / UFGA.folder, UFGA)
    controls = values["experiment"].simulation_control(1)
    for name, value in changes.items():
        for line in (controls.general, controls.options, controls.methods, controls.management):
            if hasattr(line, name):
                setattr(line, name, value)
    return values


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("evapo", "Z"),  # The hourly energy balance (ETPHOT), with leaf photosynthesis
    ],
)
def test_an_option_that_is_not_ported_is_refused(option, value):
    with pytest.raises(NotImplementedError):
        simulate(**ufga(**{option: value}))


def test_the_ixim_model_requires_its_own_ecotype():
    with pytest.raises(ValueError, match="MZIXM.*PSTM.*PEAR"):
        simulate(**ufga(smodel="MZIXM048"))


def test_missing_pest_observations_are_reported_even_without_nitrogen():
    with pytest.raises(ValueError, match="FileT"):
        simulate(**ufga(dises="Y"))


def test_a_planting_without_population_or_depth_is_refused():
    values = ufga()
    planting = values["experiment"].planting(1)
    planting.ppop = planting.ppoe = None
    with pytest.raises(ValueError, match="plant population"):
        simulate(**values)

    values = ufga()
    values["experiment"].planting(1).pldp = None
    with pytest.raises(ValueError, match="planting depth"):
        simulate(**values)


def test_the_population_at_emergence_counts_and_the_row_spacing_has_a_default():
    # The input module of DSSAT gives the model the plants at emergence, or those at seeding
    # if they are missing, and the row spacing of a square arrangement if it is missing.
    values = ufga()
    planting = values["experiment"].planting(1)
    planting.ppop, planting.ppoe, planting.plrs = 9.0, 6.0, None
    land = Land(values.pop("experiment"), values.pop("treatment"), **values)
    state = land.plant.mzcer.state
    assert state.pltpop == 6.0
    assert state.rowspc == 41.0  # 100 / sqrt(6) = 40.8, written without decimals

    values = ufga()
    planting = values["experiment"].planting(1)
    planting.ppop, planting.ppoe = 9.0, None
    land = Land(values.pop("experiment"), values.pop("treatment"), **values)
    assert land.plant.mzcer.state.pltpop == 9.0
