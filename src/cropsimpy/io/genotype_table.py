"""Shared .CUL and .ECO reader and source positions for lossless cell edits.

IPVAR, IPPHENOL (3100), IPCANOPY, IPDMND, IPPODS, IPPLNT and LTGROW
assign CROPGRO coefficients by position. Header names are not a field map.

DSSAT-CSM reads the tables of the other models by position too, each with the FORMAT of its
own ``READ``. `MODEL_COLUMNS` declares those layouts: the cells that the model reads, where
they are, which may be blank because the model has a default for them, and which the header
names although no ``READ`` takes them. A declared table is decoded by position by the SDK
(`cropsimpy.io.genotype.read_cul`, `read_eco`) and by the editors of the IDE alike, and a
blank optional cell stays blank when the table is written back. The tables of CERES-Maize
(`SDK_COLUMNS`) are decoded by position by the SDK only: the editors open them by the names
of their header, and only when every cell is alone in its columns, where the two readings are
one. The tables of the models without a declaration (CERES wheat and barley, CROPSIM) are read
by the names of their header, as these models do themselves, but for the first cells of a
cultivar (`POSITIONAL_CELLS`), which the input module reads by position.

Fortran sources of the declared layouts: ``InputModule/IPVAR.for`` (formats 800 and 850, and
that of CERES-Maize), ``Plant/CERES-Sorghum/SG_CERES.for``, ``Plant/NWHEAT/WH_PHENOL.for``,
``Plant/CERES-IXIM-Maize/MZ_IX_PHENOL.for`` and ``Plant/CERES-Maize/MZ_PHENOL.for`` (the
ecotype formats and the optional cells).
"""

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from cropsimpy.crops.codes import genotype_model

_CUL = [
    "CSDL",
    "PPSEN",
    "EM-FL",
    "FL-SH",
    "FL-SD",
    "SD-PM",
    "FL-LF",
    "LFMAX",
    "SLAVR",
    "SIZLF",
    "XFRT",
    "WTPSD",
    "SFDUR",
    "SDPDV",
    "PODUR",
    "THRSH",
    "SDPRO",
    "SDLIP",
]
_ECO = [
    "MG",
    "TM",
    "THVAR",
    "PL-EM",
    "EM-V1",
    "V1-JU",
    "JU-R0",
    "PM06",
    "PM09",
    "LNGSH",
    "R7-R8",
    "FL-VS",
    "TRIFL",
    "RWDTH",
    "RHGHT",
    "R1PPO",
    "OPTBI",
    "SLOBI",
]
_OPTIONAL = ["XMAGE", "XFPHT", "XFINT", "FOZ1", "SFOZ1", "OBASE"]
_ALIASES = {"PP-SS": "THVAR", "LNHSH": "LNGSH"}


@dataclass(frozen=True)
class Columns:
    """The cells of a model's cultivar or ecotype table, as its Fortran ``READ`` takes them."""

    names: tuple[str, ...]  # The codes of the header, in the order of the cells
    spans: tuple[tuple[int, int], ...]  # First column and the one after the last, from 0
    # Implied decimals of each cell (Fw.d: a number without a point is divided by 10**d);
    # None for an integer cell (Iw)
    decimals: tuple[int | None, ...]
    optional: frozenset[str] = frozenset()  # Cells that may be blank: the model has a default
    # Optional cells that the model uses together: both are given or both are blank
    pairs: tuple[tuple[str, str], ...] = ()
    # Codes that the header lists after the cells and that no READ of the model takes
    unread: tuple[str, ...] = ()
    # The model reads every row from the top of the file down to the one that it looks for,
    # and stops on one that it cannot read; `later` are the cells that it reads only in the
    # row that it looks for.
    scanned: bool = False
    later: tuple[str, ...] = ()


def _columns(names, start, width, read=None, decimals=0, tail=(), **rules) -> Columns:
    """Declare cells of equal width from a column on; the model reads the last ``read`` of each.

    ``decimals`` is one number for every cell or one per cell; ``tail`` holds cells apart:
    (code, first column, column after the last, decimals).
    """
    names = names.split()
    read = width if read is None else read
    spans = [(start + i * width + width - read, start + (i + 1) * width) for i in range(len(names))]
    decimals = [decimals] * len(names) if isinstance(decimals, int) else list(decimals)
    for name, first, last, digits in tail:
        names.append(name)
        spans.append((first, last))
        decimals.append(digits)
    assert len(names) == len(spans) == len(decimals)
    return Columns(tuple(names), tuple(spans), tuple(decimals), **rules)


