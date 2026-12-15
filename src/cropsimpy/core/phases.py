"""Simulation phases of the DSSAT-CSM ``DYNAMIC`` protocol.

Fortran source: ``Utilities/ModuleDefs.for`` ("Dynamic variable values").
"""

from enum import IntEnum


class Phase(IntEnum):
    """Phase of the simulation that a module is asked to carry out.

    The DSSAT-CSM driver calls every module once per phase and passes the phase in the
    ``DYNAMIC`` control variable. The values are those of the Fortran parameters, so the phases
    compare in the order in which they run.
    """

    RUNINIT = 1  # Once per run: read inputs and set up what does not change between seasons.
    SEASINIT = 2  # Start of each season: reset the state variables.
    RATE = 3  # Every day: compute rates of change from the current state.
    INTEGR = 4  # Every day: update the state variables with the day's rates.
    OUTPUT = 5  # Every day: report the current state.
    SEASEND = 6  # End of each season: write the season's summary.
    ENDRUN = 7  # Once per run: close files and clean up.
