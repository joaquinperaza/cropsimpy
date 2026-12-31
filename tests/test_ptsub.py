"""SUBSTOR-Potato (PTSUB) against DSSAT-CSM v4.8.6.4: what the model does in its own way.

The ten experiments that DSSAT distributes, drawn cultivars, limits of the inputs, and sessions,
rotations and a farm with other crops are cases of ``test_session_controls.py`` (``potato_*``),
which compares every file that DSSAT leaves. The runs here change one input of the first treatment
of ``potato_of_unusual_plantings`` at a time (DIJY9001, 1991). The numbers are those of
``dscsm048 PTSUB048 A`` with that input changed.
"""

import re

import pytest
from conftest import INPUTS
from test_session_controls import CASES
from test_uncommon_options import inputs

from cropsimpy.core.fortran import f_fmt, single
from cropsimpy.core.session import Session
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.ptsub.init import cultivar_as_read, population_as_read

CASE = CASES / "potato_of_unusual_plantings"
SPECIES = INPUTS / "PTSUB048.SPE"
AS_IT_IS = (1991149, 14139, 12874)


def arguments(**planting):
    """The inputs of the treatment, with other planting details."""
    kw = inputs(CASE, 1, "DIJL9001.PTX", "DIJL9001", "PTSUB048")
    for name, value in planting.items():
        assert hasattr(kw["experiment"].planting(1), name)
        setattr(kw["experiment"].planting(1), name, value)
    return kw


def run(outputs=("Summary.OUT",), **kw):
    (result,) = Session("A", outputs=list(outputs)).run(**kw)
    return result


def crop_of(result) -> tuple[int, int, int]:
    """The emergence, the dry matter of the crop and that of its tubers in Summary.OUT."""
    return tuple(round(result.summary[code]) for code in ("EDAT", "CWAM", "HWAM"))


@pytest.mark.parametrize(
    "seeds, plants, read",
    [
        (4.0, 4.0, 4.0),
        (4.0, 4.26, 4.3),
        (999.9, 999.9, 999.9),
        (1000.0, 1000.0, 0.0),
        (4.0, 1234.0, 234.0),
        (5000.0, 9000.5, 0.5),
        (4.0, 9999.9, 999.9),
        (12000.0, 12000.0, 1200.0),
        (12000.0, 8.0, 0.8),
    ],
)
def test_the_population_loses_its_first_column(seeds, plants, read):
    """``PT_IPGRO`` reads F5.1 from the second of the six columns that ``OPTEMPY2K`` writes."""
    assert population_as_read(seeds, plants) == single(read)


# What changes in the planting details; EDAT, CWAM and HWAM of Summary.OUT
PLANTINGS = [
    ({}, AS_IT_IS),
    # The population is that at emergence, as the temporary file has it
    ({"ppop": 100.0, "ppoe": 100.0}, (1991149, 14265, 12417)),
    ({"ppop": 999.9, "ppoe": 999.9}, (1991149, 17485, 14674)),
    ({"ppop": 1234.5, "ppoe": 1234.5}, (1991149, 14689, 12701)),
    ({"ppop": 4.0, "ppoe": 1234.0}, (1991149, 14686, 12699)),
    ({"ppop": 5000.0, "ppoe": 9000.5}, (1991149, 3783, 3646)),
    ({"ppop": 12000.0, "ppoe": 12000.0}, (1991149, 18500, 15398)),
    ({"ppop": 12000.0, "ppoe": 8.0}, (1991149, 7870, 7564)),
    ({"ppop": 0.04, "ppoe": 4.0}, AS_IT_IS),
    ({"ppoe": None}, AS_IT_IS),
    # The reserves of the seed piece
    ({"plwt": 0.4}, (1991149, 2707, 2609)),
    ({"plwt": 1.0}, (1991149, 3132, 3018)),
    ({"plwt": 9999.0}, AS_IT_IS),
    # The sprout and the depth decide the emergence that the file does not give
    ({"edate": None}, (1991151, 13946, 12796)),
    ({"edate": None, "sprl": 0.04}, (1991128, 3357, 3259)),  # read as 0.0
    ({"edate": None, "sprl": 0.05}, (1991155, 14478, 13140)),  # and this one as 0.1
    ({"edate": None, "sprl": 1.0}, (1991148, 13805, 12709)),
    ({"edate": None, "sprl": 50.0}, (1991118, 6504, 6279)),
    ({"edate": None, "sprl": 999.0}, (1991118, 6510, 6284)),
    ({"sprl": 999.9}, (1991149, 14137, 12876)),
    ({"edate": None, "pldp": 1.0}, (1991114, 5854, 5642)),
    ({"edate": None, "pldp": 50.0}, (9999999, 0, 0)),
    ({"edate": None, "pldp": 100.0}, (9999999, 0, 0)),
    # Only the planting on beds (B) changes the crop
    ({"plme": "B"}, (1991149, 15420, 14361)),
    ({"plme": "T"}, AS_IT_IS),
    ({"plme": "H"}, AS_IT_IS),
]


