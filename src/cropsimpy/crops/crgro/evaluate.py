"""CROPGRO's simulated and measured values for Evaluate.OUT and OVERVIEW.OUT.

Fortran sources: Plant/CROPGRO/OPHARV.for (SEASEND), Utilities/READS.for (READA_Y4K,
READA_Dates and GETDESC) and the Evaluate.OUT record of OPSUM.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from os import PathLike
from pathlib import Path
from typing import Any

from cropsimpy.core.dates import expand_year, timdif, to_yrdoy
from cropsimpy.core.fortran import anint, nint, single
from cropsimpy.core.messages import info

from .state import State

# The first six measurements use dates in FileA and days after planting in the report.
_DATE_CODES = ("EDAT", "ADAT", "PD1T", "PDFT", "MDAT", "R8AT")
_ALIASES = {
    "R5AT": "PDFT",
    "PDFD": "PDFT",
    "BWAH": "BWAM",
    "HWAH": "HWAM",
    "CWAH": "CWAM",
    "HDAT": "R8AT",
}
# GETDESC takes a 50-character field from DATA.CDE, even for the longer descriptions.
_DESCRIPTIONS = {
    "EDAP": "Emergence day (dap)",
    "ADAP": "Anthesis day (dap)",
    "PD1P": "First pod day (dap)",
    "PDFP": "First seed day (dap)",
    "MDAP": "Physiological maturity day (dap)",
    "R8AP": "Harvest maturity day (dap)",
    "HWAM": "Yield at harvest maturity (kg [dm]/ha)",
    "EYLDH": "Economic Yield (ton/ha)",
    "LINTP": "Lint Percentage (%)",
    "PWAM": "Pod/Ear/Panicle weight at maturity (kg [dm]/ha)",
    "CWAA": "Tops weight at anthesis (kg [dm]/ha)",
    "CWAM": "Biomass at maturity (total crop minus roots) (kg[d",
    "BWAM": "By-product produced (stalk) at maturity (kg[dm]/ha",
    "H#AM": "Number at maturity (no/m2)",
    "HWUM": "Unit wt at maturity (g [dm]/unit)",
    "H#UM": "Number at maturity (no/unit)",
    "HIAM": "Harvest index at maturity",
    "THAM": "Threshing % at maturity",
    "LAIX": "Leaf area index, maximum",
    "L#SM": "Leaf number per stem at maturity",
    "CHTA": "Canopy height (m)",
    "CNAA": "Tops N at anthesis (kg/ha)",
    "CNAM": "Tops N at maturity (kg/ha)",
    "SNAM": "Stem N at maturity (kg/ha)",
    "GNAM": "Grain N at maturity (kg/ha)",
    "GN%M": "Grain N at maturity (%)",
    "GL%M": "Grain oil at maturity (%)",
}


def _parse_headers(line: str) -> list[tuple[str, int, int]]:
    """Return the headers of a line with their first and last columns (``PARSE_HEADERS``).

    Columns count from 1. A header starts two columns after the end of the one before it,
    whatever the blanks between them; the first one starts at the ``@``.
    """
    length = len(line.rstrip())
    if length <= 1:
        return []
    headers = []
    start = 1
    spaces = True
    for i in range(2, length + 1):
        char = line[i - 1]
        if char == "!":
            length = i - 1
            break
        if char == " ":
            if spaces:
                continue
            headers.append((line[start - 1 : i - 1], start, i - 1))
            start = i + 1
            spaces = True
        else:
            spaces = False
    headers.append((line[start - 1 : length], start, length))
    headers[0] = (line[1 : headers[0][2]], headers[0][1], headers[0][2])
    return [(text.strip().rstrip(". ").upper(), first, last) for text, first, last in headers]


def read_filea(path: str | PathLike[str]) -> list[dict[str, Any]]:
    """Read the first FileA table as text, preserving decimals and yearless dates.

    As ``READA_Y4K``: the values are taken in the columns of the headers of the first header
    line, from the column after the end of the header before to the column after the end of
    their own. A record may hold more values than the line has headers (UFMA8301.PNA): they
    are not read.
    """
    rows = []
    headers: list[tuple[str, int, int]] = []
    for line in Path(path).read_text(encoding="latin-1").splitlines():
        if line.startswith("@"):
            if not headers:
                headers = _parse_headers(line)
        elif headers and line.strip() and line[0] not in "!*$":
            row: dict[str, Any] = {}
            count = len(headers)
            for j, (name, first, last) in enumerate(headers, 1):
                if j == 1:
                    c1, c2 = first, headers[1][1] if count > 1 else last + 1
                elif j == count:
                    c1, c2 = headers[j - 2][2], last + 1
                else:
                    c1, c2 = headers[j - 2][2], headers[j][1]
                # The column before was TRNO: its value takes one more column.
                skip = 2 if j > 1 and headers[j - 2][0] == "TRNO" else 1
                row[name] = line[c1 + skip - 1 : c2 - 1][:12].rstrip()
                if name == "TRNO":
                    # '(2X,I4)' from the first column of the header
                    try:
                        row[name] = int(line[first + 1 : first + 5])
                    except ValueError:
                        row[name] = None
            if row.get("TRNO") is not None:
                rows.append(row)
    return rows


def _field(value: object) -> str:
    """Keep FileA text when supplied, including a trailing decimal point."""
    if value is None:
        return "-99"
    text = getattr(value, "text", None)
    if text is not None:
        return text
    if isinstance(value, date):
        return str(to_yrdoy(value))
    return str(value).removesuffix(".0") if isinstance(value, float) else str(value)


def _date(text: str, yrsim: int) -> int:
    """READA_Dates assigns a DOY on or before the simulation start to the next year."""
    idat = int(single(float(text.strip() or "0")))
    if 0 < idat < 1000:
        year, doy = divmod(yrsim, 1000)
        return (year + int(idat <= doy)) * 1000 + idat
    return expand_year(idat)


def _write(value: float, decimals: int | None = None) -> str:
    """OPHARV uses I8 and F8.d for the simulated values and measured dates."""
    text = str(int(value)) if decimals is None else f"{single(value):.{decimals}f}"
    return text.rjust(8) if len(text) <= 8 else "*" * 8


def economic_yield(s: State) -> tuple[float, str]:
    """Return the economic yield (EYLDH) and its text in Evaluate.OUT (OPHARV).

    Only cotton has one: its lint, in t/ha. The format follows the size of the value, and
    from 1000 on the value itself is rounded to tens or hundreds.
    """
    eyldh = -99.0
    if s.crop == "CO":
        eyldh = single(s.lintw / 100)  # From g/m2 to t/ha
    if eyldh < single(0.999):
        return eyldh, _write(eyldh, 3)
    if eyldh < 10.0:
        return eyldh, _write(eyldh, 2)
    if eyldh < 100.0:
        return eyldh, _write(eyldh, 1)
    if eyldh >= 1000.0:
        # ROUND(EYLDH, -1) below 10000, ROUND(EYLDH, -2) above
        factor = single(10.0 ** (-1 if eyldh < 10000.0 else -2))
        eyldh = single(anint(single(eyldh * factor)) / factor)
    return eyldh, _write(int(eyldh))


@dataclass
class Evaluation:
    """One-based arrays sent by OPHARV to OPVIEW and EvaluateDat."""

    olap: list[str]
    descrip: list[str]
    simulated: list[str]
    measured: list[str]

    def record(
        self, run: int, excode: str, trtnum: int, rotno: int, crop: str = "SB"
    ) -> dict[str, Any]:
        """Return the numeric record and its two fixed-width lines in Evaluate.OUT."""
        record: dict[str, Any] = {
            "RUN": run,
            "EXCODE": excode,
            "TN": trtnum,
            "RN": rotno,
            "CR": crop,
        }
        header = "@RUN EXCODE        TN RN CR"
        text = f"{run:4d} {excode:10.10}{trtnum:6d}{rotno:3d} {crop:2.2}"
        for i, code in enumerate(self.olap[1:], 1):
            for suffix, values in (("S", self.simulated), ("M", self.measured)):
                key = code + suffix
                field = values[i].strip()
                header += key.rjust(8)
                text += values[i]
                try:
                    record[key] = int(field) if field.lstrip("-").isdigit() else float(field)
                except ValueError:
                    record[key] = field
        record.update(HEADER=header, TEXT=text)
        return record


def evaluate(
    s: State,
    observed: Sequence[Mapping[str, Any]] = (),
    trtnum: int = 1,
    iplti: str = "R",
    isens: int = 0,
    note: bool = True,
) -> Evaluation:
    """Compare the final crop state with FileA for this treatment.

    Use `read_filea` for the original text of the measurement fields. Numeric rows
    and rows containing datetime.date objects are accepted too.
    """
    row = next((r for r in observed if r.get("TRNO") == trtnum), None)
    if row is None:
        if observed and note:
            # READA_Y4K reaches the end of a FileA that has no line for the treatment.
            info("READA ", [" Error in FILEA-Measured data not used"])
        row = {}
    x = {_ALIASES.get(k.upper(), k.upper()): _field(v)[:12] for k, v in row.items()}
    olap = ["", *_DESCRIPTIONS]
    descrip = ["", *_DESCRIPTIONS.values()]
    measured = [""]
    simulated = [""]
    dates = (s.yremrg, s.yrnr1, s.yrnr3, s.yrnr5, s.yrnr7, s.mdate)
    for code, stage in zip(_DATE_CODES, dates, strict=True):
        # The planting date of a crop that the automatic planting did not look at is -9999999:
        # only the emergence and the harvest maturity need a date after zero.
        planted = s.yrplt > 0 or code not in ("EDAT", "R8AT")
        idat = _date(x.get(code, "-99"), s.yrsim)
        day = -99
        if idat > 0 and s.yrplt > 0 and iplti == "R" and isens == 0:
            day = timdif(s.yrplt, idat)
        measured.append(_write(day))
        dap = timdif(s.yrplt, stage) if planted else -99
        simulated.append(_write(dap if dap > 0 else -99))

    for code in olap[7:]:
        # WRITE(Measured,'(A8)') TRIM(X): the first eight characters of the field as read,
        # with its leading blanks, right-justified if shorter.
        measured.append(x.get(code, "-99").rstrip()[:8].rjust(8))
    if s.crop != "CO":
        measured[9] = _write(-99)  # Percent lint is specific to cotton.

    threshold = single(1.0e-4)
    psdwt = s.sdwt / s.seedno if s.seedno > threshold else 0.0
    pspp = single(s.seedno / s.podno) if s.podno > threshold else 0.0
    hi = s.sdwt / s.topwt if s.topwt > threshold and s.sdwt >= threshold else 0.0
    thres = single(s.sdwt * 100.0) / s.podwt if s.podwt > single(0.1) else 0.0

    def kg_ha(value: float) -> str:
        return _write(nint(single(value * 10.0)))

    simulated += [
        kg_ha(s.sdwt),
        economic_yield(s)[1],
        _write(s.lintp, 1) if s.crop == "CO" else _write(-99),  # Percent lint
        kg_ha(s.podwt),
        kg_ha(s.canwaa),
        kg_ha(s.topwt),
        # BWAM rounds the by-product before conversion, unlike the other kg/ha fields.
        _write(nint(single(s.topwt - s.sdwt)) * 10),
        _write(nint(s.seedno)),
        _write(psdwt, 4),
        _write(pspp, 2),
        _write(hi, 3),
        _write(min(thres, 99.99), 2),
        _write(s.laimx, 2),
        _write(s.vstage, 2),
        _write(s.canht, 2),
        kg_ha(s.cannaa),
        kg_ha(s.wtncan),
        kg_ha(s.wtnst),
        kg_ha(s.wtnsd),
        _write(s.pcnsd, 2),
        _write(s.pclsd, 2),
    ]
    return Evaluation(olap, descrip, simulated, measured)
