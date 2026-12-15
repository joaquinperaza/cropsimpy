"""Tillage (simulation option ``TILL``), against DSSAT-CSM v4.8.6.4.

No wheat, barley or maize experiment distributed with DSSAT tills the soil, so the reference
runs are experiments of DSSAT with a tillage level added. DSSAT-CSM ran them, and every day and
every column of its daily outputs was compared; the folders keep the files that tillage changes
most. The properties of the tilled soil do not show in the outputs: they are compared with
values printed by a DSSAT-CSM built with a ``WRITE`` statement added to ``SOILDYN.for``. See
``tests/data/README_till.md``.
"""

from datetime import date

import pytest
from conftest import DATA, INPUTS, Case, check, load, printed_tolerance, read_summary

from cropsimpy.core.fortran import NL
from cropsimpy.core.phases import Phase
from cropsimpy.core.simulation import Land, SimulationResult, simulate
from cropsimpy.management import Experiment, Tillage, TillageEvent
from cropsimpy.management.tillage import Till, TillVals, tillage_operation, tillevent
from cropsimpy.soil.soilmixing import MixingMemory, soilmix, soilmixing

# ----------------------------------------------------------------------------------------------
# The tillage level of the experiment


def test_the_tillage_section_of_an_experiment_file_is_read():
    experiment = Experiment.from_filex(DATA / "ksas8101_till_trt6" / "KSAS8101.WHX")
    assert experiment.treatment(6).mt == 1
    assert experiment.treatment(1).mt == 0
    assert experiment.tillage(0) is None

    level = experiment.tillage(1)
    assert isinstance(level, Tillage)
    assert level.level == 1
    assert len(level.events) == 6
    assert level.events[0] == TillageEvent(
        tdate=date(1981, 10, 8), timpl="TI003", tdep=20.0, tname="Moldboard plow"
    )
    # Two operations on the same day, and a depth with decimals.
    assert [event.tdate for event in level.events[1:3]] == [date(1981, 10, 13)] * 2
    assert [event.timpl for event in level.events[1:3]] == ["TI009", "TI024"]
    assert level.events[5].tdep == 2.5
    assert level.events[5].tname == "Spike harrow, before an irrigation"


def test_missing_values_of_a_tillage_operation_are_none():
    # GAGR0201 has a tillage level that no treatment uses: "02303 TI001   -99 -99".
    experiment = Experiment.from_filex(INPUTS / "GAGR0201.MZX")
    (event,) = experiment.tillage(1).events
    assert event == TillageEvent(tdate=date(2002, 10, 30), timpl="TI001", tdep=None, tname=None)
    with pytest.raises(KeyError):
        experiment.tillage(2)


def test_a_tillage_level_goes_to_json_and_back():
    experiment = Experiment.from_filex(DATA / "iuaf9901_till_trt4" / "IUAF9901.MZX")
    level = experiment.tillage(1)
    assert Tillage.from_json(level.to_json()) == level
    assert Experiment.from_json(experiment.to_json()).tillage(1) == level


# ----------------------------------------------------------------------------------------------
# The implements (TILOP048.SDA) and the tillage module


def test_the_implements_are_those_of_dssat():
    plow = tillage_operation("TI003")
    assert plow.description == "Moldboard plow 20 cm depth"
    assert (plow.cn2t, plow.rinp, plow.ssdt, plow.mixt, plow.hpan) == (
        -10.0,
        95.0,
        100.0,
        90.0,
        0.0,
    )
    assert plow.nlyrs == 2
    assert plow.slb[1:4] == [15.0, 20.0, 0.0]
    assert plow.sbdt[1:4] == [-10.0, 5.0, 0.0]
    assert plow.skst[1:4] == [10.0, -5.0, 0.0]

    # The values of the subsoiler are not under their headers: Fortran reads fixed columns.
    subsoiler = tillage_operation("TI002")
    assert (subsoiler.cn2t, subsoiler.rinp, subsoiler.ssdt, subsoiler.mixt) == (
        -10.0,
        50.0,
        40.0,
        45.0,
    )
    assert subsoiler.nlyrs == 3
    assert subsoiler.slb[1:4] == [8.0, 30.0, 45.0]

    # The last implement of the file, and one that the file does not have.
    assert tillage_operation("TI043").nlyrs == 2
    assert tillage_operation("TI027") is None


