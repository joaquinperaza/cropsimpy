"""DSSAT-CSM 4.8.6.4, all nine GHWA0401 maize treatments with FMOPT = C.

The archive contains the three unmodified CSV files that report phosphorus. The only input
change from the supplied experiment is the output format. Test the extra rows in both P files
separately because their CSV calls are outside the text output frequency check.
"""

import gzip
from datetime import date
from zipfile import ZipFile

import pytest
from conftest import DATA
from reference.phosphorus import maize_genotype

from cropsimpy.core.fortran import NL
from cropsimpy.core.outputs import dssat_outputs
from cropsimpy.core.session import Session, simulate_treatments
from cropsimpy.crops.plantp import OpPlantP, PPlant, RootSoilVol
from cropsimpy.io.csvout import write_csv
from cropsimpy.management import Experiment
from cropsimpy.management.experiment import AutomaticPlanting
from cropsimpy.soil import Soil
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.soil.soilpi import OpSoilPi, SoilPi
from cropsimpy.weather import Weather

REFERENCE = DATA / "ghwa0401_experiment"
FILES = ("plantp.csv", "soilpi.csv", "soilorg.csv")


def _inputs(folder):
    site = DATA / "ghwa0401_century"
    weather = []
    for year in ("03", "04"):
        path = folder / f"GHWA{year}01.WTH"
        path.write_bytes(gzip.decompress((site / (path.name + ".gz")).read_bytes()))
        weather.append(path)
    experiment = Experiment.from_filex(REFERENCE / "GHWA0401.MZX")
    experiment.simulation_control(1).outputs.fmopt = "C"
    soil = Soil.from_sol(site / "GH.SOL", experiment.field(1).id_soil)
    return experiment, Weather.from_wth(*weather), soil


@pytest.fixture(scope="module")
def phosphorus_results(tmp_path_factory):
    experiment, weather, soil = _inputs(tmp_path_factory.mktemp("phosphorus_csv"))
    results = simulate_treatments(
        experiment,
        weather=weather,
        soil=soil,
        genotypes=maize_genotype,
        outputs=set(FILES),
    )
    assert len(results) == 9
    return results


@pytest.mark.parametrize("name", FILES)
def test_phosphorus_csv_every_field_matches_fortran(phosphorus_results, name):
    with ZipFile(REFERENCE / "phosphorus_csv.zip") as reference:
        expected = reference.read(name).decode("ascii").splitlines()
    actual = write_csv(phosphorus_results, name).splitlines()
    assert actual[0] == expected[0]
    assert len(actual) == len(expected)
    codes = expected[0].split(",")
    first_real = 9 if name == "plantp.csv" else 8
    for line, (want, got) in enumerate(zip(expected[1:], actual[1:], strict=True), start=2):
        left, right = want.split(","), got.split(",")
        assert len(left) == len(right) == len(codes)
        assert left[:first_real] == right[:first_real], (line, name)
        for index in range(first_real, len(codes)):
            if left[index] == right[index]:
                continue
            assert float(left[index]) == float(right[index]), (
                name,
                line,
                codes[index],
                left[index],
                right[index],
            )


def test_a_crop_never_sown_has_no_plantp_csv(tmp_path):
    # DSSAT-CSM 4.8.6.4, HGLV0203 (this experiment with other controls): the conditions of the
    # automatic planting were never met. PlantPBal.OUT has its report of zeros and there is no
    # plantp.csv: ListtofilePlantP returns when no run gave it a line.
    experiment, weather, soil = _inputs(tmp_path)
    controls = experiment.simulation_control(1)
    cultivar, ecotype, species = maize_genotype(experiment.cultivar(1))

    day = date(2004, 1, 1)
    controls.planting = AutomaticPlanting(day, day, 100.0, 100.0, 30.0, 40.0, 10.0)

    def files(plant):
        controls.management.plant = plant
        session = Session("A", set(FILES) | {"PlantPBal.OUT"})
        (result,) = session.run(
            experiment,
            1,
            weather=weather,
            soil=soil,
            cultivar=cultivar,
            ecotype=ecotype,
            species=species,
        )
        return result, session.land.planted, dssat_outputs(session.land)

    result, planted, written = files("A")
    assert not planted
    assert write_csv([result], "plantp.csv") is None
    assert "plantp.csv" not in written
    assert {"PlantPBal.OUT", "soilpi.csv"} <= written
    result, planted, written = files("R")
    assert planted
    assert write_csv([result], "plantp.csv") is not None
    assert "plantp.csv" in written


def test_soilpi_csv_has_today_p_but_last_printed_date():
    soil = SoilProp()
    soil.nlayr = 1
    pi = SoilPi(soil, "Y", RootSoilVol())
    op = OpSoilPi(True, csv=True)
    uptake = [0.0] * (NL + 1)
    op.seasinit(pi, 2003365, 0, 0.0, uptake, True)
    pi.spitotprof = 123.0
    op.output(pi, 2004001, 1, 0.0, uptake, False)
    op.output(pi, 2004002, 2, 0.0, uptake, True)
    assert [r["DAS"] for r in op.records] == [0, 2]
    assert [(r["YEAR"], r["DOY"], r["DAS"]) for r in op.csv_lines] == [
        (2003, 365, 0),
        (2003, 365, 1),
        (2004, 2, 2),
    ]
    assert op.csv_lines[1]["PIAD"] == 123.0
    op.seasend(pi, 2004003, 3, 0.0, 0, uptake, True)
    assert len(op.csv_lines) == 3
    assert op.records[-1]["DAS"] == 3


def test_plantp_csv_stress_is_reset_only_on_text_print_days():
    pp = PPlant()
    op = OpPlantP(csv=True)
    op.seasinit(pp)
    pp.pstres1 = 0.75
    for day in range(4):
        op.output(pp, 2004001 + day, day, 3, 2004001, -99)
    assert [r["PST1A"] for r in op.records] == [0.25, 0.25]
    assert [r["PST1A"] for r in op.csv_lines] == [0.0, 0.25, 0.5, 0.0]
    assert [r["DAP"] for r in op.csv_lines] == [0, 0, 0, 3]
