"""Readers for DSSAT genotype files: ``.CUL``, ``.ECO`` and ``.SPE``.

The cultivar and ecotype files are tables with one line per entry. The species file of
the CROPSIM family of models (CSCER, CSCRP) is a series of small tables,
each with its own header line. That of the CERES models (MZCER) is a series of sections
(``*PHOTOSYNTHESIS PARAMETERS``), each with one coefficient per line: its name and its value
or values. In CROPGRO, fixed-width rows within each section supply the coefficients.

The files may have an ``!*EVAPOTRANSPIRATION`` section:
three lines of two numbers each, which ``PLANT`` reads for the soil-plant-atmosphere module.

Fortran sources: ``Utilities/CSREADS.for`` (``CUREADR``, ``ECREADR``, ``SPREADR``,
``SPREADRA``), ``InputModule/IPVAR.for``, for the files of CERES-Maize the ``RUNINIT``
sections of ``Plant/CERES-Maize/MZ_PHENOL.for`` and ``MZ_GROSUB.for``, for CROPGRO
``Plant/CROPGRO/Ipphenol.for``, ``IPPLNT.for``, ``INCOMP.for``, ``CANOPY.for``, ``DEMAND.for``,
``GROW.for``, ``NFIX.for``, ``NUPTAK.for``, ``PHOTO.for``, ``PODDET.for``, ``PODS.for``, ``ROOTS.for``,
``SENES.for``, ``VEGGR.for``, and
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
# Only the CROPGRO reader keeps the first line (KEP and EORATIO) for IPPLNT.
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


def _fixed_real(field: str, decimals: int = 0) -> float:
    """Fortran Fw.d with blank padding and implied decimal places (IPVAR, RI_IPCROP)."""
    value = field.replace(" ", "").replace("D", "E").replace("d", "e") or "0"
    if "." not in value and decimals:
        mantissa, _, exponent = value.lower().partition("e")
        return float(f"{mantissa}e{int(exponent or 0) - decimals}")
    return float(value)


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
            elif codes[:3] in (["P1", "P2R", "P5"], ["P1", "P2", "P2O"]):
                # RICER and SGCER use IPVAR format 800. A blank (even between
                # coefficients) reads as zero and never shifts the following field.
                values = [_fixed_real(text[i : i + 6]) for i in range(0, 6 * len(codes), 6)]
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
    In CROPGRO, IPPHENOL uses the DFAULT ecotype if the requested code is absent.
    """
    codes: list[str] = []
    coefficients: dict[str, float] = {}
    found = False
    named = False
    lines = _lines(path)
    if any(line.upper().startswith(("*SOYBEAN ECOTYPE", "*CANOLA ECOTYPE")) for line in lines):
        ecotype = _read_eco_cropgro(lines, ecotype_id)
        if ecotype.id != ecotype_id:
            # A file may be read once for many runs. IPPLNT reports the fallback
            # at crop initialization, when the run and its date are known.
            ecotype._fallback = (ecotype_id, str(path))
        return ecotype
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
                if codes[-2:] == ["TILFC", "PLAM"]:
                    # SG_CERES.for, format 3100 (10(1X,F5.0)). The model
                    # validates each row up to and including the requested ecotype.
                    values = [_fixed_real(text[i + 1 : i + 6]) for i in range(0, 60, 6)]
                    if values[-1] <= 0:
                        raise ValueError(f"SGCER ecotype {identifier} requires positive PLAM")
                    if identifier == ecotype_id:
                        return Ecotype(
                            id=identifier, coefficients=dict(zip(codes, values, strict=True))
                        )
                    continue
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


def _read_eco_cropgro(lines: list[str], ecotype_id: str) -> Ecotype:
    """Read MG and TM in three columns each, then six columns per coefficient."""
    header = next((line for line in lines if line.startswith("@ECO#")), None)
    if header is None:
        raise ValueError("missing @ECO# header in the CROPGRO ecotype file")
    codes = _without_comment(header).split()[2:]
    records = {}
    for line in lines:
        if _is_data(line) and line[0] != " ":
            records.setdefault(line[:6], line)
    if ecotype_id not in records and "DFAULT" not in records:
        raise KeyError(f"CROPGRO ecotype {ecotype_id!r} and DFAULT are both missing")
    if ecotype_id not in records:
        ecotype_id = "DFAULT"
    row = _without_comment(records[ecotype_id])
    fields = [row[24:27], row[27:30], *(row[i : i + 6] for i in range(30, len(row), 6))]
    coefficients = {
        code: float(value) for code, value in zip(codes, fields) if value.strip() not in ("", ".")
    }
    return Ecotype(id=ecotype_id, coefficients=coefficients)


