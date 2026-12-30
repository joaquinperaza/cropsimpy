"""The cultivar and ecotype files of CERES-Maize, read as DSSAT-CSM v4.8.6.4 reads them.

``IPVAR`` takes the six coefficients of a cultivar with ``(A6,1X,A16,7X,A6,6F6.0)`` and
``MZ_PHENOL`` those of an ecotype with ``(A6,1X,A16,1X,10(1X,F5.0),6X,3(1X,F5.0))``: by the
columns of each cell, whatever the header says. DSSAT-CSM ran treatment 1 of UFGA8201 with
files whose cells are not those of the files distributed with it.
See ``tests/data/README.md``.
"""

import pytest
from conftest import DATA, INPUTS, differences, load, printed_tolerance, read_summary
from test_mzcer_nitrogen import CASES, SUMMARY_CODES

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype
from cropsimpy.io.genotype import read_cul, read_eco
from cropsimpy.io.genotype_table import genotype_table
from cropsimpy.io.out import read_out_text

CASE = CASES[0]
CELLS = DATA / "ufga8201_genotype_cells"
TITLE = "*MAIZE CULTIVAR COEFFICIENTS: MZCER048 MODEL"
HEADER = "@VAR#  VRNAME.......... EXPNO   ECO#    P1    P2    P5    G2    G3 PHINT"
HEAD = "IB0035 McCurdy 84aa         . IB0001"
STOCK = HEAD + " 259.0 1.193 947.1 924.3 8.168 43.00"
VALUES = {"P1": 259.0, "P2": 1.193, "P5": 947.1, "G2": 924.3, "G3": 8.168, "PHINT": 43.0}
ECO = (INPUTS / "MZCER048.ECO").read_text(encoding="latin-1").splitlines()
EHEAD = "IB0001 GENERIC MIDWEST1 "
ESTOCK = (
    EHEAD + "   8.0  34.0  34.0  12.5   4.0   6.0  170.   4.2  0.85   6.0    15  0.00  0.00  25.0"
)
EVALUES = {
    "TBASE": 8.0, "TOPT": 34.0, "ROPT": 34.0, "P20": 12.5, "DJTI": 4.0, "GDDE": 6.0,
    "DSGFT": 170.0, "RUE": 4.2, "KCAN": 0.85, "TSEN": 6.0, "CDAY": 15.0, "FOZ1": 0.0,
    "SFOZ1": 0.0, "OBASE": 25.0,
}  # fmt: skip
BROKEN = (
    "IB0000 BROKEN ROW          8.0  34.0  34.0   abc   4.0   6.0  170.   4.2  0.85   6.0    15"
)


def cultivar(folder, *rows, name="MZCER048.CUL", top=(TITLE, "", HEADER)):
    path = folder / name
    path.write_text("\n".join([*top, *rows]) + "\n", encoding="latin-1", newline="")
    return read_cul(path, "IB0035").coefficients


def ecotype(folder, *rows, name="MZCER048.ECO", header=True):
    lines = [line for line in ECO if not line.startswith("IB0001") and (header or line[:1] != "@")]
    at = next(i for i, line in enumerate(lines) if line.startswith("IB0002"))
    path = folder / name
    path.write_text("\n".join([*lines[:at], *rows, *lines[at:]]) + "\n", encoding="latin-1")
    return read_eco(path, "IB0001").coefficients


def test_case_is_the_first_treatment_of_ufga8201():
    assert (CASE.folder, CASE.treatment) == ("ufga8201_trt1", 1)
    inputs = load(DATA / CASE.folder, CASE)
    assert inputs["cultivar"].id == "IB0035"
    assert inputs["cultivar"].coefficients == VALUES
    assert inputs["ecotype"].id == "IB0001"
    assert inputs["ecotype"].coefficients == EVALUES
    assert ECO[next(i for i, line in enumerate(ECO) if line.startswith("IB0001"))] == ESTOCK


# ----------------------------------------------------------------------------------------------
# Files that DSSAT-CSM runs with another result than the stock files


