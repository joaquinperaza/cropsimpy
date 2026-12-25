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


# The operations of a run that starts on the date of its initial conditions (START = I), 82040:
# IPEXP checks them against the start of the simulation controls (SDATE), 82056. The factor and
# the section of an operation of 82050, which stops DSSAT-CSM. On 82060 it does not: the season
# ends on its first day, for want of the weather file UFGA**01.WTH
BETWEEN = {
    "MI": """*IRRIGATION AND WATER MANAGEMENT
@I  EFIR  IDEP  ITHR  IEPT  IOFF  IAME  IAMT IRNAME
 9     1   -99   -99   -99   -99   -99   -99 -99
@I IDATE  IROP IRVAL
 9 82050 IR001    13
""",
    "MF": """*FERTILIZERS (INORGANIC)
@F FDATE  FMCD  FACD  FDEP  FAMN  FAMP  FAMK  FAMC  FAMO  FOCD FERNAME
 9 82050 FE001 AP001    10    27     0     0     0     0   -99 -99
""",
    "MR": """*RESIDUES AND ORGANIC FERTILIZER
@R RDATE  RCOD  RAMT  RESN  RESP  RESK  RINP  RDEP  RMET RENAME
 9 82050 RE001  2000   1.2     0     0    50    15 AP003 -99
""",
    "MC": """*CHEMICAL APPLICATIONS
@C CDATE CHCOD CHAMT  CHME CHDEP   CHT..CHNAME
 9 82050 CH001   1.0     1     1   -99  -99
""",
    "MT": """*TILLAGE AND ROTATIONS
@T TDATE TIMPL  TDEP TNAME
 9 82050 TI009    20 -99
""",
}
FACTORS = ["CU", "FL", "SA", "IC", "MP", "MI", "MF", "MR", "MC", "MT", "ME", "MH", "SM"]


def started_early(factor: str, day: str) -> str:
    """``UFGA8201.MZX`` with ``START = I`` and an operation of its treatment 1 on a date."""
    text = (INPUTS / "UFGA8201.MZX").read_text(encoding="latin-1")
    treatment = next(line for line in text.splitlines() if line.startswith(" 1 1 0 0 "))
    at = 36 + 3 * FACTORS.index(factor)
    chemicals = "Y" if factor == "MC" else "N"
    changes = [
        ("1     S 82056", "1     I 82056"),
        (" 1    MZ 82056", " 1    MZ 82040"),
        (treatment, treatment[:at] + "9" + treatment[at + 1 :]),
        ("     N     N     Y     M\n", f"     N     {chemicals}     Y     M\n"),
        ("     R     R     R     N     M\n", "     R     R     R     R     M\n"),
    ]
    for old, new in changes:
        assert old in text, old
        text = text.replace(old, new)
    section = BETWEEN[factor].replace("82050", day)
    title, _, rows = section.partition("\n")
    if title in text:  # DSSAT reads the first section with the title: a level more, after its last
        before, _, after = text.partition(title)
        levels, _, others = after.partition("\n\n")
        return f"{before}{title}{levels}\n{rows}\n{others}"
    return text.replace("*SIMULATION CONTROLS", section + "\n*SIMULATION CONTROLS", 1)


@pytest.mark.parametrize("factor", BETWEEN)
def test_an_operation_before_sdate_stops_a_run_that_starts_earlier(factor, tmp_path):
    path = tmp_path / "UFGA8201.MZX"
    path.write_text(started_early(factor, "82050"), encoding="latin-1")
    with pytest.raises(ValueError, match="before the (start of (the )?)?simulation"):
        simulate(Experiment.from_filex(path), treatment=1, **inputs())
    path.write_text(started_early(factor, "82060"), encoding="latin-1")
    summary = simulate(Experiment.from_filex(path), treatment=1, **inputs()).summary
    assert (summary["SDAT"], summary["HDAT"], summary["HWAH"]) == (1982040, 1982040, 0)


def irrigation_levels(order: str) -> str:
    """``UFGA8201.MZX`` with its three levels of irrigation in another order."""
    text = (INPUTS / "UFGA8201.MZX").read_text(encoding="latin-1")
    title = "*IRRIGATION AND WATER MANAGEMENT\n"
    before, _, after = text.partition(title)
    section, _, others = after.partition("\n\n")
    levels = ["@I  EFIR" + level.rstrip("\n") for level in section.split("@I  EFIR")[1:]]
    return before + title + "\n".join(levels[int(n) - 1] for n in order) + "\n\n" + others


@pytest.mark.parametrize(
    ("order", "treatment", "expected"),
    [("213", 3, STOPPED), ("213", 1, 1), ("213", 5, 13), ("321", 5, STOPPED), ("132", 3, 16)],
)
def test_the_irrigation_levels_come_in_ascending_order(order, treatment, expected, tmp_path):
    # IPIRR takes the lines of a lower level, if they follow, for irrigations of its own, and
    # DSSAT-CSM stops with "Error in irrigation code". The count of irrigations if it does not
    path = tmp_path / "UFGA8201.MZX"
    path.write_text(irrigation_levels(order), encoding="latin-1")
    experiment = Experiment.from_filex(path)
    if expected is STOPPED:
        with pytest.raises(ValueError, match="irrigation level"):
            simulate(experiment, treatment=treatment, **inputs())
        return
    assert simulate(experiment, treatment=treatment, **inputs()).summary["IR#M"] == expected


@pytest.mark.parametrize("years", ["0", " "])
def test_a_session_of_no_year(years, tmp_path):
    # DSSAT-CSM ends at once, without a line in Summary.OUT
    text = (INPUTS / "UFGA8201.MZX").read_text(encoding="latin-1")
    text = text.replace("     1     1     S 82056", f"     {years}     1     S 82056")
    (tmp_path / "UFGA8201.MZX").write_text(text, encoding="latin-1")
    experiment = Experiment.from_filex(tmp_path / "UFGA8201.MZX")
    with pytest.raises(ValueError, match="NYERS = 0"):
        Session("A").run(experiment, 1, **inputs())
