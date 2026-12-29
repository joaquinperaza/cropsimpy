"""CERES-Sorghum inputs and development against DSSAT-CSM 4.8.6.4.

For the source of the daily values see tests/data/sgcer_phenology/README.md.
"""

import pytest
from conftest import DATA, INPUTS

from cropsimpy.core.dates import from_yrdoy
from cropsimpy.core.fortran import single as f
from cropsimpy.crops import sgcer
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.crops.sgcer.grosub import leaf_development
from cropsimpy.weather import Weather
from cropsimpy.weather._real import daylen_real, twilight_real

REFERENCE = DATA / "sgcer_phenology"


def inputs(code: str = "IB0026") -> sgcer.Inputs:
    cultivar = Cultivar.from_cul(INPUTS / "SGCER048.CUL", code)
    assert cultivar.eco is not None
    return sgcer.Inputs(
        crop="SG",
        cultivar=cultivar,
        ecotype=Ecotype.from_eco(INPUTS / "SGCER048.ECO", cultivar.eco),
        species=Species.from_spe(INPUTS / "SGCER048.SPE"),
        yrsim=1980165,
        yrplt=1980169,
        ppop=18.0,
        ppoe=18.0,
        plrs=45.0,
        pldp=5.0,
    )


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        # DSSAT48.INP, *CULTIVAR for ITHY8001, CSKU8201 and ITSA1415.
        ("IB0026", (410.0, 102.00, 13.6, 40.0, 617.5, 152.5, 81.50, 640.0, 49.0, 0.0, 6.0)),
        ("IB0040", (247.8, 186.30, 12.3, 87.2, 617.5, 152.5, 81.50, 666.5, 49.0, 22.0, 6.0)),
        ("IB0059", (500.0, 300.00, 12.8, 1800.0, 640.5, 300.5, 81.50, 350.0, 55.0, 0.5, 2.0)),
    ],
)
def test_cultivar_as_read(code, expected):
    run = inputs(code)
    original = dict(run.cultivar.coefficients)
    state = sgcer.initialize(run)
    names = ["p1", "p2", "p2o", "p2r", "panth", "p3", "p4", "p5", "phint", "g1", "g2"]
    assert [getattr(state, name) for name in names] == list(map(f, expected))
    assert state.pbase == state.psat == -99.0
    assert run.cultivar.coefficients == original


@pytest.mark.parametrize(("g2", "rounded"), [(5.95, 5.9), (5.954, 6.0), (5.98, 6.0)])
def test_real_before_decimal_rounding(g2, rounded):
    run = inputs()
    run.cultivar.coefficients["G2"] = g2
    assert sgcer.initialize(run).g2 == f(rounded)


@pytest.mark.parametrize(
    ("pbase", "psat", "pair"),
    [(0.01, 11, (-99, -99)), (12, 0, (-99, -99)), (0.011, 11.126, (0.01, 11.13))],
)
def test_optional_pair_threshold_precedes_rounding(pbase, psat, pair):
    run = inputs()
    run.cultivar.coefficients.update(PBASE=pbase, PSAT=psat)
    state = sgcer.initialize(run)
    assert (state.pbase, state.psat) == tuple(map(f, pair))


def test_species_and_ecotype():
    run = inputs("IB0059")
    state = sgcer.initialize(run)
    assert (state.stpc, state.rtpc, state.tilfac, state.plam) == (3.0, f(0.2), 1.0, 6000.0)
    assert state.tbase == 11.0
    assert state.prftc[1:] == [8, 20, 40, 44]
    assert state.rgfil[1:] == [7, 22, 27, 35]
    assert state.co2x[10] == 9999
    assert state.co2y[10] == f(1.08)
    assert (state.pliglf, state.pligrt) == (f(0.07), f(0.07))
    assert (state.pormin, state.rwumx, state.rlwr) == (f(0.05), f(0.03), f(0.98))
    assert state.stgdoy[14] == -99
    run.iswpho = "Y"
    assert sgcer.initialize(run).fslfp == f(0.05)
    del run.species.coefficients["FSLFP"]
    with pytest.raises(ValueError, match="FSLFP"):
        sgcer.initialize(run)
    run.iswpho = "N"
    sgcer.initialize(run)
    run.ecotype.coefficients["PLAM"] = 0.0
    with pytest.raises(ValueError, match="PLAM"):
        sgcer.initialize(run)


def test_planting():
    run = inputs()
    run.ppoe, run.ppop, run.plrs, run.pldp = -99.0, 18.13, -99, 5.48
    state = sgcer.initialize(run)
    assert (state.pltpop, state.rowspc, state.sdepth) == (f(18.1), 23.0, 5.5)
    run.ppop = -99
    with pytest.raises(ValueError, match="population"):
        sgcer.initialize(run)
    run.ppop, run.pldp = 18, 101
    with pytest.raises(ValueError, match="depth"):
        sgcer.initialize(run)


def soil_at_germination(s: sgcer.State) -> None:
    s.nlayr = 10
    s.dlayr[1:11] = [5, 10, 7, 15, 15, 15, 15, 30, 30, 30]
    s.ll[1:11] = list(map(f, [0.08, 0.085, 0.09, 0.125, 0.125, 0.15, 0.15, 0.16, 0.173, 0.193]))
    s.sw[1:11] = list(map(f, [0.099, 0.244, 0.259, 0.189, 0.135, 0.16, 0.16, 0.175, 0.2, 0.2]))


