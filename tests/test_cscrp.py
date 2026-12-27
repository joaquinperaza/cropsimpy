"""CROPSIM wheat and barley vs DSSAT-CSM 4.8.6.4, mode A, all five FileX files."""

import re
import struct
from dataclasses import replace
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, arguments, read_summary

from cropsimpy.core.fortran import nint
from cropsimpy.core.outputs import dssat_outputs
from cropsimpy.core.phases import Phase
from cropsimpy.core.session import Session
from cropsimpy.core.simulation import Land, SimulationResult, simulate
from cropsimpy.io.csvout import write_csv
from cropsimpy.io.observed import read_observed
from cropsimpy.io.out import read_balance_report, read_out_text, read_run_table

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
    "Summary.OUT": {"OCTAM", "OCAM"},  # OPSUM.for:1389-1390
    # Soil/GHG/GHG_mod.for:743-747 applies NINT before the integer fields.
    "GHG.OUT": {"CO2GED", "CO2END", "CO2EC", "CO2ENC", "CCEQC", "NCEQC", "MCEQC", "TCEQC"},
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


@pytest.fixture(scope="module")
def reports(tmp_path_factory):
    folder = tmp_path_factory.mktemp("cscrp_reports")
    with ZipFile(DATA / "cscrp/reports.zip") as archive:
        archive.extractall(folder)
    return folder


def check_overview(folder, texts):
    """All lines including OPHEAD. Only the run clock and trailing blanks may change."""

    def normalize(text):
        return [re.sub(r"(?<=-HEAD)  [A-Z]{3} .*", "", line.rstrip()) for line in text.splitlines()]

    expected = (folder / "OVERVIEW.OUT").read_text(encoding="utf8")
    assert normalize("".join(texts)) == normalize(expected)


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
def test_all_treatments(reference, reports, filex):
    """One session per FileX, including SNXD carried over by CRP_VarInit."""
    folder = reference / filex[:8]
    session = Session(
        "A",
        outputs=[
            "Summary.OUT",
            *DAILY,
            "Plantsum.OUT",
            "Leaves.OUT",
            "Phases.OUT",
            "Evaluate.OUT",
            "OVERVIEW.OUT",
        ],
    )
    overviews = []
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
        overviews.append(result.overview)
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
    check_overview(reports / "refs" / filex[:8], overviews)


def daylength_factors(monkeypatch, tmp_path, case, threshold=None, exponent=None):
    """The daylength factor of each day of treatment 1 of RORO7401, in DSSAT-CSM and here.

    A build of DSSAT-CSM whose CRP_Growth writes the date and DF and DFNEXT in hexadecimal
    ran ``dscsm048 CSCRP048 C RORO7401.WHX 1``, with the species file as it is (``stock``)
    or with another photoperiod threshold (PPTHR) and exponent (PPEXP).
    """
    from cropsimpy.crops.cscrp import model
    from cropsimpy.crops.genotype import Species

    with ZipFile(DATA / "cscrp_daylength_factor.zip") as archive:
        lines = archive.read(f"{case}.txt").decode().splitlines()
    expected = {int(day): (df, following) for day, df, following, *_ in map(str.split, lines)}
    kw = inputs("RORO7401.WHX", 1)
    if threshold is not None:
        text = (INPUTS / "WHCRP048.SPE").read_text(encoding="latin1").split("\n")
        at = next(i for i, line in enumerate(text) if line.startswith("@PPFPE PPTHR PPSEN PPEXP"))
        row = text[at + 2]
        text[at + 2] = row[:6] + f"{threshold:6.1f}" + row[12:18] + f"{exponent:6.1f}" + row[24:]
        (tmp_path / "WHCRP048.SPE").write_text("\n".join(text), encoding="latin1", newline="")
        kw["species"] = Species.from_spe(tmp_path / "WHCRP048.SPE")
    found = {}
    growth = model.growth

    def recorded(s):
        growth(s)
        found[s.yeardoy] = tuple(struct.pack(">f", x).hex().upper() for x in (s.df, s.dfnext))

    monkeypatch.setattr(model, "growth", recorded)
    return expected, found, lambda: simulate(**kw, model="CSCRP048")


