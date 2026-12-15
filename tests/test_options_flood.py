"""Flooded fields and methane, against DSSAT-CSM v4.8.6.4.

Bunds, puddling, percolation, flood irrigation to a depth and constant flood depths, the flood
water balance with its runoff over the bunds, the nitrogen of the flood water (fertilizer
applied into it, its algae, ammonia lost, N lost with the water over the bunds) and the
nitrogen switches that act on it (``NSWIT`` 7 and 10), with the methane that a flooded or a
wet soil emits and the daily greenhouse gas report. DSSAT's experiments with flooded fields are
rice, which cropsimpy does not simulate yet: the reference runs are variants of the wheat,
barley and maize experiments. DSSAT-CSM ran each of them, and every day and every column of the
daily output files that the folder keeps is compared at the precision DSSAT printed, with the
management events and the end-of-season results. See the section "Flooded fields and methane"
of ``tests/data/README.md``.
"""

from array import array
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import pytest
from conftest import DATA, INPUTS, differences, event_differences, printed_tolerance, read_summary

from cropsimpy.core.simulation import Land, simulate
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.filex import read_filex
from cropsimpy.io.out import read_mgmtevent, read_out_text
from cropsimpy.management.experiment import Experiment
from cropsimpy.soil.methane import Methane
from cropsimpy.soil.soil import Soil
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
# The columns that come from the solution of the steady-state model of methane (see
# METHANE_FROM below and the README).
METHANE_SOLUTION = {
    "Methane.OUT": {
        "CO2ED",
        "CH4SFD",
        "CH4STD",
        "CH4PRD",
        "CH4COD",
        "CH4LCD",
        "CH4ED",
        "CH4PLD",
        "CH4EBD",
        "CH4DID",
        "CH4BLD",
        "CO2EC",
        "CH4EC",
        "CH4COC",
        "CH4LCC",
    },
    "GHG.OUT": {"CO2GED", "CH4GED", "CO2EC", "CH4EC", "MCEQC", "TCEQC"},
}


@dataclass
class Run:
    """A reference run: a treatment of an experiment file in its folder under tests/data."""

    folder: str
    filex: str
    treatment: int
    nswit: int | None = None  # A nitrogen switch that the experiment file cannot give
    # Values that do not agree with DSSAT, by output file: "year-day code". See the README.
    known: dict[str, list[str]] = field(default_factory=dict)
    # The first day on which the methane of a flooded field leaves DSSAT's (see the README):
    # from that day on the columns of METHANE_SOLUTION, and CH4EM of Summary.OUT, differ.
    methane_from: str | None = None
    balance: tuple[str, ...] = ()  # Balances of SoilNBalSum.OUT that do not agree

    @property
    def path(self) -> Path:
        return DATA / self.folder


def wheat(folder: str, **more) -> Run:
    """A variant of ``KSAS8101.WHX`` treatment 3: wheat, Ashland, Kansas, 1981-82."""
    return Run(folder, "KSAS8101.WHX", 3, **more)


def maize(folder: str, treatment: int = 1, **more) -> Run:
    """A variant of ``UFGA8201.MZX``: maize, Gainesville, Florida, 1982."""
    return Run(folder, "UFGA8201.MZX", treatment, **more)


# The balances of SoilNBalSum.OUT that do not agree in the last digit DSSAT printed: the
# residuals of single-precision totals of 8000 kg N/ha (see the README)
NOISY_BALANCE = ("SNBAL",)


