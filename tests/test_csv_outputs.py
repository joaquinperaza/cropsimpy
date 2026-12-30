"""The comma-separated output files (``FMOPT = C``) against DSSAT-CSM v4.8.6.4.

DSSAT-CSM ran each reference with the output switches ``FMOPT = C`` and ``VBOSE = D`` (every
daily file, every day) in the folders ``*_csv_*``, which keep the experiment file, some of the
comma-separated files it wrote and ``OUTPUT.LST``. cropsimpy writes the same files from its
results (`cropsimpy.io.csvout.write_csv`): the header, the number of lines and of fields, the
identifiers of the runs, the integers and the texts are compared as text; the real values,
which DSSAT writes with the nine digits of their single-precision value, at the precision of
the text file of the same routine. The ``G0`` format itself is checked on
every real value of DSSAT's files: written again from its single-precision value it gives the
same text. See the section "The comma-separated files" of ``tests/data/README.md``.
"""

import gzip
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import pytest
from conftest import DATA, INPUTS, arguments
from test_runs import genotype

from cropsimpy.core.outputs import (
    CSV_CROP_FILES,
    CSV_SOURCES,
    OUTPUT_FILES,
    default_outputs,
    dssat_outputs,
    selected,
)
from cropsimpy.core.phases import Phase
from cropsimpy.core.session import simulate_sequence, simulate_treatments
from cropsimpy.core.simulation import Land, SimulationResult, simulate
from cropsimpy.crops.genotype import Ecotype
from cropsimpy.io.csvout import CSV_FILES, g0, write_csv
from cropsimpy.io.observed import read_observed, read_observed_text
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.soil import Soil
from cropsimpy.weather.weather import Weather

KSAS = ("KSAS8101.WTH", "KSAS8201.WTH")
SITE = DATA.parents[1] / "website" / "data"


@dataclass(frozen=True)
class Case:
    folder: str
    filex: str
    treatment: int
    weather: tuple[str, ...]
    soil_file: str
    genotype: str


