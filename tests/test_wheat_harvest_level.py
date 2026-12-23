"""Wheat with a harvest level: the harvest of CERES-Wheat (CSCER), CROPSIM (CSCRP) and NWheat.

No wheat or barley experiment of DSSAT has harvest details, so its stock files never reach what
the three models do with a harvest date. The cases are ``KSAS8101`` with a harvest level of one
date in every treatment and other simulation controls (``tests/data/README.md``).

``cscer_automatic``: automatic planting and automatic harvest, harvest on 1982-190
    ``CER_Init`` moves the harvest date to the planting year: the planting year plus the years
    from the planting date that it read to the harvest date. It reads the planting date only
    for a planting on a given date. With an automatic planting both years are those that the
    crop before left: zero in the first run, which harvests on 1982-190, and then the year in
    which that crop was planted (``CER_Output``) and the zero that was never read. The harvest
    date of every run after the first is in the year 3963, and its season ends with the
    weather, on 1982-213.

``cscrp_automatic``: the same with no lower limit of soil water (``PH2OL`` = 0)
    ``CRP_SeasInit`` reads the limits of soil water of the automatic planting only for an
    automatic planting, and ``CRP_Integrate`` harvests an automatic harvest at maturity when
    the water of the first layer (a fraction) is between them (percentages): never with the
    usual lower limit of 40, and on the day of maturity, 1982-174, with zero.

``cscrp_given_date``: the same limits with a planting on the reported date
    The limits are not read: the crop is harvested on its harvest date, 1982-190.

``cscrp_stage``: harvest at a growth stage (``HARVS`` = G) that the crop never reaches
    The crop stays in the field after maturity until the weather ends, on 1982-213. On the
    last day of a season, however it ends, ``CSCRP_Interface`` moves what the crop senesced to
    its harvest residue (``YREND`` = ``YRDOY``): the organic N balance of the soil has nothing
    senesced left to take, and closes.

``cscrp_days``: harvest 200 days after planting, written ``00200``
    The input module reads the cell as a number (``IPHAR``) and the management ends the season
    on 1982-124, before maturity. ``CRP_SeasInit`` turns the days into that date, which
    ``CRP_Integrate`` compares with the days after planting: the crop model never harvests, but
    on that date it works out what is harvested and ``CRP_Output`` writes a harvest. The
    season ends with the products of the crop as it stands, not with missing values.

``nwheat_before_maturity``: NWheat (WHAPS) harvested on 1982-150, after anthesis
    ``WH_GROSUB`` works out the N of the grain that ``Summary.OUT``, ``Evaluate.OUT`` and
    ``OVERVIEW.OUT`` report (``GNUP``, ``XGNP``) on the day of maturity: a crop that is
    harvested before it has grain, and no N in it.

``nwheat_after_maturity``: NWheat harvested on 1982-190, sixteen days after maturity
    On the day of maturity ``WH_PHENOL`` leaves the stage of grain filling, ``WH_APSIM`` does
    not call ``WH_GROSUB`` and sets the water stress of photosynthesis to none
    (``SWFAC`` = 1). With a harvest at maturity that day is the last of the season, which
    ``WH_OPHARV`` does not count; with a later harvest it is a day of the phase from planting
    to harvest of ``OVERVIEW.OUT``.

DSSAT-CSM does this, and cropsimpy reproduces it. The references are those of
``dscsm048 <MODEL> A KSAS8101.WHX`` (DSSAT-CSM v4.8.6.4). Every value of ``Summary.OUT``,
``Evaluate.OUT`` and ``PlantGro.OUT`` is compared as DSSAT writes it, and ``OVERVIEW.OUT`` and
the seasonal N balances line by line.
"""

import re
from functools import cache
from zipfile import Path as ZipPath
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, arguments, as_written
from reference.validate_soybean import difference, read_reference

from cropsimpy.core.session import Session
from cropsimpy.io.observed import read_observed, read_observed_text

