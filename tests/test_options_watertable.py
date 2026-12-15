"""The water table, the tile drains and the nitrogen switch, against DSSAT-CSM v4.8.6.4.

No wheat, barley or maize experiment distributed with DSSAT has a water table, tile drains or a
nitrogen switch other than 1, so the reference runs are variants of those experiments with one
or two values changed. DSSAT-CSM ran each of them, and every day and every column of the daily
output files that the folder keeps is compared at the precision DSSAT printed, with the
end-of-season results. See ``tests/data/README_wt.md``.
"""

from dataclasses import dataclass
from functools import cache

import pytest
from conftest import DATA, INPUTS, Case, check, load, printed_tolerance, read_summary
from test_cscer_nitrogen import SUMMARY_CODES as CSCER_SUMMARY_CODES
from test_mzcer_nitrogen import SUMMARY_CODES as MZCER_SUMMARY_CODES

from cropsimpy.core.dates import to_yrdoy
from cropsimpy.core.fortran import as_written, single
from cropsimpy.core.phases import Phase
from cropsimpy.core.simulation import Land, SimulationResult, simulate
from cropsimpy.soil.retc_vg import calbrokcrypara
from cropsimpy.soil.soil import Soil
from cropsimpy.soil.soilni import check_nswitch
from cropsimpy.soil.tiledrain import TileDrain
from cropsimpy.soil.watertable import capfringe

UFGA_WEATHER = ("UFGA8201.WTH",)
KSAS_WEATHER = ("KSAS8101.WTH", "KSAS8201.WTH")
IUAF_WEATHER = ("IUAF9901.WTH",)


@dataclass
class Run(Case):
    """A reference run of which only some of DSSAT's daily files are kept."""

    files: tuple[str, ...] = ()  # Daily files in the folder, besides Summary.OUT
    managed: bool = False  # The experiment has irrigation operations IR007 (water table)


def ufga(folder: str, files: tuple[str, ...], **more) -> Run:
    """Treatment 1 of ``UFGA8201.MZX``: maize, Gainesville, rainfed, a soil of 180 cm."""
    values = {"soil_file": "MZ.SOL"} | more
    return Run(folder, "UFGA8201.MZX", 1, UFGA_WEATHER, genotype="MZCER048", days=130,
               crop_days=129, layers=9, files=files, **values)  # fmt: skip


def ksas(folder: str, files: tuple[str, ...], **more) -> Run:
    """Treatment 3 of ``KSAS8101.WHX``: wheat, Kansas, rainfed, 180 kg N/ha, a soil of 180 cm."""
    return Run(folder, "KSAS8101.WHX", 3, KSAS_WEATHER, "SOIL.SOL", "WHCER048", days=261,
               crop_days=251, layers=9, files=files, **more)  # fmt: skip


def iuaf(folder: str, files: tuple[str, ...], **more) -> Run:
    """Treatment 4 of ``IUAF9901.MZX``: maize, Iowa, 224 kg N/ha, a soil of 152 cm."""
    return Run(folder, "IUAF9901.MZX", 4, IUAF_WEATHER, "MZ.SOL", "MZCER048", days=190,
               crop_days=158, layers=11, files=files, **more)  # fmt: skip


WATER = ("SoilWat.OUT",)
WATER_GROWTH = ("SoilWat.OUT", "PlantGro.OUT")
WATER_GROWTH_N = ("SoilWat.OUT", "PlantGro.OUT", "SoilNi.OUT", "SoilNBalSum.OUT")
WATER_N = ("SoilWat.OUT", "SoilNi.OUT", "SoilNBalSum.OUT")
N_GASES = ("SoilNi.OUT", "N2O.OUT", "SoilNBalSum.OUT")

