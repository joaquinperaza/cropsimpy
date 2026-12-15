"""CERES wheat and barley with the water and nitrogen balances, against DSSAT-CSM v4.8.6.4.

Two tiers. In the first, treatments of experiments distributed with DSSAT were run by DSSAT-CSM
one at a time, and every day and every column of the daily output files is compared at the
precision DSSAT printed. In the second, DSSAT-CSM ran every treatment of the wheat and barley
experiments, and the end-of-season results of each one are compared. See
``tests/data/README.md``.
"""

from dataclasses import dataclass, field

import pytest
from conftest import (
    DATA,
    INPUTS,
    Case,
    arguments,
    check,
    load,
    printed_tolerance,
    read_inp,
    read_summary,
)

from cropsimpy.core.phases import Phase
from cropsimpy.core.simulation import Land, SimulationResult, simulate
from cropsimpy.management.experiment import Experiment, Fertilizer, FertilizerApplication

# Values of Summary.OUT that cropsimpy computes: dates, yield and its components, the water
# balance, the nitrogen applied, taken up, leached and left, the organic matter of the soil
# and the productivity of water and nitrogen.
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
    "NI#M",
    "NICM",
    "NUCM",
    "NLCM",
    "NIAM",
    "NMINC",
    "CNAM",
    "GNAM",
    "N2OEM",
    "RECM",
    "ONTAM",
    "ONAM",
    "OCTAM",
    "OCAM",
    "CO2EM",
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
]

KSAS_WEATHER = ("KSAS8101.WTH", "KSAS8201.WTH")

# ----------------------------------------------------------------------------------------------
# First tier: daily comparison.
#
# The values listed as known differences are all in N2O.OUT, but for one of ET.OUT, and have
# one cause: DSSAT rounds the water content of each soil layer to six decimals every day, and
# it computes in single precision, so now and then a layer rounds to the other side (see the
# README). Denitrification, and the gases that come from it, start when the water content
# exceeds the drained upper limit and grow with the excess: just above the limit, one unit of
# the sixth decimal changes them by more than what DSSAT prints. With DSSAT's water contents
# every value of every file agrees.

