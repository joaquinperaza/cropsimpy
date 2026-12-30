"""Inputs beyond those of the experiments of DSSAT: dry seedbeds, deep seed, dense stands, soils.

The experiments of DSSAT sow their crops in a narrow range of conditions. A treatment of an
experiment of each model, run over a range of one input (the sowing date through a year with
and without rain, the sowing depth, the population, every profile of ``SOIL.SOL`` and a water
table at several depths), takes the models to where those experiments never go. These cases
are a few treatments of those ranges, each run with ``dscsm048 <MODEL> A <experiment>``
(DSSAT-CSM v4.8.6.4, ``tests/data/README.md``); the soil of each treatment is in the
``SOIL.SOL`` of its folder, where DSSAT-CSM read it. Every value of ``Summary.OUT`` and of the
daily reports of each case is compared as DSSAT writes it, ``OVERVIEW.OUT`` line by line, and
the warnings and the notes message by message.

What DSSAT-CSM does there, and cropsimpy reproduces:

Seed that does not germinate
    ``MZ_PHENOL`` and ``MZ_IX_PHENOL`` write the failure to ``WARNING.OUT`` and to
    ``OVERVIEW.OUT`` with a format that has a number in it. The statement of the overview
    gives it no number, and the line ends where the number was to be: ``Crop failure because
    of lack of germination within``.

    ``WH_PHENOL`` (NWheat) ends the crop with no plants. ``WH_GROSUB`` is the only routine
    that gives the weather module the temperature of the canopy and the two reports of the
    vapour pressure deficit, and it returns before them on the day that the crop fails: the
    weather report of that day has the temperature of the weather module, and the two
    reports keep the values of the last day of growth of the crop before it in the process,
    from the first day of the season.

Seed sown too deep
    NWheat ends the crop (``Seed ran out of metabolite due to deep planting``, with ten
    blanks before it in both files). CERES-Rice writes the same sentence, with a full stop,
    to both files and goes on: the crop emerges.

Seed in the last layer of the profile, or below it
    The CERES models and NWheat look for the layer of the seed with a loop over the layers
    that ends one past the last when the seed is below them all, and germinate the seed with
    the water of that layer and of the next. ``SOILDYN`` gives every property of the twenty
    layers -99 before it reads those of the profile, and nothing gives water to a layer that
    the profile does not have: there the water (0) is above the lower limit (-99), and the
    seed germinates the day after sowing, in a dry soil as well. Sown 55 and 65 cm deep in a
    profile of 60 cm, maize, sorghum and NWheat run out of reserves before they emerge and
    rice emerges. The roots of maize and of rice start at the seed and go on from there,
    below the profile; those of sorghum stop at its bottom, and those of NWheat are at the
    seed on the day of sowing and at the bottom of the profile from the next day. A planting
    depth over 100 cm stops the input module, whatever the crop.

Pregerminated rice after another rice crop
    ``RI_PHENOL`` starts a pregerminated crop (``PLME = P``) on its planting day with its
    thermal time less that of the germination (``P8``), which it computes on the day that a
    sown seed germinates and which nothing sets when a run starts. After a sown crop of the
    same process the pregerminated one emerges four days after planting; as the first crop
    of a process, with a ``P8`` of zero, two days after.

Rice seedlings transplanted after the panicle initiation
    Seedlings of 45 days are transplanted before it; those of 60 and of 100 days after it,
    and ``RI_PHENOL`` says so (``Seedlings were transplanted too late.``) on the day of the
    transplanting, before ``OPVIEW`` writes the header of the run: in ``OVERVIEW.OUT`` the
    sentence is the last line of the run before, and it follows the title of the file in the
    first run of a process.

Rice that fails at heading
    A crop with 1 g/m2 of tops or less when it heads ends there (``Crop failure because of
    severe stress.``, with its day before, in both files): a stand of five plants per square
    metre or of one, under a radiation of 0.5 MJ/m2 a day.

What rice transplanted too late has of the rice before it
    Seedlings transplanted after the panicle initiation start in the phase that ends at
    heading, where ``RI_TILLSUB`` and ``RI_GROSUB`` read what the days before left: the
    factors of the leaf senescence, with which the tillers die, and the assimilate that the
    tillers did not take. Nothing sets them when a run starts. On their first day the
    seedlings have those of the last day of the rice crop before them in the process, and
    none when they are the first: the same crop has 6272 kg/ha of tops at maturity after
    another and 6265 alone.

A stand of a thousand plants per square metre or more
    The input module writes the planting line of the temporary file with five characters for
    the population. CROPSIM reads the asterisks of a population of 1500 as -99, with two
    warnings each time, and assumes a crop failure on the day of planting. The leaf area
    index of that crop is the product of a negative population and of no area: a negative
    zero, which gfortran writes with its sign (``Maximum leaf area index -0.0``).

A stand of IXIM of more than 330 plants per square metre
    ``MZ_IX_LEAFAREA`` raises the specific leaf area of a leaf to an exponent that grows with
    the population (``SLASL = 9.0 - 0.275*PLTPOP``) before it bounds it. DSSAT-CSM is compiled
    to stop on a floating-point exception, and ends there when that area does not fit in
    single precision: on the day of emergence with 333 plants per square metre or more, and
    with a few less on the first day whose light raises the factor of the day enough (ten
    days later with 332, twenty-five with 331). 330 plants grow.

A water table
    The water table that NWheat asks for is the one that the water balance manages
    (``WaterTable``), 1000 cm deep when the experiment gives none, and not the depth to the
    first saturated layer: on a lowland soil 51 cm deep, whose lower layers saturate, the roots
    grow through layers that the other one would have flooded. ``OPWBAL`` adds the lateral flow
    that keeps a water table in single precision.

A topsoil drier than air-dry soil
    ``SOILDYN`` raises the initial water of the top layer to ``0.30 * LL``, a product of
    single precision that is not always the number nearest to the decimal product. The
    solver of the methane model does not converge to a steady state in an aerated soil, and
    its fluxes follow the last bit of the water of the first day through the season.
    ``SOILDYN`` also writes the properties of the layers of its note from single precision:
    a cation exchange capacity of 25.45 is written 25.5.
"""

