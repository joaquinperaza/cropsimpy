from datetime import date

from conftest import INPUTS

from cropsimpy.io.observed import read_observed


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
