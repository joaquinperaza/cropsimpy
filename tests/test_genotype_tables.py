"""Cultivar and ecotype tables that DSSAT-CSM reads by position (`cropsimpy.io.genotype_table`).

The files are those of DSSAT-CSM v4.8.6.4 for models that cropsimpy has not ported yet:
CERES-Sorghum, CERES-Rice, NWheat, IXIM and CROPSIM. No model reads them here: the tests open
every entry as the ``READ`` of its model would, and the tables of the models that run today
as they were read before. See "Genotype tables read by position" in ``tests/data/README.md``.
"""

import pytest
from conftest import INPUTS

from cropsimpy.crops.codes import DSSAT_MODEL_CROPS, MODELS_WITHOUT_ECOTYPE
from cropsimpy.crops.genotype import Cultivar, Ecotype
from cropsimpy.io.genotype_table import MODEL_COLUMNS, genotype_table, table_model

DECLARED = {
    "SGCER048.CUL": 57, "SGCER048.ECO": 3, "RICER048.CUL": 57, "WHAPS048.CUL": 17,
    "WHAPS048.ECO": 11, "MZIXM048.CUL": 134, "MZIXM048.ECO": 4, "PTSUB048.CUL": 20,
    "PTSUB048.ECO": 3,
}  # fmt: skip
# Read by the names of their header, as the files of the CERES and CROPSIM wheat and barley
OTHERS = {"WHCRP048.CUL": 9, "WHCRP048.ECO": 6, "BACRP048.CUL": 6, "BACRP048.ECO": 6}


def text(name: str) -> str:
    return (INPUTS / name).read_bytes().decode("latin-1")


def identifiers(name: str) -> list[str]:
    return [line[:6].strip() for line in text(name).splitlines() if line and line[0] not in "!@*$ "]


def read(name: str, identifier: str):
    function = Cultivar.from_cul if name.endswith("CUL") else Ecotype.from_eco
    return function(INPUTS / name, identifier)


@pytest.mark.parametrize("name", [*DECLARED, *OTHERS])
def test_every_entry_of_the_official_files_is_read(name):
    entries = identifiers(name)
    assert len(entries) == {**DECLARED, **OTHERS}[name]
    table, _, _ = genotype_table(text(name), name[-3:], name)
    assert [row["id"] for row in table["records"]] == entries
    model, extension = table_model(name, text(name).splitlines()), name[-3:]
    assert table["model"] == model and model in DSSAT_MODEL_CROPS
    declared = MODEL_COLUMNS.get((model, extension))
    assert (declared is not None) == (name in DECLARED)
    if declared is not None:
        assert table["codes"] == list(declared.names)
        assert table["optional"] == [code for code in declared.names if code in declared.optional]
    for row in table["records"]:
        entry = read(name, row["id"])
        # The SDK leaves out the optional cells that are blank; the editor keeps them as None.
        assert entry.coefficients == {k: v for k, v in row["coefficients"].items() if v is not None}
        assert set(table["codes"]) - set(entry.coefficients) <= set(table["optional"])


def test_sorghum_cultivars_leave_the_second_photoperiod_method_blank():
    # No cultivar of SGCER048.CUL gives PBASE and PSAT: the model then uses its first method.
    for identifier in identifiers("SGCER048.CUL"):
        assert "PBASE" not in read("SGCER048.CUL", identifier).coefficients
    rs610 = read("SGCER048.CUL", "IB0040")
    assert (rs610.name, rs610.eco) == ("RS610", "IB0001")
    assert rs610.coefficients == {
        "P1": 247.8, "P2": 186.3, "P2O": 12.29, "P2R": 87.2, "PANTH": 617.5, "P3": 152.5,
        "P4": 81.5, "P5": 666.5, "PHINT": 49.0, "G1": 21.99, "G2": 5.954,
    }  # fmt: skip
    assert read("SGCER048.ECO", "IB0002").coefficients == {
        "TBASE": 11.0, "TOPT": 34.0, "ROPT": 34.0, "GDDE": 6.0, "RUE": 3.8, "KCAN": 0.85,
        "STPC": 3.0, "RTPC": 0.2, "TILFC": 1.0, "PLAM": 6000.0,
    }  # fmt: skip


def with_cells(name: str, identifier: str, start: int, cells: str) -> str:
    """The file with text written from a column on in the row of an entry."""
    lines = text(name).split("\r\n")
    index = next(i for i, line in enumerate(lines) if line.startswith(identifier))
    lines[index] = lines[index].rstrip().ljust(start)[:start] + cells
    return "\r\n".join(lines)