CASES = [
    # KSAS8101 treatment 3 is near a rounding tie in the yield and its
    # evaluation. Test the exact integer and six-character fields.
    Case("ksas8101_csv_trt3", "KSAS8101.WHX", 3, KSAS, "SOIL.SOL", "WHCER048"),
    Case("iebr8201_csv_trt3", "IEBR8201.BAX", 3, ("IEBR8201.WTH", "IEBR8301.WTH"), "IB.SOL",
         "BACER048"),
    Case("ufga8201_csv_trt4", "UFGA8201.MZX", 4, ("UFGA8201.WTH",), "MZ.SOL", "MZCER048"),
    Case("ufga8201_water_csv_trt1", "UFGA8201.MZX", 1, ("UFGA8201.WTH",), "MZ.SOL", "MZCER048"),
    Case("ebpl8501_fallow_csv_trt4", "EBPL8501.MZX", 4, ("EBCH8401.WTH", "EBCH8501.WTH"),
         "MZ.SOL", "MZCER048"),
    # The methane of a flooded field (see "Flooded fields and methane" in the README)
    Case("ksas8101_flood_csv_trt3", "KSAS8101.WHX", 3, KSAS, "SOIL.SOL", "WHCER048"),
    Case("ufga8201_mesev_s_csv_trt4", "UFGA8201.MZX", 4, ("UFGA8201.WTH",), "MZ.SOL", "MZCER048"),
    # DSSAT accumulates the 679.5 mm of rain to 679.49994 mm in REAL.
    Case("iuaf9901_mesev_s_csv_trt4", "IUAF9901.MZX", 4, ("IUAF9901.WTH",), "MZ.SOL", "MZCER048"),
    # The daily files every three days (FROPT = 3), with the means of OPSPAM, but n2o.csv,
    # which OpN2O writes every day, and mulch.csv, without the last day that OPMULCH adds
    # to Mulch.OUT at the end of the season
    Case("ufga8201_csv_fropt3_trt4", "UFGA8201.MZX", 4, ("UFGA8201.WTH",), "MZ.SOL",
         "MZCER048"),
    # The CENTURY organic matter (MESOM = P): its pools (somlitc.csv, somlitn.csv, which
    # OPSOMLIT_C writes with its N file) and its soilorg.csv.
    Case("ksas8101_century_csv_trt3", "KSAS8101.WHX", 3, KSAS, "SOIL.SOL", "WHCER048"),
]  # fmt: skip
# The decimals that DSSAT prints in the text file of each column (FORMAT of the routine), by
# comma-separated file: the precision of the comparison of a real value. Columns that are not
# listed are integers or texts, compared as text.
DECIMALS = {
    "EnvSum.csv": {
        1: "DAYLA CO2A TMINA TAVGA TMAXA SRADA PRCP PETP ETCP ESCP EPCP "
        + " ".join(
            f"TMIN{i} TAVG{i} TMAX{i} SRAD{i} PRCP{i} PETP{i} ETCP{i} ESCP{i} EPCP{i}"
            for i in range(1, 6)
        ),
        2: "WSGA NSTA " + " ".join(f"WSGA{i} NSTA{i}" for i in range(1, 6)),
        3: "N2OEM CO2EM CH4EM TCEQM",
    },
    "et.csv": {
        2: "SRAA TMAXA TMINA EOAC ETAC EPAC ESAC EFAC EMAC",
        3: "REFA EOAA EOPA EOSA ETAA EPAA ESAA EFAA EMAA KCAA KBSA KEAA TRWUD TWUPD "
        + " ".join(f"ES{i}D" for i in range(1, 11)),
    },
    "evaluate.csv": {1: "H#GMS H#GMM LAIXS LAIXM L#SMS L#SMM HN%MS HN%MM"},
    "mulch.csv": {2: "MDEPD MWTD", 3: "MCFD"},
    "n2o.csv": {
        1: "NITC N2OED N2ED NOED NDND "
        + " ".join(f"{g}{i}D" for g in ("NDN", "NIT", "N2O", "N2F", "NOF") for i in range(1, 10))
        + " NDN10 NIT10 N2O10 N2F10 NOF10",
        2: "N2OEC N2EC NOEC NDNC N2ODD N2OND N2FLD NOFLD",
        3: "N2ODC N2ONC N2FLC NOFLC",
    },
    "plantgr2.csv": {
        1: "TMEAN SDWAD",
        2: "RSTD LAISD SHRTD PTFD " + " ".join(f"RL{i}D" for i in range(1, 11)),
        3: "RDPD",
    },
    "plantgrf.csv": {
        1: "TMEAN GSTD DU SWXD EOPD SNXD",
        2: "VRNFD DYLFD TFGEM WFGE TFPD WFPD NFPD CO2FD RSFPD TFGD WFGD NFGD WFTD NFTD WAVRD "
        "WUPRD LN%RD SN%RD RN%RD",
    },
    "plantgro.csv": {
        1: "TMEAN TKILL AWAD RS%D SLAD SWXD WAVRD NUPRD GWGD",
        2: "GSTD L#SD PARID PARUD LAID CAID RDPD PTFD WUPRD WFTD WFPD WFGD NFTD NFPD NFGD TFPD "
        "TFGD VRNFD DYLFD LN%D SH%D HIPD CHTD CWID DTTD "
        + " ".join(f"RL{i}D" for i in range(1, 11)),
        3: "SAID HIAD WSPD WSGD NSTD EWSD PST1A PST2A KSTD",
    },
    "plantn.csv": {
        1: "TMEAN NUAC TNAD CNAD LNAD SNAD HNAD VCN% GNAD VNAD NUPC",
        2: "GSTD SDNAD RNAD HIND RSNAD SNNPD HN%D SDN%D VN%D LN%RD SN%RD RN%RD VMN% NUPRD NDEMD "
        "GN%D SNN0C SNN1C",
        3: "RN%D LN%D SN%D",
    },
    "soilni.csv": {
        1: "NIAD NITD NHTD",
        2: "NLCC NMNC NITC NDNC NIMC AMLC NNMNC NUCM "
        + " ".join(f"{g}{i}D" for g in ("NI", "NH") for i in range(1, 11)),
    },
    "soilorg.csv": {1: "LCTD SNDD SOND SNTD SOMNT", 2: "ONAC SN0D LNTD"},
    "soiltemp.csv": {1: " ".join(f"TS{i}D" for i in range(11))},
    # SOMLITC.OUT rounds the litter C that somlitc.csv writes as REALs
    "somlitc.csv": {
        0: " ".join(f"MEC{i}D STC{i}D" for i in range(1, 6)) + " STCTD",
        3: "C%20D SC%40D L%20D SL%40D",
    },
    "somlitn.csv": {
        2: " ".join(
            f"{g}0D {g}TD " + " ".join(f"{g}{i}D" for i in range(1, 6))
            for g in ("LN", "MEN", "STN")
        ),
        3: "SN%20D SN%40D",
    },
    "soilwat.csv": {
        0: "SWTD ROFC DRNC PREC IRRC DTWT",
        1: "SWXD TDFD TDFC",
        2: "MWTD ROFD",
        3: " ".join(f"SW{i}D" for i in range(1, 11)),
    },
    "summary.csv": {
        1: "H#UM LAIX CO2EM DMPPM DMPEM DMPTM DMPIM YPPM YPEM YPTM YPIM DPNAM DPNUM YPNAM YPNUM "
        "TMAXA TMINA SRADA DAYLA CO2A PRCP ETCP ESCP EPCP",
        3: "HIAM EYLDH N2OEM CH4EM",
        4: "HWUM",
    },
    "weather.csv": {
        1: "PRED CPRED DAYLD TWLD SRAD PARD TMXD TMND TAVD TDYD TDWD TGAD TGRD WDSD CO2D",
        2: "CLDD VPDF VPD",
    },
}
_DECIMALS = {
    file: {code: decimals for decimals, codes in table.items() for code in codes.split()}
    for file, table in DECIMALS.items()
}


