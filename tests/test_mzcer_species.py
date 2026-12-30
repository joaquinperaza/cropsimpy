"""The species file of CERES-Maize, read as the model reads it, against DSSAT-CSM v4.8.6.4.

``MZ_GROSUB`` and ``MZ_PHENOL`` take each coefficient from the place of its line in a section
and from fixed columns, whatever the name of the line says. DSSAT-CSM ran treatment 1 of
UFGA8201 with species files whose rows are not those of the file distributed with it, and
GNU Fortran, with which it is built, read the fields of the table below.
See ``tests/data/README.md``.
"""

import math

import pytest
from conftest import DATA, INPUTS, differences, load, printed_tolerance, read_summary
from test_mzcer_nitrogen import CASES, SUMMARY_CODES

from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Species
from cropsimpy.io.genotype import _MAIZE_CODES, read_spe
from cropsimpy.io.genotype_table import real
from cropsimpy.io.out import read_out_text

CASE = CASES[0]
ROWS = DATA / "ufga8201_species_rows"
STOCK = (INPUTS / "MZCER048.SPE").read_text(encoding="latin-1").splitlines()


def at(label: str) -> int:
    """The line of the stock file with this name."""
    return next(i for i, line in enumerate(STOCK) if line.split()[:1] == [label])


def heading(name: str) -> int:
    return next(i for i, line in enumerate(STOCK) if line.startswith(name))


def replaced(label: str, text: str) -> list[str]:
    return [*STOCK[: at(label)], text, *STOCK[at(label) + 1 :]]


def without(*labels: str) -> list[str]:
    return [line for line in STOCK if line.split()[:1] not in [[label] for label in labels]]


def swapped(first: str, second: str) -> list[str]:
    lines = list(STOCK)
    lines[at(first)], lines[at(second)] = STOCK[at(second)], STOCK[at(first)]
    return lines


def species(folder, lines: list[str], name: str = "MZCER048.SPE") -> Species:
    path = folder / name
    path.write_text("\n".join(lines), encoding="latin-1", newline="")
    return read_spe(path)


def maize(coefficients: dict) -> dict:
    return {code: coefficients[code] for code in _MAIZE_CODES if code in coefficients}


def test_case_is_the_first_treatment_of_ufga8201():
    assert (CASE.folder, CASE.treatment) == ("ufga8201_trt1", 1)
    assert CASE.experiment == "UFGA8201.MZX"


def test_the_stock_file_gives_the_same_coefficients_by_position_and_by_name(tmp_path):
    by_position = read_spe(INPUTS / "MZCER048.SPE").coefficients
    # A file whose name and title say no model is read by the names of its lines.
    by_name = species(tmp_path, ["*SPECIES COEFFICIENTS", *STOCK[1:]], "OTHER.SPE").coefficients
    assert by_position == by_name
    assert len(maize(by_position)) == len(_MAIZE_CODES) == 31
    assert by_position["RLWR"] == [0.98]
    assert by_position["CO2X"] == [
        0.0,
        220.0,
        280.0,
        330.0,
        400.0,
        490.0,
        570.0,
        750.0,
        990.0,
        9999.0,
    ]


def test_the_title_of_a_renamed_file_tells_its_model(tmp_path):
    lines = swapped("RWMX", "RLWR")
    assert species(tmp_path, lines, "COPY.SPE").coefficients["RLWR"] == [0.03]
    untitled = ["*SPECIES COEFFICIENTS", *lines[1:]]
    assert species(tmp_path, untitled, "OTHER.SPE").coefficients["RLWR"] == [0.98]


# ----------------------------------------------------------------------------------------------
# Files that DSSAT-CSM runs with another result than the stock file


@pytest.fixture(scope="module", params=sorted(p.name for p in ROWS.iterdir()))
def variant_and_result(request):
    folder = ROWS / request.param
    inputs = load(DATA / CASE.folder, CASE)
    inputs["species"] = Species.from_spe(folder / "MZCER048.SPE")
    return folder, simulate(**inputs)


def test_the_variants_are_those_of_the_readme():
    assert sorted(p.name for p in ROWS.iterdir()) == [
        "file_ends", "no_point", "row_added", "rows_swapped", "value_right",
    ]  # fmt: skip


def test_the_season_of_a_variant_matches_dssat_summary(variant_and_result):
    folder, result = variant_and_result
    expected = read_summary(folder / "Summary.OUT")
    # None of them is the season of the stock file
    stock = read_summary(DATA / CASE.folder / "Summary.OUT")
    assert (expected["CWAM"], expected["HWAM"]) != (stock["CWAM"], stock["HWAM"])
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
        "rows_swapped": (3154, 1013),
        "value_right": (27, 0),
        "no_point": (4304, 1354),
        "row_added": (43, 0),
        "file_ends": (6392, 2013),
    }
    summary = result.summary
    assert (round(summary["CWAM"]), round(summary["HWAM"])) == yields[folder.name]


