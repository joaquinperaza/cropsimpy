"""The other output files of the wheat and barley model (CSCER), against DSSAT-CSM v4.8.6.4.

Besides ``PlantGro.OUT`` and ``PlantN.OUT``, ``CER_Output`` writes two daily files
(``PlantGr2.OUT``, ``PlantGrf.OUT``), files of one line a run (``Plantsum.OUT``,
``Evaluate.OUT``, ``Plantres.OUT``, ``Plantrem.OUT``, ``Plantera.OUT``), the leaves
(``Leaves.OUT``), the measured time course (``Measured.OUT``), the errors of the time course
(``Plantert.OUT``) and its part of ``OVERVIEW.OUT``. DSSAT-CSM ran treatments with the
verbosity ``VBOSE = A``, which writes them all, with the FileA and the FileT of the experiment
beside the experiment file, and every value is compared at the precision DSSAT printed. See
``tests/data/README.md``.
"""

from dataclasses import dataclass, field, replace
from datetime import date
from functools import cache

import pytest
from conftest import DATA, INPUTS, arguments, differences, printed_tolerance

from cropsimpy.core.fortran import nint, nint4
from cropsimpy.core.messages import Message
from cropsimpy.core.outputs import (
    OUTPUT_FILES,
    OutputSwitches,
    cscer_evaluate_written,
    cscer_overview_written,
)
from cropsimpy.core.session import Session
from cropsimpy.crops.cscer.output import GRO_TEXT, beyond_csopline, csopline, dapcalc
from cropsimpy.io.observed import read_observed
from cropsimpy.io.out import read_messages, read_out_text, read_run_table
from cropsimpy.management.experiment import Experiment
from cropsimpy.weather import Climate, Weather

FOLDER = DATA / "cscer_outputs"
KSAS_WEATHER = ("KSAS8101.WTH", "KSAS8201.WTH")

# The files of CER_Output that this test compares, and the fields that hold them
RUN_TABLES = {
    "Plantsum.OUT": "plant_sum",
    "Evaluate.OUT": "evaluate",
    "Plantres.OUT": "plant_res",
    "Plantrem.OUT": "plant_rem",
    "Plantera.OUT": "plant_errors_a",
}
DAILY = {"PlantGr2.OUT": "plant_gr2", "PlantGrf.OUT": "plant_grf"}
CSCER_FILES = [*DAILY, *RUN_TABLES, "Leaves.OUT", "Measured.OUT", "Plantert.OUT"]
ALL_FILES = [*CSCER_FILES, "OVERVIEW.OUT", "WARNING.OUT", "INFO.OUT"]
# The files that only CSCER writes (Evaluate.OUT and OVERVIEW.OUT have the rules of
# `cscer_evaluate_written` and `cscer_overview_written` for CSCER)
OWN_FILES = [name for name in CSCER_FILES if name != "Evaluate.OUT"]
# The routines of CSCER, or that CSCER calls, that write messages: READA_Y4K and READA_Dates
# (reading the FileA), GETDESC (DATA.CDE) and the conversions of CSUTS.
CSCER_ERRKEYS = {"READA", "RADATE", "GETDSC", "CSUTS"}


@dataclass
class Run:
    """A treatment that DSSAT-CSM ran on its own, with ``VBOSE = A``."""

    folder: str  # Under tests/data/cscer_outputs
    filex: str
    treatment: int
    weather: tuple[str, ...] = KSAS_WEATHER
    soil_file: str = "SOIL.SOL"
    genotype: str = "WHCER048"
    climate: str | None = None  # The climate file, in inputs/, of generated weather
    filet: bool = True  # The FileT of the experiment was beside the experiment file


