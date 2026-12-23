"""End-of-season results of a crop model, as DSSAT writes them to ``Summary.OUT``.

A line of ``Summary.OUT`` starts with the identifiers of the run and its site (`SITE_CODES`:
the run, the treatment, the experiment, the field, the weather station, the soil and the
coordinates), which `Summary.site` holds, and goes on with the results of the season, which
`Summary.values` holds. ``OPSUM`` takes the coordinates from the field of the experiment, or
from the weather file or the climate file when the field has none (`SiteData`); `site_text`
writes the identifiers and the site as the line of ``Summary.OUT`` starts.

``OPSUM`` also writes ``Evaluate.OUT``, the simulated and measured values that the crop model
sent (but for the CROPSIM models, which write it themselves), and ``EnvSum.OUT``, the
emissions of the season and the environment and stresses of each phase of the crop that
``OPSTRESS`` summed (but for the models that do not use ``OPSTRESS``, CROPSIM among them, and
for a fallow). `evaluate_record` and `env_summary_record` give the line of a run of those
files, by their header codes; `evaluate_text` and `env_summary_text` write the files of one
run.

Fortran source: ``Utilities/OPSUM.for`` (the columns of the file and their defaults;
``PrintText``, ``PrintTxtNeg``, ``PrintFlex``; ``Evaluate.OUT`` and ``EnvSum.OUT``), and for
the site: ``InputModule/ipexp.for`` (``IPFLD``), ``Weather/IPWTH_alt.for`` (``IPWTH``),
``Weather/WGEN.for`` (``WGENIN``, ``SIMMIN``) and ``Weather/weathr.for`` (``WYEAR``).
"""

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from math import isnan
from typing import Any

from cropsimpy.core.fortran import f_fmt, fit, i_fmt, nint, single
from cropsimpy.core.overview import file_stamp

# The identifiers and the site of the run, the first columns of a line of Summary.OUT
SITE_CODES = [
    "RUNNO",
    "TRNO",
    "R#",
    "O#",
    "P#",
    "CR",
    "MODEL",
    "EXNAME",
    "TNAM",
    "FNAM",
    "WSTA",
    "WYEAR",
    "SOIL_ID",
    "XLAT",
    "LONG",
    "ELEV",
]


# The columns that the modules send to OPSUM at the end of a season (the labels of SUMVALS,
# but the coordinates and the elevation, which are sent when the run starts)
SUMVALS_AT_SEASEND = frozenset({
    "EDAT", "ADAT", "MDAT", "DWAP", "CWAM", "HWAM", "HWAH", "BWAH", "HWUM", "H#AM", "H#UM", "NFXM",
    "NUCM", "CNAM", "GNAM", "PWAM", "LAIX", "HIAM", "FCWAM", "FHWAM", "HWAHF", "FBWAH", "FPWAM",
    "IR#M", "IRCM", "ETCM", "EPCM", "ESCM", "PRCM", "ROCM", "DRCM", "SWXM", "NI#M", "NICM", "NLCM",
    "NIAM", "NMINC", "RECM", "OCTAM", "OCAM", "ONTAM", "ONAM", "OPTAM", "OPAM", "PI#M", "PICM",
    "PUPC", "SPAM", "KI#M", "KICM", "KUPC", "SKAM", "DMPPM", "DMPEM", "DMPTM", "DMPIM", "DPNAM",
    "DPNUM", "YPPM", "YPEM", "YPTM", "YPIM", "YPNAM", "YPNUM", "NDCH", "TMINA", "TMAXA", "SRADA",
    "DAYLA", "CO2A", "PRCP", "ETCP", "ESCP", "EPCP", "N2OEM", "CO2EM", "CH4EM", "TCEQM", "CRST",
    "EYLDH",
})  # fmt: skip


def aborted(summary: "Summary") -> None:
    """Leave as missing what a run that ended with an error code sent to OPSUM (``SUMVALS``).

    "Simulation terminated abnormally, computed values are meaningless": every value that a
    module sends at the end of such a season is stored as -99. The start of the simulation,
    the planting date of the management and the last day of the season, which OPSUM has from
    LAND, stay, and so do the days after planting that cropsimpy adds to the dates.
    """
    values = summary.values
    for code in values:
        if code in SUMVALS_AT_SEASEND:
            values[code] = -99 if isinstance(values[code], int) else -99.0
    for code in ("EDAP", "ADAP", "MDAP"):
        if code in values:
            values[code] = -99


