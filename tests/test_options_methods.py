"""The EPIC soil temperature and the DayCent denitrification, against DSSAT-CSM v4.8.6.4.

Two methods of the simulation controls that no wheat, barley or maize experiment distributed
with DSSAT asks for: the soil temperature of EPIC (``METMP = E``, ``SPAM/STEMP_EPIC.for``) and
the denitrification and N2O of DayCent (``MEGHG = 1``, ``Soil/GHG/Denit_DayCent.for``). The
reference runs are variants of experiments of ``tests/data/inputs`` with one method changed, or
both, written with `Experiment.to_filex` and run by DSSAT-CSM. Every day and every column of
the daily files that the folder keeps is compared at the precision DSSAT printed, with the
end-of-season results, the N balance of the soil and the warnings; and two sessions of several
runs with both methods, a seasonal run and the treatments of an experiment, for what the
routines carry from one run to the next. See the section "The EPIC soil temperature and the
DayCent denitrification" of ``tests/data/README.md``.
"""

import gzip
import tempfile
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import pytest
from conftest import DATA, INPUTS, differences, printed_tolerance, read_summary

from cropsimpy.core.phases import Phase
from cropsimpy.core.session import Session, simulate_treatments
from cropsimpy.core.simulation import Land, SimulationResult, simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.out import read_messages, read_out_text
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.denit_daycent import DenitDayCent
from cropsimpy.soil.soil import Soil
from cropsimpy.spam.stemp import Stemp
from cropsimpy.spam.stemp_epic import StempEpic
from cropsimpy.weather.weather import Weather

# Daily output files of DSSAT and the lists of records that cropsimpy gives for them
ATTRIBUTES = {
    "SoilTemp.OUT": "soil_temperature",
    "PlantGro.OUT": "daily",
    "PlantN.OUT": "plant_n",
    "SoilWat.OUT": "soil_water",
    "ET.OUT": "et",
    "SoilNi.OUT": "soil_n",
    "N2O.OUT": "n2o",
    "GHG.OUT": "ghg",
    "FloodN.OUT": "flood_n",
}
# The value of Summary.OUT that is not compared: the treatment number, which identifies the
# line.
NOT_COMPUTED = {"TRNO"}
# The columns of GHG.OUT that come from the solution of the steady-state model of methane (see
# test_options_flood.py and the README): they leave DSSAT's under a flood.
METHANE_SOLUTION = {"CO2GED", "CH4GED", "CO2EC", "CH4EC", "MCEQC", "TCEQC"}
GENOTYPES = {"WH": "WHCER048", "BA": "BACER048", "MZ": "MZCER048"}


@dataclass
class Run:
    """A reference run: a treatment of an experiment file in its folder under tests/data."""

    folder: str
    filex: str
    treatment: int
    # Values that do not agree with DSSAT, by output file: "year-day code". See the README.
    known: dict[str, list[str]] = field(default_factory=dict)
    # The first day on which the methane of a flooded field leaves DSSAT's (see the README):
    # from that day on the columns of METHANE_SOLUTION, and CH4EM of Summary.OUT, differ.
    methane_from: str | None = None
    balance: tuple[str, ...] = ()  # Balances of SoilNBalSum.OUT that do not agree

    @property
    def path(self) -> Path:
        return DATA / self.folder

    @property
    def metmp(self) -> str:
        return "E" if "_metmp_e" in self.folder else "D"

    @property
    def meghg(self) -> str:
        return "1" if "_meghg_1" in self.folder else "0"


def wheat(folder: str, treatment: int = 3, **more) -> Run:
    """A variant of ``KSAS8101.WHX``: wheat, Ashland, Kansas, 1981-82."""
    return Run(folder, "KSAS8101.WHX", treatment, **more)


def barley(folder: str, **more) -> Run:
    """A variant of ``IEBR8201.BAX`` treatment 3: barley, Breda, Syria, 1982-83."""
    return Run(folder, "IEBR8201.BAX", 3, **more)


def maize(folder: str, **more) -> Run:
    """A variant of ``UFGA8201.MZX`` treatment 4: maize, Gainesville, Florida, 1982."""
    return Run(folder, "UFGA8201.MZX", 4, **more)


def fallow(folder: str, **more) -> Run:
    """A variant of ``ebpl8501_fallow_g_trt4``: fallow after a green manure, Planaltina, Brazil."""
    return Run(folder, "EBPL8501.MZX", 4, **more)