# The cultivar tables start after A6,1X,A16,7X,A6 (36 columns), the ecotype tables after
# A6,1X,A16,1X (24). By model and extension.
MODEL_COLUMNS = {
    # IPVAR, format 800 (21F6.0). PBASE and PSAT are optional: the model uses its second
    # photoperiod method only when both are positive (IPVAR, SG_CERES, SG_PHENOL).
    ("SGCER", "CUL"): _columns(
        "P1 P2 P2O P2R PANTH P3 P4 P5 PHINT G1 G2 PBASE PSAT", 36, 6,
        optional=frozenset({"PBASE", "PSAT"}),
    ),
    # SG_CERES: (A6,1X,A16,1X,10(1X,F5.0))
    ("SGCER", "ECO"): _columns("TBASE TOPT ROPT GDDE RUE KCAN STPC RTPC TILFC PLAM", 24, 6, 5),
    # IPVAR, format 800. CERES-Rice has no ecotype file.
    ("RICER", "CUL"): _columns(
        "P1 P2R P5 P2O G1 G2 G3 PHINT THOT TCLDP TCLDF FOZ1 SFOZ1 OBASE", 36, 6
    ),
    # IPVAR, format 800, and PT_IPGRO: columns 26 to 30 and 32 to 36 (F5.0,1X,F5.0)
    ("PTSUB", "CUL"): _columns("G2 G3 PD P2 TC", 36, 6),
    ("PTSUB", "ECO"): _columns("RUE1 RUE2", 24, 6, 5),
    # IPVAR, format 850 (9F6.0). The header names P1 the cell that IPVAR reads into P2.
    ("WHAPS", "CUL"): _columns("VSEN PPSEN P1 P5 PHINT GRNO MXFIL STMMX SLAP1", 36, 6),
    # WH_PHENOL: (A6,1X,A16,1X,49(F6.0)), then TSEN from columns 321 to 325 (F5.0) and CDAY
    # from 327 to 331 (I5), each with a default when its five columns are blank.
    ("WHAPS", "ECO"): _columns(
        "TBASE TOPT ROPT TTOP P20 VREQ GDDE DSGFT RUE1 RUE2 KVAL1 KVAL2 SLAP2 TC1P1 TC1P2 "
        "DTNP1 PLGP1 PLGP2 P2AF P3AF P4AF P5AF P6AF ADLAI ADTIL ADPHO STEMN MXNUP MXNCR WFNU "
        "PNUPR EXNO3 MNNO3 EXNH4 MNNH4 INGWT INGNC FREAR MNNCR GPPSS GPPES MXGWT MNRTN NOMOB "
        "RTDP1 RTDP2 FOZ1 SFOZ1 OBASE", 24, 6,
        tail=(("TSEN", 320, 325, 0), ("CDAY", 326, 331, None)),
        optional=frozenset({"TSEN", "CDAY"}),
    ),
    # IPVAR, format 800. AX and ALL are optional and independent: IPVAR computes each one
    # that is zero (AX from the leaf number, LX from AX).
    ("MZIXM", "CUL"): _columns(
        "P1 P2 P5 G2 G3 PHINT AX ALL", 36, 6, optional=frozenset({"AX", "ALL"})
    ),
    # MZ_IX_PHENOL: (A6,1X,A16,1X,9(1X,F5.1),2(1X,F5.2)). The header also lists TSEN and CDAY,
    # but the model reads them from columns 80 to 84 and 86 to 90, which are the cells of PSTM
    # and PEAR: nothing reads the columns under those two codes.
    ("MZIXM", "ECO"): _columns(
        "TBASE TOPT ROPT P20 DJTI GDDE DSGFT RUE KCAN PSTM PEAR", 24, 6, 5,
        decimals=[1] * 9 + [2] * 2, unread=("TSEN", "CDAY"),
    ),
}  # fmt: skip