@dataclass
class Summary:
    """End-of-season results, named with the codes of DSSAT's ``Summary.OUT``.

    It reads like a dictionary: `summary["HWAM"]`, `summary.get("NUCM")`, `"ADAT" in summary`,
    `summary.items()`. Dates (``PDAT``, ``ADAT``, ``MDAT``...) are ``YRDOY`` integers, as in
    DSSAT's file; `cropsimpy.core.dates.from_yrdoy` turns one into a `datetime.date`.

    The identifiers and the site of the run (`SITE_CODES`) are in `site`, the results of the
    season in `values`; the dictionary reads both, the site first, in the order of the file.
    The numbers of the run (``RUNNO``, ``TRNO``, ``R#``, ``O#``, ``P#``) and the weather year
    (``WYEAR``) are integers. The others are text: the coordinates and the elevation
    (``XLAT``, ``LONG``, ``ELEV``) are the text that DSSAT copies from the experiment file,
    the weather file or the climate file (``"37.18"``, ``"209."``; ``"-99"`` when missing),
    which `float` reads.

    Examples:
        Where a season was simulated, and what it yielded.

        ```pyrun
        from cropsimpy.core.simulation import simulate
        from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
        from cropsimpy.management import Experiment
        from cropsimpy.soil import Soil
        from cropsimpy.weather import Weather

        TREATMENT = 3

        cultivar = Cultivar.from_cul("WHCER048.CUL", "IB0488")
        summary = simulate(
            Experiment.from_filex("KSAS8101.WHX"),
            TREATMENT,
            weather=Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH"),
            soil=Soil.from_sol("SOIL.SOL", "IBWH980018"),
            cultivar=cultivar,
            ecotype=Ecotype.from_eco("WHCER048.ECO", cultivar.eco),
            species=Species.from_spe("WHCER048.SPE"),
        ).summary
        print(f"{summary['TNAM']} ({summary['CR']}, {summary['MODEL']})")
        print(f"Weather {summary['WSTA']}, latitude {float(summary['XLAT'])}")
        print(f"Grain yield {summary['HWAM']:.0f} kg/ha")
        ```
    """

    values: dict[str, float] = field(default_factory=dict)
    site: dict[str, Any] = field(default_factory=dict)  # the identifiers and the site of the run

    def __getitem__(self, code: str) -> Any:
        if code in self.values:
            return self.values[code]
        return self.site[code]

    def __contains__(self, code: object) -> bool:
        return code in self.values or code in self.site

    def __iter__(self) -> Iterator[str]:
        return iter(self._all())

    def __len__(self) -> int:
        return len(self._all())

    def get(self, code: str, default: Any = None) -> Any:
        """Return the value of a code, or `default` if the model does not report it."""
        if code in self.values:
            return self.values[code]
        return self.site.get(code, default)

    def keys(self):
        return self._all().keys()

    def items(self):
        return self._all().items()

    def _all(self) -> dict[str, Any]:
        return self.site | self.values