CASES = [
    Case(
        # No fertilizer, rainfed.
        folder="ksas8101_trt1",
        experiment="KSAS8101.WHX",
        treatment=1,
        weather=KSAS_WEATHER,
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=261,
        crop_days=251,
        layers=9,
    ),
    Case(
        # 180 kg N/ha as ammonium nitrate, half at planting and half in February, rainfed.
        folder="ksas8101_trt3",
        experiment="KSAS8101.WHX",
        treatment=3,
        weather=KSAS_WEATHER,
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=261,
        crop_days=251,
        layers=9,
        known={
            "N2O.OUT": [
                "1981-340 NDN6D",  # DSSAT 2.9 cropsimpy 2.8493
                "1981-344 NOFLD",  # DSSAT 54.79 cropsimpy 54.779
                "1981-349 N2FLD",  # DSSAT 17.27 cropsimpy 17.263
                "1982-004 NOFLD",  # DSSAT 22.21 cropsimpy 22.221
                "1982-004 NOF7D",  # DSSAT 5.5 cropsimpy 5.5508
                "1982-052 N2ODD",  # DSSAT 0.99 cropsimpy 0.98485
                "1982-052 NOFLD",  # DSSAT 7.40 cropsimpy 7.3939
                "1982-054 NOFLD",  # DSSAT 21.00 cropsimpy 20.991
                "1982-057 NOFLD",  # DSSAT 72.94 cropsimpy 72.927
                "1982-060 NOFLD",  # DSSAT 19.72 cropsimpy 19.731
                "1982-062 NDND",  # DSSAT 4.1 cropsimpy 4.0492
                "1982-062 NDN9D",  # DSSAT 4.1 cropsimpy 4.0492
                "1982-062 N2F9D",  # DSSAT 3.2 cropsimpy 3.1492
                "1982-077 N2F9D",  # DSSAT 1.9 cropsimpy 1.8488
                "1982-111 N2ODD",  # DSSAT 2.02 cropsimpy 2.0148
                "1982-112 NOFLD",  # DSSAT 15.22 cropsimpy 15.213
                "1982-115 NOFLD",  # DSSAT 14.55 cropsimpy 14.543
                "1982-116 N2FLD",  # DSSAT 7.09 cropsimpy 7.0843
                "1982-116 NOFLD",  # DSSAT 13.44 cropsimpy 13.433
                "1982-117 NOFLD",  # DSSAT 8.66 cropsimpy 8.6513
                "1982-117 NDN9D",  # DSSAT 3.5 cropsimpy 3.4491
                "1982-118 N2FLD",  # DSSAT 7.19 cropsimpy 7.1827
                "1982-119 NOFLD",  # DSSAT 14.42 cropsimpy 14.437
                "1982-121 NOFLD",  # DSSAT 8.32 cropsimpy 8.311
                "1982-126 NOFLD",  # DSSAT 17.11 cropsimpy 17.102
                "1982-127 NOFLD",  # DSSAT 15.46 cropsimpy 15.45
                "1982-127 NOF9D",  # DSSAT 6.1 cropsimpy 6.0486
                "1982-129 NOFLD",  # DSSAT 16.55 cropsimpy 16.542
                "1982-131 NOFLD",  # DSSAT 16.48 cropsimpy 16.47
                "1982-133 NOFLD",  # DSSAT 15.67 cropsimpy 15.66
                "1982-134 NOFLD",  # DSSAT 18.58 cropsimpy 18.571
                "1982-135 NDND",  # DSSAT 8.8 cropsimpy 8.7486
                "1982-140 N2FLD",  # DSSAT 6.89 cropsimpy 6.884
                "1982-144 N2FLD",  # DSSAT 6.82 cropsimpy 6.8137
            ],
        },
    ),
    Case(
        # The same fertilizer, with three irrigations.
        folder="ksas8101_trt6",
        experiment="KSAS8101.WHX",
        treatment=6,
        weather=KSAS_WEATHER,
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=261,
        crop_days=251,
        layers=9,
        known={
            "N2O.OUT": [
                "1981-340 NDN6D",  # DSSAT 2.9 cropsimpy 2.8493
                "1981-344 NOFLD",  # DSSAT 54.79 cropsimpy 54.779
                "1981-349 N2FLD",  # DSSAT 17.27 cropsimpy 17.263
                "1982-004 NOFLD",  # DSSAT 22.21 cropsimpy 22.221
                "1982-004 NOF7D",  # DSSAT 5.5 cropsimpy 5.5508
                "1982-052 N2ODD",  # DSSAT 0.99 cropsimpy 0.98485
                "1982-052 NOFLD",  # DSSAT 7.40 cropsimpy 7.3939
                "1982-054 NOFLD",  # DSSAT 21.00 cropsimpy 20.991
                "1982-057 NOFLD",  # DSSAT 72.94 cropsimpy 72.927
                "1982-060 NOFLD",  # DSSAT 19.72 cropsimpy 19.731
                "1982-062 NDND",  # DSSAT 4.1 cropsimpy 4.0492
                "1982-062 NDN9D",  # DSSAT 4.1 cropsimpy 4.0492
                "1982-062 N2F9D",  # DSSAT 3.2 cropsimpy 3.1492
                "1982-077 N2F9D",  # DSSAT 1.9 cropsimpy 1.8488
                "1982-107 N2FLD",  # DSSAT 12.24 cropsimpy 12.232
                "1982-115 NOFLD",  # DSSAT 17.93 cropsimpy 17.937
            ],
        },
    ),
    Case(
        # Barley with fertilizer broadcast and not incorporated: the oxidized layer at the
        # soil surface and the loss of ammonia.
        folder="iebr8201_trt3",
        experiment="IEBR8201.BAX",
        treatment=3,
        weather=("IEBR8201.WTH", "IEBR8301.WTH"),
        soil_file="IB.SOL",
        genotype="BACER048",
        days=199,
        crop_days=178,
        layers=8,
    ),
    Case(
        # Treatment 3 of KSAS8101 with urea instead of ammonium nitrate, the second application
        # left on the surface: hydrolysis of urea in the soil and in the oxidized layer.
        folder="ksas8101_urea_trt3",
        experiment="KSAS8101.WHX",
        treatment=3,
        weather=KSAS_WEATHER,
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=261,
        crop_days=251,
        layers=9,
        known={
            "N2O.OUT": [
                "1981-338 NDN5D",  # DSSAT 3.8 cropsimpy 3.7485
                "1981-340 NOFLD",  # DSSAT 54.75 cropsimpy 54.736
                "1981-342 NOFLD",  # DSSAT 57.60 cropsimpy 57.589
                "1981-344 NOFLD",  # DSSAT 53.10 cropsimpy 53.086
                "1981-346 N2ODD",  # DSSAT 6.13 cropsimpy 6.1236
                "1981-349 NOFLD",  # DSSAT 37.46 cropsimpy 37.499
                "1982-080 NOF9D",  # DSSAT 5.9 cropsimpy 5.8488
                "1982-084 N2FLD",  # DSSAT 2.48 cropsimpy 2.4743
                "1982-096 NOF9D",  # DSSAT 5.3 cropsimpy 5.2494
                "1982-109 NOFLD",  # DSSAT 18.51 cropsimpy 18.503
                "1982-118 NOFLD",  # DSSAT 8.26 cropsimpy 8.2532
                "1982-120 NOFLD",  # DSSAT 11.58 cropsimpy 11.595
                "1982-121 N2ODD",  # DSSAT 1.75 cropsimpy 1.7448
                "1982-125 N2FLD",  # DSSAT 7.43 cropsimpy 7.4238
                "1982-131 NOFLD",  # DSSAT 15.87 cropsimpy 15.863
                "1982-134 N2ODD",  # DSSAT 1.84 cropsimpy 1.8347
                "1982-137 N2FLD",  # DSSAT 6.62 cropsimpy 6.614
                "1982-140 NOFLD",  # DSSAT 18.46 cropsimpy 18.453
                "1982-140 N2F9D",  # DSSAT 3.1 cropsimpy 3.0489
                "1982-141 NOF9D",  # DSSAT 6.3 cropsimpy 6.2493
                "1982-144 NOFLD",  # DSSAT 17.80 cropsimpy 17.793
                "1982-146 N2F9D",  # DSSAT 3.0 cropsimpy 2.949
                "1982-163 NOFLD",  # DSSAT 18.70 cropsimpy 18.693
                "1982-164 NOFLD",  # DSSAT 18.40 cropsimpy 18.391
                "1982-165 NOFLD",  # DSSAT 17.61 cropsimpy 17.602
                "1982-168 NOFLD",  # DSSAT 16.52 cropsimpy 16.51
                "1982-168 NOF8D",  # DSSAT 3.6 cropsimpy 3.5474
                "1982-169 NOFLD",  # DSSAT 16.84 cropsimpy 16.83
                "1982-170 N2FLD",  # DSSAT 6.97 cropsimpy 6.9639
                "1982-170 NOFLD",  # DSSAT 16.76 cropsimpy 16.751
                "1982-171 NOFLD",  # DSSAT 15.83 cropsimpy 15.82
                "1982-172 N2F7D",  # DSSAT 1.6 cropsimpy 1.5489
                "1982-173 NOFLD",  # DSSAT 14.97 cropsimpy 14.962
            ],
            "ET.OUT": [
                "1982-115 ESAA",  # DSSAT 0.075 cropsimpy 0.07445
            ],
        },
    ),
    Case(
        # Treatment 6 of KSAS8101 on a soil with very little organic carbon and without
        # residues of a previous crop: the organic matter of the soil increases, and with it
        # the thickness of the layers and their bulk density and water limits change.
        folder="ksas8101_lowoc_trt6",
        experiment="KSAS8101.WHX",
        treatment=6,
        weather=KSAS_WEATHER,
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=261,
        crop_days=251,
        layers=9,
        known={
            "N2O.OUT": [
                "1982-143 NOFLD",  # DSSAT 0.99 cropsimpy 0.99514
            ],
        },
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
    assert {"NFTD", "NFPD", "NFGD", "NUPRD"} <= set(codes)


def test_plant_nitrogen_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "PlantN.OUT", result.plant_n, case.crop_days, 32)
    assert len(codes) == 32  # Every column of PlantN.OUT
    assert {"NUAC", "CNAD", "LNAD", "SNAD", "HNAD", "RNAD", "LN%D", "HN%D", "NDEMD"} <= set(codes)


def test_soil_nitrogen_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # One more record than days: the file starts with the initial conditions. Nitrate,
    # ammonium and their sum are printed for every layer.
    columns = 18 + 3 * case.layers
    codes = check(case, "SoilNi.OUT", result.soil_n, case.days + 1, columns)
    assert len(codes) == columns  # Every column of SoilNi.OUT
    assert {"NAPC", "NIAD", "NITD", "NHTD", "NMNC", "NITC", "NDNC", "NIMC", "AMLC"} <= set(codes)
    assert {"NUCM", "NLCC", "NI1D", "NH1D", "NT1D"} <= set(codes)


def test_nitrogen_gases_match_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # Denitrification, nitrification and the fluxes of N2O, N2 and NO are printed by layer.
    columns = 21 + 5 * case.layers
    codes = check(case, "N2O.OUT", result.n2o, case.days, columns)
    assert len(codes) == columns  # Every column of N2O.OUT
    assert {"N2OEC", "N2EC", "NOEC", "NDNC", "NITC", "N2OGED", "NDND", "NITRD"} <= set(codes)


def test_soil_water_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "SoilWat.OUT", result.soil_water, case.days + 1, 18 + case.layers)
    assert len(codes) == 18 + case.layers  # Every column of SoilWat.OUT