RUNS = [
    # ------------------------------------------------------------------------------------------
    # The water table (ICWD of the initial conditions)
    # At 120 cm, the base of the seventh layer: the two layers below it are saturated and the
    # capillary fringe wets the seven above. The crop yields three times as much.
    ufga("ufga8201_wt120_trt1", WATER_GROWTH_N),
    # At 250 cm, below the profile: nothing changes but the depth that SoilWat.OUT shows.
    ufga("ufga8201_wt250_trt1", WATER),
    # None at the start; irrigation operations IR007 bring it to 150 cm, raise it to 60 cm,
    # lower it to 140 cm, remove it and bring it back at 100 cm.
    ufga("ufga8201_wt_ir007_trt1", WATER_GROWTH, managed=True),
    # At 120 cm, in a soil whose file gives the Van Genuchten parameters of its layers.
    ufga("ufga8201_wt120_vg_trt1", WATER, soil_file="SOIL.SOL"),
    # Wheat with the water table at 100 cm, in the sixth layer: less than half the yield.
    ksas("ksas8101_wt100_trt3", WATER_GROWTH_N),
    # ... and at 250 cm, below the profile.
    ksas("ksas8101_wt250_trt3", WATER),
    # ------------------------------------------------------------------------------------------
    # Tile drains (FLDD of the field)
    # At 100 cm in the Iowa soil: they flow on seven days, after the rains of spring.
    iuaf("iuaf9901_drains_trt4", WATER_N),
    # The same with six irrigations of 80 mm: 100 mm and 93 kg N/ha leave through the drains.
    iuaf("iuaf9901_drains_irrig_trt4", WATER_N),
    # Drains at 60 cm above a water table at 90 cm, which backs up the rain: the saturated
    # zone above the drains spans several layers.
    iuaf("iuaf9901_drains_wt90_trt4", WATER_N),
    # Wheat, Swift Current, in a soil with more pore space and slower drainage than the
    # original: drains at 100 cm under a water table at 40 cm. The drains cannot take all the
    # water above the drained upper limit, so the layers next to them stay saturated.
    Run(
        "swsw7501_drains_wt40_trt14",
        "SWSW7501.WHX",
        14,
        ("SWSW7501.WTH",),
        "SOIL.SOL",
        "WHCER048",
        days=102,
        crop_days=89,
        layers=9,
        files=WATER_N,
    ),
    # ------------------------------------------------------------------------------------------
    # The nitrogen switch (NSWIT of the simulation controls)
    # 5: no nitrification. The fertilizer was half ammonium.
    ksas(
        "ksas8101_nswit5_trt3",
        N_GASES,
        # DSSAT rounds the water content of each layer to six decimals every day, in single
        # precision: with DSSAT's water contents (19 layer-days) every value agrees.
        known={
            "N2O.OUT": [
                "1981-329 NDN5D",  # DSSAT 3.7, cropsimpy 3.6487
                "1982-055 N2ODD",  # DSSAT 2.35, cropsimpy 2.3447
                "1982-056 N2FLD",  # DSSAT 11.83, cropsimpy 11.8229
                "1982-057 N2FLD",  # DSSAT 10.79, cropsimpy 10.7828
            ],
        },
    ),
    # 6: no denitrification.
    ksas("ksas8101_nswit6_trt3", N_GASES),
    # 8: no loss of ammonia from the oxidized layer. Barley, 40 kg N/ha broadcast.
    Run(
        "iebr8201_nswit8_trt3",
        "IEBR8201.BAX",
        3,
        ("IEBR8201.WTH", "IEBR8301.WTH"),
        "IB.SOL",
        "BACER048",
        days=199,
        crop_days=178,
        layers=8,
        files=("SoilNi.OUT", "SoilNBalSum.OUT"),
    ),
]
BY_FOLDER = {run.folder: run for run in RUNS}


def shown(layers: int) -> int:
    """Return the number of layers that the daily files show: at least 4 and at most 10."""
    return min(10, max(4, layers))


