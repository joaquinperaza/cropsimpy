"""Exercise real CERES-Rice and Sorghum experiments against DSSAT-CSM 4.8.6.4."""

import gzip
import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from reference.ceres_secondary import REPORTS as SECONDARY
from reference.ceres_secondary import check_reports

from cropsimpy.core.fortran import nint
from cropsimpy.core.outputs import default_outputs
from cropsimpy.core.session import Session, simulate_treatments
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.observed import read_observed_text
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

DATA = Path(__file__).parent / "data"
INPUTS = DATA / "inputs"
REF = DATA / "ceres_coupled"
EXPERIMENTS = {
    "CSKU8201": ("SG", 3, ["CSKU8201"]),
    "ITHY8001": ("SG", 3, ["ITHY8001"]),
    "ITSA1415": ("SG", 16, ["SMKO1401", "SMKO1501"]),
    "DTSP8502": ("RI", 6, ["DTSP8501"]),
    "IRMZ8601": ("RI", 10, ["IRMZ8601"]),
    "IRPI8001": ("RI", 9, ["IRPI8001"]),
    "IRPL8501": ("RI", 10, ["IRPI8501"]),
    "PULU0001": ("RI", 4, ["PULU0001"]),
    "UAFD0011": ("RI", 15, ["UAFD0001"]),
    "UAFD0012": ("RI", 15, ["UAFD0001"]),
}
SERIES = {"ITHY7501": ("SG", 3, 1975, 1997), "UAFD7465": ("RI", 52, 1974, 2003)}
REPORTS = {
    "PlantGro": "daily",
    "PlantN": "plant_n",
    "PlantP": "plant_p",
    "SoilWat": "soil_water",
    "SoilNi": "soil_n",
    "SoilPi": "soil_p",
    "SoilTemp": "soil_temperature",
    "ET": "et",
    "FloodW": "flood",
    "FloodN": "flood_n",
    "N2O": "n2o",
    "GHG": "ghg",
    "Weather": "weather",
    "SoilWater": "soil_water_layers",
    "Mulch": "mulch",
    "SOMLITC": "som_carbon",
    "SOMLITN": "som_nitrogen",
    "SOMLITP": "som_phosphorus",
    "SoilOrg": "soil_organic",
    "SoilDyn": "soil_dynamics",
    "MgmtOps": "management",
}


def _reference(name):
    return json.loads(gzip.decompress((REF / f"{name}.json.gz").read_bytes()))


def _soil(experiment, trt, crop):
    field = experiment.field(trt.fl)
    return Soil.from_sol(INPUTS / f"CERES-{crop}.SOL", field.id_soil)


def _genotypes(cv):
    model = f"{cv.cr}CER048"
    cultivar = Cultivar.from_cul(INPUTS / f"{model}.CUL", cv.ingeno)
    ecotype = Ecotype.from_eco(INPUTS / f"{model}.ECO", cultivar.eco) if cv.cr == "SG" else None
    return cultivar, ecotype, Species.from_spe(INPUTS / f"{model}.SPE")


def _inputs(experiment, trt, crop, weather):
    cultivar, ecotype, species = _genotypes(experiment.cultivar(trt.cu))
    return {
        "weather": weather,
        "soil": _soil(experiment, trt, crop),
        "cultivar": cultivar,
        "ecotype": ecotype,
        "species": species,
    }


def _compare(record, fields, where):
    # The reference writes integers with NINT and real fields with Fw.d.
    for key, text in fields:
        value = record[key]
        printed = (
            nint(value) if "." not in text else float(f"{value:.{len(text.partition('.')[2])}f}")
        )
        assert printed == float(text), (where, key, value, text)


@pytest.mark.parametrize("name", EXPERIMENTS)
@pytest.mark.parametrize("mode", ["C", "A"])
def test_coupled_experiment(name, mode, tmp_path):
    crop, count, stations = EXPERIMENTS[name]
    experiment = Experiment.from_filex(INPUTS / f"{name}.{crop}X")
    weather = Weather.from_wth(*(INPUTS / f"{station}.WTH" for station in stations))
    references = _reference(name)
    outputs = default_outputs() | SECONDARY | {f"{file}.OUT" for file in REPORTS}
    file_a = INPUTS / f"{name}.{crop}A"
    observed = read_observed_text(file_a) if file_a.is_file() else None
    assert len(references) == len(experiment.treatments) == count
    if mode == "C":
        results = (
            simulate(
                experiment,
                t.n,
                outputs=outputs,
                observed=observed,
                **_inputs(experiment, t, crop, weather),
            )
            for t in experiment.treatments
        )
    else:
        profiles = [_soil(experiment, t, crop) for t in experiment.treatments]
        results = simulate_treatments(
            experiment,
            weather=weather,
            soil={soil.id: soil for soil in profiles},
            genotypes=_genotypes,
            observed=observed,
            outputs=outputs,
            rnmode="A",
        )
    if mode == "A":
        check_reports(tmp_path, crop, name, mode, results)
    for trt, (result, ref) in enumerate(zip(results, references, strict=True), 1):
        if mode == "C":
            folder = tmp_path / str(trt)
            folder.mkdir()
            check_reports(folder, crop, name, mode, [result])
        assert result.trtnum == trt
        assert len(ref[mode]) == 83
        _compare(result.summary, ref[mode].items(), (trt, "Summary"))
        tables = ref["daily"] if mode == "C" else ref["daily"] | ref["batch"]
        assert {"PlantGro", "PlantN", "SoilWat", "SoilNi", "ET"} <= tables.keys()
        for report, (header, *rows) in tables.items():
            actual = getattr(result, REPORTS[report])
            assert len(actual) == len(rows), (trt, report)
            columns = header.split()
            for day, (record, line) in enumerate(zip(actual, rows, strict=True), 1):
                _compare(record, zip(columns, line.split(), strict=True), (trt, report, day))


