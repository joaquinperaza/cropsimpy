"""CROPGRO leaf photosynthesis against DSSAT-CSM 4.8.6.4 (SPAM/ETPHOT.for).

The three reference records are from treatment 1 of CLMO8501. Weather comes
from CLMO8501.WTH. Canopy and uptake inputs are the values at entry to ETPHOT
in a local trace of the same run. Expected daily values are from ETPhot.OUT.
"""

import pytest
from conftest import INPUTS

from cropsimpy.core.dates import from_yrdoy
from cropsimpy.core.fortran import single
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.spam.etphot import ETPhot, _disease_factor, pgind
from cropsimpy.spam.etphr import canopg, pgleaf
from cropsimpy.spam.radabs import radabs
from cropsimpy.weather.weather import Weather, WeatherDay
from cropsimpy.weather.weathr import Weathr


@pytest.fixture
def evans():
    cultivar = Cultivar.from_cul(INPUTS / "SBGRO048.CUL", "IB0011")
    species = Species.from_spe(INPUTS / "SBGRO048.SPE")
    soil = SoilProp()
    soil.salb = 0.11
    soil.dul[1:3] = [0.467, 0.449]
    return ETPhot(cultivar, species, 74.0, 0.0, soil)


def morris(doy, srad, tmax, tmin, par, co2):
    day = from_yrdoy(1985000 + doy)
    record = WeatherDay(day, srad, tmax, tmin, 0.0, par=par)
    driver = Weathr(Weather("CLMO", 45.56, -95.67, days=[record]))
    if hasattr(driver, "co2val"):
        driver.seasinit(day)
        weather = driver.rate(day)
        weather.co2 = co2
        return weather
    return driver.rate(day, co2)


@pytest.mark.parametrize(
    "daily, canopy, growth, uptake, expected",
    [
        (
            (151, 19.5, 18.3, 11.7, 38.8, 345.72),
            (0.0211619698, 0.0360621884, 0.0358747169, 25.3, 5.93333387, 214.418411),
            (1.0, 10000, 0.0, 0.0),
            (0.0364360809, 0.0371414907),
            "1.90 0.37 0.01 1.84 4.66 4.66 5.93 5.93 0.64 0.63 17.52 15.18",
        ),
        (
            (197, 19.9, 27.8, 11.1, 39.5, 345.91),
            (1.41760051, 0.359623343, 0.350671738, 25.3, 5.45116234, 306.008209),
            (1.0, 10000, 0.0, 0.0),
            (2.19980717, 1.19460225),
            "57.46 18.76 0.73 53.32 3.45 3.17 5.59 5.38 0.73 0.67 25.82 19.89",
        ),
        (
            (249, 21.4, 26.1, 15.6, 42.5, 345.99),
            (2.21207905, 0.733957708, 0.687819064, 25.3, 3.40781665, 236.377686),
            (1.0, 77, 0.862044930, 0.905979335),
            (3.13332701, 2.32265759),
            "81.06 21.76 0.90 68.98 4.50 4.06 3.61 3.28 0.77 0.59 24.49 20.75",
        ),
    ],
)
def test_daily_output(evans, daily, canopy, growth, uptake, expected):
    weather = morris(*daily)
    das = daily[0] - 139
    evans.rate(weather, [0, 0.49, 0.48], das, *canopy, *growth, *uptake, "Y")
    row = evans.daily_output(weather.yrdoy, das)
    assert (row["YEAR"], row["DOY"], row["DAS"]) == (1985, daily[0], das)
    codes = [
        "LI%D",
        "PHAD",
        "PHAN",
        "LI%N",
        "SLLN",
        "SLHN",
        "N%LN",
        "N%HN",
        "LMLN",
        "LMHN",
        "TGON",
        "TGAV",
    ]
    assert [f"{row[key]:.2f}" for key in codes] == expected.split()
    assert evans.agefac == 1.0  # The final ETPHR call is at midnight.