def make_till(folder: str, filex: str, treatment: int, iswtil: str = "Y") -> Till:
    experiment = Experiment.from_filex(DATA / folder / filex)
    trt = experiment.treatment(treatment)
    start = experiment.simulation_control(trt.sm).general.sdate
    return Till(experiment.tillage(trt.mt), iswtil, start.year * 1000 + start.timetuple().tm_yday)


@pytest.mark.parametrize(
    ("folder", "filex", "treatment", "expected"),
    [
        (
            "ksas8101_till_trt6",
            "KSAS8101.WHX",
            6,
            # The *TILLAGE section of the DSSAT48.INP of the run.
            [
                "   1981281 TI003  20.0",
                "   1981286 TI009   8.0",
                "   1981286 TI024   4.0",
                "   1981289 TI025   3.0",
                "   1982056 TI012  10.0",
                "   1982094 TI014   2.5",
            ],
        ),
        (
            "iuaf9901_till_trt4",
            "IUAF9901.MZX",
            4,
            [
                "   1999118 TI041  25.0",
                "   1999129 TI002  40.0",
                "   1999130 TI019   5.0",
                "   1999146 TI011  10.0",
                "   1999147 TI033   5.0",
                "   1999168 TI012   2.5",
            ],
        ),
        (
            "ufga8201_till_trt4",
            "UFGA8201.MZX",
            4,
            [
                "   1982056 TI007  10.0",
                "   1982057 TI034   0.0",
                "   1982062 TI039  12.0",
                "   1982074 TI011   8.0",
                "   1982090 TI006  15.0",
                "   1982106 TI012   2.5",
            ],
        ),
    ],
)
def test_the_tillage_operations_are_those_dssat_passes_to_its_modules(
    folder, filex, treatment, expected
):
    # FORMAT (3X,I7,1X,A5,1X,F5.1) of the input module. The module then limits the depth of
    # an operation to that of its implement.
    till = make_till(folder, filex, treatment, "N")
    assert till.ntil == 0  # Without the option nothing is tilled...
    written = [
        f"   {day:7d} {code} {depth:5.1f}"
        for day, code, depth in zip(till.tilldate[1:], till.tilop[1:], till.tdep[1:])
    ]
    assert written == expected  # ... but the level is read.


def test_the_depth_of_an_operation_is_limited_by_its_implement():
    till = make_till("ksas8101_till_trt6", "KSAS8101.WHX", 6)
    assert till.ntil == till.tillvals.ntil == 6
    # 20 cm with the moldboard plow of 20 cm.
    assert till.tdep[1] == 20.0
    assert till.operations[1].slb[1:3] == [15.0, 20.0]
    # 8 cm with a disk of 7.5 cm: up to half a centimetre more than the implement is accepted.
    assert till.tdep[2] == 8.0
    assert till.operations[2].slb[1] == 7.5
    # 3 cm with a drill of 5 cm: the layers of the implement are scaled.
    assert till.tdep[4] == 3.0
    assert till.operations[4].slb[1] == pytest.approx(3.0)
    # 10 cm with a row cultivator of 2.5 cm: the depth of the implement is used.
    assert till.tdep[5] == 2.5

    # A subsoiler of 45 cm at 40 cm: its three layers are scaled.
    till = make_till("iuaf9901_till_trt4", "IUAF9901.MZX", 4)
    assert till.operations[2].slb[1:4] == pytest.approx([8.0 * 40 / 45, 30.0 * 40 / 45, 40.0])