RUNS = [
    # 180 kg N/ha, rainfed.
    Run(
        "ksas8101_trt3",
        "KSAS8101.WHX",
        3,
    ),
    # No N, rainfed.
    Run(
        "ksas8101_trt1",
        "KSAS8101.WHX",
        1,
    ),
    Run("ksas8101_water_trt1", "KSAS8101.WHX", 1),  # The water balance without N
    Run("ksas8101_potential", "KSAS8101.WHX", 1),  # Potential production
    # Barley, 40 kg N/ha broadcast.
    Run(
        "iebr8201_trt3",
        "IEBR8201.BAX",
        3,
        ("IEBR8201.WTH", "IEBR8301.WTH"),
        "IB.SOL",
        "BACER048",
    ),
    # Barley with irrigation, without N
    Run("mtbo7701_water_trt1", "MTBO7701.BAX", 1, ("MTBO7701.WTH",), "IB.SOL", "BACER048"),
    Run("ksas8101_harvs_r_trt3", "KSAS8101.WHX", 3),  # CSCER harvests on the reported date
    # The management module ends the season 132 days after planting: CER_Output writes at
    # the end of the season, and the daily files have the last day twice.
    Run("ksas8101_harvs_d_trt3", "KSAS8101.WHX", 3),
    Run("ksas8101_flood_trt3", "KSAS8101.WHX", 3),  # A flooded field
    # The weather ends on day 120 of 1982: the season ends before anthesis, with harvest at
    # maturity, and most of the outputs are missing; OVERVIEW.OUT says the run ended early.
    Run("ksas8101_wx_end_trt3", "KSAS8101.WHX", 3, ("KSAS8101.WTH", "KSAS8201.WTH")),
    # Weather generated from the climate of Tillabery (Niger): the wheat never flowers and
    # fails when it has made 99 leaves.
    Run(
        "ksas8101_wther_s_nitl_trt3",
        "KSAS8101.WHX",
        3,
        (),
        climate="NITL.CLI",
    ),
    # A FileA without treatment 3, and no FileT: READA_Y4K notes that the measured data are
    # not used. The yield is that of ksas8101_trt3.
    Run(
        "ksas8101_filea_trt3",
        "KSAS8101.WHX",
        3,
        filet=False,
    ),
]

# Runs whose folder keeps WARNING.OUT and INFO.OUT
MESSAGE_RUNS = ["ksas8101_trt3", "ksas8101_filea_trt3"]


def label(line: str) -> str:
    """The text of a line of OVERVIEW.OUT without its numbers: for diagnostics."""
    words = []
    for word in line.split():
        try:
            float(word)
        except ValueError:
            words.append(word)
    return " ".join(words)


def observations(folder, filex: str, filet: bool = True):
    """The rows of the FileA and the FileT of a run: those of its folder, else of inputs/."""
    stem, extension = filex.split(".")
    found = []
    for kind in ("A", "T") if filet else ("A",):
        name = f"{stem}.{extension[:2]}{kind}"
        path = folder / name if (folder / name).exists() else INPUTS / name
        found.append(read_observed(path) if path.exists() else None)
    return found if filet else [found[0], None]


def weather_of(folder, names):
    """The weather files of a run: those of its folder, else of inputs/."""
    if not names:
        return None
    return Weather.from_wth(*(folder / n if (folder / n).exists() else INPUTS / n for n in names))


def simulate_run(run: Run, outputs=ALL_FILES):
    """Run a treatment in a session of its own (run mode C) and return its result and land."""
    folder = FOLDER / run.folder
    # (arguments reads weather files, which the session is given below)
    values = arguments(folder / run.filex, run.treatment, KSAS_WEATHER, run.soil_file, run.genotype)
    observed, observed_daily = observations(folder, run.filex, run.filet)
    session = Session("C", outputs)
    (result,) = session.run(
        values["experiment"],
        run.treatment,
        weather=weather_of(folder, run.weather),
        climate=Climate.from_cli(INPUTS / run.climate) if run.climate else None,
        soil=values["soil"],
        cultivar=values["cultivar"],
        ecotype=values["ecotype"],
        species=values["species"],
        observed=observed,
        observed_daily=observed_daily,
    )
    return result, session.land


@cache
def simulated_run(folder: str):
    """The result and the land of the run of a folder, simulated once for all the tests."""
    run = next(run for run in RUNS if run.folder == folder)
    return simulate_run(run)