def humus(*days: str) -> list[str]:
    """The days on which CO2END of GHG.OUT differs: the daily change of the carbon of the humus,
    in g/ha, which follows the last bit of a single-precision total (see the README)."""
    return [f"{day} CO2END" for day in days]


RUNS = [
    # The EPIC soil temperature: wheat with the N balance, with the water balance alone (snow
    # covers the soil), without either (the water at the drained upper limit, which grows
    # every day); barley; irrigated maize, whose dry matter covers the soil; a fallow with the
    # mulch of a green manure.
    wheat(
        "ksas8101_metmp_e_trt3",
        known={
            # The water content of a layer rounded to the other side than in DSSAT (see the
            # README): with DSSAT's water contents every value agrees.
            "PlantGro.OUT": ["1982-112 WFTD"],  # DSSAT 0.04, cropsimpy 0.0452
            "N2O.OUT": [
                "1981-324 NOFLD",  # DSSAT 56.98, cropsimpy 56.967
                "1981-339 NOFLD",  # DSSAT 42.93, cropsimpy 42.920
                "1981-340 N2ODD",  # DSSAT 8.06, cropsimpy 8.0538
                "1981-340 NOFLD",  # DSSAT 59.86, cropsimpy 59.847
                "1981-341 NOFLD",  # DSSAT 58.69, cropsimpy 58.674
                "1981-342 N2FLD",  # DSSAT 22.65, cropsimpy 22.641
                "1981-342 NOFLD",  # DSSAT 58.87, cropsimpy 58.858
                "1981-343 NOFLD",  # DSSAT 56.98, cropsimpy 56.965
                "1981-344 NOFLD",  # DSSAT 54.28, cropsimpy 54.269
                "1981-345 NOFLD",  # DSSAT 50.86, cropsimpy 50.843
                "1981-346 N2O5D",  # DSSAT 1.4, cropsimpy 1.3498
                "1981-347 NOFLD",  # DSSAT 44.06, cropsimpy 44.050
                "1981-347 NDN4D",  # DSSAT 0.8, cropsimpy 0.7488
                "1981-348 N2ODD",  # DSSAT 5.55, cropsimpy 5.5444
                "1981-350 NOF5D",  # DSSAT 8.8, cropsimpy 8.7442
                "1981-362 NDN5D",  # DSSAT 0.4, cropsimpy 0.3483
                "1982-109 N2ODD",  # DSSAT 2.90, cropsimpy 2.8946
                "1982-110 N2FLD",  # DSSAT 10.15, cropsimpy 10.144
                "1982-138 NOFLD",  # DSSAT 17.72, cropsimpy 17.713
                "1982-142 N2FLD",  # DSSAT 7.74, cropsimpy 7.7341
                "1982-143 N2FLD",  # DSSAT 7.74, cropsimpy 7.7335
                "1982-147 NOFLD",  # DSSAT 15.17, cropsimpy 15.162
                "1982-149 NOFLD",  # DSSAT 23.36, cropsimpy 23.352
            ],
        },
    ),
    wheat("ksas8101_water_metmp_e_trt1", 1),
    wheat("ksas8101_potential_metmp_e_trt1", 1),
    barley(
        "iebr8201_metmp_e_trt3",
        # The water content of a layer rounded to the other side than in DSSAT
        known={"PlantGro.OUT": ["1983-81 WUPRD"]},  # DSSAT 1.45, cropsimpy 1.4449
    ),
    maize(
        "ufga8201_metmp_e_trt4",
        known={
            # The water content of a layer rounded to the other side than in DSSAT
            "N2O.OUT": [
                "1982-141 N2FLD",  # DSSAT 2.58, cropsimpy 2.5855
                "1982-181 NDN9D",  # DSSAT 3.3, cropsimpy 3.2476
            ]
        },
    ),
    fallow(
        "ebpl8501_fallow_g_metmp_e_trt4",
        # The water left in the top layer, rounded to the other side than in DSSAT
        known={"ET.OUT": ["1985-146 ETAA", "1985-146 ESAA"]},  # DSSAT 0.294, cropsimpy 0.29459
    ),
    # The DayCent denitrification: wheat, barley, maize, a fallow, a flooded field, the same on
    # a soil whose pores fill with water (the flood does not change the method), and maize
    # over a water table. Only in the last two does the soil hold enough water to denitrify.
    wheat(
        "ksas8101_meghg_1_trt3",
        known={"GHG.OUT": humus("1982-052", "1982-053", "1982-084", "1982-087")},
    ),
    barley("iebr8201_meghg_1_trt3"),
    maize("ufga8201_meghg_1_trt4"),
    fallow("ebpl8501_fallow_g_meghg_1_trt4"),
    wheat("ksas8101_flood_meghg_1_trt3", methane_from="1981-310", balance=("SNBAL",)),
    wheat(
        "ksas8101_flood_clarion_meghg_1_trt3",
        known={
            # The soil temperature of the second layer of the day before, which STEMP rounds
            # to three decimals, rounded to the other side than in DSSAT (11.221 against
            # 11.222): the decomposition, and with it the labile carbon of the
            # denitrification, differ by 1.6e-4 (see the README).
            "N2O.OUT": ["1981-310 NDND", "1981-310 N2FLD"],  # DSSAT 270.9, cropsimpy 270.81
        },
        methane_from="1981-310",
    ),
    Run(
        "iuaf9901_wt90_meghg_1_trt4",
        "IUAF9901.MZX",
        4,
        known={
            # The water content of a layer rounded to the other side than in DSSAT, through the
            # root length density, which CERES-Maize truncates to three decimals
            "PlantGro.OUT": ["1999-190 RL4D", "1999-197 RL4D"],  # DSSAT 2.15, cropsimpy 2.156
        },
    ),
    # Both methods.
    maize("ufga8201_metmp_e_meghg_1_trt4"),
]
BY_FOLDER = {run.folder: run for run in RUNS}