import math
import re
import tempfile
from functools import cache
from pathlib import Path
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, as_written
from reference.supplemental_reports import message_fields
from reference.validate_soybean import DAILY, difference, read_reference, soil_file

from cropsimpy.core.fortran import f_fmt, single
from cropsimpy.core.session import Session
from cropsimpy.crops.cscrp.init import planting_cell
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.observed import read_observed, read_observed_text
from cropsimpy.io.out import read_messages
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

CASES = DATA / "beyond_the_experiments"
# case: experiment file, model, genotype files, runs, numeric values compared at least
EXPERIMENTS = {
    "maize_dry_seedbed": ("SIAZ9501.MZX", "MZCER048", "MZCER048", 2, 4_000),
    "ixim_dry_seedbed": ("SIAZ9501.MZX", "MZIXM048", "MZIXM048", 2, 4_000),
    "nwheat_dry_seedbed": ("RORO7401.WHX", "WHAPS048", "WHAPS048", 3, 20_000),
    "nwheat_deep_sowing": ("KSAS8101.WHX", "WHAPS048", "WHAPS048", 3, 15_000),
    "rice_deep_sowing": ("IRPI8001.RIX", "RICER048", "RICER048", 2, 8_000),
    "cropsim_wheat_stand": ("KSAS8101.WHX", "CSCRP048", "WHCRP048", 2, 6_000),
    "cropsim_barley_stand": ("IEBR8201.BAX", "CSCRP048", "BACRP048", 2, 5_000),
    "nwheat_lowland_soil": ("KSAS8101.WHX", "WHAPS048", "WHAPS048", 1, 12_000),
    "nwheat_water_table": ("KSAS8101.WHX", "WHAPS048", "WHAPS048", 2, 24_000),
    "cropsim_water_table": ("KSAS8101.WHX", "CSCRP048", "WHCRP048", 2, 24_000),
    "ixim_air_dry_topsoil": ("UFGA8201.MZX", "MZIXM048", "MZIXM048", 1, 9_000),
    "sorghum_air_dry_topsoil": ("ITHY8001.SGX", "SGCER048", "SGCER048", 1, 7_000),
    "cropsim_soil_message": ("KSAS8101.WHX", "CSCRP048", "WHCRP048", 1, 6_000),
    "maize_seed_below_the_profile": ("UFGA8201.MZX", "MZCER048", "MZCER048", 3, 8_000),
    "ixim_seed_below_the_profile": ("UFGA8201.MZX", "MZIXM048", "MZIXM048", 2, 6_000),
    "sorghum_seed_below_the_profile": ("ITHY8001.SGX", "SGCER048", "SGCER048", 2, 4_000),
    "rice_seed_below_the_profile": ("IRPI8001.RIX", "RICER048", "RICER048", 2, 10_000),
    "nwheat_seed_below_the_profile": ("KSAS8101.WHX", "WHAPS048", "WHAPS048", 2, 4_000),
    "rice_pregerminated_after_sown": ("IRPI8001.RIX", "RICER048", "RICER048", 2, 8_000),
    "rice_pregerminated": ("IRPI8001.RIX", "RICER048", "RICER048", 1, 3_500),
    "rice_old_seedlings_first": ("IRPL8501.RIX", "RICER048", "RICER048", 1, 2_400),
    "rice_dim_light": ("IRPI8001.RIX", "RICER048", "RICER048", 3, 10_000),
    "rice_old_seedlings": ("IRPL8501.RIX", "RICER048", "RICER048", 3, 7_500),
}
# The models that write what was measured with the decimals of FileA (their OPHARV)
TEXT_OBSERVED = ("MZCER048", "SWCER048", "MZIXM048", "SGCER048", "RICER048", "WHAPS048")
TEXT_REPORTS = ("OVERVIEW.OUT", "WARNING.OUT", "INFO.OUT")
NO_GERMINATION = "Crop failure because of lack of germination within"
TOO_LATE = "Seedlings were transplanted too late."


def is_latin(line: bytes) -> bool:
    """Whether a line has a sign of one byte, which is not UTF-8."""
    try:
        line.decode("utf8")
    except UnicodeDecodeError:
        return True
    return False


def decoded(data: bytes) -> str:
    """The text of a file of DSSAT, whose degree signs are of one byte or of two."""
    try:
        return data.decode("utf8")
    except UnicodeDecodeError:  # Of both, in the messages of several modules
        lines = data.split(b"\n")
        return "\n".join(
            line.decode("latin-1") if is_latin(line) else line.decode() for line in lines
        )


def inputs(case: str, treatment: int) -> dict:
    """The arguments of a run of a case, with what was measured in its experiment."""
    filex, model, genotype, *_ = EXPERIMENTS[case]
    stem, crop = filex[:8], filex[9:11]
    experiment = Experiment.from_filex(CASES / case / filex)
    level = experiment.treatment(treatment)
    cultivar = Cultivar.from_cul(INPUTS / f"{genotype}.CUL", experiment.cultivar(level.cu).ingeno)
    ecotypes = INPUTS / f"{genotype}.ECO"  # CERES-Rice has none
    if model == "MZIXM048":
        ecotypes = INPUTS / "mzixm_corrected" / "MZIXM048.ECO"
    # The weather of the station of the field, of the year of the experiment and of the next
    station = experiment.field(level.fl).wsta[:4]
    folder = INPUTS
    if case.endswith("dry_seedbed"):
        folder = CASES / "weather_without_rain"
    elif case.endswith("dim_light"):
        folder = CASES / "weather_without_light"
    weather = [folder / f"{station}{(int(stem[4:6]) + n) % 100:02d}{stem[6:]}.WTH" for n in (0, 1)]
    kw = {
        "experiment": experiment,
        "treatment": treatment,
        "weather": Weather.from_wth(*(path for path in weather if path.is_file())),
        "soil": Soil.from_sol(CASES / case / "SOIL.SOL", experiment.field(level.fl).id_soil),
        "cultivar": cultivar,
        "ecotype": Ecotype.from_eco(ecotypes, cultivar.eco) if ecotypes.is_file() else None,
        "species": Species.from_spe(INPUTS / f"{genotype}.SPE"),
    }
    if model != "MZCER048":  # The model of maize when the command line names none
        kw["model"] = model
    file_a, file_t = INPUTS / f"{stem}.{crop}A", INPUTS / f"{stem}.{crop}T"
    if model in TEXT_OBSERVED:
        kw["observed"] = read_observed_text(file_a)
    else:
        kw["observed"] = read_observed(file_a)
        if file_t.is_file():
            kw["observed_daily"] = read_observed(file_t)
    return kw


