"""What the crop models keep, or read anew, from one run of a sequence to the next.

DSSAT-CSM keeps the variables of every crop model for the whole process and calls a model
only for its own crops, so that a crop starts with what the last crop of its model left,
whatever ran in between. Four short sequences at La Estanzuela show a case each:

``ixim_maize``
    IXIM, CERES-Maize and IXIM. ``MZ_CERES`` passes its ``KSTRES`` to ``MZ_OPGROW`` for both
    maize models, but only ``MZ_GROSUB`` returns it. The ``KSTD`` of ``PlantGro.OUT`` of the
    first IXIM is computed with zero (one over the days since the line before), that of the
    IXIM after a CERES-Maize with 1.0 (zero).

``rice_wheat``
    Rice and wheat for three years. The second rice does not germinate. ``RICE`` keeps the
    anthesis date and the mean temperature of the grain filling of the rice of two runs before,
    with a wheat of another model in between: ``ADAT`` is 1981099 in a run that starts on
    1982336, and ``HWUM`` 0.0218.

``sorghum_nwheat``
    Sorghum and NWheat with the CENTURY organic matter. ``WH_APSIM`` and ``WH_GROSUB`` copy
    the soil layers on every call, and ``SOILDYN`` changes the thickness, the bulk density and
    the water limits of a layer whose organic matter grows: the second wheat, after a year,
    grows with layers that are no longer those of the start of its run.

``barley_barley``
    Two barleys of CROPSIM (``CSCRP``), the second sown in February. ``CRP_SeasInit`` sets the
    potential area of the first leaf only (``LAPOTX``) and ``CRP_Growth`` that of the leaf after
    the youngest one. In summer more than a leaf appears in a day: a leaf is skipped, and its
    potential area is that of the barley before. Without it the crop stops at its third leaf.

The references are those of ``dscsm048 Q BATCH.v48`` (DSSAT-CSM v4.8.6.4; see
``tests/data/README.md``). Every value of ``Summary.OUT``, ``PlantGro.OUT`` and ``PlantN.OUT``
of every run is compared as DSSAT writes it.
"""

from decimal import ROUND_HALF_EVEN, ROUND_HALF_UP, Decimal, InvalidOperation
from functools import cache
from zipfile import Path as ZipPath
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS
from reference.validate_soybean import DAILY, difference, read_reference

from cropsimpy.core.session import simulate_sequence
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

SITE = DATA.parents[1] / "website" / "data"
CASES = DATA / "uyle_sequence_models"
REPORTS = ("Summary", "PlantGro", "PlantN")
# folder: experiment, years of weather, the model of each run
SEQUENCES = {
    "ixim_maize": ("UYTS6601", range(66, 71), ["MZIXM048", "MZCER048", "MZIXM048"]),
    "rice_wheat": ("UYTS8001", range(80, 87), ["RICER048", "CSCER048"] * 3),
    "sorghum_nwheat": ("UYTS6603", range(66, 71), ["SGCER048", "WHAPS048"] * 2),
    "barley_barley": ("UYTS6606", range(66, 71), ["CSCRP048"] * 3),
}


def genotypes(entry, model: str):
    """The cultivar of a run in the genotype files of its model."""
    model = model[:5]
    stem = {"CSCRP": f"{entry.cr}CRP048", "CSCER": f"{entry.cr}CER048"}.get(model, f"{model}048")
    cultivar = Cultivar.from_cul(INPUTS / f"{stem}.CUL", entry.ingeno)
    # The ecotype file of IXIM with its columns in place (see tests/data/README.md); rice has none
    ecotypes = INPUTS / "mzixm_corrected" if model == "MZIXM" else INPUTS
    ecotype = None
    if (ecotypes / f"{stem}.ECO").is_file():
        ecotype = Ecotype.from_eco(ecotypes / f"{stem}.ECO", cultivar.eco)
    return cultivar, ecotype, Species.from_spe(INPUTS / f"{stem}.SPE")