def first_of(folder: Path, name: str) -> Path:
    """Return the file of a run folder, or of tests/data/inputs if the folder lacks it."""
    return folder / name if (folder / name).exists() else INPUTS / name


def arguments(run: Run) -> dict:
    """Return the arguments of ``simulate`` for a run."""
    experiment = Experiment.from_filex(run.path / run.filex)
    treatment = experiment.treatment(run.treatment)
    entry = experiment.cultivar(treatment.cu)
    field_ = experiment.field(treatment.fl)
    year = experiment.simulation_control(treatment.sm).general.sdate.year
    # A fallow takes the genotype of the maize of its experiment, which it does not use.
    crop = entry if entry.cr != "FA" else experiment.cultivar(1)
    genotype = GENOTYPES[crop.cr]
    cultivar = Cultivar.from_cul(first_of(run.path, f"{genotype}.CUL"), crop.ingeno)
    names = [f"{field_.wsta.strip()[:4]}{(year + k) % 100:02d}01.WTH" for k in range(2)]
    weather = [path for name in names if (path := first_of(run.path, name)).exists()]
    for sol in ("SOIL.SOL", "IB.SOL", "MZ.SOL"):
        try:
            soil = Soil.from_sol(INPUTS / sol, field_.id_soil)
            break
        except KeyError:
            continue
    return {
        "experiment": experiment,
        "treatment": run.treatment,
        "weather": Weather.from_wth(*weather),
        "soil": soil,
        "cultivar": cultivar,
        "ecotype": Ecotype.from_eco(first_of(run.path, f"{genotype}.ECO"), cultivar.eco),
        "species": Species.from_spe(first_of(run.path, f"{genotype}.SPE")),
    }


@cache
def result(folder: str) -> SimulationResult:
    return simulate(**arguments(BY_FOLDER[folder]))


def day_of(text: str) -> tuple[int, int]:
    year, _, doy = text.partition("-")
    return int(year), int(doy)


def daily_files():
    """The pairs of a run and a daily file of DSSAT that its folder keeps."""
    return [
        pytest.param(run, name, id=f"{run.folder}-{name}")
        for run in RUNS
        for name in ATTRIBUTES
        if (run.path / name).exists()
    ]


def test_the_runs_ask_for_the_methods():
    # The experiment files of the folders give the methods that their names say.
    for run in RUNS:
        experiment = Experiment.from_filex(run.path / run.filex)
        level = experiment.treatment(run.treatment).sm
        methods = experiment.simulation_control(level).methods
        assert (methods.metmp or "D", methods.meghg or "0") == (run.metmp, run.meghg)