class SiteData:
    """The site of a run as ``OPSUM`` finds it: the coordinates and the elevation.

    ``OPSUM`` writes the latitude, the longitude and the elevation that the modules put in
    ``ModuleData`` as text. The input module puts those of the field of the experiment
    (``IPFLD``) if the coordinates are valid (a latitude within 90 degrees, a longitude within
    180, not both zero), and the elevation if it is above -99 (and, without valid
    coordinates, not zero); ``-99`` otherwise. When the season starts, the weather module puts
    those of the station header of the weather file it read (``IPWTH``, under the same rules)
    or of the climate file of the generator (``WGENIN``, ``SIMMIN``: written ``F9.4`` and
    ``F6.0``) for what the field did not give. The values stay from one run to the next of a
    session: the input module puts the field's again in every run but those of a sequence
    after the first, which keep them.

    The text is that of the experiment file (as its reader kept it, `read_filex`) and of the
    weather file (`read_wth`); for objects built in Python, or changed after they were read,
    the number is written in its shortest form.
    """

    def __init__(self) -> None:
        # The text put in ModuleData (FIELD CYCRD, CXCRD, CELEV), without its blanks
        self.cycrd = self.cxcrd = self.celev = ""
        # What the input module and the weather module sent OPSUM (SUMDAT YCRD, XCRD, ELEV)
        self.ycrd = -99.0
        self.xcrd = -999.0
        self.elev = -99.0
        # The station header that IPWTH read last (its SAVEd XLAT, XLONG, XELEV, CYCRD...)
        self.station: tuple[float, float, float, str, str, str] | None = None
        self.fldnam = ""  # Field identifier (FLDNAM)
        self.slno = ""  # Soil identifier (SLNO)
        self.wsta = ""  # Weather station: the weather file of the season (WSTA)

    def ipfld(self, field_: Any) -> None:
        """Put the field's coordinates and elevation, and its identifiers (``IPFLD``)."""
        if field_ is None:
            field_ = _NO_FIELD
        self.fldnam = (field_.id_field or "")[:8]
        self.slno = (field_.id_soil or "")[:10]
        texts = field_.__dict__.get("_text", {})
        xcrd, cxcrd = _value_text(field_.xcrd, texts.get("xcrd"))
        ycrd, cycrd = _value_text(field_.ycrd, texts.get("ycrd"))
        elev, celev = _value_text(field_.elev, texts.get("elev"))
        if (
            -90.0 <= ycrd <= 90.0
            and -180.0 <= xcrd <= 180.0
            and cycrd
            and cxcrd
            and (abs(ycrd) > 1.0e-15 or abs(xcrd) > 1.0e-15)
        ):
            self.cycrd, self.cxcrd, self.ycrd, self.xcrd = cycrd, cxcrd, ycrd, xcrd
            ckelev = True
        else:
            self.cycrd, self.cxcrd, self.ycrd, self.xcrd = "-99", "-99", -99.0, -999.0
            ckelev = False
        # Check elevation (CKELEV) based on latitude and longitude
        if elev > -99.0 and celev and (ckelev or abs(elev) > 1.0e-15):
            self.celev, self.elev = celev, elev
        else:
            self.celev, self.elev = "-99", -99.0

    def season(self, weathr: Any, lastfilew: Any, control: Any, field_wsta: str | None) -> None:
        """What the weather module puts when a season starts, and the station of the season.

        ``weathr`` is the weather module (`cropsimpy.weather.weathr.Weathr`) after its
        ``SEASINIT``, ``lastfilew`` the file it had read last before it. With weather read
        from a file, ``IPWTH`` reads the station header of a file it opens (all but the runs
        of a sequence after the first, in which it returns at once); with generated weather,
        ``WGENIN`` (or ``SIMMIN``) reads the climate file every season. ``OPSUM`` takes the
        station of the season (``WSTA``): the name of the weather file, or of the climate
        file. For weather that was not read from a file, the name that the input module gives
        the file (``MAKEFILEW``), from the station of the field (``field_wsta``).
        """
        mewth = weathr.mewth
        if mewth in ("M", "G"):
            if control.rnmode not in ("F", "Q") or control.run == 1:
                if weathr.lastfilew is not lastfilew:
                    self.read_station(weathr.weather, weathr.current)
                self.ipwth()
        elif mewth in ("S", "W"):
            self.wgenin(weathr.climate)
        wsta = weathr.wsta
        if not wsta:
            code = (field_wsta or "").strip()
            if mewth in ("S", "W"):
                wsta = f"{code[:4]}.CLI"
            elif len(code) > 4:
                wsta = code[:8]
            else:
                wsta = f"{code[:4]}{control.yrsim // 1000 % 100:02d}01"
        self.wsta = wsta[:8]

    def columns(
        self, control: Any, trt: Any, crop: str, model: str, exname: str, wyear: int
    ) -> dict[str, Any]:
        """Return the identifiers and the site of a run, by their codes (`SITE_CODES`).

        ``trt`` is the line of the treatment (or of the component of a rotation), ``model``
        the crop model of the run (``CSCER048``), ``exname`` the experiment and ``wyear`` the
        year of the weather of the season (``WYEAR`` of ``WEATHR``: that of the start of the
        simulation, or of the member of the ensemble in a forecast).
        """
        return {
            "RUNNO": control.run,
            "TRNO": trt.n,
            "R#": trt.r,
            "O#": trt.o,
            "P#": control.repno,
            "CR": crop,
            "MODEL": model[:8],
            "EXNAME": exname[:8],
            "TNAM": (trt.tname or "")[:25].rstrip(),
            "FNAM": self.fldnam,
            "WSTA": self.wsta,
            "WYEAR": wyear,
            "SOIL_ID": self.slno,
            "XLAT": self.cycrd,
            "LONG": self.cxcrd,
            "ELEV": self.celev,
        }

    def read_station(self, weather: Any, source: Any) -> None:
        """Keep the station header that ``IPWTH`` reads when it opens a weather file.

        ``source`` is the file (`cropsimpy.weather.weather.WeatherSource`), or ``None`` for
        weather that was not read from a file, whose numbers stand for the text.
        """
        texts = source.__dict__.get("_station_text") if source is not None else None
        if texts is None:
            elev = weather.elev if weather.elev is not None else -99.0
            self.station = (
                weather.lat,
                weather.long,
                elev,
                _short(weather.lat),
                _short(weather.long),
                _short(elev) if weather.elev is not None else "",
            )
            return
        old = self.station
        xlat, cycrd = _station_field(texts.get("lat"), old[3] if old else "")
        xlong, cxcrd = _station_field(texts.get("long"), old[4] if old else "")
        xelev, celev = _station_field(texts.get("elev"), old[5] if old else "")
        if isnan(xlat):  # IPWTH takes zero (and warns)
            xlat = 0.0
        if isnan(xlong):
            xlong = -99.0
        if isnan(xelev):
            xelev = -99.0
        self.station = (xlat, xlong, xelev, cycrd, cxcrd, celev)

    def ipwth(self) -> None:
        """Put the coordinates of the station header that the field did not give (``IPWTH``)."""
        if self.station is not None:
            self._from_weather(*self.station)

    def wgenin(self, climate: Any) -> None:
        """Put the coordinates of the climate file that the field did not give (``WGENIN``)."""
        xlat = single(climate.lat)
        xlong = single(climate.long)
        elev = single(climate.elev) if climate.elev is not None else -99.0
        self._from_weather(
            xlat, xlong, elev, f_fmt(xlat, 9, 4).strip(), f_fmt(xlong, 9, 4).strip(),
            f_fmt(elev, 6, 0).strip(),
        )  # fmt: skip

    def _from_weather(
        self, xlat: float, xlong: float, xelev: float, cycrd: str, cxcrd: str, celev: str
    ) -> None:
        # Check if LAT and LONG are correct in FileX
        if self.ycrd <= -99.0 or self.xcrd <= -999.0:
            if (
                -90.0 <= xlat <= 90.0
                and -180.0 <= xlong <= 180.0
                and cycrd
                and cxcrd
                and (abs(xlat) > 1.0e-15 or abs(xlong) > 1.0e-15)
            ):
                self.cycrd, self.cxcrd, self.ycrd, self.xcrd = cycrd, cxcrd, xlat, xlong
            else:
                self.cycrd, self.cxcrd, self.ycrd, self.xcrd = "-99", "-99", -99.0, -999.0
        # Check if ELEV are correct in FileX
        if self.elev <= -99.0:
            if xelev > -99.0 and celev:
                self.celev, self.elev = celev, xelev
            else:
                self.celev, self.elev = "-99", -99.0


