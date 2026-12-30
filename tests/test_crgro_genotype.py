"""Soybean genotype inputs of IPPHENOL, DSSAT-CSM 4.8.6.4."""

import pytest
from conftest import INPUTS

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.parameters import ipphenol
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species


@pytest.fixture
def evans():
    cultivar = Cultivar.from_cul(INPUTS / "SBGRO048.CUL", "IB0011")
    ecotype = Ecotype.from_eco(INPUTS / "SBGRO048.ECO", cultivar.eco)
    species = Species.from_spe(INPUTS / "SBGRO048.SPE")
    return cultivar, ecotype, species


def test_cultivar_and_ecotype_fields(evans):
    cultivar, ecotype, _ = evans
    assert cultivar.name == "EVANS (0)"
    assert cultivar.eco == ecotype.id == "SB0001"
    assert len(cultivar.coefficients) == 18
    assert cultivar.coefficients["CSDL"] == 14.10
    assert cultivar.coefficients["SDLIP"] == 0.205
    # MG and TM share the width of a coefficient. Three blank fields precede FOZ1.
    assert ecotype.coefficients["MG"] == 0
    assert ecotype.coefficients["TM"] == 1
    assert ecotype.coefficients["THVAR"] == 0
    assert ecotype.coefficients["OBASE"] == 25
    assert "XMAGE" not in ecotype.coefficients


def test_missing_soybean_ecotype_uses_default():
    cultivar = Cultivar.from_cul(INPUTS / "SBGRO048.CUL", "RB0002")
    assert cultivar.eco == "SB0777"
    ecotype = Ecotype.from_eco(INPUTS / "SBGRO048.ECO", cultivar.eco)
    assert ecotype.id == "DFAULT"
    assert ecotype.coefficients["R1PPO"] == 0.504


def test_soybean_species_response_curves_survive_json(evans):
    _, _, species = evans
    assert species.coefficients["TB"] == [7, 6, -15]
    assert species.coefficients["SSKC"] == [0.5]
    assert species.selectors["DLTYP"][3:5] == ["INL", "INL"]
    assert species.selectors["CTMP"][10] == "NON"
    assert Species.from_json(species.to_json()) == species


def test_ipphenol_uses_the_stage_order_and_all_three_genotype_levels(evans):
    # CLMO8501, cultivar EVANS and its SB0001 ecotype.
    p = ipphenol(*evans, sdepth=4.0)
    assert p.phthrs[1:14] == pytest.approx(
        [2.2, 6, 0, 5, 11.8, 7.8, 7.8, 13.8, 10.5, 30, 12, 26, 26]
    )
    assert p.cldvar == pytest.approx(19.947953)
    assert p.csdvrr == pytest.approx(13.911)
    assert p.cldvrr == pytest.approx(19.758953)
    assert p.nprior[1:14] == [1, 2, 2, 4, 5, 6, 6, 6, 9, 9, 11, 6, 6]
    assert p.tselc[1:14] == [1, 1, 1, 2, 2, 2, 2, 2, 3, 3, 1, 2, 2]
    assert p.wsenp[10] == single(0.7)
    assert p.nsenp[10] == single(0.4)
    assert p.psenp[10] == 0
    assert p.ctmp[11] == p.dltyp[11] == "NON"


@pytest.mark.parametrize("slope,limit", [(0.0, 1000014.125), (-0.25, 10.10)])
def test_photoperiod_slope_and_input_rounding(evans, slope, limit):
    cultivar, _, _ = evans
    cultivar.coefficients.update({"PPSEN": slope, "CSDL": 14.104, "EM-FL": 4.8})
    p = ipphenol(*evans, sdepth=3.74)
    assert p.sdepth == single(3.7)
    assert p.csdvar == single(14.10)
    assert p.cldvar == single(limit)
    assert p.phthrs[5] == 0.0
    assert cultivar.coefficients["CSDL"] == 14.104


def test_incomplete_species_phase_table_is_an_error(tmp_path):
    text = (INPUTS / "SBGRO048.SPE").read_text(encoding="latin-1")
    path = tmp_path / "soybean.SPE"
    path.write_text(text.replace(" 13  6  INL", " 12  6  INL"), encoding="latin-1")
    with pytest.raises(ValueError, match="each phase"):
        Species.from_spe(path)