@pytest.fixture(scope="module", params=sorted(p.name for p in CELLS.iterdir()))
def variant_and_result(request):
    folder = CELLS / request.param
    inputs = load(DATA / CASE.folder, CASE)
    if (folder / "MZCER048.CUL").is_file():
        inputs["cultivar"] = Cultivar.from_cul(folder / "MZCER048.CUL", "IB0035")
    else:
        inputs["ecotype"] = Ecotype.from_eco(folder / "MZCER048.ECO", "IB0001")
    return folder, simulate(**inputs)


def test_the_variants_are_those_of_the_readme():
    assert sorted(p.name for p in CELLS.iterdir()) == [
        "cul_blank", "cul_header", "cul_joined", "eco_right", "eco_short",
    ]  # fmt: skip


def test_the_season_of_a_variant_matches_dssat_summary(variant_and_result):
    folder, result = variant_and_result
    expected = read_summary(folder / "Summary.OUT")
    for code in SUMMARY_CODES:
        printed = expected[code]
        assert result.summary[code] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), code


@pytest.mark.parametrize("file, rows", [("PlantGro.OUT", "daily"), ("PlantN.OUT", "plant_n")])
def test_every_day_of_a_variant_matches_dssat(variant_and_result, file, rows):
    folder, result = variant_and_result
    ((_, _, codes, expected),) = read_out_text(folder / file)
    simulated = getattr(result, rows)
    assert len(simulated) == len(expected)
    assert list(simulated[0]) == codes
    found = differences(expected, simulated, codes)
    assert not found, f"{len(found)} differences:\n" + "\n".join(found[:20])


def test_the_yields_of_the_variants_are_those_of_dssat(variant_and_result):
    folder, result = variant_and_result
    yields = {
        "cul_joined": (6667, 2369),
        "cul_blank": (6419, 2195),
        "cul_header": (6557, 2293),
        "eco_right": (6355, 2200),
        "eco_short": (13486, 7593),
    }
    summary = result.summary
    assert (round(summary["CWAM"]), round(summary["HWAM"])) == yields[folder.name]
    # None of them is the season of the stock files
    stock = read_summary(DATA / CASE.folder / "Summary.OUT")
    assert (round(summary["CWAM"]), round(summary["HWAM"])) != (
        int(stock["CWAM"]),
        int(stock["HWAM"]),
    ) or folder.name == "cul_header"
    assert int(stock["CWAM"]) == 6556


# ----------------------------------------------------------------------------------------------
# The cells of a cultivar


@pytest.mark.parametrize(
    "row, expected",
    [
        pytest.param(STOCK, VALUES, id="stock"),
        # Two values without a blank between them are two cells
        pytest.param(
            HEAD + " 259.0 1.193 947.11000.0 8.168 43.00", VALUES | {"G2": 1000.0}, id="joined"
        ),
        # A blank cell is zero, and the cells after it stay where they are
        pytest.param(
            HEAD + " 259.0       947.1 924.3 8.168 43.00", VALUES | {"P2": 0.0}, id="blank"
        ),
        # Each value has its last character in the cell of the next one
        pytest.param(
            HEAD + "  259.0 1.193 947.1 924.3 8.168 43.00",
            {"P1": 259.0, "P2": 1.19, "P5": 3947.0, "G2": 1924.0, "G3": 38.16, "PHINT": 843.0},
            id="one-column-right",
        ),
        pytest.param(HEAD + "259.0 1.193 947.1 924.3 8.168 43.00", VALUES, id="one-column-left"),
        pytest.param(HEAD + "   259 1.193 947.1 924.3 8.168 43.00", VALUES, id="no-decimal-point"),
        pytest.param(STOCK + "  99.0", VALUES, id="a-seventh-value"),
        pytest.param(STOCK + " ! PHINT 99", VALUES, id="a-comment-after-the-values"),
        # DSSAT-CSM stops in its first days with this row (a division by zero)
        pytest.param(
            HEAD + " 259.0 1.193 947.1 924.3", VALUES | {"G3": 0.0, "PHINT": 0.0}, id="short-row"
        ),
    ],
)
def test_a_cultivar_is_the_cells_of_its_row(tmp_path, row, expected):
    assert cultivar(tmp_path, row) == expected