def test_evapotranspiration_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "ET.OUT", result.et, case.days, 24)
    assert len(codes) == 24  # Every column of ET.OUT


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


def test_nitrogen_balance_of_the_soil_matches_dssat(case_and_result):
    # SoilNBalSum.OUT: the N of the soil at the start and at the end of the season, by pool,
    # what was added and taken, and the balance, which DSSAT and cropsimpy close to 0.00.
    case, result = case_and_result
    lines = (DATA / case.folder / "SoilNBalSum.OUT").read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    expected = dict(zip(header[4:], lines[-1].split()[4:]))  # After run, file, treatment, crop
    assert len(expected) == len(result.n_balance) == 26
    for code, printed in expected.items():
        assert result.n_balance[code] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), code
    assert float(expected["InNBal"]) == float(expected["OrgNBal"]) == 0.0


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.folder)
def test_initial_nitrogen_and_fertilizer_are_those_dssat_passes_to_its_modules(case):
    # DSSAT48.INP holds the initial ammonium and nitrate on the model's layers and the
    # fertilizer applications as DSSAT's input module hands them over.
    sections = read_inp(DATA / case.folder / "DSSAT48.INP")
    land = make_land(case)

    initial = sections["*INITIAL CONDITIONS"][1 : case.layers + 1]
    assert len(initial) == land.soilprop.nlayr == case.layers
    for number, line in enumerate(initial, start=1):
        assert land.soilni.nh4_init[number] == float(line[14:20])
        assert land.soilni.no3_init[number] == float(line[20:26])

    applications = [line for line in sections["*FERTILIZERS"] if line.strip()]
    fert = land.fert
    assert len(applications) == len(fert.fday)
    for number, line in enumerate(applications):
        assert fert.fday[number] == int(line[3:10])
        assert f"FE{fert.fertyp[number]:03d}" == line[11:16]
        assert f"AP{fert.metfer[number]:03d}" == line[17:22]
        assert fert.ferdep[number] == float(line[23:28])
        assert fert.anfer[number] == float(line[29:34])


