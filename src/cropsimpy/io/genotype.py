"""Readers for DSSAT genotype files: ``.CUL``, ``.ECO`` and ``.SPE``.

The cultivar and ecotype files are tables with one line per entry. The species file has one of
two layouts. That of the CROPSIM family of models (CSCER, CSCRP) is a series of small tables,
each with its own header line. That of the CERES models (MZCER) is a series of sections
(``*PHOTOSYNTHESIS PARAMETERS``), each with one coefficient per line: its name and its value
or values.

Both layouts may end with a section that the crop models do not read, ``!*EVAPOTRANSPIRATION``:
three lines of two numbers each, which ``PLANT`` reads for the soil-plant-atmosphere module.

Fortran sources: ``Utilities/CSREADS.for`` (``CUREADR``, ``ECREADR``, ``SPREADR``,
``SPREADRA``), ``InputModule/IPVAR.for``, for the files of CERES-Maize the ``RUNINIT``
sections of ``Plant/CERES-Maize/MZ_PHENOL.for`` and ``MZ_GROSUB.for``, and
``Plant/plant.for`` (``READ_ASCE_KT``) for the evapotranspiration section.
"""

from os import PathLike
from pathlib import Path

from cropsimpy.crops.genotype import Cultivar, Ecotype, Species

MISSING = -99.0

# Columns of the text part of a cultivar line: VAR#, VAR-NAME, EXP#, ECO#.
_CUL_ID = slice(0, 6)
_CUL_NAME = slice(7, 23)
_CUL_EXPNO = slice(23, 29)
_CUL_ECO = slice(29, 36)
_CUL_TEXT_COLUMNS = 4

# An ecotype file with the name of the ecotype in its second column (MZCER) is read by
# columns: the name ends at column 23 and each coefficient takes six columns from column 25.
_ECO_NAME = "ECONAME"
_ECO_VALUES_START = 24
_ECO_VALUE_WIDTH = 6

# The evapotranspiration section of a species file: the first six characters of its heading,
# as READ_ASCE_KT looks for it, and the codes of the two values of each of its three lines.
# The first line (KEP and EORATIO) is read by DSSAT-CSM and not used: it is not kept.
_EVAP_SECTION = "!*EVAP"
_EVAP_CODES = ((None, None), ("SSKC", "SKCBMAX"), ("TSKC", "TKCBMAX"))


def _lines(path: str | PathLike[str]) -> list[str]:
    return Path(path).read_text(encoding="latin-1").splitlines()


def _is_data(line: str) -> bool:
    return bool(line.strip()) and line[0] not in "!$*@"


def _without_comment(line: str) -> str:
    return line.split("!", 1)[0]


def _numbers(tokens: list[str]) -> list[float]:
    """Convert tokens to numbers, stopping at the first one that is not a number."""
    values = []
    for token in tokens:
        try:
            values.append(float(token))
        except ValueError:
            break
    return values


def read_cul(path: str | PathLike[str], cultivar_id: str) -> Cultivar:
    """Read one cultivar from a ``.CUL`` file. Raises ``KeyError`` if it is not there."""
    codes: list[str] = []
    for line in _lines(path):
        if line.startswith("@"):
            codes = _without_comment(line).split()[_CUL_TEXT_COLUMNS:]
        elif _is_data(line) and line[_CUL_ID].strip() == cultivar_id:
            values = _numbers(_without_comment(line[_CUL_ECO.stop :]).split())
            return Cultivar(
                id=cultivar_id,
                name=line[_CUL_NAME].strip(),
                expno=line[_CUL_EXPNO].strip() or None,
                eco=line[_CUL_ECO].strip() or None,
                coefficients=dict(zip(codes, values)),
            )
    raise KeyError(f"cultivar {cultivar_id!r} not found in {path}")