def simulate_with_water_table_operations(values: dict) -> SimulationResult:
    """Simulate a treatment whose irrigation level has ``IR007`` operations.

    The irrigation module does not read those operations yet. They are taken out of the
    experiment and their depths handed to the water balance on their dates, which is what
    ``IRRIG`` does in DSSAT-CSM (``CALL PUT('MGMT','WATTAB',MgmtWTD)``). The amounts reach it
    through the temporary file of the input module, with one decimal.
    """
    experiment = values["experiment"]
    level = experiment.irrigation(experiment.treatment(values["treatment"]).mi)
    depths = {}
    for event in list(level.events):
        if event.irop == "IR007":
            depths[to_yrdoy(event.idate)] = as_written(event.irval, 1)
            level.events.remove(event)

    land = Land(**values)
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    while not land.ended:
        land.next_day()
        if land.yrdoy in depths:
            land.watbal.mgmtwtd = depths[land.yrdoy]
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        land.run(Phase.OUTPUT, result)
    land.run(Phase.SEASEND, result)
    return result


@cache
def run(folder: str) -> SimulationResult:
    case = BY_FOLDER[folder]
    values = load(DATA / folder, case)
    return simulate_with_water_table_operations(values) if case.managed else simulate(**values)


def runs_with(file: str):
    """Parametrize a test with the reference runs that keep a file of DSSAT."""
    cases = [case for case in RUNS if file in case.files or file == "Summary.OUT"]
    return pytest.mark.parametrize("case", cases, ids=lambda case: case.folder)


@runs_with("SoilWat.OUT")
def test_soil_water_matches_dssat_at_the_printed_precision(case):
    result = run(case.folder)
    columns = 18 + case.layers
    codes = check(case, "SoilWat.OUT", result.soil_water, case.days + 1, columns)
    assert len(codes) == columns  # Every column of SoilWat.OUT
    assert {"LATFC", "DTWT", "DTWTM", "TDFD", "TDFC", "DRNC", "ROFC"} <= set(codes)


@runs_with("PlantGro.OUT")
def test_daily_growth_matches_dssat_at_the_printed_precision(case):
    result = run(case.folder)
    columns = 49 if case.genotype == "WHCER048" else 40 + shown(case.layers)
    codes = check(case, "PlantGro.OUT", result.daily, case.crop_days, columns)
    assert len(codes) == columns  # Every column of PlantGro.OUT


@runs_with("SoilNi.OUT")
def test_soil_nitrogen_matches_dssat_at_the_printed_precision(case):
    result = run(case.folder)
    columns = 18 + 3 * shown(case.layers)
    codes = check(case, "SoilNi.OUT", result.soil_n, case.days + 1, columns)
    assert len(codes) == columns  # Every column of SoilNi.OUT
    assert {"NITC", "NDNC", "AMLC", "NLCC", "TDNC"} <= set(codes)


@runs_with("N2O.OUT")
def test_nitrogen_gases_match_dssat_at_the_printed_precision(case):
    result = run(case.folder)
    columns = 21 + 5 * shown(case.layers)
    codes = check(case, "N2O.OUT", result.n2o, case.days, columns)
    assert len(codes) == columns  # Every column of N2O.OUT


@runs_with("Summary.OUT")
def test_season_results_match_dssat_summary(case):
    result = run(case.folder)
    expected = read_summary(DATA / case.folder / "Summary.OUT")
    codes = MZCER_SUMMARY_CODES if case.genotype == "MZCER048" else CSCER_SUMMARY_CODES
    for code in codes:
        printed = expected[code]
        assert result.summary[code] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), code


@runs_with("SoilNBalSum.OUT")
def test_nitrogen_balance_of_the_soil_matches_dssat(case):
    # SoilNBalSum.OUT has the N that left through the tile drains (its column TDFC).
    result = run(case.folder)
    lines = (DATA / case.folder / "SoilNBalSum.OUT").read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    expected = dict(zip(header[4:], lines[-1].split()[4:]))  # After run, file, treatment, crop
    assert len(expected) == len(result.n_balance) == 26
    balances = ("InNBal", "OrgNBal", "SNBAL")
    for code, printed in expected.items():
        if code not in balances:
            assert result.n_balance[code] == pytest.approx(
                float(printed), abs=printed_tolerance(printed)
            ), code
    # The balances: what is left unexplained, zero in cropsimpy. DSSAT's organic balance of
    # the irrigated run with drains is -0.01 kg/ha, the rounding of its single-precision sums
    # of 18 000 kg N/ha: every term of the balance agrees.
    off = -0.01 if case.folder == "iuaf9901_drains_irrig_trt4" else 0.0
    assert [float(expected[code]) for code in balances] == [0.0, off, off]
    assert [result.n_balance[code] for code in balances] == pytest.approx([0, 0, 0], abs=1e-4)