def make_land(case: Case) -> Land:
    values = load(DATA / case.folder, case)
    return Land(values.pop("experiment"), values.pop("treatment"), **values)


def test_soil_layers_change_with_the_organic_matter_as_in_dssat():
    # DSSAT does not print the properties of the layers that it updates with the organic
    # matter. These values were printed by a DSSAT-CSM built with a WRITE statement added to
    # SOILDYN.for, for the rate calculations of day 150 of 1982: seven significant digits, in
    # single precision.
    land = make_land(CASES[5])
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    while land.yrdoy < 1982150:
        land.next_day()
        land.run(Phase.RATE, result)
        if land.yrdoy < 1982150:
            land.run(Phase.INTEGR, result)
            land.run(Phase.OUTPUT, result)

    soildyn = land.soildyn
    for layer, bd, dlayr, dul, ll in [
        (1, 1.149960279, 5.000081539, 0.2250063866, 0.07199964672),
        (2, 1.149958730, 10.00016975, 0.2250066400, 0.07199963927),
        (3, 1.159966588, 15.00020695, 0.2400053740, 0.06999970973),
    ]:
        assert soildyn.bd_som[layer] == pytest.approx(bd, rel=2.0e-6)
        assert soildyn.dlayr_som[layer] == pytest.approx(dlayr, rel=2.0e-6)
        assert soildyn.dul_som[layer] == pytest.approx(dul, rel=2.0e-6)
        assert soildyn.ll_som[layer] == pytest.approx(ll, rel=2.0e-6)
        # The layer is thicker, and lighter, than at the start of the season.
        assert soildyn.dlayr_som[layer] > soildyn.dlayr_init[layer]
        assert soildyn.bd_som[layer] < soildyn.bd_init[layer]


