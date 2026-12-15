"""Seasonal OPHARV evaluation and the FileA measurements it compares with the model."""

from datetime import date

from conftest import DATA

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.evaluate import evaluate, read_filea
from cropsimpy.crops.crgro.state import State


def test_clmo8501_evaluate_record():
    # OPHARV inputs for treatment 1 of CLMO8501, DSSAT-CSM 4.8.6.4 at SEASEND.
    s = State(
        yrsim=1985140,
        yrplt=1985140,
        yremrg=1985150,
        yrnr1=1985192,
        yrnr3=1985206,
        yrnr5=1985216,
        yrnr7=1985254,
        mdate=1985266,
        sdwt=single(249.501953),
        podwt=single(354.795197),
        canwaa=single(61.5652199),
        topwt=single(456.675934),
        seedno=single(1609.62598),
        podno=single(731.648193),
        laimx=single(3.01625752),
        vstage=single(14.2849398),
        canht=single(0.741182864),
        cannaa=single(2.40037060),
        wtncan=single(17.4980888),
        wtnst=single(0.697973073),
        wtnsd=single(15.1425076),
        pcnsd=single(6.06909370),
        pclsd=single(17.9969120),
    )
    rows = read_filea(DATA / "soybean" / "CLMO8501" / "CLMO8501.SBA")
    result = evaluate(s, rows, 1)
    record = result.record(1, "CLMO8501SB", 1, 1)
    expected = (
        "10 -99 52 48 66 68 76 77 114 126 126 -99 2495 2271. -99.000 -99 -99 -99 "
        "3548 3172 616 -99 4567 4811 2070 -99 1610 -99 0.1550 -99 2.20 -99 "
        "0.546 0.472 70.32 71.60 3.02 4.88 14.28 13.9 0.74 -99 24 -99 175 -99 "
        "7 -99 151 -99 6.07 -99 18.00 -99"
    )
    assert record["TEXT"] == "   1 CLMO8501SB     1  1 SB" + "".join(
        field.rjust(8) for field in expected.split()
    )
    assert len(record["HEADER"]) == len(record["TEXT"])
    assert record["BWAMS"] == 2070
    assert record["GL%MS"] == 18.0
    assert record["HIAMM"] == 0.472
    assert result.descrip[4] == "First seed day (dap)"


def test_reada_aliases_dates_and_switches():
    # A day of year alone can refer to the year following the start of a season.
    s = State(yrsim=1999330, yrplt=1999340, yremrg=1999340, yrnr1=2000005)
    observed = [
        {"TRNO": 1, "HWAH": 1000},
        {
            "TRNO": 2,
            "HWAH": 2100.0,
            "BWAH": 850,
            "CWAH": 2950,
            "ADAT": date(2000, 1, 5),
            "R5AT": "033",
            "HDAT": 2000098,
            "GN%M": None,
        },
    ]
    record = evaluate(s, observed, 2).record(1, "TEST9901SB", 2, 0)
    assert record["EDAPS"] == -99
    assert record["ADAPS"] == record["ADAPM"] == 30
    assert record["PDFPM"] == 58
    assert record["R8APM"] == 123
    assert record["HWAMM"] == 2100
    assert record["BWAMM"] == 850
    assert record["CWAMM"] == 2950
    assert record["GN%MM"] == -99
    for settings in ({"iplti": "A"}, {"isens": 1}):
        result = evaluate(s, observed, 2, **settings)
        assert result.measured[1:7] == ["     -99"] * 6
        assert result.measured[7] == "    2100"


def test_missing_filea_and_no_pods():
    result = evaluate(State(yrsim=2001100, yrplt=2001111))
    assert result.measured[1:] == ["     -99"] * 27
    assert result.simulated[1:7] == ["     -99"] * 6
    assert result.simulated[15:19] == ["  0.0000", "    0.00", "   0.000", "    0.00"]