def test_the_operations_of_a_day_are_passed_together():
    till = make_till("ksas8101_till_trt6", "KSAS8101.WHX", 6)
    tillvals = till.rate(1981280)
    assert (tillvals.tildate, tillvals.ntil_today) == (0, 0)

    tillvals = till.rate(1981281)  # Moldboard plow
    assert (tillvals.tildate, tillvals.ntil_today) == (1981281, 1)
    assert (tillvals.tildep, tillvals.tilmix, tillvals.tilresinc) == (20.0, 90.0, 95.0)
    assert (tillvals.nlyrs[1], tillvals.cnp[1], tillvals.tdep[1]) == (2, -10.0, 20.0)
    assert tillvals.dep[1][1:3] == [15.0, 20.0]
    assert tillvals.bdp[1][1:3] == [-10.0, 5.0]
    assert tillvals.swcnp[1][1:3] == [10.0, -5.0]

    tillvals = till.rate(1981286)  # Tandem disk and roller packer
    assert (tillvals.tildate, tillvals.ntil_today) == (1981286, 2)
    # The soil modules mix with the largest depth, mixing and incorporation of the day.
    assert (tillvals.tildep, tillvals.tilmix, tillvals.tilresinc) == (8.0, 55.0, 50.0)
    assert tillvals.tdep[1:3] == [8.0, 4.0]
    assert tillvals.cnp[1:3] == [-10.0, 5.0]
    assert till.tillno == 3

    tillvals = till.rate(1981287)
    assert (tillvals.tildate, tillvals.ntil_today, tillvals.tildep) == (0, 0, 0.0)


def test_an_operation_without_depth_does_not_till():
    till = make_till("ufga8201_till_trt4", "UFGA8201.MZX", 4, "R")
    assert till.tdep[2] == 0.0
    assert till.rate(1982056).tildate == 1982056
    assert till.rate(1982057).tildate == 0


# ----------------------------------------------------------------------------------------------
# Mixing


def layers(*values: float) -> list[float]:
    return [0.0, *values] + [0.0] * (NL - len(values))


def test_mixing_pools_a_part_of_each_layer_and_gives_it_back_by_thickness():
    dlayr = layers(5.0, 10.0, 15.0, 30.0)
    # 20 cm: the two top layers and a third of the next one. Half of the soil is mixed.
    mixed = soilmixing(dlayr, 50.0, 4, 20.0, layers(10.0, 40.0, 30.0, 8.0))
    pooled = 5.0 + 20.0 + 30.0 * (5.0 / 15.0) * 0.5
    assert mixed[1:5] == pytest.approx(
        [5.0 + pooled * 5 / 20, 20.0 + pooled * 10 / 20, 25.0 + pooled * 5 / 20, 8.0]
    )
    total = 0.0
    for value in mixed[1:5]:
        total = total + value
    assert total == pytest.approx(88.0)

    # An amount that is proportional to the thickness does not change.
    even = soilmixing(dlayr, 90.0, 4, 20.0, layers(1.0, 2.0, 3.0, 6.0))
    assert even[1:5] == pytest.approx([1.0, 2.0, 3.0, 6.0])

    # A depth that ends within a layer: the part of the layer above it is mixed.
    mixed = soilmixing(dlayr, 100.0, 4, 14.7, layers(3.0, 0.0, 9.0, 9.0))
    assert mixed[1:5] == pytest.approx([3.0 * 5 / 14.7, 3.0 * 9.7 / 14.7, 9.0, 9.0])


def test_mixing_of_a_state_variable_takes_in_the_changes_of_the_day():
    dlayr = layers(5.0, 10.0, 15.0)
    var = layers(0.0, 0.0, 6.0)
    dltvar = layers(30.0, 0.0, -1.0)  # For example, fertilizer applied today to the top layer
    soilmix(var, dltvar, 1, dlayr, 100.0, 3, 15.0)
    assert var[1:4] == pytest.approx([10.0, 20.0, 5.0])
    assert dltvar[1:4] == [0.0, 0.0, 0.0]