# Layouts that only the SDK takes (`cropsimpy.io.genotype.read_cul`, `read_eco`). The editors
# of the IDE open these tables by the names of their header and refuse a row whose values are
# not each alone in its columns, so that what they show is what the model reads.
SDK_COLUMNS = {
    # IPVAR: (A6,1X,A16,7X,A6,6F6.0). A blank cell is zero.
    ("MZCER", "CUL"): _columns("P1 P2 P5 G2 G3 PHINT", 36, 6),
    # MZ_PHENOL, format 3100: (A6,1X,A16,1X,10(1X,F5.0),6X,3(1X,F5.0)), for every row down to
    # the ecotype. Then TSEN once more from columns 80 to 84 and CDAY from 86 to 90 (I5), each
    # with a default when its five columns are blank. The header says P20 for P2O.
    ("MZCER", "ECO"): _columns(
        "TBASE TOPT ROPT P20 DJTI GDDE DSGFT RUE KCAN TSEN", 24, 6, 5,
        tail=(("CDAY", 85, 90, None), ("FOZ1", 91, 96, 0), ("SFOZ1", 97, 102, 0),
              ("OBASE", 103, 108, 0)),
        optional=frozenset({"TSEN", "CDAY"}), scanned=True, later=("CDAY",),
    ),
}  # fmt: skip
# CERES-Sweetcorn: IPVAR and MZ_PHENOL read its files with the formats of CERES-Maize
SDK_COLUMNS |= {("SWCER", kind): SDK_COLUMNS["MZCER", kind] for kind in ("CUL", "ECO")}


# CERES wheat and barley and CROPSIM do not read the cultivar file: IPVAR reads this many cells
# from its columns (formats 830 and 810: ``7F6.0`` and ``20F6.0``) and OPTEMPXY2K writes them to
# the temporary file, in that order, under the codes of the header. A blank cell is a zero. What
# follows the seven cells of CERES is copied as text, which the model splits into words.
POSITIONAL_CELLS = {"CSCER": 7, "CSCRP": 20}


def words(text: str, width: int = 13) -> list[str]:
    """Split a line of data as the readers of CROPSIM do (``Standc``).

    The words end at the blanks and one character before ``width``; the one at it is lost.
    """
    return [w[i : i + width - 1] for w in text.split() for i in range(0, len(w), width)]


def words_of_ecotype(heading: str, line: str) -> list[str]:
    """Split a row of ecotypes as AMAKE1 does, without the code of the ecotype and its name.

    ``Standc`` takes the text below the code with dots (``ECONAME....``) from its columns. Where
    the header has none, it does so with the last code: its cell begins at the column of the code,
    or up to two before if the row has something there. The other cells are words.
    """
    heading = " " + heading[1:].split("!")[0].rstrip()
    line = line.split("!")[0].rstrip()
    dots = heading.find(". ")
    if dots >= 0:
        return words(line[dots + 1 :], 24)
    start = heading.rfind(" ") + 1
    for _ in range(2):
        start -= line[start - 1 : start] not in ("", " ")
    return [*words(line[:start], 24)[1:], (line[start : start + 52].split() or ["-99"])[0]]


def table_model(path, lines) -> str:
    """Return the model that reads a genotype file, or ``""`` if neither its name nor its title says.

    The files of DSSAT-CSM are named with the crop and the last three letters of the model
    (``SGCER048.CUL``); their title names that code or the model
    (``*SORGHUM CULTIVAR COEFFICIENTS: SGCER048 MODEL``), which tells the model of a renamed
    file.
    """
    title = next((line for line in lines if line.startswith("*")), "")
    codes = [Path(path).stem.upper()[:8], *re.findall(r"[A-Z0-9]{5}0\d\d", title.upper())]
    for code in codes:
        if re.fullmatch(r"[A-Z0-9]{5}(0\d\d)?", code):
            model = genotype_model(code)
            if model:
                return model
    return ""


def is_cropgro(path, lines):
    """Recognize the model even when the user renames a DSSAT catalog."""
    title = next((line for line in lines if line.startswith("*")), "")
    return "CRGRO" in title.upper() or Path(path).stem.upper()[2:5] == "GRO"


# A field of a formatted READ as the runtime of GNU Fortran takes it: a sign, the digits of the
# number with at most one decimal point, and an exponent that begins with a letter or with its
# sign and needs something after it. Blanks count nowhere.
_REAL_FIELD = re.compile(r"([+-]?)(\d*)(\.?)(\d*)(?:([EeDdQq][+-]?|[+-])(.+))?", re.ASCII)