def read_eco(path: str | PathLike[str], ecotype_id: str) -> Ecotype:
    """Read one ecotype from a ``.ECO`` file. Raises ``KeyError`` if it is not there.

    A file whose second column is the name of the ecotype (``ECONAME``, as in ``MZCER048.ECO``)
    is read by columns, as its Fortran reader does, because the name may hold blanks.
    """
    codes: list[str] = []
    coefficients: dict[str, float] = {}
    found = False
    named = False
    for line in _lines(path):
        if line.startswith("@"):
            codes = _without_comment(line).split()[1:]
            named = bool(codes) and codes[0].startswith(_ECO_NAME)
            if named:
                codes = codes[1:]
        elif _is_data(line):
            if named:
                identifier = line[:6].strip()
                text = _without_comment(line)[_ECO_VALUES_START:]
                tokens = [
                    text[start : start + _ECO_VALUE_WIDTH].strip()
                    for start in range(0, len(text), _ECO_VALUE_WIDTH)
                ]
            else:
                identifier, *tokens = _without_comment(line).split()
            if identifier == ecotype_id:
                found = True
                for code, value in zip(codes, _numbers(tokens)):
                    coefficients.setdefault(code, value)
    if not found:
        raise KeyError(f"ecotype {ecotype_id!r} not found in {path}")
    return Ecotype(id=ecotype_id, coefficients=coefficients)


def read_spe(path: str | PathLike[str]) -> Species:
    """Read a species file, in the CSCER/CSCRP layout or in that of the CERES models.

    A file with header lines (``@``) has the CSCER/CSCRP layout. When a code heads more than
    one table, the first table is the one that counts, as in ``SPREADR``.

    A file without them has the layout of the CERES models: one coefficient per line, its name
    first. DSSAT-CSM reads those files by position (the first line of ``*ROOT PARAMETERS`` is
    the minimum pore space, whatever its name says); cropsimpy reads them by name, so the names
    must be those of the files distributed with DSSAT. The rows of the phosphorus section,
    which have no names, are read by position, as the plant phosphorus model reads them, and
    kept under the codes ``PCSHUTOPT`` to ``N2PMIN``, ``SRATPHOTO``, ``SRATPART``,
    ``FRACPMOBIL``, ``FRACPUPTAKE`` and ``ROOTRAD`` (see `cropsimpy.crops.plantp`).
    """
    lines = _lines(path)
    if not any(line.startswith("@") for line in lines):
        species = _read_spe_ceres(lines)
    else:
        species = _read_spe_cropsim(lines)
    for code, value in _read_spe_evap(lines).items():
        species.coefficients.setdefault(code, [value])
    return species


def _read_spe_cropsim(lines: list[str]) -> Species:
    """Read the lines of a species file in the layout of the CROPSIM family of models."""
    name = ""
    coefficients: dict[str, list[float]] = {}
    current: dict[str, list[float]] = {}
    for line in lines:
        if line.startswith("*"):
            name = line[1:].split(":", 1)[-1].strip()
        elif line.startswith("@"):
            current = {code: [] for code in _without_comment(line[1:]).split()}
            for code, values in current.items():
                coefficients.setdefault(code, values)
        elif _is_data(line):
            tokens = _without_comment(line).split()
            numbers = _numbers(tokens)
            if len(numbers) < len(tokens) or len(numbers) > len(current):
                current = {}  # Not a row of the table above: free text, or another layout.
                continue
            for values, value in zip(current.values(), numbers):
                values.append(value)
    return Species(name=name, coefficients=coefficients)


def _read_spe_ceres(lines: list[str]) -> Species:
    """Read the lines of a species file in the layout of the CERES models."""
    name = ""
    coefficients: dict[str, list[float]] = {}
    first = True
    for line in lines:
        if line.startswith("*"):
            if first:
                name = line[1:].split(":", 1)[-1].strip()
                first = False
        elif _is_data(line):
            tokens = _without_comment(line).split()
            if not tokens or _numbers(tokens[:1]):
                continue  # A line without a name: a table of the phosphorus section.
            coefficients.setdefault(tokens[0], _numbers(tokens[1:]))
    coefficients.update(_read_spe_phosphorus(lines))
    return Species(name=name, coefficients=coefficients)


# The rows of the phosphorus section, in the order that P_IPPLNT reads them: the optimum and
# the minimum P concentrations of shoot, leaf, stem, root, shell and seed at three stages and
# the maximum and minimum N:P ratios (each 4F8.0 of which three values are read), then the
# stress thresholds (2F8.0), the mobile fraction and the uptake fraction (F8.0).
_PHOSPHORUS_ROWS = (
    "PCSHUTOPT", "PCLEAFOPT", "PCSTEMOPT", "PCROOTOPT", "PCSHELOPT", "PCSEEDOPT",
    "PCSHUTMIN", "PCLEAFMIN", "PCSTEMMIN", "PCROOTMIN", "PCSHELMIN", "PCSEEDMIN",
    "N2PMAX", "N2PMIN",
)  # fmt: skip


