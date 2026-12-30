"""Flooded fields and methane, against DSSAT-CSM v4.8.6.4.

Bunds, puddling, percolation, flood irrigation to a depth and constant flood depths, the flood
water balance with its runoff over the bunds, the nitrogen of the flood water (fertilizer
applied into it, its algae, ammonia lost, N lost with the water over the bunds) and the
nitrogen switches that act on it (``NSWIT`` 7 and 10), with the methane that a flooded or a
wet soil emits and the daily greenhouse gas report. The reference runs here are variants of
the wheat, barley and maize experiments. DSSAT-CSM ran each of them, and every day and column of the
daily output files that the folder keeps is compared at the precision DSSAT printed, with the
management events and the end-of-season results. See the section "Flooded fields and methane"
of ``tests/data/README.md``.
"""

from array import array
from dataclasses import dataclass
from functools import cache
from pathlib import Path

import pytest
from conftest import DATA, INPUTS, differences, event_differences, printed_tolerance, read_summary

from cropsimpy.core.fortran import single
from cropsimpy.core.simulation import Land, simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.filex import read_filex
from cropsimpy.io.out import read_mgmtevent, read_out_text
from cropsimpy.management.experiment import Experiment
from cropsimpy.management.flood import FloodWat
from cropsimpy.soil.floodn import FloodChem
from cropsimpy.soil.methane import STEPS, Methane, _thomas
from cropsimpy.soil.oxlayer import OxLayer
from cropsimpy.soil.soil import Soil
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.weather.weather import Weather

# Daily output files of DSSAT and the lists of records that cropsimpy gives for them
ATTRIBUTES = {
    "FloodW.OUT": "flood",
    "FloodN.OUT": "flood_n",
    "Methane.OUT": "methane",
    "GHG.OUT": "ghg",
    "PlantGro.OUT": "daily",
    "PlantN.OUT": "plant_n",
    "SoilNi.OUT": "soil_n",
    "N2O.OUT": "n2o",
    "SoilWat.OUT": "soil_water",
    "ET.OUT": "et",
    "SoilTemp.OUT": "soil_temperature",
    "Mulch.OUT": "mulch",
    "Weather.OUT": "weather",
    "MgmtOps.OUT": "management",
}
# The value of Summary.OUT that is not compared: the treatment number, which identifies the
# line.
NOT_COMPUTED = {"TRNO"}


@dataclass
class Run:
    """A reference run: a treatment of an experiment file in its folder under tests/data."""

    folder: str
    filex: str
    treatment: int
    nswit: int | None = None  # A nitrogen switch that the experiment file cannot give

    @property
    def path(self) -> Path:
        return DATA / self.folder


def wheat(folder: str, **more) -> Run:
    """A variant of ``KSAS8101.WHX`` treatment 3: wheat, Ashland, Kansas, 1981-82."""
    return Run(folder, "KSAS8101.WHX", 3, **more)


def maize(folder: str, treatment: int = 1, **more) -> Run:
    """A variant of ``UFGA8201.MZX``: maize, Gainesville, Florida, 1982."""
    return Run(folder, "UFGA8201.MZX", treatment, **more)


RUNS = [
    # Maize: puddled, flooded to a constant depth with percolation, then to a depth (the crop
    # does not survive the flood); with bunds but not puddled, its irrigations replaced by the
    # flood irrigations (dates, and automatic irrigation); bunds and puddling without
    # irrigation (IRRIG = N): no flood ever, but the flood output.
    maize("ufga8201_flood_trt1"),
    maize("ufga8201_bund_trt4", 4),
    maize("ufga8201_bund_auto_trt4", 4),
    maize("ufga8201_flood_none_trt1"),
    # With bunds, without the N balance: no N in the flood water, no methane.
    maize("ufga8201_bund_water_trt4", 4),
    # Wheat with bunds, puddled, a constant flood depth that ends, floods to a depth, and
    # fertilizer into the flood water by several methods.
    wheat("ksas8101_flood_trt3"),
    # The same without the loss of ammonia from the flood water (NSWIT = 7).
    wheat("ksas8101_flood_nswit7_trt3"),
    # Bunds of 20 mm: the flood goes over them, with its N.
    wheat("ksas8101_flood_low_bund_trt3"),
    # The same without the loss of N over the bunds (NSWIT = 10, which DSSAT reads from no
    # experiment file: the reference run forced it, see the README).
    wheat(
        "ksas8101_flood_nswit10_trt3",
        nswit=10,
    ),
    # The flood operations on days after planting (IRRIG = D).
    wheat("ksas8101_flood_dap_trt3"),
    # A water table under the flooded field.
    wheat("ksas8101_flood_wtable_trt3"),
    # The soil evaporation of Suleiman and Ritchie under the flood water.
    wheat("ksas8101_flood_mesev_s_trt3"),
    # An old experiment file: a permanent flood given by the fourth column of a bund record.
    wheat("ksas8101_flood_iirv_trt3"),
    # Bunds without puddling: floods to a depth that infiltrate as rain does.
    wheat("ksas8101_flood_unpuddled_trt3"),
    # Barley with bunds, flooded twice, with fertilizer into the flood water.
    Run("iebr8201_flood_trt3", "IEBR8201.BAX", 3),
    # The flood operations in potential production: nothing is flooded.
    wheat("ksas8101_flood_potential_trt3"),
    # Methane of upland fields: a water table at 90 cm under maize, and barley.
    Run("iuaf9901_methane_wt90_trt4", "IUAF9901.MZX", 4),
    Run("mtbo7701_methane_trt1", "MTBO7701.BAX", 1),
]
BY_FOLDER = {run.folder: run for run in RUNS}