@cache
def experiment(case: str):
    """The runs of a case in one process, and what DSSAT-CSM wrote for them."""
    with ZipFile(CASES / case / "reports.zip") as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    session = Session("A", outputs=["Summary.OUT", *files])
    runs = []
    for treatment in range(1, EXPERIMENTS[case][3] + 1):
        (result,) = session.run(**inputs(case, treatment))
        runs.append(result)
    with tempfile.TemporaryDirectory() as folder:
        for name, data in files.items():
            (Path(folder) / name).write_bytes(data)
        reference = read_reference(CASES / case, Path(folder))
        messages = {
            name[:-4]: [message_fields(m) for m in read_messages(Path(folder) / name)]
            for name in files
            if name in ("WARNING.OUT", "INFO.OUT")
        }
    texts = {name: decoded(data) for name, data in files.items() if name in TEXT_REPORTS}
    return runs, reference, texts, messages, session.land


def same(text: str, value, code: str, decimals: int | None = None) -> bool:
    """Whether cropsimpy has the value that DSSAT printed, written as DSSAT writes it.

    Where DSSAT printed asterisks the value of cropsimpy must not fit the field either, with
    the ``decimals`` of its column.
    """
    status = difference(text, value, code)[0]
    if status == "overflow":
        return decimals is not None and len(f"{float(value):.{decimals}f}") > len(text)
    return status in ("match", "missing") and as_written(text, value)


def decimals(table: list[dict], code: str) -> int | None:
    """The decimals of a column of a report, from its first line that shows a number."""
    for line in table:
        text = line[code]
        if set(text) != {"*"} and "." in text:
            return len(text.partition(".")[2])
    return None


def lines(text: str) -> list[str]:
    """The lines of ``OVERVIEW.OUT`` without the time of the run and the trailing blanks."""
    return [re.sub(r"(?<=-HEAD)  [A-Z]{3} .*", "", line.rstrip()) for line in text.splitlines()]


def of_run(text: str, run: int) -> list[str]:
    """The lines of a run of ``OVERVIEW.OUT``."""
    parts = re.split(r"(?m)^(?=\*RUN +\d+ )", text)
    return [line.rstrip() for line in parts[run].splitlines()]


def daily(case: str, report: str, run: int) -> tuple[list[dict], list[dict]]:
    """The lines of a daily report of a run: those of DSSAT-CSM and those of cropsimpy."""
    runs, reference, *_ = experiment(case)
    return reference[run][report], getattr(runs[run - 1], DAILY[report])


@pytest.mark.parametrize("case", EXPERIMENTS)
def test_every_value_is_the_one_of_dssat(case):
    runs, reference, *_ = experiment(case)
    compared = 0
    for number, run in enumerate(runs, 1):
        tables = reference[number]
        rows = [("Summary", tables["Summary"], run.summary)]
        rows += [("Evaluate", tables["Evaluate"], run.evaluate)]
        for report, attribute in DAILY.items():
            if report in tables:
                mine = getattr(run, attribute)
                assert len(mine) == len(tables[report]), (number, report)
                rows += [(report, line, row) for line, row in zip(tables[report], mine)]
        for report, line, row in rows:
            for code, text in line.items():
                where = (number, report, line.get("YEAR"), line.get("DOY"), code, text)
                digits = None
                if set(text) == {"*"} and report in DAILY:
                    digits = decimals(tables[report], code)
                assert same(text, row.get(code), code, digits), (*where, row.get(code))
                compared += 1
    assert compared > EXPERIMENTS[case][4]


@pytest.mark.parametrize("case", EXPERIMENTS)
def test_every_line_and_every_message_is_the_one_of_dssat(case):
    runs, _, texts, messages, _ = experiment(case)
    assert lines("".join(run.overview for run in runs)) == lines(texts["OVERVIEW.OUT"])
    for kind, expected in messages.items():
        mine = [message_fields(m) for run in runs for m in run.messages if m.kind == kind]
        different = [pair for pair in zip(expected, mine) if pair[0] != pair[1]]
        assert mine == expected, (kind, len(expected), len(mine), different[:1])
        assert len(expected) >= 2


@pytest.mark.parametrize("case", ["maize_dry_seedbed", "ixim_dry_seedbed"])
def test_the_overview_of_maize_that_does_not_germinate_has_a_line_cut_short(case):
    runs, reference, texts, messages, _ = experiment(case)
    # Sown in dry soil without rain or irrigation: the crop fails 21 days after sowing
    assert (reference[2]["Summary"]["PDAT"], reference[2]["Summary"]["MDAT"]) == (
        "1995152",
        "1995173",
    )
    assert reference[2]["Summary"]["EDAT"] == "-99"
    assert (runs[1].summary["EDAT"], runs[1].summary["MDAT"]) == (-99, 1995173)
    whole = NO_GERMINATION + " 21.000 days of sowing."
    assert [m[3] for m in messages["WARNING"] if m[1] == "MZPHEN"] == [[whole]]
    # The overview has the sentence without the days, and not that of the warning
    assert NO_GERMINATION in of_run(texts["OVERVIEW.OUT"], 2)
    assert "days of sowing" not in texts["OVERVIEW.OUT"]
    assert NO_GERMINATION in of_run("".join(run.overview for run in runs), 2)
    assert NO_GERMINATION not in runs[0].overview