def _f8(text: str) -> float:
    """Read a field as ``F8.0`` does: blanks are ignored, a blank field is zero."""
    text = text.replace(" ", "")
    return float(text) if text else 0.0


def _read_spe_phosphorus(lines: list[str]) -> dict[str, list[float]]:
    """Read the phosphorus section of a species file of the CERES models (``P_IPPLNT``).

    The section starts at the line that begins with ``*PHOSP``; its rows have no names, and
    are read by position, as ``IGNORE`` returns them (lines that are not blank and do not
    begin with ``!`` or ``@``, until the next section). The radius of the soil around the
    roots from which P is taken is the first eight characters of the first row of the section
    that names ``ROOTRAD`` (``RootSoilVol``). Returns the values by code: nothing if the file
    has no such section, and only the rows found before the section ends.
    """
    start = next((i for i, line in enumerate(lines) if line.startswith("*PHOSP")), None)
    if start is None:
        return {}
    rows = []
    for line in lines[start + 1 :]:
        if line[:1] in ("*", "$", "\x1a"):
            break
        if line[:1] in ("!", "@") or not line.strip():
            continue
        rows.append(line)
    values: dict[str, list[float]] = {}
    try:
        for code, row in zip(_PHOSPHORUS_ROWS, rows, strict=False):
            values[code] = [_f8(row[i : i + 8]) for i in (0, 8, 16)]
        layout = (("SRATPHOTO", "SRATPART"), ("FRACPMOBIL",), ("FRACPUPTAKE",))
        for codes, row in zip(layout, rows[len(_PHOSPHORUS_ROWS) :], strict=False):
            for i, code in enumerate(codes):
                values[code] = [_f8(row[8 * i : 8 * i + 8])]
    except ValueError:
        return values
    for row in rows:
        if "ROOTRAD" in row[:120]:
            try:
                values["ROOTRAD"] = [_f8(row[:8])]
            except ValueError:
                pass  # The search ends at a row that cannot be read
            break
    return values


def _read_spe_evap(lines: list[str]) -> dict[str, float]:
    """Read the evapotranspiration section of a species file (``READ_ASCE_KT``).

    The section starts at the first line that begins with ``!*EVAP``, in upper or lower case.
    Its three lines hold, in two fields of six characters: an extinction coefficient and the
    ratio of the evapotranspiration to that of the reference at full cover (``KEP`` and
    ``EORATIO``, which DSSAT-CSM reads and does not use), and the shape coefficient and the
    maximum of the basal crop coefficient of the ASCE method with the short (``SSKC``,
    ``SKCBMAX``) and with the tall reference crop (``TSKC``, ``TKCBMAX``). Returns the last
    four by code: nothing if the file has no such section, and only the lines found before
    the file or the section ends.
    """
    start = next(
        (i for i, line in enumerate(lines) if line[:6].upper() == _EVAP_SECTION), len(lines)
    )
    values: dict[str, float] = {}
    row = 0
    for line in lines[start + 1 :]:
        if row == len(_EVAP_CODES) or line[:1] in ("*", "$"):
            break
        if not line.strip() or line[0] in "!@":
            continue
        for code, text in zip(_EVAP_CODES[row], (line[0:6], line[6:12])):
            try:
                value = float(text) if text.strip() else 0.0  # A blank F6.0 field is 0.
            except ValueError:
                return values
            if code is not None:
                values[code] = value
        row += 1
    return values


def scalar(coefficients: dict[str, float] | dict[str, list[float]], code: str) -> float:
    """Return the value of ``code``, or -99 if it is absent, as DSSAT's readers do."""
    value = coefficients.get(code)
    if isinstance(value, list):
        value = value[0] if value else None
    return MISSING if value is None else value


def array(coefficients: dict[str, list[float]], code: str, size: int) -> list[float]:
    """Return ``size`` values of ``code``, padded with -99, as ``SPREADRA`` does."""
    values = list(coefficients.get(code, []))[:size]
    return values + [MISSING] * (size - len(values))
