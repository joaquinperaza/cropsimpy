"""Temperature inputs of PHENOL, compared as binary32 to DSSAT-CSM 4.8.6.4."""

import pytest

from cropsimpy.core.fortran import single
from cropsimpy.weather._real import daylen_real, hourly_real


@pytest.mark.parametrize(
    "doy, latitude, maximum, minimum, length, mean, daylight, early, morning",
    [
        # IUAM9701, IUAM8801, UCEA7701 and LUGO9501. The selected days
        # distinguish rounding sinf, asinf, expf and tanf at the source.
        (139, 42.0, 28.3, 6.7, 14.5016174, 17.8440418, 21.0806541, 10.1453857, 14.7557764),
        (141, 42.0, 30.0, 13.9, 14.5631256, 22.2226658, 24.6434364, 16.4592094, 19.9633236),
        (146, 43.39, 23.9, 10.0, 14.8449974, 17.2490597, 19.3701496, 12.1744452, 15.4621277),
        (154, 43.0, 19.8, 9.4, 14.9935064, 14.8486252, 16.4470215, 11.0131302, 13.5738602),
        # USOT0801, a winter canola treatment.
        (317, 40.779, 15.5, 7.8, 9.74884319, 11.2539101, 12.8015480, 9.36683464, 7.81595564),
    ],
)
def test_real_hourly_temperatures(
    doy, latitude, maximum, minimum, length, mean, daylight, early, morning
):
    dayl, _, sndn, snup = daylen_real(doy, latitude)
    temperatures, tavg, tday = hourly_real(dayl, sndn, snup, maximum, minimum)
    assert dayl == single(length)
    assert tavg == single(mean)
    assert tday == single(daylight)
    assert temperatures[1] == single(early)
    assert temperatures[8] == single(morning)


@pytest.mark.parametrize(
    "doy, latitude, srad, day_length, azimuth, elevation, par, diffuse",
    [
        # IUAM9001 T1 DAS 14, GAGR0201 T1 DAS 37, LQPI1602 T1 DAS 39
        # and USOT0801 T1 DAS 12, 09:00 h. The growth chamber overrides DAYL.
        (141, 42.0, 6.8, None, -74.1019821, 46.3295288, 330.511414, 1.0),
        (310, 33.262, 18.7, 16.0, -70.5597992, 53.3909607, 856.900513, 0.926457524),
        (326, -22.725, 23.9, None, -84.0806274, 48.2798119, 1167.11670, 0.517909586),
        (328, 40.779, 3.2, None, -43.2397728, 15.4468298, 169.481781, 1.0),
    ],
)
def test_real_hourly_light(doy, latitude, srad, day_length, azimuth, elevation, par, diffuse):
    from cropsimpy.weather._real import decl_real, radiation_real

    dayl, dec, sndn, snup = daylen_real(doy, latitude)
    if day_length is not None:
        dayl = day_length
        dec = decl_real(dayl, latitude)
        sndn, snup = 12.0 + dayl / 2, 12.0 - dayl / 2
    az, beta, parhr, frdifp, *_ = radiation_real(dayl, dec, latitude, srad, -99.0, sndn, snup)
    assert (az[9], beta[9], parhr[9], frdifp[9]) == tuple(
        map(single, (azimuth, elevation, par, diffuse))
    )


@pytest.mark.parametrize(
    "doy, latitude, hours",
    [
        (125, 10.02, 13.2289581),
        (147, 37.18, 15.4174623),
        (149, 29.63, 14.7483759),
        (164, 48.0, 17.3498764),
        (198, 42.02, 16.0382652),
        (262, 42.02, 13.2192135),
    ],
)
def test_civil_twilight_matches_solar_for(doy, latitude, hours):
    """WEATHR immediately after TWILIGHT, DSSAT-CSM 4.8.6.4."""
    from cropsimpy.weather._real import twilight_real

    assert twilight_real(doy, latitude) == single(hours)