@pytest.mark.parametrize("planting, crop", PLANTINGS)
def test_the_planting_details_of_potato(planting, crop):
    result = run(**arguments(**planting))
    assert crop_of(result) == crop


@pytest.mark.parametrize(
    "planting, message",
    [
        ({"sprl": 0.0}, "length of the sprout"),
        ({"sprl": None}, "length of the sprout"),
        # Error 5010 in line 46 of DSSAT48.INP, PHENPT: the five columns have asterisks
        ({"sprl": 1000.0}, "1000 does not fit in the five columns"),
        # A floating-point exception in PT_GROSUB: the sprout has 48 days until the EDATE of the file
        ({"sprl": 0.04}, "used up the seed piece before the crop emerged"),
        ({"plwt": 0.0}, "seed"),
        ({"plwt": None}, "seed"),
        ({"plwt": 10000.0}, "at most 9999 kg/ha"),
        ({"pldp": 0.0}, "depth"),
        ({"pldp": 101.0}, "depth"),
        ({"ppoe": 20000.0}, "does not fit in the columns"),
        ({"ppoe": 0.04}, "division by zero"),
        ({"ppop": 1000.0, "ppoe": 1000.0}, "division by zero"),
    ],
)
def test_the_plantings_on_which_dssat_stops(planting, message):
    with pytest.raises(ValueError, match=message):
        run(**arguments(**planting))


@pytest.mark.parametrize("option", ["phosp", "potas"])
def test_potato_has_no_phosphorus_nor_potassium(option):
    kw = arguments()
    setattr(kw["experiment"].simulation_control(1).options, option, "Y")
    with pytest.raises(ValueError, match="not enabled .*PTSUB"):
        run(**kw)


@pytest.mark.parametrize("option, name", [("plant", "planting"), ("harvs", "harvest")])
def test_potato_is_not_planted_nor_harvested_automatically(option, name):
    """``IPSIM`` stops on ``PLANT`` and ``HARVS`` A for potato."""
    kw = arguments()
    management = kw["experiment"].simulation_control(1).management
    assert hasattr(management, option)
    setattr(management, option, "A")
    with pytest.raises(ValueError, match=f"automatic {name} is not available for potato"):
        run(**kw)


@pytest.mark.parametrize(
    "tubers, haulm, summary",
    [
        (50.0, 0.0, (12874, 6437, 0)),
        (100.0, 33.0, (12874, 12874, 10434)),
        (0.0, 100.0, (12874, 0, 31619)),
    ],
)
def test_the_haulm_of_the_summary_is_not_in_its_units(tubers, haulm, summary):
    """``PT_OPHARV`` sends BWAH in g/m2 times 100, and ``OPSUM`` multiplies it by 10 again.

    The haulm harvested is more than the dry matter of the crop: a bug of DSSAT-CSM.
    """
    kw = arguments()
    harvest = kw["experiment"].harvest(1).events[0]
    harvest.hpc, harvest.hbpc = tubers, haulm
    result = run(**kw)
    assert tuple(round(result.summary[x]) for x in ("HWAM", "HWAH", "BWAH")) == summary