CASES = DATA / "wheat_harvest"
MODELS = {
    "cscer_automatic": "CSCER048",
    "cscrp_automatic": "CSCRP048",
    "cscrp_stage": "CSCRP048",
    "cscrp_given_date": "CSCRP048",
    "cscrp_days": "CSCRP048",
    "nwheat_before_maturity": "WHAPS048",
    "nwheat_after_maturity": "WHAPS048",
}
FULL = ("cscer_automatic", "cscrp_automatic", "cscrp_stage", "cscrp_days")
FULL += ("nwheat_before_maturity", "nwheat_after_maturity")
GENOTYPES = {"CSCER048": "WHCER048", "CSCRP048": "WHCRP048", "WHAPS048": "WHAPS048"}
OUTPUTS = ["Summary.OUT", "PlantGro.OUT", "Evaluate.OUT", "OVERVIEW.OUT", "WARNING.OUT"]
OUTPUTS += ["SoilNoBal.OUT", "SoilNiBal.OUT"]
# Emergence, anthesis, maturity and harvest of each run
DATES = {
    "cscer_automatic": [(1981286, 1982141, 1982174, 1982190)]
    + [(1981286, 1982141, 1982174, 1982213)] * 5,
    "cscrp_automatic": [(1981287, 1982141, 1982174, 1982174)] * 6,
    "cscrp_given_date": [(1981297, 1982141, 1982174, 1982190)] * 6,
    "cscrp_stage": [(1981297, 1982141, 1982174, 1982213)] * 6,
    "cscrp_days": [(1981297, -99, -99, 1982124)] * 6,
    "nwheat_before_maturity": [(1981298, 1982141, -99, 1982150)] * 6,
    "nwheat_after_maturity": [(1981298, 1982141, 1982174, 1982190)] * 6,
}


def decoded(data: bytes) -> str:
    """The text of a file of DSSAT, whose degree signs are of one byte or of two."""
    try:
        return data.decode("utf8")
    except UnicodeDecodeError:
        return data.decode("latin-1")


@cache
def experiment(case: str):
    """The six runs of a case in one process, and what DSSAT-CSM wrote for them."""
    folder = CASES / case
    model = MODELS[case]
    weather = sorted(path.name for path in INPUTS.glob("KSAS*.WTH"))
    if model == "WHAPS048":
        # WH_OPHARV writes the measured values of FileA with the decimals that they have there
        measured = {"observed": read_observed_text(INPUTS / "KSAS8101.WHA")}
    else:
        measured = {
            "observed": read_observed(INPUTS / "KSAS8101.WHA"),
            "observed_daily": read_observed(INPUTS / "KSAS8101.WHT"),
        }
    session = Session("A", outputs=OUTPUTS)
    runs = []
    for treatment in range(1, 7):
        kw = arguments(folder / "KSAS8101.WHX", treatment, weather, "SOIL.SOL", GENOTYPES[model])
        (result,) = session.run(**kw, model=model, **measured)
        runs.append(result)
    if case not in FULL:
        return runs, read_reference(folder), {}
    with ZipFile(folder / "reports.zip") as archive:
        reports = ZipPath(archive)
        reference = read_reference(folder, reports)
        files = {path.name: decoded(path.read_bytes()) for path in reports.iterdir()}
    return runs, reference, files


def lines(text: str) -> list[str]:
    """The lines of ``OVERVIEW.OUT`` without the time of the run and the trailing blanks."""
    return [re.sub(r"(?<=-HEAD)  [A-Z]{3} .*", "", line.rstrip()) for line in text.splitlines()]


def seasons(text: str) -> list[list[str]]:
    """The lines of the seasonal report of each run of a balance file of DSSAT."""
    runs: list[list[str]] = []
    for line in text.splitlines():
        if line.startswith("*RUN"):
            runs.append([])
        elif line.startswith("!") and not line.startswith("!==") and runs:
            runs[-1].append(line.rstrip())
    return runs


@pytest.mark.parametrize("case", MODELS)
def test_every_run_is_harvested_when_dssat_harvests_it(case):
    runs, reference, _ = experiment(case)
    codes = ("EDAT", "ADAT", "MDAT", "HDAT")
    assert [tuple(int(reference[n]["Summary"][c]) for c in codes) for n in range(1, 7)] == DATES[
        case
    ]
    assert [tuple(run.summary[c] for c in codes) for run in runs] == DATES[case]
    compared = 0
    for number, run in enumerate(runs, 1):
        for code, text in reference[number]["Summary"].items():
            value = run.summary.get(code)
            assert difference(text, value, code)[0] == "match", (number, code, text, value)
            assert as_written(text, value), (number, code, text, value)
            compared += 1
    assert compared == 594  # Six runs of 99 values


@pytest.mark.parametrize("case", FULL)
def test_every_day_and_every_line_is_the_one_of_dssat(case):
    runs, reference, files = experiment(case)
    compared = 0
    for number, run in enumerate(runs, 1):
        tables = reference[number]
        daily = tables["PlantGro"]
        assert len(run.daily) == len(daily), number
        rows = [("Evaluate", tables["Evaluate"], run.evaluate)]
        rows += [("PlantGro", line, row) for line, row in zip(daily, run.daily, strict=True)]
        for report, line, row in rows:
            for code, text in line.items():
                where = (number, report, line.get("YEAR"), line.get("DOY"), code, text)
                value = row.get(code)
                assert difference(text, value, code)[0] == "match", (*where, value)
                assert as_written(text, value), (*where, value)
                compared += 1
    assert compared > 45_000
    assert lines("".join(run.overview for run in runs)) == lines(files["OVERVIEW.OUT"])


