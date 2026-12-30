"""Every damage type and coupling point of the pest module against DSSAT-CSM 4.8.6.4.

The reference runs are variants of a soybean and a maize experiment with individual and
simultaneous pests (`tests/reference/pest_variants.py` writes their inputs): `tests/data/README.md`
says how DSSAT-CSM ran them. Every value of ``Pest.OUT``, ``PlantGro.OUT``, ``PlantN.OUT``,
``PlantC.OUT`` (CROPGRO) and ``Summary.OUT`` must agree at the printed precision.
"""

import gzip
import tempfile
from datetime import timedelta
from functools import cache
from pathlib import Path

import pytest
from conftest import DATA, INPUTS, arguments, differences, printed_tolerance, read_summary
from test_crgro_seasons import genotype, soil, weather

from cropsimpy.core.dates import from_yrdoy, to_yrdoy
from cropsimpy.core.fortran import f_fmt, nint
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.pest import ipparm, ipprog, pest_file
from cropsimpy.io.out import read_out_text
from cropsimpy.management import Experiment

SOYBEAN = DATA / "pest_soybean"
MAIZE = DATA / "pest_maize"
SOYBEAN_VARIANTS = [
    "standard_1",
    "standard_2",
    "standard_3",
    "canopy",
    "absolute_1",
    "absolute_2",
    "absolute_3",
    "absolute_4",
    "percent_1",
    "percent_2",
    "percent_3",
    "percent_4",
    "preference_1",
    "preference_2",
    "layout",
]
MAIZE_VARIANTS = ["added_1", "added_2", "added_3", "added_4", "added_5"]
FILES = {
    "Pest.OUT": "pest",
    "PlantGro.OUT": "daily",
    "PlantN.OUT": "plant_n",
    "PlantC.OUT": "plant_c",
    "PlantP.OUT": "plant_p",
}
_UNPACKED = tempfile.TemporaryDirectory()


@cache
def _unpack(path: Path) -> Path:
    """Return a file with the content of a gzip file of the reference runs."""
    target = Path(_UNPACKED.name) / "-".join(path.parts[-3:]).removesuffix(".gz")
    target.write_bytes(gzip.decompress(path.read_bytes()))
    return target


@cache
def _reports(path: Path):
    return read_out_text(_unpack(path))


def _soybean(treatment: int, file_t: Path) -> dict:
    # The experiment of the variants, but for those that have one of their own
    own = file_t.with_suffix(".SBX")
    experiment = Experiment.from_filex(own if own.is_file() else SOYBEAN / "UFGA7802.SBX")
    level = experiment.treatment(treatment)
    controls = experiment.simulation_control(level.sm)
    field = experiment.field(level.fl)
    cultivar, ecotype, species = genotype(experiment.cultivar(level.cu).ingeno)
    return {
        "experiment": experiment,
        "treatment": treatment,
        "soil": soil(field.id_soil),
        "weather": weather(field.wsta, controls.general.sdate.year),
        "cultivar": cultivar,
        "ecotype": ecotype,
        "species": species,
        "path_t": file_t,
    }


def _maize(treatment: int, file_t: Path | None = None) -> dict:
    inputs = arguments(
        DATA / "iuaf9902_experiment" / "IUAF9902.MZX",
        treatment,
        ("IUAF9901.WTH",),
        "MZ.SOL",
        "MZCER048",
    )
    if file_t is not None:
        inputs["path_t"] = file_t
    return inputs


# Field widths and decimals for overflows in Opgrow, MZ_OPGROW and MZ_OPNIT.
OVERFLOW_FORMATS = {
    ("PlantC.OUT", "GC%D"): (7, 4),
    ("PlantGro.OUT", "LN%D"): (6, 2),
    ("PlantN.OUT", "VN%D"): (6, 2),
    ("PlantN.OUT", "LN%D"): (6, 1),
    ("PlantN.OUT", "SN%D"): (6, 2),
}


def _printed(value: float, text: str) -> float:
    """Round as in the DSSAT reports. Integer counts and masses use NINT."""
    if "." not in text:
        return nint(value)
    return round(value, len(text.partition(".")[2]))