def test_tillage_deeper_than_the_soil_profile_mixes_the_layers_of_the_previous_call():
    # SoilMixing sets the number of tilled layers only when the depth lies in the profile.
    # Deeper, it keeps the number of its previous call (none before any call), and gives back
    # to those layers their part of what was mixed in the whole profile, over the tillage
    # depth: some of it is lost, as in DSSAT-CSM (see the run ksas8101_till_deep_trt6).
    memory = MixingMemory()
    dlayr = layers(5.0, 10.0, 15.0)
    value = layers(1.0, 2.0, 3.0)
    assert soilmixing(dlayr, 50.0, 3, 31.0, value, memory) == value
    soilmixing(dlayr, 50.0, 3, 10.0, value, memory)  # Two layers
    assert memory.nlayrt == 2
    mixed = soilmixing(dlayr, 50.0, 3, 31.0, value, memory)
    assert mixed[1:4] == pytest.approx([3.0 * 5.0 / 31.0 + 0.5, 3.0 * 10.0 / 31.0 + 1.0, 3.0])


def test_a_tillage_event_changes_the_properties_down_to_its_depth():
    # A moldboard plow at 20 cm on layers of 5, 10 and 15 cm: 10 % less bulk density down to
    # 15 cm, 5 % more from 15 to 20 cm, and the layers swell or shrink accordingly.
    till = make_till("ksas8101_till_trt6", "KSAS8101.WHX", 6)
    tillvals = till.rate(1981281)
    bd = layers(1.15, 1.15, 1.16, 1.21)
    ds = layers(5.0, 15.0, 30.0, 45.0)
    dlayr = layers(5.0, 10.0, 15.0, 15.0)
    sat = layers(0.275, 0.275, 0.290, 0.194)
    swcn = layers(-99.0, -99.0, -99.0, -99.0)
    bd_t, cn_t, dl_t, ds_t, sat_t, sc_t = tillevent(
        bd, bd, 60.0, 60.0, dlayr, ds, sat, sat, swcn, swcn, 4, tillvals
    )
    assert cn_t == pytest.approx(54.0)
    assert bd_t[1:3] == pytest.approx([1.035, 1.035])
    assert dl_t[1:3] == pytest.approx([5.0 / 0.9, 10.0 / 0.9])
    # The third layer: 5 cm compacted and 10 cm untouched.
    third = 5.0 / 1.05 + 10.0
    assert dl_t[3] == pytest.approx(third)
    assert bd_t[3] == pytest.approx((1.16 * 1.05 * 5.0 / 1.05 + 1.16 * 10.0) / third)
    assert (bd_t[4], dl_t[4]) == pytest.approx((1.21, 15.0))
    assert ds_t[1:5] == pytest.approx(
        [5.0 / 0.9, 15.0 / 0.9, 15.0 / 0.9 + third, 15.0 / 0.9 + third + 15]
    )
    # Looser soil holds more water at saturation; a missing conductivity stays missing.
    assert sat_t[1] == pytest.approx(0.95 * (1.0 - 1.035 / 2.66))
    assert sc_t[1:5] == [-99.0] * 4
    assert isinstance(tillvals, TillVals)


