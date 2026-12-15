"""The reports of CERES-Maize against DSSAT-CSM v4.8.6.4: OVERVIEW.OUT, Evaluate.OUT, EnvSum.OUT.

CERES-Maize reports through the generic routines of DSSAT-CSM: ``OPVIEW`` writes its part of
``OVERVIEW.OUT`` (the header of the run, the table of the development stages, the main
variables simulated and measured, the yield), ``OPSTRESS`` the environment and stresses of its
phases and the resource productivity, and ``OPSUM`` writes ``Evaluate.OUT`` and ``EnvSum.OUT``.
The reference runs are variants of the maize runs of ``tests/data`` with every output switched
on (``VBOSE = D``), and the maize experiments run in one go: every line of the files is
compared, as text, but the line with the date of the run. The warnings and notes of the
management modules, of CERES-Maize and of the input module are compared with ``WARNING.OUT``
and ``INFO.OUT``. See the section "The reports of the run" of ``tests/data/README.md``.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from pathlib import Path

import pytest
from conftest import DATA, INPUTS, printed_tolerance

from cropsimpy.core.simulation import SimulationResult, simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.summary import env_summary_text, evaluate_text
from cropsimpy.io.observed import read_observed_text
from cropsimpy.io.out import read_messages
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.weather import Weather

# The routines whose messages cropsimpy writes in these runs and compares (their ERRKEY)
ERRKEYS = {
    "AUTPLT", "AUTHAR", "FPLACE", "RPLACE", "IRRIG", "TILLAG", "PLANTS", "MZPHEN", "MZ_GRO",
    "READA", "IPEXP", "IPSIM", "IPRES", "IPPLNT",
}  # fmt: skip
# The line of a header with the version and the date of the run, which cannot be DSSAT's
STAMP = re.compile(r"DSSAT Cropping System Model Ver\. \d\.\d\.\d\.\d{3} ")


@dataclass(frozen=True)
class Run:
    """A reference run: a treatment of an experiment file in its folder under tests/data."""

    folder: str
    filex: str
    treatment: int
    run: int = 1  # Number of the run in DSSAT's session

    @property
    def path(self) -> Path:
        return DATA / self.folder


def first_of(folder: Path, name: str) -> Path:
    """Return the file of a run folder, or of tests/data/inputs if the folder lacks it."""
    return folder / name if (folder / name).exists() else INPUTS / name


def arguments(folder: Path, filex: str, treatment: int) -> dict:
    """Return the arguments of ``simulate`` for a treatment, with its measurements."""
    experiment = Experiment.from_filex(folder / filex)
    trt = experiment.treatment(treatment)
    entry = experiment.cultivar(trt.cu)
    field_ = experiment.field(trt.fl)
    sdate = experiment.simulation_control(trt.sm).general.sdate
    genotype, soil_file = {
        "WHX": ("WHCER048", "SOIL.SOL"),
        "BAX": ("BACER048", "IB.SOL"),
        "MZX": ("MZCER048", "MZ.SOL"),
    }[filex[-3:]]
    # A fallow takes the genotype of the maize of its experiment, which it does not use.
    ingeno = entry.ingeno if entry.cr != "FA" else experiment.cultivar(1).ingeno
    cultivar = Cultivar.from_cul(INPUTS / f"{genotype}.CUL", ingeno)
    wsta = field_.wsta.strip()
    if len(wsta) == 8:  # A file name: the next years follow it.
        names = [f"{wsta[:4]}{(int(wsta[4:6]) + k) % 100:02d}{wsta[6:]}.WTH" for k in range(3)]
    else:
        names = [f"{wsta[:4]}{(sdate.year + k) % 100:02d}01.WTH" for k in range(3)]
    weather = [path for name in names if (path := first_of(folder, name)).exists()]
    filea = first_of(folder, filex[:-1] + "A")
    return {
        "experiment": experiment,
        "treatment": treatment,
        "weather": Weather.from_wth(*weather),
        "soil": Soil.from_sol(INPUTS / soil_file, field_.id_soil),
        "cultivar": cultivar,
        "ecotype": Ecotype.from_eco(INPUTS / f"{genotype}.ECO", cultivar.eco),
        "species": Species.from_spe(INPUTS / f"{genotype}.SPE"),
        "observed": read_observed_text(filea) if filea.exists() else None,
    }


@cache
def result(run: Run) -> SimulationResult:
    return simulate(**arguments(run.path, run.filex, run.treatment), run=run.run)


def text_lines(path: Path) -> list[str]:
    """Return the lines of a file of DSSAT, decoded as DSSAT wrote them."""
    data = path.read_bytes()
    try:
        return data.decode("utf-8").splitlines()
    except UnicodeDecodeError:
        return data.decode("latin-1").splitlines()


def same_text(expected: list[str], produced: list[str]) -> list[str]:
    """Return the lines that differ, but for those with the version and date of the run."""
    found = []
    if len(expected) != len(produced):
        found.append(f"{len(expected)} lines in DSSAT, {len(produced)} in cropsimpy")
    for number, (line, ours) in enumerate(zip(expected, produced, strict=False), 1):
        if STAMP.search(line) and STAMP.search(ours):
            continue
        if line != ours:
            found.append(f"line {number}:\n  DSSAT     {line!r}\n  cropsimpy {ours!r}")
    return found


def maize(folder: str, treatment: int = 1) -> Run:
    return Run(folder, "UFGA8201.MZX", treatment)


RUNS = [
    maize("ufga8201_trt1_reports"),  # Rainfed, 116 kg N/ha
    maize("ufga8201_trt3_reports", 3),  # Irrigated, 116 kg N/ha
    maize("ufga8201_trt4_reports", 4),  # Irrigated, 401 kg N/ha
    maize("ufga8201_potential_reports"),  # Without the water and nitrogen balances
    maize("ufga8201_water_trt1_reports"),  # Water balance only
    maize("ufga8201_flood_trt1_reports"),  # Flooded: the crop fails 24 days after planting
    maize("ufga8201_plant_a_fail_trt1_reports"),  # Never planted: the window closes
    maize("ufga8201_auto_trt1_reports"),  # Automatic planting, irrigation and harvest
    Run("iuaf9901_trt4_reports", "IUAF9901.MZX", 4),  # Harvest date, 11 layers, slow filling
]


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
def test_the_overview_matches_dssat(run):
    expected = text_lines(run.path / "OVERVIEW.OUT")
    found = same_text(expected, result(run).overview.splitlines())
    assert found == [], "\n".join(found[:10])


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
def test_evaluate_matches_dssat(run):
    record = result(run).evaluate
    experiment = Experiment.from_filex(run.path / run.filex)
    produced = evaluate_text(record, experiment.description, datetime.now()).splitlines()
    expected = text_lines(run.path / "Evaluate.OUT")
    assert same_text(expected, produced) == []
    # The values of the line, by their header codes, are the numbers of the file.
    header, line = expected[2][1:].split(), expected[3]
    values = [line[:4], line[5:15], line[15:21], line[21:24], line[25:27]]
    values += [line[i : i + 8] for i in range(27, len(line), 8)]
    assert len(header) == len(values) == len(record) - 2
    for code, text in zip(header, values, strict=True):
        try:
            number = float(text)
        except ValueError:
            assert record[code] == text.strip(), code
            continue
        assert record[code] == pytest.approx(number, abs=printed_tolerance(text.strip())), code


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
def test_env_summary_matches_dssat(run):
    record = result(run).env_summary
    produced = env_summary_text(record, datetime.now()).splitlines()
    assert same_text(text_lines(run.path / "EnvSum.OUT"), produced) == []
    # Every number of the line is the value of its code.
    line = text_lines(run.path / "EnvSum.OUT")[-1]
    if line.startswith("@"):
        # A run without phases: the line of the run follows the header on the same line.
        line = line[line.index("NSTA") + 4 :]
    numbers = line.split()[9:]  # after the identifiers and the harvest date
    codes = [code for code in record if code not in ("TEXT",) and not code.startswith("Phase")]
    assert len(numbers) == len(codes) - 9
    for code, text in zip(codes[9:], numbers, strict=True):
        assert record[code] == pytest.approx(float(text), abs=printed_tolerance(text)), code


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
def test_the_messages_of_the_management_and_the_crop_match_dssat(run):
    messages = result(run).messages
    for kind in ("WARNING", "INFO"):
        expected = [
            (m.errkey, m.yrdoy, [line.rstrip() for line in m.lines])
            for m in read_messages(run.path / f"{kind}.OUT")
            if m.errkey in ERRKEYS
        ]
        produced = [
            (m.errkey, m.yrdoy, [line.rstrip() for line in m.lines])
            for m in messages
            if m.kind == kind and m.errkey in ERRKEYS
        ]
        assert produced == expected, kind


def test_the_runs_show_their_messages():
    # The runs exercise the messages of the planting window, of the harvest window, of a crop
    # that fails, of a crop that matures early and of a missing treatment in the FileA.
    keys = {m.errkey for run in RUNS for m in result(run).messages}
    assert {"AUTPLT", "AUTHAR", "MZ_GRO"} <= keys


# ----------------------------------------------------------------------------------------------
# Whole experiments: Evaluate.OUT and EnvSum.OUT of every treatment


EXPERIMENTS = {
    "ufga8201": 6,
    "brpi0202": 8,
    "flsc8101": 2,
    "ibwa8301": 6,
    "iuaf9901": 4,
    "siaz9501": 8,
    "siaz9601": 9,
    "gagr0201": 6,
    "ebpl8501": 2,  # Treatments 3 and 4 use the CENTURY organic matter model
}


# Values of Evaluate.OUT that do not agree with DSSAT, by experiment and treatment (see the
# README): the by-product of EBPL8501 treatment 2 is 9912.499 kg/ha in cropsimpy and a half
# kg/ha more in DSSAT's single-precision state, which NINT rounds to the other side.
KNOWN = {"ebpl8501-2": ["BWAMS"]}  # DSSAT 9913, cropsimpy 9912
# Values of EnvSum.OUT that do not agree, by experiment and treatment (see the README): the
# transpiration of the third phase of SIAZ9501 treatment 2 is 194.55 mm at a print tie, which
# the last bits of the water limits that SOILDYN changes with the organic matter decide.
KNOWN_ENVSUM = {"siaz9501-2": ["EPCP3"]}  # DSSAT 194.5, cropsimpy 194.6


def experiment_runs() -> list:
    return [
        pytest.param(
            Run(f"{name}_experiment_reports", f"{name.upper()}.MZX", trt, run=trt),
            id=f"{name}-{trt}",
        )
        for name, count in EXPERIMENTS.items()
        for trt in range(1, count + 1)
    ]


@pytest.mark.parametrize("run", experiment_runs())
def test_the_line_of_each_treatment_matches_dssat(run):
    simulated = result(run)
    evaluate = text_lines(run.path / "Evaluate.OUT")
    line = next(
        line for line in evaluate if line[:4].strip().isdigit() and int(line[:4]) == run.run
    )
    header = next(line for line in evaluate if line.startswith("@RUN"))[27:].split()
    ours = simulated.evaluate["TEXT"]
    assert len(ours) == len(line)
    found = [
        code
        for k, code in enumerate(header)
        if ours[27 + 8 * k : 35 + 8 * k] != line[27 + 8 * k : 35 + 8 * k]
    ]
    assert ours[:27] == line[:27]
    assert found == KNOWN.get(run.folder.split("_")[0] + f"-{run.treatment}", [])
    assert simulated.evaluate["HEADER"] == next(
        line for line in evaluate if line.startswith("@RUN")
    )
    envsum = text_lines(run.path / "EnvSum.OUT")
    line = next(line for line in envsum if line[:9].strip().isdigit() and int(line[:9]) == run.run)
    ours = simulated.env_summary["TEXT"]
    assert len(ours) == len(line)
    # The columns from HDAT on are right-aligned under their codes
    heading = next(line for line in envsum if line.startswith("@"))
    ends = [match.end() for match in re.finditer(r"\S+", heading[1:])]
    ends = [end + 1 for end in ends]
    codes = heading[1:].split()
    start = codes.index("HDAT")
    assert ours[: ends[start - 1]] == line[: ends[start - 1]]
    found = [
        codes[k]
        for k in range(start, len(codes))
        if ours[ends[k - 1] : ends[k]] != line[ends[k - 1] : ends[k]]
    ]
    assert found == KNOWN_ENVSUM.get(run.folder.split("_")[0] + f"-{run.treatment}", [])