@pytest.fixture(scope="module", params=RUNS, ids=lambda run: run.folder)
def run_and_result(request):
    run = request.param
    result, land = simulated_run(run.folder)
    return run, result, land


def compare_values(expected: dict[str, str], simulated: dict, where: str) -> list[str]:
    """Compare a line of DSSAT, values as text, with cropsimpy's values, at the printed precision.

    Numbers agree within `printed_tolerance`; text (the experiment, the crop, the treatment
    name) must be the same.
    """
    found = []
    for code, text in expected.items():
        if code not in simulated:
            found.append(f"{where} {code}: not produced")
            continue
        value = simulated[code]
        if isinstance(value, date):
            value = (value.year % 100) * 1000 + value.timetuple().tm_yday
        if value is None:
            value = -99
        try:
            number = float(text)
        except ValueError:
            if str(value).strip() != text:
                found.append(f"{where} {code}: DSSAT {text!r}, cropsimpy {value!r}")
            continue
        if isinstance(value, str) or abs(number - value) > printed_tolerance(text):
            found.append(f"{where} {code}: DSSAT {text}, cropsimpy {value}")
    return found


def measured_tables(path) -> list[tuple[list[dict[str, str]], int]]:
    """The tables of ``Measured.OUT``, one per run, and their lines of blank lines of the FileT.

    Each table starts with a ``*DATA`` line. DSSAT-CSM writes a blank line of the FileT when
    the treatment of the last line it read is that of the run, with the days after planting
    and sowing of the line before (see `test_blank_lines_of_the_filet`): those lines, which
    have two values, are counted and left out of the table.
    """
    text = path.read_text(encoding="latin-1")
    tables = []
    for block in text.split("\n*DATA")[1:]:
        lines = block.splitlines()
        start = next(k for k, line in enumerate(lines) if line.startswith("@"))
        codes = lines[start][1:].split()
        rows = [line.split() for line in lines[start + 1 :] if line.strip()]
        table = [dict(zip(codes, row, strict=True)) for row in rows if len(row) == len(codes)]
        tables.append((table, len(rows) - len(table)))
    return tables


def cscer_part(text: str) -> list[list[str]]:
    """The parts of OVERVIEW.OUT that CSCER writes after the header of each run.

    Each starts two lines before "*SIMULATED CROP AND SOIL STATUS AT MAIN DEVELOPMENT STAGES"
    and ends with the line of asterisks after the yield.
    """
    lines = text.splitlines()
    parts = []
    for number, line in enumerate(lines):
        if line.startswith("*SIMULATED CROP AND SOIL STATUS"):
            end = next(k for k in range(number, len(lines)) if lines[k].startswith("*" * 110))
            parts.append(lines[number - 2 : end + 1])
    return parts


def line_differences(expected: list[str], simulated: list[str]) -> list[str]:
    """Return the labels of the lines that differ: text must agree, numbers as printed."""
    assert len(simulated) == len(expected)
    found = []
    for printed, line in zip(expected, simulated, strict=True):
        if printed.rstrip() == line.rstrip():
            continue
        words, mine = printed.split(), line.split()
        same = len(words) == len(mine)
        for word, other in zip(words, mine, strict=False):
            try:
                same = same and abs(float(word) - float(other)) <= printed_tolerance(word)
            except ValueError:
                same = same and word == other
        if not same:
            found.append(label(printed))
    return found


# --- One treatment at a time ------------------------------------------------------------------


# The daily files are kept for some of the runs only
DAILY_CASES = [
    (run.folder, name) for run in RUNS for name in DAILY if (FOLDER / run.folder / name).exists()
]


@pytest.mark.parametrize(("folder", "name"), DAILY_CASES)
def test_daily_files_match_dssat_at_the_printed_precision(folder, name):
    result, _ = simulated_run(folder)
    path = FOLDER / folder / name
    ((_, _, codes, expected),) = read_out_text(path)
    simulated = getattr(result, DAILY[name])
    assert len(simulated) == len(expected)
    assert [code for code in codes if code not in simulated[0]] == []  # every column
    assert differences(expected, simulated, codes) == []