def test_a_layer_without_conductivity_below_keeps_the_one_above_untouched():
    # Values printed by a DSSAT-CSM built with a WRITE statement in SOILDYN.for, for the wheat
    # run with the plow at 12 cm (its layers scaled to 9 and 12 cm) on a soil whose saturated
    # hydraulic conductivity is 1.2 cm/h down to 15 cm, missing from 15 to 30 cm and 0.35
    # below. The second soil layer has three parts: 5 to 9 cm, loosened, 9 to 12 cm,
    # compacted, and 12 to 15 cm, not tilled. TillEvent decides whether the conductivity of a
    # part is missing by looking at the soil layer of the part's number: for the third part
    # that is the third soil layer, so the conductivity of that part is not reduced.
    level = Tillage(level=1, events=[TillageEvent(date(1981, 10, 8), "TI003", 12.0)])
    till = Till(level, "Y", 1981279)
    assert till.operations[1].slb[1:3] == pytest.approx([9.0, 12.0])
    tillvals = till.rate(1981281)
    bd = layers(1.15, 1.15, 1.16, 1.21, 1.21)
    ds = layers(5.0, 15.0, 30.0, 45.0, 60.0)
    dlayr = layers(5.0, 10.0, 15.0, 15.0, 15.0)
    sat = layers(0.275, 0.275, 0.290, 0.194, 0.194)
    swcn = layers(1.2, 1.2, -99.0, 0.35, 0.35)
    bd_t, cn_t, dl_t, ds_t, sat_t, sc_t = tillevent(
        bd, bd, 60.0, 60.0, dlayr, ds, sat, sat, swcn, swcn, 5, tillvals
    )
    assert cn_t == pytest.approx(54.0)
    assert bd_t[1:6] == pytest.approx([1.03499997, 1.11633265, 1.16, 1.21, 1.21], rel=2e-6)
    assert dl_t[1:6] == pytest.approx([5.55555582, 10.3015890, 15.0, 15.0, 15.0], rel=2e-6)
    assert ds_t[1:6] == pytest.approx(
        [5.55555582, 15.8571453, 30.8571453, 45.8571472, 60.8571472], rel=2e-6
    )
    assert sat_t[1:6] == pytest.approx([0.580357194, 0.406741142, 0.29, 0.194, 0.194], rel=2e-6)
    assert sc_t[1:6] == pytest.approx([1.32000005, 1.25177193, -99.0, 0.35, 0.35], rel=2e-6)
    # Had the third part been compacted, as the implement says (5 % less):
    reduced = (4.0 / 0.9 * 1.32 + 3.0 / 1.05 * 1.14 + 3.0 * 1.2) / dl_t[2]
    assert sc_t[2] > reduced + 0.01


# ----------------------------------------------------------------------------------------------
# Daily comparison with DSSAT-CSM.

CASES = [
    Case(
        # Wheat. Treatment 6 of KSAS8101 (irrigated, 180 kg N/ha in two applications) with 70 %
        # of the residues of the previous crop left on the surface, tilled six times: a
        # moldboard plow before planting, a disk and a roller packer the same day after rain,
        # the drill and a cultivator on the days of the two fertilizer applications, and a
        # harrow two days before an irrigation.
        folder="ksas8101_till_trt6",
        experiment="KSAS8101.WHX",
        treatment=6,
        weather=("KSAS8101.WTH", "KSAS8201.WTH"),
        soil_file="SOIL.SOL",
        genotype="WHCER048",
        days=261,
        crop_days=251,
        layers=9,
    ),
    Case(
        # Maize. Treatment 4 of IUAF9901 (rainfed, 224 kg N/ha as anhydrous ammonia) with
        # 4000 kg/ha of residues on the surface, tilled six times from 29 days before planting:
        # a moldboard plow, a subsoiler to 40 cm, the applicator with the fertilizer, a field
        # cultivator, the planter and a row cultivator. The soil has a saturated hydraulic
        # conductivity, and clay and silt that change with depth.
        folder="iuaf9901_till_trt4",
        experiment="IUAF9901.MZX",
        treatment=4,
        weather=("IUAF9901.WTH",),
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=190,
        crop_days=158,
        layers=11,
        # The overall N balance, which DSSAT gets from numbers of 18 000 kg/ha in single
        # precision: 0.01 against 0.00. See the README.
        known={"SoilNBalSum.OUT": ["SNBAL"]},
    ),
    Case(
        # Maize. Treatment 4 of UFGA8201 (16 irrigations, 401 kg N/ha broadcast) with TILL = R
        # and 600 kg/ha of residues on the surface: tilled on the day the simulation starts,
        # the day before an irrigation and on the day of a fertilizer application and the day
        # after another. One operation has no depth.
        folder="ufga8201_till_trt4",
        experiment="UFGA8201.MZX",
        treatment=4,
        weather=("UFGA8201.WTH",),
        soil_file="MZ.SOL",
        genotype="MZCER048",
        days=130,
        crop_days=129,
        layers=9,
    ),
]


