"""CROPSIM wheat and barley vs DSSAT-CSM 4.8.6.4, mode A, all five FileX files."""

from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, arguments, read_summary

from cropsimpy.core.fortran import nint
from cropsimpy.core.session import Session
from cropsimpy.core.simulation import simulate
from cropsimpy.io.observed import read_observed
from cropsimpy.io.out import read_out_text

RUNS = {
    "KSAS8101.WHX": 6,
    "RORO7401.WHX": 8,
    "SWSW7501.WHX": 14,
    "IEBR8201.BAX": 4,
    "MTBO7701.BAX": 9,
}
DAILY = {
    "PlantGro.OUT": "daily",
    "PlantN.OUT": "plant_n",
    "PlantGr2.OUT": "plant_gr2",
    "PlantGrf.OUT": "plant_grf",
    "SoilWat.OUT": "soil_water",
    "SoilNi.OUT": "soil_n",
    "SoilTemp.OUT": "soil_temperature",
    "ET.OUT": "et",
}
# CRP_Output and OPWBAL explicitly apply NINT before writing these integer fields.
# NINT rounds halfway cases away from zero. F format uses ties to even.
INTEGERS = {
    "Summary.OUT": {"OCTAM"},
    "PlantGro.OUT": {
        "TWAD",
        "RWAD",
        "CWAD",
        "LWAD",
        "SWAD",
        "GWAD",
        "CHWAD",
        "EWAD",
        "RSWAD",
        "SNWPD",
        "H#AD",
        "T#AD",
        "SLAD",
    },
    "PlantGr2.OUT": {"H#AD"},
    "SoilWat.OUT": {"PREC", "SWTD", "SWXD"},
    "Plantsum.OUT": {
        "SDWAP",
        "CWAHC",
        "CWAM",
        "HWAM",
        "HWAH",
        "VWAM",
        "H#AM",
        "H#UM",
        "CNAM",
        "HNAM",
        "RNAM",
        "TNAM",
        "NUCM",
        "CWADG",
    },
    "Leaves.OUT": {"T#AL"},
    "Phases.OUT": {"CO2A"},
    "Evaluate.OUT": {
        code + suffix
        for code in ("HWAM", "H#AM", "T#AM", "CWAM", "VWAM", "CNAM", "HNAM", "VNAM", "CWAC")
        for suffix in ("S", "M")
    },
}


@pytest.fixture(scope="module")
def reference(tmp_path_factory):
    folder = tmp_path_factory.mktemp("cscrp")
    with ZipFile(DATA / "cscrp/reference.zip") as archive:
        archive.extractall(folder)
    return folder


def inputs(filex, treatment):
    crop = filex[-3:-1]
    weather = sorted(p.name for p in INPUTS.glob(filex[:4] + "*.WTH"))
    return arguments(
        INPUTS / filex,
        treatment,
        weather,
        "IB.SOL" if crop == "BA" else "SOIL.SOL",
        crop + "CRP048",
    )


def compare(filename, actual, printed, run, day):
    """Require equality at the actual precision of each individual printed field."""
    integer = INTEGERS.get(filename, ())
    for code, text in printed.items():
        value = actual[code]
        if isinstance(value, str):
            assert value == text, (filename, run, day, code, text, value)
            continue
        if code in integer:
            value = nint(value)
        places = len(text.partition(".")[2])
        assert float(f"{value:.{places}f}") == float(text), (filename, run, day, code, text, value)


def plant_summaries(folder):
    """Plantsum.OUT has 25 characters of free text in the middle, FORMAT 400."""
    lines = (folder / "Plantsum.OUT").read_text(encoding="latin1").splitlines()
    header = next(line for line in lines if line.startswith("@"))
    codes = [code.rstrip(".") for code in header[1:].split()]
    for line in lines:
        if line[:6].strip().isdigit():
            values = [*line[:24].split(), line[25:50].strip(), *line[50:].split()]
            yield dict(zip(codes, values, strict=True))


