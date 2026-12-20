"""CROPGRO canopy records in current and legacy soybean species files."""

from conftest import INPUTS

from cropsimpy.crops.genotype import Species


def test_canopy_without_nhgt_reads_next_numeric_field(tmp_path):
    source = INPUTS / "SBGRO048.SPE"
    assert Species.from_spe(source).coefficients["NHGT"] == [0.40]

    # Legacy files end the canopy table at YHWPAR. The following !*EVAP
    # heading is a comment to CANOPY's positional reader.
    lines = source.read_text(encoding="latin-1").splitlines()
    path = tmp_path / "SBGRO048.SPE"
    path.write_text("\n".join(line for line in lines if "NHGT" not in line), encoding="latin-1")
    values = Species.from_spe(path).coefficients
    assert values["NHGT"] == values["KEP"] == [0.66]
    assert values["EORATIO"] == [1.1]