GENOTYPES = {"WH": "WHCER048", "BA": "BACER048", "MZ": "MZCER048"}


def first_of(folder: Path, name: str) -> Path:
    """Return the file of a run folder, or of tests/data/inputs if the folder lacks it."""
    return folder / name if (folder / name).exists() else INPUTS / name


def arguments(run: Run) -> dict:
    """Return the arguments of ``simulate`` for a run."""
    experiment = Experiment.from_filex(run.path / run.filex)
    if run.nswit is not None:
        experiment.simulation_control(1).methods.nswit = run.nswit
    treatment = experiment.treatment(run.treatment)
    entry = experiment.cultivar(treatment.cu)
    field_ = experiment.field(treatment.fl)
    year = experiment.simulation_control(treatment.sm).general.sdate.year
    genotype = GENOTYPES[entry.cr]
    cultivar = Cultivar.from_cul(first_of(run.path, f"{genotype}.CUL"), entry.ingeno)
    names = [f"{field_.wsta.strip()[:4]}{(year + k) % 100:02d}01.WTH" for k in range(2)]
    weather = [path for name in names if (path := first_of(run.path, name)).exists()]
    for sol in ("SOIL.SOL", "IB.SOL", "MZ.SOL"):
        try:
            soil = Soil.from_sol(INPUTS / sol, field_.id_soil)
            break
        except KeyError:
            continue
    return {
        "experiment": experiment,
        "treatment": run.treatment,
        "weather": Weather.from_wth(*weather),
        "soil": soil,
        "cultivar": cultivar,
        "ecotype": Ecotype.from_eco(first_of(run.path, f"{genotype}.ECO"), cultivar.eco),
        "species": Species.from_spe(first_of(run.path, f"{genotype}.SPE")),
    }


@cache
def result(folder: str):
    return simulate(**arguments(BY_FOLDER[folder]))


def daily_files():
    """The pairs of a run and a daily file of DSSAT that its folder keeps."""
    return [
        pytest.param(run, name, id=f"{run.folder}-{name}")
        for run in RUNS
        for name in ATTRIBUTES
        if (run.path / name).exists()
    ]


@pytest.mark.parametrize(("run", "name"), daily_files())
def test_every_day_and_column_of_the_daily_files_matches_dssat(run, name):
    ((_, _, codes, expected),) = read_out_text(run.path / name)
    simulated = getattr(result(run.folder), ATTRIBUTES[name])
    assert len(simulated) == len(expected)
    # The columns that the options turn on in DSSAT, and no others, in its order.
    assert list(simulated[0]) == codes
    found = differences(expected, simulated, codes)
    assert found == [], f"{len(found)} differences:\n" + "\n".join(found[:20])


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
def test_cropsimpy_writes_the_flood_and_methane_files_that_dssat_writes(run):
    # FloodW.OUT with bunds and the water balance; FloodN.OUT with bunds and the N balance;
    # Methane.OUT and GHG.OUT with the N balance. The folders keep every one DSSAT wrote.
    simulated = result(run.folder)
    experiment = Experiment.from_filex(run.path / run.filex)
    options = experiment.simulation_control(1).options
    bunds = any(
        event.irop == "IR009"
        for level in experiment.irrigations
        if level.level == experiment.treatment(run.treatment).mi
        for event in level.events
    )
    water, nitrogen = options.water == "Y", options.nitro == "Y"
    assert bool(simulated.flood) == (bunds and water) == (run.path / "FloodW.OUT").exists()
    assert bool(simulated.flood_n) == (bunds and nitrogen)
    assert bool(simulated.methane) == bool(simulated.ghg) == nitrogen