def text(path: Path) -> str:
    """The text of a reference file, compressed (``.gz``) or not."""
    if path.exists():
        return path.read_text(encoding="latin-1")
    return gzip.decompress(Path(f"{path}.gz").read_bytes()).decode("latin-1")


def kept(folder: str) -> list[str]:
    """The comma-separated files of a reference folder."""
    names = {path.name.removesuffix(".gz") for path in (DATA / folder).iterdir()}
    return sorted(name for name in names if name.endswith(".csv"))


@cache
def result(case: Case) -> SimulationResult:
    values = arguments(
        DATA / case.folder / case.filex, case.treatment, case.weather, case.soil_file,
        case.genotype,
    )  # fmt: skip
    return simulate(**values, outputs=default_outputs() | set(CSV_FILES))


@cache
def session() -> list[SimulationResult]:
    """The six treatments of KSAS8101.WHX in one session (mode A)."""
    return simulate_treatments(
        Experiment.from_filex(DATA / "ksas8101_csv_session_a" / "KSAS8101.WHX"),
        weather=Weather.from_wth(*(INPUTS / name for name in KSAS)),
        soil=Soil.from_sol(INPUTS / "SOIL.SOL", "IBWH980018"),
        genotypes={"WH": genotype("WHCER048", "IB0488")},
        outputs=default_outputs() | set(CSV_FILES),
    )


