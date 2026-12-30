"""The rows of the genotype files as DSSAT-CSM v4.8.6.4 reads them, for each way that it has.

``IPVAR`` reads the cultivar of every model by the columns of its cells (``F6.0``): a blank cell
is a zero, a cell with anything else than a number stops the run, and an exclamation mark
is a comment only in the first column of the file (``IGNORE``). Most ecotypes are read so too.

CERES wheat (CSCER) and CROPSIM (CSCRP) do not read the cultivar file, but the row that
``OPTEMPXY2K`` writes with what ``IPVAR`` read, and they read it, and their ecotype file, in
words (``Standc``, ``Tvrfromc``): the n-th word is the n-th code of the header, an exclamation
mark ends the row, a word has twelve characters (the thirteenth is lost), a final R is left out,
and what is not a number is -99, with two warnings.

Every kind of row of this file was given to DSSAT-CSM. Those of the runs that end are in
``uncommon_options/``, whole seasons compared value by value; those here say where the rule is.
"""

import pytest
from conftest import INPUTS

from cropsimpy.core.control import Control
from cropsimpy.core.messages import MessageLog, collect
from cropsimpy.crops.cscer.init import coefficient, cultivar_as_read, temporary_cell
from cropsimpy.crops.genotype import Cultivar, Ecotype
from cropsimpy.io.genotype_table import words, words_of_ecotype


def altered(folder, name, row, new):
    """A genotype file of DSSAT with another row in the place of ``row``."""
    text = (INPUTS / name).read_text(encoding="latin-1")
    line = next(x for x in text.splitlines() if x.startswith(row))
    path = folder / name
    path.write_text(text.replace(line, new(line)), encoding="latin-1", newline="\n")
    return path


def cell(line, end, text):
    """The row with ``text`` in the cell of six characters that ends at ``end``."""
    return line[: end - 6] + text.rjust(6) + line[end:]


@pytest.mark.parametrize(
    ("model", "code", "end"), [("WHCER048", "P1D", 48), ("WHCRP048", "P3", 54)]
)
def test_a_blank_cell_of_a_cultivar_is_a_zero_and_moves_no_other(tmp_path, model, code, end):
    stock = Cultivar.from_cul(INPUTS / f"{model}.CUL", "IB0488").coefficients
    path = altered(tmp_path, f"{model}.CUL", "IB0488", lambda x: cell(x, end, ""))
    assert stock[code] > 0
    assert Cultivar.from_cul(path, "IB0488").coefficients == stock | {code: 0.0}
    path = altered(tmp_path, f"{model}.CUL", "IB0488", lambda x: cell(x, end, "x"))
    with pytest.raises(ValueError, match=f"Check {code} on line"):
        Cultivar.from_cul(path, "IB0488")


def test_the_cells_of_a_cultivar_need_no_blank_between_them(tmp_path):
    path = altered(
        tmp_path, "WHCER048.CUL", "IB0488", lambda x: cell(cell(x, 48, "73.500"), 54, "505.00")
    )
    read = Cultivar.from_cul(path, "IB0488")
    assert (read.coefficients["P1D"], read.coefficients["P5"]) == (73.5, 505.0)


def test_the_words_of_a_row():
    assert words("  1.0 200r  -99.00-99.00 ") == ["1.0", "200r", "-99.00-99.00"]
    assert words("1234567890123456") == ["123456789012", "456"]  # The thirteenth is lost
    # A word of the ecotype file has 23 characters, of which the first twelve are used
    assert words("-99.00-99.00-99.00 5.0", 24) == ["-99.00-99.00-99.00", "5.0"]


def test_the_last_cell_of_an_ecotype_of_ceres_is_below_its_code():
    """``Standc`` takes the text of the last code from its columns if no code has dots."""
    head = "@ECO#    P1 P2FR1  TKFH"
    for line, cells in {
        "WH0001  400   .25   -10": ["400", ".25", "-10"],
        "WH0001  400    .25   -10": ["400", ".25", "-10"],  # A column to the right
        "WH0001  400     .25   -10": ["400", ".", "25"],  # Two: the cell before is in the way
        "WH0001  400 .25  -10": ["400", ".25", "-10"],  # Three to the left
        "WH0001  400 .25 -10": ["400", ".25", "-", "10"],  # Four: only two are looked at
        "WH0001  400   .25-10.000": ["400", ".25", "-10.000"],
        "WH0001  400   .25": ["400", ".25", "-99"],
        "WH0001  400   .25   -10 ! 7": ["400", ".25", "-10"],
    }.items():
        assert words_of_ecotype(head, line) == cells, line
    named = "@ECO#  ECONAME..........    P1 P2FR1  TKFH"  # The cells after the name are words
    assert words_of_ecotype(named, "WH0001 THREE WORDS OK      400     .25 -10") == [
        "400",
        ".25",
        "-10",
    ]