# ----------------------------------------------------------------------------------------------
# What each READ takes


@pytest.mark.parametrize(
    "lines, expected",
    [
        # The record of a coefficient is its place in the section, not its name
        pytest.param(swapped("RWMX", "RLWR"), {"RWMX": [0.98], "RLWR": [0.03]}, id="rows-swapped"),
        pytest.param(
            [*STOCK[: at("PORM")], "  NEWP    1.00      !A row", *STOCK[at("PORM") :]],
            {"PORM": [1.0], "RWMX": [0.05], "RLWR": [0.03], "RWUEP1": [0.98]},
            id="row-added",
        ),
        pytest.param(
            [
                STOCK[0],
                "",
                "*ROOT PARAMETERS",
                "  PORM    0.05",
                "  RWMX    0.03",
                "  RLWR    0.50",
                "  RWUEP1  1.50",
                *STOCK[1:],
            ],
            {"RLWR": [0.5]},
            id="the-first-section-of-a-name",
        ),
        # A value is what its columns hold
        pytest.param(
            replaced("PARSR", "  PARSR     0.50"), {"PARSR": [0.0]}, id="two-columns-right"
        ),
        pytest.param(replaced("RLWR", "  RLWR      0.98"), {"RLWR": [0.9]}, id="cut-by-its-field"),
        pytest.param(replaced("RLWR", "  RLWR      98"), {"RLWR": [0.098]}, id="implied-decimals"),
        pytest.param(
            replaced("SDSZ", "  SDSZ    2750"), {"SDSZ": [0.275]}, id="four-implied-decimals"
        ),
        pytest.param(
            replaced("PRFTC", "   PRFTC  6.2  16.5  33.0  44.0"),
            {"PRFTC": [6.2, 16.5, 33.0, 44.0]},
            id="one-column-right-in-its-fields",
        ),
        pytest.param(
            replaced("CO2Y", "  CO2Y   000   085   095   100   102   104   105   106   107   108"),
            {"CO2Y": [0.0, 0.85, 0.95, 1.0, 1.02, 1.04, 1.05, 1.06, 1.07, 1.08]},
            id="a-table-with-implied-decimals",
        ),
        # The end of the file leaves the last line that was read, which is read once more
        pytest.param(STOCK[: at("RLWR") + 1], {"RLWR": [0.98], "RWUEP1": [0.98]}, id="file-ends"),
        pytest.param([*STOCK[: at("RLWR") + 1], "  "], {"RWUEP1": [0.0]}, id="file-ends-in-blank"),
        pytest.param(
            [*STOCK[: at("RLWR") + 1], "! RWUEP1  1.50"],
            {"RWUEP1": [1.5]},
            id="file-ends-in-comment",
        ),
        # MZ_PHENOL takes the fifth, sixth and seventh records of the section of the seed
        pytest.param(
            without("RSGR"),
            {
                "RSGR": [5.0],
                "RSGRT": [7.0],
                "CARBOT": [21.0],
                "DSGT": [150.0],
                "DGET": [0.02],
                "SWCG": None,
            },
            id="a-row-less-in-the-seed",
        ),
        # The two coefficients of the critical N concentration go together
        pytest.param(
            [
                *replaced("CTCNP1", "  CTCNP1  1.60")[: at("CTCNP2")],
                "  CTCNP2  0.200",
                *STOCK[at("CTCNP2") + 1 :],
            ],
            {"CTCNP1": [1.6], "CTCNP2": [0.2]},
            id="both-ctcnp",
        ),
        pytest.param(
            [line for line in replaced("CTCNP1", "  CTCNP1  1.60") if "CTCNP2" not in line],
            {"CTCNP1": None, "CTCNP2": None, "RANCE": [0.022], "PORM": [0.05]},
            id="ctcnp1-alone",
        ),
        pytest.param(
            [line for line in replaced("CTCNP2", "  CTCNP2  0.200") if "CTCNP1" not in line],
            {"CTCNP1": None, "CTCNP2": None},
            id="ctcnp2-alone",
        ),
        pytest.param(
            replaced("CTCNP2", "  CTCNP2  0.000"),
            {"CTCNP1": None, "CTCNP2": None},
            id="ctcnp2-zero",
        ),
        # The third record of the stress section is read only with phosphorus
        pytest.param(
            without("FSLFP"), {"FSLFP": None, "FSLFN": [0.05], "SDSZ": [0.275]}, id="no-fslfp"
        ),
    ],
)
def test_a_coefficient_is_the_record_and_the_columns_of_its_read(tmp_path, lines, expected):
    coefficients = species(tmp_path, lines).coefficients
    assert {code: coefficients.get(code) for code in expected} == expected


