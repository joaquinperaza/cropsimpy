"""CERES-Sweetcorn (SWCER), the sweet corn of ``MZ_CERES``.

DSSAT-CSM runs sweet corn with the driver of CERES-Maize: the phenology, the roots, the uptake
of nitrogen, the pests, the daily outputs and the harvest are those of `cropsimpy.crops.mzcer`.
Only the growth is another routine, ``SW_GROSUB`` (`cropsimpy.crops.swcer.grosub`), with the
fresh weight and the marketable ears of ``FreshWt.OUT`` (`cropsimpy.crops.swcer.freshwt`).

The input module has no phosphorus and no potassium for this model: DSSAT-CSM stops when the
experiment asks for them.

Fortran source: ``Plant/CERES-SweetCorn/SW_GROSUB.for`` and ``SW_FreshWt.for``, called by
``Plant/CERES-Maize/MZ_CERES.for``.
"""

from cropsimpy.core.fortran import as_written, nint
from cropsimpy.core.fortran import single as f
from cropsimpy.crops.ceres.inputs import Inputs
from cropsimpy.crops.mzcer.state import State


def population_as_read(ppop: float, pltpop: float) -> float:
    """Return the plants per m2 that ``SW_GROSUB`` reads from the file of the input module.

    ``OPTEMPY2K`` writes the population at emergence, ``pltpop``, in six columns: with one
    decimal (``F6.1``), or without decimals (``I6``) for more than 9999 seeds per m2, ``ppop``.
    ``MZ_GROSUB`` reads the six columns and ``SW_GROSUB`` the last five, with ``F5.2``: a
    population of 1000 plants/m2 or more loses its first digit (1234.5 is read as 234.5 and
    1000 as zero), and one without a decimal point has two implied decimals (12000 is read as
    120.00, and 100000 as zero).
    """
    if ppop > 9999.0:
        return f(int(f"{nint(pltpop):6d}"[-5:]) / 100.0)
    field = f"{as_written(pltpop, 1):6.1f}"
    if len(field) > 6:
        raise ValueError(
            f"a population of {pltpop:g} plants/m2 does not fit in the columns that the input "
            "module writes it in: DSSAT-CSM stops when SW_GROSUB reads them"
        )
    return f(float(field[1:]))


def init_sweetcorn(s: State, inputs: Inputs) -> None:
    """Read what ``SW_GROSUB`` reads in its own way, once the inputs of maize are read."""
    pltpop = inputs.ppoe if inputs.ppoe > 0.0 else inputs.ppop
    s.pltpop = population_as_read(inputs.ppop, pltpop)
    # The switch of the section *FRESH WEIGHT of the species file
    s.iswfwt = inputs.species.selectors.get("ISWFWT", ["N"])[0]