# ----------------------------------------------------------------------------------------------
# Second tier: every treatment of the wheat and barley experiments distributed with DSSAT, run
# by DSSAT-CSM in one go (mode A). The end-of-season results of each one are compared.


@dataclass
class WholeExperiment:
    folder: str  # Under tests/data: the experiment file and DSSAT's Summary.OUT
    filex: str
    weather: tuple[str, ...]
    soil_file: str
    genotype: str
    treatments: int  # Number of treatments
    # Treatments that need something that is not ported, with what the error says.
    not_ported: dict[int, str] = field(default_factory=dict)


EXPERIMENTS = [
    # Wheat, Ashland, Kansas, 1981-82: 0, 60 and 180 kg N/ha, rainfed and irrigated.
    WholeExperiment("ksas8101_experiment", "KSAS8101.WHX", KSAS_WEATHER, "SOIL.SOL", "WHCER048", 6),
    # Wheat, Swift Current, Saskatchewan, 1975: 0 to 164 kg N/ha, rainfed and irrigated.
    WholeExperiment(
        "swsw7501_experiment", "SWSW7501.WHX", ("SWSW7501.WTH",), "SOIL.SOL", "WHCER048", 14
    ),
    # Wheat, Rothamsted, England, 1974-75: 0 to 210 kg N/ha.
    WholeExperiment(
        "roro7401_experiment",
        "RORO7401.WHX",
        ("RORO7401.WTH", "RORO7501.WTH"),
        "SOIL.SOL",
        "WHCER048",
        8,
    ),
    # Barley, Breda, Syria, 1982-83: two cultivars, without N and with 40 kg N/ha broadcast.
    WholeExperiment(
        "iebr8201_experiment",
        "IEBR8201.BAX",
        ("IEBR8201.WTH", "IEBR8301.WTH"),
        "IB.SOL",
        "BACER048",
        4,
    ),
    # Barley, Bozeman, Montana, 1977: 0 to 150 kg N/ha as ammonium sulfate, split in several ways.
    WholeExperiment(
        "mtbo7701_experiment", "MTBO7701.BAX", ("MTBO7701.WTH",), "IB.SOL", "BACER048", 9
    ),
]

TREATMENTS = [
    (experiment, treatment)
    for experiment in EXPERIMENTS
    for treatment in range(1, experiment.treatments + 1)
]


@pytest.mark.parametrize("experiment", EXPERIMENTS, ids=lambda experiment: experiment.folder)
def test_every_treatment_of_the_experiment_is_compared(experiment):
    # No treatment is left out: those of the experiment file are those DSSAT ran.
    folder = DATA / experiment.folder
    numbers = [
        treatment.n for treatment in Experiment.from_filex(folder / experiment.filex).treatments
    ]
    assert numbers == list(range(1, experiment.treatments + 1))
    ran = [
        read_summary(folder / "Summary.OUT", run)["TRNO"] for run in range(experiment.treatments)
    ]
    assert ran == [str(number) for number in numbers]
    # The experiment file is the one distributed with DSSAT.
    assert (folder / experiment.filex).read_bytes() == (INPUTS / experiment.filex).read_bytes()


@pytest.mark.parametrize(
    ("experiment", "treatment"),
    TREATMENTS,
    ids=lambda value: value.folder if isinstance(value, WholeExperiment) else str(value),
)
def test_season_results_of_every_treatment_match_dssat_summary(experiment, treatment):
    folder = DATA / experiment.folder
    values = arguments(
        folder / experiment.filex,
        treatment,
        experiment.weather,
        experiment.soil_file,
        experiment.genotype,
    )
    if treatment in experiment.not_ported:
        with pytest.raises(NotImplementedError, match=experiment.not_ported[treatment]):
            simulate(**values)
        return

    result = simulate(**values)
    expected = read_summary(folder / "Summary.OUT", treatment - 1)
    assert expected["TRNO"] == str(treatment)
    for code in SUMMARY_CODES:
        printed = expected[code]
        assert result.summary[code] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), code


# ----------------------------------------------------------------------------------------------
# Options of the nitrogen balance that are not ported.

KSAS3 = CASES[1]