@dataclass
class _NoField:
    id_field: str | None = None
    id_soil: str | None = None
    xcrd: float | None = None
    ycrd: float | None = None
    elev: float | None = None


_NO_FIELD = _NoField()


def _short(value: float) -> str:
    """The shortest text of a number: ``37.18``, ``226``."""
    if value == int(value):
        return str(int(value))
    return repr(value)


def _value_text(value: float | None, text: str | None) -> tuple[float, str]:
    """A value of the field (-99 if missing) and its text, as the experiment file gave it."""
    if value is None:
        return -99.0, ""
    if text:
        try:
            if float(text) == value:
                return value, text
        except ValueError:
            pass
    return value, _short(value)


def _station_field(column: str | None, old: str) -> tuple[float, str]:
    """A field of the station header and its text, as ``IPWTH`` reads them.

    It reads a field only when the first ten characters of its columns are not blank: then
    the number (-99 if the text is not one) and the first word of the text (list-directed
    ``READ`` of a ``CHARACTER*15``). A field it does not read keeps the text of the header it
    read before, and the value -99.
    """
    if column is None or not column[:10].strip():
        return -99.0, old
    word = column.replace(",", " ").replace("/", " ").split()[0]
    try:
        value = float(word)
    except ValueError:
        value = -99.0
    return value, word[:15]


