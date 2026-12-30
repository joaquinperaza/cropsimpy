"""Seasons and replications of the seasonal files and the rotations that DSSAT distributes.

What a run finds of the one before when CSM starts the next year of a treatment, or the next
replication of a rotation. ``tests/data/README.md`` says how DSSAT-CSM ran them.
"""

import re

from conftest import DATA
from test_beyond_the_experiments import decoded, lines, same
from test_forecast import cape_weather, wheat
from test_uncommon_options import INPUTS, genotype_files

from cropsimpy.core.session import Session, simulate_sequence
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Climate

CASES = DATA / "seasons_and_replications"


def test_the_overview_of_a_season_may_have_the_start_of_the_one_before():
    """CSM calls ``MULTIRUN`` before it gives the modules the new date; only a warning, and the
    planting day of the models that use ``OPVIEW``, call it again."""
    folder = CASES / "wheat_of_three_years"
    session = Session("N", outputs=["OVERVIEW.OUT", "WARNING.OUT"])
    arguments = wheat() | {"weather": cape_weather()}
    runs = session.run(Experiment.from_filex(folder / "CAPE8404.SNX"), 1, **arguments)
    overview = "".join(run.overview for run in runs)
    starts = re.findall(r"STARTING DATE  : (.*)", overview)
    assert starts == ["JAN  1 1984", "JAN  1 1984", "JAN  1 1986"]  # The third one warns
    assert [run.summary["SDAT"] for run in runs] == [1984001, 1985001, 1986001]
    assert lines(overview) == lines(decoded((folder / "OVERVIEW.OUT").read_bytes()))


def test_the_first_run_of_a_replication_keeps_the_surface_litter_of_the_last():
    """``SoilNoPoBal`` sets ``LITEi(0,N)`` only in the runs after the first of a rotation."""
    folder = CASES / "beans_and_soybean_twice"
    experiment = Experiment.from_filex(folder / "UFGA7804.SQX")

    def genotypes(entry, model):
        if entry.cr == "FA":
            return None, None, None
        cultivars, ecotypes, species = genotype_files("CRGRO048", entry.cr)
        cultivar = Cultivar.from_cul(cultivars, entry.ingeno)
        return cultivar, Ecotype.from_eco(ecotypes, cultivar.eco), Species.from_spe(species)

    runs = simulate_sequence(
        experiment, climate=Climate.from_cli(INPUTS / "UFGA.CLI"), genotypes=genotypes,
        soil=Soil.from_sol(folder / "SOIL.SOL", "IBSB910015"), outputs=["SoilNBalSum.OUT"],
    )  # fmt: skip
    table = (folder / "SoilNBalSum.OUT").read_text(encoding="latin-1").splitlines()
    codes = next(line for line in table if line.startswith("@Run")).split()
    rows = [dict(zip(codes, x.split(), strict=True)) for x in table if re.match(r" *\d+ ", x)]
    assert len(rows) == len(runs) == 12
    for number, (row, run) in enumerate(zip(rows, runs), 1):
        for code in codes[4:]:
            assert same(row[code], run.n_balance[code], code, 2), (number, code, row[code])
    assert [row["SN0Di"] for row in rows][5:7] == ["171.40", "171.40"]
