"""Every pest of NWheat against DSSAT-CSM 4.8.6.4, and the pests that stop it.

``whaps_pests.zip`` has two experiments with a pest of ``WHAPS048.PST`` in each treatment,
which DSSAT-CSM ran whole (``dscsm048 WHAPS048 A <FileX>``), and the inputs of four runs of
one treatment that stop it, each with a ``DSSAT.txt`` that says how it ended:
`tests/data/README.md` says how they were made.
"""

from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, arguments, differences
from test_whaps import SITES, check_reports

from cropsimpy.core.outputs import default_outputs
from cropsimpy.core.session import simulate_treatments
from cropsimpy.core.simulation import simulate
from cropsimpy.io.observed import read_observed
from cropsimpy.io.out import read_out_text

# What the pest of each treatment takes: the columns of Pest.OUT that are not zero all season
PESTS = {
    "KSAS8101": [("DLFM", "CLAI", "CLFM")] * 4 + [("DPO%", "CPO%"), ("DSTM", "CSTM")],
    "RORO7401": [
        ("DRTM", "CRTM", "CRLF"),
        ("DRTM", "DRLF", "CRTM", "CRLF"),
        ("DSDM", "CSDM"),
        ("DSDM", "CSDM"),
        ("DLA", "DLA%"),
        ("DASM", "CASM"),
        ("DSDM", "DASM", "CSDM", "CASM"),
        ("DLA", "DLA%", "DSDM", "CSDM"),
    ],
}


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    root = tmp_path_factory.mktemp("whaps_pests")
    with ZipFile(DATA / "whaps_pests.zip") as archive:
        archive.extractall(root)
    return root


@pytest.mark.parametrize("site", list(PESTS))
def test_a_pest_of_each_kind_in_each_treatment(site, reference):
    # ALMD, ALAD, PLMD, PLAD, PWPD and PSMD in the six treatments of KSAS8101; ARTD, PRTD,
    # ASDD, PSDD, PNLA and PASM in the first six of RORO7401, and two together in the last
    # two. Every day and column of Pest.OUT, PlantGro.OUT and PlantN.OUT, and the lines of
    # Summary.OUT, Evaluate.OUT and EnvSum.OUT.
    folder = reference / site
    args = arguments(folder / (site + ".WHX"), 1, SITES[site], "SOIL.SOL", "WHAPS048")
    runs = simulate_treatments(
        args["experiment"],
        weather=args["weather"],
        soil=args["soil"],
        genotypes={("WH", "WHAPS"): (args["cultivar"], args["ecotype"], args["species"])},
        model="WHAPS048",
        observed=read_observed(INPUTS / (site + ".WHA")),
        outputs=default_outputs(),
    )
    assert len(runs) == len(PESTS[site])
    wide = 0
    for file, attr in (("Pest", "pest"), ("PlantGro", "daily"), ("PlantN", "plant_n")):
        tables = read_out_text(folder / (file + ".OUT"))
        assert [table[0] for table in tables] == [run.run for run in runs]
        for run, (_, _, codes, expected) in zip(runs, tables, strict=True):
            simulated = getattr(run, attr)
            assert len(simulated) == len(expected)
            assert list(simulated[0]) == codes
            found = differences(expected, simulated, codes)
            assert not found, f"{file} run {run.run}, {len(found)} differences: {found[:10]}"
            for printed, row in zip(expected, simulated, strict=True):
                for code, text in printed.items():
                    if "*" in text:
                        # The nitrogen of the roots and its concentration, too wide for
                        # their columns (F6.2)
                        assert code in ("RootN", "RN%D")
                        assert len(f"{row[code]:.2f}") > 6
                        wide += 1
    # The pests of the roots take more than the roots have on some days, and the nitrogen of
    # the roots swings away from zero (see the runs that stop, below).
    assert (wide > 0) == (site == "RORO7401")
    check_reports(folder, runs)
    for run, damaged in zip(runs, PESTS[site], strict=True):
        columns = list(run.pest[0])[4:]
        found = tuple(code for code in columns if max(row[code] for row in run.pest) > 0.0)
        assert set(damaged) <= set(found), (run.run, found)


def _stop(reference, name: str, site: str, treatment: int):
    folder = reference / name
    args = arguments(folder / (site + ".WHX"), treatment, SITES[site], "SOIL.SOL", "WHAPS048")
    return folder, args


@pytest.mark.parametrize(
    ("name", "day", "where"),
    [
        # With PlantN.OUT, WH_OPNIT is the first to multiply the nitrogen of the roots, in
        # g/m2, by ten; without it WH_GROSUB stops two days later, in the g/m2 themselves.
        ("RORO7401-overflow", 1975103, "WH_OPNIT"),
        ("RORO7401-overflow-no-report", 1975105, "per unit area"),
    ],
)
def test_the_nitrogen_of_roots_that_the_pests_finish_stops_the_run(name, day, where, reference):
    # Treatment 7 of RORO7401 with the six pests at once: the two of the roots take more than
    # the roots grow in a day, so that the roots have no mass at the end of each day.
    # WH_GROSUB takes their nitrogen in the proportion of the mass taken to the mass that
    # there is (that of the growth of the day): more than all of it, and the nitrogen changes
    # sign and grows from day to day until it does not fit in a REAL. DSSAT-CSM ends there
    # with a floating-point exception (SIGFPE).
    folder, args = _stop(reference, name, "RORO7401", 7)
    dssat = (folder / "DSSAT.txt").read_text()
    assert "exit code: 3" in dssat
    assert "SIGFPE" in dssat
    # The last day whose growth a build of DSSAT-CSM that writes it reached
    assert f"last day of WH_GROSUB (a build that writes it): {day}" in dssat
    with pytest.raises(FloatingPointError, match=f"{where}.*on day {day}$"):
        simulate(**args, model="WHAPS048")


def test_a_pest_that_takes_more_stem_than_there_is_stops_the_run(reference):
    # Treatment 5 of KSAS8101 with ASMD, 0.3 g/m2 of stem a day from 82032: the wheat, sown in
    # October, has no stem yet. DSSAT-CSM stops the next day with error 99 of NWheat ("plant
    # top wt is zero" in WARNING.OUT).
    folder, args = _stop(reference, "KSAS8101-stem", "KSAS8101", 5)
    dssat = (folder / "DSSAT.txt").read_text()
    assert "exit code: 99" in dssat
    assert "NWheat  YEAR DOY = 1982  33" in dssat
    assert "plant top wt is zero" in dssat
    with pytest.raises(ValueError, match="plant top wt is zero, on day 1982033$"):
        simulate(**args, model="WHAPS048")


def test_a_seventh_pest_in_the_file_stops_the_run(reference):
    # Treatment 1 of RORO7401 with seven pests of WHAPS048.PST in its FileT. IPPROG keeps
    # the column, the header and the number of each pest in arrays of six elements (PCOL,
    # PSTHD, PNO): the reference build, which checks the bounds of its arrays, stops at the
    # seventh, when it reads the file.
    folder, args = _stop(reference, "RORO7401-seven-pests", "RORO7401", 1)
    dssat = (folder / "DSSAT.txt").read_text()
    assert "exit code: 2" in dssat
    assert "Index '7' of dimension 1 of array 'pcol' above upper bound of 6" in dssat
    header = (folder / "RORO7401.WHT").read_text().splitlines()[2].split()
    assert len(header) == 2 + 7
    with pytest.raises(ValueError, match="at most six damage columns"):
        simulate(**args, model="WHAPS048")