def csv_differences(name: str, expected: str, produced: str) -> list[str]:
    """Compare a comma-separated file of DSSAT with cropsimpy's: "line code" of each value
    beyond the tolerance. The structure (header, lines, fields) must be the same."""
    lines, ours = expected.splitlines(), produced.splitlines()
    assert ours[0] == lines[0]
    assert len(ours) == len(lines)
    header = lines[0].split(",")
    decimals = _DECIMALS.get(name, {})
    found = []
    for number, (line, our) in enumerate(zip(lines[1:], ours[1:]), start=2):
        fields, our_fields = line.split(","), our.split(",")
        assert len(our_fields) == len(fields), f"line {number}"
        for code, printed, value in zip(header, fields, our_fields):
            if printed == value:
                continue
            if code in decimals:
                tolerance = 0.5 * 10.0 ** -decimals[code] + 1.0e-4 * abs(float(printed)) + 1e-9
                if abs(float(value) - float(printed)) <= tolerance:
                    continue
            found.append(f"{number} {code}")
    return found


def counts(expected: str, produced: str) -> tuple[int, int]:
    """The values that are the same text in both files, and all of them."""
    same = total = 0
    for line, our in zip(expected.splitlines()[1:], produced.splitlines()[1:]):
        for printed, value in zip(line.split(","), our.split(",")):
            total += 1
            same += printed == value
    return same, total


# ----------------------------------------------------------------------------------------------
# The format


@pytest.mark.parametrize(
    ("value", "written"),
    [
        # What gfortran 13 writes with WRITE(...,'(g0)') for REALs (checked with a program)
        (0.1, "0.100000001"),
        (0.099999994, "0.999999940E-1"),
        (1.0, "1.00000000"),
        (9.99999999, "10.0000000"),
        (99999.99, "99999.9922"),
        (1.0e9, "0.100000000E+10"),
        (1.0e10, "0.100000000E+11"),
        (-0.5, "-0.500000000"),
        (-99.0, "-99.0000000"),
        (0.0, "0.00000000"),
        (-0.0, "-0.00000000"),
        (1.0e-30, "0.100000000E-29"),
        (123456789.0, "123456792."),
        (12345678.9, "12345679.0"),
        (0.0123456, "0.123455999E-1"),
        (3.0e38, "0.300000001E+39"),
        (1234567.125, "1234567.12"),  # ties to even
        (1234567.625, "1234567.62"),
        (1234567.375, "1234567.38"),
        (1.0e8, "100000000."),
    ],
)
def test_g0_writes_reals_as_gfortran(value, written):
    assert g0(value) == written


_REAL = re.compile(r"-?\d+\.\d*(E[+-]\d+)?")


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.folder)
def test_g0_gives_back_every_real_value_of_dssat(case):
    # Every real value of DSSAT's files, read and written again from its single-precision
    # value, is the same text: the nine digits identify the number.
    checked = 0
    for name in kept(case.folder):
        for line in text(DATA / case.folder / name).splitlines()[1:]:
            for value in line.split(","):
                if _REAL.fullmatch(value):
                    assert g0(float(value)) == value, (name, value)
                    checked += 1
    assert checked > 1000


# ----------------------------------------------------------------------------------------------
# The files


FILES = [(case, name) for case in CASES for name in kept(case.folder)]


@pytest.mark.parametrize(
    ("case", "name"), FILES, ids=[f"{case.folder}-{name}" for case, name in FILES]
)
def test_the_csv_files_match_dssat(case, name):
    expected = text(DATA / case.folder / name)
    produced = write_csv(result(case), name)
    assert produced is not None
    found = csv_differences(name, expected, produced)
    assert found == [], "\n".join(found[:20])


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.folder)
def test_most_values_are_written_byte_for_byte(case):
    same = total = 0
    for name in kept(case.folder):
        produced = write_csv(result(case), name)
        assert produced is not None
        s, t = counts(text(DATA / case.folder / name), produced)
        same, total = same + s, total + t
    assert same / total > 0.5


@pytest.mark.parametrize("name", kept("ksas8101_csv_session_a"))
def test_a_session_writes_its_runs_in_one_file(name):
    expected = text(DATA / "ksas8101_csv_session_a" / name)
    produced = write_csv(session(), name)
    assert produced is not None
    assert csv_differences(name, expected, produced) == []


