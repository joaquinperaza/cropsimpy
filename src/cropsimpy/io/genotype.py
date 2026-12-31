"""Readers for DSSAT genotype files: ``.CUL``, ``.ECO`` and ``.SPE``.

The cultivar and ecotype files are tables with one line per entry. The species file of
the CROPSIM family of models (CSCER, CSCRP) is a series of small tables,
each with its own header line. That of the CERES models (MZCER) is a series of sections
(``*PHOTOSYNTHESIS PARAMETERS``), each with one coefficient per line: its name and its value
or values. CERES-Maize takes them by the position of the line in its section and by fixed
columns, whatever the name says, and so does `read_spe` for its file. In CROPGRO, fixed-width
rows within each section supply the coefficients.

The cultivar and ecotype tables of CROPGRO, and of the models whose layout
`cropsimpy.io.genotype_table` declares (CERES-Sorghum, CERES-Rice, NWheat, IXIM), are decoded
by column position, as their Fortran ``READ`` does; the others by the codes of their header.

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

from cropsimpy.core.fortran import single as _single
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.genotype_table import genotype_table
from cropsimpy.io.genotype_table import is_cropgro as _is_cropgro
from cropsimpy.io.genotype_table import real as _real
from cropsimpy.io.genotype_table import table_model as _table_model

MISSING = -99.0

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


def _record(path, extension, identifier):
    text = Path(path).read_bytes().removeprefix(b"\xef\xbb\xbf").decode("latin-1")
    return genotype_table(text, extension, path, identifier=identifier)


def read_cul(path: str | PathLike[str], cultivar_id: str) -> Cultivar:
    """Read one cultivar from a ``.CUL`` file. Raises ``KeyError`` if it is not there."""
    row = _record(path, "CUL", cultivar_id)
    cultivar = Cultivar(
        id=row["id"],
        name=row["name"],
        expno=row["expno"] or None,
        eco=row["eco"] or None,
        coefficients=row["coefficients"],
    )
    # The cells that are no number, whose text CERES wheat and CROPSIM write in their warnings
    cultivar._text = row.get("text", {})
    cultivar._row = row.get("row")  # The row as their part of the header of OVERVIEW.OUT has it
    return cultivar


def read_eco(path: str | PathLike[str], ecotype_id: str) -> Ecotype:
    """Read an ecotype, falling back to DFAULT for CROPGRO as in IPPHENOL."""
    row = _record(path, "ECO", ecotype_id)
    ecotype = Ecotype(id=row["id"], coefficients=row["coefficients"])
    ecotype._text = row.get("text", {})  # As in `read_cul`
    if "PEAR" in ecotype.coefficients and "PSTM" in ecotype.coefficients:
        # IXIM reads two fields a second time, under different numeric formats.
        # Keep the raw cells until PHENOL runs (the P/K checks come first).
        record = next(line for line in _lines(path) if line[:6].strip() == ecotype.id)
        ecotype._ixim_fields = (record[79:84], record[85:90])
    if ecotype.id != ecotype_id:
        # Report this at crop initialization, when the run and its date are known.
        ecotype._fallback = (ecotype_id, str(path))
    return ecotype


def read_spe(path: str | PathLike[str]) -> Species:
    """Read a species file, including the growth and phenology tables of CROPGRO.

    CERES-Rice reads coefficient codes from columns 10 to 13, and so does SUBSTOR-Potato, whose
    files their names (``PTSUB048.SPE``) or their titles tell (`_read_spe_potato`).
    Other files with header lines (``@``) have the CSCER/CSCRP layout. When a code heads more than
    one table, the first table is the one that counts, as in ``SPREADR``.

    A CROPGRO file has positional tables for plant composition and growth responses.
    The remaining files have the layout of the CERES models: one coefficient per line, its name
    first. DSSAT-CSM reads those files by position (the first line of ``*ROOT PARAMETERS`` is
    the minimum pore space, whatever its name says). The files of CERES-Maize and of
    CERES-Sweetcorn, which their names (``MZCER048.SPE``, ``SWCER048.SPE``) or their titles
    tell, are read so: see `_read_spe_maize`. A file of this
    layout that names no model is read by the names of its lines, which must then be those of
    the files distributed with DSSAT. The rows of the phosphorus section,
    which have no names, are read by position, as the plant phosphorus model reads them, and
    kept under the codes ``PCSHUTOPT`` to ``N2PMIN``, ``SRATPHOTO``, ``SRATPART``,
    ``FRACPMOBIL``, ``FRACPUPTAKE`` and ``ROOTRAD`` (see `cropsimpy.crops.plantp`).
    """
    lines = _lines(path)
    model = _table_model(path, lines)
    if _is_cropgro(path, lines):
        # The file name is the species (SBGRO048).
        species = _read_spe_cropgro(lines, Path(path).stem.upper())
    elif model == "PTSUB":
        species = _read_spe_potato(lines)
    elif model not in _POSITIONAL_SPE and any(
        line.upper().startswith("*RICE SPECIES") or line.startswith("RI OPT") for line in lines
    ):
        species = _read_spe_rice(lines)
    elif model in _POSITIONAL_SPE or not any(line.startswith("@") for line in lines):
        # A line that begins with "@" is a comment for the READs of CERES-Maize (IGNORE).
        species = _read_spe_ceres(lines, model)
    else:
        species = _read_spe_cropsim(lines)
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
                    _real(row[i : i + 5], decimals) for i in range(15, 15 + count * 5, 5)
                ]
        except ValueError as exc:
            raise ValueError(f"invalid {code} on line {number} of rice species file") from exc
    missing = [key for key in codes if key not in values]
    if missing:
        raise ValueError(f"missing rice species coefficients: {', '.join(missing)}")
    return Species(name="RICER048", coefficients=values)


def _read_spe_potato(lines: list[str]) -> Species:
    """Read the species file of SUBSTOR-Potato: ``PT_IPSPE``, ``PT_IPROOT`` and ``PT_IPGRO``.

    The three routines go through the whole file. The last line of a code counts, but for that
    of ``RLWR``, with which PT_IPROOT ends its reading.
    """
    values: dict[str, list[float]] = {}
    records = _Records(lines)
    records.at = 0
    while section := records.ignore():
        row = records.record
        code = row[9:13]
        try:
            single_value = code in ("RWEP", "PORM", "RWMX") or (
                code == "RLWR" and code not in values
            )
            if section == 1 and single_value:  # (14X,F6.0)
                values[code] = [_real(row[14:20])]
            for code, width, decimals, count in (
                ("CO2X ", 5, 0, 10), ("CO2Y ", 5, 2, 10), ("SENST", 6, 0, 4), ("SENSF", 6, 0, 4),
            ):  # fmt: skip
                if code in row[:15]:
                    values[code.strip()] = [
                        _real(row[i : i + width], decimals)
                        for i in range(15, 15 + count * width, width)
                    ]
        except ValueError as exc:
            raise ValueError(
                f"invalid {code.strip()} on line {records.at} of the potato species file"
            ) from exc
    missing = [
        code
        for code in ("CO2X", "CO2Y", "SENST", "SENSF", "RWEP", "PORM", "RWMX", "RLWR")
        if code not in values
    ]
    if missing:
        raise ValueError(f"missing potato species coefficients: {', '.join(missing)}")
    return Species(name="PTSUB048", coefficients=values)


def _read_spe_cropgro(lines: list[str], species_name: str) -> Species:
    """Read the positional tables used by CROPGRO and ETphot."""
    species = Species(name=species_name)
    coefficients = species.coefficients
    selectors = species.selectors

    # FIND uses the first six characters. LEAF and SEED each occur twice. After FIND, the
    # routines read with IGNORE, which skips blank lines and comments ("!", "@"). A section
    # heading of a species file is itself a comment ("!*"), so a routine that reads more records
    # than its section holds goes on into the next one, until a line that begins with "*" or
    # "$" (ISECT = 2). The rows of a section are therefore every record from its heading on.
    sections: dict[str, list[list[str]]] = {}
    open_sections: list[list[str]] = []
    for line in lines:
        if line.startswith(("*", "$")):
            open_sections = []
        elif line.startswith("!*"):
            rows: list[str] = []
            open_sections.append(rows)
            sections.setdefault(line[:6].upper(), []).append(rows)
        elif _is_data(line):
            for rows in open_sections:
                rows.append(line)

    def section(prefix: str, count: int, occurrence: int = 1) -> list[str]:
        matches = sections.get(prefix, [])
        if len(matches) < occurrence or len(matches[occurrence - 1]) < count:
            raise ValueError(f"missing or incomplete CROPGRO species section {prefix}")
        return matches[occurrence - 1]

    real = _real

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
    # PODS finds "*FRESH" and looks for a Y in the first ten columns of the record that IGNORE
    # returns next, which may be the heading of the section after it.
    selectors["ISWFWT"] = ["N"]
    start = next((i for i, line in enumerate(lines) if line[:6].upper() == "*FRESH"), None)
    if start is not None:
        for line in lines[start + 1 :]:
            if line.strip() and line[0] not in "!@":
                if "Y" in line[:10]:
                    selectors["ISWFWT"] = ["Y"]
                break

    # LTGROW (cotton) finds "*LINT " and reads six records with IGNORE.
    start = next((i for i, line in enumerate(lines) if line[:6].upper() == "*LINT "), None)
    if start is not None:
        rows = []
        for line in lines[start + 1 :]:
            if line.startswith(("*", "$")):
                break
            if _is_data(line):
                rows.append(line)
        if len(rows) < 6:
            raise ValueError("missing or incomplete CROPGRO species section *LINT")
        vector(rows[0], "XLTTM", 5)
        vector(rows[1], "YLTTM", 5)
        vector(rows[2], "XLSWFAC", 4)
        vector(rows[3], "YLSWFAC", 4)
        vector(rows[4], "XLNFAC", 4)
        vector(rows[5], "YLNFAC", 4)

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
    # CANOPY.for:127 reads a further record with IGNORE, then F6.0 for NHGT. A file that omits
    # it (SBGRO048.SPE) gives the next record: IGNORE skips the commented EVAP header and NHGT
    # takes the first six columns of the record that holds KEP.
    scalars(section("!*CANO", 8)[7], "NHGT")
    scalars(evap, "KEP EORATIO")
    coefficients.update(_read_spe_phosphorus(lines))
    return species


def _read_spe_cropsim(lines: list[str]) -> Species:
    """Read the lines of a species file in the layout of the CROPSIM family of models."""
    name = ""
    coefficients: dict[str, list[float]] = {}
    current: dict[str, list[float]] = {}
    selectors: dict[str, list[str]] = {}
    for line in lines:
        if line.startswith("*"):
            name = line[1:].split(":", 1)[-1].strip()
        elif line.startswith("@"):
            current = {code: [] for code in _without_comment(line[1:]).split()}
            for code, values in current.items():
                coefficients.setdefault(code, values)
        elif _is_data(line):
            tokens = _without_comment(line).split()
            # CROPSIM mixes numbers and strings in its stage and response tables.
            if current.keys() & {"PSTYP", "SSTYP", "PPSEN"}:
                for (code, values), token in zip(current.items(), tokens):
                    if code in {"PSTYP", "SSTYP", "PSNAME", "SSNAME", "PSABV", "SSABV", "PPSEN"}:
                        selectors.setdefault(code, []).append(token)
                    else:
                        values.append(float(token))
                continue
            numbers = _numbers(tokens)
            if len(numbers) < len(tokens) or len(numbers) > len(current):
                current = {}  # Not a row of the table above: free text, or another layout.
                continue
            for values, value in zip(current.values(), numbers):
                values.append(value)
    return Species(name=name, coefficients=coefficients, selectors=selectors)


def _read_spe_ceres(lines: list[str], model: str = "") -> Species:
    """Read the lines of a species file in the layout of the CERES models.

    ``model`` is the model that reads the file, if its name or its title says: the
    coefficients of CERES-Maize (``MZCER``) are those of `_read_spe_maize`.
    """
    name = ""
    coefficients: dict[str, list[float]] = {}
    first = True
    # SLigCeres.for uses FIND('*PLANT') once, then reads (2X,A6,F8.0) up to
    # the next section. Each successful positive assignment replaces the last.
    # FIND compares the first six characters of a line in capitals (UPCASE).
    lignin = {"PLIGLF", "PLIGST", "PLIGRT", "PLIGSH", "PLIGSD"}
    composition = found = False
    for line in lines:
        if line.startswith("*"):
            composition = not found and line[:6].upper() == "*PLANT"
            found = found or composition
            if first:
                name = line[1:].split(":", 1)[-1].strip()
                first = False
        elif _is_data(line):
            tokens = _without_comment(line).split()
            if not tokens or _numbers(tokens[:1]):
                continue  # A line without a name: a table of the phosphorus section.
            if composition and line[2:8] in lignin:
                try:
                    value = _real(line[8:16], 0)
                except ValueError:
                    continue
                if value > 0.0:
                    coefficients[line[2:8]] = [value]
            elif tokens[0] not in lignin:
                coefficients.setdefault(tokens[0], _numbers(tokens[1:]))
    coefficients.update(_read_spe_phosphorus(lines))
    if any(line.startswith("*LEAF AREA PARAMETERS") for line in lines):
        coefficients.update(_ixim_tables(lines))
    selectors: dict[str, list[str]] = {}
    if model in _POSITIONAL_SPE:
        # What MZ_GROSUB and MZ_PHENOL read, and no other row of those names.
        for code in _MAIZE_CODES:
            coefficients.pop(code, None)
        coefficients.update(_read_spe_maize(lines))
        if model == "SWCER":
            # SW_GROSUB does not read the two coefficients of the critical N concentration
            for code, *_ in _MAIZE_CTCNP:
                coefficients.pop(code, None)
            selectors["ISWFWT"] = [_fresh_weight_switch(lines)]
    return Species(name=name, coefficients=coefficients, selectors=selectors)


def _ixim_tables(lines: list[str]) -> dict[str, list[float]]:
    """Read the unlabelled IXIM rows as LEAFAREA, KNUMBER and PHOTSYNT do."""
    tables = {
        "*LEAF AREA": (
            ("A3 A4 AK", 0, 8, 8, 3),
            ("YK YLL", 0, 8, 8, 3),
            ("SLAX SLAMX SLAMN", 0, 8, 8, 3),
        ),
        "*KERNEL NUMBER": (("ASGDD BSGDD", 0, 8, 6, 1),),
        "*PLANT COMPOSITION": tuple(
            (" ".join(prefix + organ for organ in ("LF", "ST", "RT", "EA", "SD")), 0, 6, 6, 3)
            for prefix in ("PCAR", "PPRO", "PLIP", "PLIG", "POA", "PMIN")
        ),
    }
    result = {}
    section = ""
    row = 0
    for line in lines:
        if line.startswith("*"):
            section = line.upper()
            row = 0
        elif _is_data(line):
            if section.startswith("*RESPIRATION") and row == 0:
                result["RES30C"] = [_real(line[1:9], 6)]
                result["R30C2"] = [_real(line[9:16], 4)]
            for label, formats in tables.items():
                if section.startswith(label) and row < len(formats):
                    codes, start, stride, width, decimals = formats[row]
                    for key in codes.split():
                        # IXIM uses the fourth numeric composition row for growth.
                        # HRes_Ceres instead reads separate records labelled PLIGxx.
                        if key.startswith("PLIG"):
                            key = "IXIM_" + key
                        result[key] = [_real(line[start : start + width], decimals)]
                        start += stride
            row += 1
    return result


# The models of MZ_CERES whose species file is read by position. MZ_GROSUB and SW_GROSUB have
# the same READs, but for the coefficients of the critical nitrogen concentration.
_POSITIONAL_SPE = ("MZCER", "SWCER")
# The coefficients that MZ_GROSUB reads from the species file of CERES-Maize, in the order of
# its READs: the section that FIND looks for and, for each record that IGNORE then returns, the
# code that cropsimpy gives the coefficient, the first column of its values (from 0), the
# width of a value, its implied decimals and the number of values (one column apart). The
# formats are (7X,4(1X,F5.2)), (8X,F6.3), (7X,10(1X,F5.0)), (7X,10(1X,F5.2)), (9X,F6.3),
# (8X,F6.4), (9X,F8.4) and (9X,F8.3).
_MAIZE_GROSUB = (
    ("*TEMPE", (("PRFTC", 8, 5, 2, 4), ("RGFIL", 8, 5, 2, 4))),
    ("*PHOTO", (("PARSR", 8, 6, 3, 1), ("CO2X", 8, 5, 0, 10), ("CO2Y", 8, 5, 2, 10))),
    ("*STRES", (("FSLFW", 9, 6, 3, 1), ("FSLFN", 9, 6, 3, 1), ("FSLFP", 9, 6, 3, 1))),
    ("*SEED ", (("SDSZ", 8, 6, 4, 1), ("RSGR", 8, 6, 3, 1), ("RSGRT", 8, 6, 3, 1),
                ("CARBOT", 8, 6, 3, 1))),
    ("*EMERG", (("STMWTE", 9, 6, 3, 1), ("RTWTE", 9, 6, 3, 1), ("LFWTE", 9, 6, 3, 1),
                ("SEEDRVE", 9, 6, 3, 1), ("LEAFNOE", 9, 6, 3, 1), ("PLAE", 9, 6, 3, 1))),
    ("*NITRO", (("TMNC", 9, 8, 4, 1), ("TANCE", 9, 8, 3, 1), ("RCNP", 9, 8, 4, 1),
                ("RANCE", 9, 8, 3, 1))),
    ("*ROOT ", (("PORM", 9, 6, 3, 1), ("RWMX", 9, 6, 3, 1), ("RLWR", 9, 6, 3, 1),
                ("RWUEP1", 9, 6, 3, 1))),
)  # fmt: skip
# The two coefficients of the critical N concentration, which follow RANCE: (9X,F8.3)
_MAIZE_CTCNP = (("CTCNP1", 9, 8, 3, 1), ("CTCNP2", 9, 8, 3, 1))
# MZ_PHENOL: the fifth, sixth and seventh records of the section of the seed, (9X,F7.3)
_MAIZE_PHENOL = (("DSGT", 9, 7, 3, 1), ("DGET", 9, 7, 3, 1), ("SWCG", 9, 7, 3, 1))
_MAIZE_CODES = tuple(
    read[0]
    for reads in (*(reads for _, reads in _MAIZE_GROSUB), _MAIZE_CTCNP, _MAIZE_PHENOL)
    for read in reads
)


class _Records:
    """The lines of a file as ``FIND`` and ``IGNORE`` of ``Utilities/READS.for`` give them.

    ``record`` is the variable of 80 characters that ``IGNORE`` reads every line into, the
    ones that it skips too: at the end of the file it keeps the last line that was read, and
    a ``READ`` of the model takes its values from that line once more.
    """

    def __init__(self, lines: list[str]) -> None:
        self.lines = lines
        self.at = len(lines)
        self.record = " " * 80

    def find(self, section: str) -> bool:
        """Go to the line after the first one that begins with ``section`` in any case."""
        for number, line in enumerate(self.lines):
            if "".join(c.upper() if "a" <= c <= "z" else c for c in line[:6].ljust(6)) == section:
                self.at = number + 1
                return True
        self.at = len(self.lines)
        return False

    def ignore(self) -> int:
        """Read the next line that is not blank nor a comment (``!``, ``@``) into ``record``.

        Returns ``ISECT``: 1 for such a line, 2 for a line that begins a section (``*``,
        ``$``), which is in ``record`` as any other, and 0 at the end of the file.
        """
        while self.at < len(self.lines):
            line = self.lines[self.at]
            self.at += 1
            self.record = line[:80].ljust(80)
            if line[:1] == "\x1a":
                return 0
            if line[:1] in ("*", "$"):
                return 2
            if line[:1] not in ("!", "@") and self.record.strip(" "):
                return 1
        return 0

    def read(self, first: int, width: int, decimals: int, count: int) -> list[float]:
        """Read ``count`` values of ``width`` columns, one column apart, from ``record``."""
        return [
            _real(self.record[first + i * (width + 1) : first + i * (width + 1) + width], decimals)
            for i in range(count)
        ]


def _read_spe_maize(lines: list[str]) -> dict[str, list[float]]:
    """Read the coefficients of CERES-Maize from its species file as the model reads them.

    ``MZ_GROSUB`` looks for each of its sections from the top of the file by the first six
    characters of its heading, in upper or lower case (``*TEMPE``, ``*PHOTO``, ``*STRES``,
    ``*SEED``, ``*EMERG``, ``*NITRO``, ``*ROOT``), and reads one coefficient from each of the
    records that follow, with a fixed format: the name of a line is not read, and a value out
    of its columns is another value. The second record of ``*ROOT PARAMETERS`` is the maximum
    water uptake per unit of root length whatever its name says; ``0.98`` two columns to the
    right of its place in an ``F6.3`` field is 0.9, and ``98`` in that field is 0.098. A
    record is a line that is not blank and does not begin with ``!`` or ``@``; the heading of
    the next section is a record too, so a section with a line less is read into the next
    one. ``MZ_PHENOL`` reads the fifth, sixth and seventh records of the section of the seed.

    Returns the values by the codes of the lines of the file distributed with DSSAT
    (``PORM``, ``RWMX``, ``RLWR``...), which are those that `cropsimpy.crops.mzcer` asks for.
    A coefficient is absent when DSSAT-CSM stops instead of reading it: its section is not in
    the file, or its columns hold no number. ``FSLFP``, which the model reads only with
    phosphorus, is the third record of its section. ``CTCNP1`` and ``CTCNP2`` are both absent
    unless both are read from lines of their section and are positive: the model then takes
    its defaults for the two.
    """
    values: dict[str, list[float]] = {}
    file = _Records(lines)
    for section, reads in _MAIZE_GROSUB:
        if not file.find(section):
            continue
        for code, *columns in reads:
            file.ignore()
            try:
                values[code] = file.read(*columns)
            except ValueError:
                pass
        if section == "*NITRO":
            pair: dict[str, list[float]] = {}
            for code, *columns in _MAIZE_CTCNP:
                found = file.ignore()
                try:
                    value = file.read(*columns)
                except ValueError:
                    break
                if found != 1 or _single(value[0]) < _single(1.0e-6):
                    break
                pair[code] = value
            if len(pair) == len(_MAIZE_CTCNP):
                values.update(pair)
    file = _Records(lines)  # MZ_PHENOL opens the file again
    if file.find("*SEED "):
        for _ in range(4):
            file.ignore()
        for code, *columns in _MAIZE_PHENOL:
            file.ignore()
            try:
                values[code] = file.read(*columns)
            except ValueError:
                pass
    return values


def _fresh_weight_switch(lines: list[str]) -> str:
    """Read the switch of the fresh weight of sweet corn, ``Y`` or ``N``, as ``SW_GROSUB`` does.

    It is ``Y`` when the first record after the heading ``*FRESH`` has a capital ``Y`` in its
    first ten columns, and ``N`` in a file without the section.
    """
    file = _Records(lines)
    if not file.find("*FRESH"):
        return "N"
    file.ignore()
    return "Y" if "Y" in file.record[:10] else "N"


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
