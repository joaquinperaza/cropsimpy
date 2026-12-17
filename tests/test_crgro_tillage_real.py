"""Water fluxes after tillage before sowing, DSSAT-CSM 4.8.6.4."""

from conftest import DATA, arguments

from cropsimpy.core.fortran import single
from cropsimpy.core.phases import Phase
from cropsimpy.core.simulation import Land, SimulationResult


def test_tilled_layer_settles_with_rain_before_suleiman_ritchie_evaporation():
    """LQPI1602 T1. SOILDYN changes the layer depths used by SPAM the next day."""
    land = Land(
        **arguments(
            DATA / "soybean/LQPI1602/LQPI1602.SBX",
            1,
            ["soybean/Weather/PIR21601.WTH", "soybean/Weather/PIR21701.WTH"],
            "soybean/Soil/UP.SOL",
            "SBGRO048",
        )
    )
    result = SimulationResult()
    land.run(Phase.SEASINIT, result)
    for das in range(1, 7):
        land.next_day()
        land.run(Phase.RATE, result)
        land.run(Phase.INTEGR, result)
        soil = land.soilprop
        if das == 3:
            # TI010 mixes the first 45 cm. LMATCH redistributes the mass.
            assert soil.bd[1] == single(1.24449992)
            assert soil.bd[2] == single(1.27641022)
        elif das == 4:
            # The first 7.4 mm of rain settle both layers.
            assert soil.dlayr[1:3] == [single(5.18833923), single(10.2107019)]
            assert soil.ds[2] == single(15.3990412)
        elif das == 5:
            assert land.spam.es_lyr[2] == single(0.127923489)
        elif das == 6:
            assert land.spam.es == land.spam.et == single(1.44347835)
            assert land.spam.ces == single(8.51734829)
        land.run(Phase.OUTPUT, result)
