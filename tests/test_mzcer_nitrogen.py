"""CERES-Maize with the water and nitrogen balances, against DSSAT-CSM v4.8.6.4.

Two tiers. In the first, treatments of maize experiments distributed with DSSAT were run by
DSSAT-CSM one at a time, and every day and every column of the daily output files is compared
at the precision DSSAT printed. In the second, DSSAT-CSM ran every treatment of every maize
experiment, and the end-of-season results of each one are compared, or the treatment is shown
to be refused because it needs something that is not ported. See ``tests/data/README.md``.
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

from cropsimpy.core.simulation import Land, SimulationResult, simulate
from cropsimpy.management.experiment import Experiment

# Values of Summary.OUT that cropsimpy computes: dates, yield and its components, the water
# balance, the nitrogen applied, taken up, leached and left, the organic matter of the soil,
# the productivity of water and nitrogen, the environment from planting to harvest and how
# the crop ended.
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
    "NFXM",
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
    "CH4EM",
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
]

# ----------------------------------------------------------------------------------------------
# First tier: daily comparison.
#
# The values listed as known differences have one cause: DSSAT rounds the water content of
# each soil layer to six decimals every day, and it computes in single precision, so now and
# then a layer rounds to the other side (see the README). With DSSAT's water contents every
# value of every file agrees.

UFGA_WEATHER = ("UFGA8201.WTH",)

CASES = [
    Case(
        # Rainfed, 116 kg N/ha: water stress.
        folder="ufga8201_trt1",
        experiment="UFGA8201.MZX",
        treatment=1,
        weather=UFGA_WEATHER,
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=130,
        crop_days=129,
        layers=9,
    ),
    Case(
        # Rainfed, 401 kg N/ha.
        folder="ufga8201_trt2",
        experiment="UFGA8201.MZX",
        treatment=2,
        weather=UFGA_WEATHER,
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=130,
        crop_days=129,
        layers=9,
        known={
            "N2O.OUT": [
                "1982-130 N2FLD",  # DSSAT 1.47, cropsimpy 1.4752
                "1982-163 N2FLD",  # DSSAT 1.57, cropsimpy 1.5753
            ],
        },
    ),
    Case(
        # Irrigated, 116 kg N/ha: nitrogen stress.
        folder="ufga8201_trt3",
        experiment="UFGA8201.MZX",
        treatment=3,
        weather=UFGA_WEATHER,
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=130,
        crop_days=129,
        layers=9,
    ),
    Case(
        # Irrigated, 401 kg N/ha.
        folder="ufga8201_trt4",
        experiment="UFGA8201.MZX",
        treatment=4,
        weather=UFGA_WEATHER,
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=130,
        crop_days=129,
        layers=9,
        known={
            "N2O.OUT": [
                "1982-094 NDN9D",  # DSSAT 0.8, cropsimpy 0.7498
                "1982-096 NDN9D",  # DSSAT 0.8, cropsimpy 0.7497
            ],
        },
    ),
    Case(
        # Zaragoza, Spain, 1995: full irrigation, 300 kg N/ha as urea, and the evaporation
        # from the soil by the Suleiman-Ritchie method.
        folder="siaz9501_trt1",
        experiment="SIAZ9501.MZX",
        treatment=1,
        weather=("SIAZ9501.WTH",),
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=143,
        crop_days=142,
        layers=7,
    ),
    Case(
        # Ames, Iowa, 1999: 224 kg N/ha as anhydrous ammonia, 7.5 plants per m2 and a soil of
        # 11 layers. The simulation starts 32 days before planting and the crop is harvested
        # on the reported date, two days after maturity.
        folder="iuaf9901_trt4",
        experiment="IUAF9901.MZX",
        treatment=4,
        weather=("IUAF9901.WTH",),
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=190,
        crop_days=158,
        layers=11,
        known={
            # The N concentration of the roots at the end of grain filling, when the roots
            # have given most of their nitrogen to the grain: a small difference of two
            # large numbers.
            "PlantN.OUT": [
                "1999-276 RN%D",  # DSSAT 5.36, cropsimpy 5.3521
                "1999-283 RN%D",  # DSSAT 5.40, cropsimpy 5.3910
                "1999-287 RN%D",  # DSSAT 5.45, cropsimpy 5.4441
                "1999-288 RN%D",  # DSSAT 5.48, cropsimpy 5.4709
                "1999-290 RN%D",  # DSSAT 5.53, cropsimpy 5.5243
                "1999-291 RN%D",  # DSSAT 5.56, cropsimpy 5.5519
                "1999-292 RN%D",  # DSSAT 5.59, cropsimpy 5.5797
                "1999-295 RN%D",  # DSSAT 5.67, cropsimpy 5.6640
                "1999-296 RN%D",  # DSSAT 5.70, cropsimpy 5.6924
                "1999-297 RN%D",  # DSSAT 5.73, cropsimpy 5.7210
                "1999-298 RN%D",  # DSSAT 5.76, cropsimpy 5.7498
            ],
            "N2O.OUT": [
                "1999-212 N2FLD",  # DSSAT 0.18, cropsimpy 0.17496
            ],
            # The water left in the top layer above air-dry: one millionth of 50 mm.
            "ET.OUT": [
                "1999-299 ETAA",  # DSSAT 0.051, cropsimpy 0.05045
                "1999-299 ESAA",  # DSSAT 0.051, cropsimpy 0.05045
            ],
        },
    ),
]


def shown(layers: int) -> int:
    """Return the number of layers that the daily files show: at least 4 and at most 10."""
    return min(10, max(4, layers))


@pytest.fixture(scope="module", params=CASES, ids=lambda case: case.folder)
def case_and_result(request) -> tuple[Case, SimulationResult]:
    case = request.param
    return case, simulate(**load(DATA / case.folder, case))


def test_daily_growth_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # 40 columns and the root length density of the layers.
    columns = 40 + shown(case.layers)
    codes = check(case, "PlantGro.OUT", result.daily, case.crop_days, columns)
    assert len(codes) == columns  # Every column of PlantGro.OUT
    assert {"LAID", "CWAD", "GWAD", "WSPD", "WSGD", "NSTD", "LN%D", "RDPD", "RL1D"} <= set(codes)


def test_plant_nitrogen_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "PlantN.OUT", result.plant_n, case.crop_days, 17)
    assert len(codes) == 17  # Every column of PlantN.OUT
    assert {"CNAD", "GNAD", "VNAD", "GN%D", "NUPC", "LNAD", "SNAD", "RN%D", "SNN1C"} <= set(codes)


def test_soil_nitrogen_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # One more record than days: the file starts with the initial conditions. Nitrate,
    # ammonium and their sum are printed for the layers.
    columns = 18 + 3 * shown(case.layers)
    codes = check(case, "SoilNi.OUT", result.soil_n, case.days + 1, columns)
    assert len(codes) == columns  # Every column of SoilNi.OUT
    assert {"NAPC", "NIAD", "NITD", "NHTD", "NMNC", "NITC", "NDNC", "NIMC", "AMLC"} <= set(codes)
    assert {"NUCM", "NLCC", "NI1D", "NH1D", "NT1D"} <= set(codes)


def test_nitrogen_gases_match_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # Denitrification, nitrification and the fluxes of N2O, N2 and NO are printed by layer.
    columns = 21 + 5 * shown(case.layers)
    codes = check(case, "N2O.OUT", result.n2o, case.days, columns)
    assert len(codes) == columns  # Every column of N2O.OUT
    assert {"N2OEC", "N2EC", "NOEC", "NDNC", "NITC", "N2OGED", "NDND", "NITRD"} <= set(codes)


def test_soil_water_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "SoilWat.OUT", result.soil_water, case.days + 1, 18 + case.layers)
    assert len(codes) == 18 + case.layers  # Every column of SoilWat.OUT


def test_evapotranspiration_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # With the Suleiman-Ritchie method the file also has the evaporation of each layer and
    # the root water uptake, actual and potential.
    by_layer = shown(case.layers) + 2 if case.folder == "siaz9501_trt1" else 0
    codes = check(case, "ET.OUT", result.et, case.days, 24 + by_layer)
    assert len(codes) == 24 + by_layer  # Every column of ET.OUT


def test_soil_temperature_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    columns = 4 + shown(case.layers)
    codes = check(case, "SoilTemp.OUT", result.soil_temperature, case.days, columns)
    assert len(codes) == columns  # Every column of SoilTemp.OUT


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


def test_the_roots_that_senesce_are_what_the_crop_gives_to_the_soil(case_and_result):
    # During the season only roots senesce into the soil; the leaves that senesce stay on the
    # plant. In a single season the crop leaves no harvest residues to the soil.
    _, result = case_and_result
    last = result.daily[-1]
    assert last["SNW0C"] == 0.0
    assert last["SNW1C"] > 0.0
    assert result.plant_n[-1]["SNN0C"] == 0.0
    assert result.plant_n[-1]["SNN1C"] > 0.0


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.folder)
def test_initial_nitrogen_and_fertilizer_are_those_dssat_passes_to_its_modules(case):
    # DSSAT48.INP holds the initial ammonium and nitrate on the model's layers and the
    # fertilizer applications as DSSAT's input module hands them over.
    sections = read_inp(DATA / case.folder / "DSSAT48.INP")
    values = load(DATA / case.folder, case)
    land = Land(values.pop("experiment"), values.pop("treatment"), **values)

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


def test_harvest_on_the_reported_date_follows_maturity_in_iuaf9901():
    case = CASES[-1]
    values = load(DATA / case.folder, case)
    land = Land(values.pop("experiment"), values.pop("treatment"), **values)
    line = read_inp(DATA / case.folder / "DSSAT48.INP")["*HARVEST"][0]
    assert land.authar.ihari == "R"
    assert land.authar.hdate == [int(line[3:10])] == [1999304]
    assert land.authar.harvfrac == (float(line[28:34]) / 100.0, float(line[34:40]) / 100.0)
    summary = read_summary(DATA / case.folder / "Summary.OUT")
    assert (summary["MDAT"], summary["HDAT"], summary["CRST"]) == ("1999302", "1999304", "1")


# ----------------------------------------------------------------------------------------------
# Second tier: every treatment of the maize experiments distributed with DSSAT, run by
# DSSAT-CSM with the model MZCER048 in one go (mode A). The end-of-season results of each one
# are compared. A treatment that needs something that is not ported is refused.

PHOSPHORUS = "phosphorus"
PESTS = "pests and diseases"


@dataclass
class WholeExperiment:
    folder: str  # Under tests/data: the experiment file and DSSAT's Summary.OUT
    filex: str
    treatments: int  # Number of treatments
    weather: tuple[str, ...] = ()
    # Treatments that need something that is not ported, with what the error says.
    not_ported: dict[int, str] = field(default_factory=dict)


EXPERIMENTS = [
    # Gainesville, Florida, 1982: rainfed, irrigated and with stress during the vegetative
    # phase, with 116 and 401 kg N/ha.
    WholeExperiment("ufga8201_experiment", "UFGA8201.MZX", 6, UFGA_WEATHER),
    # Piracicaba, Brazil, 2002: four hybrids, rainfed and irrigated, on two soils.
    WholeExperiment("brpi0202_experiment", "BRPI0202.MZX", 8, ("BRPI0201.WTH",)),
    # Florence, South Carolina, 1981: irrigated and rainfed, 200 kg N/ha.
    WholeExperiment("flsc8101_experiment", "FLSC8101.MZX", 2, ("FLSC8101.WTH",)),
    # Waipio, Hawaii, 1983-84: two hybrids with 0, 50 and 200 kg N/ha.
    WholeExperiment("ibwa8301_experiment", "IBWA8301.MZX", 6, ("IBWA8302.WTH",)),
    # Ames, Iowa, 1999: two plant populations with 56 and 224 kg N/ha as anhydrous ammonia;
    # harvest on the reported date.
    WholeExperiment("iuaf9901_experiment", "IUAF9901.MZX", 4, ("IUAF9901.WTH",)),
    # Zaragoza, Spain, 1995 and 1996: irrigation withheld in one or two of three phases of
    # the crop; soil evaporation by the Suleiman-Ritchie method.
    WholeExperiment("siaz9501_experiment", "SIAZ9501.MZX", 8, ("SIAZ9501.WTH",)),
    WholeExperiment("siaz9601_experiment", "SIAZ9601.MZX", 9, ("SIAZ9601.WTH",)),
    # Planaltina, Brazil, 1984-85: maize after a green manure (residue applications), on a
    # soil that adsorbs nitrate in its subsoil, and the same soil in fallow, which the
    # experiment simulates with the CENTURY organic matter module.
    WholeExperiment("ebpl8501_experiment", "EBPL8501.MZX", 4, ("EBCH8401.WTH", "EBCH8501.WTH")),
    # Gainesville, 2002, in growth chambers: day length, radiation, temperature and CO2 set
    # by environmental modifications, and automatic irrigation.
    WholeExperiment("gagr0201_experiment", "GAGR0201.MZX", 6, ("GAGR9626.WTH",)),
    # Wa, Ghana, 2004: nitrogen by phosphorus, with the CENTURY organic matter module, the
    # phosphorus balance and soil analyses. The same treatments without the phosphorus balance
    # are compared in test_century.py.
    WholeExperiment(
        "ghwa0401_experiment",
        "GHWA0401.MZX",
        9,
        not_ported=dict.fromkeys(range(1, 10), PHOSPHORUS),
    ),
    # Ames, Iowa, 1999: examples of pest and hail damage.
    WholeExperiment(
        "iuaf9902_experiment", "IUAF9902.MZX", 7, not_ported=dict.fromkeys(range(1, 8), PESTS)
    ),
    WholeExperiment(
        "iuaf9903_experiment", "IUAF9903.MZX", 7, not_ported=dict.fromkeys(range(1, 8), PESTS)
    ),
]

TREATMENTS = [
    (experiment, treatment)
    for experiment in EXPERIMENTS
    for treatment in range(1, experiment.treatments + 1)
]


def test_the_treatments_are_all_those_of_the_maize_experiments_of_dssat():
    assert len(EXPERIMENTS) == 12
    assert len(TREATMENTS) == 76
    not_ported = [reason for experiment in EXPERIMENTS for reason in experiment.not_ported.values()]
    assert len(not_ported) == 23
    assert {reason: not_ported.count(reason) for reason in sorted(set(not_ported))} == {
        PESTS: 14,
        PHOSPHORUS: 9,
    }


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
    if treatment in experiment.not_ported:
        # The treatment is refused before the weather, the soil and the genotype are looked
        # at: the files with those of the experiments that do not run are not kept.
        with pytest.raises(NotImplementedError, match=experiment.not_ported[treatment]):
            simulate(
                Experiment.from_filex(folder / experiment.filex),
                treatment,
                weather=None,
                soil=None,
                cultivar=None,
                ecotype=None,
                species=None,
            )
        return

    # DSSAT-CSM ran the treatments in one go: the run number is that of the treatment,
    # and the methane module starts each run after the first without the buffer of its
    # first call.
    result = simulate(
        **arguments(folder / experiment.filex, treatment, experiment.weather, "MZ.SOL", "MZCER048"),
        run=treatment,
    )
    expected = read_summary(folder / "Summary.OUT", treatment - 1)
    assert expected["TRNO"] == str(treatment)
    # Every value of the line but the treatment number
    codes = [code for code in expected if code in result.summary.values]
    assert len(codes) == 83
    for code in codes:
        printed = expected[code]
        assert result.summary[code] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), code


# ----------------------------------------------------------------------------------------------
# Ends of the season that no experiment of DSSAT has: a harvest before maturity and two crop
# failures. Each is an experiment of DSSAT with one change, run by DSSAT-CSM; the values are
# those of its Summary.OUT (see the README). The daily outputs were compared too.


def iuaf9901_harvested_early() -> dict:
    # Treatment 2 of IUAF9901 harvested on 30 September, 30 days before it matures.
    experiment = EXPERIMENTS[4]
    values = arguments(
        DATA / experiment.folder / experiment.filex, 2, experiment.weather, "MZ.SOL", "MZCER048"
    )
    harvest = values["experiment"].harvest(1).events[0]
    harvest.hdate = harvest.hdate.replace(month=9, day=30)
    return values


def iuaf9901_planted_in_september() -> dict:
    # Treatment 2 of IUAF9901 planted on 12 September: the cold of October kills the crop.
    experiment = EXPERIMENTS[4]
    values = arguments(
        DATA / experiment.folder / experiment.filex, 2, experiment.weather, "MZ.SOL", "MZCER048"
    )
    planting = values["experiment"].planting(2)
    planting.pdate = planting.pdate.replace(month=9, day=12)
    return values


def siaz9501_on_a_dry_soil() -> dict:
    # Treatment 1 of SIAZ9501 without irrigation and with the top 30 cm of the soil drier
    # than the lower limit at the start: the crop emerges and dies of water stress.
    experiment = EXPERIMENTS[5]
    values = arguments(
        DATA / experiment.folder / experiment.filex, 1, experiment.weather, "MZ.SOL", "MZCER048"
    )
    values["experiment"].treatment(1).mi = 0
    values["experiment"].initial_condition(1).layers[0].sh2o = 0.090
    return values


SCENARIOS = [
    (
        iuaf9901_harvested_early,
        "PDAT=1999147 EDAT=1999154 ADAT=1999217 MDAT=-99 HDAT=1999273 CWAM=17342 HWAM=7723",
        "LAIX=3.4 ETCM=576 NUCM=242 NDCH=126 CRST=2",  # 2: harvested on the reported date
    ),
    (
        iuaf9901_planted_in_september,
        "PDAT=1999255 EDAT=1999267 ADAT=-99 MDAT=1999297 HDAT=1999304 CWAM=29 HWAM=0",
        "LAIX=0.0 ETCM=396 NUCM=0 NDCH=49 CRST=32",  # 32: killed by cold
    ),
    (
        siaz9501_on_a_dry_soil,
        "PDAT=1995137 EDAT=1995144 ADAT=-99 MDAT=1995162 HDAT=1995162 CWAM=32 HWAM=0",
        "LAIX=0.0 ETCM=17 NUCM=0 NDCH=25 CRST=33",  # 33: killed by water stress
    ),
]


@pytest.mark.parametrize(
    ("scenario", "dates_and_yield", "others"),
    SCENARIOS,
    ids=lambda value: getattr(value, "__name__", ""),
)
def test_a_season_that_does_not_end_at_maturity_matches_dssat_summary(
    scenario, dates_and_yield, others
):
    summary = simulate(**scenario()).summary
    for item in (dates_and_yield + " " + others).split():
        code, _, printed = item.partition("=")
        assert summary[code] == pytest.approx(float(printed), abs=printed_tolerance(printed)), code


# ----------------------------------------------------------------------------------------------
# Options of the nitrogen balance that are not ported for maize.

UFGA4 = CASES[3]


def ufga4(**changes) -> dict:
    """Return the arguments of treatment 4 of UFGA8201 with some simulation controls changed."""
    values = load(DATA / UFGA4.folder, UFGA4)
    controls = values["experiment"].simulation_control(1)
    for name, value in changes.items():
        for line in (controls.options, controls.methods, controls.management):
            if hasattr(line, name):
                setattr(line, name, value)
    return values


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("phosp", "Y"),  # Phosphorus
        ("potas", "Y"),  # Potassium
        ("dises", "Y"),  # Pests and diseases
        ("evapo", "Z"),  # The hourly energy balance (ETPHOT), with leaf photosynthesis
    ],
)
def test_an_option_that_is_not_ported_is_refused(option, value):
    values = ufga4(**{option: value})
    with pytest.raises(NotImplementedError):
        simulate(**values)


def test_tillage_without_tillage_operations_changes_nothing():
    # The maize experiments have TILL = Y and no tillage level: nothing is tilled.
    assert ufga4()["experiment"].simulation_control(1).options.till == "Y"
    tilled = simulate(**ufga4()).summary
    untilled = simulate(**ufga4(till="N")).summary
    assert tilled.values == untilled.values