# ----------------------------------------------------------------------------------------------
# The options change the results: each reference run against the run without the option, whose
# Summary.OUT is in the folders of tests/test_cscer_nitrogen.py and tests/test_mzcer_nitrogen.py.


def summary(folder: str) -> dict[str, float]:
    return {
        code: float(text)
        for code, text in read_summary(DATA / folder / "Summary.OUT").items()
        if code in MZCER_SUMMARY_CODES
    }


def last(folder: str, file: str) -> dict[str, float]:
    """Return the last record of a daily file of DSSAT, by column code."""
    lines = (DATA / folder / file).read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    return dict(zip(header, map(float, lines[-1].split())))


def test_a_water_table_in_the_profile_changes_the_crop_and_the_water_balance():
    base, table = summary("ufga8201_trt1"), summary("ufga8201_wt120_trt1")
    assert (base["HWAM"], table["HWAM"]) == (2293, 6943)  # Maize: no more water stress
    assert (base["DRCM"], table["DRCM"]) == (358, 7472)  # mm: what the water table refills
    water = last("ufga8201_wt120_trt1", "SoilWat.OUT")
    assert (water["LATFC"], water["DTWT"], water["DTWTM"]) == (7741, 120, 120)

    base, table = summary("ksas8101_trt3"), summary("ksas8101_wt100_trt3")
    assert (base["HWAM"], table["HWAM"]) == (4848, 1987)  # Wheat: its nitrogen is leached
    assert (base["NLCM"], table["NLCM"]) == (135, 319)  # kg N/ha
    water = last("ksas8101_wt100_trt3", "SoilWat.OUT")
    assert (water["DTWT"], water["DTWTM"]) == (100, 100)


@pytest.mark.parametrize(
    ("base", "below"),
    [("ufga8201_trt1", "ufga8201_wt250_trt1"), ("ksas8101_trt3", "ksas8101_wt250_trt3")],
)
def test_a_water_table_below_the_profile_changes_nothing(base, below):
    assert summary(base) == summary(below)
    water = last(below, "SoilWat.OUT")
    # No lateral flow; the managed depth is shown.
    assert (water["LATFC"], water["DTWTM"]) == (0, 250)


def test_the_managed_water_table_moves_halfway_to_its_new_depth_every_day():
    result = run("ufga8201_wt_ir007_trt1")
    depth = {record["DOY"]: (record["DTWT"], record["DTWTM"]) for record in result.soil_water}
    assert depth[69][1] == 1000.0  # None
    # Day 70: 150 cm are asked for. From 1000 cm (none) it gets there in ten days and
    # enters the profile, which is 180 cm deep, on the fifth.
    assert [depth[day][0] for day in (74, 75, 76)] == [176.5625, 163.28125, 156.640625]
    assert depth[85] == (150.0, 150.0)
    assert depth[90] == (105.0, 60.0)  # Raised to 60 cm
    assert depth[100] == (60.0, 60.0)
    assert depth[120] == (100.0, 140.0)  # Lowered to 140 cm
    assert depth[130] == (140.0, 140.0)
    assert depth[145][1] == 1000.0  # Removed at once: 999 or more is no water table
    assert depth[160][1] == 100.0  # And back
    assert result.summary["HWAM"] == pytest.approx(6547, abs=0.5)


