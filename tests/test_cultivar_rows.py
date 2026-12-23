"""Cultivars of the genotype files that no experiment of DSSAT uses.

The experiments of DSSAT use a handful of the cultivars of each genotype file. Running a
treatment of an experiment with every row of the cultivar file of its model (the rows of the
limits and of the defaults too) takes the models where those experiments never go: crops that
fail, that the weather file ends, or that lose all their leaves (``tests/data/README.md``).

``cropsim_wheat``: ``KSAS8101`` treatment 2 with the seven cultivars of ``WHCRP048.CUL``
    Five of them are spring wheats that the winter kills, ``MAXIMA`` is in the field when the
    weather ends, and ``NEWTON`` matures.

    ``CRP_Output`` works out the dry matter and the yield per unit of rain, of
    evapotranspiration, of transpiration, of irrigation and of N with the last lines of the
    overview, which it writes for a crop that matured or was harvested by the model. Nothing
    clears them: the crops after ``NEWTON`` report its productivity in ``Summary.OUT``, and
    those before it nothing.

    At the end of a season that the model did not harvest ``CRP_Output`` marks the N uptake
    unknown and then writes the daily lines of the last day again: ``PlantN.OUT`` ends with
    two lines of the same day, the second without the N uptake.

``cropsim_barley``: ``IEBR8201`` treatment 1 with the six cultivars of ``BACRP048.CUL``
    The crop of the row of defaults loses its leaves in winter, and its weights turn negative.
    ``CRP_Growth`` sends the reserves that exceed a fraction of the tops to the roots; with no
    tops it does not work out that concentration and reads what the variable holds: the
    evapotranspiration of the day in mm, which ``EVAPO`` was to replace with a potential
    evaporation that it does not work out when it is asked for the canopy temperature alone.
    The N harvest index of that crop, -147, goes to ``Evaluate.OUT`` as missing.

``sorghum``: ``CSKU8201`` treatment 1 with ``MAXIMA``, ``MINIMA`` and ``MAXIMA`` again
    ``SG_PHENOL`` works out the N of the grain on the day of maturity and nothing sets it
    before. ``MAXIMA`` does not mature: it reports no grain N in the first run and the grain N
    of ``MINIMA`` in the third.

DSSAT-CSM does this, and cropsimpy reproduces it. The references are those of
``dscsm048 <MODEL> A <experiment>`` (DSSAT-CSM v4.8.6.4). Every value of ``Summary.OUT``,
``Evaluate.OUT``, ``PlantGro.OUT`` and ``PlantN.OUT`` is compared as DSSAT writes it, and
``OVERVIEW.OUT`` line by line.

Eight rows of the cultivar files name an ecotype that the ecotype file of their model lacks.
DSSAT-CSM stops when it is asked for one of them, and cropsimpy does not read it.
"""

import re
from functools import cache
from zipfile import Path as ZipPath
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, arguments, as_written
from reference.validate_soybean import difference, read_reference

from cropsimpy.core.session import Session
from cropsimpy.crops.genotype import Cultivar, Ecotype
from cropsimpy.io.observed import read_observed, read_observed_text

CASES = DATA / "cultivar_rows"
# case: experiment file, runs, model, genotype files, soil file
EXPERIMENTS = {
    "cropsim_wheat": ("KSAS8101.WHX", 7, "CSCRP048", "WHCRP048", "SOIL.SOL"),
    "cropsim_barley": ("IEBR8201.BAX", 6, "CSCRP048", "BACRP048", "IB.SOL"),
    "sorghum": ("CSKU8201.SGX", 3, "SGCER048", "SGCER048", "CERES-SG.SOL"),
}
OUTPUTS = ["Summary.OUT", "PlantGro.OUT", "PlantN.OUT", "Evaluate.OUT", "OVERVIEW.OUT"]
PRODUCTIVITY = ("DMPPM", "DMPEM", "DMPTM", "DMPIM", "YPPM", "YPEM", "YPTM", "YPIM")
PRODUCTIVITY += ("DPNAM", "DPNUM", "YPNAM", "YPNUM")
# The rows whose ecotype is not in the ecotype file of the model
WITHOUT_ECOTYPE = {
    "WHAPS048": {"999991": "999991", "999992": "999992"},
    "WHCRP048": {"AW0071": "CI0001", "CI0001": "CI0001"},
    "MZIXM048": {"999991": "DFAULT", "999992": "DFAULT", "IB9999": "IB0099", "IB9998": "IB0098"},
    "BACRP048": {},
    "SGCER048": {},
}