@pytest.mark.parametrize(
    "lines",
    [
        pytest.param(replaced("RLWR", "  XLWR    0.98      !Root length"), id="another-name"),
        pytest.param(replaced("RLWR", "          0.98"), id="no-name"),
        pytest.param(
            [*STOCK[: at("RLWR")], "! A comment", "", "@ A header", *STOCK[at("RLWR") :]],
            id="comments-blank-lines-and-headers",
        ),
        pytest.param(
            [*STOCK[: heading("*ROOT")], "*root parameters", *STOCK[heading("*ROOT") + 1 :]],
            id="heading-in-lower-case",
        ),
        pytest.param(
            [
                *STOCK,
                "",
                "*ROOT PARAMETERS",
                "  PORM    0.50",
                "  RWMX    0.30",
                "  RLWR    0.10",
                "  RWUEP1  1.00",
            ],
            id="a-second-section-after-the-first",
        ),
        pytest.param([*STOCK, "  RLWR    0.10"], id="its-name-in-another-section"),
    ],
)
def test_rows_that_dssat_reads_as_those_of_the_stock_file(tmp_path, lines):
    assert maize(species(tmp_path, lines).coefficients) == maize(
        read_spe(INPUTS / "MZCER048.SPE").coefficients
    )


# ----------------------------------------------------------------------------------------------
# Files that stop DSSAT-CSM


@pytest.mark.parametrize(
    "lines, missing",
    [
        # The record after the last row is the heading of the next section: no number
        pytest.param(without("RWUEP1"), "RWUEP1", id="row-missing"),
        # "Input section not found"
        pytest.param(
            [*STOCK[: heading("*ROOT")], *STOCK[heading("*PLANT") :]], "PORM", id="section-missing"
        ),
        # The field of SDSZ holds "2.75E-"
        pytest.param(replaced("SDSZ", "  SDSZ  2.75E-1"), "SDSZ", id="not-a-number"),
        pytest.param(without("DSGT"), "SWCG", id="a-row-less-for-mz-phenol"),
    ],
)
def test_a_file_that_stops_dssat_lacks_the_coefficient_and_does_not_run(tmp_path, lines, missing):
    read = species(tmp_path, lines)
    assert missing not in read.coefficients
    inputs = load(DATA / CASE.folder, CASE)
    inputs["species"] = read
    with pytest.raises(ValueError, match=f"the species lacks the coefficient {missing}"):
        simulate(**inputs)


def test_a_file_without_the_row_of_phosphorus_stress_runs_without_phosphorus(tmp_path):
    inputs = load(DATA / CASE.folder, CASE)
    stock = simulate(**inputs)
    inputs = load(DATA / CASE.folder, CASE)
    inputs["species"] = species(tmp_path, without("FSLFP"))
    assert simulate(**inputs).summary == stock.summary


# ----------------------------------------------------------------------------------------------
# A field of a formatted READ


@pytest.mark.parametrize(
    "field, decimals, value",
    [
        ("  0.98", 3, 0.98),
        ("    98", 3, 0.098),
        ("      ", 3, 0.0),
        (" 1 2  ", 0, 12.0),
        (" 1 . 5", 3, 1.5),
        ("  1.  ", 3, 1.0),
        ("  -.5 ", 3, -0.5),
        ("000001", 4, 0.0001),
        ("1.5E2 ", 3, 150.0),
        ("1.5D2 ", 3, 150.0),
        ("1.5+2 ", 3, 150.0),
        (" 1.5-1", 3, 0.15),
        (" 15E1 ", 2, 1.5),
        ("1 e 2 ", 0, 100.0),
        ("   .  ", 3, 0.0),
        ("  -   ", 3, 0.0),
        (" .e5  ", 3, 0.0),
        ("   D2 ", 3, 0.0),
        ("--1   ", 0, -0.0),
        ("9E99  ", 0, 9e99),
    ],
)
def test_a_field_is_read_as_gnu_fortran_reads_it(field, decimals, value):
    read = real(field, decimals)
    assert read == value
    assert math.copysign(1.0, read) == math.copysign(1.0, value)


@pytest.mark.parametrize(
    "field",
    ["2.75E-", "1.5E  ", "1.5E+ ", " 1_0  ", " 0x10 ", "12abc ", " 1,5  ", "1..2  ", "1e2e3 ",
     "\t0.5  ", "1.5F2 ", "6E23666", "34+79723", "  nan ", "Inf   ", " -inf "],
)  # fmt: skip
def test_a_field_that_is_no_number_is_an_error_of_the_read(field):
    with pytest.raises(ValueError, match="is not a number"):
        real(field, 3)