def test_tile_drains_take_water_and_nitrogen():
    base, drains = summary("iuaf9901_trt4"), summary("iuaf9901_drains_trt4")
    assert (base["DRCM"], drains["DRCM"]) == (81, 69)  # mm
    water, nitrogen = (last("iuaf9901_drains_trt4", f) for f in ("SoilWat.OUT", "SoilNi.OUT"))
    assert (water["TDFC"], nitrogen["TDNC"]) == (12.8, 4.45)  # mm, kg N/ha

    water, nitrogen = (last("iuaf9901_drains_irrig_trt4", f) for f in ("SoilWat.OUT", "SoilNi.OUT"))
    assert (water["TDFC"], nitrogen["TDNC"], nitrogen["NLCC"]) == (99.7, 92.59, 24.47)

    water, nitrogen = (last("iuaf9901_drains_wt90_trt4", f) for f in ("SoilWat.OUT", "SoilNi.OUT"))
    assert (water["TDFC"], nitrogen["TDNC"]) == (1653.3, 184.28)
    water, nitrogen = (last("swsw7501_drains_wt40_trt14", f) for f in ("SoilWat.OUT", "SoilNi.OUT"))
    assert (water["TDFC"], nitrogen["TDNC"]) == (3666.1, 97.96)


def test_the_nitrogen_switch_turns_a_process_off():
    base = last("ksas8101_trt3", "SoilNi.OUT")
    assert (base["NITC"], base["NDNC"]) == (195.53, 3.84)  # Nitrified, denitrified: kg N/ha
    assert last("ksas8101_nswit5_trt3", "SoilNi.OUT")["NITC"] == 0.0
    assert last("ksas8101_nswit6_trt3", "SoilNi.OUT")["NDNC"] == 0.0
    assert last("ksas8101_nswit6_trt3", "N2O.OUT")["N2OEC"] > 0.0  # N2O from nitrification

    assert last("iebr8201_trt3", "SoilNi.OUT")["AMLC"] == 1.22  # Ammonia lost, kg N/ha
    assert last("iebr8201_nswit8_trt3", "SoilNi.OUT")["AMLC"] == 0.0


# ----------------------------------------------------------------------------------------------
# What the modules do with the options.


def land(folder: str, **changes) -> Land:
    values = load(DATA / folder, BY_FOLDER[folder])
    experiment = values["experiment"]
    treatment = experiment.treatment(values["treatment"])
    for name, value in changes.items():
        if name == "icwd":
            experiment.initial_condition(treatment.ic).icwd = value
        elif name == "fldd":
            experiment.field(treatment.fl).fldd = value
        else:
            experiment.simulation_control(treatment.sm).methods.nswit = value
    return Land(**values)


def test_the_managed_depth_of_the_water_table_starts_at_the_initial_depth():
    assert land("ufga8201_wt120_trt1").watbal.mgmtwtd == 120.0
    # It reaches the model with one decimal (the format of the input module).
    assert land("ufga8201_wt120_trt1", icwd=133.26).watbal.mgmtwtd == 133.3
    none = land("ufga8201_wt120_trt1", icwd=None).watbal
    assert (none.mgmtwtd, none.watertable.actwtd) == (-99.0, 1000.0)
    # A depth of 1000 cm or more does not fit that format: DSSAT-CSM stops.
    with pytest.raises(ValueError, match="ICWD"):
        land("ufga8201_wt120_trt1", icwd=1500.0)


