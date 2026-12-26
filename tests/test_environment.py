"""Soil layers, snow, day length and CO2, checked against what DSSAT-CSM reports."""

import pytest
from conftest import DATA, differences

from cropsimpy.io.out import OutputTable, read_out, read_out_text
from cropsimpy.soil.layers import MISSING, lmatch, model_depths
from cropsimpy.soil.snow import snowfall
from cropsimpy.weather.co2 import standard_co2
from cropsimpy.weather.solar import daylen, twilight

POTENTIAL = DATA / "ksas8101_potential"
KSAS_LATITUDE = 37.18


def test_model_layers_follow_the_profile_with_thin_top_layers():
    profile = [15, 30, 60, 90, 120, 150, 180]
    assert model_depths(profile) == [5, 15, 30, 45, 60, 90, 120, 150, 180]
    assert model_depths(profile, "3") == profile
    assert model_depths(profile, "1") == [5, 15, 30, 45, 60, 90, 120, 150, 180]


def test_a_profile_that_makes_more_layers_than_the_model_has_stops_the_run():
    # DSSAT-CSM: "Index '21' of dimension 1 of array 'ds' above upper bound of 20"
    profile = [5, 15, *range(25, 200, 10)]
    assert len(model_depths(profile, "3")) == 20
    with pytest.raises(ValueError, match="the profile makes 21 layers of the model"):
        model_depths([*profile, 205], "3")


def test_fixed_layers_even_out_a_thin_last_layer():
    assert model_depths([20, 100], "1") == [5, 15, 30, 45, 60, 80, 100]


def test_lmatch_takes_the_depth_weighted_mean():
    assert lmatch([10, 30], [1.0, 3.0], [20, 30]) == [2.0, 3.0]
    assert lmatch([10, 30], [MISSING, 3.0], [20, 30]) == [MISSING, 3.0]


@pytest.mark.parametrize(
    ("snow", "tmax", "rain", "expected"),
    [
        (0.0, 5.0, 3.0, (0.0, 3.0)),  # Rain on bare ground
        (0.0, 0.0, 4.0, (4.0, 0.0)),  # Precipitation falls as snow
        (4.0, 3.0, 0.0, (1.0, 3.0)),  # Part of the snow melts
        (1.0, 10.0, 2.0, (0.0, 3.0)),  # All of it melts, plus rain
        (4.0, -5.0, 0.0, (4.0, 0.0)),  # Snow stays
    ],
)
def test_snowfall(snow, tmax, rain, expected):
    assert snowfall(snow, tmax, rain) == pytest.approx(expected)


def test_day_length_and_co2_match_dssat_weather_output():
    ((_, _, _, expected),) = read_out_text(POTENTIAL / "Weather.OUT")
    co2 = standard_co2()
    simulated = [
        {
            "DAYLD": daylen(int(row["DOY"]), KSAS_LATITUDE),
            "TWLD": twilight(int(row["DOY"]), KSAS_LATITUDE),
            "CO2D": co2.on(int(row["YEAR"]) * 1000 + int(row["DOY"])),
        }
        for row in expected
    ]
    assert len(expected) > 250
    assert not differences(expected, simulated, ["DAYLD", "TWLD", "CO2D"])


def test_co2_before_the_first_record_is_the_first_record():
    assert standard_co2().on(1900001) == standard_co2().values[0]


def test_daily_output_file_is_read_as_one_table_per_run():
    (table,) = read_out(POTENTIAL / "PlantGro.OUT")
    assert table.run == 1
    assert table.columns[:4] == ["YEAR", "DOY", "DAS", "DAP"]
    assert len(table.rows) == 251
    assert table.column("CWAD")[-1] == 11908
    assert OutputTable.from_json(table.to_json()) == table