def site_text(summary: Summary) -> str:
    """Return the identifiers and the site of a run as a line of ``Summary.OUT`` starts.

    Format ``500`` of ``OPSUM``: the numbers of the run, the crop, the model, the experiment,
    the treatment, the field, the weather station and its year, the soil, and the coordinates
    and the elevation right-justified.
    """
    s = summary.site
    return (
        f"{i_fmt(s['RUNNO'], 9)} {i_fmt(s['TRNO'], 6)}{i_fmt(s['R#'], 3)}{i_fmt(s['O#'], 3)}"
        f"{i_fmt(s['P#'], 3)} {fit(s['CR'], 2)} {fit(s['MODEL'], 8)} {fit(s['EXNAME'], 8)}"
        f" {fit(s['TNAM'], 25)} {fit(s['FNAM'], 8)} {fit(s['WSTA'], 8)} {i_fmt(s['WYEAR'], 5)}"
        f" {fit(s['SOIL_ID'], 10)}  {fit(s['XLAT'], 15).strip().rjust(15)}"
        f" {fit(s['LONG'], 15).strip().rjust(15)} {fit(s['ELEV'], 9).strip().rjust(9)}"
    )


# The values of a line of Summary.OUT, from the dates on, in the order of the file (OPSUM). The
# methane emitted (CH4EM, after CO2EM) is left out: the methane module is not ported.
OPSUM_CODES = [
    "SDAT",
    "PDAT",
    "EDAT",
    "ADAT",
    "MDAT",
    "HDAT",
    "HYEAR",
    "DWAP",
    "CWAM",
    "HWAM",
    "HWAH",
    "BWAH",
    "PWAM",
    "HWUM",
    "H#AM",
    "H#UM",
    "HIAM",
    "LAIX",
    "EYLDH",
    "FCWAM",
    "FHWAM",
    "HWAHF",
    "FBWAH",
    "FPWAM",
    "IR#M",
    "IRCM",
    "PRCM",
    "ETCM",
    "EPCM",
    "ESCM",
    "ROCM",
    "DRCM",
    "SWXM",
    "NI#M",
    "NICM",
    "NFXM",
    "NUCM",
    "NLCM",
    "NIAM",
    "NMINC",
    "CNAM",
    "GNAM",
    "N2OEM",
    "PI#M",
    "PICM",
    "PUPC",
    "SPAM",
    "KI#M",
    "KICM",
    "KUPC",
    "SKAM",
    "RECM",
    "ONTAM",
    "ONAM",
    "OPTAM",
    "OPAM",
    "OCTAM",
    "OCAM",
    "CO2EM",
    "DMPPM",
    "DMPEM",
    "DMPTM",
    "DMPIM",
    "YPPM",
    "YPEM",
    "YPTM",
    "YPIM",
    "DPNAM",
    "DPNUM",
    "YPNAM",
    "YPNUM",
    "NDCH",
    "TMAXA",
    "TMINA",
    "SRADA",
    "DAYLA",
    "CO2A",
    "PRCP",
    "ETCP",
    "ESCP",
    "EPCP",
    "CRST",
]


def with_defaults(summary: Summary) -> Summary:
    """Give the values of Summary.OUT that no module sent the default of ``OPSUM``: -99.

    The by-product harvested defaults to -9.9, which OPSUM prints times 10.
    """
    values = summary.values
    for code in OPSUM_CODES:
        values.setdefault(code, -99.0)
    # OPSUM writes these values with PrintText, which prints -99 for a value that is not
    # positive (a crop that made no grain has a productivity of 0, printed -99) ...
    for code in _PRINT_TEXT:
        if values[code] <= 0.0:
            values[code] = -99.0
    # ... and these with PrintFlex, which prints -99 for a negative value.
    for code in ("N2OEM", "CH4EM"):
        if code in values and values[code] < -0.00001:
            values[code] = -99.0
    return summary