@pytest.mark.parametrize(
    "run",
    [run for run in RUNS if (run.path / "MgmtEvent.OUT").exists()],
    ids=lambda run: run.folder,
)
def test_the_management_events_match_dssat(run):
    # The flood operations are irrigation events: bund heights, percolation rates, puddling and
    # flood depths are written with their amounts.
    (expected,) = read_mgmtevent(run.path / "MgmtEvent.OUT")
    assert event_differences(expected, result(run.folder).management_events) == []


@pytest.mark.parametrize("run", RUNS, ids=lambda run: run.folder)
def test_season_results_match_dssat_summary(run):
    expected = read_summary(run.path / "Summary.OUT")
    summary = result(run.folder).summary
    missing = [code for code in expected if code not in summary and code not in NOT_COMPUTED]
    assert missing == []
    differ = [
        code
        for code, printed in expected.items()
        if code in summary and abs(summary[code] - float(printed)) > printed_tolerance(printed)
    ]
    assert differ == []


@pytest.mark.parametrize(
    "run", [run for run in RUNS if (run.path / "SoilNBalSum.OUT").exists()], ids=str
)
def test_nitrogen_balance_of_the_soil_matches_dssat(run):
    # A field with bunds: the N of the flood water and of its algae, and the N lost with the
    # water over the bunds (RNRO). DSSAT's inorganic and organic balances of a flooded field
    # are not zero (the README explains why), and cropsimpy gives the same.
    lines = (run.path / "SoilNBalSum.OUT").read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    expected = dict(zip(header[4:], lines[-1].split()[4:]))
    balance = result(run.folder).n_balance
    assert len(expected) == len(balance) == 26
    for code, printed in expected.items():
        assert f"{balance[code]:.2f}" == printed, code


# ----------------------------------------------------------------------------------------------
# What the runs show


def read_methane_inputs(path: Path) -> list[tuple]:
    """Read the inputs of DSSAT's methane module, day by day, as the instrumented run wrote them.

    Each day: the date, the number of layers, the flood depth and the drainage, then the CO2 of
    the surface, then for each layer the CO2 of the decomposition, the water content, the root
    length density, the bulk density, the thickness and the buffer added by the fertilizer.
    """
    lines = path.read_text().splitlines()
    days = []
    k = 0
    while k < len(lines) and lines[k].strip():
        yrdoy, nlayr, flood, drain = lines[k].split()
        nlayr = int(nlayr)
        columns = [[0.0] for _ in range(6)]
        for line in lines[k + 2 : k + 2 + nlayr]:
            for column, text in zip(columns, line.split(), strict=True):
                column.append(float(text))
        newco2 = [float(lines[k + 1]), *columns[0][1:]]
        days.append((int(yrdoy), float(flood), float(drain), newco2, *columns[1:]))
        k = k + 2 + nlayr
    return days


def test_coupled_flood_and_soil_supply_dssats_daily_methane_inputs(monkeypatch):
    # A stale dry-day UPFLOW changes nitrate transport on the first wet day.
    # The subsequent change in root length can shift the methane solver's
    # stopping point even if the root profile still prints identically.
    run = BY_FOLDER["ksas8101_flood_trt3"]
    days = iter(read_methane_inputs(run.path / "MethaneInputs.txt"))
    rate = Methane.rate

    def check(self, sw, rlv, newco2, drain, flood, addbuffer):
        date, depth, drainage, *profiles = next(days)
        assert single(flood) == single(depth), date
        assert single(drain) == single(drainage), date
        observed = (newco2, sw, rlv, self.soilprop.bd, self.soilprop.dlayr, addbuffer)
        names = ("newCO2", "SW", "RLV", "BD", "DLAYR", "AddBuffer")
        for name, expected, values in zip(names, profiles, observed, strict=True):
            first = 0 if name == "newCO2" else 1
            for layer in range(first, len(expected)):
                assert single(values[layer]) == single(expected[layer]), (date, name, layer)
        return rate(self, sw, rlv, newco2, drain, flood, addbuffer)

    monkeypatch.setattr(Methane, "rate", check)
    simulate(**arguments(run))
    assert next(days, None) is None