def test_a_session_ending_with_a_fallow_writes_no_plantgro_csv():
    # DSSAT writes the files of the crop for the model of the last run: CROPGRO, for a fallow,
    # has no line of plantgro.csv, and the lines of the maize before it are lost.
    maize = result(CASES[2])
    fallow = result(CASES[4])
    assert write_csv(maize, "plantgro.csv") is not None
    assert write_csv([maize, fallow], "plantgro.csv") is None
    assert write_csv([maize, fallow], "evaluate.csv").count("\n") == 3  # header and two runs
    assert write_csv([fallow, maize], "plantgro.csv") is not None


# ----------------------------------------------------------------------------------------------
# What only the comma-separated files hold


def test_et_csv_has_the_uptake_and_the_layers_with_mesev_r():
    # ET.OUT writes them only with MESEV = S; et.csv also with R, whose layers evaporate
    # nothing (zeros), and the crop coefficients over a reference of -99 that ET.OUT writes -99.
    lines = write_csv(result(CASES[2]), "et.csv").splitlines()
    header = lines[0].split(",")
    assert header[29:] == ["TRWUD", "TWUPD"] + [f"ES{i}D" for i in range(1, 10)]
    rows = [dict(zip(header, line.split(","))) for line in lines[1:]]
    assert {row["ES1D"] for row in rows} == {"0.00000000"}
    assert max(float(row["TRWUD"]) for row in rows) > 0.3
    assert all(float(row["KCAA"]) < 0.0 for row in rows if float(row["ETAA"]) > 0.0)
    assert {row["REFA"] for row in rows} == {"-99.0000000"}


def test_evaluate_csv_has_the_crop_group_apart():
    record = result(CASES[2]).evaluate
    assert (record["EXCODE"], record["CG"]) == ("UFGA8201MZ", "MZ")
    line = write_csv(result(CASES[2]), "evaluate.csv").splitlines()[1]
    assert line.startswith("1,UFGA8201,MZ,4,1,MZ,76,")


def test_the_values_are_kept_only_when_a_csv_file_is_asked_for():
    case = CASES[2]
    values = arguments(
        DATA / case.folder / case.filex, case.treatment, case.weather, case.soil_file,
        case.genotype,
    )  # fmt: skip
    plain = simulate(**values)
    assert plain.csv_values == {}
    assert "CG" not in plain.evaluate and "RAW" not in plain.env_summary
    with pytest.raises(ValueError, match="et.csv"):
        write_csv(plain, "et.csv")
    only = simulate(**values, outputs={"et.csv"})
    assert set(only.csv_values) == {"run", "et.csv"}
    assert write_csv(only, "et.csv") == write_csv(result(case), "et.csv")
    with pytest.raises(ValueError, match="not a comma-separated file"):
        write_csv(only, "ET.OUT")


def test_a_csv_file_brings_the_records_of_its_text_file():
    assert not any(OUTPUT_FILES[name].default for name in CSV_FILES)
    assert selected({"et.csv"}) == {"et.csv", "ET.OUT"}
    assert set(CSV_SOURCES) == set(CSV_FILES)


# ----------------------------------------------------------------------------------------------
# Which files DSSAT writes with FMOPT = C


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.folder)
def test_output_lst_lists_the_files_of_dssat(case):
    # OUTPUT.LST lists the files of the run (cropsimpy.core.outputs rules): the
    # comma-separated files and Version.OUT instead of the text files, but CSCER's.
    expected = (DATA / case.folder / "OUTPUT.LST").read_text(encoding="latin-1")
    assert result(case).output_list == expected


def maize_of_its_model(cultivar, model):
    """The genotype of a maize of IXIM (with the ecotype file that DSSAT-CSM can read:
    ``tests/test_mzixm.py``) or of CERES-Maize."""
    if model[:5] != "MZIXM":
        return genotype("MZCER048", cultivar.ingeno)
    entry, _, species = genotype("MZIXM048", cultivar.ingeno)
    return entry, Ecotype.from_eco(INPUTS / "mzixm_corrected" / "MZIXM048.ECO", entry.eco), species


