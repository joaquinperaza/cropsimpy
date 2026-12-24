from datetime import date

import pytest
from conftest import INPUTS

from cropsimpy.io.observed import (
    ObservedNumber,
    areadr,
    read_observed,
    read_observed_text,
    reada,
    real_of,
)


def test_filea_has_one_line_per_treatment():
    rows = read_observed(INPUTS / "KSAS8101.WHA")
    assert [row["TRNO"] for row in rows] == [1, 2, 3, 4, 5, 6]
    first = rows[0]
    assert first["HWAM"] == 2317
    assert first["HWUM"] == 28.9
    assert first["ADAT"] == date(1982, 5, 21)
    assert first["MDAT"] == date(1982, 6, 23)


def test_filet_has_one_line_per_treatment_and_date():
    rows = read_observed(INPUTS / "KSAS8101.WHT")
    first = rows[0]
    assert first["TRNO"] == 1
    assert first["DATE"] == date(1981, 12, 10)  # 81344
    assert first["LAID"] == 0.0
    assert first["CWAD"] == 59
    assert {row["TRNO"] for row in rows} == {1, 2, 3, 4, 5, 6}


def test_values_written_with_a_trailing_point_are_numbers():
    rows = read_observed(INPUTS / "UFGA8201.MZA")
    assert rows[0]["HWAM"] == 2929
    assert rows[3]["CWAM"] == 22001


def test_missing_values_are_none():
    rows = read_observed(INPUTS / "UFGA8201.MZT")
    assert any(value is None for row in rows for value in row.values())
    assert all(isinstance(row["DATE"], date) for row in rows)


# The measurements of three treatments of different experiments in one file, each with its table
TABLES = """\
*EXP. DATA (A): HBMG0103WH SEVERAL EXPERIMENTS

@TRNO   HWAM  HWUM  H#AM  H#UM  CWAM  BWAH    ADAT    MDAT  GN%M
     1  3100 45.00  5980    23  5500  2400 1975173 1975214  1.59
@TRNO   HWAM  HWUM  H#AM  LAI?  LAIX  CWAM  BWAH    ADAT    MDAT  GN%M
     2  1617 19.80  8165  0.48  1.22  3781  2164 1975204 1975233  2.67
@TRNO   HWAM  HWUM  H#AM  H#UM  LAIX  CWAM  BWAH    ADAT    MDAT  GN%M
     3  4521  23.4 19321    24  2.99 12649  8128 1982141 1982174  2.21
"""


@pytest.fixture
def tables(tmp_path):
    path = tmp_path / "HBMG0103.WHA"
    path.write_text(TABLES, encoding="latin-1")
    return path


@pytest.mark.parametrize("read", [read_observed, read_observed_text])
def test_a_file_of_several_tables_has_the_columns_of_each(tables, read):
    second = read(tables)[1]
    assert (second["LAI?"], second["LAIX"], second["CWAM"]) == (0.48, 1.22, 3781.0)


@pytest.mark.parametrize("read", [read_observed, read_observed_text])
def test_most_models_read_every_table_in_the_columns_of_the_first(tables, read):
    """``READA_Y4K``: the values of the second table are cut where the first one has them."""
    olab = ("", "HWAM", "H#UM", "CWAM", "BWAM", "LAIX", "MDAT")
    rows = read(tables)
    first, second = ([x.strip() for x in reada(rows, olab, n)][1:] for n in (1, 2))
    assert first == ["3100", "23", "5500", "2400", "-99", "1975214"]
    assert second == ["1617", "0.48", "1.22", "3781", "-99", "975204 19"]


def test_cropsim_reads_a_table_with_its_headings_or_with_those_before(tables):
    """``AMAKE5`` takes as new only a heading line whose first thirty characters are new."""
    levels = {"RN": 1, "SN": 0, "ON": 0, "CN": 0}
    first, second, third = (areadr(read_observed(tables), n, levels) for n in (1, 2, 3))
    assert (first["H#UM"], first["BWAH"], first["MDAT"]) == ("23", "2400", "1975214")
    assert (second["LAI?"], second["CWAM"], second["MDAT"]) == ("0.48", "3781", "1975233")
    # The third table begins as the first but, with LAIX in the middle, is not the same: it
    # comes after the second one, whose headings are not its own.
    assert (third["H#UM"], third["LAIX"], third["CWAM"]) == ("24", "2.99", "12649")
    lines = TABLES.splitlines()
    tables.write_text("\n".join([*lines[:4], *lines[6:]]), encoding="latin-1")
    third = areadr(read_observed(tables), 3, levels)
    assert (third["H#UM"], third["CWAM"], third["BWAH"]) == ("24", "2.99", "12649")
    assert "LAIX" not in third


def test_measurements_changed_by_hand_are_the_ones_that_count(tables):
    rows = read_observed_text(tables)
    rows[1]["CWAM"] = ObservedNumber("4000")
    assert reada(rows, ("", "CWAM", "LAIX"), 2) == ["   -99", "4000", "1.22"]
    assert areadr(rows, 2, {}) is None
    assert reada(rows[:1], ("", "CWAM"), 1) == ["   -99", "5500"]


@pytest.mark.parametrize(
    ("text", "value"), [("  3100", 3100.0), ("", 0.0), ("3 1", 31.0), (" 212   -9", 212e-9)]
)
def test_a_value_is_read_as_a_format_f12_does(text, value):
    assert real_of(text) == value
