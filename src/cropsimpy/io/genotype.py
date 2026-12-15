"""Readers for DSSAT genotype files: ``.CUL``, ``.ECO`` and ``.SPE``.

The cultivar and ecotype files are tables with one line per entry. The species file of
the CROPSIM family of models (CSCER, CSCRP) is a series of small tables,
each with its own header line. That of the CERES models (MZCER) is a series of sections
(``*PHOTOSYNTHESIS PARAMETERS``), each with one coefficient per line: its name and its value
or values. In CROPGRO soybean, fixed-width rows within each section supply the coefficients.

The files may have an ``!*EVAPOTRANSPIRATION`` section:
three lines of two numbers each, which ``PLANT`` reads for the soil-plant-atmosphere module.

Fortran sources: ``Utilities/CSREADS.for`` (``CUREADR``, ``ECREADR``, ``SPREADR``,
``SPREADRA``), ``InputModule/IPVAR.for``, for the files of CERES-Maize the ``RUNINIT``
sections of ``Plant/CERES-Maize/MZ_PHENOL.for`` and ``MZ_GROSUB.for``, for soybean
``Plant/CROPGRO/Ipphenol.for``, ``IPPLNT.for``, and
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
            text = _without_comment(line[_CUL_ECO.stop :])
            if codes[:2] == ["CSDL", "PPSEN"]:
                # IPVAR format 800: two adjacent F6.0 values need not have a blank between.
                values = [float(text[i : i + 6]) for i in range(0, 6 * len(codes), 6)]
            else:
                values = _numbers(text.split())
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
    In CROPGRO soybean, IPPHENOL uses the DFAULT ecotype if the requested code is absent.
    """
    codes: list[str] = []
    coefficients: dict[str, float] = {}
    found = False
    named = False
    lines = _lines(path)
    if any(line.upper().startswith("*SOYBEAN ECOTYPE") for line in lines):
        return _read_eco_soybean(lines, ecotype_id)
    for line in lines:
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


def _read_eco_soybean(lines: list[str], ecotype_id: str) -> Ecotype:
    """Read MG and TM in three columns each, then six columns per coefficient."""
    header = next((line for line in lines if line.startswith("@ECO#")), None)
    if header is None:
        raise ValueError("missing @ECO# header in the soybean ecotype file")
    codes = _without_comment(header).split()[2:]
    records = {}
    for line in lines:
        if _is_data(line) and line[0] != " ":
            records.setdefault(line[:6], line)
    if ecotype_id not in records and "DFAULT" not in records:
        raise KeyError(f"soybean ecotype {ecotype_id!r} and DFAULT are both missing")
    if ecotype_id not in records:
        ecotype_id = "DFAULT"
    row = _without_comment(records[ecotype_id])
    fields = [row[24:27], row[27:30], *(row[i : i + 6] for i in range(30, len(row), 6))]
    coefficients = {
        code: float(value) for code, value in zip(codes, fields) if value.strip() not in ("", ".")
    }
    return Ecotype(id=ecotype_id, coefficients=coefficients)


def read_spe(path: str | PathLike[str]) -> Species:
    """Read a species file, including the phenology tables of CROPGRO soybean.

    A file with header lines (``@``) has the CSCER/CSCRP layout. When a code heads more than
    one table, the first table is the one that counts, as in ``SPREADR``.

    A soybean file has positional tables for developmental phases and temperature curves.
    The remaining files have the layout of the CERES models: one coefficient per line, its name
    first. DSSAT-CSM reads those files by position (the first line of ``*ROOT PARAMETERS`` is
    the minimum pore space, whatever its name says); cropsimpy reads them by name, so the names
    must be those of the files distributed with DSSAT. The lines without a name (the tables of
    the phosphorus section) are not kept.
    """
    lines = _lines(path)
    if any(line.upper().startswith("*SOYBEAN SPECIES") for line in lines):
        species = _read_spe_soybean(lines)
    elif not any(line.startswith("@") for line in lines):
        species = _read_spe_ceres(lines)
    else:
        species = _read_spe_cropsim(lines)
    for code, value in _read_spe_evap(lines).items():
        species.coefficients.setdefault(code, [value])
    return species


def _read_spe_soybean(lines: list[str]) -> Species:
    """Read soybean leaf growth and development as IPPHENOL reads them by position."""
    species = Species(name="SBGRO048")
    coefficients = species.coefficients

    def section(prefix: str, count: int) -> list[str]:
        rows = []
        start = next((i for i, line in enumerate(lines) if line.upper().startswith(prefix)), None)
        if start is not None:
            for line in lines[start + 1 :]:
                if line.startswith(("!*", "*", "$")):
                    break
                if _is_data(line):
                    rows.append(line)
                    if len(rows) == count:
                        return rows
        raise ValueError(f"missing or incomplete soybean species section {prefix}")

    leaf = section("!*LEAF", 1)[0]
    for index, key in enumerate(("FINREF", "SLAREF", "SIZREF", "VSSINK", "EVMODC")):
        coefficients[key] = [float(leaf[index * 6 : index * 6 + 6])]

    rows = section("!*PHEN", 16)
    for index, key in enumerate(("TB", "TO1", "TO2", "TM")):
        coefficients[key] = [float(line[index * 6 : index * 6 + 6]) for line in rows[:3]]

    # IPPHENOL format 270 uses the phase number in the file as the array subscript.
    stages = {int(line[:3]): line for line in rows[3:]}
    if set(stages) != set(range(1, 14)):
        raise ValueError("soybean phenology must have one record for each phase from 1 to 13")
    for phase in range(1, 14):
        line = stages[phase]
        for key, value in (("NPRIOR", line[3:6]), ("TSELC", line[17:19])):
            coefficients.setdefault(key, []).append(int(value))
        for key, value in (("DLTYP", line[8:11]), ("CTMP", line[13:16])):
            species.selectors.setdefault(key, []).append(value.strip())
        for key, start in (("WSENP", 20), ("NSENP", 26), ("PSENP", 32)):
            coefficients.setdefault(key, []).append(float(line[start : start + 5]))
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
    return Species(name=name, coefficients=coefficients)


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
