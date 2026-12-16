"""Unrounded SPAM fluxes from the DSSAT-CSM 4.8.6.4 mode-A soybean runs."""

from conftest import INPUTS

from cropsimpy.core.fortran import single
from cropsimpy.crops.genotype import Cultivar, Species
from cropsimpy.soil.soildyn import SoilProp
from cropsimpy.spam._water_real import RootWu, Stemp
from cropsimpy.spam.etphr import LeafParameters, canopg
from cropsimpy.spam.radabs import radabs, shadow


def test_first_daylight_canopy_assimilation():
    """UFGA7801 T1, DAS 6 at 07:00. Compare both leaf classes before integrating PG."""
    species = Species.from_spe(INPUTS / "SBGRO048.SPE")
    p = LeafParameters(Cultivar("trace", coefficients={"LFMAX": 1.0}), species)
    spacing = single(0.91)
    betn = single(1.0 / single(spacing * single(29.9)))
    light = radabs(
        0.0,
        single(-75.5475006),
        single(23.7714672),
        betn,
        single(0.0342051722),
        single(0.0341865234),
        1.0,
        p.lfangd,
        0.0,
        single(318.186279),
        spacing,
        p.scvp,
        single(0.0209608115),
    )
    assert (light.laisl, light.laish) == (single(0.0177515112), single(0.00320930034))
    assert light.parsh == single(205.897858)
    assert light.parsun[1:] == [single(232.768753)] * 3
    hour = canopg(
        p,
        light,
        single(335.49),
        single(5.93333387),
        single(190.317413),
        single(23.6796207),
        single(22.2),
    )
    assert hour.pghr == single(0.221126020)


def test_ground_shading_before_full_cover():
    """UFGA7801 T1, DAS 44 at 09:00. The canopy has not closed over the rows."""
    spacing = single(0.91)
    betn = single(1.0 / single(spacing * single(29.9)))
    shade = shadow(
        0.0,
        single(-85.8930283),
        single(47.9006805),
        betn,
        single(0.589357257),
        single(0.627000988),
        spacing,
    )
    assert shade == single(0.903003693)


def test_initial_soil_temperatures_and_first_rate():
    """UFGA7902 T1, DOY 74. SEASINIT and RATE use the same date but different weather."""
    soil = SoilProp()
    soil.nlayr = 9
    soil.msalb = 0.18
    soil.bd[1:10] = [1.36, 1.40, 1.46, 1.46, 1.47, 1.43, 1.48, 1.57, 1.79]
    soil.ds[1:10] = [5, 15, 30, 45, 60, 90, 120, 150, 180]
    soil.dlayr[1:10] = [5, 10, 15, 15, 15, 30, 30, 30, 30]
    soil.ll[1:10] = [0.023] * 5 + [0.021, 0.02, 0.027, 0.07]
    soil.dul[1:10] = [0.086] * 5 + [0.076, 0.076, 0.13, 0.258]
    st = Stemp(soil, "Y")
    st.seasinit(74, 16.8, soil.dul, 16.2616158, 25.6, 29.63, 20.9, 13.0)
    assert st.atot == single(81.3079987)
    assert st.st[1:10] == list(
        map(single, (16.257, 16.245, 16.239, 16.251, 16.281, 16.358, 16.510, 16.707, 16.938))
    )
    soil.msalb = single(0.0990000069)
    st.rate(74, 23.1, soil.dul, 16.2682629, 24.4, 20.9, 13.0)
    assert st.atot == single(81.3146973)
    assert st.srftemp == single(16.2629395)
    assert st.st[1:10] == list(
        map(single, (16.258, 16.247, 16.241, 16.252, 16.282, 16.359, 16.511, 16.708, 16.939))
    )


def test_water_uptake_at_the_onset_of_reproductive_competition():
    """UFGA7902 T3, DAS 62. The incoming water is that of RATE, before INTEGR."""
    uptake = RootWu()
    layers, total = uptake.rate(
        [0, 5.01168585, 10.0138798, 15.0002527, 15, 15, 30, 30, 30, 30],
        [0, 0.0229558684, 0.0229694843, 0.0229995511, 0.023, 0.023] + [0.021, 0.02, 0.027, 0.07],
        9,
        0.02,
        [
            0,
            0.435610682,
            1.63524234,
            0.804315805,
            0.443320602,
            0.410853922,
            0.362216920,
            0.0284339432,
            0,
            0,
        ],
        0.04,
        [0] + [0.23] * 8 + [0.36],
        [
            0,
            0.0156599991,
            0.0367019996,
            0.0447920002,
            0.0511900000,
            0.0522129983,
            0.0510630012,
            0.0754470006,
            0.132165000,
            0.260529011,
        ],
    )
    assert layers[1:10] == list(
        map(
            single,
            (
                0.0,
                0.0159241967,
                0.0265703406,
                0.0281008575,
                0.0289899055,
                0.0562845990,
                0.0341207311,
                0.0,
                0.0,
            ),
        )
    )
    assert total == single(0.189990640)