def read_spe(path: str | PathLike[str]) -> Species:
    """Read a species file, including the growth and phenology tables of CROPGRO.

    CERES-Rice uses fixed-width rows with the coefficient code in columns 10–13.
    Other files with header lines (``@``) use CSCER/CSCRP tables. When a code heads more than
    one table, the first table is the one that counts, as in ``SPREADR``.

    A CROPGRO file has positional tables for plant composition and growth responses.
    The remaining files have the layout of the CERES models: one coefficient per line, its name
    first. DSSAT-CSM reads those files by position (the first line of ``*ROOT PARAMETERS`` is
    the minimum pore space, whatever its name says); cropsimpy reads them by name, so the names
    must be those of the files distributed with DSSAT. The rows of the phosphorus section,
    which have no names, are read by position, as the plant phosphorus model reads them, and
    kept under the codes ``PCSHUTOPT`` to ``N2PMIN``, ``SRATPHOTO``, ``SRATPART``,
    ``FRACPMOBIL``, ``FRACPUPTAKE`` and ``ROOTRAD`` (see `cropsimpy.crops.plantp`).
    """
    lines = _lines(path)
    if any(line.upper().startswith("*SOYBEAN SPECIES") for line in lines):
        species = _read_spe_cropgro(lines, "SBGRO048")
    elif any(line.upper().startswith("*CANOLA SPECIES") for line in lines):
        species = _read_spe_cropgro(lines, "CNGRO048")
    elif any(
        line.upper().startswith("*RICE SPECIES") or line.startswith("RI OPT") for line in lines
    ):
        species = _read_spe_rice(lines)
    elif not any(line.startswith("@") for line in lines):
        species = _read_spe_ceres(lines)
    else:
        species = _read_spe_cropsim(lines)
    if not any(species.coefficients.values()):
        raise ValueError(f"unrecognized or empty species file: {path}")
    for code, value in _read_spe_evap(lines).items():
        species.coefficients.setdefault(code, [value])
    return species


def _read_spe_rice(lines: list[str]) -> Species:
    """Read the acronym and value fields of Plant/CERES-Rice/RI_Ipcrop.for."""
    # PHIN is recognized but ignored by RI_IPCROP. PHINT comes from the cultivar.
    codes = ("SHME", "SHFC", "CO2X", "CO2Y", "RWEP", "PORM", "RWMX", "RLWR")
    values: dict[str, list[float]] = {}
    for number, row in enumerate(lines, 1):
        code = row[9:13]
        if code not in codes:
            continue
        try:
            if code == "SHME":  # I5
                values[code] = [float(int(row[15:20].replace(" ", "") or "0"))]
            else:
                count = 10 if code in ("CO2X", "CO2Y") else 1
                decimals = 0 if code in ("SHFC", "CO2X") else 2
                values[code] = [
                    _fixed_real(row[i : i + 5], decimals) for i in range(15, 15 + count * 5, 5)
                ]
        except ValueError as exc:
            raise ValueError(f"invalid {code} on line {number} of rice species file") from exc
    missing = [key for key in codes if key not in values]
    if missing:
        raise ValueError(f"missing rice species coefficients: {', '.join(missing)}")
    return Species(name="RICER048", coefficients=values)


