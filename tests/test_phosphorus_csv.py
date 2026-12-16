"""DSSAT-CSM 4.8.6.4, all nine GHWA0401 maize treatments with FMOPT = C.

The archive contains the three unmodified CSV files that report phosphorus. The only input
change from the supplied experiment is the output format. Test the extra rows in both P files
separately because their CSV calls are outside the text output frequency check.
"""

import gzip
from zipfile import ZipFile

import pytest
from conftest import DATA
from reference.phosphorus import maize_genotype

from cropsimpy.core.fortran import NL
from cropsimpy.core.session import simulate_treatments
from cropsimpy.crops.plantp import OpPlantP, PPlant, RootSoilVol
from cropsimpy.io.csvout import write_csv
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.soil.soilpi import OpSoilPi, SoilPi
from cropsimpy.weather import Weather

REFERENCE = DATA / "ghwa0401_experiment"
FILES = ("plantp.csv", "soilpi.csv", "soilorg.csv")


@pytest.fixture(scope="module")
def phosphorus_results(tmp_path_factory):
    site = DATA / "ghwa0401_century"
    folder = tmp_path_factory.mktemp("phosphorus_csv")
    weather = []
    for year in ("03", "04"):
        path = folder / f"GHWA{year}01.WTH"
        path.write_bytes(gzip.decompress((site / (path.name + ".gz")).read_bytes()))
        weather.append(path)
    experiment = Experiment.from_filex(REFERENCE / "GHWA0401.MZX")
    experiment.simulation_control(1).outputs.fmopt = "C"
    results = simulate_treatments(
        experiment,
        weather=Weather.from_wth(*weather),
        soil=Soil.from_sol(site / "GH.SOL", experiment.field(1).id_soil),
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
            # CSV prints full single-precision values. Differences in root uptake carry
            # through to daily concentrations, so bound these by 0.25%, requiring exact zeros.
            target = float(left[index])
            assert abs(float(right[index]) - target) <= 0.0025 * abs(target), (
                name,
                line,
                codes[index],
                left[index],
                right[index],
            )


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