# The values of Summary.OUT that OPSUM writes with PrintText
_PRINT_TEXT = (
    "DMPPM", "DMPEM", "DMPTM", "DMPIM", "YPPM", "YPEM", "YPTM", "YPIM",
    "DPNAM", "DPNUM", "YPNAM", "YPNUM", "SRADA", "DAYLA", "CO2A", "PRCP", "ETCP", "ESCP", "EPCP",
)  # fmt: skip


# ----------------------------------------------------------------------------------------------
# Evaluate.OUT and EnvSum.OUT, which OPSUM also writes


def print_text(value: float, width: int, decimals: int) -> str:
    """Write a value that is missing when it is not positive (``PrintText`` of ``OPSUM``)."""
    if value > 0.0:
        return f_fmt(value, width, decimals)
    return " " * (width - 3) + "-99"


def print_txt_neg(value: float, width: int, decimals: int) -> str:
    """Write a value that may be negative, -99 when it is -99 exactly (``PrintTxtNeg``)."""
    if abs(value + 99.0) < 1.0e-6:
        return i_fmt(nint(value), width)
    return f_fmt(value, width, decimals)


def print_flex(value: float, width: int) -> str:
    """Write a value with more decimals the smaller it is (``PrintFlex`` of ``OPSUM``)."""
    if value < -0.00001:
        return "    -99"
    if value < 1:
        return print_txt_neg(value, width, 3)
    if value < 10:
        return print_txt_neg(value, width, 2)
    if value < 100:
        return print_txt_neg(value, width, 1)
    return print_txt_neg(value, width, 0)


def _shown(value: float) -> float:
    """The value that ``PrintText`` writes: -99 for a value that is not positive."""
    return value if value > 0.0 else -99.0


def _flexible(value: float) -> float:
    """The value that ``PrintFlex`` writes: -99 for a negative value."""
    return -99.0 if value < -0.00001 else value


def _number(text: str) -> float | int | str:
    """Return the number that a field of a report holds (an integer if it has no point)."""
    text = text.strip()
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        return text


def evaluate_record(
    run: int,
    excode: str,
    trtnum: int,
    rotno: int,
    crop: str,
    olap: list[str],
    simulated: list[str],
    measured: list[str],
    errcode: int = 0,
    header: bool = True,
    csv: bool = False,
) -> dict:
    """Return the line of ``Evaluate.OUT`` of a run, by its header codes (``OPSUM``).

    ``olap``, ``simulated`` and ``measured`` hold, from index 1, the headings and the values
    (as text) that the crop model sent (``EvaluateDat``). The values are numbers, as the file
    writes them; ``HEADER`` holds the header line of the file, or ``None`` when ``OPSUM``
    writes none (a fallow, ``header`` false). ``TEXT`` is the line as ``OPSUM`` writes it.

    With ``csv``, the record also holds what ``evaluate.csv`` needs (``CsvOutEvOpsum``): the
    crop group (``CG``, the last two characters of the experiment code, which the text file
    writes as part of ``EXCODE`` and the comma-separated file in a column of its own) and the
    headings of the values (``OLAP``).
    """
    if errcode > 0:
        # A simulation aborted: the simulated values are missing.
        simulated = [""] + ["     -99"] * (len(simulated) - 1)
    record: dict = {"RUN": run, "EXCODE": excode, "TN": trtnum, "RN": rotno, "CR": crop}
    names = []
    for i in range(1, len(olap)):
        code = olap[i].strip()
        names += [code.rjust(6) + "S", code.rjust(6) + "M"]
        record[f"{code}S"] = _number(simulated[i])
        record[f"{code}M"] = _number(measured[i])
    record["HEADER"] = (
        "@RUN EXCODE        TN RN CR" + "".join(" " + name for name in names) if header else None
    )
    record["TEXT"] = (
        f"{i_fmt(run, 4)} {fit(excode, 10)}{i_fmt(trtnum, 6)}{i_fmt(rotno, 3)} {fit(crop, 2)}"
        + "".join(fit(simulated[i], 8) + fit(measured[i], 8) for i in range(1, len(olap)))
    )
    if csv:
        record["CG"] = fit(excode, 10)[8:10]
        record["OLAP"] = [olap[i].strip() for i in range(1, len(olap))]
    return record