def _compare(folder: Path, treatment: int, result) -> int:
    """Compare the daily files and the summary of a run and return the number of values."""
    compared = 0
    for file, attribute in FILES.items():
        if not (folder / (file + ".gz")).exists():
            continue
        run, _, codes, expected = _reports(folder / (file + ".gz"))[treatment - 1]
        rows = getattr(result, attribute)
        assert run == treatment
        assert len(rows) == len(expected), file
        assert list(rows[0]) == codes, file
        for day, (reference, row) in enumerate(zip(expected, rows, strict=True), 1):
            for code in codes:
                text = reference[code]
                if text.startswith("*"):
                    assert f_fmt(row[code], *OVERFLOW_FORMATS[file, code]) == text, (
                        file,
                        day,
                        code,
                    )
                else:
                    assert _printed(row[code], text) == float(text), (
                        file,
                        day,
                        code,
                        row[code],
                        text,
                    )
                compared += 1
    summary = read_summary(_unpack(folder / "Summary.OUT.gz"), treatment - 1)
    assert int(summary["TRNO"]) == treatment
    codes = [code for code in summary if code in result.summary.values]
    assert len(codes) >= 83
    for code in codes:
        value = summary[code]
        try:
            number = float(value)
        except ValueError:
            continue
        assert _printed(result.summary[code], value) == number, (code, result.summary[code], value)
        compared += 1
    return compared


def _stops_the_day_after(pest_out: Path, error: BaseException) -> None:
    """Check that an error names the day after the last line DSSAT wrote before it stopped."""
    last = _reports(pest_out)[0][3][-1]
    day = from_yrdoy(int(last["YEAR"]) * 1000 + int(last["DOY"])) + timedelta(days=1)
    assert str(error).endswith(f"on day {to_yrdoy(day)}")


@pytest.mark.parametrize("treatment", range(1, 8))
@pytest.mark.parametrize("variant", SOYBEAN_VARIANTS)
def test_soybean_pests(variant, treatment):
    folder = SOYBEAN / variant
    inputs = _soybean(treatment, folder / "UFGA7802.SBT")
    if (variant, treatment) == ("absolute_4", 7):
        # Its six pests together: two of them leave a cohort of small shells without mass, by
        # which SEEDDM divides. DSSAT-CSM stops with a floating point exception (SIGFPE):
        # Summary.OUT has six runs. Pest_7.OUT is that of the treatment run on its own.
        with pytest.raises(IndexError):
            read_summary(_unpack(folder / "Summary.OUT.gz"), 6)
        with pytest.raises(FloatingPointError, match="SEEDDM") as stop:
            simulate(**inputs, run=treatment)
        _stops_the_day_after(folder / "Pest_7.OUT.gz", stop.value)
        return
    result = simulate(**inputs, run=treatment)
    # Fewer values where the pests kill the crop (two treatments of `preference_1`)
    assert _compare(folder, treatment, result) > 7000
    # OPPEST writes from the first day of the simulation, two weeks before planting.
    assert [row["DAP"] for row in result.pest[:16]] == [0] * 15 + [1]
    assert result.pest[0]["DAS"] == 1


@pytest.mark.parametrize("treatment", range(1, 8))
@pytest.mark.parametrize("variant", MAIZE_VARIANTS)
def test_maize_pests(variant, treatment):
    folder = MAIZE / variant
    result = simulate(**_maize(treatment, folder / "IUAF9902.MZT"), run=treatment)
    assert _compare(folder, treatment, result) > 9000


@pytest.mark.parametrize("crop", ["SB", "MZ"])
@pytest.mark.parametrize("treatment", range(1, 8))
def test_simultaneous_pests(crop, treatment):
    if crop == "SB":
        folder = SOYBEAN / "simultaneous"
        file_t = folder / "UFGA7802.SBT"
        inputs = _soybean(treatment, file_t)
        expected_count = 15497 if treatment == 3 else 15616
    else:
        folder = MAIZE / "simultaneous"
        file_t = folder / "IUAF9902.MZT"
        inputs = _maize(treatment, file_t)
        expected_count = 16369

    # Multiple positive observations on the SAME date, including two maize
    # pests attacking the same organ. The last treatment has all six at once.
    observations = [line.split() for line in file_t.read_text().splitlines()[3:]]
    peak = max(
        sum(float(v) > 0 for v in row[2:]) for row in observations if int(row[0]) == treatment
    )
    assert peak >= 2
    result = simulate(**inputs, run=treatment)
    assert _compare(folder, treatment, result) == expected_count
    if treatment == 7:
        assert peak == 6
        organs = ("DLFM", "DSTM", "DRTM", "DSDM", "DASM")
        assert any(all(row[key] > 0 for key in organs) for row in result.pest)


