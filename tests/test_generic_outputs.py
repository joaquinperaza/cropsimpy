"""The generic reports of DSSAT-CSM against v4.8.6.4: headers, OVERVIEW.OUT, OUTPUT.LST, rules.

The input module composes the header of a run (``OPHEAD``, ``OPSOIL``), which the daily files
carry in short and ``OVERVIEW.OUT`` in full; ``OPSUM`` writes ``Evaluate.OUT`` and
``EnvSum.OUT``; ``OPNAMES`` lists the files of the run in ``OUTPUT.LST``. This file checks the
parts that do not depend on the crop model: the header of wheat and barley runs (whose
``OVERVIEW.OUT`` CSCER writes after it), the rules of which files DSSAT writes, ``OUTPUT.LST``,
the comma-separated files (``FMOPT = C``) and the Fortran formats. The reports of CERES-Maize
are compared in ``tests/test_mzcer_outputs.py``. See the section "The reports of the run" of
``tests/data/README.md``.
"""

from datetime import date, datetime

import pytest
from conftest import DATA, INPUTS
from test_mzcer_outputs import STAMP, Run, arguments, result, same_text, text_lines

from cropsimpy.core.control import Control
from cropsimpy.core.fortran import a_fmt, f_fmt, i_fmt
from cropsimpy.core.messages import MessageLog, collect
from cropsimpy.core.outputs import OUTPUT_FILES
from cropsimpy.core.overview import output_list, stamp_line
from cropsimpy.core.reports import CSCER_PLACEHOLDER
from cropsimpy.core.simulation import Land
from cropsimpy.crops.summary import print_flex, print_text, print_txt_neg
from cropsimpy.io.observed import ObservedDate, ObservedNumber, read_observed_text, reada

MINE = ("OVERVIEW.OUT", "Evaluate.OUT", "EnvSum.OUT", "OUTPUT.LST")

WHEAT = Run("ksas8101_trt3_reports", "KSAS8101.WHX", 3)
BARLEY = Run("iebr8201_trt3_reports", "IEBR8201.BAX", 3)
FALLOW = Run("ebpl8501_fallow_g_trt4_reports", "EBPL8501.MZX", 4)
MAIZE = Run("ufga8201_trt4_reports", "UFGA8201.MZX", 4)
POTENTIAL = Run("ufga8201_potential_reports", "UFGA8201.MZX", 1)
CSV = Run("ufga8201_trt4_csv", "UFGA8201.MZX", 4)


# ----------------------------------------------------------------------------------------------
# Which files DSSAT writes


@pytest.mark.parametrize(
    ("run", "written"),
    [
        (MAIZE, set(MINE)),
        (POTENTIAL, set(MINE)),
        # CSCER writes OVERVIEW.OUT and Evaluate.OUT itself; OPSUM writes no EnvSum.OUT for it.
        (WHEAT, {"OVERVIEW.OUT", "Evaluate.OUT", "OUTPUT.LST"}),
        (BARLEY, {"OVERVIEW.OUT", "Evaluate.OUT", "OUTPUT.LST"}),
        # A fallow has no OVERVIEW.OUT and no EnvSum.OUT, but CROPGRO sends it to Evaluate.OUT.
        (FALLOW, {"Evaluate.OUT", "OUTPUT.LST"}),
        # FMOPT = C: OPSUM writes evaluate.csv and EnvSum.csv instead.
        (CSV, {"OVERVIEW.OUT", "OUTPUT.LST"}),
    ],
    ids=lambda value: value.folder if isinstance(value, Run) else "",
)
def test_the_rules_say_which_reports_dssat_writes(run, written):
    if run in (WHEAT, BARLEY):
        # CSCER writes them only if it sowed the crop: the rule looks at the run that ended,
        # as OUTPUT.LST does.
        listed = {line[:16].strip() for line in result(run).output_list.splitlines()[3:]}
        assert {name for name in MINE if name in listed} == written - {"OUTPUT.LST"}
        return
    land = Land(**_without_observed(run))
    assert {name for name in MINE if OUTPUT_FILES[name].written(land)} == written


def test_vbose_zero_leaves_evaluate_and_env_summary():
    # VBOSE = 0: IPSIM sets IDETO to E, which writes Evaluate.OUT and EnvSum.OUT, not
    # OVERVIEW.OUT; OPNAMES deletes OUTPUT.LST.
    values = _without_observed(MAIZE)
    values["experiment"].simulation_control(1).outputs.vbose = "0"
    land = Land(**values)
    assert {name for name in MINE if OUTPUT_FILES[name].written(land)} == {
        "Evaluate.OUT",
        "EnvSum.OUT",
    }