@pytest.mark.parametrize("name", list(RUN_TABLES))
def test_run_lines_match_dssat_at_the_printed_precision(run_and_result, name):
    run, result, _ = run_and_result
    (expected,) = read_run_table(FOLDER / run.folder / name)
    simulated = getattr(result, RUN_TABLES[name])
    assert compare_values(expected, simulated, name) == []
    assert [code for code in simulated if code not in expected and code != "HEADER"] == []


def test_the_evaluation_header_is_that_of_the_first_run(run_and_result):
    run, result, _ = run_and_result
    lines = (FOLDER / run.folder / "Evaluate.OUT").read_text(encoding="latin-1").splitlines()
    heading = next(line for line in lines if line.startswith("*EVALUATION"))
    assert result.evaluate["HEADER"] == heading.rstrip()


def test_leaves_match_dssat(run_and_result):
    run, result, _ = run_and_result
    path = FOLDER / run.folder / "Leaves.OUT"
    ((_, _, _, expected),) = read_out_text(path)
    leaves = result.leaves
    assert len(leaves["LEAVES"]) == len(expected)
    found = []
    for printed, leaf in zip(expected, leaves["LEAVES"], strict=True):
        found += compare_values(printed, leaf, f"leaf {printed['LNUM']}")
    assert found == []
    # The lines that begin with "!" before the table: the leaf number and, once the increase
    # of the leaf size changes, the leaf and the area at which it did.
    notes = {}
    for line in path.read_text(encoding="latin-1").splitlines():
        if line.startswith("! LEAF NUMBER WHEN"):
            notes["LNSWITCH"] = line.split()[-1]
        elif line.startswith("! LEAF NUMBER"):
            notes["L#SD"] = line.split()[-1]
        elif line.startswith("! AREA OF LEAF"):
            notes["LASWITCH"] = line.split()[-1]
    if "LNSWITCH" not in notes:
        assert leaves["LNSWITCH"] is None and leaves["LASWITCH"] is None
    assert compare_values(notes, leaves, "Leaves.OUT") == []


def test_the_measured_time_course_matches_dssat(run_and_result):
    run, result, _ = run_and_result
    tables = measured_tables(FOLDER / run.folder / "Measured.OUT")
    expected, blank = tables[0] if tables else ([], 0)
    assert blank == 0
    assert len(result.measured) == len(expected)
    found = []
    for printed, row in zip(expected, result.measured, strict=True):
        found += compare_values(printed, row, "Measured.OUT")
    assert found == []


def test_cscers_part_of_the_overview_matches_dssat(run_and_result):
    run, _, land = run_and_result
    (expected,) = cscer_part((FOLDER / run.folder / "OVERVIEW.OUT").read_text(encoding="utf-8"))
    lines = land.plant.cscer.overview_lines()
    assert line_differences(expected, lines) == []


def test_the_errors_of_the_time_course_have_no_line(run_and_result):
    # Plantert.OUT reads Measured.out, an empty file on a system whose file names are case
    # sensitive: DSSAT writes the heading of the file and no line.
    run, result, _ = run_and_result
    path = FOLDER / run.folder / "Plantert.OUT"
    if path.exists():
        lines = path.read_text(encoding="latin-1").splitlines()
        assert not [line for line in lines if line.startswith("@")]
    assert result.plant_errors_t == []


def test_dssat_writes_the_files_that_the_rules_say(run_and_result):
    run, _, land = run_and_result
    kept = {name for name in OWN_FILES if (FOLDER / run.folder / name).exists()}
    written = {name for name in OWN_FILES if OUTPUT_FILES[name].written(land)}
    assert kept <= written
    if run.folder in ("iebr8201_trt3", "mtbo7701_water_trt1"):
        assert "Plantert.OUT" not in written  # No FileT: no heading
    assert cscer_overview_written(land) and cscer_evaluate_written(land)