def test_the_daylength_factor_has_the_bits_of_dssat(monkeypatch, tmp_path):
    # (PPTHR-DAYLT)**PPEXP: the exponent is a variable, read from the species file, and the
    # program calls powf, whose square is not always the rounded product. On day 26 of 1975
    # the product gives 0x3E24A0E0.
    expected, found, run = daylength_factors(monkeypatch, tmp_path, "stock")
    run()
    assert len(expected) == 268
    assert expected[1975026][0] == "3E24A0D8"
    assert {day: found[day] for day in expected} == expected


@pytest.mark.parametrize(("exponent", "days"), [(2, 243), (3, 256)])
def test_a_day_longer_than_the_photoperiod_threshold(monkeypatch, tmp_path, exponent, days):
    # With a threshold of 14 h the days of spring are longer (97 and 110 days of these runs):
    # powf raises the negative difference to a whole exponent, and the factor is limited to
    # the interval from 0 to 1
    expected, found, run = daylength_factors(
        monkeypatch, tmp_path, f"threshold14_exponent{exponent}", 14.0, float(exponent)
    )
    run()
    assert len(expected) == days
    assert {day: found[day] for day in expected} == expected


def test_a_longer_day_with_an_exponent_that_is_not_whole_stops_as_dssat(monkeypatch, tmp_path):
    # powf gives no number for a negative base and an exponent of 1.5: DSSAT-CSM stops with a
    # floating-point exception the first day that is longer than the threshold (1975093)
    expected, found, run = daylength_factors(
        monkeypatch, tmp_path, "threshold14_exponent1.5", 14.0, 1.5
    )
    with pytest.raises(FloatingPointError, match="PPEXP"):
        run()
    assert max(expected) == max(found) == 1975092
    assert {day: found[day] for day in expected} == expected


def test_cropsim_takes_the_evaporation_of_the_soil_alone(monkeypatch, tmp_path):
    # plant.for gives CSCRP the evaporation from the soil (ES), which CRP_Growth adds to the
    # water that the roots take before its fifth call of EVAPO. With residue on the surface
    # the mulch evaporates too, and the two are not the same number: treatment 1 of KSAS8101
    # with its 6500 kg/ha of residue left on the soil (ICRIP = 0),
    # `dscsm048 CSCRP048 C KSAS8101.WHX 1`.
    from cropsimpy.crops.cscrp import model
    from cropsimpy.management import Experiment

    with ZipFile(DATA / "cscrp_surface_residue.zip") as archive:
        archive.extractall(tmp_path)
    kw = inputs("KSAS8101.WHX", 1)
    kw["experiment"] = Experiment.from_filex(tmp_path / "KSAS8101.WHX")
    given = {}
    growth = model.growth

    def recorded(s):
        growth(s)
        given[s.yeardoy] = s.es

    monkeypatch.setattr(model, "growth", recorded)
    files = {"ET.OUT": "et", "PlantGro.OUT": "daily"}
    (result,) = Session("A", outputs=["Summary.OUT", *files]).run(**kw, model="CSCRP048")
    for name, attribute in files.items():
        ((_, _, codes, printed),) = read_out_text(tmp_path / name)
        rows = getattr(result, attribute)
        assert len(rows) == len(printed) and list(rows[0]) == codes
        for day, (row, line) in enumerate(zip(rows, printed, strict=True)):
            compare(name, row, line, 1, day)
    ((_, _, _, printed),) = read_out_text(tmp_path / "ET.OUT")
    days = {int(line["YEAR"]) * 1000 + int(line["DOY"]): line for line in printed}
    assert len(printed) == 261 and len(given) > 200
    for day, soil in given.items():
        assert f"{soil:.3f}" == days[day]["ESAA"], (day, soil, days[day]["ESAA"])
    # On most of those days the mulch evaporates as well
    assert sum(float(days[day]["EMAA"]) > 0.0 for day in given) > 150


@pytest.mark.parametrize("filex", RUNS)
@pytest.mark.parametrize("disease", ["Y", "R", "O", "D", "1", "y", "."])
def test_disease_stops_before_rate(filex, disease):
    """Each stock executable stopped with an empty file name in CSDISEASE.for:292.

    CSCRP.for:261 calls Disease with every option but N: with O, the ozone damage of other crop
    models, as well.
    """
    kw = inputs(filex, 1)
    exp = kw["experiment"]
    switches = exp.simulation_control(exp.treatment(1).sm)
    switches.general.smodel = "CSCRP048"
    switches.options.dises = disease
    message = rf"CSCRP DISES={re.escape(disease.upper())}: CSDISEASE.for:292"
    with pytest.raises(FileNotFoundError, match=message):
        simulate(**kw)