@pytest.fixture(scope="module", params=CASES, ids=lambda case: case.folder)
def case_and_result(request) -> tuple[Case, SimulationResult]:
    case = request.param
    return case, simulate(**load(DATA / case.folder, case))


def test_soil_water_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "SoilWat.OUT", result.soil_water, case.days + 1, 18 + case.layers)
    assert len(codes) == 18 + case.layers  # Every column of SoilWat.OUT
    assert {"SWTD", "ROFC", "DRNC", "SW1D", "SW2D", "SW3D"} <= set(codes)


def test_soil_nitrogen_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    # Nitrate, ammonium and their sum are printed for ten layers at most.
    columns = 18 + 3 * min(case.layers, 10)
    codes = check(case, "SoilNi.OUT", result.soil_n, case.days + 1, columns)
    assert len(codes) == columns  # Every column of SoilNi.OUT
    assert {"NIAD", "NMNC", "NIMC", "NI1D", "NH1D", "NI2D", "NH2D", "NI3D", "NH3D"} <= set(codes)


def test_mulch_matches_dssat_at_the_printed_precision(case_and_result):
    case, result = case_and_result
    codes = check(case, "Mulch.OUT", result.mulch, case.days + 1, 7)
    assert len(codes) == 7  # Every column of Mulch.OUT
    # The first tillage buries most of the mulch.
    assert result.mulch[0]["MWAD"] > 500
    assert result.mulch[-1]["MWAD"] < 0.5 * result.mulch[0]["MWAD"]


def test_season_results_match_dssat_summary(case_and_result):
    case, result = case_and_result
    expected = read_summary(DATA / case.folder / "Summary.OUT")
    # Every value of Summary.OUT but the treatment number
    codes = [code for code in expected if code in result.summary.values]
    assert len(codes) == 83
    for code in codes:
        printed = expected[code]
        assert result.summary[code] == pytest.approx(
            float(printed), abs=printed_tolerance(printed)
        ), code


def test_nitrogen_balance_of_the_soil_matches_dssat(case_and_result):
    case, result = case_and_result
    lines = (DATA / case.folder / "SoilNBalSum.OUT").read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))[1:].split()
    expected = dict(zip(header[4:], lines[-1].split()[4:]))  # After run, file, treatment, crop
    assert len(expected) == len(result.n_balance) == 26
    found = [
        code
        for code, printed in expected.items()
        if abs(float(printed) - result.n_balance[code]) > printed_tolerance(printed)
    ]
    assert found == case.known.get("SoilNBalSum.OUT", [])
    # DSSAT reports no N in the surface residues at the start, so its organic balance is off
    # by the N that the initial mulch has.
    assert float(expected["SN0Di"]) == result.n_balance["SN0Di"] == 0.0
    assert float(expected["OrgNBal"]) > 4.0
    assert result.n_balance["SNBAL"] == pytest.approx(0.0, abs=1.0e-4)


def make_land(case: Case) -> Land:
    values = load(DATA / case.folder, case)
    return Land(values.pop("experiment"), values.pop("treatment"), **values)


