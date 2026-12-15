from dataclasses import fields
from pathlib import Path

import pytest

from cropsimpy.io.sol import read_sol_ids
from cropsimpy.soil import Soil, SoilLayer

SOL = Path(__file__).parent / "data" / "inputs" / "SOIL.SOL"
IDS = ["IBWH980018", "IBWH980019", "IBWH980020"]


def test_ids_are_listed_in_file_order():
    assert read_sol_ids(SOL) == IDS


def test_profile_header():
    soil = Soil.from_sol(SOL, "IBWH980018")

    assert soil.id == "IBWH980018"
    assert soil.source == "SCS"
    assert soil.depth == 180.0
    assert soil.description == "Haynie Silt Loam"
    assert soil.site == "Manhattan"
    assert soil.country == "USA"
    assert soil.family == "Coarse-silty, mixed,calcareous,mesic Typ Udifluven"
    assert (soil.salb, soil.slu1, soil.sldr, soil.slro) == (0.14, 5.0, 0.6, 60.0)
    assert (soil.slnf, soil.slpf) == (1.0, 1.0)
    assert (soil.smhb, soil.smpx, soil.smke) == ("IB001", "IB001", "IB001")


def test_second_profile_is_read_from_its_own_block():
    soil = Soil.from_sol(SOL, "IBWH980019")

    assert (soil.source, soil.depth, soil.description) == ("Swift", 150.0, "Wood Mountain Loam")
    assert (soil.site, soil.country) == ("Swift_Curr", "Canada")
    assert soil.family == "Orthic Brown Chernozem"
    assert (soil.salb, soil.slu1, soil.sldr) == (0.12, 8.0, 0.5)
    assert [layer.slb for layer in soil.layers] == [5, 15, 30, 45, 60, 75, 90, 120, 150]


def test_layers():
    layers = Soil.from_sol(SOL, "IBWH980018").layers

    assert [layer.slb for layer in layers] == [15, 30, 60, 90, 120, 150, 180]
    assert layers[0] == SoilLayer(
        slb=15.0, slll=0.072, sdul=0.225, ssat=0.275, srgf=1.0, sbdm=1.15, sloc=0.61
    )
    assert layers[-1] == SoilLayer(
        slb=180.0, slll=0.032, sdul=0.087, ssat=0.137, srgf=0.01, sbdm=1.31, sloc=0.2
    )


def test_missing_values_are_none():
    soil = Soil.from_sol(SOL, "IBWH980018")

    assert soil.texture is None
    assert soil.lat is None and soil.long is None
    assert soil.scom is None
    present = {"slb", "slll", "sdul", "ssat", "srgf", "sbdm", "sloc"}
    for layer in soil.layers:
        for field in fields(layer):
            assert (getattr(layer, field.name) is None) == (field.name not in present)


def test_unknown_id_raises_key_error():
    with pytest.raises(KeyError):
        Soil.from_sol(SOL, "XXXX000000")


@pytest.mark.parametrize("soil_id", IDS)
def test_sol_round_trip(soil_id, tmp_path):
    soil = Soil.from_sol(SOL, soil_id)

    text = soil.to_sol(tmp_path / "ROUND.SOL")

    assert (tmp_path / "ROUND.SOL").read_text(encoding="utf-8") == text
    assert read_sol_ids(tmp_path / "ROUND.SOL") == [soil_id]
    assert Soil.from_sol(tmp_path / "ROUND.SOL", soil_id) == soil


def test_sol_keeps_the_layout_of_dssat():
    lines = Soil.from_sol(SOL, "IBWH980018").to_sol().splitlines()

    original = SOL.read_text(encoding="utf-8").splitlines()
    assert lines[:4] == original[4:8]  # profile line, site header, site line, first header
    assert lines[4] == "   -99  0.14     5   0.6    60     1     1 IB001 IB001 IB001"
    assert lines[5] == original[9]
    assert lines[6] == "    15   -99 0.072 0.225 0.275  1.00   -99  1.15  0.61" + "   -99" * 8
    assert len(lines) == 13  # no second tier: the profile has no data for it


