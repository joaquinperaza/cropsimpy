"""CERES-Rice growth in DSSAT-CSM 4.8.6.4, including alternative establishment methods."""

from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, differences

from cropsimpy.core.session import simulate_seasons
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.io.out import read_out_text, read_summary_text
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

REF = DATA / "ricer_growth" / "runs.zip"


@pytest.mark.parametrize(
    "variant, durations",
    [
        ("seed", [106]),
        ("pregerminated", [103]),
        ("nursery", [108]),
        ("salaam", [95]),
        ("short", [99]),
        ("basmati", [91]),
        ("unpuddled", [101]),
        ("automatic", [1]),  # The window closes without planting. DSSAT writes one day.
        ("forced", [94]),
        ("seasonal", [107, 105, 107]),
    ],
)
def test_growth_and_grain_filling(variant, durations, tmp_path):
    """Compare each day of growth and N uptake, plus the dates and harvest of every season."""
    seasons = variant == "seasonal"
    stem, treatment = ("UAFD0011", 9) if seasons else ("DTSP8502", 4)
    names = [f"{stem}.RIX", "Summary.OUT", "PlantGro.OUT", "PlantN.OUT"]
    if variant == "salaam":
        names.append("RICER048.SPE")
    with ZipFile(REF) as runs:
        for name in names:
            (tmp_path / name).write_bytes(runs.read(f"{variant}/{name}"))
    experiment = Experiment.from_filex(tmp_path / f"{stem}.RIX")
    trt = experiment.treatment(treatment)
    cultivar = Cultivar.from_cul(INPUTS / "RICER048.CUL", experiment.cultivar(trt.cu).ingeno)
    species = Species.from_spe((tmp_path if variant == "salaam" else INPUTS) / "RICER048.SPE")
    soil = Soil.from_sol(INPUTS / "CERES-RI.SOL", experiment.field(trt.fl).id_soil)
    stations = ["UAFD0001", "UAFD0101", "UAFD0201"] if seasons else ["DTSP8501"]
    weather = Weather.from_wth(*(INPUTS / f"{name}.WTH" for name in stations))
    args = {
        "experiment": experiment,
        "treatment": treatment,
        "weather": weather,
        "soil": soil,
        "cultivar": cultivar,
        "species": species,
    }
    results = simulate_seasons(**args, rnmode="C") if seasons else [simulate(**args)]
    assert [len(result.daily) for result in results] == durations

    for output, attr in (("PlantGro.OUT", "daily"), ("PlantN.OUT", "plant_n")):
        tables = read_out_text(tmp_path / output)
        for result, (_, _, columns, expected) in zip(results, tables, strict=True):
            actual = getattr(result, attr)
            assert len(expected) == len(actual)
            assert list(actual[0]) == columns
            assert not differences(expected, actual, columns)

    summaries = read_summary_text(tmp_path / "Summary.OUT")
    for result, summary in zip(results, summaries, strict=True):
        for code in ("PDAT", "EDAT", "ADAT", "MDAT", "HDAT", "CRST"):
            assert result.summary[code] == int(summary[code]), code
        codes = [
            "HWAM",
            "HWAH",
            "CWAM",
            "PWAM",
            "BWAH",
            "HWUM",
            "H#AM",
            "H#UM",
            "HIAM",
            "LAIX",
            "CNAM",
            "NUCM",
            "GNAM",
        ]
        assert not differences([summary], [result.summary], codes)