def test_messages_of_the_cscer_routines_match_dssat(run_and_result):
    run, result, _ = run_and_result
    mine = [m for m in result.messages if m.errkey in CSCER_ERRKEYS]
    if run.folder not in MESSAGE_RUNS:
        # DSSAT-CSM wrote no message of these routines in the other runs (checked when they
        # were made): neither does cropsimpy.
        assert mine == []
        return
    expected = [
        message
        for name in ("WARNING.OUT", "INFO.OUT")
        for message in read_messages(FOLDER / run.folder / name)
        if message.errkey in CSCER_ERRKEYS
    ]

    def key(message: Message):
        return message.kind, message.errkey, message.yrdoy, message.run, message.lines

    assert [key(m) for m in mine] == [key(m) for m in expected]
    if run.folder == "ksas8101_filea_trt3":
        assert [m.lines for m in mine] == [[" Error in FILEA-Measured data not used"]]


# --- A crop that is never sown ----------------------------------------------------------------


def test_a_crop_never_sown_writes_none_of_the_files():
    # The planting window closes without the conditions for sowing: CER_Output is never
    # called, and DSSAT-CSM writes neither OVERVIEW.OUT nor any of the files of CSCER.
    run = Run("ksas8101_plant_a_fail_trt3", "KSAS8101.WHX", 3)
    result, land = simulate_run(run)
    for name in CSCER_FILES:
        assert not getattr(result, OUTPUT_FILES[name].attribute)
    for name in OWN_FILES:
        assert not OUTPUT_FILES[name].written(land)
    assert land.plant.cscer.overview_lines() == []
    assert not cscer_overview_written(land) and not cscer_evaluate_written(land)


# --- The output switches ----------------------------------------------------------------------

# The files that DSSAT-CSM wrote for KSAS8101.WHX treatment 3 with the outputs of each line
# (OVVEW, SUMRY, GROUT, VBOSE): runs made with these switches, whose outputs are not kept.
SWITCHES = [
    (
        ("Y", "Y", "Y", "N"),
        {"PlantGr2.OUT", "PlantGrf.OUT", "Plantsum.OUT", "Measured.OUT", "Evaluate", "Overview"},
    ),
    (
        ("Y", "Y", "Y", "Y"),
        {
            *("PlantGr2.OUT", "PlantGrf.OUT", "Plantsum.OUT", "Measured.OUT", "Leaves.OUT"),
            *("Evaluate", "Overview"),
        },
    ),
    (
        ("Y", "Y", "Y", "D"),
        {
            *("PlantGr2.OUT", "PlantGrf.OUT", "Plantsum.OUT", "Measured.OUT", "Plantres.OUT"),
            *("Plantrem.OUT", "Evaluate", "Overview"),
        },
    ),
    (("Y", "Y", "Y", "0"), {"Evaluate"}),
    (("N", "N", "N", "N"), set()),
]


@pytest.mark.parametrize("switches, files", SWITCHES, ids=lambda value: "".join(value))
def test_the_output_switches_decide_which_files_dssat_writes(switches, files):
    ovvew, sumry, grout, vbose = switches
    _, land = simulate_run(RUNS[0], outputs=["Plantsum.OUT"])
    outputs = replace(land._inputs[2].outputs, ovvew=ovvew, sumry=sumry, grout=grout, vbose=vbose)
    land.switches = OutputSwitches.from_controls(outputs, land.control.rnmode)
    written = {name for name in OWN_FILES if OUTPUT_FILES[name].written(land)}
    if cscer_evaluate_written(land):
        written.add("Evaluate")
    if cscer_overview_written(land):
        written.add("Overview")
    assert written == files


# --- Every treatment of the experiments, in one session ---------------------------------------


@dataclass
class WholeExperiment:
    folder: str
    filex: str
    weather: tuple[str, ...]
    soil_file: str
    genotype: str
    treatments: int
    # Blank lines of the FileT in the table of each run of Measured.OUT (see
    # `test_blank_lines_of_the_filet`)
    blank_lines: list[int] = field(default_factory=list)