def _without_observed(run: Run) -> dict:
    values = arguments(run.path, run.filex, run.treatment)
    del values["observed"]
    return values


# ----------------------------------------------------------------------------------------------
# OUTPUT.LST


# Files that OUTPUT.LST lists although DSSAT does not write them: it lists the files that the
# run gave a unit number to. A run without the water balance writes none of these (checked by
# running it): its rules say so.
RULE_GAPS = {
    "ufga8201_potential_reports": [
        "ET.OUT", "SoilDyn.OUT", "SoilNi.OUT", "SoilTemp.OUT", "SoilWat.OUT", "Mulch.OUT",
        "GHG.OUT", "N2O.OUT", "Methane.OUT", "SoilWater.OUT", "SoilNBalSum.OUT", "SoilNiBal.OUT",
        "SoilNoBal.OUT", "SoilWatBal.OUT", "SWBalSum.OUT",
    ],
}  # fmt: skip


@pytest.mark.parametrize("run", [MAIZE, POTENTIAL, FALLOW, WHEAT, BARLEY], ids=str)
def test_output_list_matches_dssat_for_the_files_with_rules(run):
    # OUTPUT.LST lists the files the run wrote, in the order of OUTPUT.CDE. cropsimpy knows
    # whether DSSAT writes a file from its rule: the files without one are left out of both.
    expected = text_lines(run.path / "OUTPUT.LST")
    known = {name for name, file in OUTPUT_FILES.items() if file.written is not None}
    known |= {"WARNING.OUT", "INFO.OUT"}
    gaps = RULE_GAPS.get(run.folder, [])
    listed = [line for line in expected[3:] if line[:16].strip() in known - set(gaps)]
    produced = result(run).output_list.splitlines()
    assert produced[:3] == expected[:3]
    assert [line.rstrip() for line in produced[3:]] == [line.rstrip() for line in listed]
    assert [line[:16].strip() for line in expected[3:] if line[:16].strip() in gaps] == gaps


def test_output_list_with_alternative_names():
    # FNAME = Y: the files with a code take the name of the experiment (OPNAMES).
    text = output_list({"OVERVIEW.OUT", "SoilDyn.OUT", "Summary.OUT"}, "UFGA8201")
    assert text.splitlines()[3:] == [
        "SoilDyn.OUT        Daily soil dynamics output file (temp)            ",
        "UFGA8201.OOV     Seasonal overview output file                     ",
        "UFGA8201.OSU     Seasonal summary output file                      ",
    ]


# ----------------------------------------------------------------------------------------------
# The header of the run and OVERVIEW.OUT of wheat and barley


@pytest.mark.parametrize("run", [WHEAT, BARLEY], ids=str)
def test_the_header_of_wheat_and_barley_matches_dssat(run):
    # CSCER writes "*SIMULATION OVERVIEW FILE", a blank line, the header of the run (HEADER)
    # and then its own part, from "*SIMULATED CROP AND SOIL STATUS" on.
    expected = text_lines(run.path / "OVERVIEW.OUT")
    produced = result(run).overview.splitlines()
    end = next(n for n, line in enumerate(expected) if line.startswith("*SIMULATED CROP"))
    assert same_text(expected[:end], produced[:end]) == []
    assert produced[end:] and produced[end] != CSCER_PLACEHOLDER or len(produced) == end + 1


@pytest.mark.parametrize("run", [MAIZE, WHEAT, FALLOW], ids=str)
def test_the_short_header_is_that_of_the_daily_files(run):
    # HEADER, SEASINIT: a blank line, the first line of the header, the lines of the run and a
    # blank one, as the daily output files start.
    header = result(run).header.splitlines()
    assert header[0] == "" and STAMP.search(header[1]) and header[-1] == "  "
    if run is FALLOW:
        assert header[3:5] == [
            "*RUN   1        : MUCUNA TOPS, FALLOW       CRGRO048 EBPL8501    4",
            " MODEL          : CRGRO048 - Fallow",
        ]
        return
    overview = text_lines(run.path / "OVERVIEW.OUT")
    start = next(n for n, line in enumerate(overview) if STAMP.search(line))
    assert header[2:-1] == overview[start + 1 : start + 7]


def test_the_version_line():
    now = datetime(2026, 12, 15, 9, 5, 7)
    assert (
        stamp_line(now)
        == "*DSSAT Cropping System Model Ver. 4.8.6.004 -HEAD  DEC 15, 2026 09:05:07"
    )