@pytest.mark.parametrize("treatment", range(1, 8))
@pytest.mark.parametrize("pest_columns", [True, False])
def test_maize_automatic_planting_uses_current_planting_date(treatment, pest_columns):
    folder = MAIZE / "autoplant"
    observations = (
        DATA / "iuaf9902_experiment" / "IUAF9902.MZT" if pest_columns else INPUTS / "UFGA8201.MZT"
    )
    inputs = _maize(treatment, observations)
    inputs["experiment"] = Experiment.from_filex(folder / "IUAF9902.MZX")
    result = simulate(**inputs, run=treatment)
    # Both Fortran runs give the same tables. Without pest columns there
    # is no call to the damage routines to refresh the planting date.
    assert result.summary["PDAT"] == 1999119
    assert [row["DAP"] for row in result.pest] == [0] * 4 + list(range(186))
    assert _compare(folder, treatment, result) == 18245


@pytest.mark.parametrize("crop", ["SB", "MZ"])
@pytest.mark.parametrize("conflicting_file", [False, True])
def test_local_pest_coefficients_follow_filex(tmp_path, crop, conflicting_file):
    # Keep the custom PST with FileX. Moving just FileT must not change any output.
    if crop == "SB":
        folder = SOYBEAN / "absolute_1"
        file_x = SOYBEAN / "UFGA7802.SBX"
        file_t = folder / "UFGA7802.SBT"
        default = pest_file("SB", "CRGRO")
        inputs = _soybean(6, file_t)
    else:
        folder = MAIZE / "added_1"
        file_x = DATA / "iuaf9902_experiment" / "IUAF9902.MZX"
        file_t = folder / "IUAF9902.MZT"
        default = pest_file("MZ", "MZCER")
        inputs = _maize(5)

    external = tmp_path / "observations"
    external.mkdir()
    if conflicting_file:
        (external / default.name).write_bytes(default.read_bytes())
    (tmp_path / default.name).write_bytes((folder / default.name).read_bytes())
    (tmp_path / file_x.name).write_bytes(file_x.read_bytes())
    (external / file_t.name).write_bytes(file_t.read_bytes())
    inputs["experiment"] = Experiment.from_filex(tmp_path / file_x.name)
    inputs["path_t"] = external / file_t.name
    result = simulate(**inputs, run=inputs["treatment"])
    assert result.pest[-1]["CASM"] > 0
    assert _compare(folder, inputs["treatment"], result) > 9000


@pytest.mark.parametrize("suffix", ["", ".filex", ".mzx", ".MZX"])
def test_infer_file_t_from_filex_or_crop(tmp_path, suffix):
    file_x = DATA / "iuaf9902_experiment" / "IUAF9902.MZX"
    folder = MAIZE / "simultaneous"
    source = tmp_path / ("IUAF9902" + suffix)
    source.write_bytes(file_x.read_bytes())
    (tmp_path / "IUAF9902.MZT").write_bytes((folder / "IUAF9902.MZT").read_bytes())
    inputs = _maize(7)
    inputs["experiment"] = Experiment.from_filex(source)
    assert _compare(folder, 7, simulate(**inputs, run=7)) == 16369


@pytest.mark.parametrize("header", ["@", "@   "])
@pytest.mark.parametrize("before_data", [True, False])
def test_empty_file_t_header_does_not_loop(tmp_path, header, before_data):
    path = tmp_path / "UFGA7802.SBT"
    valid = "@TRNO   DATE  PDLA\n     1 78206   5.0\n"
    empty = header + "\n"
    path.write_text(empty + valid if before_data else valid + empty)
    pid = ipparm(pest_file("SB", "CRGRO"))[0]
    with pytest.raises(ValueError, match="UFGA7802.SBT: empty FileT header"):
        ipprog(path, pid, 1978166, 1)