def test_the_methane_module_gives_dssats_results_with_dssats_inputs():
    # The methane of a flooded field depends on where the iterations of the steady-state model
    # stop, which the rounding of the inputs in their last bit decides. Given the inputs that
    # DSSAT's methane module received every day of a flooded season (MethaneInputs.txt), the
    # methane module gives every value of DSSAT's Methane.OUT.
    run = BY_FOLDER["ksas8101_flood_trt3"]
    soilprop = Land(**arguments(run)).soilprop
    methane = Methane(soilprop, "Y", first_run=True)
    methane.seasinit()
    ((_, _, codes, expected),) = read_out_text(run.path / "Methane.OUT")
    days = read_methane_inputs(run.path / "MethaneInputs.txt")
    assert len(days) == len(expected) == 261
    pad = [0.0] * 20
    simulated = []
    for yrdoy, flood, drain, newco2, sw, rlv, bd, dlayr, addbuffer in days:
        assert dlayr[1:] == soilprop.dlayr[1 : len(dlayr)]
        soilprop.bd[1 : len(bd)] = bd[1:]
        methane.rate(sw + pad, rlv + pad, newco2 + pad, drain, flood, addbuffer + pad)
        methane.integr()
        simulated.append({"YEAR": yrdoy // 1000, "DOY": yrdoy % 1000} | methane.daily_output())
    assert differences(expected, simulated, codes[3:]) == []


def test_the_faster_solver_of_methane_gives_the_results_of_the_literal_translation():
    # The steady-state model of methane is solved by a faster version of the literal
    # translation of the Fortran (ArahModel.literal), which must give the same values to the
    # last bit. Sixteen days of the flooded season above, from five days before its flood,
    # solved both ways from the same start.
    run = BY_FOLDER["ksas8101_flood_trt3"]
    soilprop = Land(**arguments(run)).soilprop
    days = read_methane_inputs(run.path / "MethaneInputs.txt")[17:33]
    assert [flood > 0.0 for _, flood, *_ in days] == [False] * 5 + [True] * 11
    fast = Methane(soilprop, "Y", first_run=True)
    literal = Methane(soilprop, "Y", first_run=True)
    literal.model.literal = True
    pad = [0.0] * 20

    def bits(values) -> bytes:
        return array("d", list(values)).tobytes()

    for methane in (fast, literal):
        methane.seasinit()
    for _, flood, drain, newco2, sw, rlv, bd, _, addbuffer in days:
        soilprop.bd[1 : len(bd)] = bd[1:]
        for methane in (fast, literal):
            methane.rate(sw + pad, rlv + pad, newco2 + pad, drain, flood, addbuffer + pad)
            methane.integr()
        assert bits(fast.daily_output().values()) == bits(literal.daily_output().values())
        assert [bits(row) for row in fast.model.yy] == [bits(row) for row in literal.model.yy]
        assert bits(vars(fast.model.meth).values()) == bits(vars(literal.model.meth).values())


def test_a_null_pivot_at_the_last_depth_takes_what_the_array_had_above():
    # Thomas (Methmod.for) sets e(steps) = e(steps-1) before it computes e(steps-1)
    size = STEPS + 1
    a, c = [0.0] * size, [0.0] * size
    b, d = [1.0] * size, [-1.0] * size
    b[STEPS] = 0.0
    errors = [0.0] * size
    errors[STEPS - 1] = 0.25
    _thomas(a, b, c, d, errors)
    assert errors[1:] == [1.0] * (STEPS - 1) + [0.25]


def test_a_constant_flood_depth_needs_puddling():
    # DSSAT stops on the day of the IR011 operation of a field that is not puddled: "Must set
    # puddling and bund height to maintain a permanent flood pool. IROP 11 must also include
    # IROP 9 & 10." (ERROR.OUT: "Invalid combination of flooded field parameters").
    path = DATA / "iebr8201_ir011_trt3"
    assert "Invalid combination of flooded field parameters" in (path / "ERROR.OUT").read_text()
    run = Run("iebr8201_ir011_trt3", "IEBR8201.BAX", 3)
    with pytest.raises(ValueError, match="1982 330: a constant flood depth"):
        simulate(**arguments(run))


def test_the_nitrogen_switch_is_one_digit_in_an_experiment_file(tmp_path):
    # IPSIM reads NSWIT as one character, the last of its column: 10 is read as 0, which the
    # model takes as 1.
    lines = (DATA / "ksas8101_flood_low_bund_trt3" / "KSAS8101.WHX").read_text().splitlines()
    number = next(i for i, line in enumerate(lines) if line.startswith(" 1 ME "))
    header = lines[number - 1]
    end = header.index("NSWIT") + len("NSWIT")
    lines[number] = lines[number][: end - 2] + "10" + lines[number][end:]
    (tmp_path / "KSAS8101.WHX").write_text("\n".join(lines) + "\n")
    assert read_filex(tmp_path / "KSAS8101.WHX").simulation_control(1).methods.nswit == 0
    base = BY_FOLDER["ksas8101_flood_low_bund_trt3"]
    values = arguments(base)
    values["experiment"] = Experiment.from_filex(tmp_path / "KSAS8101.WHX")
    assert simulate(**values).summary.values == result(base.folder).summary.values
    # Programmatically the switch is 10: no N lost with the water over the bunds.
    assert result(base.folder).n_balance["RNRO"] > 25.0
    assert result("ksas8101_flood_nswit10_trt3").n_balance["RNRO"] == 0.0


def test_an_old_file_gives_permanent_floods_in_the_fourth_column():
    # IIRV, under no header: 7 (a permanent flood) on the bund record makes the flood
    # irrigations of its date constant flood depths, and 6 (a single flood) flood irrigations
    # to a depth.
    experiment = Experiment.from_filex(DATA / "ksas8101_flood_iirv_trt3" / "KSAS8101.WHX")
    events = experiment.irrigation(2).events
    assert [(event.irop, event.iirv) for event in events] == [
        ("IR010", None),
        ("IR003", None),
        ("IR009", 7),
        ("IR003", None),
        ("IR009", 6),
        ("IR003", None),
    ]
    # The irrigation before the bund record with 7 became a constant flood depth of 25 mm,
    # topped up every day; the one after the bund record with 6 stays an amount (IPIRR
    # converts the records before the bund record and the bund record itself).
    flood = result("ksas8101_flood_iirv_trt3").flood
    irrigation = {row["YEAR"] * 1000 + row["DOY"]: row["IRRD"] for row in flood}
    assert irrigation[1981291] > 0.0 and irrigation[1981292] > 0.0
    assert irrigation[1981330] == pytest.approx(40.0)


def test_the_first_run_of_a_session_starts_with_some_buffer():
    # DSSAT's first call of the methane model in a session turns a module constant from
    # -1.E-3 to 0: the first run starts with a buffer of 1.E-3 mol/m3 in the profile, the runs
    # after it with none. The reference runs are first runs.
    run = BY_FOLDER["ksas8101_flood_low_bund_trt3"]
    first = result(run.folder).summary["CH4EM"]
    later = simulate(**arguments(run), run=2).summary["CH4EM"]
    assert first == pytest.approx(float(read_summary(run.path / "Summary.OUT")["CH4EM"]), abs=0.5)
    assert later != first


@pytest.mark.parametrize("new_treatment", [False, True])
def test_flood_chemistry_keeps_diagnostics_but_resets_pools(new_treatment):
    # The first rows of DTSP8502 T3 and PULU0001 T2 show the preceding
    # treatment's FL3N and OXRN respectively, until FCHEM next runs RATE.
    soil = SoilProp()
    old = FloodChem(OxLayer(), nswitch=1)
    old.seasinit(soil, nbund=1)
    old.fchem.fldn3c = 2.97
    old.fchem.oxrntrf = 0.002
    old.fchem.fph = 7.7
    old.floodn.fldn3c = 3.0
    old.floodn.fldn3 = 1.5
    if new_treatment:
        chem = FloodChem(OxLayer(), nswitch=1)
        chem.fchem.keep(old.fchem)
    else:
        chem = old
    chem.seasinit(soil, nbund=1)
    row = chem.daily_output(FloodWat())
    assert (row["FL3N"], row["OXRN"], row["FLPH"]) == (2.97, 0.002, 7.0)
    assert chem.floodn.fldn3 == chem.floodn.fldn3c == 0.0
    fresh = FloodChem(OxLayer(), nswitch=1)
    assert fresh.fchem.fldn3c == fresh.fchem.oxrntrf == 0.0
