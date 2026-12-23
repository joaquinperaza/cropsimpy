"""The coefficients of the cultivar as CROPSIM (CSCRP) gets them from DSSAT-CSM.

DSSAT-CSM does not hand the cultivar file to CROPSIM. Its input module reads twenty
coefficients by their position in the line of the cultivar (``IPVAR``, format 810), writes them
to its temporary file ``DSSAT48.INH`` with a fixed number of decimals for each position
(``OPTEMPXY2K``, format 164: 71.05 is written 71.1 and 3.245 is written 3.24), and
``CRP_SeasInit`` reads that line by the names of the header (``XREADR``). The decimals that
the temporary file drops never reach the model.

``XREADR`` does not take the cells by their columns: it takes the words of the line and gives
the n-th word to the n-th code of the header. A number that fills the six characters of its
cell has no blank before it. A missing SHWTS, -99 with two decimals, is written ``-99.00``
after the ``0.00`` of LAFR: ``0.00-99.00`` is one word and no number, LAFR becomes -99 (and
then the 0.1 of a missing LAFR, where the cultivar file has 0), with two warnings of ``CSUTS``,
and each code after it gets the cell of the next one. DSSAT-CSM v4.8.6.4 does this, and so
does cropsimpy.

The references are ``dscsm048 CSCRP048 A KSAS8101.WHX`` with the cultivar file of each case
beside the FileX (see ``tests/data/README.md``): ``decimals`` has more digits in every
coefficient below 100, ``nocoeff`` has -99 for LA1S, SHWTS, G#WTS and GWTS.
"""

from functools import cache
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, as_written
from reference.validate_soybean import difference, read_reference
from test_cscrp import RUNS, inputs
from test_cscrp_messages import text, warnings

from cropsimpy.core.control import Control
from cropsimpy.core.messages import MessageLog, collect
from cropsimpy.core.session import Session
from cropsimpy.crops.cscrp.init import cell_value, cultivar_cells
from cropsimpy.crops.genotype import Cultivar
from cropsimpy.io.observed import read_observed
from cropsimpy.io.out import read_messages

CASES = DATA / "cscrp_cultivar"
FILEX = "KSAS8101.WHX"
# The line of NEWTON in the DSSAT48.INH of each case, after the name of the cultivar
INH = {
    "decimals": (
        " US0001 400.0  71.1 214.0 190.0  50.0  20.0 130.0 370.0  25.0   0.0  1.04  75.1   0.0"
        "  95.1   2.0  0.29  0.05  3.24  22.0  30.0"
    ),
    "nocoeff": (
        " US0001 400.0  71.0 214.0 190.0  50.0  20.0 130.0 370.0  25.0   0.0  1.00  75.0   0.0"
        "  95.0 -99.0  0.25  0.00-99.00 -99.0 -99.0"
    ),
}


def cultivar(case: str) -> Cultivar:
    return Cultivar.from_cul(CASES / case / "WHCRP048.CUL", "IB0488")


@cache
def simulated(case: str):
    """The six treatments of the experiment with the cultivar file of a case, in one process."""
    observed = read_observed(INPUTS / "KSAS8101.WHA")
    daily = read_observed(INPUTS / "KSAS8101.WHT")
    session = Session("A", outputs=["Summary.OUT", "Evaluate.OUT", "WARNING.OUT"])
    runs = []
    for treatment in range(1, RUNS[FILEX] + 1):
        kw = inputs(FILEX, treatment) | {"cultivar": cultivar(case)}
        runs.extend(session.run(**kw, model="CSCRP048", observed=observed, observed_daily=daily))
    return runs


@pytest.mark.parametrize("case", INH)
def test_the_cells_are_those_of_the_temporary_file_of_dssat(case):
    cells = cultivar_cells(cultivar(case))
    assert list(cells.values()) == INH[case].split()
    assert list(cells)[:4] == ["ECO#", "P1", "P2", "P3"]


def test_the_stock_cultivar_keeps_its_values():
    stock = Cultivar.from_cul(INPUTS / "WHCRP048.CUL", "IB0488")
    cells = cultivar_cells(stock)
    assert len(cells) == 21
    for code, value in stock.coefficients.items():
        assert cell_value(cells[code]) == pytest.approx(value, abs=1e-6), code


