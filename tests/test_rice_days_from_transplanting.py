"""Rice harvested before 65 days from transplanting, and the run that follows it.

``FLOOD_CHEM`` takes the bulk density of the two top layers of a puddled soil from the days
after transplanting that the rice model counts (``FLOODN % NDAT``): the soil settles in 65
days. ``LAND`` keeps that record from run to run, and the rice model writes its days in it
from its planting day on. Until then ``FLOOD_CHEM`` reads those of the rice crop before: when
that crop stood 65 days or more, the density is that of the soil; when it was harvested
earlier, the soil of the next run starts as if it were still settling.

No rice experiment of DSSAT is harvested that early. The case is ``IRPL8501`` with a harvest
60 days after planting in every treatment (``HARVS`` = D), run with
``dscsm048 RICER048 A IRPL8501.RIX`` (DSSAT-CSM v4.8.6.4, ``tests/data/README.md``): the
density of the first layer (``FLBD`` of ``FloodN.OUT``) is 0.75 and 0.95 g/cm3 in the days
before the planting of the first run, and 0.73 and 0.93 in those of every run after it.
"""

from functools import cache
from zipfile import ZipFile

from conftest import DATA, INPUTS, as_written
from reference.validate_soybean import difference

from cropsimpy.core.session import Session
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.io.out import read_summary_text
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

FOLDER = DATA / "rice_days_from_transplanting"
TREATMENTS = (1, 2, 3)


def run(session: Session, treatment: int):
    experiment = Experiment.from_filex(FOLDER / "IRPL8501.RIX")
    level = experiment.treatment(treatment)
    (result,) = session.run(
        experiment=experiment,
        treatment=treatment,
        weather=Weather.from_wth(INPUTS / "IRPI8501.WTH"),
        soil=Soil.from_sol(INPUTS / "CERES-RI.SOL", experiment.field(level.fl).id_soil),
        cultivar=Cultivar.from_cul(INPUTS / "RICER048.CUL", experiment.cultivar(level.cu).ingeno),
        ecotype=None,
        species=Species.from_spe(INPUTS / "RICER048.SPE"),
    )
    return result


@cache
def runs():
    """The first treatments in one process, as DSSAT-CSM ran them."""
    session = Session("A", outputs=["Summary.OUT", "FloodN.OUT"])
    return [run(session, treatment) for treatment in TREATMENTS]


@cache
def flood_n() -> list[list[dict[str, str]]]:
    """The lines of ``FloodN.OUT`` of each run of DSSAT-CSM, as it wrote them."""
    with ZipFile(FOLDER / "reports.zip") as archive:
        text = archive.read("FloodN.OUT").decode("latin-1")
    tables: list[list[dict[str, str]]] = []
    codes: list[str] = []
    for line in text.splitlines():
        if line.startswith("*RUN"):
            tables.append([])
        elif line.startswith("@"):
            codes = line[1:].split()
        elif tables and line[:5].strip().isdigit():
            tables[-1].append(dict(zip(codes, line.split(), strict=True)))
    return tables


def test_every_value_of_the_flood_water_is_the_one_of_dssat():
    compared = 0
    for number, result in zip(TREATMENTS, runs(), strict=True):
        expected = flood_n()[number - 1]
        assert len(result.flood_n) == len(expected) == 64, number
        for line, row in zip(expected, result.flood_n, strict=True):
            for code, text in line.items():
                where = (number, line["YEAR"], line["DOY"], code, text, row.get(code))
                assert difference(text, row.get(code), code)[0] == "match", where
                assert as_written(text, row.get(code)), where
                compared += 1
    assert compared == 3 * 64 * 19


def test_the_soil_of_the_next_run_settles_from_the_days_of_the_crop_before():
    first, second, third = ([line["FLBD"] for line in table[:5]] for table in flood_n()[:3])
    assert first == ["0.75", "0.75", "0.95", "0.95", "0.57"]
    assert second == third == ["0.73", "0.73", "0.93", "0.93", "0.57"]
    mine = [[round(row["FLBD"], 2) for row in result.flood_n[:5]] for result in runs()]
    assert mine == [[float(x) for x in table] for table in (first, second, third)]
    # The crop before was harvested 60 days after its planting, before maturity
    printed = read_summary_text(FOLDER / "Summary.OUT")
    assert {(row["PDAT"], row["MDAT"], row["HDAT"]) for row in printed} == {
        ("1985035", "-99", "1985095")
    }
    assert all(result.summary["HDAT"] == 1985095 for result in runs())


def test_the_first_run_of_a_process_has_the_density_of_its_soil():
    alone = run(Session("A", outputs=["FloodN.OUT"]), 2)
    assert [round(row["FLBD"], 2) for row in alone.flood_n[:4]] == [0.75, 0.75, 0.95, 0.95]