EXPERIMENTS = [
    WholeExperiment(
        "ksas8101_experiment",
        "KSAS8101.WHX",
        KSAS_WEATHER,
        "SOIL.SOL",
        "WHCER048",
        6,
        blank_lines=[0, 0, 0, 0, 1, 5],
    ),
    WholeExperiment(
        "swsw7501_experiment",
        "SWSW7501.WHX",
        ("SWSW7501.WTH",),
        "SOIL.SOL",
        "WHCER048",
        14,
        blank_lines=[0] * 12 + [1, 5],
    ),
    WholeExperiment(
        "roro7401_experiment",
        "RORO7401.WHX",
        ("RORO7401.WTH", "RORO7501.WTH"),
        "SOIL.SOL",
        "WHCER048",
        8,
    ),
    WholeExperiment(
        "iebr8201_experiment",
        "IEBR8201.BAX",
        ("IEBR8201.WTH", "IEBR8301.WTH"),
        "IB.SOL",
        "BACER048",
        4,
    ),
    WholeExperiment(
        "mtbo7701_experiment",
        "MTBO7701.BAX",
        ("MTBO7701.WTH",),
        "IB.SOL",
        "BACER048",
        9,
    ),
    # Two cultivars and two planting days, 289, 280 and 289: Plantres.OUT and Plantrem.OUT print
    # 289, 645 and 654. A crop planted on an earlier day of the year than the run before has 365
    # days more, and the third one is compared with the 645 of the second.
    WholeExperiment(
        "ksas8101_planting_days",
        "KSAS8101.WHX",
        KSAS_WEATHER,
        "SOIL.SOL",
        "WHCER048",
        3,
        blank_lines=[0, 0, 0],
    ),
]


# The same experiments with pests and diseases switched on (DISES = Y in every treatment).
# CERES-Wheat and Barley simulate no damage (CSCER.for sets `cswdis = 'N'`), so DSSAT writes
# the same files as with DISES = N, but for the options line of OVERVIEW.OUT (PESTS :Y).
EXPERIMENTS += [
    replace(whole, folder=f"{whole.folder}_dises_y")
    for whole in EXPERIMENTS
    if whole.folder in ("ksas8101_experiment", "iebr8201_experiment")
]


@pytest.fixture(scope="module", params=EXPERIMENTS, ids=lambda experiment: experiment.folder)
def experiment_results(request):
    whole = request.param
    folder = FOLDER / whole.folder
    experiment = Experiment.from_filex(folder / whole.filex)
    observed, observed_daily = observations(folder, whole.filex)
    session = Session("A", [*ALL_FILES, "Pest.OUT", "OUTPUT.LST"])
    results = []
    lands = []
    for treatment in experiment.treatments:
        values = arguments(
            folder / whole.filex, treatment.n, whole.weather, whole.soil_file, whole.genotype
        )
        results += session.run(
            experiment,
            treatment.n,
            weather=weather_of(folder, whole.weather),
            soil=values["soil"],
            cultivar=values["cultivar"],
            ecotype=values["ecotype"],
            species=values["species"],
            observed=observed,
            observed_daily=observed_daily,
        )
        lands.append(session.land)
    return whole, results, lands


def test_every_treatment_has_its_lines(experiment_results):
    whole, results, _ = experiment_results
    assert len(results) == whole.treatments
    for name, attribute in RUN_TABLES.items():
        expected = read_run_table(FOLDER / whole.folder / name)
        assert len(expected) == whole.treatments
        found = []
        for run, (printed, result) in enumerate(zip(expected, results, strict=True), 1):
            found += compare_values(printed, getattr(result, attribute), f"run {run} {name}")
        assert found == []


def test_only_the_first_run_has_the_evaluation_header(experiment_results):
    _, results, _ = experiment_results
    assert ["HEADER" in result.evaluate for result in results] == [True] + [False] * (
        len(results) - 1
    )