def test_leaf_rates_at_noon_after_emergence(evans):
    # Hour 12 at DAS 12. CANOPG sees the three sunlit leaf orientations separately.
    w = morris(151, 19.5, 18.3, 11.7, 38.8, 345.72)
    p = evans.p
    light = radabs(
        0.0,
        w.azzon[12],
        w.beta[12],
        1.0 / (0.74 * 25.3),
        0.0360621884,
        0.0358747169,
        w.frdifp[12],
        p.lfangd,
        0.0,
        w.parhr[12],
        0.74,
        p.scvp,
        0.0211619698,
    )
    assert light.laisl == pytest.approx(0.0163469519)
    assert light.laish == pytest.approx(0.00481501780)
    assert light.parsun[1:] == pytest.approx([970.349670, 878.564087, 786.778503])
    assert light.parsh == pytest.approx(651.407715)
    hour = canopg(p, light, w.co2, 5.93333387, 214.418411, w.tairhr[12], w.tmin)
    assert hour.pghr == pytest.approx(0.296442658)
    assert hour.agefac == pytest.approx(1.02857149)


def test_seed_filling_water_stress_carries_over_and_resets(evans):
    weather = morris(249, 21.4, 26.1, 15.6, 42.5, 345.99)
    inputs = {
        "weather": weather,
        "sw": [0, 0.25, 0.21],
        "xlai": 2.2,
        "canht": 0.73,
        "canwh": 0.69,
        "pltpop": 25.3,
        "rnitp": 3.4,
        "slaad": 236.0,
        "excess": 1.0,
        "nr5": 77,
        "dxr57": 0.8,
        "xpod": 0.9,
        "eop": 4.0,
        "trwup": 0.2,
    }
    evans.rate(das=77, iswwat="N", **inputs)
    potential = evans.pg
    assert potential > 0.0
    assert evans.cumstr == 0.0
    evans.rate(das=78, iswwat="Y", **inputs)
    assert evans.swfac == pytest.approx(0.5)
    assert evans.cumstr == pytest.approx(0.012)
    assert evans.pg == pytest.approx(0.5 * potential * (1.0 - 0.3 * 0.012))
    evans.rate(das=79, iswwat="Y", **inputs)
    assert evans.cumstr == pytest.approx(0.024)
    assert evans.pg == pytest.approx(0.5 * potential * (1.0 - 0.3 * 0.024))
    evans.seasinit()
    assert evans.pg == evans.cumstr == 0.0
    evans.rate(das=1, iswwat="Y", xhlai=0.0, **inputs)
    assert evans.pg == 0.0
    assert evans.tgon == weather.tairhr[12]


def test_diseased_leaf_fraction_uses_a_real_exponent():
    # GHWA0305 peanut, treatment 7: the PDLA from DOY 247 enters PGLFEQ on DOY 248.
    # The Fortran reference evaluates BETAMX as 0x3F43EE9E. A double power rounded
    # to REAL gives 0x3F43EE9D, changing GL%D in PlantC.OUT from DOY 258 onward.
    assert _disease_factor(6.466668128967285, 4.0) == single(0.7653597593307495)
    assert _disease_factor(0.0, 4.0) == 1.0
    assert _disease_factor(100.0, 4.0) == 0.0
    assert _disease_factor(100.0, 0.0) == 1.0


def test_dry_soil_albedo_and_leaf_light_limits():
    dul = [0, 0.3, 0.5]
    assert pgind(0.08, dul, [0, 0.4, 0.4]) == pytest.approx(0.08)
    assert pgind(0.08, dul, [0, 0.1, 0.3]) == pytest.approx(0.09)
    assert pgleaf(350, 0, 1500, 0.05, 25) == (0.0, 0.0)
    assert pgleaf(350, 1, 1500, 0.05, 25)[1] == 1.0


def test_canopy_width_reaches_row_spacing(evans):
    # As in GAGR0201, an 18 cm row is 0.180000007 m in the REAL planting
    # record. A canopy capped at 0.18 m must take the full-cover branch.
    evans.rowspc = single(0.18)
    evans.azir = -99.0
    weather = morris(197, 19.9, 27.8, 11.1, 39.5, 345.91)
    terms = (16.0, 5.93333292, 345.322723, 1.0, 10000, 0.0, 0.0, 0.682505012, 0.126429468, "Y")
    evans.rate(weather, [0, 0.2, 0.2], 59, 0.272561520, 0.173867822, evans.rowspc, *terms)
    fully_shaded = evans.pg
    assert fully_shaded > 0
    evans.rate(weather, [0, 0.2, 0.2], 59, 0.272561520, 0.173867822, 0.18, *terms)
    assert evans.pg == fully_shaded