def test_the_optional_cells_of_sorghum_are_independent(tmp_path):
    # Format 800: PBASE in columns 103 to 108 and PSAT in 109 to 114.
    path = tmp_path / "SGCER048.CUL"
    path.write_bytes(with_cells("SGCER048.CUL", "IB0040", 102, " 12.50 13.25").encode())
    both = Cultivar.from_cul(path, "IB0040").coefficients
    assert (both["PBASE"], both["PSAT"], both["G2"]) == (12.5, 13.25, 5.954)
    for cells, code in (("  12.5", "PSAT"), ("       13.25", "PBASE")):
        path.write_bytes(with_cells("SGCER048.CUL", "IB0040", 102, cells).encode())
        values = Cultivar.from_cul(path, "IB0040").coefficients
        other = "PSAT" if code == "PBASE" else "PBASE"
        assert code not in values and values[other] == float(cells)
        table, _, _ = genotype_table(path.read_text(), "CUL", path.name)
        row = next(r for r in table["records"] if r["id"] == "IB0040")
        assert row["coefficients"][code] is None
        assert row["coefficients"][other] == float(cells)
    # A cell in the middle of a row is where the format says, not the next blank-separated word:
    # a blank compulsory cell is the zero of the Fortran READ for the SDK, and an error to edit.
    blank = text("SGCER048.CUL").replace("IB0040 RS610                . IB0001 247.8 186.3",
                                         "IB0040 RS610                . IB0001 247.8      ")  # fmt: skip
    path.write_bytes(blank.encode())
    cultivar = Cultivar.from_cul(path, "IB0040")
    assert (cultivar.coefficients["P2"], cultivar.coefficients["P2O"]) == (0.0, 12.29)
    with pytest.raises(ValueError, match="Check P2 on line 84"):
        genotype_table(blank, "CUL", path.name)


def test_the_optional_cells_of_ixim_are_independent(tmp_path):
    # IPVAR computes AX and LX (the column ALL) each on its own when it is zero.
    table, _, _ = genotype_table(text("MZIXM048.CUL"), "CUL", "MZIXM048.CUL")
    given = [(row["coefficients"]["AX"] is not None, row["coefficients"]["ALL"] is not None)
             for row in table["records"]]  # fmt: skip
    assert given.count((True, True)) == 17 and given.count((False, False)) == 117
    assert table["optional"] == ["AX", "ALL"] and table["pairs"] == []
    assert read("MZIXM048.CUL", "IB0035").coefficients["AX"] == 770.0
    path = tmp_path / "MZIXM048.CUL"
    for cells, expected in (("       840.0", {"ALL": 840.0}), (" 750.0", {"AX": 750.0})):
        path.write_bytes(with_cells("MZIXM048.CUL", "PC0001", 72, cells).encode())
        coefficients = Cultivar.from_cul(path, "PC0001").coefficients
        assert {k: v for k, v in coefficients.items() if k in ("AX", "ALL")} == expected


def test_the_ixim_ecotype_is_read_with_its_format_and_not_under_tsen_and_cday(tmp_path):
    # MZ_IX_PHENOL: 9(1X,F5.1),2(1X,F5.2). The header lists TSEN and CDAY after PEAR, and no
    # READ takes those columns (the model reads TSEN and CDAY from the cells of PSTM and PEAR).
    ecotype = read("MZIXM048.ECO", "IB0001")
    assert ecotype.coefficients == {
        "TBASE": 8.0, "TOPT": 34.0, "ROPT": 34.0, "P20": 12.5, "DJTI": 4.0, "GDDE": 6.0,
        "DSGFT": 170.0, "RUE": 4.2, "KCAN": 0.85, "PSTM": 0.75, "PEAR": 0.15,
    }  # fmt: skip
    table, _, _ = genotype_table(text("MZIXM048.ECO"), "ECO", "MZIXM048.ECO")
    assert "TSEN" not in table["codes"] and table["optional"] == []
    # F5.1 and F5.2: a number without a decimal point has its last digits as decimals.
    line = (
        "IB0001 HEAVY STEMS         8.0 34.0  34.0  12.5   4.0   6.0   170.  4.2   0.85  0.75  0.15"
    )
    other = (
        "IB0001 HEAVY STEMS          80 34.0  34.0  12.5   4.0   6.0   170.  4.2   0.85    75  0.15"
    )
    assert line in text("MZIXM048.ECO")
    path = tmp_path / "MZIXM048.ECO"
    path.write_bytes(text("MZIXM048.ECO").replace(line, other + "   6.0    15").encode())
    changed = Ecotype.from_eco(path, "IB0001").coefficients
    assert changed == ecotype.coefficients  # 80 is 8.0, 75 is 0.75; what follows is not read


