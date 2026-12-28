"""The options of CROPGRO in every run mode of DSSAT-CSM v4.8.6.4, every output file.

The comma-separated files (``FMOPT = C``), the ozone factor (``DISES = O``), the pod detachment
(``DETACH = Y``) and its stop at the end of the year, the pests of peanut (its own pest file,
with phosphorus and the CENTURY organic matter) and the pests of soybean with phosphorus were
run by the unmodified DSSAT-CSM as a session of treatments (mode ``A``), alone (``C``), over
several seasons (``N``, an ``.SNX`` file), in a sequence with maize before and after (``Q``, an
``.SQX`` file, with the Godwin and the CENTURY organic matter) and as a yield forecast (``Y``,
an ``.FCX`` file). Each folder of ``tests/data/crgro_run_modes`` keeps the files that DSSAT read
and every file it wrote (``outputs.zip``; of the comma-separated files, those of CROPGRO and of
the run). cropsimpy runs each case as DSSAT did and every file must agree: the numbers at the
precision DSSAT printed with no tolerance, the overview and the comma-separated files as text,
the messages one by one. Where DSSAT stops, cropsimpy stops on the same day and the files
that DSSAT left agree. See "The options of CROPGRO in every run mode" in
``tests/data/README.md``.
"""

from functools import lru_cache
from zipfile import ZipFile

import pytest
from reference.crgro_run_modes import FIXTURES, compare, run, unpack

from cropsimpy.io.out import read_out_text, read_summary_text

# Case: the runs of cropsimpy, and the files and the fields compared
CASES = {
    # The mowing of brachiaria (its pest file), three seasons
    "brach_n": (6, 34, 738_329),
    # The ozone with the canopy photosynthesis
    "canopy_n": (6, 31, 305_787),
    "canopy_qg": (4, 30, 435_516),
    "canopy_y": (6, 31, 306_956),
    "csv_a": (2, 24, 39_073),
    "csv_c": (1, 24, 19_049),
    "csv_n": (6, 24, 120_747),
    "csv_qg": (4, 24, 88_807),
    "csv_qp": (4, 24, 89_032),
    "csv_y": (6, 24, 121_509),
    "detach_a": (2, 32, 101_874),
    "detach_c": (1, 32, 46_976),
    "detach_n": (6, 32, 303_510),
    "detach_qg": (4, 31, 432_358),
    "detach_qp": (4, 34, 595_707),
    "detach_y": (6, 32, 303_121),
    "ozone_a": (2, 32, 103_416),
    "ozone_c": (1, 32, 50_098),
    "ozone_n": (6, 32, 318_206),
    "ozone_qg": (4, 31, 449_662),
    "ozone_qp": (4, 34, 617_362),
    "ozone_y": (6, 32, 318_208),
    # The comma-separated files of the peanut with pests, phosphorus and CENTURY
    "pcsv_n": (4, 30, 105_769),
    "pcsv_qp": (3, 29, 60_307),
    "peanut_a": (8, 42, 605_556),
    "peanut_c": (1, 42, 75_744),
    "peanut_n": (4, 42, 301_489),
    "peanut_qg": (3, 38, 182_420),
    "peanut_qp": (3, 42, 264_961),
    "peanut_y": (4, 42, 302_767),
    "peanut_y0": (4, 42, 302_774),
    "pestp_a": (4, 39, 254_205),
    "pestp_c": (1, 39, 61_423),
    "pestp_n": (6, 39, 402_897),
    "pestp_qg": (4, 38, 547_542),
    "pestp_qp": (4, 42, 782_387),
    "pestp_y": (6, 39, 402_899),
    "pestp_y0": (6, 39, 402_899),
    # DSSAT stops in the run and on the day given below (STOPS)
    "yearend_c": (1, 33, 115_763),
    "yearend_n": (1, 33, 115_763),
    "yearend_qg": (2, 35, 135_905),
    "yearend_qp": (2, 39, 200_166),
    "yearend_y": (1, 33, 115_764),
}
# Case: the run in which DSSAT stops and the day (PODDET leaves its arrays on January 1)
STOPS = {
    "yearend_c": (1, 2004001),
    "yearend_n": (1, 2004001),
    "yearend_qg": (2, 2004001),
    "yearend_qp": (2, 2004001),
    "yearend_y": (1, 2005001),
}
# The summaries of the balances of a first run that stopped: DSSAT wrote their headers only
HEADERS_ONLY = ["SWBalSum.OUT", "SoilCBalSum.OUT", "SoilNBalSum.OUT"]
# The sequences with phosphorus: the note of RootSoilVol of the maize runs (see `_messages`)
MAIZE_NOTES = {"pestp_qg": 2, "pestp_qp": 2, "peanut_qg": 2, "peanut_qp": 2, "pcsv_qp": 2,
               "yearend_qg": 1, "yearend_qp": 1}  # fmt: skip


@lru_cache(maxsize=2)
def _case(name):
    """Run a case as DSSAT did, beside the files that DSSAT wrote."""
    import tempfile

    folder = unpack(name, tempfile.mkdtemp())
    return folder, run(folder)