def decoded(data: bytes) -> str:
    """The text of a file of DSSAT, whose degree signs are of one byte or of two."""
    try:
        return data.decode("utf8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def inputs(case: str, treatment: int) -> dict:
    """The arguments of a run of a case, with what was measured in its experiment."""
    filex, _, model, genotype, soil = EXPERIMENTS[case]
    stem, crop = filex[:8], filex[9:11]
    weather = sorted(path.name for path in INPUTS.glob(stem[:4] + "*.WTH"))
    kw = arguments(CASES / case / filex, treatment, weather, soil, genotype)
    if model == "SGCER048":
        # SG_OPHARV writes the measured values of FileA with the decimals that they have there
        kw["observed"] = read_observed_text(INPUTS / f"{stem}.{crop}A")
    else:
        kw["observed"] = read_observed(INPUTS / f"{stem}.{crop}A")
        file_t = INPUTS / f"{stem}.{crop}T"
        if file_t.is_file():
            kw["observed_daily"] = read_observed(file_t)
    return kw | {"model": model}


@cache
def experiment(case: str):
    """The runs of a case in one process, and what DSSAT-CSM wrote for them."""
    session = Session("A", outputs=OUTPUTS)
    runs = []
    for treatment in range(1, EXPERIMENTS[case][1] + 1):
        (result,) = session.run(**inputs(case, treatment))
        runs.append(result)
    with ZipFile(CASES / case / "reports.zip") as archive:
        reports = ZipPath(archive)
        reference = read_reference(CASES / case, reports)
        files = {path.name: decoded(path.read_bytes()) for path in reports.iterdir()}
    return runs, reference, files


def alone(case: str, treatment: int):
    """A treatment of a case as the first run of a process."""
    (result,) = Session("A", outputs=["Summary.OUT"]).run(**inputs(case, treatment))
    return result


def same(text: str, value, code: str, decimals: int | None = None) -> bool:
    """Whether cropsimpy has the value that DSSAT printed, written as DSSAT writes it.

    The comparison takes a printed -99 for a value that is missing. A value that is written as
    -99 (an N harvest index of -98.99, which CROPSIM writes without decimals) is the same text.
    Where DSSAT printed asterisks the value of cropsimpy must not fit the field either, with
    the ``decimals`` of its column (a leaf N concentration of 429.520 % in six characters).
    """
    status = difference(text, value, code)[0]
    if status == "overflow":
        return decimals is not None and len(f"{float(value):.{decimals}f}") > len(text)
    return status in ("match", "missing") and as_written(text, value)


def decimals(table: list[dict], code: str) -> int | None:
    """The decimals of a column of a report, from its first line that shows a number."""
    for line in table:
        text = line[code]
        if set(text) != {"*"} and "." in text:
            return len(text.partition(".")[2])
    return None


def lines(text: str) -> list[str]:
    """The lines of ``OVERVIEW.OUT`` without the time of the run and the trailing blanks."""
    return [re.sub(r"(?<=-HEAD)  [A-Z]{3} .*", "", line.rstrip()) for line in text.splitlines()]


@pytest.mark.parametrize("case", EXPERIMENTS)
def test_every_season_is_the_one_of_dssat(case):
    runs, reference, _ = experiment(case)
    compared = 0
    for number, run in enumerate(runs, 1):
        for code, text in reference[number]["Summary"].items():
            value = run.summary.get(code)
            assert same(text, value, code), (number, code, text, value)
            compared += 1
    assert compared == 99 * EXPERIMENTS[case][1]


@pytest.mark.parametrize("case", EXPERIMENTS)
def test_every_day_and_every_line_is_the_one_of_dssat(case):
    runs, reference, files = experiment(case)
    compared = 0
    for number, run in enumerate(runs, 1):
        tables = reference[number]
        rows = [("Evaluate", tables["Evaluate"], run.evaluate)]
        for report, mine in (("PlantGro", run.daily), ("PlantN", run.plant_n)):
            if report + ".OUT" in files:
                assert len(mine) == len(tables[report]), (number, report)
                rows += [(report, line, row) for line, row in zip(tables[report], mine)]
        for report, line, row in rows:
            for code, text in line.items():
                where = (number, report, line.get("YEAR"), line.get("DOY"), code, text)
                digits = decimals(tables[report], code) if set(text) == {"*"} else None
                assert same(text, row.get(code), code, digits), (*where, row.get(code))
                compared += 1
    assert compared > {"cropsim_wheat": 70_000, "cropsim_barley": 90_000, "sorghum": 12_000}[case]
    assert lines("".join(run.overview for run in runs)) == lines(files["OVERVIEW.OUT"])


def test_cropsim_reports_the_resource_productivity_of_the_last_crop_that_matured():
    runs, reference, _ = experiment("cropsim_wheat")
    printed = [[reference[n]["Summary"][code] for code in PRODUCTIVITY] for n in range(1, 8)]
    mine = [[run.summary[code] for code in PRODUCTIVITY] for run in runs]
    # NEWTON, the fifth, is the only cultivar that matures
    assert [run.summary["MDAT"] > 0 and run.summary["HWAM"] > 0 for run in runs] == [
        False, False, False, False, True, False, False,
    ]  # fmt: skip
    newton = ["19.8", "24.7", "39.0", "-99", "7.4", "9.2", "14.6", "-99"]
    newton += ["195.7", "80.6", "73.2", "30.2"]
    assert printed == [["-99"] * 12] * 4 + [newton] * 3
    assert mine[:4] == [[-99.0] * 12] * 4
    assert mine[5] == mine[6] == mine[4]
    # ... which is not that of the crops that report it: they have no yield
    assert runs[5].summary["HWAM"] == runs[6].summary["HWAM"] == 0.0
    assert runs[5].summary["CWAM"] < 0.01 * runs[4].summary["CWAM"]
    # The first crop of a process has nothing to report
    first = alone("cropsim_wheat", 6)
    assert first.summary["HDAT"] == runs[5].summary["HDAT"]
    assert [first.summary[code] for code in PRODUCTIVITY] == [-99.0] * 12


def test_cropsim_writes_the_last_day_again_without_the_n_uptake_when_the_weather_ends():
    runs, reference, _ = experiment("cropsim_wheat")
    printed = reference[2]["PlantN"]
    # MAXIMA is in the field, without ears, on the last day of the weather file
    assert runs[1].summary["HDAT"] == 1982213 and runs[1].summary["ADAT"] == -99
    assert [(line["DOY"], line["NUAC"]) for line in printed[-3:]] == [
        ("212", "227.0"),
        ("213", "227.2"),
        ("213", "-99.0"),
    ]
    mine = runs[1].plant_n
    assert [row["DOY"] for row in mine[-3:]] == [212, 213, 213]
    assert mine[-1]["NUAC"] == -99.0
    assert mine[-2]["NUAC"] == pytest.approx(227.2, abs=0.05)
    assert {k: v for k, v in mine[-1].items() if k != "NUAC"} == {
        k: v for k, v in mine[-2].items() if k != "NUAC"
    }
    # A crop that the model harvests has one line of its last day, with its N uptake
    assert runs[4].plant_n[-1]["DOY"] != runs[4].plant_n[-2]["DOY"]
    assert runs[4].plant_n[-1]["NUAC"] > 100.0


def test_cropsim_sends_the_reserves_of_a_crop_without_tops_to_its_roots():
    runs, reference, _ = experiment("cropsim_barley")
    printed = {(int(line["YEAR"]), int(line["DOY"])): line for line in reference[3]["PlantGro"]}
    mine = {(row["YEAR"], row["DOY"]): row for row in runs[2].daily}
    # The row of defaults: on 1983-040 the crop has roots of negative weight and no leaves ...
    assert (printed[1983, 40]["LWAD"], printed[1983, 40]["RWAD"]) == ("0", "-2432")
    # ... and the day after the reserves, negative too, go to the roots
    assert (printed[1983, 41]["LWAD"], printed[1983, 41]["RWAD"]) == ("-1135", "-1751")
    for day in (40, 41, 42):
        for code in ("LWAD", "RWAD", "CWAD", "RSWAD"):
            assert same(printed[1983, day][code], mine[1983, day][code], code), (day, code)
    # Its N harvest index is below -99: missing in Evaluate.OUT
    assert reference[3]["Evaluate"]["HINMS"] == "-99"
    assert runs[2].evaluate["HINMS"] == -99.0


def test_sorghum_that_does_not_mature_reports_the_grain_n_of_the_crop_before():
    runs, reference, _ = experiment("sorghum")
    assert [reference[n]["Summary"]["MDAT"] for n in (1, 2, 3)] == ["-99", "1982240", "-99"]
    assert [reference[n]["Summary"]["GNAM"] for n in (1, 2, 3)] == ["0", "35", "35"]
    assert [run.summary["MDAT"] for run in runs] == [-99, 1982240, -99]
    assert runs[0].summary["GNAM"] == 0.0
    assert runs[1].summary["GNAM"] == pytest.approx(35.0, abs=0.5)
    assert runs[2].summary["GNAM"] == runs[1].summary["GNAM"]
    # The same crop as the first run of a process
    assert alone("sorghum", 3).summary["GNAM"] == 0.0


@pytest.mark.parametrize("genotype", WITHOUT_ECOTYPE)
def test_the_cultivars_that_stop_dssat_have_no_ecotype(genotype):
    path = INPUTS / f"{genotype}.CUL"
    codes = [
        line[:6]
        for line in path.read_bytes().decode("latin-1").splitlines()
        if re.match(r"[A-Z0-9]{6} ", line)
    ]
    assert len(codes) > 5
    missing = {}
    for code in codes:
        cultivar = Cultivar.from_cul(path, code)
        try:
            Ecotype.from_eco(INPUTS / f"{genotype}.ECO", cultivar.eco)
        except KeyError as error:
            assert f"ecotype '{cultivar.eco}' not found" in str(error)
            missing[code] = cultivar.eco
    assert missing == WITHOUT_ECOTYPE[genotype]