def test_van_genuchten_parameters_are_those_dssat_fits():
    # Printed by a DSSAT-CSM built with a WRITE statement in SOILDYN.for, for the soil of
    # UFGA8201 on the nine layers of the model: alpha, m, n, the residual water content and
    # the bubbling pressure (kPa). The texture of the soil is not known, so DSSAT takes it for
    # a clay loam.
    printed = """
        8.85355938E-03  0.387271702       1.63204467       9.89820063E-03   3.8965390853053412
        9.87887662E-03  0.394138515       1.65054226       9.51750018E-03   2.6297854927289843
        9.87887662E-03  0.394138515       1.65054226       9.51750018E-03   2.6297854927289843
        9.87887662E-03  0.394138515       1.65054226       9.51750018E-03   2.6297854927289843
        9.87887662E-03  0.394138515       1.65054226       9.51750018E-03   2.6297854927289843
        1.02905482E-02  0.377455682       1.60631132       1.06596006E-02   2.5715550215376988
        1.02905482E-02  0.377455682       1.60631132       1.06596006E-02   2.5715550215376988
        5.58818271E-03  0.382679343       1.61990368       1.10403001E-02   9.6313766266501766
        3.95310530E-03  0.344947100       1.52659428       2.66490001E-02   14.355811829054760
    """
    soil = land("ufga8201_wt120_trt1").soilprop
    assert soil.nlayr == 9
    for layer, line in enumerate(printed.strip().splitlines(), start=1):
        alpha, m, n, wcr, hb = map(float, line.split())
        assert soil.texture[layer] == "ClayLoam"
        # Single-precision numbers: the nine digits that DSSAT printed identify them.
        assert soil.alphavg[layer] == single(alpha)
        assert soil.mvg[layer] == single(m)
        assert soil.nvg[layer] == single(n)
        assert soil.wcr[layer] == single(wcr)
        sat, ll, dul = (single(v[layer]) for v in (soil.sat, soil.ll, soil.dul))
        assert calbrokcrypara("ClayLoam", sat, ll, dul)[1] == pytest.approx(hb, rel=1e-12)


def test_van_genuchten_parameters_of_the_soil_file_are_used_with_two_decimals():
    soil = Soil.from_sol(DATA / "ufga8201_wt120_vg_trt1" / "SOIL.SOL", "IBMZ910014")
    assert [layer.alfvg for layer in soil.layers[:3]] == [0.035, 0.035, 0.041]
    assert [(layer.mvg, layer.nvg, layer.wcres) for layer in soil.layers[-1:]] == [
        (0.438, 1.78, 0.031)
    ]
    assert "@  SLB ALFVG   MVG   NVG WCRES\n     5 0.035 0.359  1.56 0.012" in soil.to_sol()
    assert Soil.from_sol(INPUTS / "MZ.SOL", "IBMZ910014").layers[0].alfvg is None

    # The input module writes them to its temporary file with two decimals.
    prop = land("ufga8201_wt120_vg_trt1").soilprop
    assert [prop.alphavg[layer] for layer in (1, 6, 9)] == [single(v) for v in (0.04, 0.05, 0.02)]
    assert [prop.mvg[layer] for layer in (1, 6, 9)] == [single(v) for v in (0.36, 0.29, 0.44)]
    assert [prop.nvg[layer] for layer in (1, 6, 9)] == [single(v) for v in (1.56, 1.4, 1.78)]
    assert [prop.wcr[layer] for layer in (1, 6, 9)] == [0.01, 0.01, 0.03]


@pytest.mark.parametrize(
    ("folder", "depth", "printed"),
    [
        # Printed by a DSSAT-CSM built with a WRITE statement in WaterTable.f90: the water
        # content of the capillary fringe in each layer when the season starts.
        (
            "ufga8201_wt120_trt1",
            120.0,
            (
                "0.168477774 0.171967864 0.178576216 0.187042475 0.196002752 0.209878534 "
                "0.226019293 0.230000004 0.360000014"
            ),
        ),
        (
            "ufga8201_wt120_trt1",
            133.3,  # Inside the eighth layer, above its midpoint: the layer is saturated
            (
                "0.165093809 0.168441147 0.174812362 0.183009997 0.191757098 0.205549210 "
                "0.222772047 0.230000004 0.360000014"
            ),
        ),
        (
            "ufga8201_wt120_trt1",
            40.0,
            (
                "0.215298340 0.219313145 0.225380644 0.229807094 0.230000004 0.230000004 "
                "0.230000004 0.230000004 0.360000014"
            ),
        ),
        (
            "iuaf9901_drains_wt90_trt4",
            60.0,
            (
                "0.352710694 0.354059964 0.355190217 0.356520385 0.358634472 0.370213836 "
                "0.370999992 0.370999992 0.368999988 0.368999988 0.368999988"
            ),
        ),
    ],
)
def test_capillary_fringe_is_that_of_dssat_in_single_precision(folder, depth, printed):
    soil = land(folder).soilprop
    thetacap = capfringe(depth, soil)
    expected = [single(float(text)) for text in printed.split()]
    assert thetacap[1 : soil.nlayr + 1] == expected