@pytest.mark.parametrize("filex", RUNS)
def test_a_blank_disease_option_stops_the_season(filex):
    """The stock executable stopped in CRP_SeasInit.for:186 (lower bound 0 of ISWDIS), and with a
    small n it runs as with N."""
    kw = inputs(filex, 1)
    exp = kw["experiment"]
    switches = exp.simulation_control(exp.treatment(1).sm)
    switches.general.smodel = "CSCRP048"
    switches.options.dises = None
    with pytest.raises(IndexError, match=r"DISES is blank.*CRP_SeasInit\.for:186"):
        simulate(**kw)
    switches.options.dises = "n"
    assert simulate(**kw).summary["HWAM"] > 0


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


DETAILED_DAILY = {
    "SoilWater.OUT": "soil_water_layers",
    "SoilOrg.OUT": "soil_organic",
    "SoilDyn.OUT": "soil_dynamics",
    "GHG.OUT": "ghg",
    "N2O.OUT": "n2o",
}
BALANCES = {
    "SoilWatBal.OUT": "soil_water_balance",
    "SoilNiBal.OUT": "inorganic_n_balance",
    "SoilNoBal.OUT": "organic_n_balance",
    "SoilCBal.OUT": "carbon_balance",
}
TOTALS = {
    "SWBalSum.OUT": "water_balance_summary",
    "SoilCBalSum.OUT": "carbon_balance_summary",
    "SoilNBalSum.OUT": "n_balance",
}


def _totals(path):
    lines = path.read_text(encoding="latin1").splitlines()
    codes = next(line for line in lines if line.startswith("@"))[1:].split()
    return [
        dict(zip(codes, line.split(), strict=True))
        for line in lines
        if line.strip() and line.split()[0].isdigit()
    ]


@pytest.mark.parametrize("filex", RUNS)
def test_detailed_reports(diagnostics, reports, filex):
    """All FileA and FileT observations with VBOSE=A, including the error report."""
    folder = diagnostics / "verbose" / filex[:8]
    details = reports / "verbose" / filex[:8]
    session = Session(
        "A",
        outputs=[
            *RESPONSES,
            *DETAILED_DAILY,
            *BALANCES,
            *TOTALS,
            "OVERVIEW.OUT",
            "Measured.OUT",
            "Plantert.OUT",
        ],
    )
    overviews = []
    gases_and_soil = {name: read_out_text(details / name) for name in DETAILED_DAILY}
    balances = {name: read_balance_report(details / name) for name in BALANCES}
    totals = {name: _totals(details / name) for name in TOTALS}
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
        overviews.append(result.overview)
        for name, attribute in DETAILED_DAILY.items():
            _, _, codes, records = gases_and_soil[name][run - 1]
            actual = getattr(result, attribute)
            assert list(actual[0]) == codes
            for day, (row, record) in enumerate(zip(actual, records, strict=True)):
                compare(name, row, record, run, day)
        for name, attribute in BALANCES.items():
            report = getattr(result, attribute)
            reference = balances[name][run - 1]
            for day, (row, record) in enumerate(zip(report["daily"], reference.rows, strict=True)):
                assert list(row) == reference.columns
                compare(name, row, record, run, day)
            assert [line.rstrip() for line in report["season"].splitlines()] == [
                line.rstrip() for line in reference.season
            ]
        for name, attribute in TOTALS.items():
            row = getattr(result, attribute)
            record = totals[name][run - 1]
            if name == "SoilNBalSum.OUT":
                # SoilNBalSum stores only the numeric columns in SimulationResult.
                assert list(record.values())[:4] == [str(run), filex, str(run), filex[-3:-1]]
                record = dict(list(record.items())[4:])
            assert list(row) == list(record)
            compare(name, row, record, run, None)
    check_overview(details, overviews)


