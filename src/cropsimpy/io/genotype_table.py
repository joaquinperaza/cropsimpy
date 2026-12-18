"""Shared .CUL and .ECO reader and source positions for lossless cell edits.

IPVAR, IPPHENOL (3100), IPCANOPY, IPDMND, IPPODS, IPPLNT and LTGROW
assign CROPGRO coefficients by position. Header names are not a field map.
"""

import math
import re
from dataclasses import dataclass
from pathlib import Path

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


def is_cropgro(path, lines):
    """Recognize the model even when the user renames a DSSAT catalog."""
    title = next((line for line in lines if line.startswith("*")), "")
    return "CRGRO" in title.upper() or Path(path).stem.upper()[2:5] == "GRO"


def real(field: str, decimals: int = 0) -> float:
    """Fortran Fw.d input ignores blanks and implies d decimals without a point."""
    value = float(field.replace(" ", "") or "0")
    return value if "." in field else value / 10**decimals


@dataclass
class Layout:
    """Source slices include only the characters that the model actually reads."""

    labels: dict[str, slice]
    fields: dict[str, slice]
    separated: bool
    cropgro: bool

    @property
    def named(self):
        return "name" in self.labels

    @classmethod
    def from_header(cls, header, cul, cropgro, number, editing):
        if header[0] != ("@VAR#" if cul else "@ECO#") or (cul and header[3:4] != ["ECO#"]):
            raise ValueError(f"Unexpected genotype header on line {number}.")
        named = cul or (len(header) > 1 and header[1].startswith("ECONAME"))
        columns = header[4 if cul else 2 if named else 1 :]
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
        return cls(labels, fields, not named or (cul and not cropgro), cropgro)

    def read(self, line, number, editing):
        record = {"name": "", "expno": "", "eco": ""}
        record.update({key: line[span].strip() for key, span in self.labels.items()})
        if editing:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,6}", record["id"]) or line[6:7] != " ":
                raise ValueError(f"Check the ID on line {number}.")
            if line[next(reversed(self.fields.values())).stop :].strip():
                raise ValueError(f"Extra genotype values on line {number}.")
        cells = [line[span].strip() for span in self.fields.values()]
        if self.separated:
            # The model splits on blanks. An editor also needs an unambiguous slot
            # for each token, otherwise a cell patch could overwrite its neighbor.
            tokens = line[next(iter(self.fields.values())).start :].split()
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


def genotype_table(text, extension, path="", *, identifier=None):
    """Read a single SDK entry or all editable entries with their original line numbers.

    A lookup decodes only the requested record. For editing, require an unambiguous
    header and complete, aligned tables before exposing source positions.
    """
    lines = text.removeprefix("\ufeff").partition("\x1a")[0].splitlines(keepends=True)
    cul = extension == "CUL"
    cropgro = is_cropgro(path, lines)
    editing = identifier is None
    records, codes, blocks, lookup = [], [], [], {}
    layout = None
    default = None
    for index, raw in enumerate(lines):
        line = raw.split("!", 1)[0].rstrip("\r\n")
        if not line.strip() or line.startswith(("*", "$")):
            continue
        if line.startswith("@"):
            new = Layout.from_header(line.split(), cul, cropgro, index + 1, editing)
            if new == layout:
                continue  # repeated page header
            layout = new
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
        if (cropgro or layout and layout.cropgro) and line.startswith(" "):
            continue  # IPPHENOL skips column guides such as the one in SRGRO048.ECO.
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
        if not editing and ident != identifier:
            if layout.cropgro and not cul and ident == "DFAULT" and default is None:
                default = (layout, line, index + 1)
            continue
        record = layout.read(line, index + 1, editing)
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
    data = {"extension": extension, "named": layout.named, "codes": codes, "records": records}
    return data, lines, blocks
