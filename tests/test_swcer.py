"""CERES-Sweetcorn (SWCER) against DSSAT-CSM v4.8.6.4: what ``SW_GROSUB`` does in its own way.

The four experiments that DSSAT distributes, drawn cultivars, and sessions and a rotation with
other crops are cases of ``test_session_controls.py`` (``sweet_corn_*``), which compares every
file that DSSAT leaves. The runs here change one input of UFCI0201 at a time. The numbers are
those of ``dscsm048 SWCER048 A UFCI0201.SWX`` with that input changed.
"""

import re
import shutil

import pytest
from conftest import INPUTS
from test_session_controls import CASES
from test_uncommon_options import inputs

from cropsimpy.core.session import Session
from cropsimpy.crops.genotype import Species
from cropsimpy.crops.swcer import population_as_read

CASE = CASES / "sweet_corn_of_2002"
SPECIES = INPUTS / "SWCER048.SPE"
WEIGHTS = ("AFPWD", "ADPWD", "TOFPW", "MFWAD", "NFWAD")


def arguments(treatment=3, **planting):
    """The inputs of a treatment of UFCI0201, with other planting details."""
    kw = inputs(CASE, treatment, "UFCI0201.SWX", "UFCI0201", "SWCER048")
    for name, value in planting.items():
        setattr(kw["experiment"].planting(1), name, value)
    return kw


def run(outputs=("Summary.OUT", "FreshWt.OUT"), **kw):
    (result,) = Session("A", outputs=list(outputs)).run(**kw)
    return result


def crop_of(result) -> list[int]:
    return [round(result.summary[code]) for code in ("CWAM", "HWAM", "H#AM")]


def weights_of(result) -> list[float]:
    """The weights of the last line of FreshWt.OUT, with its decimal."""
    return [round(result.fresh_weight[-1][code], 1) for code in WEIGHTS]


@pytest.mark.parametrize(
    "seeds, plants, read",
    [
        (5.5, 5.5, 5.5),
        (999.9, 999.9, 999.9),
        (1000.0, 1000.0, 0.0),
        (1234.5, 1234.5, 234.5),
        (5.5, 1100.0, 100.0),
        (5000.0, 9000.5, 0.5),
        (5.5, 9999.9, 999.9),
        (12000.0, 12000.0, 120.0),
        (12000.0, 8.0, 0.08),
        (99999.0, 99999.0, 999.99),
    ],
)
def test_the_population_loses_its_sixth_column(seeds, plants, read):
    """``SW_GROSUB`` reads F5.2 from the second of the six columns that OPTEMPY2K writes."""
    assert population_as_read(seeds, plants) == pytest.approx(read, rel=1e-6, abs=0)


# Seeds and plants per m2; CWAM, HWAM and H#AM of Summary.OUT; the last line of FreshWt.OUT
POPULATIONS = [
    (100.0, 100.0, [11171, 3663, 4692], [29.0, 5.3, 25810.5, 18715.4, 85810.6]),
    (5.5, 1100.0, [11171, 3663, 4692], [29.0, 5.3, 25810.5, 18715.4, 85810.6]),  # as 100
    # The seedlings use all the reserves of the seed
    (999.9, 999.9, [7951, 755, 10820], [0.8, 0.1, 6529.9, 4593.1, 26986.1]),
    (1234.5, 1234.5, [12022, 3381, 5910], [12.0, 2.2, 23969.9, 18854.2, 86356.7]),
    (12000.0, 12000.0, [11317, 3625, 4824], [24.2, 4.4, 25496.0, 18635.2, 85495.4]),
    (12000.0, 8.0, [218, 37, 48], [927.6, 168.0, 742.0, 0.0, 0.0]),
]


@pytest.mark.parametrize("seeds, plants, crop, weights", POPULATIONS)
def test_dense_crops_grow_the_population_that_is_read(seeds, plants, crop, weights):
    result = run(**arguments(ppop=seeds, ppoe=plants))
    assert crop_of(result) == crop
    assert weights_of(result) == weights


def test_a_population_that_does_not_fit_stops_as_in_dssat():
    with pytest.raises(ValueError, match="does not fit in the columns"):
        run(**arguments(ppop=5.5, ppoe=20000.0))


@pytest.mark.parametrize(
    "planting, day",
    [
        ({"pldp": 18.0}, 2002125),
        ({"pldp": 30.0}, 2002129),
        ({"ppop": 1000.0, "ppoe": 1000.0}, 2002121),
    ],
)
def test_a_crop_without_plants_divides_by_zero(planting, day):
    """``SW_GROSUB`` goes on without the test of ``MZ_GROSUB`` for a crop that did not emerge.

    ``IPAR = PAR/PLTPOP`` then stops DSSAT-CSM, whose executable traps the division by zero: a
    sweet corn that does not germinate or emerge ends the session, and a maize does not.
    """
    with pytest.raises(FloatingPointError, match=f"no plants on {day}"):
        run(**arguments(1, **planting))