def test_the_header_of_a_cultivar_file_is_not_read(tmp_path):
    other = "@VAR#  VRNAME.......... EXPNO   ECO#    P2    P1    P5    G2    G3 PHINT"
    assert cultivar(tmp_path, STOCK, top=(TITLE, "", other)) == VALUES
    assert cultivar(tmp_path, STOCK, top=(TITLE,)) == VALUES
    assert cultivar(tmp_path, STOCK, top=()) == VALUES


def test_the_first_row_of_a_cultivar_counts(tmp_path):
    second = HEAD + " 200.0 0.300 800.0 700.0  8.50 38.90"
    assert cultivar(tmp_path, STOCK, second) == VALUES
    assert cultivar(tmp_path, second, STOCK)["P1"] == 200.0


@pytest.mark.parametrize(
    "row",
    [
        pytest.param(HEAD + " 259.0 1.193 947.1 924.3   abc 43.00", id="not-a-number"),
        # The mark of a comment is a character as any other for the READ
        pytest.param(HEAD + " 259.0 1.193 947.1 924.3 ! 8.168 43.00", id="a-comment-in-the-cells"),
        # The cell of G2 holds "9.243E"
        pytest.param(HEAD + " 259.0 1.193 947.19.243E2 8.168 43.00", id="an-exponent-cut"),
    ],
)
def test_a_cultivar_row_that_stops_dssat_is_an_error(tmp_path, row):
    with pytest.raises(ValueError, match="Check G[23] on line 4"):
        cultivar(tmp_path, row)


def test_a_cultivar_row_that_begins_with_a_blank_is_not_a_row(tmp_path):
    with pytest.raises(KeyError, match="cultivar 'IB0035' not found"):
        cultivar(tmp_path, " " + STOCK)


def test_a_file_that_names_no_model_is_read_by_its_header(tmp_path):
    other = "@VAR#  VRNAME.......... EXPNO   ECO#    P2    P1    P5    G2    G3 PHINT"
    read = cultivar(tmp_path, STOCK, name="OTHER.CUL", top=("*CULTIVARS", "", other))
    assert (read["P2"], read["P1"]) == (259.0, 1.193)


def test_the_editors_refuse_a_row_whose_values_are_not_each_in_its_cell(tmp_path):
    for row in (
        HEAD + " 259.0 1.193 947.11000.0 8.168 43.00",
        HEAD + " 259.0       947.1 924.3 8.168 43.00",
    ):
        text = f"{TITLE}\n\n{HEADER}\n{row}\n"
        with pytest.raises(ValueError, match="separate coefficients on line 4"):
            genotype_table(text, "CUL", "MZCER048.CUL")
    data, _, _ = genotype_table(f"{TITLE}\n\n{HEADER}\n{STOCK}\n", "CUL", "MZCER048.CUL")
    assert data["records"][0]["coefficients"] == VALUES
    assert data["model"] == "MZCER"


# ----------------------------------------------------------------------------------------------
# The cells of an ecotype