def read_soil_properties(case: Case) -> dict[int, list[dict[str, float | bool]]]:
    """Return the lines of ``SoilProperties.txt`` of a case, by day: one per layer."""
    lines = (DATA / case.folder / "SoilProperties.txt").read_text().splitlines()
    names = lines[0][1:].split()
    days: dict[int, list[dict[str, float | bool]]] = {}
    for line in lines[1:]:
        values = dict(zip(names, line.split()))
        tilled = values.pop("TILLED") == "T"
        row: dict[str, float | bool] = {name: float(text) for name, text in values.items()}
        row["TILLED"] = tilled
        days.setdefault(int(values["YRDOY"]), []).append(row)
    return days


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.folder)
def test_properties_of_the_tilled_soil_are_those_of_dssat(case):
    # DSSAT does not print the properties of the soil that tillage changes. These were
    # printed by a DSSAT-CSM built with a WRITE statement at the end of the integration of
    # SOILDYN.for, in single precision: the runoff curve number, the kinetic energy of the
    # rain since the tillage and the rain and irrigation since then, and for the top layers
    # what is left of the effect of tillage, the bulk density, the thickness, the water
    # limits, the saturated hydraulic conductivity, the organic carbon and the texture.
    expected = read_soil_properties(case)
    land = make_land(case)
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    compared = 0
    tilled_days = 0
    while not land.ended:
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        land.run(Phase.OUTPUT, result)
        soil = land.soilprop
        soildyn = land.soildyn
        for layer, row in enumerate(expected.get(land.yrdoy, []), start=1):
            assert row["L"] == layer
            assert soildyn.tilled is row["TILLED"]
            tilled_days += layer == 1 and soildyn.tilled
            simulated = {
                "CN": soil.cn,
                "SUMKE": soildyn.sumke,
                "CRAIN": soildyn.crain,
                "KECHGE": soildyn.kechge[layer],
                "BD": soil.bd[layer],
                "DLAYR": soil.dlayr[layer],
                "DUL": soil.dul[layer],
                "LL": soil.ll[layer],
                "SAT": soil.sat[layer],
                "SWCN": soil.swcn[layer],
                "OC": soil.oc[layer],
                "CLAY": soil.clay[layer],
                "SILT": soil.silt[layer],
            }
            for name, value in simulated.items():
                assert value == pytest.approx(row[name], rel=2.0e-6, abs=1.0e-9), (
                    land.yrdoy,
                    layer,
                    name,
                )
                compared += 1
    days = len(expected)
    top_layers = len(next(iter(expected.values())))
    assert compared == days * top_layers * 13
    assert days >= 22 and tilled_days >= 15


def test_irrigation_settles_a_tilled_soil_with_the_water_applied():
    # Wheat: harrowed on day 94 of 1982, 6.6 mm of rain the day after and an irrigation of
    # 65 mm, 70 % efficient, on day 96. The soil settles with the 65 mm that were applied
    # (TIL_IRR of IRRIG), not with the 45.5 mm that reach it.
    expected = read_soil_properties(CASES[0])
    assert expected[1982095][0]["TILLED"] and not expected[1982096][0]["TILLED"]
    assert expected[1982096][0]["CRAIN"] == pytest.approx(6.6 + 65.0)

    land = make_land(CASES[0])
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    while land.yrdoy < 1982096:
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        land.run(Phase.OUTPUT, result)
        if land.yrdoy == 1982095:
            assert land.soildyn.tilled
            assert land.soilprop.bd[1] < land.soildyn.bd_som[1] - 0.01
    assert land.till.tillvals.til_irr == 65.0
    assert land.irramt == pytest.approx(45.5)
    assert land.soildyn.crain == pytest.approx(71.6)
    assert not land.soildyn.tilled
    assert land.soilprop.bd[1] == land.soildyn.bd_som[1]
    assert land.soilprop.cn == land.soildyn.cn_init


def test_tillage_mixes_the_texture_of_the_layers():
    # The soil of IUAF9901 has 21 % of clay down to 31 cm and 27 % below: the subsoiler, which
    # works to 40 cm, brings clay up.
    land = make_land(CASES[1])
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    before = land.soilprop.clay[1:6]
    assert before == [21.0, 21.0, 21.0, 21.0, 27.0]
    while land.yrdoy < 1999129:
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        land.run(Phase.OUTPUT, result)
    after = land.soilprop.clay[1:6]
    assert all(clay > 21.0 for clay in after[:4])
    assert after[4] < 27.0
    for layer in range(1, 6):
        s = land.soilprop
        assert s.clay[layer] + s.silt[layer] + s.sand[layer] == pytest.approx(100.0)


