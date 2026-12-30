"""CERES-Rice establishment, with DSSAT-CSM 4.8.6.4 and its original Fortran routines."""

import gzip
from dataclasses import replace

import pytest
from conftest import DATA, INPUTS

from cropsimpy.core.fortran import nint, single
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.crops.ricer import (
    Inputs,
    calcshk,
    cultivar_as_read,
    initialize,
    plant_init,
    rice_init,
    seedling,
    thermal_time,
    transplant,
    transplant_phenol,
)
from cropsimpy.management import Experiment

REF = DATA / "ricer_establishment"


def rice_inputs(method="T", day=1985246, **changes):
    experiment = Experiment.from_filex(INPUTS / "DTSP8502.RIX")
    planting = replace(experiment.planting(1), plme=method, **changes)
    return Inputs(
        Cultivar.from_cul(INPUTS / "RICER048.CUL", "IB0020"),
        Species.from_spe(INPUTS / "RICER048.SPE"),
        planting,
        day,
        day,
        iswwat="Y",
        iswnit="Y",
    )


def test_cultivar_as_passed_to_ricer():
    for line in (REF / "cultivars.txt").read_text().splitlines():
        cultivar = Cultivar.from_cul(INPUTS / "RICER048.CUL", line[:6])
        saved = dict(cultivar.coefficients)
        values = cultivar_as_read(cultivar)
        codes = [
            "P1",
            "P2R",
            "P5",
            "P2O",
            "G1",
            "G2",
            "G3",
            "PHINT",
            "THOT",
            "TCLDP",
            "TCLDF",
            "FOZ1",
            "SFOZ1",
            "OBASE",
        ]
        assert [values[k] for k in codes] == [float(line[i : i + 6]) for i in range(30, 114, 6)]
        assert cultivar.coefficients == saved


def test_seasonal_inputs():
    s = initialize(rice_inputs())
    assert (s.modelver, s.shockfac, s.pormin, s.rwuep1, s.rwumx, s.rlwr) == (
        1,
        1,
        0,
        1.5,
        single(0.03),
        single(1.05),
    )
    assert s.co2x[1:] == [0, 220, 330, 440, 550, 660, 770, 880, 990, 9999]
    assert len(s.co2y) == 11 and s.co2y[10] == 1.5
    assert (s.istage, s.stgdoy[14], s.stname[11]) == (1, 1985246, "Transplant")
    assert s.p1 == single(528.6) and s.p1t == s.p1
    assert s.tage == 25 and s.sdepth == 5
    with pytest.raises(ValueError, match="RWEP"):
        inputs = rice_inputs()
        del inputs.species.coefficients["RWEP"]
        initialize(inputs)


@pytest.mark.parametrize(
    "method,age,itrans,field,growing,sow",
    [
        ("S", 0, 1, True, True, 1985003),
        ("S", 1, 4, False, True, 1985002),
        ("S", 4, 4, False, True, 1984365),
        ("S", 5, 1, True, True, 1985003),
        ("N", 25, 2, False, True, 1984344),
        ("P", 25, 4, False, True, 1984344),
        ("T", 25, 3, True, False, 1985003),
        ("R", 25, 3, True, False, 1985003),
    ],
)
def test_rice_init(method, age, itrans, field, growing, sow):
    s = initialize(rice_inputs(method, 1985003, page=age))
    assert (s.itrans, s.field, s.tf_gro, s.yrsow, s.yrnurse) == (itrans, field, growing, sow, sow)
    assert s.plme == ("P" if itrans == 4 else method)
    assert not s.ltrans and s.presow


def test_nursery_without_reported_planting():
    s = initialize(rice_inputs("N"))
    s.yrplt, s.yrsow = -99, 1984360
    rice_init(s, 1985250)
    assert s.yrplt == 1985019
    assert not s.presow


@pytest.mark.parametrize(
    "method,ppop,expected",
    [("S", 57, 57), ("P", 57, 57), ("S", None, 75), ("T", 57, 75), ("N", 57, 75)],
)
def test_population(method, ppop, expected):
    s = initialize(rice_inputs(method, ppop=ppop, plph=0, plrs=None))
    assert s.rowspc == single(0.2)
    plant_init(s)
    assert s.npph == 3 and s.tplants == 25
    assert s.plants == s.pltpop == expected
    plant_init(s)
    assert s.plants == expected


@pytest.mark.parametrize(
    "method,changes,reason",
    [
        ("T", {"pldp": 0}, "depth"),
        ("T", {"pldp": 101}, "depth"),
        ("T", {"pldp": None}, "depth"),
        ("Z", {}, "PLME"),
        ("T", {"penv": None}, "PENV"),
        ("S", {"ppop": 0, "ppoe": None}, "population"),
    ],
)
def test_invalid_inputs(method, changes, reason):
    with pytest.raises(ValueError, match=reason):
        initialize(rice_inputs(method, **changes))