@pytest.mark.parametrize(
    ("case", "pair", "dates"),
    [
        ("pot", None, (31, 58, 67, 72, 109)),
        ("short", (12, 11), (26, 53, 61, 66, 103)),
        ("long", (16, 12.5), None),
    ],
)
def test_daily_development(case, pair, dates):
    run = inputs()
    if pair is not None:
        run.cultivar.coefficients.update(PBASE=pair[0], PSAT=pair[1])
        run.iswwat = run.iswnit = "Y"
    s = sgcer.initialize(run)
    soil_at_germination(s)
    weather = Weather.from_wth(INPUTS / "ITHY8001.WTH")
    daily = (REFERENCE / f"{case}.txt").read_text().splitlines()[1:]
    assert len(daily) == (104 if case == "short" else 110)
    for row in daily:
        doy, xn, stage, dtt = row.split()
        s.yrdoy = 1980000 + int(doy)
        date = from_yrdoy(s.yrdoy)
        record = weather.day(date)
        s.srad, s.tmax, s.tmin = map(f, (record.srad, record.tmax, record.tmin))
        s.dayl = daylen_real(int(doy), weather.lat)[0]
        s.twilen = twilight_real(int(doy), weather.lat)
        sgcer.phenol(s)
        leaf_development(s)
        assert f"{s.dtt:.2f}" == dtt, doy
        assert f"{s.xn:.1f}" == xn, doy
        assert (s.istage if s.leafno > 0 else 0) == int(stage), doy
    assert [s.stgdoy[k] for k in (7, 8, 9, 1)] == [1980169, 1980170, 1980174, 1980194]
    if dates is None:
        assert s.istage == 2 and s.sind > 1.0 and s.cump2 == 0.0
        assert s.stgdoy[2] == s.isdate == s.mdate == -99
    else:
        assert [s.stgdoy[k] - s.yrplt for k in (2, 3, 16, 4, 6)] == list(dates)
        assert s.stgdoy[5] == -99
        assert s.mdate == s.stgdoy[6] and s.isdate == s.stgdoy[16]
        assert s.cropstatus == 1


def test_germination_uses_next_layer_under_dry_seed():
    run = inputs()
    run.iswwat = "Y"
    s = sgcer.initialize(run)
    soil_at_germination(s)
    s.yrdoy = s.yrplt
    sgcer.phenol(s)
    assert s.l0 == 2
    s.sw[2], s.sw[3] = s.ll[2], s.ll[3]
    s.yrdoy += 1
    sgcer.phenol(s)
    assert s.istage == 8
    s.sw[3] = f(s.ll[3] + 0.06)
    s.yrdoy += 1
    sgcer.phenol(s)
    assert s.istage == 9 and s.stgdoy[8] == s.yrdoy


def test_deep_planting_fails_after_p9():
    run = inputs()
    run.pldp = 20
    s = sgcer.initialize(run)
    s.tmax = s.tmin = 25.0
    for day in range(12):
        s.yrdoy = s.yrplt + day
        sgcer.phenol(s)
        if day < 11:
            assert s.mdate == -99
    assert s.p9 == 170 and s.dget == 150
    assert s.istage == 6 and s.cropstatus == 12 and s.mdate == s.yrdoy
    assert s.pltpop == 0.0


def test_potential_phenology_from_weather():
    weather = Weather.from_wth(INPUTS / "ITHY8001.WTH")
    result = sgcer.potential_phenology(inputs(), weather)
    daily = (REFERENCE / "pot.txt").read_text().splitlines()[1:]
    assert len(result.daily) == len(daily) == 110
    for day, reference in zip(result.daily, daily, strict=True):
        assert f"{day.yrdoy % 1000} {day.xn:.1f} {day.gstd} {day.dtt:.2f}" == reference
    assert result.daily[0].istage == 8 and result.daily[0].gstd == 0
    assert result.stgdoy[2] == 1980200
    assert result.isdate == 1980236 and result.mdate == 1980278 and result.cropstatus == 1


def test_potential_phenology_incomplete_and_missing_weather():
    weather = Weather.from_wth(INPUTS / "ITHY8001.WTH")
    weather.days = [day for day in weather.days if day.date <= from_yrdoy(1980194)]
    result = sgcer.potential_phenology(inputs(), weather)
    assert result.stgdoy[1] == 1980194 and result.stgdoy[2] == -99
    assert result.cropstatus == result.mdate == -99
    weather.days.pop(-2)
    with pytest.raises(ValueError, match="Missing weather"):
        sgcer.potential_phenology(inputs(), weather)
    weather.day(from_yrdoy(1980169)).srad = None
    with pytest.raises(ValueError, match="SRAD"):
        sgcer.potential_phenology(inputs(), weather)


@pytest.mark.parametrize("flag", ["iswwat", "iswnit", "iswpho", "iswpot", "iswdis"])
def test_potential_phenology_rejects_coupled_runs(flag):
    run = inputs()
    setattr(run, flag, "Y")
    with pytest.raises(ValueError, match="simulate for a coupled run"):
        sgcer.potential_phenology(run, Weather.from_wth(INPUTS / "ITHY8001.WTH"))


def test_itsa1415_dew_point_at_csv_precision():
    from cropsimpy.core.fortran import single
    from cropsimpy.weather._real import calc_tdew_real

    assert calc_tdew_real(27.6, 46.2) == single(15.0058527)