# ----------------------------------------------------------------------------------------------
# The simulation option


def wheat(**changes) -> dict:
    """Return the arguments of the wheat run with some simulation options changed."""
    values = load(DATA / CASES[0].folder, CASES[0])
    options = values["experiment"].simulation_control(1).options
    for name, value in changes.items():
        setattr(options, name, value)
    return values


def test_tillage_changes_the_results():
    # Values of the Summary.OUT that DSSAT-CSM wrote for the same run with TILL = N. Without
    # tillage the mulch stays on the surface: less evaporation, more drainage, less nitrogen.
    untilled = {
        "HWAM": "2200",
        "ETCM": "306",
        "ESCM": "111",
        "ROCM": "0",
        "DRCM": "380",
        "NUCM": "68",
    }
    tilled = read_summary(DATA / CASES[0].folder / "Summary.OUT")
    assert (tilled["HWAM"], tilled["ESCM"], tilled["ROCM"]) == ("3549", "229", "5")
    summary = simulate(**wheat(till="N")).summary
    for code, printed in untilled.items():
        assert summary[code] == pytest.approx(float(printed), abs=printed_tolerance(printed)), code


@pytest.mark.parametrize("option", ["R", "y", "r"])
def test_tillage_is_on_with_y_or_r_in_capitals_or_not(option):
    assert simulate(**wheat(till=option)).summary.values == simulate(**wheat()).summary.values


@pytest.mark.parametrize("option", ["N", "A", None])
def test_tillage_is_off_with_any_other_value(option):
    assert (
        simulate(**wheat(till=option)).summary.values == simulate(**wheat(till="N")).summary.values
    )
    assert simulate(**wheat(till=option)).summary["HWAM"] != simulate(**wheat()).summary["HWAM"]


def test_without_a_water_balance_tillage_mixes_only_the_organic_matter():
    # SoilOrg runs without a water balance too, and mixes the soil on the days of tillage:
    # the organic carbon left in the soil changes (ksas8101_potential_till_trt6 of
    # test_options_management.py has DSSAT's values), and nothing else.
    tilled = simulate(**wheat(water="N")).summary
    untilled = simulate(**wheat(water="N", till="N")).summary
    changed = {code for code in tilled.values if tilled[code] != untilled[code]}
    assert changed == {"OCAM", "OCTAM"}


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"tdate": date(1981, 10, 5)}, "before the simulation starts"),
        ({"tdate": None}, "no date"),
        ({"tdep": None}, "no depth"),
        ({"timpl": None}, "implement"),
        ({"timpl": "TIXXX"}, "implement"),
    ],
)
@pytest.mark.parametrize("option", ["Y", "N"])
def test_a_tillage_level_that_dssat_does_not_accept_is_an_error(option, change, message):
    # The input module of DSSAT-CSM checks the tillage level of the treatment whatever the
    # tillage option is.
    values = wheat(till=option)
    event = values["experiment"].tillage(1).events[0]
    for name, value in change.items():
        setattr(event, name, value)
    with pytest.raises(ValueError, match=message):
        simulate(**values)


def test_an_implement_that_is_not_in_the_file_is_an_error_if_the_soil_is_tilled():
    values = wheat()
    values["experiment"].tillage(1).events[0].timpl = "TI099"
    with pytest.raises(ValueError, match="TI099"):
        simulate(**values)
    # Without tillage the implements are not looked up.
    values = wheat(till="N")
    values["experiment"].tillage(1).events[0].timpl = "TI099"
    assert simulate(**values).summary["HWAM"] == pytest.approx(2200, abs=0.5)


def test_a_tillage_level_that_the_experiment_lacks_is_an_error():
    values = wheat()
    values["experiment"].treatment(6).mt = 2
    with pytest.raises(KeyError):
        simulate(**values)