def ksas3(**changes) -> dict:
    """Return the arguments of treatment 3 of KSAS8101 with some simulation controls changed."""
    values = load(DATA / KSAS3.folder, KSAS3)
    controls = values["experiment"].simulation_control(1)
    for name, value in changes.items():
        for line in (controls.options, controls.methods, controls.management):
            if hasattr(line, name):
                setattr(line, name, value)
    return values


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("ferti", "A"),  # Automatic fertilization
        ("ferti", "D"),  # Fertilizer on days after planting
        ("nswit", 7),  # No loss of ammonia from the floodwater: flooded fields
        ("phosp", "Y"),  # Phosphorus
        ("potas", "Y"),  # Potassium
        ("mesom", "P"),  # CENTURY organic matter
        ("resid", "R"),  # Residue applications (with a residue level)
    ],
)
def test_an_option_that_is_not_ported_is_refused(option, value):
    values = ksas3(**{option: value})
    if option in ("resid", "till"):
        treatment = values["experiment"].treatment(3)
        treatment.mr = treatment.mt = 1
    with pytest.raises(NotImplementedError):
        simulate(**values)


@pytest.mark.parametrize(
    ("material", "method", "message"),
    [
        ("FE202", "AP002", "inhibitors"),  # Urea with a urease inhibitor
        ("FE203", "AP002", "inhibitors"),  # Urea with a nitrification inhibitor
        ("FE201", "AP002", "slow-release"),
        ("FE001", "AP005", "AP005"),  # In the irrigation water
        ("FE001", "AP006", "AP006"),  # Foliar spray
    ],
)
def test_a_fertilizer_or_an_application_method_that_is_not_ported_is_refused(
    material, method, message
):
    values = ksas3()
    application = values["experiment"].fertilizer(3).applications[0]
    application.fmcd = material
    application.facd = method
    with pytest.raises(NotImplementedError, match=message):
        simulate(**values)


def test_a_soil_analysis_is_refused():
    values = ksas3()
    values["experiment"].treatment(3).sa = 1
    with pytest.raises(NotImplementedError, match="soil analyses"):
        simulate(**values)


def test_without_a_water_balance_there_is_no_nitrogen_balance():
    # As in DSSAT: WATER = N switches the nitrogen balance off.
    result = simulate(**ksas3(water="N"))
    assert result.soil_n == result.plant_n == result.n2o == []
    assert result.n_balance == {}
    assert "NICM" not in result.summary.values


def test_fertilizer_that_is_fully_incorporated_is_spread_over_the_layers():
    # 90 kg N/ha as ammonium nitrate incorporated to 15 cm: half nitrate, half ammonium, in
    # proportion to the thickness of the two layers of the top 15 cm (5 and 10 cm).
    land = make_land(KSAS3)
    fertdata = land.fert.rate(1981289, land.soilprop.nlayr, land.soilprop.dlayr)
    assert fertdata.fertday == 1981289
    assert fertdata.addsno3[1:4] == pytest.approx([15.0, 30.0, 0.0])
    assert fertdata.addsnh4[1:4] == pytest.approx([15.0, 30.0, 0.0])
    assert sum(fertdata.addurea) == 0.0
    assert not fertdata.uninco
    assert (fertdata.amtfer, fertdata.napfer) == (90.0, 1)

    # On a day without an application nothing is added.
    fertdata = land.fert.rate(1981290, land.soilprop.nlayr, land.soilprop.dlayr)
    assert fertdata.fertday == 0
    assert sum(fertdata.addsno3) == sum(fertdata.addsnh4) == 0.0


def test_fertilizer_left_on_the_surface_goes_to_the_top_layer_and_the_oxidized_layer():
    level = Fertilizer(
        level=1,
        applications=[
            FertilizerApplication(
                fdate=Experiment.from_filex(INPUTS / "KSAS8101.WHX").planting(1).pdate,
                fmcd="FE005",
                facd="AP001",
                fdep=0.0,
                famn=40.4,
            )
        ],
    )
    land = make_land(KSAS3)
    fert = type(land.fert)(level, "R", land.yrsim)
    fertdata = fert.rate(1981289, land.soilprop.nlayr, land.soilprop.dlayr)
    # The amount reaches the module without decimals; urea is all urea.
    assert fertdata.addurea[1] == fertdata.addoxu == 40.0
    assert sum(fertdata.addurea[2:]) == 0.0
    assert fertdata.uninco
