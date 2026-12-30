"""Fresh weight and marketable ears of sweet corn, the values of ``FreshWt.OUT`` (``SW_FreshWt``).

``SW_GROSUB`` calls the routine for a species file whose section ``*FRESH WEIGHT`` has the
switch on, as the one distributed with DSSAT-CSM has. It takes the dry matter concentration of
the ears from the thermal time and gives their fresh weight, the yield that can be sold and the
number of marketable ears. The growth of the crop does not depend on any of these values.

The columns are not those that CROPGRO writes to the file of the same name
(`cropsimpy.crops.crgro.freshwt`):

| Code | Fortran | Value |
|---|---|---|
| ``PDMCD`` | ``EARDMC`` | Dry matter concentration of the ears (fraction) |
| ``AFPWD`` | ``EARFWT`` | Fresh weight of an ear (g) |
| ``ADPWD`` | ``EARWT`` | Dry weight of an ear (g) |
| ``TOFPW`` | ``FWYIELD`` | Fresh weight of all the ears (kg/ha) |
| ``MFWAD`` | ``MKTFWYLD`` | Fresh weight of the marketable ears (kg/ha) |
| ``NFWAD`` | ``EARMKT`` | Marketable ears (number/ha) |

Fortran source: ``Plant/CERES-SweetCorn/SW_FreshWt.for``.
"""

from cropsimpy.core.dates import timdif, yr_doy
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.crgro._power import exp_real as exp
from cropsimpy.crops.mzcer.state import State

# The variables of the routine that the days share, all zero when a season starts
_SAVED = ("eardmc", "earfwt", "earmkt", "fwyield", "mktfwyld")


def freshwt_seasinit(s: State) -> None:
    """Start the season without ears (the ``SEASINIT`` phase)."""
    for name in _SAVED:
        setattr(s, name, 0.0)


def freshwt_integr(s: State) -> None:
    """Compute the fresh weight of the ears of today (the ``INTEGR`` phase)."""
    if s.iswfwt == "N":
        return
    if s.istage == 3:
        if s.cumdtteg > f(0.001):
            s.eardmc = f(f(0.05) + f(f(0.0002) * s.cumdtteg))  # Fraction (0.05-0.1)
            s.earfwt = f(s.earwt / s.eardmc)  # g/ear
    elif s.istage == 4 or s.istage == 5:
        s.eardmc = f(f(0.1) + f(f(0.0002) * s.sumdtt))
        s.earfwt = f(s.earwt / s.eardmc)

    # Every day, whatever the stage: market fresh weight and ear quality
    s.fwyield = f(f(s.earfwt * s.ears) * 10.0)  # Total fresh yield, kg/ha
    s.mktfwyld = max(
        0.0, f(f(f(f(f(0.9872) * s.fwyield) - f(1453.8)) * s.slpf) * min(s.swfac, s.nstres))
    )  # Marketable fresh yield, kg/ha
    if s.mktfwyld > 0.0:
        # The largest fraction of ears of the fancy grade in the marketable yield
        xfwyldfcy = max(0.0, f(f(0.919) * f(1.0 - exp(f(f(-0.00012) * s.mktfwyld)))))
        fwyldfcy = f(xfwyldfcy * s.mktfwyld)
        earsfcy = f(f(4.053) * fwyldfcy)
    else:
        fwyldfcy = 0.0
        earsfcy = 0.0
    fwyld1_2 = f(s.mktfwyld - fwyldfcy)  # Fresh yield of the grades US1 and US2, kg/ha
    ears1_2 = f(f(7.0375) * fwyld1_2)  # Their number, ears/ha
    s.earmkt = f(earsfcy + ears1_2)  # Marketable ears/ha


def freshwt_output(s: State, frop: int = 1) -> dict[str, float] | None:
    """Return the line of ``FreshWt.OUT`` of today, or ``None`` (the ``OUTPUT`` phase).

    The stages 7 to 9, from planting to emergence, and 10, after maturity, are 3 or more too: the
    file has lines of zeros until the crop emerges, none in the stages 1 and 2, and then those of
    the days from the third stage to the end of the season. It has a line every ``frop`` days, on
    the day of the silking and on that of the maturity.
    """
    if s.iswfwt == "N" or s.istage < 3:
        return None
    if s.das % frop != 0 and s.yrdoy != s.stgdoy[3] and s.yrdoy != s.mdate:
        return None
    year, doy = yr_doy(s.yrdoy)
    return {
        "YEAR": year,
        "DOY": doy,
        "DAS": s.das,
        # As TIMDIF gives it: MZ_OPGROW sets to zero the days after a planting that precedes the
        # start of the simulation, and this routine does not.
        "DAP": timdif(s.yrplt, s.yrdoy),
        "PDMCD": s.eardmc,
        "AFPWD": s.earfwt,
        "ADPWD": s.earwt,
        "TOFPW": s.fwyield,
        "MFWAD": s.mktfwyld,
        "NFWAD": s.earmkt,
    }