def _read_spe_cropgro(lines: list[str], species_name: str) -> Species:
    """Read the positional tables used by CROPGRO and ETphot."""
    species = Species(name=species_name)
    coefficients = species.coefficients
    selectors = species.selectors

    # FIND uses the first six characters. LEAF and SEED each occur twice.
    sections: dict[str, list[list[str]]] = {}
    rows: list[str] = []
    for line in lines:
        if line.startswith(("!*", "*", "$")):
            rows = []
            sections.setdefault(line[:6].upper(), []).append(rows)
        elif _is_data(line):
            rows.append(line)

    def section(prefix: str, count: int, occurrence: int = 1) -> list[str]:
        matches = sections.get(prefix, [])
        if len(matches) < occurrence or len(matches[occurrence - 1]) < count:
            raise ValueError(f"missing or incomplete CROPGRO species section {prefix}")
        return matches[occurrence - 1]

    def real(field: str, decimals: int = 0) -> float:
        # An Fw.d input with no decimal point has d implied fractional digits.
        # Fortran ignores embedded blanks, e.g. "0  20." in CNGRO048.SPE (XSLATM).
        value = float(field.replace(" ", "") or "0")
        return value if "." in field else value / 10**decimals

    def scalars(row: str, names: str, decimals: int = 0) -> None:
        for index, name in enumerate(names.split()):
            coefficients[name] = [real(row[index * 6 : index * 6 + 6], decimals)]

    def vector(row: str, name: str, count: int, decimals: int = 0) -> None:
        coefficients[name] = [real(row[i : i + 6], decimals) for i in range(0, 6 * count, 6)]

    def curve(row: str, name: str, decimals: int = 0) -> None:
        vector(row, "FN" + name, 4, decimals)
        selectors["TYP" + name] = [row[27:30].strip()]

    rows = section("!*PHOT", 11)
    scalars(rows[0], "PARMAX PHTMAX", 2)
    scalars(rows[0][12:], "KCAN")
    try:
        scalars(rows[0][18:], "KC_SLOPE")
    except ValueError:
        coefficients["KC_SLOPE"] = [0.1]  # IPPLNT accepts a missing or invalid slope.
    scalars(rows[1], "CCMP CCMAX CCEFF", 1)
    curve(rows[2], "PGN")
    curve(rows[3], "PGT")
    vector(rows[4], "XLMAXT", 6)
    vector(rows[5], "YLMAXT", 6)
    curve(rows[6], "PGL")
    scalars(rows[7], "QEREF SCVP KDIF LFANGB")
    scalars(rows[8], "SLWREF SLWSLO NSLOPE LNREF PGREF")
    vector(rows[9], "XPGSLW", 10)
    vector(rows[10], "YPGSLW", 10)

    rows = section("!*RESP", 3)
    coefficients["RES30C"] = [real(rows[0][:12])]
    coefficients["R30C2"] = [real(rows[0][12:18], 1)]
    scalars(rows[1], "RNO3C RNH4C RPRO RFIXN")
    scalars(rows[2], "RCH2O RLIP RLIG ROA RMIN PCH2O")

    rows = section("!*PLAN", 8)
    scalars(rows[0], "PROLFI PROLFG PROLFF PROSTI PROSTG PROSTF")
    scalars(rows[1], "PRORTI PRORTG PRORTF PROSHI PROSHG PROSHF")
    scalars(rows[2], "SDPROS SDPROG PRONOD PROMIN PROMAX THETA")
    scalars(rows[3], "PCARLF PCARST PCARRT PCARSH PCARSD PCARNO")
    scalars(rows[4], "PLIPLF PLIPST PLIPRT PLIPSH PLIPNO")
    scalars(rows[5], "PLIGLF PLIGST PLIGRT PLIGSH PLIGSD PLIGNO")
    scalars(rows[6], "POALF POAST POART POASH POASD POANO")
    scalars(rows[7], "PMINLF PMINST PMINRT PMINSH PMINSD PMINNO")

    scalars(section("!*SEED", 1)[0], "LIPTB LIPOPT SLOSUM CARMIN")
    rows = section("!*CARB", 3)
    scalars(rows[0], "CMOBMX CADSTF CADPR1 NMOBMX NVSMOB NRCVR")
    selectors["XPODF"] = [rows[1][4:6]]
    scalars(rows[1][6:], "NSTFAC")
    scalars(rows[2], "ALPHL ALPHS ALPHR ALPHSH")

    rows = section("!*NITR", 6)
    scalars(rows[0], "SNACTM NODRGM DWNODI TTFIX NDTHMX CNODCR")
    for row, name in zip(rows[1:], ("NGT", "FXT", "FXD", "FXW", "FXA")):
        curve(row, name)

    rows = section("!*VEGE", 5)
    vector(rows[0], "XLEAF", 8)
    vector(rows[1], "YLEAF", 8)
    vector(rows[2], "YSTEM", 8)
    scalars(rows[3], "WTFSD PORPT FRSTMF FRLFF ATOP FRCNOD")
    scalars(rows[4], "FRLFMX")

    rows = section("!*LEAF", 6)
    scalars(rows[0], "FINREF SLAREF SIZREF VSSINK")
    scalars(rows[0][24:], "EVMODC", 1)
    scalars(rows[1], "SLAMAX SLAMIN SLAPAR TURSLA NSLA")
    vector(rows[2], "XVGROW", 6)
    vector(rows[3], "YVREF", 6)
    vector(rows[4], "XSLATM", 5)
    vector(rows[5], "YSLATM", 5)

    rows = section("!*LEAF", 4, 2)
    scalars(rows[0], "SENRTE SENRT2 SENDAY FREEZ1 FREEZ2")
    scalars(rows[1], "ICMP TCMP")
    vector(rows[2], "XSTAGE", 4)
    vector(rows[2][24:], "XSENMX", 4)
    vector(rows[3], "SENPOR", 4)
    vector(rows[3][24:], "SENMAX", 4)

    rows = section("!*ROOT", 3)
    scalars(rows[0], "RTDEPI RFAC1 RTSEN RLDSM RTSDF RWUEP1 RWUMX")
    # IPROOT reads four alternating pairs, then checks a literal label at T45.
    coefficients["XRTFAC"] = [real(rows[1][i : i + 6]) for i in range(0, 48, 12)]
    coefficients["YRTFAC"] = [real(rows[1][i : i + 6]) for i in range(6, 48, 12)]
    scalars(rows[2], "RTNO3 RTNH4 PORMIN RTEXF")
    coefficients["RTWTMIN"] = [0.0]
    if len(rows) > 3 and rows[3][44:51] == "RTWTMIN":
        try:
            scalars(rows[3], "RTWTMIN")
        except ValueError:
            pass  # The optional record defaults to zero on read error.

    rows = section("!*SEED", 12, 2)
    scalars(rows[0], "SETMAX SRMAX RFLWAB XMPAGE")
    scalars(rows[1], "DSWBAR XFRMAX SHLAG")
    curve(rows[2], "PDT")
    curve(rows[3], "SDT", 2)
    vector(rows[4], "XXFTEM", 6)
    vector(rows[5], "YXFTEM", 6)
    vector(rows[6], "XSWFAC", 4)
    vector(rows[7], "YSWFAC", 4)
    vector(rows[8], "XSWBAR", 5)
    vector(rows[9], "YSWBAR", 5)
    vector(rows[10], "XTRFAC", 4)
    vector(rows[11], "YTRFAC", 4)

    row = section("!*POD ", 1)[0]
    selectors["DETACH"] = [row[5:6]]
    scalars(row[6:], "DWC PR1DET PR2DET XP1DET XP2DET")
    fresh = sections.get("*FRESH", [[]])[0]
    selectors["ISWFWT"] = ["Y" if fresh and "Y" in fresh[0][:10] else "N"]

    rows = section("!*PHEN", 16)
    for index, key in enumerate(("TB", "TO1", "TO2", "TM")):
        coefficients[key] = [real(line[index * 6 : index * 6 + 6]) for line in rows[:3]]

    # IPPHENOL format 270 uses the phase number in the file as the array subscript.
    stages = {int(line[:3]): line for line in rows[3:16]}
    if set(stages) != set(range(1, 14)):
        raise ValueError("CROPGRO phenology must have one record for each phase from 1 to 13")
    for phase in range(1, 14):
        line = stages[phase]
        for key, value in (("NPRIOR", line[3:6]), ("TSELC", line[17:19])):
            coefficients.setdefault(key, []).append(int(value))
        for key, value in (("DLTYP", line[8:11]), ("CTMP", line[13:16])):
            selectors.setdefault(key, []).append(value.strip())
        for key, start in (("WSENP", 20), ("NSENP", 26), ("PSENP", 32)):
            coefficients.setdefault(key, []).append(real(line[start : start + 5]))

    rows = section("!*CANO", 7)
    vector(rows[0], "XVSHT", 10)
    vector(rows[1], "YVSHT", 10)
    vector(rows[2], "YVSWH", 10)
    vector(rows[3], "XHWTEM", 5)
    vector(rows[4], "YHWTEM", 5)
    vector(rows[5], "XHWPAR", 8)
    vector(rows[6], "YHWPAR", 8)
    evap = section("!*EVAP", 1)[0]
    # CANOPY.for:127 reads a further record with IGNORE, then F6.0 for NHGT.
    # Legacy soybean files omit it. IGNORE skips the commented EVAP header
    # and reads the first six columns of the next record (also used for KEP).
    if len(rows) == 7:
        last = next(i for i, line in enumerate(lines) if line is rows[6])
        record = next((line for line in lines[last + 1 :] if _is_data(line)), None)
        if species_name != "SBGRO048" or record is not evap:
            raise ValueError("missing or incomplete CROPGRO species section !*CANO")
        scalars(evap, "NHGT")
    else:
        scalars(rows[7], "NHGT")
    scalars(evap, "KEP EORATIO")
    coefficients.update(_read_spe_phosphorus(lines))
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
    """Read the phosphorus section of a CERES or CROPGRO species file (``P_IPPLNT``).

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
