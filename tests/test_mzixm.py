"""IXIM maize against the distributed, unmodified DSSAT-CSM 4.8.6.4 executable.

All treatments of each FileX run in one session. Do not split them into independent
simulations: IXIM retains green leaf mass and the age of some leaves between treatments.
"""

import gzip
from collections import Counter
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, arguments
from reference.validate_soybean import DAILY, SEASONAL, difference, read_reference
from test_crgro_crops import compare_texts
from test_csv_outputs import csv_differences
from test_mzcer_nitrogen import EXPERIMENTS
from test_mzcer_potential import CASES as POTENTIAL
from test_mzcer_water import CASES as WATER
from test_options_pet import emsc, ufga

from cropsimpy.core.fortran import nint
from cropsimpy.core.outputs import default_outputs
from cropsimpy.core.session import Session
from cropsimpy.core.simulation import simulate
from cropsimpy.crops.genotype import Ecotype, Species
from cropsimpy.crops.mzixm import leaf_parameters
from cropsimpy.io.csvout import write_csv
from cropsimpy.io.observed import read_observed_text
from cropsimpy.management import Experiment

REFERENCE = DATA / "mzixm"
CORRECTED = INPUTS / "mzixm_corrected" / "MZIXM048.ECO"
EXAMPLES = {e.filex[:8]: e for e in EXPERIMENTS if e.filex != "GHWA0401.MZX"}
PET = [ufga("D"), ufga("T"), emsc("S"), emsc("T")]
SINGLE = {c.folder: c for c in [*POTENTIAL, *WATER, *PET]}
CSV = "ufga8201_csv_trt4"


def inputs(case, treatment, corrected=True):
    if case in SINGLE:
        c = SINGLE[case]
        name = c.experiment
    else:
        c = EXAMPLES[case]
        name = c.filex
    kw = arguments(DATA / c.folder / name, treatment, c.weather, c.soil_file, "MZIXM048")
    if corrected:
        kw["ecotype"] = Ecotype.from_eco(CORRECTED, kw["cultivar"].eco)
    kw["model"] = "MZIXM"
    observed = INPUTS / (name[:-1] + "A")
    if observed.exists() and case not in SINGLE:
        kw["observed"] = read_observed_text(observed)
    return kw


def test_ixim_experiments_are_the_complete_set():
    assert len(EXAMPLES) == 11
    assert sum(c.treatments for c in EXAMPLES.values()) == 67
    assert len(SINGLE) == 11
    assert {p.stem for p in REFERENCE.glob("*.zip")} == EXAMPLES.keys() | SINGLE.keys() | {CSV}


@pytest.mark.parametrize("case", EXAMPLES)
def test_the_distributed_decimal_pear_stops_phenol(case):
    with pytest.raises(ValueError, match="MZ_IX_PHENOL: invalid integer CDAY"):
        simulate(**inputs(case, 1, corrected=False))


@pytest.mark.parametrize("treatment", range(1, 10))
def test_ghana_phosphorus_stops_in_ipsim_before_genotype(treatment, tmp_path):
    # GH0010 is absent in MZIXM048.CUL. IPSIM must stop before reading it.
    c = next(c for c in EXPERIMENTS if c.filex == "GHWA0401.MZX")
    weather = []
    for name in c.weather:
        path = INPUTS / name
        plain = tmp_path / path.stem
        plain.write_bytes(gzip.decompress(path.read_bytes()))
        weather.append(str(plain))
    kw = arguments(DATA / c.folder / c.filex, treatment, weather, c.soil_file, "MZCER048")
    with pytest.raises(ValueError, match="phosphorus model .* not enabled .*MZIXM"):
        simulate(**kw, model="MZIXM")


@pytest.mark.parametrize(
    "depth, edat, adat, mdat, crst, cwam, hwam",
    [(17, 1982073, 1982139, 1982190, 1, 7294, 965), (18, -99, -99, 1982073, 12, 0, 0)],
)
def test_ixim_emergence_depth_limit(depth, edat, adat, mdat, crst, cwam, hwam):
    # DSSAT-CSM 4.8.6.4: dscsm048 MZIXM048 C UFGA8201.MZX 1 with CORRECTED
    # and only PLDP changed. P9 = 45 + 6 * PLDP crosses DGET (150 degree-days).
    args = inputs("UFGA8201", 1)
    args["experiment"].planting(1).pldp = depth
    result = simulate(**args, outputs=default_outputs() | {"WARNING.OUT"})
    summary = result.summary
    assert tuple(summary[k] for k in ("EDAT", "ADAT", "MDAT", "HDAT", "CRST")) == (
        edat,
        adat,
        mdat,
        mdat,
        crst,
    )
    assert (nint(summary["CWAM"]), nint(summary["HWAM"])) == (cwam, hwam)
    warnings = [(m.yrdoy, m.text.strip()) for m in result.messages if m.errkey == "MZPHEN"]
    expected = [(1982073, "No emergence. Seed ran out of metabolite.")] if depth == 18 else []
    assert warnings == expected


def test_the_correction_preserves_the_coefficients():
    original = (INPUTS / "MZIXM048.ECO").read_bytes().splitlines(keepends=True)
    repaired = CORRECTED.read_bytes().splitlines(keepends=True)
    for stock, new in zip(original, repaired, strict=True):
        if stock.startswith(b"IB000"):
            assert stock[85:90] == b" 0.15"
            assert new == stock[:85] + b"   15" + stock[90:]
            key = stock[:6].decode()
            assert (
                Ecotype.from_eco(CORRECTED, key).coefficients
                == Ecotype.from_eco(INPUTS / "MZIXM048.ECO", key).coefficients
            )
        else:
            assert stock == new