def humus(*days: str) -> list[str]:
    """The days on which CO2END of GHG.OUT differs: the daily change of the carbon of the humus,
    in g/ha, which follows the last bit of a single-precision total (see the README)."""
    return [f"{day} CO2END" for day in days]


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
    wheat(
        "ksas8101_flood_trt3",
        methane_from="1981-309",
        known={
            "GHG.OUT": humus(
                "1982-121",
                "1982-122",
                "1982-129",
                "1982-130",
                "1982-162",
                "1982-163",
                "1982-168",
                "1982-169",
            )
        },
        balance=NOISY_BALANCE,
    ),
    # The same without the loss of ammonia from the flood water (NSWIT = 7).
    wheat(
        "ksas8101_flood_nswit7_trt3",
        methane_from="1981-309",
        known={
            "GHG.OUT": humus("1982-127", "1982-128", "1982-129", "1982-130", "1982-172", "1982-173")
        },
        balance=NOISY_BALANCE,
    ),
    # Bunds of 20 mm: the flood goes over them, with its N. The methane leaves DSSAT's on
    # three days, and comes back to it.
    wheat(
        "ksas8101_flood_low_bund_trt3",
        known={
            "Methane.OUT": [
                "1981-310 CH4PRD",
                "1981-310 CH4ED",
                "1981-310 CH4EBD",
                "1981-312 CH4COD",
                "1981-312 CH4ED",
                "1981-312 CH4EBD",
                "1981-313 CH4DID",
                "1981-314 CH4PRD",
                "1981-314 CH4COD",
                "1981-314 CH4ED",
                "1981-314 CH4EBD",
                "1981-314 CH4DID",
            ],
            "GHG.OUT": ["1981-310 CH4GED", "1981-312 CH4GED", "1981-314 CH4GED"],
        },
        balance=NOISY_BALANCE,
    ),
    # The same without the loss of N over the bunds (NSWIT = 10, which DSSAT reads from no
    # experiment file: the reference run forced it, see the README).
    wheat(
        "ksas8101_flood_nswit10_trt3",
        nswit=10,
        known={"Methane.OUT": ["1981-324 CH4DID"]},  # DSSAT -0.0026, cropsimpy -0.00255
        balance=("OrgNBal",),
    ),
    # The flood operations on days after planting (IRRIG = D).
    wheat(
        "ksas8101_flood_dap_trt3",
        methane_from="1981-309",
        known={
            # The water content of a layer rounded to the other side than in DSSAT, which the
            # puddled soil keeps: the flood depth differs by 0.0015 mm at the end of the season.
            "PlantN.OUT": ["1982-104 SDN%D", "1982-105 SDN%D", "1982-106 SDN%D", "1982-107 SDN%D"],
            "SoilNi.OUT": ["1982-173 NH1D"],  # DSSAT 1.25, cropsimpy 1.2552
            "ET.OUT": ["1982-172 EFAA"],  # DSSAT 2.259, cropsimpy 2.2605
        },
    ),
    # A water table under the flooded field.
    wheat(
        "ksas8101_flood_wtable_trt3",
        methane_from="1981-303",
        known={"PlantGro.OUT": ["1982-80 RS%D"]},  # DSSAT 9.5, cropsimpy 9.4490
    ),
    # The soil evaporation of Suleiman and Ritchie under the flood water.
    wheat(
        "ksas8101_flood_mesev_s_trt3",
        methane_from="1981-307",
        known={
            # The water content of a layer rounded to the other side than in DSSAT.
            "PlantGro.OUT": ["1981-362 RS%D"],  # DSSAT 8.6, cropsimpy 8.6518
            "N2O.OUT": ["1982-139 NDN1D"],  # DSSAT 6.9, cropsimpy 6.8425
            "ET.OUT": ["1982-138 ESAA", "1982-138 EFAA"],  # 0.139 and 1.617: 0.1400, 1.6162
            "GHG.OUT": humus("1982-133", "1982-134", "1982-169", "1982-170"),
        },
    ),
    # An old experiment file: a permanent flood given by the fourth column of a bund record.
    wheat(
        "ksas8101_flood_iirv_trt3",
        methane_from="1981-296",
        # A ratio of two weights under 0.5 kg/ha in a crop that the flood nearly kills
        known={"PlantGro.OUT": ["1982-53 RS%D"]},  # DSSAT 2774.4, cropsimpy 2771.05
    ),
    # Bunds without puddling: floods to a depth that infiltrate as rain does.
    wheat(
        "ksas8101_flood_unpuddled_trt3",
        known={
            # The CO2 of the decomposition on a cold day (a soil at 5 degrees, the threshold of
            # the temperature factor): DSSAT 0.0461, cropsimpy 0.04617
            "Methane.OUT": ["1982-022 CO2TD", "1982-022 CO2ED"],
            "GHG.OUT": humus(
                "1982-138",
                "1982-139",
                "1982-142",
                "1982-143",
                "1982-158",
                "1982-159",
                "1982-166",
                "1982-167",
            ),
        },
    ),
    # Barley with bunds, flooded twice, with fertilizer into the flood water.
    Run(
        "iebr8201_flood_trt3",
        "IEBR8201.BAX",
        3,
        known={
            "GHG.OUT": [
                *humus("1982-308", "1982-309", "1982-313", "1982-314", "1982-335", "1982-336"),
                "1982-342 CO2END",
                "1982-342 CCEQC",  # The same carbon, times 3.67: DSSAT 2026, cropsimpy 2025.4
                *humus(
                    "1982-343",
                    "1982-365",
                    "1983-001",
                    "1983-023",
                    "1983-024",
                    "1983-041",
                    "1983-042",
                    "1983-064",
                    "1983-065",
                    "1983-066",
                    "1983-067",
                    "1983-070",
                    "1983-071",
                    "1983-073",
                    "1983-074",
                    "1983-077",
                    "1983-078",
                    "1983-083",
                    "1983-084",
                    "1983-106",
                    "1983-107",
                ),
            ]
        },
    ),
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


def day_of(text: str) -> tuple[int, int]:
    year, _, doy = text.partition("-")
    return int(year), int(doy)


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
    if "CH4BLC" in codes:
        # The cumulative balance of the methane module carries the rounding of its
        # single-precision sums of the season (see the README): it agrees with DSSAT's within
        # a millionth of the CO2 that those sums add up, but where the methane of a flood has
        # left DSSAT's.
        codes = [code for code in codes if code != "CH4BLC"]
        for reference, row in zip(expected, simulated, strict=True):
            day = (int(reference["YEAR"]), int(reference["DOY"]))
            if run.methane_from is None or day < day_of(run.methane_from):
                bound = 1.0e-6 * float(reference["CO2TC"]) + 1.0e-4
                assert row["CH4BLC"] == pytest.approx(float(reference["CH4BLC"]), abs=bound), day
    found = differences(expected, simulated, codes)
    rest = []
    solution_days = []
    for line in found:
        key = line.partition(":")[0]
        day, code = key.split()
        if (
            run.methane_from is not None
            and code in METHANE_SOLUTION.get(name, ())
            and day_of(day) >= day_of(run.methane_from)
        ):
            solution_days.append(day_of(day))
        else:
            rest.append(key)
    assert rest == run.known.get(name, []), f"{len(found)} differences:\n" + "\n".join(found[:20])
    if run.methane_from is not None and name == "Methane.OUT":
        # The listed day is the first on which the solutions part.
        assert min(solution_days) == day_of(run.methane_from)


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
    # The methane emitted in the season, when the methane of the flood leaves DSSAT's
    assert differ == (["CH4EM"] if run.methane_from else [])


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
    differ = [
        code
        for code, printed in expected.items()
        if abs(balance[code] - float(printed)) > printed_tolerance(printed)
    ]
    assert differ == list(run.balance)
    for code in run.balance:
        # Within 0.01 kg/ha: the rounding of single-precision totals of 8000 kg N/ha
        assert balance[code] == pytest.approx(float(expected[code]), abs=0.01)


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
