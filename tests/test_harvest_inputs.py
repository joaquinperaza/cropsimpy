"""The harvest level and other inputs that DSSAT-CSM takes, and those that stop it.

``IPHAR`` and ``IPAHAR`` read the whole level whatever the harvest option (``HARVS``) is: a date of
-99 stops a crop that is harvested at maturity too, and so does a growth stage without a
number. Each case is a run of treatment 2 of ``UFGA8201.MZX`` (maize, Gainesville, 1982) with a
harvest level of its own, and its result is that of DSSAT-CSM 4.8.6.4: the date of the harvest,
the grain and the by-product harvested, or nothing if DSSAT-CSM stopped.
"""

from functools import cache

import pytest
from conftest import INPUTS

from cropsimpy.core.session import Session
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.weather import Weather

HEADER = "*HARVEST DETAILS\n@H HDATE  HSTG  HCOM HSIZE   HPC  HBPC HNAME\n"
STOPPED = None
# The option; the date, the stage and the percentages of each harvest (_ is a blank); the result
CASES = [
    ("D", ["0 GS000 -99 -99"], STOPPED),
    ("D", ["0 GS000 -99 -99", "100 GS000 -99 -99"], STOPPED),
    ("D", ["100 GS000 -99 -99", "0 GS000 -99 -99"], (1982157, 821, 0)),
    ("D", ["-99 GS000 -99 -99"], STOPPED),
    ("M", ["-99 GS000 -99 -99"], STOPPED),
    ("A", ["-99 GS000 -99 -99"], STOPPED),
    ("G", ["-99 GS005 -99 -99"], STOPPED),
    ("M", ["82200 GS000 -99 -99", "-99 GS000 -99 -99"], STOPPED),
    ("M", ["82200 GS000 -99 -99"], (1982185, 2293, 0)),
    ("M", ["0 GS000 -99 -99"], (1982185, 2293, 0)),
    ("M", ["_ GS000 -99 -99"], (1982185, 2293, 0)),
    ("M", ["82000 GS000 -99 -99"], (1982185, 2293, 0)),
    ("M", ["82367 GS000 -99 -99"], (1982185, 2293, 0)),
    ("R", ["82367 GS000 -99 -99"], STOPPED),
    ("R", ["82000 GS000 -99 -99"], STOPPED),
    ("R", ["0 GS000 -99 -99"], STOPPED),
    ("R", ["80100 GS000 -99 -99"], STOPPED),
    ("R", ["80100 GS000 -99 -99", "82150 GS000 80 50"], (1982150, 329, 2580)),
    ("R", ["82120 GS000 -99 -99", "82150 GS000 -99 -99"], (1982150, 411, 0)),
    ("G", ["82200 GS005 -99 -99"], (1982183, 2293, 0)),
    ("G", ["82200 5 -99 -99"], (1982183, 2293, 0)),
    ("G", ["82200 GS5 -99 -99"], STOPPED),
    ("G", ["82200 GSxxx -99 -99"], STOPPED),
    ("M", ["82200 GSxxx -99 -99"], STOPPED),
    ("M", ["82200 GS000 80 50", "82210 GS000 70 20"], (1982185, 1834, 2652)),
    ("M", ["82200 GS000 80.6 50.5"], (1982185, 1857, 2652)),
    ("M", ["82200 GS000 0 0"], (1982185, 0, 0)),
    ("M", ["82200 GS000 _ _"], (1982185, 0, 0)),
]


@cache
def inputs() -> dict:
    return {
        "weather": Weather.from_wth(INPUTS / "UFGA8201.WTH"),
        "soil": Soil.from_sol(INPUTS / "MZ.SOL", "IBMZ910014"),
        "cultivar": Cultivar.from_cul(INPUTS / "MZCER048.CUL", "IB0035"),
        "ecotype": Ecotype.from_eco(INPUTS / "MZCER048.ECO", "IB0001"),
        "species": Species.from_spe(INPUTS / "MZCER048.SPE"),
    }


def with_blanks(cell: str) -> str:
    return "" if cell == "_" else cell


@pytest.mark.parametrize(("option", "harvests", "expected"), CASES)
def test_the_harvest_level_is_read_as_dssat_reads_it(option, harvests, expected, tmp_path):
    rows = []
    for harvest in harvests:
        date, stage, product, by_product = map(with_blanks, harvest.split())
        rows.append(f" 1 {date:>5} {stage:>5}   -99   -99 {product:>5} {by_product:>5} -99\n")
    text = (INPUTS / "UFGA8201.MZX").read_text(encoding="latin-1")
    text = text.replace("*SIMULATION CONTROLS", HEADER + "".join(rows) + "\n*SIMULATION CONTROLS")
    (tmp_path / "UFGA8201.MZX").write_text(text, encoding="latin-1")
    experiment = Experiment.from_filex(tmp_path / "UFGA8201.MZX")
    treatment = experiment.treatment(2)
    treatment.mh = 1
    experiment.simulation_control(treatment.sm).management.harvs = option
    if expected is STOPPED:
        with pytest.raises(ValueError, match="harvest"):
            simulate(experiment, treatment=2, **inputs())
        return
    summary = simulate(experiment, treatment=2, **inputs()).summary
    assert (summary["HDAT"], round(summary["HWAH"]), round(summary["BWAH"])) == expected


# The start of the simulation and a fertilizer: the text, what replaces it (a blank
# number is zero for DSSAT and -99 is not) and, if DSSAT-CSM goes on, the N applied
OTHERS = [
    ("     1     1     S 82056", "     1     1     S   -99", STOPPED),
    ("     1     1     S 82056", "     1     1     S      ", STOPPED),
    (" 1 82097 FE001 AP001    10", " 1 82097 FE001 AP001   -99", STOPPED),
    (" 1 82097 FE001 AP001    10    27", " 1 82097 FE001 AP001    10   -99", STOPPED),
    (" 1 82097 FE001 AP001    10    27", " 1 82097 FE001 AP001    10      ", 89),
    (" 1 82097 FE001 AP001    10    27", " 1 82097 FE001 AP001          27", 116),
]


@pytest.mark.parametrize(("old", "new", "expected"), OTHERS)
def test_a_missing_number_stops_a_run_and_a_blank_one_is_zero(old, new, expected, tmp_path):
    text = (INPUTS / "UFGA8201.MZX").read_text(encoding="latin-1")
    assert old in text
    (tmp_path / "UFGA8201.MZX").write_text(text.replace(old, new), encoding="latin-1")
    experiment = Experiment.from_filex(tmp_path / "UFGA8201.MZX")
    if expected is STOPPED:
        with pytest.raises(ValueError, match="SDATE|fertilizer"):
            simulate(experiment, treatment=1, **inputs())
        return
    assert simulate(experiment, treatment=1, **inputs()).summary["NICM"] == expected


@pytest.mark.parametrize("years", ["0", " "])
def test_a_session_of_no_year(years, tmp_path):
    # DSSAT-CSM ends at once, without a line in Summary.OUT
    text = (INPUTS / "UFGA8201.MZX").read_text(encoding="latin-1")
    text = text.replace("     1     1     S 82056", f"     {years}     1     S 82056")
    (tmp_path / "UFGA8201.MZX").write_text(text, encoding="latin-1")
    experiment = Experiment.from_filex(tmp_path / "UFGA8201.MZX")
    with pytest.raises(ValueError, match="NYERS = 0"):
        Session("A").run(experiment, 1, **inputs())
