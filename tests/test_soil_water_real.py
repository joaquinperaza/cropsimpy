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
