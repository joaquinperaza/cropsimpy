"""``OVERVIEW.OUT`` of a session whose first run does not write it, against DSSAT-CSM v4.8.6.4.

The title of the file (``*SIMULATION OVERVIEW FILE``) goes with the run that makes it. ``OPVIEW``
(the generic report: CERES-Maize, IXIM, CERES-Sorghum, CERES-Rice, NWheat, CROPGRO) and
``CRP_Output`` (CROPSIM) look for the file when the season starts: they write the title when
there is none and add to it otherwise. A session whose first runs are fallows or have
``OVVEW = N`` has the title with a later run.

``CER_Output`` (CSCER, the wheat and barley of CERES) opens the file in its first run. In a
later run it adds to the file if there is one and, if there is none, opens nothing: the lines go
to the unit that it never connected, which gfortran writes to ``fort.505`` (``fort.506`` after
another model), and the session has no ``OVERVIEW.OUT`` unless another run makes it. That is a
defect of DSSAT-CSM, kept here as it is: the rules of `cropsimpy.core.outputs.dssat_outputs` say
that CSCER does not write the file in those runs.

DSSAT-CSM ran each session in mode A with no crop model on the command line: every treatment
has its level of simulation controls, with its model and its ``OVVEW``. The folders of
``tests/data/overview_sessions`` keep the experiment file, ``OVERVIEW.OUT`` (if DSSAT-CSM made
one) and ``OUTPUT.LST``. See "The title of OVERVIEW.OUT" in ``tests/data/README.md``.
"""

import gzip
import re
from functools import cache

import pytest
from conftest import DATA, INPUTS
from test_csv_outputs import listed, maize_of_its_model
from test_runs import genotype

from cropsimpy.core.outputs import default_outputs, dssat_outputs
from cropsimpy.core.session import Session, run_model
from cropsimpy.io.observed import read_observed, read_observed_text
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.weather import Weather

SESSIONS = DATA / "overview_sessions"
TITLE = "*SIMULATION OVERVIEW FILE"
# The session: the runs that write to OVERVIEW.OUT in DSSAT-CSM and the one with the title
CASES = {
    # CERES-Maize with OVVEW = N and then Y
    "maize-silent-then-loud": ([False, True], 2),
    # EBPL8501 with its treatments in the opposite order: two fallows and then two maize crops
    "maize-fallows-first": ([False, False, True, True], 3),
    # CROPSIM with OVVEW = N and then Y
    "cscrp-silent-then-loud": ([False, True], 2),
    # CSCER with OVVEW = N and then Y: no file, the lines of the second run go to fort.505
    "cscer-silent-then-loud": ([False, False], None),
    # CSCER with OVVEW = Y, N and Y: the file of the first run is there for the third
    "cscer-loud-silent-loud": ([True, False, True], 1),
    # CROPSIM and NWheat with OVVEW = N, and then CSCER, CROPSIM and NWheat with Y: the lines
    # of CSCER go to fort.506 and CROPSIM makes the file
    "wheat-three-models": ([False, False, False, True, True], 4),
}
WHEAT = {"CSCER": "WHCER048", "CSCRP": "WHCRP048", "WHAPS": "WHAPS048"}


def wheat_of_its_model(cultivar, model):
    return genotype(WHEAT[model[:5]], cultivar.ingeno)


def lines(text: str) -> list[str]:
    """The lines of ``OVERVIEW.OUT`` without the time of the run and the trailing blanks."""
    return [re.sub(r"(?<=-HEAD)  [A-Z]{3} .*", "", line.rstrip()) for line in text.splitlines()]


@cache
def session(case: str):
    """The results of the runs of a session and whether DSSAT-CSM writes OVERVIEW.OUT in each."""
    folder = SESSIONS / case
    (filex,) = [path for path in folder.iterdir() if path.suffix.endswith("X")]
    experiment = Experiment.from_filex(filex)
    if filex.suffix == ".WHX":
        weather = Weather.from_wth(INPUTS / "KSAS8101.WTH", INPUTS / "KSAS8201.WTH")
        soil, genotypes = Soil.from_sol(INPUTS / "SOIL.SOL", "IBWH980018"), wheat_of_its_model
    elif filex.stem == "UFGA8201":
        weather = Weather.from_wth(INPUTS / "UFGA8201.WTH")
        soil, genotypes = Soil.from_sol(INPUTS / "MZ.SOL", "IBMZ910014"), maize_of_its_model
    else:
        weather = Weather.from_wth(INPUTS / "EBCH8401.WTH", INPUTS / "EBCH8501.WTH")
        soil, genotypes = Soil.from_sol(INPUTS / "MZ.SOL", "EBMZ850001"), maize_of_its_model
    observed = read_observed_text(INPUTS / f"{filex.stem}{filex.suffix[:3]}A")
    series = INPUTS / f"{filex.stem}{filex.suffix[:3]}T"
    runs = Session("A", default_outputs() | {"OVERVIEW.OUT", "OUTPUT.LST"})
    results, written = [], []
    for entry in experiment.treatments:
        entry_cultivar = experiment.cultivar(entry.cu)
        cultivar, ecotype, species = (
            genotypes(entry_cultivar, run_model(experiment, entry))
            if entry_cultivar.cr != "FA"
            else (None, None, None)
        )
        (result,) = runs.run(
            experiment,
            entry.n,
            weather=weather,
            soil=soil,
            cultivar=cultivar,
            ecotype=ecotype,
            species=species,
            observed=observed,
            observed_daily=read_observed(series) if series.is_file() else None,
        )
        results.append(result)
        written.append("OVERVIEW.OUT" in dssat_outputs(runs.land))
    return results, written


@pytest.mark.parametrize("case", CASES)
def test_the_run_that_makes_overview_out_writes_its_title(case):
    writes, titled = CASES[case]
    results, written = session(case)
    assert written == writes
    file = SESSIONS / case / "OVERVIEW.OUT.gz"
    assert file.is_file() == any(writes)
    mine = "".join(result.overview for result, wrote in zip(results, written) if wrote)
    if not any(writes):
        assert mine == ""
        return
    # CSCER and CROPSIM write the degree sign of their source files, which are UTF-8
    expected = lines(gzip.decompress(file.read_bytes()).decode("utf-8"))
    assert expected[0] == TITLE and expected.count(TITLE) == 1
    assert sum(line.startswith("*RUN") for line in expected) == sum(writes)
    assert lines(mine) == expected
    # The title is in the text of the run that makes the file, and in none that adds to it
    for number, (result, wrote) in enumerate(zip(results, written), start=1):
        if wrote:
            assert result.overview.startswith(TITLE) == (number == titled), number


@pytest.mark.parametrize("case", CASES)
def test_output_lst_has_overview_out_when_a_run_made_it(case):
    writes, _ = CASES[case]
    results, _ = session(case)
    expected = (SESSIONS / case / "OUTPUT.LST").read_text(encoding="latin-1")
    assert results[-1].output_list == expected
    assert ("OVERVIEW.OUT" in listed(expected)) == any(writes)