@pytest.mark.parametrize(("run", "name"), daily_files())
def test_every_day_and_column_of_the_daily_files_matches_dssat(run, name):
    ((_, _, codes, expected),) = read_out_text(run.path / name)
    simulated = getattr(result(run.folder), ATTRIBUTES[name])
    assert len(simulated) == len(expected)
    # The columns that the options turn on in DSSAT, and no others, in its order.
    assert list(simulated[0]) == codes
    found = differences(expected, simulated, codes)
    rest = []
    for line in found:
        key = line.partition(":")[0]
        day, code = key.split()
        if (
            run.methane_from is not None
            and code in METHANE_SOLUTION
            and day_of(day) >= day_of(run.methane_from)
        ):
            continue
        rest.append(key)
    assert rest == run.known.get(name, []), f"{len(found)} differences:\n" + "\n".join(found[:20])


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
def test_season_results_match_dssat_summary(run):
    expected = read_summary(run.path / "Summary.OUT")
    summary = result(run.folder).summary
    missing = [code for code in expected if code not in summary and code not in NOT_COMPUTED]
    assert missing == []
    differ = [
        code
        for code, printed in expected.items()
        if code in summary and abs(summary[code] - float(printed)) > printed_tolerance(printed)
    ]
    # The methane emitted in the season, when the methane of a flood leaves DSSAT's
    assert differ == (["CH4EM"] if run.methane_from else [])


@pytest.mark.parametrize(
    "run",
    [run for run in RUNS if (run.path / "SoilNBalSum.OUT").exists()],
    ids=lambda run: run.folder,
)
def test_nitrogen_balance_of_the_soil_matches_dssat(run):
    # The denitrification is one of the losses of the balance (NDNC).
    lines = (run.path / "SoilNBalSum.OUT").read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    expected = dict(zip(header[4:], lines[-1].split()[4:]))
    balance = result(run.folder).n_balance
    assert len(expected) == len(balance) == 26
    differ = [
        code
        for code, printed in expected.items()
        if abs(balance[code] - float(printed)) > printed_tolerance(printed)
    ]
    assert differ == list(run.balance)
    for code in run.balance:
        # Within 0.01 kg/ha: the rounding of single-precision totals of a flooded field (see
        # test_options_flood.py)
        assert balance[code] == pytest.approx(float(expected[code]), abs=0.01)


def file_name(line: str) -> str:
    """A line that names a file, with the file name alone: DSSAT gives the path where it found
    the file, and cropsimpy the path it read it from."""
    return line.rpartition("/")[2] if "/" in line else line


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
def test_the_warnings_match_dssat(run):
    # Every warning of the run, among them that of STEMP_EPIC when the season starts (its
    # ERRKEY, "EPIC STEMP", in the six characters of its declaration). Denit_DayCent writes
    # none, and SOILNI none for it. The warnings of the input module, written before the run
    # is dated (YRDOY 0), are compared without their order: for EBPL8501 cropsimpy writes that
    # of the residues (IPRES) before that of the soil (IPSOIL), DSSAT after it.
    expected = [
        (m.errkey, m.yrdoy, m.run, [file_name(line) for line in m.lines])
        for m in read_messages(run.path / "WARNING.OUT")
    ]
    produced = [
        (m.errkey, m.yrdoy, m.run, [file_name(line) for line in m.lines])
        for m in result(run.folder).messages
        if m.kind == "WARNING"
    ]
    assert [m for m in produced if m[1]] == [m for m in expected if m[1]]
    assert sorted(m for m in produced if not m[1]) == sorted(m for m in expected if not m[1])
    epic = [m for m in expected if m[0] == "EPIC S"]
    assert len(epic) == (1 if run.metmp == "E" else 0)
    if epic:
        assert epic[0][3] == [
            "Running EPIC soil temperature routine.",
            "Start simulation at least 30 days early to initialize",
            "  soil temperature parameters.",
        ]


# ----------------------------------------------------------------------------------------------
# What the runs show


def test_the_modules_of_the_methods():
    for run in RUNS:
        land = Land(**arguments(run))
        assert isinstance(land.spam.stemp, StempEpic if run.metmp == "E" else Stemp)
        if land.soilni is not None:
            assert land.soilni.meghg == run.meghg