@pytest.mark.parametrize(
    "row, expected",
    [
        pytest.param(ESTOCK, EVALUES, id="stock"),
        # The column before each cell is skipped: the READ takes "   4."
        pytest.param(
            EHEAD
            + "   8.0  34.0  34.0  12.5   4.0   6.0  170.    4.2 0.85   6.0    15  0.00  0.00  25.0",
            EVALUES | {"RUE": 4.0},
            id="one-column-right",
        ),
        pytest.param(
            EHEAD
            + "   8.0  34.0  34.0  12.5   4.0   6.0  170.  4.2   0.85   6.0    15  0.00  0.00  25.0",
            EVALUES,
            id="one-column-left",
        ),
        pytest.param(
            EHEAD
            + "   8.0  34.0  34.0  12.5   4.0   6.0  170.     4  0.85   6.0    15  0.00  0.00  25.0",
            EVALUES | {"RUE": 4.0},
            id="no-decimal-point",
        ),
        pytest.param(
            "IB0001 GENERIC MIDWEST1 9  8.0  34.0  34.0  12.5   4.0   6.0  170.   4.2  0.85   6.0    15"
            "  0.00  0.00  25.0",
            EVALUES,
            id="a-character-before-the-first-cell",
        ),
        # A short row: the cells that it lacks are zero, but for the two with a default
        pytest.param(
            EHEAD + "   8.0  34.0  34.0  12.5   4.0   6.0  170.   4.2  0.85",
            {k: v for k, v in EVALUES.items() if k not in ("TSEN", "CDAY")} | {"OBASE": 0.0},
            id="ends-after-kcan",
        ),
        pytest.param(
            EHEAD + "   8.0  34.0  34.0  12.5   4.0   6.0  170.   4.2",
            {k: v for k, v in EVALUES.items() if k not in ("TSEN", "CDAY")}
            | {"KCAN": 0.0, "OBASE": 0.0},
            id="ends-after-rue",
        ),
        pytest.param(
            EHEAD
            + "   8.0  34.0  34.0  12.5   4.0   6.0  170.   4.2  0.85              0.00  0.00  25.0",
            {k: v for k, v in EVALUES.items() if k not in ("TSEN", "CDAY")},
            id="tsen-and-cday-blank",
        ),
        pytest.param(
            EHEAD
            + "   8.0  34.0  34.0  12.5   4.0   6.0  170.   4.2  0.85   0.0    -1  0.00  0.00  25.0",
            EVALUES | {"TSEN": 0.0, "CDAY": -1.0},
            id="tsen-zero-and-cday-negative",
        ),
    ],
)
def test_an_ecotype_is_the_cells_of_its_row(tmp_path, row, expected):
    assert ecotype(tmp_path, row) == expected


def test_the_header_of_an_ecotype_file_is_not_read(tmp_path):
    assert ecotype(tmp_path, ESTOCK, header=False) == EVALUES


def test_the_first_row_of_an_ecotype_counts(tmp_path):
    second = ESTOCK.replace("   4.2", "   2.0")
    assert ecotype(tmp_path, ESTOCK, second)["RUE"] == 4.2
    assert ecotype(tmp_path, second, ESTOCK)["RUE"] == 2.0


def test_a_row_that_cannot_be_read_before_the_ecotype_stops_dssat(tmp_path):
    with pytest.raises(ValueError, match="Check P20 on line"):
        ecotype(tmp_path, BROKEN, ESTOCK)
    # After the ecotype nothing is read
    assert ecotype(tmp_path, ESTOCK, BROKEN) == EVALUES
    # The number of cold days is not read on the way: its columns are skipped
    other = ESTOCK.replace("IB0001", "IB0000").replace("    15", "  15.0")
    assert ecotype(tmp_path, other, ESTOCK) == EVALUES


def test_a_number_of_cold_days_with_a_decimal_point_stops_dssat(tmp_path):
    with pytest.raises(ValueError, match="Check CDAY on line"):
        ecotype(tmp_path, ESTOCK.replace("    15", "  15.0"))


def test_the_defaults_of_the_cold_cells_are_those_of_mz_phenol(tmp_path):
    for row in (
        EHEAD + "   8.0  34.0  34.0  12.5   4.0   6.0  170.   4.2  0.85",
        EHEAD + "   8.0  34.0  34.0  12.5   4.0   6.0  170.   4.2  0.85   0.0    -1",
    ):
        inputs = load(DATA / CASE.folder, CASE)
        path = tmp_path / "MZCER048.ECO"
        path.write_text(row + "\n", encoding="latin-1")
        inputs["ecotype"] = Ecotype.from_eco(path, "IB0001")
        stock = read_summary(DATA / CASE.folder / "Summary.OUT")
        summary = simulate(**inputs).summary
        assert (round(summary["CWAM"]), round(summary["HWAM"])) == (
            int(stock["CWAM"]),
            int(stock["HWAM"]),
        )