@cache
def models(folder: str) -> list[SimulationResult]:
    """A session whose runs have more than one crop model, with every comma-separated file."""
    outputs = default_outputs() | set(CSV_FILES)
    if folder.startswith("ufga8201_csv_"):  # Two treatments, of IXIM and of CERES-Maize, mode A
        return simulate_treatments(
            Experiment.from_filex(DATA / folder / "UFGA8201.MZX"),
            weather=Weather.from_wth(INPUTS / "UFGA8201.WTH"),
            soil=Soil.from_sol(INPUTS / "MZ.SOL", "IBMZ910014"),
            genotypes=maize_of_its_model,
            outputs=outputs,
            observed=read_observed_text(INPUTS / "UFGA8201.MZA"),
            observed_daily=read_observed(INPUTS / "UFGA8201.MZT"),
        )
    if folder == "ebpl8501_csv_session_a":  # Two treatments of maize and two fallows, mode A
        return simulate_treatments(
            Experiment.from_filex(DATA / folder / "EBPL8501.MZX"),
            weather=Weather.from_wth(INPUTS / "EBCH8401.WTH", INPUTS / "EBCH8501.WTH"),
            soil=Soil.from_sol(INPUTS / "MZ.SOL", "EBMZ850001"),
            genotypes={"MZ": genotype("MZCER048", "IB0070")},
            outputs=outputs,
        )
    # Soybean or maize and then wheat, mode Q (the rotations of tests/test_rainfed_sequence.py)
    experiment = Experiment.from_filex(DATA / folder / f"{folder[:8].upper()}.SQX")
    weather = Weather.from_wth(SITE / "UYLE8001.WTH", SITE / "UYLE8101.WTH")
    weather.tav, weather.amp = 16.4, 12.5
    first = experiment.cultivar(1)
    return simulate_sequence(
        experiment,
        weather=weather,
        soil=Soil.from_sol(SITE / "UY.SOL", "WI_PHUY047"),
        genotypes={
            first.cr: genotype({"SB": "SBGRO048", "MZ": "MZCER048"}[first.cr], first.ingeno),
            "WH": genotype("WHCER048", "IB0488"),
        },
        outputs=outputs,
    )


def listed(output_list: str) -> set[str]:
    """The files of an ``OUTPUT.LST``."""
    return {line.split()[0] for line in output_list.splitlines()[3:] if line.strip()}


@pytest.mark.parametrize(
    "folder,before,gone",
    [
        # Maize and then a fallow (CROPGRO, which has no line of the files of the crop)
        ("ebpl8501_csv_session_a", 2, {"plantgro.csv", "plantn.csv"}),
        # Soybean and then wheat (CSCER, which has no plantc.csv)
        ("uyle8001_csv_sequence", 1, {"plantc.csv"}),
        # Maize and then wheat: the plantgro.csv and the plantn.csv of the session are CSCER's
        ("uyle8002_csv_sequence", 1, set()),
    ],
)
def test_output_lst_has_the_files_of_the_crop_model_of_the_last_run(folder, before, gone):
    # CsvOutputs writes the files of the crop when the session ends, from the lists of the crop
    # model of its last run: OUTPUT.LST, which OPNAMES writes after it, has not those that
    # the runs of another crop model would have left had the session ended with them.
    runs = models(folder)
    expected = (DATA / folder / "OUTPUT.LST").read_text(encoding="latin-1")
    assert runs[-1].output_list == expected
    assert gone <= listed(runs[before - 1].output_list)
    assert not gone & listed(expected)
    # ... and write_csv gives the files of the list (OUTPUT.CDE, the file of the names that
    # OPNAMES looks for, has not EnvSum.csv, somlitc.csv and somlitn.csv)
    for name in set(CSV_FILES) - {"EnvSum.csv", "somlitc.csv", "somlitn.csv"}:
        assert (write_csv(runs, name) is not None) == (name in listed(expected)), name