@pytest.mark.parametrize("filex", RUNS)
def test_all_treatments(reference, filex):
    """One session per FileX, including SNXD carried over by CRP_VarInit."""
    folder = reference / filex[:8]
    session = Session(
        "A",
        outputs=["Summary.OUT", *DAILY, "Plantsum.OUT", "Leaves.OUT", "Phases.OUT", "Evaluate.OUT"],
    )
    plants = list(plant_summaries(folder))
    observed = read_observed(INPUTS / (filex[:-1] + "A"))
    filet = INPUTS / (filex[:-1] + "T")
    daily = read_observed(filet) if filet.exists() else []
    _, _, eval_codes, evaluations = read_out_text(folder / "Evaluate.OUT")[0]
    leaves = read_out_text(folder / "Leaves.OUT")
    phases = read_out_text(folder / "Phases.OUT")
    tables = {filename: read_out_text(folder / filename) for filename in DAILY}
    assert all(len(rows) == RUNS[filex] for rows in tables.values())
    for run in range(1, RUNS[filex] + 1):
        (result,) = session.run(
            **inputs(filex, run), model="CSCRP048", observed=observed, observed_daily=daily
        )
        assert result.summary.site["MODEL"] == "CSCRP048"
        summary = read_summary(folder / "Summary.OUT", run - 1)
        assert int(summary.pop("TRNO")) == run
        assert len(summary) == 83
        compare("Summary.OUT", result.summary.values, summary, run, None)
        assert list(result.evaluate) == eval_codes
        compare("Evaluate.OUT", result.evaluate, evaluations[run - 1], run, None)
        assert list(result.plant_sum) == list(plants[run - 1])
        compare("Plantsum.OUT", result.plant_sum, plants[run - 1], run, None)
        for name, actual, reference_table in [
            ("Phases.OUT", result.phases, phases),
            ("Leaves.OUT", result.leaves["LEAVES"], leaves),
        ]:
            _, _, codes, records = reference_table[run - 1]
            assert list(actual[0]) == codes
            for day, (row, record) in enumerate(zip(actual, records, strict=True)):
                compare(name, row, record, run, day)
        for filename, attr in DAILY.items():
            _, _, codes, records = tables[filename][run - 1]
            rows = getattr(result, attr)
            assert len(rows) == len(records) > 0, (run, filename)
            assert list(rows[0]) == codes
            for day, (row, record) in enumerate(zip(rows, records, strict=True)):
                compare(filename, row, record, run, day)


@pytest.mark.parametrize("filex", RUNS)
@pytest.mark.parametrize("disease", ["Y", "R"])
def test_disease_stops_before_rate(filex, disease):
    """Each stock executable stopped with an empty file name in CSDISEASE.for:292."""
    kw = inputs(filex, 1)
    exp = kw["experiment"]
    switches = exp.simulation_control(exp.treatment(1).sm)
    switches.general.smodel = "CSCRP048"
    switches.options.dises = disease
    with pytest.raises(FileNotFoundError, match=rf"CSCRP DISES={disease}.*CSDISEASE.for:292"):
        simulate(**kw)


@pytest.mark.parametrize(
    "height,expected",
    [
        (
            15.25,
            (0.131689995527, 0.0897639393806, 0.047126069665, 0.0863540917635, 0.0453359037638),
        ),
        (
            122.0,
            (0.131689637899, 0.0112204551697, 0.0112204551697, 0.0107942819595, 0.0107941627502),
        ),
        (
            411.75,
            (
                0.131690263748,
                0.00664925575256,
                0.00664925575256,
                0.00639653205872,
                0.00639653205872,
            ),
        ),
    ],
)
def test_canopy_layers(height, expected):
    """Direct gfortran calls of Cscrplayers and Yvalxy, also testing the 30-layer limit."""
    from types import SimpleNamespace

    from cropsimpy.core.fortran import single as f
    from cropsimpy.crops.cscrp.physics import canopy_layers

    profile = [0.0, 0.0, 50.0, 100.0, *[-99.0] * 7]
    state = SimpleNamespace(
        chtpc=profile,
        clapc=profile,
        pltpop=130.0,
        lai=f(0.13689),
        canht=height,
        lnumsg=3,
        lap=[0.0, 2.25, f(3.42), f(5.56)],
        laps=[0.0, 0.5, f(0.2), 0.0],
        lapp=[0.0, f(0.1), 0.0, f(0.3)],
    )
    canopy_layers(state)
    assert [state.laia, *state.lail[1:3], *state.laila[1:3]] == list(map(f, expected))


