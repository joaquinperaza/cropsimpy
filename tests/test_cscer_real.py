"""Unformatted REAL values from DSSAT-CSM 4.8.6.4, at the end of CER_Integrate.

The inputs are the unmodified DSSAT experiments run in mode A. Writing the state
before CER_Output converts it to a field of fixed width distinguishes changes of
arithmetic from changes of presentation.
"""

from conftest import DATA, arguments

from cropsimpy.core.simulation import simulate


def test_wheat_grain_and_canopy_mass_at_maturity():
    args = arguments(
        DATA / "ksas8101_experiment" / "KSAS8101.WHX",
        3,
        ("KSAS8101.WTH", "KSAS8201.WTH"),
        "SOIL.SOL",
        "WHCER048",
    )
    result = simulate(**args, run=3)
    day = result.daily[-1]
    assert (day["YEAR"], day["DOY"]) == (1982, 174)
    # GWAD is only 0.002 kg/ha above the boundary between 4847 and 4848.
    assert day["HWAD"] == result.summary["HWAM"] == 4847.501953125
    assert day["CWAD"] == 11483.765625
    assert day["H#AD"] == 21449.123046875
    assert day["LAID"] == 0.8003288507461548


def test_barley_n_demand_during_stem_elongation():
    args = arguments(
        DATA / "mtbo7701_experiment" / "MTBO7701.BAX",
        2,
        ("MTBO7701.WTH",),
        "IB.SOL",
        "BACER048",
    )
    result = simulate(**args, run=2)
    day = next(row for row in result.daily if row["DOY"] == 170)
    nitrogen = next(row for row in result.plant_n if row["DOY"] == 170)
    assert day["TMEAN"] == 16.400001525878906
    assert day["LAID"] == 2.2710256576538086
    assert day["CWAD"] == 2471.684326171875
    # ANDEM prints as 0.06 in PlantN.OUT.
    assert nitrogen["NDEMD"] == 0.05501582846045494