def test_the_cultivar_loses_decimals():
    """``OPTEMPY2K`` writes G2 without decimals and the other coefficients with one."""
    clone = Cultivar.from_cul(INPUTS / "PTSUB048.CUL", "CI0002")  # 901.4 25.90 0.962 0.710 18.53
    read = {"G2": 901.0, "G3": 25.9, "PD": 1.0, "P2": 0.7, "TC": 18.5}
    assert cultivar_as_read(clone) == {code: single(value) for code, value in read.items()}
    kw = arguments()
    kw["cultivar"] = clone
    kw["ecotype"] = Ecotype.from_eco(INPUTS / "PTSUB048.ECO", clone.eco)
    assert crop_of(run(**kw)) == (1991149, 13363, 10664)


@pytest.mark.parametrize(
    "code, fits, too_wide, routine",
    [
        ("G2", 99999.0, 999999.0, "PT_IPGRO"),
        ("G3", 9999.9, 99999.0, "PT_IPGRO"),
        ("PD", 9999.9, 10000.0, "PT_IPGRO"),
        ("P2", 9999.9, 10000.0, "PT_IPPHEN"),
        ("TC", 9999.9, 10000.0, "PT_IPPHEN"),
        ("TC", -99.96, -1000.0, "PT_IPPHEN"),
        ("TC", -999.9, -1000.0, "PT_IPPHEN"),
    ],
)
def test_a_coefficient_that_does_not_fit_in_its_columns_stops(code, fits, too_wide, routine):
    """``OPTEMPY2K`` writes G2 with F6.0, whose point takes a column, and the others with F6.1.

    DSSAT-CSM stops with error 5010 in line 96 of DSSAT48.INP: GROSUB is its key for G2, G3 and
    PD, and PHENPT for P2 and TC. It runs with the values that fit.
    """
    assert (f_fmt(99999.0, 6, 0), f_fmt(100000.0, 6, 0)) == ("99999.", "******")
    clone = Cultivar.from_cul(INPUTS / "PTSUB048.CUL", "CI0002")
    clone.coefficients[code] = fits
    assert cultivar_as_read(clone)[code] == single(float(f"{single(fits):.{int(code != 'G2')}f}"))
    clone.coefficients[code] = too_wide
    with pytest.raises(ValueError, match=f"the {code} of the cultivar.*{routine}"):
        cultivar_as_read(clone)


def species(tmp_path, *changes) -> Species:
    """The species file with other lines in the place of those of some codes."""
    text = SPECIES.read_text(encoding="latin-1")
    for code, lines in changes:
        text, found = re.subn(rf"(?m)^PT OPT   {code}.*$", lines, text)
        assert found == 1, code
    path = tmp_path / "PTSUB048.SPE"
    path.write_text(text, encoding="latin-1", newline="\n")
    return Species.from_spe(path)


def test_the_first_root_ratio_and_the_last_line_of_the_other_codes_count(tmp_path):
    """``PT_IPROOT`` ends its reading at RLWR; ``PT_IPSPE`` and ``PT_IPGRO`` read the whole file."""
    found = species(
        tmp_path,
        ("RLWR", "PT OPT   RLWR   0.80\nPT OPT   RLWR   5.00"),
        ("RWEP", "PT OPT   RWEP   3.00\nPT OPT   RWEP   1.20"),
        ("CO2Y", "PT OPT   CO2Y      0   71  100  119  140  141  143  144  147  150"),
    ).coefficients
    assert found["RLWR"] == [0.8]
    assert found["RWEP"] == [1.2]
    assert found["CO2Y"] == [0.0, 0.71, 1.0, 1.19, 1.4, 1.41, 1.43, 1.44, 1.47, 1.5]  # F5.2


@pytest.mark.parametrize("code", ["CO2X", "CO2Y", "SENST", "SENSF", "RWEP", "PORM", "RWMX", "RLWR"])
def test_a_species_file_without_a_code_is_refused(code, tmp_path):
    """DSSAT-CSM goes on with whatever its memory has there."""
    with pytest.raises(ValueError, match=f"missing potato species coefficients: {code}"):
        species(tmp_path, (code, "! no such line"))