@pytest.fixture(scope="module")
def diagnostics(tmp_path_factory):
    folder = tmp_path_factory.mktemp("diagnostics")
    with ZipFile(DATA / "cscrp/diagnostics.zip") as archive:
        archive.extractall(folder)
    return folder


RESPONSES = {
    "Phenols.OUT": "phenology_simulated",
    "Phenolm.OUT": "phenology_measured",
    "Plantres.OUT": "plant_res",
    "Plantrem.OUT": "plant_rem",
    "Plantera.OUT": "plant_errors_a",
    "Evaluate.OUT": "evaluate",
}
for filename in ("Plantres.OUT", "Plantrem.OUT"):
    INTEGERS[filename] = {
        "HWAM",
        "H#AM",
        "H#GM",
        "T#AM",
        "CWAM",
        "VWAM",
        "RWAM",
        "TNAM",
        "CNAM",
        "HNAM",
        "NICM",
        "PRCP",
    }
INTEGERS["Plantera.OUT"] = {"HWAH", "H#AM", "S#AM", "CWAM", "VWAM", "CNAM", "HNAM"}


@pytest.mark.parametrize("filex", RUNS)
def test_detailed_reports(diagnostics, filex):
    """All FileA and FileT observations with VBOSE=A, including the error report."""
    folder = diagnostics / "verbose" / filex[:8]
    session = Session("A", outputs=[*RESPONSES, "Measured.OUT", "Plantert.OUT"])
    tables = {file: read_out_text(folder / file)[0] for file in RESPONSES}
    observed = read_observed(INPUTS / (filex[:-1] + "A"))
    filet = INPUTS / (filex[:-1] + "T")
    daily = read_observed(filet) if filet.exists() else []
    rows = read_out_text(folder / "Measured.OUT")
    expected = rows[0][-1] if rows else []
    if daily:
        # The distributed cases leave a title but no records in Plantert.OUT.
        assert not read_out_text(folder / "Plantert.OUT")
    for run in range(1, RUNS[filex] + 1):
        kw = inputs(filex, run)
        exp = kw["experiment"]
        exp.simulation_control(exp.treatment(run).sm).outputs.vbose = "A"
        (result,) = session.run(**kw, model="CSCRP048", observed=observed, observed_daily=daily)
        for name, attribute in RESPONSES.items():
            _, _, codes, records = tables[name]
            row = getattr(result, attribute)
            assert list(row) == codes
            compare(name, row, records[run - 1], run, None)
        records = [row for row in expected if int(row["TRNO"]) == run]
        for index, (row, record) in enumerate(zip(result.measured, records, strict=True)):
            assert list(row) == list(record)
            compare("Measured.OUT", row, record, run, index)
        assert result.plant_errors_t == []


@pytest.mark.parametrize("variant", ["potential", "nonit", "photoM", "photoI", "frop"])
@pytest.mark.parametrize("filex", RUNS)
def test_method_variants(diagnostics, filex, variant):
    """Sweep model options independently against stock DSSAT A runs."""
    folder = diagnostics / variant / filex[:8]
    session = Session("A", outputs=["Summary.OUT", "Plantsum.OUT"])
    plants = list(plant_summaries(folder))
    for run in range(1, RUNS[filex] + 1):
        kw = inputs(filex, run)
        exp = kw["experiment"]
        controls = exp.simulation_control(exp.treatment(run).sm)
        if variant in ("potential", "nonit"):
            controls.options.nitro = "N"
            if variant == "potential":
                controls.options.water = "N"
        elif variant == "frop":
            controls.outputs.fropt = 5
        else:
            controls.methods.photo = variant[-1]
        (result,) = session.run(**kw, model="CSCRP048")
        reference = read_summary(folder / "Summary.OUT", run - 1)
        assert int(reference.pop("TRNO")) == run
        compare("Summary.OUT", result.summary.values, reference, run, None)
        compare("Plantsum.OUT", result.plant_sum, plants[run - 1], run, None)