def _reference(name, file):
    with ZipFile(FIXTURES / name / "outputs.zip") as archive:
        return archive.read(file).decode("latin-1")


def _tables(name, file, tmp_path):
    path = tmp_path / file
    path.write_text(_reference(name, file), encoding="latin-1")
    return read_out_text(path)


def test_every_case_is_listed():
    assert {path.name for path in FIXTURES.iterdir() if path.is_dir()} == set(CASES)
    assert sum(fields for _, _, fields in CASES.values()) == 11_644_703


@pytest.mark.parametrize("name", CASES)
def test_every_output_file_agrees_with_dssat(name):
    runs, count, fields = CASES[name]
    folder, results = _case(name)
    files, notes, other = compare(folder, results)
    differing = {file: found[:3] for file, (_, found) in files.items() if found}
    assert not differing, differing
    assert len(results) == runs
    assert (len(files), sum(compared for compared, _ in files.values())) == (count, fields)
    if name in STOPS:
        stopped, yrdoy = STOPS[name]
        assert (results.stopped, results.yrdoy, results.phase) == (stopped, yrdoy, "INTEGR")
        assert isinstance(results.error, IndexError)
        assert "PODDET counts its cohorts" in str(results.error)
        # The summary has the runs before: DSSAT did not reach the end of this one
        assert ("Summary.OUT" in files) == (stopped > 1)
        assert other == (HEADERS_ONLY if stopped == 1 else [])
        for file in other:
            assert not [line for line in _reference(name, file).splitlines() if line[:3] == "  1"]
    else:
        assert results.stopped is None, results.error
        assert other == []
    assert len(notes) == (name in STOPS) + (name in MAIZE_NOTES)
    if name in MAIZE_NOTES:
        assert notes[-1].startswith(f"INFO.OUT: {MAIZE_NOTES[name]} RTSOLV notes of maize")


@pytest.mark.parametrize("base", ["ozone", "pestp", "detach", "peanut"])
def test_a_session_carries_the_gases_of_nitrification(base, tmp_path):
    # The last treatment of the file alone (mode C) and after the others (mode A): DSSAT's
    # N2O.OUT differs, because the integration at the start of a run adds the N2O and NO of the
    # nitrification of the last day of the run before to their totals. Both cases agree with
    # DSSAT in every file (above); here, that the references do differ and cropsimpy with them.
    alone = _tables(f"{base}_c", "N2O.OUT", tmp_path)[-1][3]
    session = _tables(f"{base}_a", "N2O.OUT", tmp_path)[-1][3]
    assert len(alone) == len(session)
    differing = [n for n, (a, b) in enumerate(zip(alone, session)) if a != b]
    assert differing
    totals = ("N2OEC", "NOEC", "N2ONC", "NOFLC")  # Emitted, and of the nitrification
    assert any(alone[-1][code] != session[-1][code] for code in totals)
    ours_alone = _case(f"{base}_c")[1][-1].n2o
    ours_session = _case(f"{base}_a")[1][-1].n2o
    assert [n for n, (a, b) in enumerate(zip(ours_alone, ours_session)) if a != b]
    # The crop does not see it: PlantGro.OUT is the same text in both modes
    assert (
        _tables(f"{base}_c", "PlantGro.OUT", tmp_path)[-1][3]
        == _tables(f"{base}_a", "PlantGro.OUT", tmp_path)[-1][3]
    )


@pytest.mark.parametrize("base, column", [("pestp", "CLFM"), ("peanut", "CLAI")])
def test_the_pests_of_a_forecast_come_a_year_early(base, column, tmp_path):
    # IPPROG moves the dates of FileT by MULTI - 1 years, and MULTI is 0 in a forecast of
    # several years: with a FileT dated in the forecast year (y0) no pest is ever applied, and
    # the treatment with pests is the one without; dated a year later (y), they are applied.
    ignored = _tables(f"{base}_y0", "Pest.OUT", tmp_path)
    applied = _tables(f"{base}_y", "Pest.OUT", tmp_path)
    assert all(float(row[column]) == 0.0 for table in ignored for row in table[3])
    assert max(float(row[column]) for table in applied for row in table[3]) > 0.0
    results = _case(f"{base}_y0")[1]
    assert all(row[column] == 0.0 for result in results for row in result.pest)
    assert max(row[column] for result in _case(f"{base}_y")[1] for row in result.pest) > 0.0
    if base == "pestp":
        # Treatment 3 (corn earworm) is treatment 1 (none), member by member
        summary = tmp_path / "Summary.OUT"
        summary.write_text(_reference("pestp_y0", "Summary.OUT"), encoding="latin-1")
        rows = read_summary_text(summary)
        assert [row["HWAM"] for row in rows[:3]] == [row["HWAM"] for row in rows[3:]]
        assert [r.summary["HWAM"] for r in results[:3]] == [r.summary["HWAM"] for r in results[3:]]