@cache
def sequence(folder: str):
    """The runs of a sequence and the tables that DSSAT-CSM wrote for each of them."""
    name, years, _ = SEQUENCES[folder]
    experiment = Experiment.from_filex(CASES / folder / f"{name}.SQX")
    weather = Weather.from_wth(*(SITE / f"UYLE{year}01.WTH" for year in years))
    weather.tav, weather.amp = 16.4, 12.5
    runs = simulate_sequence(
        experiment,
        weather=weather,
        soil=Soil.from_sol(SITE / "UY.SOL", "WI_PHUY047"),
        genotypes=genotypes,
        outputs={f"{report}.OUT" for report in REPORTS},
    )
    with ZipFile(CASES / folder / "reports.zip") as archive:
        reference = read_reference(CASES / folder, ZipPath(archive))
    return runs, reference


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
        return True  # Text, or asterisks: `difference` has classified it


@pytest.mark.parametrize("folder", SEQUENCES)
def test_every_run_is_the_one_of_dssat(folder):
    runs, reference = sequence(folder)
    models = SEQUENCES[folder][2]
    assert [run.summary["MODEL"] for run in runs] == models
    assert sorted(reference) == list(range(1, len(models) + 1))
    compared = 0
    for number, run in enumerate(runs, 1):
        tables = reference[number]
        assert set(tables) == set(REPORTS)
        for report in REPORTS:
            if report in DAILY:
                expected, actual = tables[report], getattr(run, DAILY[report])
                assert len(actual) == len(expected) > 5, (number, report)
            else:
                expected, actual = [tables[report]], [run.summary]
            for line, row in zip(expected, actual, strict=True):
                for code, text in line.items():
                    where = (number, report, line.get("YEAR"), line.get("DOY"), code, text)
                    value = row.get(code)
                    assert difference(text, value, code)[0] == "match", (*where, value)
                    assert as_written(text, value), (*where, value)
                    compared += 1
    assert compared > 3000


def column(run, code: str) -> list[float]:
    return [row[code] for row in run.daily]


def test_ixim_writes_the_potassium_stress_that_the_last_ceres_maize_left():
    (first, maize, third), reference = sequence("ixim_maize")
    assert [row["KSTD"] for row in reference[1]["PlantGro"][:3]] == ["1.000", "0.333", "0.143"]
    assert column(first, "KSTD")[:3] == pytest.approx([1.0, 1 / 3, 1 / 7])
    assert min(column(first, "KSTD")) > 0.0
    assert set(column(maize, "KSTD")) == {0.0}
    assert set(column(third, "KSTD")) == {0.0}


def test_a_rice_that_does_not_germinate_ends_with_what_the_rice_before_left():
    runs, reference = sequence("rice_wheat")
    first, wheat, failed = (run.summary for run in runs[:3])
    assert reference[3]["Summary"]["EDAT"] == "9999999"
    assert reference[3]["Summary"]["HWUM"] == "0.0218"
    assert (wheat["CR"], wheat["ADAT"]) == ("WH", 1982297)
    assert (failed["SDAT"], failed["PDAT"], failed["MDAT"]) == (1982336, 1982349, 1983025)
    assert failed["ADAT"] == first["ADAT"] == 1981099
    assert failed["HWUM"] == first["HWUM"]
    assert failed["CWAM"] == failed["HWAM"] == 0


def test_nwheat_grows_with_the_soil_layers_of_the_day():
    runs, reference = sequence("sorghum_nwheat")
    assert [reference[run]["Summary"]["CWAM"] for run in (2, 4)] == ["14617", "9279"]
    assert [round(runs[run - 1].summary["CWAM"]) for run in (2, 4)] == [14617, 9279]
    assert [round(runs[run - 1].summary["HWAM"]) for run in (2, 4)] == [5501, 1830]


def test_a_skipped_leaf_of_cscrp_has_the_potential_area_of_the_crop_before():
    runs, reference = sequence("barley_barley")
    assert [reference[run]["Summary"]["CWAM"] for run in (1, 2, 3)] == ["8143", "6765", "5780"]
    second = runs[1].summary
    assert (second["PDAT"], second["EDAT"], second["ADAT"]) == (1968046, 1968049, 1968205)
    assert round(second["CWAM"]) == 6765
    assert round(second["HWAM"]) == 1843