def test_the_epic_soil_temperature_without_a_water_balance():
    # Without the water balance DSSAT writes no SoilTemp.OUT, but the soil temperature drives
    # the decomposition of the organic matter: the organic carbon at the end of the season is
    # that of the EPIC method (81170 kg/ha, against 81213 with DSSAT's method).
    summary = read_summary(DATA / "ksas8101_potential_metmp_e_trt1" / "Summary.OUT")
    assert summary["OCTAM"] == "81170"
    assert read_summary(DATA / "ksas8101_potential" / "Summary.OUT")["OCTAM"] == "81213"
    assert result("ksas8101_potential_metmp_e_trt1").soil_temperature == []


def test_the_epic_soil_temperature_is_covered_by_the_snow_and_the_crop():
    # The snow (wheat, rainfed) and the dry matter of the maize, which OPVIEW gives the
    # routine, hold the soil surface near the temperature of the day before; the wheat and
    # barley model never calls OPVIEW, so its crop does not cover the soil.
    run = BY_FOLDER["ufga8201_metmp_e_trt4"]
    land = Land(**arguments(run))
    biomas = []
    original = StempEpic.rate

    def rate(self, sw, tavg, tmax, tmin, tav, rain, depir, mass, mulchmass, snow):
        biomas.append(mass)
        original(self, sw, tavg, tmax, tmin, tav, rain, depir, mass, mulchmass, snow)

    StempEpic.rate = rate
    try:
        land.run(Phase.SEASINIT, SimulationResult())
        while not land.ended:
            land.next_day()
            land.run(Phase.RATE, SimulationResult())
            land.run(Phase.INTEGR, SimulationResult())
            land.run(Phase.OUTPUT, SimulationResult())
    finally:
        StempEpic.rate = original
    # Yesterday's dry matter of the tops: zero on the first day, the crop's at the end.
    assert biomas[0] == 0.0
    assert max(biomas) > 20000.0
    assert land.biomas == pytest.approx(land.plant.mzcer.state.topwt * 10.0)


def test_the_daycent_denitrification_ignores_the_flood():
    # Denit_DayCent would denitrify half of the nitrate of a flooded layer a day, but the flood
    # depth it looks at is a local variable that it never sets. On the soil of IUAF9901 the
    # flooded layers denitrify: on the first day of the flood with denitrification in the top
    # layer (day 301 of 1981), 22 g/ha in DSSAT and in cropsimpy, when half of the nitrate of
    # the layer would have been 12 kg/ha.
    run = BY_FOLDER["ksas8101_flood_clarion_meghg_1_trt3"]
    simulated = result(run.folder)
    flood = {(row["YEAR"], row["DOY"]): row["FLOD"] for row in simulated.flood}
    ((_, _, _, n2o),) = read_out_text(run.path / "N2O.OUT")
    days = [
        (int(row["YEAR"]), int(row["DOY"]))
        for row in n2o
        if float(row["NDN1D"]) > 0.0 and flood[(int(row["YEAR"]), int(row["DOY"]))] >= 0.05
    ]
    assert len(days) == 164 and days[0] == (1981, 301)
    ((_, _, _, soil_n),) = read_out_text(run.path / "SoilNi.OUT")
    nitrate = next(float(row["NI1D"]) for row in soil_n if row["DOY"] == "300")  # mg/kg
    kg2ppm = Land(**arguments(run)).soilprop.kg2ppm[1]
    assert 0.5 * nitrate / kg2ppm == pytest.approx(12.48, abs=0.01)  # kg/ha
    first = next(row for row in n2o if row["DOY"] == "301")
    assert first["NDN1D"] == "22.0"
    row = next(r for r in simulated.n2o if (r["YEAR"], r["DOY"]) == (1981, 301))
    assert row["NDN1D"] == pytest.approx(22.0, abs=0.05)


def test_the_daycent_layers_of_the_top_30_cm():
    # The minimum of potential denitrification applies to the layers of the top 30 cm: the
    # layer at that depth counts if at least half of it is above it.
    land = Land(**arguments(BY_FOLDER["ksas8101_meghg_1_trt3"]))
    assert land.soilprop.ds[1:4] == [5.0, 15.0, 30.0]
    denit = DenitDayCent()
    land.soilni.n2o.wfps = [0.0] * 21
    denit.seasinit(land.soilprop, land.soilni.n2o)
    assert denit.dd_layer == 3