def test_a_season_after_the_first_keeps_the_depth_of_the_profile():
    # ROOTS takes the depth of the profile (DEPMAX) in RUNINIT only, and the tillage and the
    # organic matter of the first season leave the layers a little thicker (180.03 cm): the
    # roots of the later seasons stop at 180 cm.
    results = _case("ozone_n")[1]
    assert [result.multi for result in results] == [1, 2, 3, 1, 2, 3]
    deepest = max(row["RDPD"] for result in results for row in result.daily)
    assert deepest == pytest.approx(1.8, abs=1.0e-6)  # 1.80027 m with the layers of the end


def test_the_measurements_are_in_the_file_named_after_the_experiment():
    # IPEXP: FileA is EXPER.CG with A, UFGA7801.SNA beside UFGA7801.SNX, whatever the crop
    folder, results = _case("ozone_n")
    assert (folder / "UFGA7801.SNA").is_file() and not (folder / "UFGA7801.SBA").exists()
    assert results[0].evaluate["ADAPM"] == 45
    assert "Anthesis day (dap)                                      44           45" in (
        results[0].overview
    )


def test_the_header_of_a_run_of_a_sequence():
    # OPHEAD prints the number of the component as the treatment, and the switches that
    # FILL_ISWITCH keeps from the first run: the infiltration without the effects of the mulch
    # that IPSIM sets with the Godwin organic matter (with one warning in the session), and the
    # soil evaporation of the maize (S) in the header of the peanut, whose FileX line says R.
    results = _case("ozone_qg")[1]
    assert [result.summary["CR"] for result in results] == ["MZ", "SB", "MZ", "SB"]
    soybean = results[1].overview
    assert " TREATMENT  2   : 78 IRRIG, light rate,freq CRGRO048" in soybean
    assert "PHOTO   :L  ET      :R  INFIL:N  HYDROL :R  SOM    :G" in soybean
    warnings = [m for result in results for m in result.messages if m.kind == "WARNING"]
    assert [m.errkey for m in warnings].count("IPSIM") == 1
    assert [(m.run, m.yrdoy) for m in warnings if m.errkey == "IPRES"] == [(2, 0), (4, 0)]
    peanut = _case("peanut_qg")[1][1].overview
    assert "NSWIT   :1  EVAP :S  SOIL   :2  STEMP  :D" in peanut


def test_the_water_balance_reads_the_initial_water_again_without_the_limit_of_saturation():
    # GHWA0305.PNX gives 0.23 cm3/cm3 for a layer that saturates at 0.171. SOILDYN limits the
    # initial water of the first season; in the later seasons and in every member of a forecast
    # WATBAL reads it again (IPWBAL), with the lower limits only.
    seasons = _case("peanut_n")[1]
    assert [season.soil_water[0]["SW7D"] for season in seasons] == [0.171, 0.230, 0.171, 0.230]
    members = _case("peanut_y")[1]
    assert {member.soil_water[0]["SW7D"] for member in members} == {0.230}


def test_a_session_that_ends_with_maize_has_no_plantc_csv():
    # CsvOutputs writes the files of the crop model of the last run: after maize, peanut and
    # maize, plantgro.csv and plantn.csv are the maize's and there is no plantc.csv, though
    # the peanut sent its lines; etphot.csv, which no model owns, has those of the peanut.
    from cropsimpy.io.csvout import write_csv

    folder, results = _case("pcsv_qp")
    assert [result.summary["CR"] for result in results] == ["MZ", "PN", "MZ"]
    assert results[1].plant_c and not (folder / "plantc.csv").exists()
    assert write_csv(results, "plantc.csv") is None
    assert "plantc.csv" in results[1].output_list
    assert "plantc.csv" not in results[2].output_list
    assert "plantc.csv" not in (folder / "OUTPUT.LST").read_text()
    assert {line.split(",")[0] for line in write_csv(results, "etphot.csv").splitlines()[1:]} == {
        "2"
    }
    # soilpi.csv has a line of the start of every run, which SoilPi.OUT has in the first run
    # only: OpSoilPi dates it with the last day that it printed, the end of the run before.
    lines = [line.split(",") for line in write_csv(results, "soilpi.csv").splitlines()[1:]]
    starts = [line[:8] for line in lines if line[7] == "0"]
    assert starts == [
        ["1", "GHWA0305", "1", "1", "1", "2003", "1", "0"],
        ["2", "GHWA0305", "1", "2", "1", "2003", "101", "0"],
        ["3", "GHWA0305", "1", "1", "1", "2003", "272", "0"],
    ]


def test_the_mowing_of_brachiaria_moves_a_year_a_season():
    # The pest file of a third crop (BRGRO048.PST, the mowing MOW of CCQU7901.BRT, to 1000 kg/ha): IPPROG
    # moves the dates of FileT by a year in every season after the first (MULTI).
    results = _case("brach_n")[1]
    assert [result.multi for result in results] == [1, 2, 3, 1, 2, 3]
    mown = [[row["DAS"] for row in result.pest if row["DLFM"] > 0.0] for result in results]
    # April 21 of 1980 and of 1982; the crop of the second season has less than is left
    assert mown == [[232], [], [232], [192, 232], [], [192, 232]]
    days = [(row["YEAR"], row["DOY"]) for n in (0, 2) for row in results[n].pest if row["DLFM"] > 0]
    assert days == [(1980, 112), (1982, 112)]