def real(field: str, decimals: int = 0) -> float:
    """Read a field as the edit descriptor ``Fw.d`` of a formatted ``READ`` does.

    Blanks are ignored and a blank field is zero. A number without a decimal point has
    ``decimals`` implied decimals: ``98`` in an ``F6.3`` field is 0.098. The exponent may have
    a letter or only its sign (``1.5E2``, ``1.5D2``, ``1.5+2``), and a number without digits is
    zero (``.``, ``-``, ``E2``): this is the ``read_f`` of the runtime of GNU Fortran, with
    which DSSAT-CSM is built, checked against it on 6,201 fields. Raises ``ValueError`` for a
    field that is not a number, which is an error of the ``READ``, and for the names of
    infinity and of not a number, which that ``READ`` takes and no run can use.
    """
    text = field.lstrip(" ")
    if not text:
        return 0.0
    if text[0] in "+-" and not text[1:].strip(" "):
        return 0.0
    match = _REAL_FIELD.fullmatch(text.replace(" ", ""))
    if match is None:
        raise ValueError(f"{field!r} is not a number")
    sign, whole, point, fraction, mark, exponent = match.groups()
    power = 0
    if mark:
        if not exponent.isascii() or not exponent.isdigit():
            raise ValueError(f"{field!r} is not a number")
        power = -int(exponent) if mark[-1] == "-" else int(exponent)
    if not point:
        power -= decimals
    if abs(power) >= 10000:
        raise ValueError(f"{field!r} is not a number")
    return float(f"{sign}{whole or '0'}.{fraction or '0'}e{power}")