def test_nwheat_that_does_not_germinate_ends_without_plants():
    runs, reference, texts, messages, _ = experiment("nwheat_dry_seedbed")
    whole = NO_GERMINATION + " 15 days of sowing"
    assert [(m[0], m[2], m[3]) for m in messages["WARNING"] if m[1] == "MZPHEN"] == [
        (2, 1975086, [whole]),
        (3, 1975101, [whole]),
    ]
    assert whole in of_run(texts["OVERVIEW.OUT"], 2) and whole in of_run(runs[1].overview, 1)
    for number, sown, ended in ((2, 1975065, 1975086), (3, 1975080, 1975101)):
        printed, mine = reference[number]["Summary"], runs[number - 1].summary
        assert (printed["PDAT"], printed["EDAT"], printed["MDAT"]) == (str(sown), "-99", str(ended))
        assert (mine["PDAT"], mine["EDAT"], mine["MDAT"]) == (sown, -99, ended)
        assert (printed["HWAM"], printed["CWAM"]) == ("0", "0")
        assert mine["HWAM"] == mine["CWAM"] == 0.0
    # The first crop, sown a month before, emerged and matured
    assert reference[1]["Summary"]["EDAT"] == "1975051" and runs[0].summary["HWAM"] > 1000.0


def test_nwheat_reports_the_vapour_pressure_deficit_of_the_last_day_of_growth_before():
    runs, *_ = experiment("nwheat_dry_seedbed")
    printed, mine = daily("nwheat_dry_seedbed", "Weather", 1)
    # The first crop of the process starts with no reports, and has them while it grows
    assert (printed[0]["VPDF"], printed[0]["VPD"]) == ("0.00", "0.00")
    assert (printed[-1]["VPDF"], printed[-1]["VPD"]) == ("0.46", "2.34")
    assert (mine[0]["VPDF"], mine[0]["VPD"]) == (0.0, 0.0)
    assert len({line["VPDF"] for line in printed}) > 20
    last = (mine[-1]["VPDF"], mine[-1]["VPD"])
    for run in (2, 3):
        printed, mine = daily("nwheat_dry_seedbed", "Weather", run)
        # A crop that does not germinate: every day of its season has those of the crop before
        assert {(line["VPDF"], line["VPD"]) for line in printed} == {("0.46", "2.34")}
        assert {(row["VPDF"], row["VPD"]) for row in mine} == {last}
        # ... and the temperature of the weather module, also on the day that the crop ends
        assert mine[-1]["YEAR"] * 1000 + mine[-1]["DOY"] == runs[run - 1].summary["MDAT"]
        assert all(same(line["TGAD"], row["TGAD"], "TGAD") for line, row in zip(printed, mine))
    # The same crop as the first of a process reports none
    (alone,) = Session("A", outputs=["Weather.OUT"]).run(**inputs("nwheat_dry_seedbed", 2))
    assert {(row["VPDF"], row["VPD"]) for row in alone.weather} == {(0.0, 0.0)}


def test_nwheat_sown_too_deep_ends_when_the_seed_runs_out_of_reserves():
    runs, reference, texts, messages, _ = experiment("nwheat_deep_sowing")
    sentence = " " * 10 + "Seed ran out of metabolite due to deep planting"
    assert [(m[0], m[2], m[3]) for m in messages["WARNING"] if m[1] == "WHPHEN"] == [
        (2, 1981305, [sentence]),
        (3, 1981307, [sentence]),
    ]
    # Sown 18 cm deep the crop emerges after 15 days; 21 and 25 cm deep it does not
    assert [reference[n]["Summary"]["EDAT"] for n in (1, 2, 3)] == ["1981304", "-99", "-99"]
    assert [run.summary["EDAT"] for run in runs] == [1981304, -99, -99]
    assert [run.summary["MDAT"] for run in runs] == [1982176, 1981305, 1981307]
    assert sentence not in of_run(texts["OVERVIEW.OUT"], 1)
    for run in (2, 3):
        assert sentence in of_run(texts["OVERVIEW.OUT"], run)
        assert sentence in of_run(runs[run - 1].overview, 1)
        assert runs[run - 1].summary["CWAM"] == 0.0


def test_rice_sown_deep_says_so_and_emerges():
    runs, reference, texts, messages, _ = experiment("rice_deep_sowing")
    sentence = "Seed ran out of metabolite due to deep planting."
    assert [(m[0], m[2], m[3]) for m in messages["WARNING"] if m[1] == "RIPHEN"] == [
        (2, 1980022, [sentence])
    ]
    assert sentence not in of_run(texts["OVERVIEW.OUT"], 1)
    assert sentence in of_run(texts["OVERVIEW.OUT"], 2)
    assert sentence not in runs[0].overview and sentence in of_run(runs[1].overview, 1)
    # The message is of the day of emergence: the crop goes on to maturity
    assert (reference[2]["Summary"]["EDAT"], reference[2]["Summary"]["MDAT"]) == (
        "1980022",
        "1980124",
    )
    assert (runs[1].summary["EDAT"], runs[1].summary["MDAT"]) == (1980022, 1980124)
    assert runs[1].summary["HWAM"] > 5000.0


def test_pregerminated_rice_starts_with_the_germination_of_the_rice_before():
    runs, reference, *_ = experiment("rice_pregerminated_after_sown")
    (alone,), reference_alone, *_ = experiment("rice_pregerminated")
    dates = ("PDAT", "EDAT", "ADAT", "MDAT")
    # The first crop of the process is sown and emerges a week later
    assert [reference[1]["Summary"][code] for code in dates[:2]] == ["1980009", "1980016"]
    # The second, pregerminated, starts with the thermal time of that germination to make up
    after = [1980009, 1980013, 1980089, 1980117]
    assert [reference[2]["Summary"][code] for code in dates] == [str(day) for day in after]
    assert [runs[1].summary[code] for code in dates] == after
    # ... and the same crop as the first of a process with none: two days earlier
    first = [1980009, 1980011, 1980086, 1980115]
    assert [reference_alone[1]["Summary"][code] for code in dates] == [str(day) for day in first]
    assert [alone.summary[code] for code in dates] == first


def test_rice_transplanted_too_late_says_so_below_the_title_of_the_overview():
    (alone,), _, texts, messages, _ = experiment("rice_old_seedlings_first")
    assert [(m[0], m[2], m[3]) for m in messages["WARNING"] if m[1] == "RIPHEN"] == [
        (1, 1985035, [TOO_LATE]),
    ]
    # Seedlings of 60 days start in the phase that ends at heading
    assert daily("rice_old_seedlings_first", "PlantGro", 1)[0][0]["GSTD"] == "3"
    # RI_PHENOL writes the sentence on the day of the transplanting and OPVIEW the header of
    # the run after it: in the first run of a process it follows the title of the file
    assert lines(texts["OVERVIEW.OUT"])[:3] == ["*SIMULATION OVERVIEW FILE", TOO_LATE, ""]
    assert lines(alone.overview)[:3] == ["*SIMULATION OVERVIEW FILE", TOO_LATE, ""]
    assert alone.overview.count(TOO_LATE) == 1