def test_legacy_soybean_canopy_reads_the_next_numeric_record(tmp_path):
    text = (INPUTS / "SBGRO048.SPE").read_text(encoding="latin-1")
    path = tmp_path / "legacy.SPE"
    original = Species.from_spe(INPUTS / "SBGRO048.SPE")
    assert original.coefficients["NHGT"] == [0.4]
    path.write_text(
        "\n".join(line for line in text.splitlines() if "NHGT" not in line),
        encoding="latin-1",
    )
    legacy = Species.from_spe(path)
    assert legacy.coefficients["NHGT"] == legacy.coefficients["KEP"] == [0.66]
    assert legacy.coefficients["EORATIO"] == [1.1]


def test_ipphenol_positions_blanks_and_comments(tmp_path):
    """IPPHENOL format 3100 uses 1X,F5.0, including for PM06 and R1PPO."""
    catalog = (INPUTS / "COGRO048.ECO").read_text(encoding="latin-1")
    line = next(row for row in catalog.splitlines() if row.startswith("CO0005"))
    # C255 columns 37:42 have a skipped digit, 61:66 and 109:114 are blank.
    changed = line[:36] + "12.345" + line[42:60] + " " * 6 + line[66:108] + " " * 6 + line[114:]
    path = tmp_path / "edited.ECO"
    text = catalog.replace(line, changed.rstrip().ljust(162) + " ! calibrated")
    path.write_text(text.replace("PL-EM EM-V1", "EM-V1 PL-EM"), encoding="latin-1")
    values = Ecotype.from_eco(path, "CO0005").coefficients
    assert values["PL-EM"] == 2.345
    assert values["EM-V1"] == 4
    assert values["PM06"] == values["R1PPO"] == 0
    assert values["PCTLT"] == 40
    assert "XMAGE" not in values


def test_a_comment_in_the_columns_of_an_ecotype_stops_as_in_dssat(tmp_path):
    """IGNORE knows a comment by the ``!`` of the first column only.

    DSSAT-CSM ran GACM0401 with ``! calibrated`` after the row of CO0005, which ends at the column
    132. At the column 134 (XFPHT and XFINT are read there) and at 146 (the ozone) it stops with the
    error 5010; at 164 nothing is read, and the results are those of the row without the comment.
    """
    catalog = (INPUTS / "COGRO048.ECO").read_text(encoding="latin-1")
    line = next(row for row in catalog.splitlines() if row.startswith("CO0005")).rstrip()
    path = tmp_path / "COGRO048.ECO"
    for last in (132, 144):
        text = catalog.replace(line, line.ljust(last) + " ! calibrated")
        path.write_text(text, encoding="latin-1")
        with pytest.raises(ValueError, match="Check .* on line"):
            Ecotype.from_eco(path, "CO0005")
    text = catalog.replace(line, line.ljust(162) + " ! calibrated")
    path.write_text(text, encoding="latin-1")
    stock = Ecotype.from_eco(INPUTS / "COGRO048.ECO", "CO0005")
    assert Ecotype.from_eco(path, "CO0005").coefficients == stock.coefficients


def test_the_coefficients_of_the_ozone_are_read_at_their_columns(tmp_path):
    """IPPLNT reads them with (A6,138X,3F6.0): the headers of most crops do not list them."""
    for crop, ecotype in (("CH", "KABULI"), ("CO", "CO0005")):
        catalog = (INPUTS / f"{crop}GRO048.ECO").read_text(encoding="latin-1")
        rows = [
            row.rstrip().ljust(144) + "  0.35  0.21  31.5" if row[:6].strip() == ecotype else row
            for row in catalog.splitlines()
        ]
        path = tmp_path / f"{crop}GRO048.ECO"
        path.write_text("\n".join(rows), encoding="latin-1")
        stock = Ecotype.from_eco(INPUTS / path.name, ecotype).coefficients
        values = Ecotype.from_eco(path, ecotype).coefficients
        assert values == stock | {"FOZ1": 0.35, "SFOZ1": 0.21, "OBASE": 31.5}


def test_cropgro_reads_short_ids_embedded_blanks_and_legacy_headers():
    assert Ecotype.from_eco(INPUTS / "CHGRO048.ECO", "DESI").id == "DESI"
    eco = Ecotype.from_eco(INPUTS / "AMGRO048.ECO", "DFAULT").coefficients
    assert "THVAR" in eco and "LNGSH" in eco
    assert Cultivar.from_cul(INPUTS / "BGGRO048.CUL", "BG0001").coefficients["FL-SD"] == 20.5
    assert Cultivar.from_cul(INPUTS / "FXGRO048.CUL", "FX0001").coefficients["SIZLF"] == 890.6