def test_the_water_table_sets_the_initial_water_content():
    one = land("ufga8201_wt120_trt1")
    watbal = one.watbal
    soil = watbal.soilprop
    dry = list(watbal.sw_init)
    record = watbal.seasinit(one.mulch)
    # Saturation below the water table, the capillary fringe above it.
    fringe = capfringe(120.0, soil)
    for layer in range(1, soil.nlayr + 1):
        assert watbal.sw[layer] == pytest.approx(fringe[layer], abs=1.0e-7)
        assert watbal.sw[layer] > dry[layer]
    assert watbal.sw[8:10] == pytest.approx([0.23, 0.36], abs=1.0e-7)
    # The water it took is the first lateral flow, which the first record does not show yet.
    assert (record["LATFC"], record["DTWT"], record["DTWTM"]) == (0.0, 120.0, 120.0)
    assert watbal.cumnetlatflow == pytest.approx(204, abs=0.5)  # mm


def test_the_layer_of_the_tile_drains():
    one = land("iuaf9901_drains_trt4")
    assert one.soilprop.ds[1:12] == [5, 15, 18, 31, 46, 56, 66, 91, 111, 132, 152]
    dlayr = one.soilprop.dlayr
    assert one.watbal.tiledrain.tdlno == 9  # 100 cm: from 91 to 111
    assert TileDrain(91.0, 11, dlayr).tdlno == 8  # At the base of a layer: that layer
    assert TileDrain(91.4, 11, dlayr).tdlno == 9
    assert TileDrain(0.0, 11, dlayr).tdlno == TileDrain(-99.0, 11, dlayr).tdlno == -99
    # DSSAT-CSM does not look in the top layer and finds nothing below the profile: the
    # drains do nothing, as two runs of DSSAT-CSM with them at 3 and at 200 cm showed.
    assert TileDrain(3.0, 11, dlayr).tdlno == TileDrain(200.0, 11, dlayr).tdlno == 0
    # The depth reaches the model without decimals.
    assert land("iuaf9901_drains_trt4", fldd=17.6).watbal.tiledrain.fldd == 18.0
    assert land("iuaf9901_drains_trt4", fldd=17.6).watbal.tiledrain.tdlno == 3


def test_drains_in_the_top_layer_or_below_the_profile_do_nothing():
    base = simulate(**load(DATA / "iuaf9901_trt4", BY_FOLDER["iuaf9901_drains_trt4"]))
    for depth in (3.0, 200.0):
        values = load(DATA / "iuaf9901_trt4", BY_FOLDER["iuaf9901_drains_trt4"])
        values["experiment"].field(1).fldd = depth
        result = simulate(**values)
        assert result.summary.values == base.summary.values
        assert result.soil_water[-1]["TDFC"] == 0.0


@pytest.mark.parametrize("nswit", [0, 2, 3, 4, 9])
def test_a_nitrogen_switch_that_no_routine_looks_for_changes_nothing(nswit):
    # DSSAT-CSM gives the results of NSWIT = 1 with these values: its Summary.OUT was compared.
    # 9 is meant to switch off the leaching, but no routine does it.
    base = BY_FOLDER["ksas8101_nswit5_trt3"]
    values = load(DATA / "ksas8101_trt3", base)
    values["experiment"].simulation_control(1).methods.nswit = nswit
    result = simulate(**values)
    assert result.summary.values == simulate(**load(DATA / "ksas8101_trt3", base)).summary.values
    assert result.summary["NLCM"] > 100.0  # Leached all the same


def test_the_nitrogen_switches_of_flooded_fields_are_refused():
    for nswit in (1, 2, 3, 4, 5, 6, 8, 9):
        check_nswitch(nswit)
    with pytest.raises(NotImplementedError, match="floodwater"):
        land("ksas8101_nswit5_trt3", nswit=7)
    with pytest.raises(NotImplementedError, match="NSWIT = 10"):
        land("ksas8101_nswit5_trt3", nswit=10)