def test_rice_that_fails_at_heading_says_so_in_the_overview():
    runs, reference, texts, messages, _ = experiment("rice_dim_light")
    failure = ["Day 1980  91:", "Crop failure because of severe stress."]
    assert [(m[0], m[2], m[3]) for m in messages["WARNING"] if m[1] == "RIPHEN"] == [
        (2, 1980091, failure),
        (3, 1980091, failure),
    ]
    # With 0.5 MJ/m2 of radiation a day 200 plants per m2 reach maturity
    assert reference[1]["Summary"]["MDAT"] == "1980119" and runs[0].summary["HWAM"] > 50.0
    assert failure[1] not in runs[0].overview
    # ... and 5 plants and 1 plant per m2 do not weigh 1 g/m2 when they head
    for number in (2, 3):
        printed = of_run(texts["OVERVIEW.OUT"], number)
        mine = of_run(runs[number - 1].overview, 1)
        for text in (printed, mine):
            at = text.index(failure[1])
            # WRITE (NOUTDO,'(/,A78,/,A78,/)'): a blank line before the two and one after
            assert text[at - 2 : at + 2] == ["", failure[0], failure[1], ""]
            assert text[at + 2].split()[3] == "Heading"
        summary, result = reference[number]["Summary"], runs[number - 1].summary
        assert (summary["ADAT"], summary["MDAT"], summary["HWAM"]) == ("1980091", "1980092", "0")
        assert (result["ADAT"], result["MDAT"], result["HWAM"]) == (1980091, 1980092, 0.0)


def test_rice_says_that_it_was_transplanted_too_late_before_the_header_of_its_run():
    runs, _, texts, *_ = experiment("rice_old_seedlings")
    printed = lines(texts["OVERVIEW.OUT"])
    # The sentence of a crop that is not the first of its process closes the run before
    assert [i for i, line in enumerate(printed) if line == TOO_LATE] == [139, 276]
    assert printed[138] == printed[275] == "*" * 110
    assert printed[143].startswith("*RUN   2") and printed[280].startswith("*RUN   3")
    assert TOO_LATE in of_run(texts["OVERVIEW.OUT"], 1) and TOO_LATE in of_run(
        texts["OVERVIEW.OUT"], 2
    )
    assert TOO_LATE not in of_run(texts["OVERVIEW.OUT"], 3)
    assert TOO_LATE not in runs[0].overview
    for run in runs[1:]:
        assert lines(run.overview)[:2] == [TOO_LATE, ""]
        assert run.overview.count(TOO_LATE) == 1


def test_rice_transplanted_too_late_starts_with_what_the_rice_before_left():
    runs, reference, _, messages, _ = experiment("rice_old_seedlings")
    (alone,), reference_alone, *_ = experiment("rice_old_seedlings_first")
    # Seedlings of 45 days are transplanted in the phase that ends at the panicle initiation;
    # those of 60 and of 100 days in the next one
    assert [(m[0], m[2], m[3]) for m in messages["WARNING"] if m[1] == "RIPHEN"] == [
        (2, 1985035, [TOO_LATE]),
        (3, 1985035, [TOO_LATE]),
    ]
    assert [daily("rice_old_seedlings", "PlantGro", run)[0][0]["GSTD"] for run in (1, 2, 3)] == [
        "2",
        "3",
        "3",
    ]
    # The same seedlings of 60 days after the crop of 45 and as the first crop of a process.
    # On their first day the tillers stay with the senescence factors of the last day of the
    # crop before, and die with none
    printed, mine = daily("rice_old_seedlings", "PlantGro", 2)
    printed_alone, mine_alone = daily("rice_old_seedlings_first", "PlantGro", 1)
    assert (printed[0]["T#AD"], printed_alone[0]["T#AD"]) == ("83", "75")
    assert mine[0]["T#AD"] > 82.5 and mine_alone[0]["T#AD"] == 75.0
    # ... and on the next day the leaves have the assimilate that the tillers of that crop left
    assert (printed[0]["LWAD"], printed_alone[0]["LWAD"]) == ("345", "345")
    assert (printed[1]["LWAD"], printed_alone[1]["LWAD"]) == ("361", "349")
    assert (printed[1]["SWAD"], printed_alone[1]["SWAD"]) == ("36", "49")
    assert mine[1]["LWAD"] - mine_alone[1]["LWAD"] == pytest.approx(12.0, abs=1.0)
    for code in ("T#AD", "LWAD", "SWAD", "LAID"):
        assert all(same(line[code], row[code], code) for line, row in zip(printed, mine))
        assert all(same(x[code], row[code], code) for x, row in zip(printed_alone, mine_alone))
    # The two crops differ to the end of the season
    after, first = reference[2]["Summary"], reference_alone[1]["Summary"]
    assert (after["CWAM"], after["HWAM"]) == ("6272", "2906")
    assert (first["CWAM"], first["HWAM"]) == ("6265", "2912")
    assert (
        (after["ADAT"], after["MDAT"]) == (first["ADAT"], first["MDAT"]) == ("1985070", "1985099")
    )
    assert runs[1].summary["CWAM"] == pytest.approx(6272.0, abs=0.5)
    assert alone.summary["CWAM"] == pytest.approx(6265.0, abs=0.5)
    # Seedlings of 100 days, after the two
    assert (reference[3]["Summary"]["CWAM"], reference[3]["Summary"]["HWAM"]) == ("4394", "712")
    assert runs[2].summary["HWAM"] == pytest.approx(712.0, abs=0.5)