def test_ceres_wheat_keeps_the_planting_year_of_the_crop_before():
    runs, _, _ = experiment("cscer_automatic")
    # Every run is planted and matures on the same days: only the harvest differs
    assert {run.summary["PDAT"] for run in runs} == {1981282}
    assert [run.summary["HDAT"] - run.summary["MDAT"] for run in runs] == [16, 39, 39, 39, 39, 39]
    # A process that starts with the second treatment harvests it on the harvest date
    folder = CASES / "cscer_automatic"
    weather = sorted(path.name for path in INPUTS.glob("KSAS*.WTH"))
    kw = arguments(folder / "KSAS8101.WHX", 2, weather, "SOIL.SOL", "WHCER048")
    (alone,) = Session("A", outputs=["Summary.OUT"]).run(**kw, model="CSCER048")
    assert alone.summary["HDAT"] == 1982190
    assert runs[1].summary["HDAT"] == 1982213


def test_cropsim_reads_the_limits_of_the_automatic_planting_for_it_alone():
    automatic, _, _ = experiment("cscrp_automatic")
    given, _, _ = experiment("cscrp_given_date")
    assert all(run.summary["HDAT"] == run.summary["MDAT"] == 1982174 for run in automatic)
    assert all(run.summary["HDAT"] == 1982190 for run in given)


def test_the_last_day_of_a_season_leaves_nothing_senesced_for_the_soil():
    runs, _, files = experiment("cscrp_stage")
    for name, attribute in (
        ("SoilNoBal.OUT", "organic_n_balance"),
        ("SoilNiBal.OUT", "inorganic_n_balance"),
    ):
        expected = seasons(files[name])
        assert len(expected) == 6
        for number, (run, season) in enumerate(zip(runs, expected, strict=True), 1):
            mine = [x.rstrip() for x in getattr(run, attribute)["season"].splitlines()]
            assert [x for x in mine if x.startswith("!")] == season, (name, number)
    balance = [season[-1].split()[-1] for season in seasons(files["SoilNoBal.OUT"])]
    assert all(abs(float(value)) <= 0.001 for value in balance), balance
    # The crop was in the field, mature, when the weather ended
    assert all(run.summary["HDAT"] == 1982213 for run in runs)


def test_a_number_of_days_written_with_zeros_is_a_number_of_days():
    runs, _, _ = experiment("cscrp_days")
    text = (CASES / "cscrp_days" / "KSAS8101.WHX").read_text("latin-1")
    assert " 1 00200 GS000" in text
    assert all(run.summary["HDAT"] == 1982124 for run in runs)  # 1981-289 plus 200 days
    # The crop is not mature, and the season ends with what stands in the field
    assert all(run.summary["MDAT"] == -99 for run in runs)
    assert [round(run.summary["CWAM"]) for run in runs] == [3183, 4705, 4795, 3196, 4848, 5268]
    assert all(run.summary["HWAM"] == 0.0 for run in runs)


def test_nwheat_harvested_before_maturity_has_no_nitrogen_in_its_grain():
    early, reference, _ = experiment("nwheat_before_maturity")
    late, _, _ = experiment("nwheat_after_maturity")
    assert all(run.summary["MDAT"] == -99 and run.summary["HWAM"] > 300 for run in early)
    assert [reference[n]["Summary"]["GNAM"] for n in range(1, 7)] == ["0"] * 6
    assert all(run.summary["GNAM"] == 0.0 for run in early)
    assert all(run.summary["GNAM"] > 10 for run in late)


def test_nwheat_has_no_water_stress_of_photosynthesis_on_the_day_of_maturity():
    runs, _, files = experiment("nwheat_after_maturity")
    whole = [x for x in lines(files["OVERVIEW.OUT"]) if x.startswith(" Planting to Harvest")]
    mine = [x for x in lines("".join(run.overview for run in runs)) if x in whole]
    assert len(whole) == 6 and mine == whole
    # 250 days from planting to the day before maturity, and 16 from maturity to the day before
    # the harvest, on which the crop has no stress: 0.542 in the dryland crop of the first run
    assert whole[0].split()[4] == "266"
    assert whole[0].split()[-6] == "0.542"