@pytest.fixture(scope="session")
def seasonal_weather(tmp_path_factory):
    folder = tmp_path_factory.mktemp("ceres_weather")
    result = {}
    with ZipFile(REF / "seasons.zip") as archive:
        for name, (_, _, first, last) in SERIES.items():
            paths = []
            for year in range(first, last + 1):
                path = folder / f"{name[:4]}{year % 100:02d}01.WTH"
                path.write_bytes(archive.read(path.name))
                paths.append(path)
            result[name] = Weather.from_wth(*paths)
    return result


@pytest.mark.parametrize(
    "name,trt",
    [(name, n) for name, (_, count, _, _) in SERIES.items() for n in range(1, count + 1)],
)
def test_seasonal_treatment(name, trt, seasonal_weather):
    crop, _, first, last = SERIES[name]
    experiment = Experiment.from_filex(INPUTS / f"{name}.SNX")
    args = _inputs(experiment, experiment.treatment(trt), crop, seasonal_weather[name])
    # The OSU was printed by one N-mode batch in treatment order. Maintain
    # RUNNO even when pytest splits the batch among processes. Methane.Setup
    # starts with its initial buffer only on the first call of the session.
    session = Session("N", outputs=[])
    session.control.run = (trt - 1) * (last - first + 1)
    results = session.run(experiment, trt, **args)
    references = [row for row in _reference(name) if int(row["TRNO"]) == trt]
    assert len(references) == last - first + 1
    for result, ref in zip(results, references, strict=True):
        assert result.trtnum == trt
        assert len(ref) == 84
        _compare(result.summary, ((k, v) for k, v in ref.items() if k != "TRNO"), ref["SDAT"])


def test_sorghum_keeps_the_plants_that_pests_destroy_in_the_seasons_that_follow(
    seasonal_weather, tmp_path
):
    # `dscsm048 SGCER048 N BATCH.v48`: treatment 1 of ITHY7501.SNX for three seasons
    # (NYERS = 3) with DISES = Y, the daily reports and a FileT (ITHY7501.SNT) whose pests
    # destroy 5 % of the plants a day from day 200 to day 210, which IPPROG moves by a year
    # each season. SG_CERES reads the population when the run starts and not in its
    # seasons (the reading of its SEASINIT is commented out): of the 18 plants per m2, 10.2
    # reach the end of the first season, 5.8 that of the second and 3.3 that of the third.
    from conftest import differences

    from cropsimpy.io.out import read_out_text, read_summary_text

    folder = DATA / "sgcer_seasons_pests"
    experiment = Experiment.from_filex(folder / "ITHY7501.SNX")
    args = _inputs(experiment, experiment.treatment(1), "SG", seasonal_weather["ITHY7501"])
    files = {"PlantGro.OUT": "daily", "PlantN.OUT": "plant_n", "Pest.OUT": "pest"}
    results = Session("N", outputs=list(files)).run(experiment, 1, **args)
    references = read_summary_text(folder / "Summary.OUT")
    assert [ref["H#UM"] for ref in references] == ["2421.1", "4065.6", "7221.2"]
    assert len(results) == 3
    for result, ref in zip(results, references, strict=True):
        fields = list(ref)
        fields = fields[fields.index("SDAT") :]
        assert len(fields) == 83
        _compare(result.summary, ((key, ref[key]) for key in fields), ref["SDAT"])
    compared = 0
    for file, attribute in files.items():
        path = tmp_path / file
        path.write_bytes(gzip.decompress((folder / f"{file}.gz").read_bytes()))
        reports = read_out_text(path)
        assert [run for run, *_ in reports] == [1, 2, 3], file
        for run, _, codes, expected in reports:
            rows = getattr(results[run - 1], attribute)
            assert len(rows) == len(expected), (file, run)
            found = differences(expected, rows, codes)
            assert not found, f"{file}, season {run}: {len(found)} differences: {found[:5]}"
            compared += len(expected) * len(codes)
    assert compared > 30000