@pytest.mark.parametrize("case", ["cropsim_wheat_stand", "cropsim_barley_stand"])
def test_cropsim_reads_a_population_of_four_digits_as_missing(case):
    runs, reference, texts, messages, _ = experiment(case)
    dense, missing = reference[1]["Summary"], reference[2]["Summary"]
    # 800 plants per m2 fit the five characters of the temporary file: a crop
    assert dense["MDAT"] != "-99" and runs[0].summary["HWAM"] > 2000.0
    # 1500 do not: two readings of the asterisks, each with its two warnings
    problems = [m[3] for m in messages["WARNING"] if m[0] == 2 and m[1] == "CSUTS"]
    assert [x[0] for x in problems] == [
        "Problem in Tvrfromccde (real<-character)!",
        "Problem in Tvrfromc (real<-character)!",
    ] * 2
    assert {tuple(x[1:]) for x in problems} == {
        ("Trying to convert: *****", "Returned -99. This may affect results")
    }
    failure = ["Plant population < 0.0", "Plant loss:  0.0", "Crop failure assumed"]
    assert failure in [m[3] for m in messages["WARNING"] if m[0] == 2 and m[1] == "CSCRP"]
    # The crop fails on the day of planting
    assert missing["PDAT"] == missing["HDAT"] and missing["MDAT"] == "-99"
    assert runs[1].summary["HDAT"] == runs[1].summary["PDAT"] == int(missing["PDAT"])
    assert (missing["CWAM"], missing["HWAM"]) == ("0", "0")
    # ... with a leaf area index of negative zero, written with its sign
    assert missing["LAIX"] == "-0.0"
    laix = runs[1].summary["LAIX"]
    assert laix == 0.0 and math.copysign(1.0, laix) < 0.0
    index = [x for x in of_run(texts["OVERVIEW.OUT"], 2) if "Maximum leaf area index" in x]
    assert len(index) == 1 and index[0].split()[4] == "-0.0"
    assert index[0] in of_run(runs[1].overview, 1)


def dense_ixim(population: float):
    """Treatment 1 of UFGA8201.MZX with IXIM (``ixim_air_dry_topsoil``) at a population."""
    kw = inputs("ixim_air_dry_topsoil", 1)
    planting = kw["experiment"].planting(kw["experiment"].treatment(1).mp)
    planting.ppop = planting.ppoe = population
    return Session("A", outputs=["Summary.OUT", "PlantGro.OUT"]).run(**kw)


@pytest.mark.parametrize(
    "population,day",
    [
        (350.0, 1982073),
        (333.0, 1982073),
        (332.9, 1982081),
        (332.0, 1982083),
        (331.0, 1982098),
    ],
)
def test_ixim_stops_where_the_specific_leaf_area_of_a_dense_stand_overflows(population, day):
    # dscsm048 MZIXM048 A UFGA8201.MZX with these populations ends with "Program received
    # signal SIGFPE: Floating-point exception" (exit code 3) and no Summary.OUT. Its daily
    # reports, written without a buffer (GFORTRAN_UNBUFFERED_ALL=1), end the day before:
    # 072, 072, 080, 082 and 097 of 1982.
    with pytest.raises(FloatingPointError, match=f"specific leaf area .* on day {day}$"):
        dense_ixim(population)


def test_ixim_grows_a_stand_of_330_plants_per_square_metre():
    # DSSAT-CSM: anthesis 81 and maturity 133 days after planting, 15932 kg/ha of tops and
    # 49 kg/ha of grain
    (result,) = dense_ixim(330.0)
    summary = result.summary
    assert (summary["ADAT"], summary["MDAT"]) == (1982138, 1982190)
    assert (round(summary["CWAM"]), round(summary["HWAM"])) == (15932, 49)
    assert (result.daily[-1]["YEAR"], result.daily[-1]["DOY"]) == (1982, 190)


@pytest.mark.parametrize(
    "value,digits,read",
    [
        (800.0, 1, 800.0),
        (999.9, 1, single(999.9)),
        (999.96, 1, -99.0),  # Written 1000.0, which takes six characters
        (1500.0, 1, -99.0),
        (5.26, 1, single(5.3)),  # The planting line has one decimal
        (9999.4, 0, 9999.0),
        (10000.0, 0, -99.0),
    ],
)
def test_a_number_of_the_planting_line_has_five_characters(value, digits, read):
    # OPTEMPXY2K writes the populations and the depth with F5.1 and the seed weight with F5.0
    assert planting_cell(value, digits) == read


@pytest.mark.parametrize(
    "value,width,digits,written",
    [
        (-0.0, 7, 1, "   -0.0"),  # CRP_Output, the leaf area index of the overview
        (-0.0, 5, 0, "  -0."),
        (-0.0, 4, 3, "****"),  # The sign leaves no room for the digits
        (0.0, 7, 1, "    0.0"),
        (0.0, 5, 0, "   0."),
        (-0.04, 7, 1, "   -0.0"),
        (0.04, 7, 1, "    0.0"),
    ],
)
def test_a_negative_zero_is_written_with_its_sign(value, width, digits, written):
    # gfortran 13: WRITE (*,'(F7.1)') -0.0 gives "   -0.0"
    assert f_fmt(value, width, digits) == written


def test_nwheat_takes_the_managed_water_table_and_not_the_perched_one():
    runs, reference, _, _, land = experiment("nwheat_lowland_soil")
    printed, mine = daily("nwheat_lowland_soil", "SoilWat", 1)
    # The lower layers of this soil, 51 cm deep, are saturated a third of the season
    depths = [float(line["DTWT"]) for line in printed]
    assert (min(depths), max(depths)) == (41.0, 51.0)
    assert sum(depth < 51.0 for depth in depths) > 80
    assert all(same(line["DTWT"], row["DTWT"], "DTWT") for line, row in zip(printed, mine))
    # The experiment has no water table: the one that NWheat reads is 1000 cm deep
    assert land.watbal.actwtd == 1000.0 and land.watbal.wtdep < 51.0
    # ... and its roots reach the bottom of the profile, through the saturated layers
    printed, mine = daily("nwheat_lowland_soil", "PlantGro", 1)
    assert max(float(line["RDPD"]) for line in printed) == float(printed[-1]["RDPD"]) == 0.51
    assert all(same(line["RDPD"], row["RDPD"], "RDPD") for line, row in zip(printed, mine))
    assert reference[1]["Summary"]["HWAM"] == "2196"
    assert runs[0].summary["HWAM"] == pytest.approx(2196.0, abs=0.5)