def test_maize_pests_with_phosphorus(tmp_path):
    # The phosphorus that leaves the plant with the organs that pests remove: PlantP.OUT
    folder = MAIZE / "phosphorus"
    weather = tmp_path / "GHWA0401.WTH"
    packed = DATA / "ghwa0401_century" / "GHWA0401.WTH.gz"
    weather.write_bytes(gzip.decompress(packed.read_bytes()))
    inputs = arguments(
        folder / "GHWA0401.MZX", 1, (str(weather),), "../../ghwa0401_century/GH.SOL", "MZCER048"
    )
    result = simulate(**inputs)
    assert result.pest[-1]["CLFM"] > 0 and len(result.plant_p[0]) == 37
    assert _compare(folder, 1, result) > 18000


def test_the_variants_damage_every_part_of_the_crop():
    # What the reference runs exercise: every daily and cumulative column of Pest.OUT has
    # values above zero in some run of each crop (maize has no shells and no seed numbers).
    for folder, variants, never in (
        (SOYBEAN, SOYBEAN_VARIANTS, set()),
        (MAIZE, MAIZE_VARIANTS, {"DSD#", "DSHM", "DSH#", "CSD#", "CSHM", "CSH#"}),
    ):
        damaged = set()
        for variant in variants:
            for _, _, codes, rows in _reports(folder / variant / "Pest.OUT.gz"):
                damaged |= {code for code in codes[4:] for row in rows if float(row[code]) > 0}
        assert damaged == set(codes[4:]) - never


@pytest.mark.parametrize(
    ("treatment", "routine"), [(1, "WSHDL"), (2, "WSHDM"), (3, "WSHDL")], ids=["SHML", "SHMM", "4"]
)
def test_shell_mass_damage_stops_dssat_at_a_cohort_without_shells(treatment, routine):
    # SEEDDM divides the shell mass destroyed in a cohort by the shell mass of the cohort.
    # The first cohort of CROPGRO never has shells: as soon as it is in the class of the
    # damage, DSSAT-CSM stops (SIGFPE). Each treatment was run on its own, and the lines of
    # Pest.OUT written at once (GFORTRAN_UNBUFFERED_ALL), to know the day.
    folder = SOYBEAN / "stops"
    with pytest.raises(FloatingPointError, match=f"SEEDDM \\({routine}\\)") as stop:
        simulate(**_soybean(treatment, folder / "UFGA7802.SBT"))
    _stops_the_day_after(folder / f"Pest_{treatment}.OUT.gz", stop.value)


def _pest_file_with(tmp_path: Path, lines: str) -> None:
    text = (SOYBEAN / "stops" / "SBGRO048.PST").read_text()
    (tmp_path / "SBGRO048.PST").write_text(text + lines)


def test_preference_with_six_coupling_points_stops_dssat(tmp_path):
    # PESTCP looks at the coupling point after each one of a pest of type 4: after the sixth,
    # "Index '7' of dimension 2 of array 'pcpid' above upper bound of 6", on the first day
    # with the pest (DSSAT-CSM wrote Pest.OUT up to the day before, 1978205).
    points = "\n".join(
        f"{'85 F4SX  Pref. six points     4' if n == 0 else ' ' * 31} {point:<5s} 1.00000000"
        for n, point in enumerate(("LMD", "SMD", "RMD", "SDNS", "SDNL", "SDNM"))
    )
    _pest_file_with(tmp_path, points + "\n")
    file_t = tmp_path / "UFGA7802.SBT"
    file_t.write_text("@TRNO   DATE  F4SX\n     1 78206   2.0\n     1 78226   2.0\n")
    with pytest.raises(IndexError, match="six coupling points.*on day 1978206"):
        simulate(**_soybean(1, file_t))