def test_nwheat_reads_its_optional_cold_cells_where_the_model_does():
    # WH_PHENOL: 49 cells of F6.0, then TSEN from columns 321 to 325 and CDAY from 327 to 331.
    hardy, sensitive = read("WHAPS048.ECO", "IB0099"), read("WHAPS048.ECO", "IB0098")
    assert (hardy.coefficients["TSEN"], hardy.coefficients["CDAY"]) == (0.5, 20.0)
    assert (sensitive.coefficients["TSEN"], sensitive.coefficients["CDAY"]) == (10.0, 5.0)
    generic = read("WHAPS048.ECO", "IB0001")
    assert len(generic.coefficients) == 49 and "TSEN" not in generic.coefficients
    assert len(hardy.coefficients) == 51
    # Only the number of cold days, with the cell of TSEN blank: by position it is still CDAY.
    row = next(line for line in text("WHAPS048.ECO").splitlines() if line.startswith("IB0001"))
    only = genotype_table(
        row.ljust(318) + "           12", "ECO", "WHAPS048.ECO", identifier="IB0001"
    )
    assert "TSEN" not in only["coefficients"] and only["coefficients"]["CDAY"] == 12.0
    with pytest.raises(ValueError, match="Check CDAY"):  # I5: not an integer
        genotype_table(row.ljust(318) + "   6.0  12.5", "ECO", "WHAPS048.ECO", identifier="IB0001")
    newton = read("WHAPS048.CUL", "IB0488")
    assert (newton.eco, newton.coefficients["VSEN"], newton.coefficients["P1"]) == (
        "DFAULT",
        1.254,
        523.1,
    )


def test_rice_has_fourteen_coefficients_and_no_ecotype_file():
    ir8 = read("RICER048.CUL", "IB0001")
    assert list(ir8.coefficients) == [
        "P1", "P2R", "P5", "P2O", "G1", "G2", "G3", "PHINT", "THOT", "TCLDP", "TCLDF", "FOZ1",
        "SFOZ1", "OBASE",
    ]  # fmt: skip
    assert (ir8.name, ir8.eco, ir8.coefficients["P2R"]) == ("IR 8", "IB0001", 52.0)
    # The models of DSSAT-CSM v4.8.6.4 without an .ECO in Data/Genotype
    assert MODELS_WITHOUT_ECOTYPE == ("PIALO", "RICER", "TFCER", "TNARO", "TRARO")
    assert ("RICER", "ECO") not in MODEL_COLUMNS and not (INPUTS / "RICER048.ECO").exists()


def test_potato_has_five_cultivar_and_two_ecotype_coefficients():
    burbank = read("PTSUB048.CUL", "IB0003")
    assert (burbank.name, burbank.eco) == ("Russet Burbank", "IB0001")
    assert burbank.coefficients == {
        "G2": 1522.0, "G3": 21.59, "PD": 0.536, "P2": 0.313, "TC": 18.76,
    }  # fmt: skip
    assert read("PTSUB048.ECO", "IB0002").coefficients == {"RUE1": 3.8, "RUE2": 4.4}


def test_the_model_of_a_table_comes_from_its_name_then_its_title_then_its_header():
    sorghum = text("SGCER048.CUL")
    lines = sorghum.splitlines()
    assert table_model("SGCER048.CUL", lines) == table_model("sgcer048.cul", lines) == "SGCER"
    assert table_model("Sorghum.CUL", lines) == "SGCER"  # "*SORGHUM ...: SGCER048 MODEL"
    assert (
        table_model("WHCRP048.CUL", []) == table_model("x.CUL", ["*CULTIVARS:WHCRP048"]) == "CSCRP"
    )
    assert table_model("WHCER048.ECO", []) == "CSCER" and table_model("SBGRO048.CUL", []) == "CRGRO"
    assert table_model("notes.CUL", ["! no title"]) == ""
    # A renamed file opens with the layout of its title; without a title, with that of a header
    # that lists exactly the codes of a declared layout.
    renamed, _, _ = genotype_table(sorghum, "CUL", "Sorghum.CUL")
    untitled, _, _ = genotype_table(sorghum.replace("*SORGHUM", "!SORGHUM", 1), "CUL", "mine.CUL")
    assert renamed["model"] == untitled["model"] == "SGCER"
    assert renamed["optional"] == untitled["optional"] == ["PBASE", "PSAT"]
    assert renamed["pairs"] == []
    # The name of the file comes first, and an editor refuses a header that is not its model's.
    with pytest.raises(ValueError, match="Check MZIXM column order on line 39"):
        genotype_table(sorghum, "CUL", "MZIXM048.CUL")
    # The tables of the models that run today are read as before, by the names of their header.
    for name, model in (
        ("MZCER048.CUL", "MZCER"),
        ("WHCER048.ECO", "CSCER"),
        ("SBGRO048.ECO", "CRGRO"),
    ):
        table, _, _ = genotype_table(text(name), name[-3:], name)
        assert (table["model"], table["optional"], table["pairs"]) == (model, [], [])
