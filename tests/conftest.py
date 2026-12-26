"""Helpers shared by the tests that compare cropsimpy with outputs of DSSAT-CSM."""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from math import isfinite
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from cropsimpy.core.session import Session
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.out import read_out_text
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.weather import Weather

DATA = Path(__file__).parent / "data"
INPUTS = DATA / "inputs"


def printed_tolerance(text: str) -> float:
    """Return how far a value may be from what DSSAT printed and still agree with it.

    Half a unit of the last decimal printed, plus one part in ten thousand: DSSAT computes in
    single precision and cropsimpy in double, so a value that sits on a rounding boundary can
    fall on either side of it.
    """
    decimals = len(text.partition(".")[2])
    return 0.5 * 10.0**-decimals + 1.0e-4 * abs(float(text)) + 1.0e-9


def differences(
    expected: Sequence[Mapping[str, str]],
    simulated: Sequence[Mapping[str, float]],
    codes: Iterable[str],
) -> list[str]:
    """Compare day by day and return a description of every value that does not agree.

    ``expected`` holds the rows of a DSSAT output file as text (see ``read_out_text``) and
    ``simulated`` the rows cropsimpy produced, both with DSSAT's output codes as keys.
    """
    codes = list(codes)
    found = []
    for reference, row in zip(expected, simulated, strict=True):
        for code in codes:
            printed = reference[code]
            try:
                value = float(printed)
            except ValueError:
                continue  # Text, or a number too wide for its column ("******").
            if abs(value - row[code]) > printed_tolerance(printed):
                day = f"{reference.get('YEAR', '')}-{reference.get('DOY', '')}"
                found.append(f"{day} {code}: DSSAT {printed}, cropsimpy {row[code]}")
    return found


def event_differences(expected: Sequence[Mapping], simulated: Sequence[Mapping]) -> list[str]:
    """Compare the events of ``MgmtEvent.OUT`` and return a description of every difference.

    ``expected`` holds the events of a run as `read_mgmtevent` reads them, with their values as
    text, and ``simulated`` those of cropsimpy. Numbers agree at the precision DSSAT printed;
    the date, the crop, the stage and the operation must be the same text.
    """
    found = []
    if len(expected) != len(simulated):
        found.append(f"{len(expected)} events in DSSAT, {len(simulated)} in cropsimpy")
    for number, (reference, event) in enumerate(zip(expected, simulated), 1):
        where = f"event {number} ({reference['DATE']}, {reference['OPERATION'] or 'stage'})"
        for code in ("DATE", "CR", "STNAME", "OPERATION"):
            if reference[code] != event[code]:
                found.append(
                    f"{where} {code}: DSSAT {reference[code]!r}, cropsimpy {event[code]!r}"
                )
        for code in ("RUN", "DOY", "DAS", "DAP", "STAGE"):
            if reference[code] is not None and int(reference[code]) != event[code]:
                found.append(f"{where} {code}: DSSAT {reference[code]}, cropsimpy {event[code]}")
        pairs = [("QUANTITY", reference.get("QUANTITY"), event.get("QUANTITY"))]
        if reference.get("UNIT", "") != event.get("UNIT", ""):
            found.append(
                f"{where} UNIT: DSSAT {reference.get('UNIT')}, cropsimpy {event.get('UNIT')}"
            )
        harvested = list(zip(reference.get("HARVESTED", []), event.get("HARVESTED", [])))
        if len(harvested) != len(reference.get("HARVESTED", [])) or len(harvested) != len(
            event.get("HARVESTED", [])
        ):
            found.append(f"{where}: the harvest lines differ")
        for line, (printed, simulated_line) in enumerate(harvested, 1):
            if printed["TEXT"] != simulated_line["TEXT"]:
                found.append(f"{where} harvest line {line}: {printed['TEXT']!r}")
            pairs.append((f"PERCENT {line}", printed["PERCENT"], simulated_line["PERCENT"]))
            pairs.append((f"AMOUNT {line}", printed["AMOUNT"], simulated_line["AMOUNT"]))
        for code, printed, value in pairs:
            if printed is None and value is None:
                continue
            if printed is None or value is None:
                found.append(f"{where} {code}: DSSAT {printed}, cropsimpy {value}")
                continue
            try:
                number_printed = float(printed)
            except ValueError:
                continue  # Too wide for its field ("*******")
            tolerance = printed_tolerance(printed)
            if not isfinite(value) or abs(number_printed - value) > tolerance:
                found.append(f"{where} {code}: DSSAT {printed}, cropsimpy {value}")
    return found


@dataclass
class Case:
    """A reference run: a treatment of an experiment, run by DSSAT-CSM day by day."""

    folder: str  # Reference run, under tests/data
    experiment: str  # FileX in that folder
    treatment: int
    weather: tuple[str, ...]
    soil_file: str  # In the folder of the run if it has it, in tests/data/inputs otherwise
    genotype: str  # Name of the .CUL, .ECO and .SPE files
    days: int  # Days from the start of the simulation to harvest, both included
    crop_days: int  # Days from planting to harvest, both included
    layers: int  # Soil layers of the model
    # Values that do not agree with DSSAT, by output file: "year-day code". See the README.
    known: dict[str, list[str]] = field(default_factory=dict)


def load(folder: Path, case: Case) -> dict:
    """Return the arguments of ``simulate`` for a case, with the FileX of ``folder``."""
    return arguments(
        folder / case.experiment, case.treatment, case.weather, case.soil_file, case.genotype
    )


