"""Lignin fractions from Plant/CERES-SharedFiles/SLigCeres.for (SenLig_Ceres)."""

from cropsimpy.core.fortran import single

# Default lignin fractions of the plant parts (SenLig_Ceres).
_LIGNIN_DEFAULTS = {
    "PLIGLF": 0.070,
    "PLIGST": 0.070,
    "PLIGRT": 0.070,
    "PLIGSH": 0.280,
    "PLIGSD": 0.020,
}


def senlig_ceres(s, coefficients: dict[str, list[float]]) -> set[str]:
    """Set the lignin fractions and report which plant parts used a default."""
    defaulted = set()
    for code, default in _LIGNIN_DEFAULTS.items():
        values = coefficients.get(code)
        if values and values[0] > 0.0:
            value = values[0]
        else:
            defaulted.add(code)
            value = default
        setattr(s, code.lower(), single(value))
    return defaulted