@dataclass
class Layout:
    """Source slices include only the characters that the model actually reads."""

    labels: dict[str, slice]
    fields: dict[str, slice]
    separated: bool
    cropgro: bool
    # A layout declared for a model (`MODEL_COLUMNS`): its code, the implied decimals of its
    # cells, those that may be blank, the pairs given together, and whether the header lists
    # codes that the model does not read after its cells
    model: str = ""
    decimals: dict[str, int | None] = field(default_factory=dict)
    optional: frozenset[str] = frozenset()
    pairs: tuple[tuple[str, str], ...] = ()
    unread: tuple[str, ...] = ()
    # The model reads every row down to the one that it looks for (`Columns.scanned`), but for
    # the cells of `later`
    scanned: bool = False
    later: tuple[str, ...] = ()
    # The line is split into the words of CROPSIM (`words`), after this many cells that are read
    # by position (`POSITIONAL_CELLS`)
    standc: bool = False
    positional: int = 0
    heading: str = field(default="", compare=False)  # The line of the header

    @property
    def named(self):
        return "name" in self.labels

    @classmethod
    def declared(cls, model, columns, cul):
        """The layout that the ``READ`` of a model fixes, whatever the header says."""
        # The name is A16; the column after it, which the ecotype formats skip (1X), belongs to
        # the name of an ecotype in the files, as in the tables read by their header.
        labels = {"id": slice(0, 6), "name": slice(7, 23 if cul else 24)}
        if cul:
            labels.update(expno=slice(23, 29), eco=slice(29, 36))
        return cls(
            labels,
            {name: slice(*span) for name, span in zip(columns.names, columns.spans)},
            False,
            False,
            model,
            dict(zip(columns.names, columns.decimals)),
            columns.optional,
            columns.pairs,
            columns.unread,
            columns.scanned,
            columns.later,
        )

    @classmethod
    def from_header(cls, header, cul, cropgro, number, editing, model=""):
        if not editing and not cropgro and (model, "CUL" if cul else "ECO") in SDK_COLUMNS:
            # The READ of the model skips the header: its cells are where its FORMAT says.
            return cls.declared(model, SDK_COLUMNS[model, "CUL" if cul else "ECO"], cul)
        if header[0] != ("@VAR#" if cul else "@ECO#") or (cul and header[3:4] != ["ECO#"]):
            raise ValueError(f"Unexpected genotype header on line {number}.")
        named = cul or (len(header) > 1 and header[1].startswith("ECONAME"))
        columns = header[4 if cul else 2 if named else 1 :]
        extension = "CUL" if cul else "ECO"
        if not cropgro and not model:
            # A file whose name and title name no model: the declared layout with these codes
            model = next(
                (m for (m, e), c in MODEL_COLUMNS.items()
                 if e == extension and [*c.names, *c.unread] == columns),
                model,
            )  # fmt: skip
        if not cropgro and (model, extension) in MODEL_COLUMNS:
            declared = MODEL_COLUMNS[model, extension]
            if editing and (not named or columns != [*declared.names, *declared.unread]):
                raise ValueError(f"Check {model} column order on line {number}.")
            return cls.declared(model, declared, cul)
        cropgro = cropgro or columns[:2] == (_CUL if cul else _ECO)[:2]
        labels = {"id": slice(0, 6)}
        if cul:
            labels.update(name=slice(7, 23), expno=slice(23, 29), eco=slice(29, 36))
        elif named:
            labels["name"] = slice(7, 23 if cropgro else 24)
        if cropgro:
            # LTGROW reads lint percentage in the same six positions as XMAGE.
            suffix = ["PCTLT"] if columns[len(_ECO) :] == ["PCTLT"] else _OPTIONAL
            expected = _CUL if cul else _ECO + suffix[: max(0, len(columns) - len(_ECO))]
            if editing and (not named or [_ALIASES.get(c, c) for c in columns] != expected):
                raise ValueError(f"Check CROPGRO column order on line {number}.")
            if not editing and not cul and named:
                # The model reads the optional cells by position too, whatever the header lists:
                # an ecotype file of any crop may have the coefficients of the ozone (IPPLNT).
                first = columns[len(_ECO) : len(_ECO) + 1]
                expected = _ECO + (first if first == ["PCTLT"] else _OPTIONAL[:1]) + _OPTIONAL[1:]
            columns = expected
        if not columns or len(set(columns)) != len(columns):
            raise ValueError(f"Check genotype columns on line {number}.")
        offset = 36 if cul else 24 if named else 6
        fields = {}
        for key in columns:
            # MG and TM are 1X,A2. The other base ECO cells are 1X,F5.0
            # except for LNGSH. Extra ECO cells and all CUL cells use F6.0.
            narrow = cropgro and not cul and key in _ECO and key != "LNGSH"
            width = 3 if narrow and key in ("MG", "TM") else 6
            fields[key] = slice(offset + int(narrow), offset + width)
            offset += width
        separated = not named or (cul and not cropgro)
        standc = model in POSITIONAL_CELLS and not editing
        positional = POSITIONAL_CELLS[model] if standc and cul else 0
        return cls(labels, fields, separated, cropgro, standc=standc, positional=positional)

    def keeps_heading(self, line: str) -> bool:
        """Whether CERES wheat or CROPSIM read on with this header after another one.

        OPTEMPXY2K copies the first header of the cultivar file. The reader of the ecotypes
        (AMAKE1) takes a new one if it differs in the columns 2 to 40, with the codes of the rest.
        """
        if not self.standc:
            return False
        return self.positional > 0 or line[1:40].split("!")[0] == self.heading[1:40].split("!")[0]

    def read(self, line, number, editing):
        record = {"name": "", "expno": "", "eco": ""}
        record.update({key: line[span].strip() for key, span in self.labels.items()})
        if editing:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,6}", record["id"]) or line[6:7] != " ":
                raise ValueError(f"Check the ID on line {number}.")
            # What follows the cells of a table with unread codes is kept as it is.
            if not self.unread and line[next(reversed(self.fields.values())).stop :].strip():
                raise ValueError(f"Extra genotype values on line {number}.")
        if self.model:
            record["coefficients"] = self._read_declared(line, number, editing)
            return record
        if self.standc:
            record["coefficients"], record["text"] = self._read_words(line, number)
            if self.positional:
                # What OPHEAD writes in OVERVIEW.OUT: the codes in the order of the cells, the
                # header, and what follows the cells (PLAINTXT)
                end = list(self.fields.values())[: self.positional][-1].stop
                record["row"] = (tuple(self.fields), self.heading, line[end : end + 360])
            return record
        cells = [line[span].strip() for span in self.fields.values()]
        if self.separated:
            # The model splits on blanks. An editor also needs an unambiguous slot
            # for each token, otherwise a cell patch could overwrite its neighbor.
            tokens = line[next(iter(self.fields.values())).start :].split("!", 1)[0].split()
            if editing and tokens != cells:
                raise ValueError(f"Expected {len(cells)} separate coefficients on line {number}.")
            cells = tokens
        values = {}
        for key, cell in zip(self.fields, cells):
            try:
                if self.cropgro and key in ("MG", "TM"):
                    # These A2 codes need not be numeric. Keep the source spelling.
                    try:
                        value = float(cell)
                    except ValueError:
                        value = None
                elif self.cropgro and key in (*_OPTIONAL, "PCTLT") and cell in ("", "."):
                    value = None
                else:
                    value = real(cell) if self.cropgro else float(cell)
                if value is not None and not math.isfinite(value):
                    raise ValueError
            except ValueError:
                if not editing and not self.cropgro:
                    break  # CERES stops at the first nonnumeric token.
                raise ValueError(f"Check {key} on line {number}.") from None
            if editing or value is not None:
                values[key] = value
        record["coefficients"] = values
        return record

    def _read_words(self, line, number):
        """Read a row of CERES wheat or CROPSIM: its coefficients, and the words that are no number.

        The cells by position come first (`POSITIONAL_CELLS`), where such a word stops the model.
        The rest is what follows them, up to an exclamation mark, in the words of CROPSIM.
        """
        keys, spans = list(self.fields), list(self.fields.values())
        count = self.positional
        values, text = {}, {}
        for key, span in zip(keys[:count], spans):
            try:
                values[key] = real(line[span])
            except ValueError:
                raise ValueError(f"Check {key} on line {number}.") from None
        if count:
            cells = words(line[spans[count - 1].stop :].split("!", 1)[0])
        else:
            cells = words_of_ecotype(self.heading, line)
        for key, word in zip(keys[count:], cells):
            # Tvrfromc: ten characters of twelve, without a final R
            word = word[:12]
            word = (word[:-1] if word[-1] in "Rr" else word)[:10]
            try:
                if word:
                    values[key] = real(word)
            except ValueError:
                text[key] = word  # The model warns and takes -99
        return values, text

    def scan(self, line, number):
        """Decode a row that the model reads on its way to the one that it looks for."""
        for key, span in self.fields.items():
            if key not in self.later:
                try:
                    real(line[span], self.decimals[key] or 0)
                except ValueError:
                    raise ValueError(f"Check {key} on line {number}.") from None

    def _read_declared(self, line, number, editing):
        """Decode the cells of a declared layout as the formatted ``READ`` of the model does.

        A blank optional cell is ``None`` for an editor and absent for the SDK: the model
        takes its default. Any other blank cell is zero in Fortran, without a message: the
        SDK returns that zero, and an editor asks for the value.
        """
        values = {}
        blank = {}
        for key, span in self.fields.items():
            cell = line[span]
            digits = self.decimals[key]
            blank[key] = not cell.strip()
            try:
                if blank[key]:
                    if key in self.optional:
                        value = None
                    elif editing:
                        raise ValueError
                    else:
                        value = 0.0
                elif digits is None:
                    # An integer cell (Iw): a decimal point is an error of the READ.
                    if not re.fullmatch(r"[+-]?\d+", cell.replace(" ", "")):
                        raise ValueError
                    value = float(cell.replace(" ", ""))
                else:
                    value = real(cell, digits)
                if value is not None and not math.isfinite(value):
                    raise ValueError
            except ValueError:
                raise ValueError(f"Check {key} on line {number}.") from None
            if editing or value is not None:
                values[key] = value
        for first, second in self.pairs:
            if blank[first] != blank[second]:
                raise ValueError(
                    f"{first} and {second} go together on line {number}: "
                    "give both or leave both blank."
                )
        return values