def arguments(
    filex: Path, treatment: int, weather: Sequence[str], soil_file: str, genotype: str
) -> dict:
    """Return the arguments of ``simulate`` for a treatment of an experiment file."""
    experiment = Experiment.from_filex(filex)
    level = experiment.treatment(treatment)
    entry = experiment.cultivar(level.cu)
    field_ = experiment.field(level.fl)
    cultivar = Cultivar.from_cul(INPUTS / f"{genotype}.CUL", entry.ingeno)
    soil_path = filex.parent / soil_file
    if not soil_path.exists():
        soil_path = INPUTS / soil_file
    return {
        "experiment": experiment,
        "treatment": treatment,
        "weather": Weather.from_wth(*(INPUTS / name for name in weather)),
        "soil": Soil.from_sol(soil_path, field_.id_soil),
        "cultivar": cultivar,
        "ecotype": Ecotype.from_eco(INPUTS / f"{genotype}.ECO", cultivar.eco),
        "species": Species.from_spe(INPUTS / f"{genotype}.SPE"),
    }


def check(case: Case, file: str, simulated: list[dict[str, float]], days: int, columns: int):
    """Compare every day and every column of a daily output file of DSSAT."""
    ((_, _, codes, expected),) = read_out_text(DATA / case.folder / file)
    assert len(simulated) == len(expected) == days

    compared = [code for code in codes if code in simulated[0]]
    assert len(compared) == columns
    # The columns that the options turn on in DSSAT, and no others, in its order
    assert list(simulated[0]) == codes

    found = differences(expected, simulated, compared)
    assert [line.partition(":")[0] for line in found] == case.known.get(file, []), (
        f"{len(found)} differences:\n" + "\n".join(found[:20])
    )
    return codes


def as_written(text: str, value) -> bool:
    """Whether a number is written with the digits of ``text`` (Fortran: an exact half to even).

    A field without decimals may be an integer that the model rounded, half away from zero.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return True
    try:
        expected = Decimal(text)
        digits = len(text.partition(".")[2])
        unit = Decimal(1).scaleb(-digits)
        exact = Decimal(value)
        if exact.quantize(unit, rounding=ROUND_HALF_EVEN) == expected:
            return True
        return not digits and exact.quantize(unit, rounding=ROUND_HALF_UP) == expected
    except (InvalidOperation, ValueError):
        return True  # Text, or asterisks: the comparison of the values has classified it


def read_summary(path: Path, run: int = -1) -> dict[str, str]:
    """Return the values of a run of a ``Summary.OUT`` file, as text, by column code.

    ``run`` is the position of the run in the file (the last one by default). The columns from
    the dates on hold one word each, so they are counted from the right: the treatment name,
    to their left, may hold blanks. The treatment number is returned as ``TRNO``.
    """
    lines = path.read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    rows = [line for line in lines if line.strip() and line[0] not in "*!@"]
    values = rows[run].split()
    count = len(header) - header.index("SDAT")
    return {"TRNO": values[1]} | dict(zip(header[-count:], values[-count:]))


def read_inp(path: Path) -> dict[str, list[str]]:
    """Return the lines of each section of a ``DSSAT48.INP`` file, by section name."""
    sections: dict[str, list[str]] = {}
    name = ""
    for line in path.read_text(encoding="latin-1").splitlines():
        if line.startswith("*"):
            name = line.strip()
            sections[name] = []
        elif name:
            sections[name].append(line)
    return sections


@pytest.fixture(scope="module", autouse=True)
def release_the_runs_of_a_file(request):
    """Empty the caches of a test file after its last test: they hold whole runs.

    Kept until the end, as ``functools.cache`` does, those of the suite are gigabytes in a process.
    """
    yield
    for value in vars(request.module).values():
        if hasattr(value, "cache_clear") and value.__module__ == request.module.__name__:
            value.cache_clear()


@pytest.fixture(scope="session")
def soybean_reference(tmp_path_factory):
    """Unpack the original, non-tabular mode-A output once for the file readers."""
    root = tmp_path_factory.mktemp("soybean-reference")
    with ZipFile(DATA / "soybean/supplemental.zip") as archive:
        archive.extractall(root)
    return root


@pytest.fixture(scope="session")
def soybean_supplemental():
    """Simulate the 36 FileX in order, retaining only the small seasonal reports."""
    from reference.validate_soybean import Inputs

    inputs = Inputs(INPUTS / "soybean", INPUTS)
    outputs = {
        "Summary.OUT", "RunList.OUT", "OVERVIEW.OUT", "Evaluate.OUT", "MgmtEvent.OUT",
        "WARNING.OUT", "INFO.OUT", "OUTPUT.LST", "SoilNiBal.OUT", "SoilNoBal.OUT",
        "SoilWatBal.OUT", "SoilCBal.OUT",
    }  # fmt: skip
    runs = {}
    for filex in sorted((DATA / "soybean").glob("*/*.SBX")):
        experiment = Experiment.from_filex(filex)
        inputs.start_experiment(filex)
        inputs.session = Session("A", outputs=outputs)
        for run, treatment in enumerate(experiment.treatments, 1):
            result = inputs.run(experiment, treatment.n)
            assert (result.run, result.trtnum) == (run, treatment.n)
            runs[filex.stem, run] = SimpleNamespace(
                run_list=result.run_list,
                output_list=result.output_list,
                overview=result.overview,
                messages=result.messages,
                management_events=result.management_events,
                soil_water_balance=result.soil_water_balance,
                carbon_balance=result.carbon_balance,
                inorganic_n_balance=result.inorganic_n_balance,
                organic_n_balance=result.organic_n_balance,
            )
    assert len(runs) == 189
    return runs