def evaluate_text(record: dict, ename: str, now: datetime) -> str:
    """Return ``Evaluate.OUT`` for one run (a new file), as ``OPSUM`` writes it."""
    excode = record["EXCODE"]
    lines = [f"*EVALUATION : {fit(excode, 10)} {fit(ename, 60)} {file_stamp(now)}"]
    if record["HEADER"] is not None:
        lines += ["", record["HEADER"]]
    lines.append(record["TEXT"])
    return "\n".join(lines) + "\n"


def env_summary_record(
    run: int,
    trtnum: int,
    rotno: int,
    rotopt: int,
    repno: int,
    crop: str,
    model: str,
    exname: str,
    hdat: int,
    summary: Summary,
    env: dict,
    raw: bool = False,
) -> dict:
    """Return the line of ``EnvSum.OUT`` of a run, by its header codes (``OPSUM``).

    ``summary`` holds the emissions of the season (``N2OEM``, ``CO2EM``, ``CH4EM``,
    ``TCEQM``) and ``env`` the environment of each phase (`cropsimpy.crops.opstress.OpStress`).
    Values are those the file writes: -99 where ``OPSUM`` writes a missing value. ``Phase0``
    to ``Phase5`` hold the names of the phases (the columns of ``EnvSum.csv``), and ``TEXT``
    the line as ``OPSUM`` writes it.

    With ``raw``, ``RAW`` also holds the values as ``EnvSum.csv`` writes them
    (``CsvOutEnvSum``): as the modules sent them, also those that the text file writes as -99
    (a value that is not positive), for the season and the five phases of ``ESData``.
    """
    n2oem = summary.get("N2OEM", -99.0)
    co2em = summary.get("CO2EM", -99.0)
    ch4em = summary.get("CH4EM", -99.0)
    tceqm = summary.get("TCEQM", -99.0)
    record: dict = {
        "RUNNO": run,
        "TRNO": trtnum,
        "R#": rotno,
        "O#": rotopt,
        "P#": repno,
        "CR": crop,
        "MODEL": model,
        "EXNAME": exname,
        "HDAT": hdat,
        "N2OEM": _flexible(n2oem),
        "CO2EM": co2em,
        "CH4EM": _flexible(ch4em),
        "TCEQM": tceqm,
        "NDCH": env["ndch"][0],
        "DAYLA": _shown(env["dayla"][0]),
        "CO2A": _shown(env["co2a"][0]),
        "TMINA": env["tmina"][0],
        "TAVGA": env["tavga"][0],
        "TMAXA": env["tmaxa"][0],
        "SRADA": _shown(env["srada"][0]),
        "PRCP": _shown(env["prcp"][0]),
        "PETP": _shown(env["petp"][0]),
        "ETCP": _shown(env["etcp"][0]),
        "ESCP": _shown(env["escp"][0]),
        "EPCP": _shown(env["epcp"][0]),
        "WSGA": env["wsga"][0],
        "NSTA": env["nsta"][0],
    }
    text = (
        f"{i_fmt(run, 9)} {i_fmt(trtnum, 6)}{i_fmt(rotno, 3)}{i_fmt(rotopt, 3)}{i_fmt(repno, 3)}"
        f" {fit(crop, 2)} {fit(model, 8)} {fit(exname, 8)}{i_fmt(hdat, 8)}"
        f"{print_flex(n2oem, 7)}{print_txt_neg(co2em, 7, 0)}{print_flex(ch4em, 7)}"
        f"{print_txt_neg(tceqm, 7, 0)}{i_fmt(env['ndch'][0], 7)}"
        f"{print_text(env['dayla'][0], 7, 1)}{print_text(env['co2a'][0], 7, 1)}"
        f"{print_txt_neg(env['tmina'][0], 7, 1)}{print_txt_neg(env['tavga'][0], 7, 1)}"
        f"{print_txt_neg(env['tmaxa'][0], 7, 1)}"
        + "".join(print_text(env[name][0], 7, 1) for name in ("srada", "prcp", "petp"))
        + "".join(print_text(env[name][0], 7, 1) for name in ("etcp", "escp", "epcp"))
        + f"{f_fmt(env['wsga'][0], 7, 2)}{f_fmt(env['nsta'][0], 7, 2)}"
    )
    count = env["phasecount"]
    for i in range(1, count + 1):
        record[f"NDCH{i}"] = env["ndch"][i]
        for code, name in _PHASE_COLUMNS:
            record[f"{code}{i}"] = _shown(env[name][i])
        record[f"WSGA{i}"] = env["wsga"][i]
        record[f"NSTA{i}"] = env["nsta"][i]
        text = text + i_fmt(env["ndch"][i], 7)
        text = text + "".join(print_text(env[name][i], 7, 1) for _, name in _PHASE_COLUMNS)
        text = text + f_fmt(env["wsga"][i], 7, 2) + f_fmt(env["nsta"][i], 7, 2)
    for i in range(count + 1 if count > 0 else 0):
        record[f"Phase{i}"] = env["phasename"][i]
    record["TEXT"] = text
    if raw:
        # ESData has MaxStag + 1 values of each, -99 (and blank names) where no phase is
        stages = MAXSTAG + 1
        values: dict[str, Any] = {"N2OEM": n2oem, "CO2EM": co2em, "CH4EM": ch4em, "TCEQM": tceqm}
        for name in ("ndch", "dayla", "co2a", "tmina", "tavga", "tmaxa", "srada", "prcp", "petp",
                     "etcp", "escp", "epcp", "wsga", "nsta"):  # fmt: skip
            series = list(env[name][:stages])
            missing = -99 if name == "ndch" else -99.0
            values[name.upper()] = series + [missing] * (stages - len(series))
        names = list(env["phasename"][:stages])
        values["PHASENAME"] = names + [""] * (stages - len(names))
        record["RAW"] = values
    return record