@pytest.mark.parametrize(
    "folder,written",
    [
        ("ufga8201_csv_ixim_then_maize", {"evaluate.csv", "plantgro.csv", "plantn.csv"}),
        ("ufga8201_csv_maize_then_ixim", set()),
    ],
)
def test_ixim_adds_its_lines_to_the_lists_of_ceres_maize(folder, written):
    # IXIM runs in MZ_CERES: MZ_OPGROW and MZ_OPNIT keep its lines with those of CERES-Maize,
    # and OPSUM its evaluation. CsvOutputs writes them when the session ends with CERES-Maize,
    # and has no lists for IXIM: a session that ends with it has no file of the crop.
    runs = models(folder)
    assert [run.summary.site["MODEL"][:5] for run in runs] == (
        ["MZIXM", "MZCER"] if written else ["MZCER", "MZIXM"]
    )
    assert runs[-1].output_list == (DATA / folder / "OUTPUT.LST").read_text(encoding="latin-1")
    assert {name for name in CSV_CROP_FILES if write_csv(runs, name) is not None} == written
    for name in sorted(written):  # every line and every digit of both runs
        expected = text(DATA / folder / name)
        assert {line.split(",")[0] for line in expected.splitlines()[1:]} == {"1", "2"}
        assert write_csv(runs, name) == expected, name


@pytest.mark.parametrize(
    "folder,formats",
    [("ufga8201_csv_then_text", "CA"), ("ufga8201_csv_text_csv", "CAC")],
)
def test_a_session_writes_its_csv_files_when_its_last_run_has_them(folder, formats):
    # LAND calls CsvOutputs, which writes every comma-separated file, when the session ends
    # and FMOPT = C in its last run. Three treatments of CERES-Maize, each with its FMOPT: a
    # session that ends with a run of text files has no comma-separated file (the lines of
    # the run before are lost, summary.csv too), and one that goes on with FMOPT = C has them.
    runs = models(folder)
    assert len(runs) == len(formats)
    assert runs[-1].output_list == (DATA / folder / "OUTPUT.LST").read_text(encoding="latin-1")
    for run, fmopt in zip(runs, formats):
        files = listed(run.output_list)
        assert bool({name for name in files if name.endswith(".csv")}) == (fmopt == "C")
        assert {"summary.csv", "plantgro.csv", "soilwat.csv"} <= files or fmopt == "A"
        assert "PlantGro.OUT" in files or run is runs[0]  # the text files stay


def test_the_files_of_the_crop_come_back_with_their_crop_model():
    # Maize, a fallow and maize again: the list of CERES-Maize keeps the lines of both
    maize, fallow = result(CASES[2]), result(CASES[4])
    lines = write_csv(maize, "plantgro.csv").count("\n") - 1
    assert write_csv([maize, fallow, maize], "plantgro.csv").count("\n") - 1 == 2 * lines


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.folder)
def test_dssat_writes_the_csv_files_that_the_rules_say(case):
    # The rules look at the run that ended (CSCER writes its files only for a crop it sowed).
    values = arguments(
        DATA / case.folder / case.filex, case.treatment, case.weather, case.soil_file,
        case.genotype,
    )  # fmt: skip
    land = Land(values.pop("experiment"), values.pop("treatment"), **values)
    run = SimulationResult()
    land.run(Phase.SEASINIT, run)
    while not land.ended:
        land.next_day()
        for phase in (Phase.RATE, Phase.INTEGR, Phase.OUTPUT):
            land.run(phase, run)
    land.run(Phase.SEASEND, run)
    written = dssat_outputs(land)
    # The files that DSSAT wrote and the test keeps are written by the rules.
    assert set(kept(case.folder)) <= written
    # The text files that the comma-separated ones replace are not, but CSCER's.
    assert "Summary.OUT" not in written and "Version.OUT" in written
    assert ("PlantGro.OUT" in written) == (land.model == "CSCER")
    assert not {"SoilWat.OUT", "ET.OUT", "SoilTemp.OUT", "Weather.OUT", "SoilNi.OUT"} & written