def test_a_second_header_of_a_file_of_ceres_wheat(tmp_path):
    """The first header of a cultivar file is that of all its rows. An ecotype file may have
    others, but AMAKE1 only sees one that differs in the columns 2 to 40."""

    def two_headers(name, row, a, b):
        text = (INPUTS / name).read_text(encoding="latin-1").rstrip("\n")
        head = next(x for x in text.splitlines() if x.startswith("@"))
        line = next(x for x in text.splitlines() if x.startswith(row))
        other = head.replace(a, "~").replace(b, a).replace("~", b)
        assert other != head
        path = tmp_path / name
        path.write_text(f"{text}\n{other}\nZZ0001{line[6:]}\n", encoding="latin-1", newline="\n")
        return path

    path = two_headers("WHCER048.CUL", "IB0488", "  P1V", "  P1D")
    stock = Cultivar.from_cul(path, "IB0488").coefficients
    assert Cultivar.from_cul(path, "ZZ0001").coefficients == stock
    path = two_headers("WHCER048.ECO", "USWH01", " KCAN", " RS%S")
    stock = Ecotype.from_eco(path, "USWH01").coefficients
    assert Ecotype.from_eco(path, "ZZ0001").coefficients == stock
    path = two_headers("WHCER048.ECO", "USWH01", "   P2", "   P3")
    read = Ecotype.from_eco(path, "ZZ0001").coefficients
    assert read == stock | {"P2": stock["P3"], "P3": stock["P2"]}


def test_an_ecotype_of_cropsim_is_read_by_words(tmp_path):
    stock = Ecotype.from_eco(INPUTS / "WHCRP048.ECO", "US0001").coefficients
    codes = list(stock)
    # A blank cell gives each code after it the number of the next one
    path = altered(tmp_path, "WHCRP048.ECO", "US0001", lambda x: cell(x, 42, ""))
    read = Ecotype.from_eco(path, "US0001").coefficients
    assert [read[code] for code in codes[2:-1]] == [stock[code] for code in codes[3:]]
    assert codes[-1] not in read
    path = altered(tmp_path, "WHCRP048.ECO", "US0001", lambda x: cell(x, 42, "200r"))
    assert Ecotype.from_eco(path, "US0001").coefficients == stock
    # What follows an exclamation mark is not of the row
    path = altered(tmp_path, "WHCRP048.ECO", "US0001", lambda x: x[:54] + " ! 1 2 3")
    assert Ecotype.from_eco(path, "US0001").coefficients == {c: stock[c] for c in codes[:5]}


@pytest.mark.parametrize(
    ("file", "row", "end"), [("WHCER048.ECO", "USWH01", 66), ("WHCRP048.ECO", "US0001", 84)]
)
def test_a_word_that_is_no_number_is_missing_with_two_warnings(tmp_path, file, row, end):
    stock = Ecotype.from_eco(INPUTS / file, row).coefficients
    ecotype = Ecotype.from_eco(altered(tmp_path, file, row, lambda x: cell(x, end, "x")), row)
    code = next(iter(stock.keys() - ecotype.coefficients.keys()))
    assert ecotype.coefficients == {c: v for c, v in stock.items() if c != code}
    log = MessageLog(Control())
    with collect(log):
        assert coefficient(ecotype, code) == -99.0
    assert [message.lines[1] for message in log.messages] == ["Trying to convert: x"] * 2


@pytest.mark.parametrize(
    ("value", "decimals", "read"),
    [(73.55, 1, 73.6), (0.785, 2, 0.79), (999.9, 1, 999.9), (1000.0, 1, -99.0), (-99.0, 1, -99.0)],
)
def test_a_number_goes_through_five_characters_of_the_temporary_file(value, decimals, read):
    with collect(MessageLog(Control())):
        assert temporary_cell(value, decimals) == pytest.approx(read, abs=1e-5)


def test_the_decimals_of_a_cultivar_are_those_of_its_place(tmp_path):
    """``OPTEMPXY2K`` writes ``5(1X,F5.1),1X,F5.2,1X,F5.1``, whatever the header says."""
    text = (INPUTS / "WHCER048.CUL").read_text(encoding="latin-1")
    header = next(x for x in text.splitlines() if x.startswith("@"))
    path = tmp_path / "WHCER048.CUL"
    other = header.replace("   G2", "   GX").replace("   G3", "   G2").replace("   GX", "   G3")
    path.write_text(text.replace(header, other), encoding="latin-1", newline="\n")
    stock = Cultivar.from_cul(INPUTS / "WHCER048.CUL", "IB0488").coefficients
    read = Cultivar.from_cul(path, "IB0488")
    assert (read.coefficients["G3"], read.coefficients["G2"]) == (stock["G2"], stock["G3"])
    assert cultivar_as_read(read)["G2"] == pytest.approx(round(stock["G3"], 2), abs=1e-6)


@pytest.mark.parametrize(
    ("file", "row", "read"),
    [
        ("WHAPS048.ECO", "DFAULT", Ecotype.from_eco),
        ("SGCER048.CUL", "IB0001", Cultivar.from_cul),
    ],
)
def test_an_exclamation_mark_after_the_cells_is_no_comment_for_a_read_by_columns(
    tmp_path, file, row, read
):
    """The cells after the last number are blank: TSEN and CDAY of NWheat, PBASE and PSAT."""
    path = altered(tmp_path, file, row, lambda x: x.rstrip() + "   ! a comment 12 14")
    with pytest.raises(ValueError, match="Check (TSEN|PBASE) on line"):
        read(path, row)