def test_the_leaves_of_every_treatment_match_dssat(experiment_results):
    whole, results, _ = experiment_results
    tables = read_out_text(FOLDER / whole.folder / "Leaves.OUT")
    found = []
    for run, ((_, _, _, expected), result) in enumerate(zip(tables, results, strict=True), 1):
        leaves = result.leaves["LEAVES"]
        assert len(leaves) == len(expected)
        for printed, leaf in zip(expected, leaves, strict=True):
            found += compare_values(printed, leaf, f"run {run} leaf {printed['LNUM']}")
    assert found == []


def test_the_measured_time_course_of_every_treatment(experiment_results):
    whole, results, _ = experiment_results
    tables = measured_tables(FOLDER / whole.folder / "Measured.OUT")
    if not tables:
        assert all(result.measured == [] for result in results)  # No FileT
        return
    found = []
    blank = [count for _, count in tables]
    assert blank == whole.blank_lines
    for run, ((expected, _), result) in enumerate(zip(tables, results, strict=True), 1):
        assert len(result.measured) == len(expected)
        for printed, row in zip(expected, result.measured, strict=True):
            found += compare_values(printed, row, f"run {run} Measured.OUT")
    assert found == []


def test_the_overview_of_every_treatment(experiment_results):
    whole, _, lands = experiment_results
    parts = cscer_part((FOLDER / whole.folder / "OVERVIEW.OUT").read_text(encoding="utf-8"))
    assert len(parts) == whole.treatments
    for run, (expected, land) in enumerate(zip(parts, lands, strict=True), 1):
        lines = land.plant.cscer.overview_lines()
        assert line_differences(expected, lines) == [], f"run {run}"


def test_the_options_line_of_every_overview(experiment_results):
    # The line of the simulation options in the header of each run of OVERVIEW.OUT, which
    # shows the pest option (PESTS :Y in the *_dises_y experiments).
    whole, results, _ = experiment_results
    text = (FOLDER / whole.folder / "OVERVIEW.OUT").read_text(encoding="utf-8")
    expected = [line for line in text.splitlines() if "SIMULATION OPT" in line]
    produced = [
        line
        for result in results
        for line in result.overview.splitlines()
        if "SIMULATION OPT" in line
    ]
    assert produced == expected


def test_cscer_never_writes_or_lists_pest_output(experiment_results):
    """VBOSE = A enables DIOUT, but CSCER never calls OPPEST, even with DISES = Y."""
    whole, results, lands = experiment_results
    for result, land in zip(results, lands, strict=True):
        if whole.folder.endswith("_dises_y"):
            assert land.iswdis == land.switches.idetd == "Y"
        assert not OUTPUT_FILES["Pest.OUT"].written(land)
        assert result.pest == []
        assert "OVERVIEW.OUT" in result.output_list
        assert "Pest.OUT" not in result.output_list


@pytest.mark.parametrize("name", ["KSAS8101.WHT", "SWSW7501.WHT"])
def test_blank_lines_of_the_filet(name):
    # A known difference. CER_Output reads the treatment of a line of the FileT only from a
    # line longer than three characters: a blank line keeps the treatment of the line before
    # it, of the run before for the blank line after the title. Such a line, when its
    # treatment is that of the run, is written to Measured.OUT with the days after planting
    # and sowing of the line before (the date of a blank line, -99, gives more than three
    # digits, which are not written). These FileT end with five blank lines after the lines
    # of their last treatment, and have one after their title: the run of the last treatment
    # writes six such lines, the first before the title of its table. `read_observed` returns
    # the lines of the table, not the blank lines, so cropsimpy writes none of them.
    lines = (INPUTS / name).read_text(encoding="latin-1").splitlines()
    assert not lines[1].strip()
    assert [line.strip() for line in lines[-5:]] == [""] * 5
    assert lines[-6].split()[0] == str(max(row["TRNO"] for row in read_observed(INPUTS / name)))