def test_a_seventh_coupling_point_stops_dssat(tmp_path):
    # IPPARM: "Index '7' of dimension 2 of array 'pcpid' above upper bound of 6"
    points = "\n".join(
        f"{'85 F1SV  Seven points         1' if n == 0 else ' ' * 31} {point:<5s} 1.00000000"
        for n, point in enumerate(("LMD", "SMD", "RMD", "SDNS", "SDNL", "SDNM", "SHNS"))
    )
    _pest_file_with(tmp_path, points + "\n")
    with pytest.raises(IndexError, match="seventh coupling point"):
        ipparm(tmp_path / "SBGRO048.PST")


def test_a_maize_simulation_of_more_than_300_days_with_pests_stops_dssat():
    # MZ_CERES leaves the day of the first pod (NR2) at zero, so SEEDDM loops over one cohort
    # per day of simulation: on day 301, "Index '301' of dimension 1 of array 'phtim' above
    # upper bound of 300" (IUAF9902.MZX started on 1999001: Pest.OUT ends on 1999300).
    inputs = _maize(2)
    start = inputs["experiment"].simulation_control(1).general
    start.sdate = start.sdate.replace(month=1, day=1)
    with pytest.raises(IndexError, match="PHTIM out of bounds.*on day 1999301"):
        simulate(**inputs)


def test_pest_file_of_a_crop_model():
    assert pest_file("SB", "CRGRO").name == "SBGRO048.PST"
    assert pest_file("MZ", "MZCER").name == "MZCER048.PST"
    # The file beside the experiment comes first, as DSSAT-CSM takes the one of the folder in
    # which it runs.
    assert pest_file("SB", "CRGRO", SOYBEAN / "stops") == SOYBEAN / "stops" / "SBGRO048.PST"
    assert pest_file("SB", "CRGRO", SOYBEAN / "standard_1").parent != SOYBEAN / "standard_1"
    # cropsimpy distributes the pest files of the CROPGRO crops (peanut, brachiaria...), not
    # yet those of the crop models that it has not ported (sugar beet on CERES); DSSAT-CSM
    # has none for canola.
    assert pest_file("PN", "CRGRO").name == "PNGRO048.PST"
    assert pest_file("BR", "CRGRO").name == "BRGRO048.PST"
    with pytest.raises(NotImplementedError, match="BSCER048.PST"):
        pest_file("BS", "BSCER")
    with pytest.raises(ValueError, match="CNGRO048.PST"):
        pest_file("CN", "CRGRO")


def test_any_cropgro_crop_takes_the_pest_file_beside_its_experiment(tmp_path):
    (tmp_path / "PNGRO048.PST").write_text("01 PLAI  % daily LAI dest.    3 LAD   1.00000000\n")
    pid, pctid, pcpid, pdcf1 = ipparm(pest_file("PN", "CRGRO", tmp_path))
    assert (pid[1], pctid[1], pcpid[1][1:3], pdcf1[1][1]) == ("PLAI ", 3, ["LAD  ", "xxxxx"], 1.0)


def test_a_pest_file_leaves_the_codes_that_it_does_not_have():
    # IPPARM starts every array but PID. After the file of peanut, that of maize gives the codes
    # of its 13 pests, and the numbers after them keep those of peanut, without coupling points.
    peanut = ipparm(pest_file("PN", "CRGRO"))[0]
    alone, *_ = ipparm(pest_file("MZ", "MZCER"))
    pid, pctid, pcpid, _ = ipparm(pest_file("MZ", "MZCER"), peanut)
    assert pid[1:14] == alone[1:14]
    assert pid[14:] == peanut[14:] != alone[14:]
    assert not any(pctid[14:])
    assert {code for codes in pcpid[14:] for code in codes} == {"xxxxx"}