# ----------------------------------------------------------------------------------------------
# The comma-separated files (FMOPT = C)


def test_the_csv_files_carry_the_values_of_the_text_files():
    # EnvSum.csv has the values of EnvSum.OUT with all their digits and the names of the
    # phases; evaluate.csv the text of Evaluate.OUT with the crop group apart. cropsimpy's
    # line of EnvSum.OUT has both.
    record = result(MAIZE).env_summary
    lines = (DATA / CSV.folder / "EnvSum.csv").read_text().splitlines()
    header, values = lines[0].split(","), lines[1].split(",")
    for code, text in zip(header, values, strict=True):
        if code.startswith("Phase"):
            assert record[code].rstrip() == text.rstrip(), code
            continue
        number = record[code]
        if isinstance(number, str):
            assert number == text, code
        else:
            assert number == pytest.approx(float(text), rel=1e-4, abs=1e-3), code
    lines = (DATA / CSV.folder / "evaluate.csv").read_text().splitlines()
    header = [code.strip() for code in lines[0].split(",")]
    values = [value.strip() for value in lines[1].split(",")]
    evaluate = result(MAIZE).evaluate
    assert values[1] + values[2] == evaluate["EXCODE"]
    for code, text in zip(header[6:], values[6:], strict=True):
        assert evaluate[code] == pytest.approx(float(text)), code


# ----------------------------------------------------------------------------------------------
# The measured values (READA) and the Fortran formats


def test_read_observed_text_keeps_the_text_of_the_file():
    rows = read_observed_text(INPUTS / "UFGA8201.MZA")
    row = rows[3]
    assert row["TRNO"] == 4 and isinstance(row["H#AM"], ObservedNumber)
    assert (row["H#AM"], row["H#AM"].text) == (3847.0, "3847.")
    assert isinstance(row["ADAT"], ObservedDate) and row["ADAT"] == date(1982, 5, 12)
    assert row["ADAT"].text == "1982132"


def test_reada_reads_aliases_and_writes_a_note_for_a_missing_treatment():
    rows = read_observed_text(INPUTS / "UFGA8201.MZA")
    olab = ("", "HWAM", "BWAM", "THAM")
    # BWAH is read as BWAM; a heading the file lacks is missing.
    assert reada(rows, olab, 4) == ["   -99", " 11881", " 10120", "   -99"]
    log = MessageLog(Control(yrdoy=1982185), idetl="Y")
    with collect(log):
        assert reada(rows, olab, 7) == ["   -99"] * 4
        assert reada([], olab, 7) == ["   -99"] * 4  # no FileA: no note
    assert [(m.errkey, m.lines) for m in log.messages] == [
        ("READA", [" Error in FILEA-Measured data not used"])
    ]


@pytest.mark.parametrize(
    ("value", "width", "decimals", "text"),
    [
        (0.309, 8, 4, "  0.3090"),
        (0.309, 4, 3, ".309"),  # no room for the leading zero
        (-0.309, 5, 3, "-.309"),
        (3847.0, 6, 0, " 3847."),
        (123456.0, 5, 1, "*****"),
        (-0.001, 5, 2, "-0.00"),  # gfortran keeps the sign of a value that rounds to zero
        (23.95, 5, 1, " 23.9"),  # 23.95 is 23.949999... in binary
    ],
)
def test_f_fmt_writes_as_gfortran(value, width, decimals, text):
    assert f_fmt(value, width, decimals) == text


def test_i_and_a_formats():
    assert i_fmt(-99, 8) == "     -99"
    assert i_fmt(123456, 4) == "****"
    assert a_fmt("3847.", 8) == "   3847."  # right-justified, as Aw writes a shorter text
    assert a_fmt("ABCDEFGHIJ", 8) == "ABCDEFGH"


def test_the_print_routines_of_opsum():
    assert print_text(0.0, 7, 1) == "    -99"  # not positive: missing
    assert print_text(12.34, 7, 1) == "   12.3"
    assert print_txt_neg(-99.0, 7, 1) == "    -99"
    assert print_txt_neg(-3.25, 7, 1) == "   -3.2"
    assert print_flex(0.3587, 7) == "  0.359"
    assert print_flex(9.72, 7) == "   9.72"
    assert print_flex(13.1, 7) == "   13.1"
    assert print_flex(383.0, 7) == "   383."
    assert print_flex(-1.0, 7) == "    -99"