def genotype_table(text, extension, path="", *, identifier=None):
    """Read a single SDK entry or all editable entries with their original line numbers.

    A lookup decodes only the requested record. For editing, require an unambiguous
    header and complete, aligned tables before exposing source positions.
    """
    lines = text.removeprefix("\ufeff").partition("\x1a")[0].splitlines(keepends=True)
    cul = extension == "CUL"
    cropgro = is_cropgro(path, lines)
    model = "CRGRO" if cropgro else table_model(path, lines)
    editing = identifier is None
    records, codes, blocks, lookup = [], [], [], {}
    layout = None
    default = None
    for index, raw in enumerate(lines):
        line = raw.split("!", 1)[0].rstrip("\r\n")
        if not line.strip() or line.startswith(("*", "$")):
            continue
        if line.startswith("@"):
            new = Layout.from_header(line.split(), cul, cropgro, index + 1, editing, model)
            if new == layout or layout and layout.keeps_heading(raw):
                continue  # repeated page header
            layout = new
            layout.heading = raw.rstrip("\r\n")
            if (
                editing
                and codes
                and (layout.named or blocks[0][0].named or set(layout.fields).intersection(codes))
            ):
                raise ValueError("Incompatible genotype tables. Use the text editor.")
            codes.extend(layout.fields)
            rows = {}
            blocks.append((layout, rows))
            continue
        if (cropgro or layout and (layout.cropgro or layout.model)) and line.startswith(" "):
            continue  # IPPHENOL skips column guides such as the one in SRGRO048.ECO.
        if layout is None and not editing and (model, extension) in MODEL_COLUMNS | SDK_COLUMNS:
            # The READ of the model needs no header: its cells are where its FORMAT says.
            layout = Layout.declared(model, (MODEL_COLUMNS | SDK_COLUMNS)[model, extension], cul)
            rows = {}
            blocks.append((layout, rows))
        if layout is None and cropgro and not cul and not editing:
            # IPPHENOL also accepts a standalone ECO record without an @ header.
            suffix = ["PCTLT"] if Path(path).stem.upper().startswith("COGRO") else _OPTIONAL
            layout = Layout.from_header(
                ["@ECO#", "ECONAME", *_ECO, *suffix], False, True, index + 1, False
            )
            rows = {}
            blocks.append((layout, rows))
        if layout is None:
            if editing:
                raise ValueError(f"Expected a {extension} header before line {index + 1}.")
            continue
        ident = line[:6].strip()
        # SG_CERES format 3100 reads and checks PLAM for every ecotype up to the
        # requested one. A malformed preceding row must stop the run, too.
        sorghum = not cul and layout.model == "SGCER"
        if not editing:
            # IGNORE takes an exclamation mark for a comment in the first column only: the READ
            # has the line as it is. `Layout.read` leaves out what follows one in the tables
            # that are split into words.
            line = raw.rstrip("\r\n")
        if not editing and ident != identifier and not sorghum:
            if layout.cropgro and not cul and ident == "DFAULT" and default is None:
                default = (layout, line, index + 1)
            if layout.scanned and not line.startswith(" "):
                layout.scan(line, index + 1)
            continue
        record = layout.read(line, index + 1, editing)
        if sorghum:
            if record["coefficients"]["PLAM"] <= 0:
                raise ValueError(f"SGCER ecotype {ident} requires positive PLAM")
            if not editing and ident != identifier:
                continue
        if len(blocks) == 1 or not editing and not records:
            row = len(records)
            lookup[ident] = row
            records.append(record)
        else:
            # Unnamed ECO tables can list the same IDs in different orders.
            row = lookup.get(ident)
            if row is None or row in rows:
                raise ValueError(f"Unexpected ecotype {ident} on line {index + 1}.")
            for key, value in record["coefficients"].items():
                records[row]["coefficients"].setdefault(key, value)
        rows[row] = index
        if not editing and layout.named:
            break
    if not editing:
        if records:
            return records[0]
        if default:
            layout, line, number = default
            return layout.read(line, number, False)
        kind = "cultivar" if cul else "ecotype"
        raise KeyError(f"{kind} {identifier!r} not found in {path}")
    if not records or any(len(rows) != len(records) for _, rows in blocks):
        raise ValueError(f"Expected a complete {extension} table.")
    data = {
        "extension": extension,
        "named": layout.named,
        "codes": codes,
        "records": records,
        # The model that reads the table ("" if unknown), its cells that may be blank and
        # those that go in pairs: what an editor needs besides the codes
        "model": layout.model or ("CRGRO" if layout.cropgro else model),
        "optional": [code for code in codes if code in layout.optional],
        "pairs": [list(pair) for pair in layout.pairs],
    }
    return data, lines, blocks
