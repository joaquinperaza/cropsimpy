"""Season-end nitrogen in CROPGRO soybean, as printed by DSSAT 4.8.6.4."""

import pytest

from cropsimpy.core.outputs import OutputSwitches
from cropsimpy.crops.crgro.n_balance import plant_n_balance
from cropsimpy.crops.crgro.state import State

# Inputs at the entry to PlantNBal.for in g N/m2, before the conversions to kg N/ha.
FIELDS = [
    "seedni",
    "tnleak",
    "wtnfx",
    "wtnla",
    "wtnlf",
    "wtnlo",
    "wtnna",
    "wtnno",
    "wtnnod",
    "wtnra",
    "wtnro",
    "wtnrt",
    "wtnsa",
    "wtnsd",
    "wtnsda",
    "wtnsdo",
    "wtnsh",
    "wtnsha",
    "wtnsho",
    "wtnso",
    "wtnst",
    "wtnup",
]


@pytest.mark.parametrize(
    ("inputs", "report"),
    [
        pytest.param(
            "0.221324399 0.264553338 20.4815102 2.93157268 0.144887418 2.78668618 "
            "0.981911838 0.499491304 0.482420534 1.37313485 0.766627133 0.606507838 "
            "1.18786132 15.1425076 15.1425076 0.00000000 1.51272047 3.17455482 "
            "1.66183436 0.489888221 0.697973073 4.35523367",
            "1.45 27.87 29.32 6.98 4.90 11.88 15.13 16.62 31.75 151.43 0.00 151.43 "
            "6.07 7.67 13.73 4.82 4.99 9.82 185.87 62.05 247.92 2.65 250.56 "
            "2.21 204.82 43.55 250.58",
            id="CLMO8501-1",
        ),
        pytest.param(
            "0.243983984 1.01528978 27.4496498 4.00646782 0.143736169 3.86273050 "
            "0.740352273 0.586865902 0.153486341 1.83138454 1.40347135 0.427913606 "
            "2.17062187 17.2003822 17.2003822 0.00000000 1.20106745 2.24658847 "
            "1.04552054 0.684441090 1.48618162 1.52574778",
            "1.44 38.63 40.06 14.86 6.84 21.71 12.01 10.46 22.47 172.00 0.00 172.00 "
            "4.28 14.03 18.31 1.53 5.87 7.40 206.13 75.83 281.96 10.15 292.11 "
            "2.44 274.50 15.26 292.19",
            id="UFGA7802-1",
        ),
    ],
)
def test_plant_n_balance(inputs, report):
    state = State(iswnit="Y", **dict(zip(FIELDS, map(float, inputs.split()), strict=True)))
    balance = plant_n_balance(state)
    assert [f"{value:.2f}" for value in balance.values()] == report.split()
    assert balance["N_OUTPUT"] != balance["N_INPUT"]


def test_output_switches():
    assert plant_n_balance(State(iswnit="N")) == {}
    state = State(iswnit="Y")
    assert plant_n_balance(state, switches=OutputSwitches(idetn="N", idetl="Y")) == {}
    for idetl in ("N", "0"):
        assert plant_n_balance(state, switches=OutputSwitches(idetl=idetl)) == {}
    assert plant_n_balance(state, switches=OutputSwitches(idetl="Y")) != {}
