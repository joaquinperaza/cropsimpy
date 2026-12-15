"""The fixed parameters of the CENTURY organic matter model (``SOMFX048.SDA``, ``SOMFR048.SDA``).

``SOMFIX_C`` reads from ``SOMFX048.SDA`` the parameters that DSSAT-CSM treats as constants:
the carbon to element ratios of the pools and of the material that flows between them, the
decomposition rates, the fractions of the decomposed carbon that is respired, and the
parameters of the residues. ``SOMFRAC_INIT`` reads from ``SOMFR048.SDA`` the fraction of the
soil organic carbon that is stable (``SOM3``) after a field history (the ``FLHST`` and ``FHDUR``
of the fields of the experiment).

The arrays keep the indices of the Fortran: the first index is the layer type (0 the surface, 1
the soil) and the second the element (1 nitrogen, 2 phosphorus, 3 sulphur), both from the
values given in the file.

Fortran source: ``Soil/CENTURY_OrganicMatter/SOMFIX_C.for`` (``SOMFIX_C``, ``CHECKFIX_C``) and
``SOMFRAC_INIT`` of ``Soil/CENTURY_OrganicMatter/SOMINIT_c.for``.
"""

import re
from dataclasses import dataclass, field
from functools import cache
from importlib import resources

SOMFX_FILE = "SOMFX048.SDA"
SOMFR_FILE = "SOMFR048.SDA"


def _grid(rows: int) -> list[list[float]]:
    """An array ``(0:rows-1, 3)`` of the Fortran: ``[row][element]``, element index 0 unused."""
    return [[0.0] * 4 for _ in range(rows)]


@dataclass
class SomFix:
    """The parameters of ``SOMFX048.SDA``, by their names in the file (lowercase).

    The arrays of the CE ratios that hold one value per layer in the model (``CES1``, ``CES2``,
    ``CES3``, ``CES23``) give here their initial value, of the surface (row 0) and of the soil
    (row 1).
    """

    cedam: list[float] = field(default_factory=lambda: [0.0] * 4)  # Max. C:E of residue
    cestr: list[float] = field(default_factory=lambda: [0.0] * 4)  # C:E of structural litter
    frdae: list[float] = field(default_factory=lambda: [0.0] * 4)  # Direct absorption, fraction
    ces1: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces1m: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces1t: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces1x: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces2: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces21i: list[list[float]] = field(default_factory=lambda: _grid(1))
    ces21m: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces21s: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces21t: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces21x: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces2li: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces2lm: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces2ls: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces2lx: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces3: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces3m: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces3t: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces3x: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces23: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces23lm: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces23lx: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces23m: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces23t: list[list[float]] = field(default_factory=lambda: _grid(2))
    ces23x: list[list[float]] = field(default_factory=lambda: _grid(2))
    co2met: list[float] = field(default_factory=lambda: [0.0] * 2)  # Respired, metabolic
    co2s1_0: float = 0.0  # CO2S1(0): read, not used
    co2s1i: float = 0.0  # Intercept of the respired fraction of SOM1
    co2s1s: float = 0.0  # Its slope against the sand content
    co2s2: float = 0.0  # Respired fraction of SOM2
    co2s3: float = 0.0  # Respired fraction of SOM3
    co2str: list[list[float]] = field(default_factory=lambda: [[0.0] * 3 for _ in range(2)])
    culmetq: float = 0.0  # Effect of cultivation on the decomposition of metabolic litter
    culs1q: float = 0.0
    culs2q: float = 0.0
    culs3q: float = 0.0
    culstrq: float = 0.0
    decmet: list[float] = field(default_factory=lambda: [0.0] * 2)  # Decomposition rates, 1/d
    decs1: list[float] = field(default_factory=lambda: [0.0] * 2)
    decs2: list[float] = field(default_factory=lambda: [0.0] * 2)
    decs3: list[float] = field(default_factory=lambda: [0.0] * 2)
    decstr: list[float] = field(default_factory=lambda: [0.0] * 2)
    frmeti: float = 0.0  # Intercept of the metabolic fraction of residue
    frmets: float = 0.0  # Its slope against the lignin to N ratio
    ligstr: list[float] = field(default_factory=lambda: [0.0] * 2)  # Effect of lignin
    resdax: float = 0.0  # Residue for the maximum direct absorption of N, kg C/ha
    s1s3i: float = 0.0  # Intercept of the flow from SOM1 to SOM3
    s1s3s: float = 0.0  # Its slope against the clay content
    s2s3i: float = 0.0
    s2s3s: float = 0.0
    txs1i: float = 0.0  # Intercept of the effect of texture on SOM1
    txs1s: float = 0.0  # Its slope against the sand content