def test_the_decimals_are_those_of_the_position_in_the_line():
    written = cultivar_cells(cultivar("decimals"))
    read = cultivar("decimals").coefficients
    # One decimal for the durations, the vernalization, the photoperiod and the grain
    assert (read["P2"], written["P2"]) == (71.05, "71.1")
    assert (read["P5"], written["P5"]) == (50.05, "50.0")  # the REAL nearest 50.05 is below it
    assert (read["G#WTS"], written["G#WTS"]) == (22.05, "22.0")
    # Two for VEFF, LAFV, LAFR and SHWTS
    assert (read["VEFF"], written["VEFF"]) == (1.045, "1.04")
    assert (read["LAFV"], written["LAFV"]) == (0.295, "0.29")
    assert (read["SHWTS"], written["SHWTS"]) == (3.245, "3.24")


def test_a_number_that_fills_its_cell_moves_the_ones_after_it():
    file = cultivar("nocoeff").coefficients
    assert (file["LAFR"], file["SHWTS"], file["G#WTS"], file["GWTS"]) == (0.0, -99, -99, -99)
    cells = cultivar_cells(cultivar("nocoeff"))
    assert cells["LAFV"] == "0.25"
    assert cells["LAFR"] == "0.00-99.00"
    assert (cells["SHWTS"], cells["G#WTS"]) == ("-99.0", "-99.0")
    assert "GWTS" not in cells  # there is no word left for the last code
    log = MessageLog(Control())
    with collect(log):
        assert cell_value(cells["LAFR"]) == -99.0
        assert cell_value(cells.get("GWTS")) == -99.0
        assert cell_value(cells["LAFV"]) == 0.25
    assert [(m.errkey, list(m.lines)) for m in log.messages] == [
        (
            "CSUTS",
            [
                f"Problem in {function} (real<-character)!",
                "Trying to convert: 0.00-99.00",
                "Returned -99. This may affect results",
            ],
        )
        for function in ("Tvrfromccde", "Tvrfromc")
    ]


@pytest.mark.parametrize("case", INH)
def test_every_value_of_the_seasons_is_the_one_of_dssat(case):
    reference = read_reference(CASES / case)
    assert sorted(reference) == [1, 2, 3, 4, 5, 6]
    compared = 0
    for number, run in enumerate(simulated(case), 1):
        for report, row in (("Summary", run.summary), ("Evaluate", run.evaluate)):
            for code, written in reference[number][report].items():
                value = row.get(code)
                assert difference(written, value, code)[0] == "match", (number, report, code)
                assert as_written(written, value), (number, report, code, written, value)
                compared += 1
    assert compared > 600


def test_the_warnings_of_the_coefficients_are_those_of_dssat(tmp_path):
    with ZipFile(CASES / "nocoeff" / "warning.zip") as archive:
        archive.extractall(tmp_path)
    expected = read_messages(tmp_path / "WARNING.OUT")
    assert {m.errkey for m in expected} >= {"CSCRP", "CSUTS"}
    for number, run in enumerate(simulated("nocoeff"), 1):
        theirs = [m for m in expected if m.run == number]
        mine = warnings(run)
        assert [(m.errkey, m.yrdoy) for m in mine] == [(m.errkey, m.yrdoy) for m in theirs]
        for a, b in zip(mine, theirs, strict=True):
            if a.errkey != "IPWTH":
                assert text(a) == text(b), (number, a.errkey, a.yrdoy)
        start = [text(m)[0] for m in mine if m.errkey in ("CSUTS", "CSCRP")][:7]
        assert start == [
            "Problem in Tvrfromccde (real<-character)!",
            "Problem in Tvrfromc (real<-character)!",
            "Initial leaf size (LA1S) missing. Set to 5 cm2.",
            "Standard shoot weight missing. Set to 1.0",
            "Grain weight missing. Set to 30.0",
            "Grain number per unit weight missing. Set to 20.0",
            "Photosynthesis method C not an option  Changed to R (RUE)",
        ]