@pytest.mark.parametrize(
    "case,day,age,weight,tmax",
    [
        (1, 1985246, 25, 0, 32.5),
        (2, 1985190, 15, 30, 25.0),
        (3, 1985190, 10, 0, 27.0),
    ],
)
@pytest.mark.parametrize("mode", [1, 2])
def test_transplant_and_shock_fortran(case, day, age, weight, tmax, mode):
    """Compare all 21 state variables at REAL precision with the Fortran driver."""
    inputs = rice_inputs("T", day, page=age, plwt=weight)
    inputs.species.coefficients["SHME"] = [mode]
    s = initialize(inputs)
    transplant_phenol(s)
    transplant(s, tmax=tmax)
    names = [
        "plants",
        "seedni",
        "space",
        "p1",
        "p8",
        "p9",
        "sdtt_tp",
        "xst_tp",
        "tage",
        "lai",
        "lfwt",
        "stmwt",
        "rtwt",
        "biomas",
        "rootn",
        "stovn",
        "trlos",
        "cumdtt",
        "tshock",
        "carbo",
    ]
    rows = [
        row.split()
        for row in (REF / "reference.txt").read_text().splitlines()
        if row.startswith(f"{case} {mode} ")
    ]
    assert len(rows) == 4
    for i, row in enumerate(rows):
        assert int(row[2]) == i
        s.dtt = 18.0
        s.cumdtt = single(s.cumdtt + s.dtt)
        s.carbo = 1.0
        calcshk(s, day + i, tmax=tmax, tmin=23.9)
        for code, expected in zip(names, row[3:], strict=True):
            assert getattr(s, code) == single(float(expected)), (code, i)


def _weather():
    for row in (REF / "weather.txt").read_text().splitlines()[1:]:
        values = row.split()
        yield (
            int(values[0]) * 1000 + int(values[1]),
            {
                "tmax": float(values[10]),
                "tmin": float(values[11]),
                "srad": float(values[7]),
                "dayl": float(values[5]),
            },
        )


@pytest.mark.parametrize("method", ["S", "P", "N", "T", "R"])
def test_dtsp8502_recorded_dates(method):
    s = initialize(rice_inputs(method))
    dttc = 0
    thermal = [int(row.split()[-1]) for row in (REF / "thermal_days.txt").read_text().splitlines()]
    variant = {"S": "seed", "P": "pregerminated", "N": "nursery"}.get(method, "phenol")
    with gzip.open(REF / f"{variant}.txt.gz", "rt") as trace:
        inputs = trace.read().splitlines()[::2]
    for i, (yrdoy, weather) in enumerate(_weather()):
        if i == 0 and s.itrans in (2, 3):
            transplant_phenol(s)
        if s.itrans != 3:
            layers = [single(float(v)) for v in inputs[i].split()[21:]]
            seedling(
                s,
                yrdoy,
                **weather,
                dlayr=[0, *layers[:6]],
                sw=[0, *layers[12:]],
                ll=[0, *layers[6:12]],
            )
            if method == "S":
                dttc += nint(s.dtt)
                assert dttc == thermal[i]
        if i == 0:
            plant_init(s)
            if s.itrans in (2, 3):
                transplant(s, tmax=weather["tmax"])
        if s.istage == 1:
            break
    stages = {"Sowing": 7, "Germinate": 8, "Emergence": 9, "Prgerm": 10, "Transplant": 11}
    events = [
        row.split()
        for row in (REF / "events.txt").read_text().splitlines()
        if row.startswith(method + " ")
    ]
    assert events
    for event in events:
        assert s.stgdoy[stages[event[4]]] == s.yrplt + int(event[3])
        if event[4] == "Transplant" and method in ("T", "R"):
            assert f"{s.lai:.2f}" == event[6]
            assert nint(s.biomas * s.plants * 10.0) == int(event[5])


def test_dry_seed_failure_on_day_40():
    s = initialize(rice_inputs("S", page=0))
    for i in range(41):
        seedling(
            s,
            s.yrplt + i,
            tmax=30,
            tmin=20,
            dayl=12,
            srad=18,
            dlayr=[0, 5, 15, 20],
            sw=[0, 0.3, 0.1, 0.1],
            ll=[0, 0.1, 0.1, 0.1],
        )
        assert s.l0 == 2
        if i < 40:
            assert s.istage == 8 and s.sumdtt == 0.0
    assert s.istage == 6 and s.plants == 0 and s.harvmat > 0


def test_water_switch_and_seeding_depth():
    for depth in (2, 5):
        inputs = rice_inputs("P", pldp=depth)
        s = initialize(replace(inputs, iswwat="N"))
        assert s.iswnit == "N"
        seedling(s, s.yrplt, tmax=28, tmin=18, srad=20, dayl=12)
        assert s.p9 == 10 * depth + 20
    s = initialize(replace(rice_inputs(), iswwat="N"))
    transplant_phenol(s)
    calcshk(s, s.yrplt, tmax=32.5, tmin=23.9)
    assert s.tshock == 1


def test_drought_effect_by_stage_and_bunds():
    weather = {"tmax": 25, "tmin": 15, "srad": 20, "dayl": 12, "leafno": 11, "phefac": 0.25}
    assert thermal_time(**weather, istage=1) == 11
    assert thermal_time(**weather, istage=1, bunded=True) == 2.75
    assert thermal_time(**weather, istage=3, bunded=True) < 2.75
    assert thermal_time(**weather, istage=4, bunded=True) == 13.75