def test_headers_that_are_part_of_a_pest_code_and_a_second_table():
    # IPPROG as DSSAT-CSM reads the FileT of the variant `layout` (the daily outputs of its
    # treatments say so): LAI and FA are the pests PLAI and FAW, the wide column is cut to
    # five characters, a blank is a zero, the pests of the second table are read in the
    # columns of the first two pests of the file, and the repeated header ends the reading.
    pid = ipparm(pest_file("SB", "CRGRO"))[0]
    read = [ipprog(SOYBEAN / "layout" / "UFGA7802.SBT", pid, 1978166, n) for n in range(1, 6)]
    idap, pcn, pno, pobs, psthd, ypl = read[0]
    assert pcn == 5
    assert [pid[n].strip() for n in pno[1:6]] == ["PLAI", "FAW", "PSTM", "PRTM", "SL6"]
    assert [code.strip() for code in psthd[1:6]] == ["LAI", "FA", "PSTM", "PRTM", "SL6"]
    assert pobs[1:6] == [2, 0, 3, 0, 0]
    assert (idap[3][1:4], ypl[3][1:4]) == ([40, 55, 80], [5.0, 15.0, 25.0])
    # Treatment 2: the value that the short line lacks is a zero, and so is the -99 of the
    # wide column, which is beyond its first five characters
    idap, _, _, pobs, _, ypl = read[1]
    assert pobs[1:6] == [0, 3, 3, 0, 0]
    assert (idap[2][1:4], ypl[2][1:4]) == ([40, 50, 60], [0.5, 0.0, 0.5])
    assert ypl[3][1:4] == [0.0, 0.0, 0.0]
    # Treatment 3: PRTM takes the values under SL6, not its own
    idap, _, _, pobs, _, ypl = read[2]
    assert pobs[1:6] == [0, 0, 1, 2, 0]
    assert (idap[4][1:3], ypl[4][1:3]) == ([40, 60], [2.0, 2.0])
    # Treatment 4: SL6 takes the values under CWAD
    idap, _, _, pobs, _, ypl = read[3]
    assert pobs[1:6] == [0, 0, 0, 0, 2]
    assert (idap[5][1:3], ypl[5][1:3]) == ([45, 65], [30.0, 30.0])
    # Treatment 5: the value under PRTM is not read, and neither is the third table
    assert read[4][3][1:6] == [0, 0, 0, 0, 0]


def _canola(dises: str) -> dict:
    from reference.validate_soybean import Inputs

    experiment = Experiment.from_filex(DATA / "canola" / "NOTH1401" / "NOTH1401.CNX")
    experiment.simulation_control(1).options.dises = dises
    field = experiment.field(1)
    inputs = Inputs(INPUTS / "canola", INPUTS, crop="CN")
    cultivar, ecotype = inputs.genotype(experiment.cultivar(1).ingeno)
    return {
        "experiment": experiment,
        "treatment": 1,
        "weather": inputs.weather(field.wsta, experiment.simulation_control(1).general.sdate.year),
        "soil": inputs.soil(field.id_soil),
        "cultivar": cultivar,
        "ecotype": ecotype,
        "species": inputs.species,
    }


def test_canola_has_no_pest_file_and_stops_dssat():
    # `dscsm048 CRGRO048 A NOTH1401.CNX` with DISES = Y: "File: CNGRO048.PST   Line:     0
    # Error key: IPPARM", and no simulation.
    with pytest.raises(ValueError, match="no pest coefficient file CNGRO048.PST"):
        simulate(**_canola("Y"))


def _fallow():
    inputs = arguments(
        DATA / "ebpl8501_fallow_g_trt4" / "EBPL8501.MZX",
        4,
        ("EBCH8401.WTH", "EBCH8501.WTH"),
        "MZ.SOL",
        "MZCER048",
    )
    inputs["experiment"].simulation_control(2).options.dises = "Y"
    return inputs


