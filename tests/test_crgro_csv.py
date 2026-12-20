"""The comma-separated files of the CROPGRO crops (``FMOPT = C``) against DSSAT-CSM v4.8.6.4.

DSSAT-CSM ran each experiment of ``tests/data/crgro_csv`` unmodified but for ``FMOPT = C`` in
its simulation controls (mode A, every treatment in one session). Each folder keeps the
experiment files that were run, ``OUTPUT.LST`` and every comma-separated file that DSSAT wrote
(``csv.zip``). cropsimpy writes the same files from the results of the session
(`cropsimpy.io.csvout.write_csv`), and every one must be the same text: the header, the
lines and every field, the reals with the nine significant digits of their single-precision
value. No difference is tolerated. See "The comma-separated files of CROPGRO" in
``tests/data/README.md``.
"""

from functools import cache
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS
from reference.validate_soybean import Inputs

from cropsimpy.core.outputs import default_outputs
from cropsimpy.core.session import Session
from cropsimpy.io.csvout import CSV_FILES, write_csv
from cropsimpy.management import Experiment

CASES = DATA / "crgro_csv"
# Folder: crop, experiment, folder of the weather and soil inputs, treatments, files and fields
RUNS = {
    "soybean": ("SB", "UFGA7801", "soybean", 2, 15, 94_057),
    # The daily files every three days: the means of OPGROW and of OPSPAM
    "soybean_fropt3": ("SB", "UFGA7801", "soybean", 2, 15, 44_143),
    "canola": ("CN", "NOTH1201", "canola", 4, 17, 247_772),
    # The lint of cotton (LIWAM, LINTP), which every crop has in plantgro.csv
    "cotton": ("CO", "GACM0401", "crgro", 2, 15, 99_318),
    # No water balance, and a treatment 4 that is the first of its file (TRTNUM 1)
    "tomato": ("TM", "UFBR9401", "crgro", 1, 9, 18_396),
    # Pests, phosphorus (plantp.csv, soilpi.csv) and CENTURY (somlitc.csv, somlitn.csv)
    "peanut": ("PN", "GHWA0305", "crgro", 8, 19, 534_776),
}


@cache
def session(folder):
    """Run every treatment of the experiment in one session, as DSSAT did (mode A)."""
    crop, name, inputs, _, _, _ = RUNS[folder]
    filex = CASES / folder / f"{name}.{crop}X"
    experiment = Experiment.from_filex(filex)
    runner = Inputs(INPUTS / inputs, INPUTS, crop)
    runner.start_experiment(filex)
    runner.session = Session("A", outputs=default_outputs() | set(CSV_FILES) | {"OUTPUT.LST"})
    return [runner.run(experiment, treatment.n) for treatment in experiment.treatments]


@cache
def reference(folder):
    """The comma-separated files that DSSAT wrote, by name."""
    with ZipFile(CASES / folder / "csv.zip") as archive:
        return {name: archive.read(name).decode("latin-1") for name in archive.namelist()}


@pytest.mark.parametrize("folder", RUNS)
def test_every_csv_file_is_the_text_that_dssat_wrote(folder):
    _, _, _, treatments, files, fields = RUNS[folder]
    results = session(folder)
    assert len(results) == treatments
    expected = reference(folder)
    assert len(expected) == files
    compared = 0
    for name, text in expected.items():
        produced = write_csv(results, name)
        assert produced is not None, name
        lines, ours = text.splitlines(), produced.splitlines()
        assert ours[0] == lines[0], name
        assert len(ours) == len(lines), name
        for number, (line, our) in enumerate(zip(lines, ours), 1):
            assert our == line, (name, number)
            compared += line.count(",") + 1
    # The fields of the lines after the header
    assert compared - sum(t.splitlines()[0].count(",") + 1 for t in expected.values()) == fields


@pytest.mark.parametrize("folder", RUNS)
def test_cropsimpy_writes_the_csv_files_that_dssat_writes_and_no_other(folder):
    results = session(folder)
    written = set()
    for name in CSV_FILES:
        try:
            if write_csv(results, name) is not None:
                written.add(name)
        except ValueError:
            pass  # A file of a process that the runs do not simulate (et.csv without water)
    assert written == set(reference(folder))


@pytest.mark.parametrize("folder", RUNS)
def test_the_list_of_output_files_is_that_of_dssat(folder):
    expected = (CASES / folder / "OUTPUT.LST").read_text("latin-1").splitlines()
    produced = session(folder)[-1].output_list.splitlines()
    assert [line.rstrip() for line in produced] == [line.rstrip() for line in expected]


def test_the_daily_lines_have_the_position_of_the_treatment():
    # CONTROL % TRTNUM is the position of the treatment in the experiment in mode A: the
    # only treatment of UFBR9401.TMX is number 4, which the daily files call 1 and
    # summary.csv 4.
    results = session("tomato")
    assert write_csv(results, "plantgro.csv").splitlines()[1].startswith("1,UFBR9401,1,0,1,")
    assert write_csv(results, "summary.csv").splitlines()[1].startswith("1,4,1,0,1,TM,CRGRO048,")


def test_plantgro_csv_has_the_lint_of_every_crop_and_real_senescence():
    header = write_csv(session("soybean"), "plantgro.csv").splitlines()[0].split(",")
    assert header[15:17] == ["LIWAM", "LINTP"]
    lines = write_csv(session("cotton"), "plantgro.csv").splitlines()[1:]
    lint = [line.split(",")[15:17] for line in lines]
    assert max(int(mass) for mass, _ in lint) > 500
    assert all("." in percent for _, percent in lint)
    # PlantGro.OUT has the NINT of the root length and of the senesced matter
    assert all("." in field for field in lines[-1].split(",")[42:45])