# The names of the file that SOMFIX_C reads, in its order, and where each one goes: the
# attribute of SomFix and its indices (row, element), or (element,) for the vectors.
_NAME = re.compile(r"'([A-Z0-9]+)(?:\((\d)(?:,(\d))?\))?'\s+(\S+)")


@cache
def somfix() -> SomFix:
    """Return the parameters of ``SOMFX048.SDA`` distributed with DSSAT-CSM (``SOMFIX_C``).

    ``SOMFIX_C`` reads the values one by one, in a fixed order, with list-directed reads, and
    stops the program if a name is not the one it expects. The file of DSSAT-CSM is read here
    by the names of its values, which gives the same values.
    """
    fix = SomFix()
    text = (resources.files("cropsimpy") / "data" / SOMFX_FILE).read_text(encoding="latin-1")
    for line in text.splitlines():
        match = _NAME.match(line.strip())
        if match is None:
            continue
        name, first, second, number = match.groups()
        value = float(number)
        attribute = name.lower()
        if attribute == "co2s1":
            fix.co2s1_0 = value  # CO2S1(0), which the model no longer uses
            continue
        current = getattr(fix, attribute)
        if first is None:
            setattr(fix, attribute, value)
        elif second is None:
            current[int(first)] = value
        elif attribute == "co2str":
            current[int(first)][int(second)] = value
        else:
            current[int(first)][int(second)] = value
    # CES21T, CES3M, CES3T, CES3X and CES23T are given for the soil only, as row 1.
    return fix


@dataclass
class FieldHistory:
    """A field history of ``SOMFR048.SDA``: the stable fraction of the organic carbon."""

    code: str  # FH101...
    description: str  # PrevMgmtDesc: 50 characters after the code
    # By texture class (12 of them): the twelve columns S3_T0 ... S3_DSS of the table, as
    # (0-20 cm, 20-40 cm) pairs for 0, 5, 10, 20 and 60 years and the steady state
    textures: list[str]
    values: list[list[tuple[float, float]]]


@cache
def field_histories() -> dict[str, FieldHistory]:
    """Return the field histories of ``SOMFR048.SDA``, by their five-character code."""
    text = (resources.files("cropsimpy") / "data" / SOMFR_FILE).read_text(encoding="latin-1")
    histories: dict[str, FieldHistory] = {}
    lines = text.splitlines()
    for number, line in enumerate(lines):
        if not line.startswith("@FH"):
            continue
        code = line[1:6]
        # READ(LUN,'(7X,A50)') PrevMgmtDesc
        description = line[7:57].ljust(50)
        textures = []
        values = []
        # IGNORE skips comment, header and blank lines: the 12 lines of the table
        rest = lines[number + 1 :]
        for data in rest:
            if not data.strip() or data[0] in "!@":
                continue
            if data[0] in "*$":
                break
            # READ (CHAR, '(5X,A12,1X,12F7.0)') TEX(I), (S3V(I,J,1), S3V(I,J,2), J=1,6)
            textures.append(data[5:17])
            numbers = [float(data[18 + 7 * k : 25 + 7 * k]) for k in range(12)]
            values.append([(numbers[2 * j], numbers[2 * j + 1]) for j in range(6)])
            if len(textures) == 12:
                break
        histories[code] = FieldHistory(code, description, textures, values)
    return histories