def test_positional_species_tables():
    c = Species.from_spe(INPUTS / "MZIXM048.SPE").coefficients
    assert [c[k][0] for k in ("A3", "A4", "AK", "YK", "YLL")] == [-4.5, 1.1, 0.174, 0.037, 145.0]
    assert [c[k][0] for k in ("RES30C", "R30C2")] == [0.000158, 0.0026]
    assert [c[k][0] for k in ("ASGDD", "BSGDD")] == [100.0, 250.0]
    assert [c["IXIM_" + k][0] for k in ("PLIGLF", "PLIGST", "PLIGRT", "PLIGEA", "PLIGSD")] == [
        0.05,
        0.02,
        0.02,
        0.36,
        0.023,
    ]


def test_lfn_is_truncated_before_computing_independent_leaf_defaults():
    c = {"P1": 260.0, "PHINT": 43.0}
    assert leaf_parameters(c | {"AX": 770.0, "ALL": 930.0}) == (21, 770.0, 930.0)
    assert leaf_parameters(c | {"AX": 770.0}) == pytest.approx((21, 770.0, 857.6))
    assert leaf_parameters(c | {"ALL": 930.0}) == pytest.approx((21, 832.8, 930.0))


@pytest.mark.parametrize("case", [*EXAMPLES, *SINGLE])
def test_daily_and_harvest_outputs(case, tmp_path):
    with ZipFile(REFERENCE / (case + ".zip")) as z:
        files = {name for name in z.namelist() if not name.endswith(".csv")}
        z.extractall(tmp_path)
    assert {"Summary.OUT", "PlantGro.OUT"} <= files
    assert "PlantP.OUT" not in files
    session = Session("A" if case in EXAMPLES else "C", outputs=files)
    treatments = (
        range(1, EXAMPLES[case].treatments + 1) if case in EXAMPLES else [SINGLE[case].treatment]
    )
    tables = read_reference(tmp_path)
    assert len(tables) == len(treatments)
    results = []
    for treatment in treatments:
        (result,) = session.run(**inputs(case, treatment))
        results.append(result)
        reference = tables[result.run]
        assert int(reference["Summary"]["TRNO"]) == treatment
        for name, table in reference.items():
            if name in ("Evaluate", "EnvSum"):
                # The whole lines include the identifiers and named phases. This
                # also handles touching fields in the two EBPL8501 fallow runs.
                lines = (tmp_path / (name + ".OUT")).read_text("latin-1").splitlines()
                line = getattr(result, SEASONAL[name])["TEXT"]
                assert line in lines, (case, treatment, name, line)
                continue
            if name in DAILY:
                actual = getattr(result, DAILY[name])
                assert len(actual) == len(table), (case, treatment, name)
            else:
                record = getattr(result, SEASONAL[name])
                if name == "SoilNBalSum":
                    # The writer adds the run identifiers to the N balance.
                    record = {
                        "Run": result.summary["RUNNO"],
                        "TN": result.summary["TRNO"],
                        "CR": result.summary["CR"],
                        "FILEX": f"{result.summary['EXNAME']}.MZX",
                        **record,
                    }
                actual = [record]
                table = [table]
            for day, (expected, record) in enumerate(zip(table, actual, strict=True)):
                for code, printed in expected.items():
                    value = record.get(code)
                    status, _, _ = difference(printed, value, code)
                    assert status == "match", (case, treatment, name, day, code, printed, value)
    discrepancies = []
    compare_texts(tmp_path, results, discrepancies, Counter())
    assert not discrepancies, discrepancies[:5]


def test_csv_files_match_ixim_in_format_c():
    kw = inputs("UFGA8201", 4)
    kw["experiment"] = Experiment.from_filex(DATA / CSV / "UFGA8201.MZX")
    with ZipFile(REFERENCE / (CSV + ".zip")) as z:
        names = {name for name in z.namelist() if name.endswith(".csv")}
        assert len(names) == 10
        result = simulate(**kw, outputs=default_outputs() | set(z.namelist()))
        assert result.output_list == z.read("OUTPUT.LST").decode("latin-1")
        for name in ("plantgro.csv", "plantn.csv", "evaluate.csv"):
            assert write_csv(result, name) is None
        for name in names:
            reference = z.read(name).decode("latin-1")
            assert csv_differences(name, reference, write_csv(result, name)) == [], name


@pytest.mark.parametrize("case", [c.folder for c in PET])
def test_ixim_evapotranspiration_csv_matches_every_digit(case):
    # The same FileX with FMOPT=C exposes the last digits of reference ET.
    # They propagate to daily soil water, mineral N and gas emissions.
    kw = inputs(case, 4)
    kw["experiment"].simulation_control(1).outputs.fmopt = "C"
    with ZipFile(REFERENCE / (case + ".zip")) as z:
        names = {name for name in z.namelist() if name.endswith(".csv")}
        assert len(names) == 9
        result = simulate(**kw, outputs=default_outputs() | names)
        for name in names:
            assert (
                write_csv(result, name).splitlines() == z.read(name).decode("latin-1").splitlines()
            ), name


def test_potassium_stops_in_ipsim_before_genotype():
    kw = inputs("UFGA8201", 4, corrected=False)
    kw["experiment"].simulation_control(1).options.potas = "Y"
    with pytest.raises(ValueError, match="potassium model .* not enabled .*MZIXM"):
        simulate(**kw)