@pytest.mark.parametrize("filex", RUNS)
def test_csv_reports(reports, filex):
    """The eight actual G0 files, at all significant digits, in one session per FileX."""
    folder = reports / "csv" / filex[:8]
    csv_files = {p.name for p in folder.glob("*.csv")}
    assert len(csv_files) == 8
    crop_files = {"PlantGro.OUT", "PlantN.OUT", "PlantGr2.OUT", "PlantGrf.OUT", "Evaluate.OUT"}
    session = Session("A", outputs=[*csv_files, *crop_files, "OVERVIEW.OUT"])
    observed = read_observed(INPUTS / (filex[:-1] + "A"))
    filet = INPUTS / (filex[:-1] + "T")
    daily = read_observed(filet) if filet.exists() else []
    results = []
    for run in range(1, RUNS[filex] + 1):
        kw = inputs(filex, run)
        exp = kw["experiment"]
        exp.simulation_control(exp.treatment(run).sm).outputs.fmopt = "C"
        (result,) = session.run(**kw, model="CSCRP048", observed=observed, observed_daily=daily)
        results.append(result)
        written = dssat_outputs(session.land)
        assert {name for name in written if name.endswith(".csv")} == csv_files
        assert crop_files <= written
    for name in crop_files:
        assert write_csv(results, name.lower().replace(".out", ".csv")) is None
    for name in sorted(csv_files):
        expected = (folder / name).read_text(encoding="latin1")
        assert write_csv(results, name) == expected, name
    check_overview(folder, [result.overview for result in results])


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


def test_previous_mulch_evaporation_only_reaches_initial_balance(reports):
    """WBAL sees the last value before SPAM clears it for the first RATE (LAND.for:239-254)."""
    filex = "KSAS8101.WHX"
    session = Session("A", outputs=["SoilWatBal.OUT"])
    session.run(**inputs(filex, 1), model="CSCRP048")
    last = session.land.mulch.mulchevap
    assert last > 0.0

    kw = inputs(filex, 2)
    exp = kw["experiment"]
    exp.simulation_control(exp.treatment(2).sm).outputs.vbose = "A"
    next_run = Land(**kw, model="CSCRP048", run=2, previous=session.land, outputs=session.outputs)
    result = SimulationResult()
    next_run.run(Phase.SEASINIT, result)
    first = result.soil_water_balance["daily"][0]
    expected = read_balance_report(reports / "verbose" / filex[:8] / "SoilWatBal.OUT")[1]
    compare("SoilWatBal.OUT", first, expected.rows[0], 2, 0)
    assert first["MEVAP"] == last
    assert next_run.mulch.mulchevap == next_run.spam.em == 0.0


def _layer_case(treatment, count):
    """Subdivide the original KSAS soil without changing properties or total depth."""
    kw = inputs("KSAS8101.WHX", treatment)
    exp = kw["experiment"]
    exp.simulation_control(exp.treatment(treatment).sm).outputs.vbose = "A"
    depths = [5, 15, 20, 25, *range(30, 181, 10)]
    if count == 19:
        depths.remove(25)
    original = kw["soil"].layers
    kw["soil"].layers = [
        replace(next(layer for layer in original if layer.slb >= depth), slb=float(depth))
        for depth in depths
    ]
    return kw


def test_layer_boundary(tmp_path):
    """The reference completes six treatments with 19 layers and aborts on day 291 with 20."""
    with ZipFile(DATA / "cscrp/layer-limit.zip") as archive:
        archive.extractall(tmp_path)
    session = Session("A", outputs=["Summary.OUT"])
    for run in range(1, 7):
        (result,) = session.run(**_layer_case(run, 19), model="CSCRP048")
        assert session.land.soilprop.nlayr == 19
        reference = read_summary(tmp_path / "19/Summary.OUT", run - 1)
        assert int(reference.pop("TRNO")) == run
        compare("Summary.OUT", result.summary.values, reference, run, None)

    tables = {**DAILY, **DETAILED_DAILY}
    land = Land(**_layer_case(1, 20), model="CSCRP048", outputs=tables)
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    assert land.soilprop.nlayr == 20
    with pytest.raises(
        IndexError, match=r"CSCRP 1981291: SENWALG\(21\).*bound 20 in CRP_Integrate.for:465"
    ):
        while not land.ended:
            land.next_day()
            for phase in (Phase.RATE, Phase.INTEGR, Phase.OUTPUT):
                land.run(phase, result)
    assert land.yrdoy == 1981291 and phase is Phase.INTEGR
    state = land.plant.cscer.state
    assert state.ranc > state.rncx and state.pltpop > 0.0
    error = (tmp_path / "20/error.txt").read_text()
    assert "At line 465" in error and "Index '21' of dimension 1 of array 'senwalg'" in error
    for name, attribute in tables.items():
        _, _, codes, rows = read_out_text(tmp_path / "20" / name)[0]
        actual = getattr(result, attribute)
        assert list(actual[0]) == codes
        for day, (row, expected) in enumerate(zip(actual, rows, strict=True)):
            compare(name, row, expected, 1, day)