def test_nwheat_with_a_water_table_in_its_root_zone():
    runs, reference, *_ = experiment("nwheat_water_table")
    # A water table 30 or 80 cm deep leaves less than half of the 2000 kg/ha of the treatment
    assert [reference[n]["Summary"]["HWAM"] for n in (1, 2)] == ["740", "858"]
    assert [run.summary["HWAM"] for run in runs] == pytest.approx([740.0, 858.0], abs=0.5)
    assert [reference[n]["Summary"]["CWAM"] for n in (1, 2)] == ["1645", "1901"]
    assert [run.summary["CWAM"] for run in runs] == pytest.approx([1645.0, 1901.0], abs=0.5)
    printed, mine = daily("nwheat_water_table", "SoilWat", 1)
    assert {line["DTWT"] for line in printed[:30]} == {"30"}
    assert all(same(line["DTWT"], row["DTWT"], "DTWT") for line, row in zip(printed, mine))


def test_the_lateral_flow_of_a_water_table_is_added_in_single_precision():
    compared = 0
    for run in (1, 2):
        printed, mine = daily("cropsim_water_table", "SoilWat", run)
        assert float(printed[-1]["LATFC"]) > 3000.0  # mm that came in to keep the water table
        for line, row in zip(printed, mine, strict=True):
            assert same(line["LATFC"], row["LATFC"], "LATFC"), (run, line["DOY"])
            # The sum is a REAL: no more than 24 significant binary digits
            assert row["LATFC"] == single(row["LATFC"])
            compared += 1
    assert compared > 500
    # On 1982-146 the sum of the daily flows in double precision is 6117.498; the REAL sum is
    # 6117.5, which DSSAT wrote as 6118
    printed, mine = daily("cropsim_water_table", "SoilWat", 2)
    day = next(
        i for i, line in enumerate(printed) if (line["YEAR"], line["DOY"]) == ("1982", "146")
    )
    assert printed[day]["LATFC"] == "6118" and mine[day]["LATFC"] == 6117.5


@pytest.mark.parametrize("case", ["ixim_air_dry_topsoil", "sorghum_air_dry_topsoil"])
def test_the_topsoil_starts_at_the_single_precision_product_of_air_dry_soil(case):
    messages = experiment(case)[3]
    # The initial water of the top layer is below 0.30 of its lower limit, 0.305
    raised = [m[3] for m in messages["WARNING"] if m[3][0] == "Initial soil water content < LL."]
    assert len(raised) == 1 and raised[0][4].split()[:4] == [
        "1",
        raised[0][4].split()[1],
        "0.305",
        "0.092",
    ]
    soil = inputs(case, 1)["soil"]
    assert soil.layers[0].slll == 0.305
    # 0.30 * 0.305 in single precision is one unit of the last place above the REAL of 0.0915
    product = single(single(0.30) * single(0.305))
    assert product == 0.09150000661611557 and single(0.30 * 0.305) == 0.09149999916553497
    # The methane of every day follows from it: the fluxes of an aerated soil are those of a
    # solver that does not converge, of either sign
    printed, mine = daily(case, "GHG", 1)
    assert len(printed) == len(mine) > 100
    fluxes = [float(line["CH4GED"]) for line in printed]
    assert max(fluxes) > 30.0 and (min(fluxes) < -1000.0 or case.startswith("sorghum"))
    for line, row in zip(printed, mine):
        for code in ("CH4GED", "CH4EC", "CO2GED", "MCEQC", "TCEQC"):
            assert same(line[code], row[code], code), (line["DOY"], code, line[code], row[code])


def test_the_note_of_the_soil_layers_is_written_from_single_precision():
    runs, _, _, messages, _ = experiment("cropsim_soil_message")
    notes = [m[3] for m in messages["INFO"] if m[3][0] == "Additional soil properties"]
    mine = [m.lines for m in runs[0].messages if m.kind == "INFO" and m.lines[0] == notes[0][0]]
    # The layer from 5 to 15 cm is half of one of 26.4 cmol/kg and half of one of 24.5: 25.45
    assert notes[0][5].split()[:2] == ["2", "25.5"]
    assert f_fmt(25.45, 6, 1) == "  25.4" and f_fmt(single(25.45), 6, 1) == "  25.5"
    assert mine == notes and len(notes) == 1


# case: the routine that writes the message, its sentence, and the day that each crop ends
OUT_OF_RESERVES = {
    "maize_seed_below_the_profile": (
        "MZPHEN",
        " " * 10 + "No emergence. Seed ran out of metabolite.",
        [1982077, 1982089, 1982093],
    ),
    "ixim_seed_below_the_profile": (
        "MZPHEN",
        " " * 10 + "No emergence. Seed ran out of metabolite.",
        [1982089, 1982093],
    ),
    "sorghum_seed_below_the_profile": (
        "SGPHEN",
        " " * 10 + "Seed ran out of metabolite due to deep planting",
        [1980189, 1980192],
    ),
    "nwheat_seed_below_the_profile": (
        "WHPHEN",
        " " * 10 + "Seed ran out of metabolite due to deep planting",
        [1981326, 1981336],
    ),
}


@pytest.mark.parametrize("case", OUT_OF_RESERVES)
def test_seed_in_the_last_layer_or_below_the_profile_germinates_and_runs_out_of_reserves(case):
    runs, reference, texts, messages, _ = experiment(case)
    key, sentence, ends = OUT_OF_RESERVES[case]
    found = [(m[0], m[2], m[3]) for m in messages["WARNING"] if m[1] == key]
    assert found == [(n, day, [sentence]) for n, day in enumerate(ends, 1)]
    for number, (run, day) in enumerate(zip(runs, ends), 1):
        printed = reference[number]["Summary"]
        assert (printed["EDAT"], printed["MDAT"], printed["CWAM"]) == ("-99", str(day), "0")
        assert (run.summary["EDAT"], run.summary["MDAT"], run.summary["CWAM"]) == (-99, day, 0.0)
        # The seed germinated: the crop ends on the day that it was to emerge
        assert sentence in of_run(texts["OVERVIEW.OUT"], number)
        assert sentence in of_run(run.overview, 1) and NO_GERMINATION not in run.overview
    # The deeper the seed, the later the day on which it was to emerge
    assert ends == sorted(ends) and len(set(ends)) == len(ends)