MAXSTAG = 5  # The phases of the environmental summary (MaxStag of ModuleDefs.for)


_PHASE_COLUMNS = (
    ("TMIN", "tmina"),
    ("TAVG", "tavga"),
    ("TMAX", "tmaxa"),
    ("SRAD", "srada"),
    ("PRCP", "prcp"),
    ("PETP", "petp"),
    ("ETCP", "etcp"),
    ("ESCP", "escp"),
    ("EPCP", "epcp"),
)


def env_summary_text(record: dict, now: datetime) -> str:
    """Return ``EnvSum.OUT`` for one run (a new file), as ``OPSUM`` writes it.

    ``record`` is the line of the run (`env_summary_record`); ``now`` the date of the run.
    """
    names = [record[f"Phase{i}"] for i in range(10) if f"Phase{i}" in record]
    count = len(names) - 1
    head = (
        "!IDENTIFIERS..........................................  GHG Emissions (kg/ha) ....   "
        "Planting to Harvest ..................................."
        "........................................  "
    )
    for i in range(1, count + 1):
        head = head + f"Phase {i % 10}: {fit(names[i], 23)}{'.' * 50}  "
    columns = (
        "@   RUNNO   TRNO R# O# P# CR MODEL... EXNAME..    HDAT  N2OEM  CO2EM  CH4EM  TCEQM"
        "   NDCH  DAYLA   CO2A  TMINA  TAVGA  TMAXA  SRADA   PRCP   PETP   ETCP   ESCP   EPCP"
        "   WSGA   NSTA"
    )
    for i in range(1, count + 1):
        columns = columns + "".join(
            f"{name}{i % 10}"
            for name in (
                "  NDCH", "  TMIN", "  TAVG", "  TMAX", "  SRAD", "  PRCP", "  PETP", "  ETCP",
                "  ESCP", "  EPCP", "  WSGA", "  NSTA",
            )
        )  # fmt: skip
    lines = [
        f"*Environmental Summary: {file_stamp(now)}",
        "",
        f"!{'':84s}SEASONAL ENVIRONMENTAL DATA",
    ]
    lines.append(head)
    if count > 0:
        lines += [columns, record["TEXT"]]
    else:
        # Without phases the header line is not ended: the line of the run follows it.
        lines.append(columns + record["TEXT"])
    return "\n".join(lines) + "\n"