@pytest.mark.parametrize("case", ["roro7401_gnam", "roro7401_hnam"])
def test_the_error_of_the_grain_nitrogen(case):
    """HNAME of Plantera.OUT asks for GNAM, both the measured and the simulated one.

    ``CRP_Output`` reads the GNAM of the FileA only when it has no HNAM: with an HNAM there is no
    error. The simulated GNAM has a value from the maturity on, and no run resets it: the second
    crop, whose season ends with the weather, has the error of its missing HNAM (-99) because the
    crop before had a GNAM.
    """
    folder = DATA / "cscrp_errors" / case
    observed = read_observed(folder / "RORO7401.WHA")
    session = Session("A", outputs=["Plantera.OUT", "Plantres.OUT"])
    printed = {
        "plant_errors_a": read_out_text(folder / "Plantera.OUT")[0][3],
        "plant_res": read_out_text(folder / "Plantres.OUT")[0][3],
    }
    for run, treatment in enumerate((3, 4), 1):
        weather = ["RORO7401.WTH", "RORO7501.WTH"]
        kw = arguments(folder / "RORO7401.WHX", treatment, weather, "SOIL.SOL", "WHCRP048")
        (result,) = session.run(**kw, model="CSCRP048", observed=observed)
        for attribute, records in printed.items():
            name = "Plantera.OUT" if attribute == "plant_errors_a" else "Plantres.OUT"
            compare(name, getattr(result, attribute), records[run - 1], run, None)
    errors = [row["HNAME"] for row in printed["plant_errors_a"]]
    assert errors == (["-38", "-230"] if case == "roro7401_gnam" else ["-99", "-99"])


@pytest.mark.parametrize("name", ["Phenolm.OUT", "Plantrem.OUT", "Plantera.OUT", "Evaluate.OUT"])
def test_odd_measurements(name):
    """A FileA with values of zero, -9 and -99.9 for the missing ones, and days of the year.

    An HWAM of zero stays when there is no GWAM, but a GNPCM of zero becomes -99, and so does a
    number of grains below zero. A day of the year goes with the last two digits of the YEAR (that
    of the emergence does not), and a date of zero is one for the double ridges, not for the key
    stages. The FileT has GWAD before HWAD, and the yield of the third treatment, which the FileA
    does not have, is that of GWAD. Its maturity, a year before, has days after planting in
    Plantrem.OUT and no error in Plantera.OUT: Dapcalc changed the date when it counted them.
    """
    folder = DATA / "cscrp_odd_measurements"
    observed = read_observed(folder / "RORO7401.WHA")
    daily = read_observed(folder / "RORO7401.WHT")
    session = Session("A", outputs=[name])
    attribute = {
        "Phenolm.OUT": "phenology_measured",
        "Plantrem.OUT": "plant_rem",
        "Plantera.OUT": "plant_errors_a",
        "Evaluate.OUT": "evaluate",
    }[name]
    printed = read_run_table(folder / name)
    weather = ["RORO7401.WTH", "RORO7501.WTH"]
    for run, treatment in enumerate((2, 3, 5), 1):
        kw = arguments(folder / "RORO7401.WHX", treatment, weather, "SOIL.SOL", "WHCRP048")
        (result,) = session.run(**kw, model="CSCRP048", observed=observed, observed_daily=daily)
        actual = getattr(result, attribute)
        compare(
            name, actual[0] if isinstance(actual, list) else actual, printed[run - 1], run, None
        )


def test_a_measured_maturity_before_planting():
    """DSSAT-CSM divides by the days after planting of the MDAT, and stops when they are zero."""
    folder = DATA / "cscrp_odd_measurements"
    observed = read_observed(folder / "RORO7401.WHA")
    observed[0]["YEAR"] = 1974  # 240 is a day of 1974, and the crop is sown on day 310
    weather = ["RORO7401.WTH", "RORO7501.WTH"]
    kw = arguments(folder / "RORO7401.WHX", 2, weather, "SOIL.SOL", "WHCRP048")
    with pytest.raises(FloatingPointError, match="the measured maturity"):
        Session("A").run(**kw, model="CSCRP048", observed=observed)
