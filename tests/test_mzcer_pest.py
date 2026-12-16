"""Generic-Pest in CERES-Maize against DSSAT-CSM 4.8.6.4, mode A."""

import gzip

import pytest
from conftest import DATA, arguments, differences, printed_tolerance, read_summary

from cropsimpy.core.simulation import simulate
from cropsimpy.io.out import read_out_text


def _inputs(name, treatment):
    folder = DATA / (name.lower() + "_experiment")
    return arguments(folder / (name + ".MZX"), treatment, ("IUAF9901.WTH",), "MZ.SOL", "MZCER048")


def _unpack(folder, name, tmp_path):
    path = tmp_path / name
    path.write_bytes(gzip.decompress((folder / (name + ".gz")).read_bytes()))
    return path


@pytest.mark.parametrize("name", ["IUAF9902", "IUAF9903"])
@pytest.mark.parametrize("treatment", range(1, 8))
def test_daily_pest_hail_and_plant_outputs(name, treatment, tmp_path):
    folder = DATA / (name.lower() + "_experiment")
    result = simulate(**_inputs(name, treatment), run=treatment)
    for file, rows, days, columns in (
        ("Pest.OUT", result.pest, 190, 30),
        ("PlantGro.OUT", result.daily, 158, 50),
        ("PlantN.OUT", result.plant_n, 158, 17),
    ):
        reports = read_out_text(_unpack(folder, file, tmp_path))
        assert len(reports) == 7
        run, _, codes, expected = reports[treatment - 1]
        assert run == treatment
        assert len(expected) == len(rows) == days
        assert list(rows[0]) == codes
        assert len(codes) == columns
        if treatment == 1 and file == "PlantN.OUT":
            # Both controls are IUAF9901-4 without damage. Check identity on each
            # side, including the 11 RN%D rounding differences tested for IUAF9901.
            control = DATA / "iuaf9901_trt4"
            assert read_out_text(control / file)[0][2:] == (codes, expected)
            baseline = arguments(
                control / "IUAF9901.MZX", 4, ("IUAF9901.WTH",), "MZ.SOL", "MZCER048"
            )
            assert rows == simulate(**baseline).plant_n
        else:
            assert not differences(expected, rows, codes)


@pytest.mark.parametrize("treatment", range(1, 8))
def test_other_maize_damage_variables(treatment, tmp_path):
    # Exercise the seven other columns of MZCER048.PST. IPPROG in DSSAT-CSM
    # accepts at most six damage columns per FileT, hence a second run for NWPD.
    variant = "organs" if treatment <= 6 else "plants"
    folder = DATA / "iuaf9902_experiment" / variant
    result = simulate(
        **_inputs("IUAF9902", treatment),
        path_t=folder / "IUAF9902.MZT",
        run=treatment,
    )
    pest = _unpack(folder, "Pest.OUT", tmp_path)
    _, _, codes, expected = read_out_text(pest)[treatment - 1]
    assert len(result.pest) == len(expected) == 190
    assert list(result.pest[0]) == codes
    assert not differences(expected, result.pest, codes)
    summary = read_summary(_unpack(folder, "Summary.OUT", tmp_path), treatment - 1)
    compared = [code for code in summary if code in result.summary.values]
    assert len(compared) == 83
    for code in compared:
        value = summary[code]
        assert result.summary[code] == pytest.approx(float(value), abs=printed_tolerance(value)), (
            code
        )


def test_pest_output_selection_does_not_change_crop_damage():
    full = simulate(**_inputs("IUAF9902", 6))
    summary = simulate(**_inputs("IUAF9902", 6), outputs={"Summary.OUT"})
    assert not summary.pest
    assert summary.summary.values == full.summary.values
    assert full.summary["HWAM"] < simulate(**_inputs("IUAF9902", 1)).summary["HWAM"]


def test_infrequent_pest_reports_preserve_intervening_damage():
    inputs = _inputs("IUAF9902", 3)
    daily = simulate(**inputs)
    inputs["experiment"].simulation_control(1).outputs.fropt = 7
    weekly = simulate(**inputs)
    assert weekly.pest == [row for row in daily.pest if row["DAS"] % 7 == 0]
    assert weekly.pest[0]["DAP"] == 0
    assert weekly.pest[-1]["CLFM"] > 0
    assert weekly.summary["HWAM"] == daily.summary["HWAM"]


def test_too_many_coupling_columns_in_maize_filet(tmp_path):
    # PCOL in IPPROG and ROW in LINDM both have six slots.
    file_t = tmp_path / "TOOMANY.MZT"
    file_t.write_text("@TRNO DATE ALMD ALAD PLMD PLAD ASMD PSMD ARTD\n1 99220 1 1 1 1 1 1 1\n")
    with pytest.raises(ValueError, match="six"):
        simulate(**_inputs("IUAF9902", 1), path_t=file_t)