def test_a_fallow_with_pests_needs_the_file_t_and_finds_no_pest_in_it(tmp_path):
    # EBPL8501.MZX, treatment 4 (a fallow), with DISES = Y. Without EBPL8501.MZT DSSAT-CSM
    # stops ("File: EBPL8501.MZT   Line:     0   Error key: IPPROG"). With it, IPPROG warns
    # that it has no pest and the run is that of DISES = N.
    with pytest.raises(ValueError, match="fallow.*FileT"):
        simulate(**_fallow())
    file_t = tmp_path / "EBPL8501.MZT"
    file_t.write_text("@TRNO   DATE  PLMD\n     4  85010   1.0\n     4  85020   1.0\n")
    result = simulate(**_fallow(), path_t=file_t)
    warnings = [m for m in result.messages if m.kind == "WARNING" and m.errkey == "IPPROG"]
    assert [(m.yrdoy, m.lines) for m in warnings] == [
        (1984357, ["No valid pest types found in T file:", "EBPL8501.MZT"])
    ]
    assert not result.pest
    reference = read_summary(DATA / "ebpl8501_fallow_g_trt4" / "Summary.OUT")
    for code in ("PRCM", "ETCM", "ROCM", "DRCM", "SWXM", "NLCM", "NIAM", "OCAM", "ONAM"):
        assert result.summary[code] == pytest.approx(
            float(reference[code]), abs=printed_tolerance(reference[code])
        ), code


def test_a_fallow_reads_the_pest_file_of_the_crop_before_it(tmp_path):
    # IPEXP names the pest file (FILEP) only for a crop, and a fallow keeps the name of the one
    # before it, whether that crop had pests or not. After a canola DSSAT-CSM stops: "File:
    # CNGRO048.PST   Line:     0   Error key: IPPARM".
    from cropsimpy.core.session import Session

    filex = tmp_path / "EBPL8501.MZX"
    filex.write_bytes((DATA / "ebpl8501_fallow_g_trt4" / filex.name).read_bytes())
    filex.with_suffix(".MZT").write_text("@TRNO   DATE  PLMD\n     4  85010   1.0\n")
    fallow = _fallow() | {"experiment": Experiment.from_filex(filex)}
    fallow["experiment"].simulation_control(2).options.dises = "Y"
    session = Session("A", outputs=["Summary.OUT"])
    session.run(**_canola("N"))
    with pytest.raises(ValueError, match="no pest coefficient file CNGRO048.PST"):
        session.run(**fallow)


def _compare_runs(folder: Path, results, files=("Pest.OUT", "PlantGro.OUT", "PlantN.OUT")) -> int:
    """Compare the daily files and the summary of the runs of a session."""
    compared = 0
    for file in files:
        reports = _reports(folder / (file + ".gz"))
        for run, _, codes, expected in reports:
            if not expected:
                # The header of a run without lines: the fallow of a sequence in Pest.OUT
                assert not getattr(results[run - 1], FILES[file]) if run <= len(results) else True
                continue
            rows = getattr(results[run - 1], FILES[file])
            assert len(rows) == len(expected), (file, run)
            assert list(rows[0]) == codes, (file, run)
            found = differences(expected, rows, codes)
            assert not found, f"{file}, run {run}: {len(found)} differences: {found[:5]}"
            compared += len(expected) * len(codes)
    for run, result in enumerate(results):
        summary = read_summary(_unpack(folder / "Summary.OUT.gz"), run)
        for code in ("PDAT", "MDAT", "HDAT", "CWAM", "HWAM", "LAIX", "CNAM", "GNAM"):
            value = summary[code]
            assert result.summary[code] == pytest.approx(
                float(value), abs=printed_tolerance(value)
            ), (run, code)
            compared += 1
    return compared


def test_soybean_pests_over_two_seasons():
    # `dscsm048 CRGRO048 N BATCH.v48`: treatment 7 of the variant `standard_1` (its six pests)
    # with NYERS = 2. IPPROG moves the dates of the FileT by a year in the second season
    # (MULTI), and ROOTDM takes the depth of the profile after SOILDYN sets the layers again.
    from cropsimpy.core.session import simulate_seasons
    from cropsimpy.weather import Weather

    folder = SOYBEAN / "seasonal"
    inputs = _soybean(7, folder / "UFGA7802.SBT")
    inputs["experiment"] = Experiment.from_filex(folder / "UFGA7802.SBX")
    del inputs["path_t"]  # The FileT beside the FileX
    stations = INPUTS / "soybean" / "Weather"
    inputs["weather"] = Weather.from_wth(stations / "UFGA7801.WTH", stations / "UFGA7901.WTH")
    results = simulate_seasons(**inputs)
    assert [result.summary["PDAT"] for result in results] == [1978166, 1979166]
    assert [result.pest[-1]["CLFM"] for result in results] == [954, 955]
    assert _compare_runs(folder, results) > 27000