def test_sol_round_trip_of_values_that_do_not_fit_the_usual_columns(tmp_path):
    soil = Soil(
        id="PYCS260001",
        source="cropsimpy",
        texture="SICL",
        depth=42.5,
        description="Río Negro: " + "0123456789" * 4,  # 52 bytes, two more than DSSAT reads
        site="Young",
        country="Uruguay",
        lat=-32.6834,
        long=-57.65,
        family="Typic Argiudoll",
        scom="BN",
        salb=0.13,
        slro=73.0,
        layers=[
            SoilLayer(slb=5.0, slmh="A1", slll=0.123456, ssks=0.0001, slpx=12.5, slca=8.0),
            SoilLayer(slb=42.5, slmh="Bt", slll=0.2, ssks=12345.5, caco3=0.25),
        ],
    )

    text = soil.to_sol(tmp_path / "PY.SOL")

    soil.description = "Río Negro: " + "0123456789" * 3 + "01234567"
    assert Soil.from_sol(tmp_path / "PY.SOL", "PYCS260001") == soil
    assert text.splitlines()[0].startswith("*PYCS260001  cropsimpy   SICL   42.5 Río Negro")
    assert text.splitlines()[2].startswith(" Young       Uruguay     -32.6834  -57.650 Typic")


def test_tables_are_read_by_the_position_of_their_headers(tmp_path):
    path = tmp_path / "ODD.SOL"
    path.write_text(
        "*SOILS: a file with what DSSAT tolerates\n"
        "! a comment\n"
        "*PYCS260002  Source      -99    30.5 Short profile\n"
        "@SITE        COUNTRY          LAT     LONG SCS Family\n"
        " Paso de los Toros        -32.810  -56.510 Fine, smectitic, thermic\n"
        "@ SCOM  SALB  SLU1  SLDR  SLRO  SLNF  SLPF  SMHB  SMPX  SMKE  ! SLNF\n"
        "    BN  0.13   6.0  0.40  73.0  1.00  0.90 SA001 SA002 SA003  0.50\n"
        "\n"
        "@  SLB SLMH   SLLL  SDUL  SSAT  SRGF.      SSKS\n"
        "    10 A     0.100 0.200 0.300 1.000  0.0123456\n"
        "! a comment between two rows\n"
        "  30.5 B     0.150 0.250 0.350 0.500        -99\n"
        "@  SLB  SLPX  CACO3\n"
        "    10  12.5    0.2\n"
        "  30.5   -99    -99\n",
        encoding="utf-8",
    )

    soil = Soil.from_sol(path, "PYCS260002")

    assert read_sol_ids(path) == ["PYCS260002"]
    assert (soil.site, soil.country) == ("Paso de los", "Toros")  # fixed columns, as in DSSAT
    assert (soil.lat, soil.long, soil.depth) == (-32.81, -56.51, 30.5)
    assert (soil.scom, soil.slnf, soil.slpf, soil.smke) == ("BN", 1.0, 0.9, "SA003")
    assert soil.layers == [
        SoilLayer(10.0, "A", 0.1, 0.2, 0.3, 1.0, 0.0123456, slpx=12.5, caco3=0.2),
        SoilLayer(30.5, "B", 0.15, 0.25, 0.35, 0.5),
    ]


def test_numbers_off_their_columns_and_tiers_of_different_length(tmp_path):
    path = tmp_path / "ODD.SOL"
    path.write_text(
        "*Soils: depth and latitude are one column to the right of DSSAT's FORMAT\n"
        "*PYCS260003  Source      SIL      120  Deep soil\n"
        "@SITE        COUNTRY          LAT     LONG SCS FAMILY\n"
        " Tacuarembo  Uruguay       -31.714  -55.98 -99\n"
        "@ SCOM  SALB  SLU1  SLDR  SLRO  SLNF  SLPF  SMHB  SMPX  SMKE\n"
        "   -99  0.13   6.0  0.40  73.0  1.00  1.00   -99   -99   -99\n"
        "@  SLB  SLMH  SLLL\n"
        "    20   -99 0.100\n"
        "    60   -99 0.150\n"
        "   120   -99 0.200\n"
        "@  SLB  SLPX\n"
        "    30   5.0\n"
        "    90   2.0\n",
        encoding="utf-8",
    )

    soil = Soil.from_sol(path, "PYCS260003")

    assert read_sol_ids(path) == ["PYCS260003"]
    assert (soil.texture, soil.depth, soil.description) == ("SIL", 120.0, "Deep soil")
    assert (soil.lat, soil.long, soil.family) == (-31.714, -55.98, None)
    # As in DSSAT, the last tier gives the layers their depth and their number.
    assert soil.layers == [
        SoilLayer(slb=30.0, slll=0.1, slpx=5.0),
        SoilLayer(slb=90.0, slll=0.15, slpx=2.0),
    ]


def test_json_round_trip(tmp_path):
    soil = Soil.from_sol(SOL, "IBWH980019")

    assert Soil.from_json(soil.to_json()) == soil
    soil.to_json(tmp_path / "soil.json")
    assert Soil.from_json(tmp_path / "soil.json") == soil
    assert soil.to_dict()["layers"][0]["slll"] == 0.096
    assert soil.to_dict()["layers"][0]["slmh"] is None