def test_percentages_that_do_not_fit_an_integer():
    # The errors of Plantera.OUT are percentages of the simulated value, written with NINT. This
    # crop is left with a weight near zero: the error of CWAM, -3732328677376 %, is what remains
    # of it in the 32 bits of an INTEGER*4, -2097152, and those of S#AM and VWAM do not fit their
    # fields either way.
    whole = WholeExperiment(
        "ksas8101_nint", "KSAS8101.WHX", KSAS_WEATHER, "SOIL.SOL", "WHCER048", 1
    )
    folder = FOLDER / whole.folder
    observed, observed_daily = observations(folder, whole.filex)
    values = arguments(folder / whole.filex, 3, whole.weather, whole.soil_file, whole.genotype)
    session = Session("A", ["Plantera.OUT"])
    (result,) = session.run(
        **values, model="CSCER048", observed=observed, observed_daily=observed_daily
    )
    (printed,) = read_run_table(folder / "Plantera.OUT")
    overflowed = {code for code, text in printed.items() if text == "*" * 8}
    assert overflowed == {"S#AME", "VWAME"}
    assert printed["CWAME"] == "-2097152"
    assert (
        compare_values(
            {code: text for code, text in printed.items() if code not in overflowed},
            result.plant_errors_a,
            "Plantera.OUT",
        )
        == []
    )
    assert all(len(str(nint(result.plant_errors_a[code]))) > 8 for code in overflowed)


def test_nint4_keeps_the_low_32_bits():
    assert [nint4(x) for x in (-0.5, 2.5, -99.0)] == [-1, 3, -99]
    assert [nint4(x) for x in (2147483647.0, 2147483648.0)] == [2147483647, -2147483648]
    assert nint4(-3732328677376.0) == -2097152
    assert [nint4(x) for x in (1e19, float("-inf"))] == [0, 0]


def test_measured_numbers_of_grains_below_zero():
    # A FileA with values of zero, -9 and -99.9 for the missing ones, and days of the year: the
    # numbers of grains below zero are -99.
    folder = DATA / "cscer_odd_measurements"
    observed = read_observed(folder / "RORO7401.WHA")
    daily = read_observed(folder / "RORO7401.WHT")
    tables = ("Plantrem.OUT", "Plantera.OUT", "Evaluate.OUT")
    session = Session("A", tables)
    printed = {name: read_run_table(folder / name) for name in tables}
    found = []
    for run, treatment in enumerate((2, 3, 5)):
        weather = ("RORO7401.WTH", "RORO7501.WTH")
        values = arguments(folder / "RORO7401.WHX", treatment, weather, "SOIL.SOL", "WHCER048")
        (result,) = session.run(**values, model="CSCER048", observed=observed, observed_daily=daily)
        for name in tables:
            row = getattr(result, RUN_TABLES[name])
            found += compare_values(printed[name][run], row, f"run {run + 1} {name}")
    assert found == []


# --- The utilities of CSUTS -------------------------------------------------------------------


def test_csopline_writes_as_many_decimals_as_fit():
    assert csopline(0.0004) == " .0004"
    assert csopline(0.5) == " 0.500"
    assert csopline(5.58) == " 5.580"
    assert csopline(43.43) == " 43.43"
    assert csopline(111.6) == " 111.6"
    assert csopline(0.0) == "     0"
    assert csopline(0.995) == "     1"  # Between the ranges of 3 decimals
    assert csopline(21449.0) == " 21449"
    assert csopline(123456.0) == "   -99"


def test_a_daily_value_that_csopline_cannot_write_is_missing():
    row = {"SNWLD": 99999.0, "SNWSD": 100000.0, "HWUD": 40.0, "CWAD": 123456.0}
    assert beyond_csopline(row, GRO_TEXT) == {
        "SNWLD": 99999.0,
        "SNWSD": -99.0,
        "HWUD": 40.0,
        "CWAD": 123456.0,
    }


def test_dapcalc_changes_a_date_that_is_not_after_planting():
    # The sowing date, as a date: its day of the year, and then a year later.
    assert dapcalc(1981289, 1981, 289) == (365, 289)
    assert dapcalc(1981294, 1981, 289) == (5, 1981294)
    # A day after planting taken as a date (the measured maturity of Plantrem.OUT)
    assert dapcalc(250, 1981, 289) == (326, 250)
    assert dapcalc(-99, 1981, 289) == (-99, -99)