def test_soybean_pests_in_a_sequence():
    # `dscsm048 CRGRO048 Q BATCH.v48`: the first treatment of the pest experiment as the only
    # crop of a sequence, with the six pests of the variant `standard_3` in `UFGA7802.SQT`
    # (the FileT has the name of the FileX). The second run is a year later: IPPROG moves
    # the dates by YRDIF. OPPEST ends each run of CROPGRO with a line of zeros.
    from cropsimpy.core.session import simulate_sequence
    from cropsimpy.weather import Weather

    folder = SOYBEAN / "sequence"
    inputs = _soybean(1, folder / "UFGA7802.SQT")
    stations = INPUTS / "soybean" / "Weather"
    results = simulate_sequence(
        Experiment.from_filex(folder / "UFGA7802.SQX"),
        1,
        weather=Weather.from_wth(stations / "UFGA7801.WTH", stations / "UFGA7901.WTH"),
        soil=inputs["soil"],
        genotypes={"SB": (inputs["cultivar"], inputs["ecotype"], inputs["species"])},
    )
    assert [len(result.pest) for result in results] == [145, 367]
    for result in results:
        *_, last, end = result.pest
        assert (end["DOY"], end["DAS"], end["CLFM"]) == (last["DOY"] + 1, 0, 0)
        assert last["CSDM"] > 0
    assert _compare_runs(folder, results) > 33000


def test_maize_pests_in_a_sequence():
    # `dscsm048 Q BATCH.v48`: EBAF1101.SQX (maize, then a fallow) with NYERS = 3, NREPS = 1 and
    # DISES = Y in both, and three pests of the maize in `EBAF1101.SQT`. The planting of 2011
    # is simulated in 2001, and AUTPLT's YRDIF moves the pest dates with it. MZ_CERES does
    # not call PEST at the end of the season: no line of zeros. The fallow reads the FileT
    # with the pests that PEST kept from the maize, finds them and does not warn.
    from test_runs import genotype as genotype_of

    from cropsimpy.core.session import simulate_sequence
    from cropsimpy.soil import Soil
    from cropsimpy.weather import Climate

    folder = MAIZE / "sequence"
    results = simulate_sequence(
        Experiment.from_filex(folder / "EBAF1101.SQX"),
        1,
        climate=Climate.from_cli(INPUTS / "EBAF.CLI"),
        soil=Soil.from_sol(DATA / "ebaf1101_sequence" / "SOIL.SOL", "IBMZ910032"),
        genotypes={"MZ": genotype_of("MZCER048", "IB0058")},
    )
    assert [(r.summary["CR"], len(r.pest)) for r in results] == [("MZ", 178), ("FA", 0)]
    assert results[0].pest[-1]["CLFM"] == 254
    assert b"IPPROG" not in gzip.decompress((folder / "WARNING.OUT.gz").read_bytes())
    assert not [m for result in results for m in result.messages if m.errkey == "IPPROG"]
    assert _compare_runs(folder, results[:1]) > 13000


@pytest.mark.parametrize("treatment", [1, 5, 7])
def test_automatic_planting_leaves_the_pests_out(treatment):
    # The variant `standard_2` with PLANT = A. IPPROG counts the days after planting of the
    # observations when the season starts, from a planting date that is not known yet: none
    # of them is ever reached, and the seven treatments of DSSAT-CSM are one and the same.
    folder = SOYBEAN / "autoplant"
    result = simulate(**_soybean(treatment, folder / "UFGA7802.SBT"), run=treatment)
    assert result.summary["PDAT"] == 1978159
    assert [row["DAP"] for row in result.pest[:9]] == [0] * 8 + [1]
    assert all(row["CLFM"] == row["CRTM"] == row["CASM"] == 0 for row in result.pest)
    assert _compare(folder, treatment, result) > 4000
    first = read_summary(_unpack(folder / "Summary.OUT.gz"), 0)
    assert read_summary(_unpack(folder / "Summary.OUT.gz"), treatment - 1) == first | {
        "TRNO": str(treatment)
    }