# ----------------------------------------------------------------------------------------------
# Sessions: what the routines carry from one run (or season) to the next


def genotype(name: str, ingeno: str) -> tuple[Cultivar, Ecotype, Species]:
    cultivar = Cultivar.from_cul(INPUTS / f"{name}.CUL", ingeno)
    return (
        cultivar,
        Ecotype.from_eco(INPUTS / f"{name}.ECO", cultivar.eco),
        Species.from_spe(INPUTS / f"{name}.SPE"),
    )


@cache
def session(folder: str) -> list[SimulationResult]:
    """The runs of a session with both methods: UFGA8201.MZX treatments 1 and 4 over three
    seasons (mode N), or the six treatments of KSAS8101.WHX (mode A)."""
    path = DATA / folder
    if folder == "ufga8201_seasons_methods_n3":
        experiment = Experiment.from_filex(path / "UFGA8201.MZX")
        files = [INPUTS / "UFGA8201.WTH"]
        files += [DATA / "ufga8201_seasons_n6" / f"UFGA{year}01.WTH" for year in range(83, 86)]
        cultivar, ecotype, species = genotype("MZCER048", "IB0035")
        common = {
            "weather": Weather.from_wth(*files),
            "soil": Soil.from_sol(INPUTS / "MZ.SOL", "IBMZ910014"),
            "cultivar": cultivar,
            "ecotype": ecotype,
            "species": species,
        }
        runs = Session("N")
        return [
            result for treatment in (1, 4) for result in runs.run(experiment, treatment, **common)
        ]
    return simulate_treatments(
        Experiment.from_filex(path / "KSAS8101.WHX"),
        weather=Weather.from_wth(INPUTS / "KSAS8101.WTH", INPUTS / "KSAS8201.WTH"),
        soil=Soil.from_sol(INPUTS / "SOIL.SOL", "IBWH980018"),
        genotypes={"WH": genotype("WHCER048", "IB0488")},
    )


def tables(path: Path) -> list:
    """Read the tables of a compressed daily output file, one per run."""
    with tempfile.TemporaryDirectory() as folder:
        plain = Path(folder) / path.name[:-3]
        plain.write_bytes(gzip.decompress(path.read_bytes()))
        return read_out_text(plain)


SESSIONS = ["ufga8201_seasons_methods_n3", "ksas8101_session_methods_a"]


@pytest.mark.parametrize("name", ["SoilTemp.OUT", "N2O.OUT"])
@pytest.mark.parametrize("folder", SESSIONS)
def test_every_day_of_the_sessions_matches_dssat(folder, name):
    # The maize of a season covers the soil on the first day of the next with the dry matter
    # of its last day (ModuleData's), SOILT_EPIC goes on with its mean surface temperature of
    # the run before (X2_PREV), and every season starts its EPIC soil temperature and its
    # DayCent denitrification again.
    results = session(folder)
    read = tables(DATA / folder / f"{name}.gz")
    assert len(read) == len(results) == 6
    for (_, _, codes, expected), result in zip(read, results, strict=True):
        simulated = getattr(result, ATTRIBUTES[name])
        assert len(simulated) == len(expected)
        assert differences(expected, simulated, codes) == [], result.run


@pytest.mark.parametrize("folder", SESSIONS)
def test_the_sessions_give_the_summary_and_the_warnings_of_dssat(folder):
    results = session(folder)
    lines = (DATA / folder / "Summary.OUT").read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    rows = [line.split() for line in lines if line.strip() and line[0] not in "*!@"]
    count = len(header) - header.index("SDAT")
    assert len(rows) == len(results)
    for values, result in zip(rows, results, strict=True):
        for code, printed in zip(header[-count:], values[-count:], strict=True):
            if code in result.summary.values:
                value = result.summary.values[code]
                assert value == pytest.approx(float(printed), abs=printed_tolerance(printed)), code
    # STEMP_EPIC warns at the start of every season.
    expected = [
        (m.errkey, m.yrdoy, m.run, m.lines)
        for m in read_messages(DATA / folder / "WARNING.OUT")
        if m.errkey == "EPIC S"
    ]
    produced = [
        (m.errkey, m.yrdoy, m.run, m.lines)
        for result in results
        for m in result.messages
        if m.errkey == "EPIC S"
    ]
    assert produced == expected
    assert len(expected) == 6
