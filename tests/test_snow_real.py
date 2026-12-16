"""DSSAT-CSM 4.8.6.4, KSAS8101: January snowmelt and potential nitrogen uptake."""

from types import SimpleNamespace

from conftest import DATA, arguments

from cropsimpy.core.precision import land_precision
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.cscer import model
from cropsimpy.soil.snow import snowfall


@land_precision
def _snow_days(land):
    snow = 0.0
    days = []
    for tmax, rain in [(-6.7, 11.4), (-0.6, 0.0), (5.6, 0.0), (11.7, 0.0)]:
        snow, water = snowfall(snow, tmax, rain)
        days.append((snow, water))
    return days


def test_partial_thaw_preserves_the_real_snow_pack():
    # SNOW and WATAVL in mm, 23–26 January 1982, before the mulch intercepts water.
    assert _snow_days(SimpleNamespace(crop_code="WH")) == [
        (11.399999618530273, 0.0),
        (11.399999618530273, 0.0),
        (5.799999713897705, 5.599999904632568),
        (0.0, 5.799999713897705),
    ]


def test_meltwater_controls_nitrate_on_the_last_day_of_thaw(monkeypatch):
    # The Fortran traces for SoilNi and CER_Integrate distinguish this one-ULP
    # change in potential uptake. Actual uptake is zero because demand is zero.
    growth = model.growth
    observed = []

    def capture(state):
        growth(state)
        if state.yeardoy == 1982026:
            observed.append((state.no3left[1], state.trnu, state.andem, state.nuag))

    monkeypatch.setattr(model, "growth", capture)
    args = arguments(
        DATA / "ksas8101_experiment" / "KSAS8101.WHX",
        3,
        ("KSAS8101.WTH", "KSAS8201.WTH"),
        "SOIL.SOL",
        "WHCER048",
    )
    simulate(**args, run=3)
    assert observed == [(1.8081867694854736, 1.6583209037780762, 0.0, 0.0)]