@pytest.mark.parametrize("case", ["maize_seed_below_the_profile", "ixim_seed_below_the_profile"])
def test_the_roots_of_maize_sown_below_the_profile_grow_from_the_seed(case):
    run = EXPERIMENTS[case][3]  # the last crop, sown 65 cm deep in a profile of 60 cm
    printed, mine = daily(case, "PlantGro", run)
    first = ["0.65", "0.66", "0.68", "0.69", "0.70", "0.71", "0.73"]
    assert [line["RDPD"] for line in printed[:7]] == first
    assert all(same(line["RDPD"], row["RDPD"], "RDPD") for line, row in zip(printed, mine))
    assert float(printed[-1]["RDPD"]) > 1.0 and len(printed) == len(mine) > 30


def test_the_roots_of_sorghum_sown_below_the_profile_are_at_its_bottom():
    for run, first in ((1, "0.55"), (2, "0.60")):
        printed, mine = daily("sorghum_seed_below_the_profile", "PlantGro", run)
        assert printed[0]["RDPD"] == first and {line["RDPD"] for line in printed[3:]} == {"0.60"}
        assert all(same(line["RDPD"], row["RDPD"], "RDPD") for line, row in zip(printed, mine))


def test_the_roots_of_nwheat_sown_below_the_profile_are_at_its_bottom_from_the_next_day():
    printed, mine = daily("nwheat_seed_below_the_profile", "PlantGro", 2)
    assert printed[0]["RDPD"] == "0.6500" and {line["RDPD"] for line in printed[1:]} == {"0.6000"}
    assert (mine[0]["RDPD"], mine[1]["RDPD"]) == (single(0.65), single(0.6))
    # Sown in the last layer, the roots stay at the seed
    printed, mine = daily("nwheat_seed_below_the_profile", "PlantGro", 1)
    assert {line["RDPD"] for line in printed} == {"0.5500"}
    assert {row["RDPD"] for row in mine} == {single(0.55)}


def test_rice_sown_below_the_profile_emerges():
    runs, reference, _, messages, _ = experiment("rice_seed_below_the_profile")
    sentence = "Seed ran out of metabolite due to deep planting."
    assert [(m[0], m[2], m[3]) for m in messages["WARNING"] if m[1] == "RIPHEN"] == [
        (1, 1980046, [sentence]),
        (2, 1980052, [sentence]),
    ]
    for number, emerged, matured in ((1, 1980046, 1980146), (2, 1980052, 1980150)):
        printed, mine = reference[number]["Summary"], runs[number - 1].summary
        assert (printed["EDAT"], printed["MDAT"]) == (str(emerged), str(matured))
        assert (mine["EDAT"], mine["MDAT"]) == (emerged, matured)
        assert mine["HWAM"] > 4000.0
    # The roots start at the seed, 5 cm below the profile
    printed, mine = daily("rice_seed_below_the_profile", "PlantGro", 2)
    first = ["0.65", "0.65", "0.65", "0.65", "0.68", "0.70", "0.73"]
    assert [line["RDPD"] for line in printed[:7]] == first
    assert all(same(line["RDPD"], row["RDPD"], "RDPD") for line, row in zip(printed, mine))


@pytest.mark.parametrize(
    "case",
    [
        "maize_seed_below_the_profile",
        "ixim_seed_below_the_profile",
        "sorghum_seed_below_the_profile",
        "rice_seed_below_the_profile",
        "nwheat_seed_below_the_profile",
        "cropsim_wheat_stand",
        "cropsim_barley_stand",
    ],
)
def test_a_planting_depth_over_100_cm_stops_the_run(case):
    # IPEXP refuses it before any model reads it (its error 14); 100 cm is the last depth
    # that it takes
    def run(depth):
        kw = inputs(case, 1)
        planting = kw["experiment"].planting(kw["experiment"].treatment(1).mp)
        planting.pldp = depth
        return Session("A", outputs=["Summary.OUT"]).run(**kw)

    with pytest.raises(ValueError, match="planting depth must be positive and at most 100 cm"):
        run(100.1)
    with pytest.raises(ValueError, match="planting depth must be positive and at most 100 cm"):
        run(0.0)
    (result,) = run(100.0)
    assert result.summary["PDAT"] > 0


@pytest.mark.parametrize("case", ["nwheat_seed_below_the_profile", "cropsim_wheat_stand"])
def test_more_than_9999_kg_of_seed_stop_the_run(case):
    # OPTEMPY2K gives such a number twice to a format with one place for it. DSSAT-CSM ran the
    # wheat of KSAS8101, the maize of UFGA8201, the soybean of CLMO8501 and the rice of DTSP8502
    # with 9999 kg/ha, and stopped with 10000 in the four of them (error 5006)
    def run(seed):
        kw = inputs(case, 1)
        planting = kw["experiment"].planting(kw["experiment"].treatment(1).mp)
        planting.plwt = seed
        return Session("A", outputs=["Summary.OUT"]).run(**kw)

    with pytest.raises(ValueError, match="planting material must be at most 9999 kg/ha"):
        run(10000.0)
    (result,) = run(9999.0)
    assert result.summary["PDAT"] > 0


def test_the_validator_takes_a_soil_from_the_file_that_dssat_reads():
    # DSSAT-CSM reads a profile from SOIL.SOL when it is there, and from the file of the
    # first two characters of its code otherwise: UFON780006 is in SOIL.SOL and in UF.SOL,
    # with other values.
    folder = Path("Soil")
    both = [folder / "SOIL.SOL", folder / "UF.SOL"]
    assert soil_file("UFON780006", both) == folder / "SOIL.SOL"
    assert soil_file("UFON780006", both[::-1]) == folder / "SOIL.SOL"
    assert soil_file("UFBG760002", [folder / "SG.SOL", folder / "UF.SOL"]) == folder / "UF.SOL"
    assert soil_file("IBMZ910014", [folder / "MZ.SOL"]) == folder / "MZ.SOL"