def test_a_soil_too_dry_to_germinate_divides_by_zero(tmp_path):
    """DSSAT-CSM stops there too, without irrigation or rain: ``DSGT``, 21 days after the sowing."""
    text = (CASE / "UFCI0201.SWX").read_bytes().decode("latin-1").replace("\r\n", "\n")
    no_rain = (
        "*ENVIRONMENT MODIFICATIONS\n"
        "@E ODATE EDAY  ERAD  EMAX  EMIN  ERAIN ECO2  EDEW  EWIND ENVNAME\n"
        " 1 02001 A   0 A   0 A   0 A   0 R   0 A   0 A   0 A   0 \n\n"
    )
    treatment = " 1 1 1 0 0N                         1  1  0  1  1  0  1  0  0  0  "
    for old, new in (
        ("*HARVEST DETAILS", no_rain + "*HARVEST DETAILS"),
        (" 1 MA              R     A ", " 1 MA              R     N "),
        (treatment + "0", treatment + "1"),
    ):
        assert text.count(old) == 1
        text = text.replace(old, new)
    folder = tmp_path / "dry"
    shutil.copytree(CASE, folder, ignore=shutil.ignore_patterns("reports.zip"))
    (folder / "UFCI0201.SWX").write_text(text, encoding="latin-1", newline="\n")
    with pytest.raises(FloatingPointError, match="no plants on 2002137"):
        run(**inputs(folder, 1, "UFCI0201.SWX", "UFCI0201", "SWCER048"))


def test_pests_that_kill_every_plant_divide_by_zero(tmp_path):
    """DSSAT-CSM stops there too: 100% of the plants a day from 02169 to 02171 (``PWPD``)."""
    folder = tmp_path / "killed"
    without_reports = shutil.ignore_patterns("reports.zip")
    shutil.copytree(CASES / "sweet_corn_with_pests", folder, ignore=without_reports)
    rows = ["@TRNO   DATE  PWPD", "     1 02169 100.0", "     1 02171 100.0", ""]
    (folder / "UFCI0201.SWT").write_text("\n".join(rows), encoding="latin-1")
    with pytest.raises(FloatingPointError, match="no plants"):
        run(**inputs(folder, 1, "UFCI0201.SWX", "UFCI0201", "SWCER048"))


def test_without_the_nitrogen_balance():
    """``NITRO`` N: the treatments, which only differ in the fertilizer, are the same."""
    for treatment in (1, 3):
        kw = arguments(treatment)
        kw["experiment"].simulation_control(1).options.nitro = "N"
        result = run(**kw)
        assert crop_of(result) == [7682, 1328, 1724]
        assert weights_of(result) == [353.9, 64.1, 19462.3, 16338.6, 76478.5]


def test_the_deepest_sowing_that_emerges():
    result = run(**arguments(1, pldp=15.0))
    assert result.summary["EDAT"] == 2002124
    assert crop_of(result) == [377, 26, 21]
    assert weights_of(result) == [4.8, 0.8, 225.4, 0.0, 0.0]


@pytest.mark.parametrize(
    "depth, crop, weights",
    [
        (45.0, [361, 14, 10], [3.0, 0.5, 142.9, 0.0, 0.0]),
        (100.0, [357, 21, 9], [3.6, 0.7, 170.7, 0.0, 0.0]),
    ],
)
def test_the_roots_lack_air_over_a_shallow_water_table(depth, crop, weights):
    """The factor of the saturated layers (``SATFAC``), after two days of saturation."""
    kw = arguments(1)
    kw["experiment"].initial_condition(1).icwd = depth
    result = run(**kw)
    assert crop_of(result) == crop
    assert weights_of(result) == weights


def changed_species(tmp_path, change) -> Species:
    path = tmp_path / "SWCER048.SPE"
    text = change(SPECIES.read_text(encoding="latin-1"))
    path.write_text(text, encoding="latin-1", newline="\n")
    return Species.from_spe(path)


def fresh_section(section: str):
    """The species file with another section ``*FRESH WEIGHT``."""

    def change(text: str) -> str:
        start = text.index("*FRESH WEIGHT")
        return text[:start] + section + text[text.index("!*EVAPO", start) :]

    return change


@pytest.mark.parametrize(
    "section, switch",
    [
        ("*FRESH WEIGHT\n     N      Switch\n\n", "N"),
        ("*FRESH WEIGHT\n     y      Switch\n\n", "N"),  # a capital letter
        ("*FRESH WEIGHT\n          Y Switch\n\n", "N"),  # the eleventh column
        ("*Fresh weight of the ears\n! a comment\n@ another\n\n    NY   Switch\n\n", "Y"),
        ("*FRESH WEIGHT\n*YIELD\n     N\n\n", "Y"),  # the record is *YIELD
        ("", "N"),
    ],
)
def test_the_switch_of_the_fresh_weight(section, switch, tmp_path):
    species = changed_species(tmp_path, fresh_section(section))
    assert species.selectors["ISWFWT"] == [switch]
    kw = arguments()
    kw["species"] = species
    result = run(**kw)
    assert crop_of(result) == [7165, 1280, 1662]
    assert bool(result.fresh_weight) == (switch == "Y")


def test_the_critical_nitrogen_of_the_species_file_is_not_read(tmp_path):
    """``SW_GROSUB`` has 1.52 and 0.160, and maize reads CTCNP1 and CTCNP2 of its species."""

    def change(text: str) -> str:
        text, first = re.subn(r"(?m)^(  CTCNP1\s+)\S+", r"\g<1>none", text)
        text, second = re.subn(r"(?m)^(  CTCNP2\s+)\S+", r"\g<1>0.120", text)
        assert first == second == 1
        return text

    kw = arguments()
    kw["species"] = changed_species(tmp_path, change)
    assert not {"CTCNP1", "CTCNP2"} & kw["species"].coefficients.keys()
    result = run(**kw)
    assert crop_of(result) == [7165, 1280, 1662]
    assert weights_of(result) == [335.7, 60.8, 18461.3, 15429.5, 72909.7]


@pytest.mark.parametrize("option", ["phosp", "potas"])
def test_sweet_corn_has_no_phosphorus_nor_potassium(option):
    kw = arguments()
    setattr(kw["experiment"].simulation_control(1).options, option, "Y")
    with pytest.raises(ValueError, match="not enabled .*SWCER"):
        run(**kw)
