"""WTDEPT and OPWBAL at integer-output boundaries in DSSAT-CSM 4.8.6.4."""

import pytest
from conftest import INPUTS, arguments

from cropsimpy.core.fortran import nint
from cropsimpy.core.simulation import simulate


@pytest.mark.parametrize(
    "filex, treatment, weather, yrdoy, field, value, printed",
    [
        ("UFGA8201.MZX", 1, ("UFGA8201.WTH",), 1982099, "DTWT", 169.5, 170),
        ("EBPL8501.MZX", 1, ("EBCH8401.WTH", "EBCH8501.WTH"), 1985005, "DTWT", 112.5, 113),
        ("BRPI0202.MZX", 5, ("BRPI0201.WTH",), 2002179, "IRRC", 265.5, 266),
    ],
)
def test_soilwat_half_units(filex, treatment, weather, yrdoy, field, value, printed):
    # In double the depth interpolation and accumulated irrigation fall just
    # below the half-unit. OPWBAL applies NINT to the REAL value at write time.
    options = arguments(INPUTS / filex, treatment, weather, "MZ.SOL", "MZCER048")
    rows = simulate(**options, outputs={"SoilWat.OUT"}).soil_water
    (record,) = (r for r in rows if r["YEAR"] * 1000 + r["DOY"] == yrdoy)
    assert record[field] == value
    assert nint(record[field]) == printed


def test_soybean_irrigation_total_is_real_before_nint():
    """UFGA7902 T2. The cumulative depth first reaches 67.5 mm on DOY 148."""
    from conftest import DATA
    from reference.validate_soybean import Inputs

    from cropsimpy.management import Experiment

    filex = DATA / "soybean" / "UFGA7902" / "UFGA7902.SBX"
    inputs = Inputs(INPUTS / "soybean", INPUTS)
    inputs.start_experiment(filex)
    experiment = Experiment.from_filex(filex)
    inputs.run(experiment, 1)
    rows = inputs.run(experiment, 2).soil_water
    (record,) = (r for r in rows if r["YEAR"] == 1979 and r["DOY"] == 148)
    assert record["IRRC"] == 67.5
    assert nint(record["IRRC"]) == 68


def test_wbal_converts_storage_and_adds_et_in_real():
    """UYLECS11 and UYLECS21, at the hundredth-mm boundaries of WBAL."""
    from types import SimpleNamespace

    from cropsimpy.core.precision import land_precision
    from cropsimpy.soil.wbal import Wbal

    @land_precision
    def reports(land):
        # The same profile passes from the end of soybean to the start of wheat.
        cm = 45.762500762939453
        balance = Wbal(daily=True, meinf="S")
        balance.seasinit(2013001, 0, cm, 0, 0, 0, 0)
        text, residual = balance.seasend(
            2013001,
            2013120,
            cm,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            0,
            ces=14.821039199829102,
            cep=130.41395568847656,
            ceo=200.0,
            nbund=0,
            cef=0,
            totbundro=0,
        )
        row = balance.summary(
            27, "UYLECS11.SQX", 1, "WH", cm, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, residual
        )
        return balance.daily[0], text, row

    initial, report, summary = reports(SimpleNamespace(crop_code="WH"))
    assert initial["SWTD"] == summary["SWTDi"] == summary["SWTD"] == 457.625
    assert [s.split()[-1] for s in report.splitlines() if "Soil H20" in s] == ["457.62"] * 2
    (et,) = (s for s in report.splitlines() if "Total evapotranspiration" in s)
    assert et.split()[-1] == "145.24"


def test_opwbal_extractable_water_at_maturity():
    """UYLETM22, run 13. SUMSW accumulates the two profiles separately in REAL."""
    from types import SimpleNamespace

    from cropsimpy.core.precision import land_precision
    from cropsimpy.soil.soildyn import SoilProp
    from cropsimpy.soil.watbal import Watbal

    @land_precision
    def extractable(land):
        profile = SoilProp()
        profile.nlayr = 8
        profile.dlayr[1:9] = [
            5.19951057,
            10,
            15,
            15,
            15.0115681,
            30.0143433,
            30.0035439,
            30.0161228,
        ]
        profile.ll[1:9] = [
            0.138868153,
            0.138,
            0.166,
            0.24,
            0.226987138,
            0.220989451,
            0.21799691,
            0.194984511,
        ]
        sw = [0, 0.191227, 0.173544, 0.195103, 0.311291, 0.282499, 0.259103, 0.27365, 0.297241]
        return Watbal(profile, sw, "Y").pesw()

    assert nint(extractable(SimpleNamespace(crop_code="WH")) * 10.0) == 89


def test_soildyn_capacity_and_saturation_at_half_hundredths():
    """UYLECM31, run 41 on 2020/116. SOILDYN updates the profile after changes in SOM."""
    from types import SimpleNamespace

    from cropsimpy.core.precision import land_precision
    from cropsimpy.soil.soildyn import Soildyn, SoilProp

    @land_precision
    def profile_output(land):
        soil = SoilProp()
        soil.nlayr = 8
        soil.dlayr[1:9] = [5.94203329, 10, 15, 15, 15.0178642, 30.0353661, 30.0003147, 30]
        soil.dul[1:9] = [
            0.36153388,
            0.329,
            0.351,
            0.385,
            0.386403054,
            0.384419709,
            0.3730039,
            0.373,
        ]
        soil.ll[1:9] = [
            0.184689045,
            0.181,
            0.209,
            0.252,
            0.253984511,
            0.254976451,
            0.244999737,
            0.245,
        ]
        soil.sat[1:9] = [0.525, 0.525, 0.51, 0.488, 0.482, 0.462, 0.451, 0.451]
        soil.bd[1:9] = [1.2] * 8
        dynamics = Soildyn(soil, "Y", "S")
        dynamics.seasinit()
        dynamics.integr([0.0] * 9)
        return dynamics.daily_output(2020116, 1, 1)

    # With double-precision layer products, TOTAW is just above the half-unit.
    row = profile_output(SimpleNamespace(crop_code="WH"))
    assert row["TOTAW"] == 202.125
    assert f"{row['TOTAW']:.2f}" == "202.12"
    assert f"{row['SAT1']:.2f}" == f"{row['SAT2']:.2f}" == "0.52"
