"""Fertilizer applications (DSSAT-CSM ``Fert_Place``).

On the day of an application its nitrogen is split into nitrate, ammonium and urea according
to the fertilizer material and distributed over the soil layers according to the application
method. The fertilizer option of the simulation controls (``FERTI``) says when: ``R``, on the
reported dates; ``D``, on the reported days after planting; ``N``, never. With ``A`` and ``F``
(automatic applications) DSSAT-CSM v4.8.6.4 applies nothing, because the automatic
fertilization is commented out in its source, and neither does this module. Any other value
is taken as ``N``.

A material that is not in ``FERCH048.SDA`` is reported as ignored, but DSSAT-CSM v4.8.6.4 leaves
its application in its place and counts one application less: it is the last of the applications of
the level that is not done, and the one of the unknown material is, with nothing in it.

A material may carry a urease inhibitor or a nitrification inhibitor, which slow the
hydrolysis of urea or the nitrification in the layers down to the application depth for a
number of days, and it may release its nitrogen slowly, along a sigmoid curve of time (see
the materials ``FE201`` to ``FE208`` of ``FERCH048.SDA``). Only the last inhibitor of each
kind acts, and DSSAT-CSM follows at most five slow-release applications.

The application methods ``AP006`` (foliar spray) and ``AP010`` are not active in DSSAT-CSM:
it counts the application and adds nothing to the soil, and so does this module. On a flooded
field the part of an application that the method does not mix into the soil goes to the flood
water; without flood water it goes to the top layer and to its oxidized surface. The
phosphorus and the potassium of an application are placed in the layers as its nitrogen, and
ammonium sulfate and potassium sulfate add to the alternative electron acceptors of the soil
that delay the production of methane (`cropsimpy.soil.methane`).

Arrays keep their Fortran indices: index 0 is not used and layer 1 is the top layer.

Fortran source: ``Management/Fert_Place.for`` (``Fert_Place``, ``FertLayers``, ``FertApply``,
``IDLAYR``), ``Management/FertType_mod.for`` (``FertTypeRead``, ``FERTILIZERTYPE``,
``HASE_check``, the inhibitor and slow-release data; the fertilizer materials are those of
``FERCH048.SDA``) and, for what the input module does with the fertilizer level of the
experiment, ``IPFERT`` in ``InputModule/IPMAN.for`` and the formats of
``InputModule/optempy2k.for``.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from importlib import resources

from cropsimpy.core import precision
from cropsimpy.core.control import Control
from cropsimpy.core.dates import add_years, incyd_run, timdif, to_yrdoy, weather_century
from cropsimpy.core.fortran import NL, as_written, f_fmt, nint
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.management.experiment import Fertilizer

# Fraction of the fertilizer that is mixed into the soil with the application methods AP011 to
# AP020 (Buresh et al.); the rest stays on the surface.
FME = (0.0, 0.15, 0.30, 0.45, 0.60, 0.75, 0.90, 0.92, 0.95, 1.0)

# The materials that ``DETAIL.CDE`` describes in other words than ``FERCH048.SDA`` (or not at
# all): the warnings on a material without the element to apply have the text of that file.
_DETAIL = {
    16: "Potassium chloride (muriate of potash, MOP)",
    17: "Potassium nitrate (nitrate of potash)",
    36: "32% UAN (35% urea + 45% A.N.)",
    37: "30% UAN (33% urea + 42% A.N.)",
    38: "28% UAN (30% urea + 40% A.N.)",
    57: "Ammonium thiosulfate** (60% solution)",
    300: "Mono potassium phosphate (MKP)",
    305: "Magnesium ammonium phosphate (struvite)",
    308: "Basic Lime phosphate",
    403: "Potassium magnesium sulfate**",
    406: "Carnallite (hydrated potassium magnesium chloride)",
    **dict.fromkeys(range(901, 910), ""),
}


@dataclass
class FertilizerType:
    """Properties of a fertilizer material (a line of ``FERCH048.SDA``)."""

    code: str  # "FE001"...
    name: str
    no3_n_pct: float  # Nitrate N in the total N, %
    nh4_n_pct: float  # Ammonium N in the total N, %
    urea_n_pct: float  # Urea N in the total N, %
    uieff: float  # Urease inhibitor: effectiveness, %
    uidur: float  # ... and duration, d
    nieff: float  # Nitrification inhibitor: effectiveness, %
    nidur: float  # ... and duration, d
    nrl50: float  # Controlled release: days to release half of the N
    nrfnc: str  # ... shape of the release: LIN, STP or a sigmoid
    nsigk: float  # ... and the K of the sigmoid curve
    fertn: str  # Content of N, P and K by weight, %, as text ("var" when it varies)
    fertp: str
    fertk: str


@cache
def fertilizer_types() -> dict[int, FertilizerType]:
    """Return the fertilizer materials distributed with DSSAT-CSM, by the number of their code."""
    types: dict[int, FertilizerType] = {}
    source = resources.files("cropsimpy") / "data" / "FERCH048.SDA"
    lines = source.read_text(encoding="latin-1").splitlines()
    start = next(index for index, line in enumerate(lines) if line.startswith("@CDE"))
    for line in lines[start + 1 :]:
        if line[:1] in ("*", "$"):
            break
        if not line.strip() or line[0] in "!@":
            continue
        # FORMAT (2X,I3) and (6X,A35,3X,8F6.0,3X,A3,F6.0,6A6)
        line = line.ljust(122)
        numbers = [_real(line[a : a + 6]) for a in range(44, 92, 6)]
        types[int(line[2:5])] = FertilizerType(
            line[0:5],
            line[6:41].strip(),
            *numbers,
            line[95:98],
            _real(line[98:104]),
            line[104:110],
            line[110:116],
            line[116:122],
        )
    return types


# What DSSAT-CSM has in place of a material that is not in ``FERCH048.SDA``: nothing
_UNKNOWN = FertilizerType("", "", 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, "", 0.0, "", "", "")


def _real(text: str) -> float:
    return float(text) if text.strip() else 0.0


def has_element(content: str) -> bool:
    """True if a fertilizer has an element, given its content as text (``HASE_check``)."""
    if content[3:6] in ("var", "VAR"):
        return True
    try:
        return _real(content) > 1.0e-6
    except ValueError:
        return False


class FertData:
    """What the fertilizer module tells the soil modules (DSSAT-CSM's ``FertType``)."""

    def __init__(self) -> None:
        # Fertilizer added today to each soil layer and to the oxidized layer, kg N/ha
        self.addsnh4: list[float] = [0.0] * (NL + 1)
        self.addsno3: list[float] = [0.0] * (NL + 1)
        self.addurea: list[float] = [0.0] * (NL + 1)
        self.addoxu = 0.0
        self.addoxh4 = 0.0
        self.addoxn3 = 0.0
        # Fertilizer added today to the flood water, kg N/ha
        self.addfurea = 0.0
        self.addfnh4 = 0.0
        self.addfno3 = 0.0
        # Phosphorus and potassium added today to each layer, kg/ha
        self.addspi: list[float] = [0.0] * (NL + 1)
        self.addski: list[float] = [0.0] * (NL + 1)
        # Alternative electron acceptors added today to each layer, kg[C]/ha
        self.addbuffer: list[float] = [0.0] * (NL + 1)
        self.amtfer = 0.0  # N applied since the start of the season, kg/ha
        self.napfer = 0  # Number of applications
        self.amtfer_p = 0.0  # P applied since the start of the season, kg/ha (AMTFER(P))
        self.napfer_p = 0  # Number of applications of a material with P (NAPFER(P))
        self.amtfer_k = 0.0  # K applied since the start of the season, kg/ha (AMTFER(Kel))
        self.napfer_k = 0  # Number of applications of a material with K (NAPFER(Kel))
        # The placement of the last application, for the soil P model: BANDED, POINT or
        # UNIFORM, in 7 characters (AppType)
        self.apptype = "UNIFORM"
        self.fertday = 0  # Date of today's application, YRDOY (0: none today)
        self.fertype = 0  # Number of the code of the last fertilizer applied
        self.uninco = False  # A fertilizer was applied without being fully incorporated
        self.nactivesr = 0  # Slow-release applications that are still releasing N
        self.unreleasedn = 0.0  # N that they have not released yet, kg/ha
        # The last urease inhibitor and the last nitrification inhibitor applied: their
        # effectiveness (%), the day they end (YRDOY) and the deepest layer they act in
        self.uieff = 0.0
        self.uiend = 0
        self.uilyr = 0
        self.nieff = 0.0
        self.niend = 0
        self.nilyr = 0


@dataclass
class SlowRelease:
    """A slow-release application that is releasing its N (``SlowReleaseNType``)."""

    startyrdoy: int  # Date of the application
    n0: float  # N applied, kg/ha
    no3_frac: float  # Parts of it that are nitrate, ammonium and urea
    nh4_frac: float
    urea_frac: float
    nrl50: float  # Days to release half of the N
    kn: float  # K of the sigmoid curve
    an: float
    cumreltoday: float = 0.0  # N released, kg/ha
    cumrelyesterday: float = 0.0
    active: bool = True


NSLOWRELN = 5  # Most slow-release applications that DSSAT-CSM follows


def idlayr(nlayr: int, dlayr: Sequence[float], fdepth: float) -> int:
    """Return the layer in which a depth (cm) lies; the last one if it is deeper."""
    depth = 0.0
    for layer in range(1, nlayr + 1):
        depth = f(depth + f(dlayr[layer]))
        if f(fdepth) <= depth:
            return layer
    return nlayr


class FertPlace:
    """The fertilizer module: one method per phase."""

    def __init__(
        self,
        level: Fertilizer | None,
        iferi: str,
        yrsim: int,
        iswnit: str = "N",
        iswpho: str = "N",
        iswpot: str = "N",
        *,
        first_weather_date: int = -99,
    ) -> None:
        """Read the fertilizer applications of the experiment (the ``SEASINIT`` phase).

        ``level`` is the fertilizer level of the treatment, if it has one, ``iferi`` the
        fertilizer option of the simulation controls and ``yrsim`` the start of the simulation.
        ``iswnit``, ``iswpho`` and ``iswpot``, the switches of nitrogen, phosphorus and
        potassium, decide the warnings on a material without the element and how a missing
        amount of P or K is read. ``first_weather_date`` gives the century of the reported
        dates (`cropsimpy.core.dates.weather_century`).
        """
        self.iswnit = iswnit
        self.iswpho = iswpho
        self.iswpot = iswpot
        # An option that is not one of DSSAT-CSM's adds no fertilizer.
        if iferi not in ("A", "F", "R", "D", "N"):
            warning(
                "FPLACE",
                [
                    f'Warning: The fertilizer option, "{iferi[:1]:1s}" is not currently ',
                    "supported.  No fertilizer applications will be added.",
                ],
            )
            iferi = "N"
        self.iferi = iferi
        self.fday: list[int] = []  # Dates of the applications, YRDOY, or days after planting
        self.fertyp: list[int] = []  # Fertilizer materials, numbers of their codes
        self.fertype_cde: list[str] = []  # Their codes
        self.metfer: list[int] = []  # Application methods, numbers of their codes
        self.ferdep: list[float] = []  # Depths, cm
        self.anfer: list[float] = []  # N applied, kg/ha
        self.apfer: list[float] = []  # P applied, kg/ha
        self.akfer: list[float] = []  # K applied, kg/ha
        # Number of applications whose material is known: the first ones of the level are done.
        self.nfert = 0
        self.fertdata = FertData()
        # A material that is not in DETAIL.CDE leaves the file open at its end, and the program
        # stops if it looks up the name of a material or of a crop (READ_DETAIL) before it
        # opens another file as the same unit.
        self.cde_at_end = False
        # Distribution over the layers of the last application: they keep their values.
        self.fmixeff = 0.0
        self.kmax = 1
        self.prof: list[float] = [0.0] * (NL + 1)
        self.slowreln: list[SlowRelease] = []  # Slow-release applications of the season
        self.nsigk: dict[int, float] = {}  # K of the release curve, by fertilizer material

        types = fertilizer_types()
        for application in level.applications if level is not None else []:
            if iferi == "R" and application.fdate is not None:
                fday = to_yrdoy(application.fdate)
            elif application.fday is not None:
                fday = application.fday
            elif application.fdate is not None:
                # The number as it is in the file, whatever the option makes of it.
                fday = to_yrdoy(application.fdate) % 100000
            else:
                raise ValueError("a fertilizer application has no date")
            # IPFERT checks FDATE before Y4K_DOY. Only reported dates have a day of
            # year. The number of days after planting may exceed 366.
            if fday < 0 or (iferi == "R" and fday % 1000 > 366):
                raise ValueError(f"invalid fertilizer application date (FDATE = {fday})")
            if iferi == "R":
                # Even a short FDATE denotes a date: 1 in UCCO9301.SUX is 2000001.
                fday = weather_century(fday, first_weather_date)
                if fday < yrsim:
                    raise ValueError(
                        "a fertilizer application is dated before the simulation starts"
                    )
            # A missing depth or amount of N is -99, which IPFERT refuses (errors 11 and 12), as
            # it refuses any negative value of the file, before the input module writes the
            # depth and the amounts without decimals.
            dfert = -99.0 if application.fdep is None else f(application.fdep)
            anfer = -99.0 if application.famn is None else f(application.famn)
            if not 0.0 <= dfert <= 99999.0:
                raise ValueError("the depth of a fertilizer application is negative or missing")
            if not 0.0 <= anfer <= 99999.0:
                raise ValueError("the N of a fertilizer application is negative or missing")
            dfert, anfer = as_written(dfert, 0), as_written(anfer, 0)
            # IPFERT: a missing or invalid amount of P or K becomes zero only when its element
            # is simulated; otherwise it reaches Fert_Place as it is (-99).
            apfer = as_written(-99.0 if application.famp is None else application.famp, 0)
            akfer = as_written(-99.0 if application.famk is None else application.famk, 0)
            if iswpho in ("Y", "H") and (apfer < 0.0 or apfer > 99999.0):
                apfer = 0.0
            if iswpot == "Y" and (akfer < 0.0 or akfer > 99999.0):
                akfer = 0.0
            fmcd = (application.fmcd or "").strip()
            try:
                fertyp = int(fmcd.rjust(5)[2:5])
            except ValueError:
                raise ValueError(f"fertilizer code {fmcd!r} is not valid") from None
            if not 1 <= fertyp < 999:
                raise ValueError(f"fertilizer code {fmcd!r} is not valid")
            facd = (application.facd or "").strip()[:5].rjust(5)
            try:
                metfer = int(facd[2:5])
            except ValueError:
                metfer = 0
            if metfer < 1 or metfer > 20:
                metfer = 1  # An application method that is not valid is taken as AP001.
                facd = f"{facd[:2]}001"
            if fertyp in types:
                self.nfert = self.nfert + 1
            else:
                # A material that is not in FERCH048.SDA: DSSAT-CSM says that the application
                # is ignored, but it is the last one that it leaves out (see `rate`).
                rest = f" {fmcd[:5]:>5s} {facd}" + "".join(
                    " " + f_fmt(-99.0 if value is None else value, 5, 0)
                    for value in (
                        application.fdep, application.famn, application.famp,
                        application.famk, application.famc, application.famo,
                    )
                ) + f" {(application.focd or '-99')[:5]:>5s}"  # fmt: skip
                warning(
                    "FPLACE",
                    [
                        "Invalid fertilizer code specified.",
                        f"{fday:7d}{rest[:71]}",
                        "This fertilizer application will be ignored.",
                    ],
                )
            self.fday.append(fday)
            self.fertyp.append(fertyp)
            self.fertype_cde.append(fmcd[:5].rjust(5))
            self.metfer.append(metfer)
            self.ferdep.append(dfert)
            self.anfer.append(anfer)
            self.apfer.append(apfer)
            self.akfer.append(akfer)

    def keep(self, prior: "FertPlace") -> None:
        """Take what the module keeps of the season or of the run before.

        The deepest layer of an inhibitor (``UILYR``, ``NILYR``) stays that of the last one when
        no layer ends below the depth of an application.
        """
        self.fertdata.uilyr = prior.fertdata.uilyr
        self.fertdata.nilyr = prior.fertdata.nilyr
        self.cde_at_end = prior.cde_at_end

    def check_detail(self) -> None:
        """Stop where DSSAT-CSM does: ``DETAIL.CDE`` cannot be read beyond its end."""
        if self.cde_at_end:
            raise ValueError(
                "DETAIL.CDE was read to its end for a fertilizer material that it does not have, "
                "and DSSAT-CSM stops when it reads the file again"
            )

    def _described(self, fertype: int, code: str) -> str:
        """Return the first 35 characters of the text of a material (``READ_DETAIL``).

        The search is for the whole code: an old one (``IB002`` for ``FE002``), whose number
        gives the material, has no text.
        """
        self.check_detail()
        material = fertilizer_types().get(fertype)
        text = _DETAIL.get(fertype, material.name if material is not None else "")
        if code != f"FE{fertype:03d}":
            text = ""
        self.cde_at_end = not text
        return text[:35]

    def move_dates(self, control: Control) -> None:
        """Move the application dates to the season of a seasonal run or to a run of a sequence.

        The end of ``Fert_Place``'s ``SEASINIT`` phase: a year a season in the seasons after the
        first of a seasonal run, and by the years of the sequence (``CONTROL % YRDIF``) in a
        sequence run if the first date is before the start of the run. Days after planting
        (option ``D``) do not move.
        """
        nfert = self.nfert
        if control.multi > 1 and nfert > 0 and self.iferi != "D":
            self.fday = [add_years(fday, control.multi - 1) for fday in self.fday]
        early = nfert > 0 and self.fday[0] < control.yrsim
        if control.rnmode == "Q" and early and self.iferi != "D":
            self.fday = [add_years(fday, control.yrdif) for fday in self.fday]

    def rate(
        self,
        yrdoy: int,
        nlayr: int,
        dlayr: Sequence[float],
        yrplt: int = -99,
        ds: Sequence[float] = (),
        flood: float = 0.0,
    ) -> FertData:
        """Apply today's fertilizer. Returns what is added to the soil today.

        ``yrplt`` is the planting date (-99 while it is not known), ``ds`` the depth of the
        base of each layer (cm) and ``flood`` the depth of the flood water (mm).
        """
        fertdata = self.fertdata
        types = fertilizer_types()
        fertdata.addfurea = 0.0
        fertdata.addfnh4 = 0.0
        fertdata.addfno3 = 0.0
        fertdata.addoxu = 0.0
        fertdata.addoxh4 = 0.0
        fertdata.addoxn3 = 0.0
        fertdata.addsnh4 = [0.0] * (NL + 1)
        fertdata.addsno3 = [0.0] * (NL + 1)
        fertdata.addurea = [0.0] * (NL + 1)
        fertdata.addspi = [0.0] * (NL + 1)
        fertdata.addski = [0.0] * (NL + 1)
        # Alternative electron acceptors (methane production)
        fertdata.addbuffer = [0.0] * (NL + 1)

        fertdata.fertday = 0
        ferphos = 0.0
        ferpot = 0.0

        # An inhibitor stops acting on the day its duration ends.
        if yrdoy == fertdata.uiend:
            fertdata.uieff = 0.0
            fertdata.uiend = yrdoy
        if yrdoy == fertdata.niend:
            fertdata.nieff = 0.0
            fertdata.niend = yrdoy

        for i in range(self.nfert):
            fertilize_today = False
            if self.iferi == "R":
                # Fertilize on the reported dates.
                if yrdoy == self.fday[i]:
                    fertilize_today = True
                elif self.fday[i] > yrdoy:
                    break
            elif self.iferi == "D":
                # Fertilize on the reported days after planting. Without a planting date
                # TIMDIF returns the days since the year 0, which no application has.
                dap = max(0, timdif(yrplt, yrdoy))
                if (self.fday[i] != 0 and dap == self.fday[i]) or (
                    self.fday[i] == 0 and yrdoy == yrplt
                ):
                    fertilize_today = True
                elif self.fday[i] > dap:
                    break
            if not fertilize_today:
                continue

            ferdepth = self.ferdep[i]
            metfer = self.metfer[i]
            fertype = self.fertyp[i]
            code = self.fertype_cde[i]
            properties = types.get(fertype, _UNKNOWN)
            fertdata.fertype = fertype

            # FERTILIZERTYPE: what the fertilizer contains.
            hasn = has_element(properties.fertn)
            hasp = has_element(properties.fertp)
            hask = has_element(properties.fertk)
            if not hasn and self.anfer[i] > 1.0e-6 and self.iswnit == "Y":
                # FERTILIZERTYPE: a material without N cannot apply the N of the experiment.
                warning(
                    "FPLACE",
                    [
                        "Invalid fertilizer data in experiment file.",
                        f"Fertilizer type: {code} {self._described(fertype, code):35s}",
                        f"Amount N specified: {f_fmt(self.anfer[i], 8, 1)} kg/ha",
                        "Check DETAIL.CDE file for valid fertilizer types.",
                        "No N applied on this date.",
                    ],
                )
            for has, amount, switch, element in (
                (hasp, self.apfer[i], self.iswpho, "P"),
                (hask, self.akfer[i], self.iswpot, "K"),
            ):
                if not has and amount > 1.0e-6 and switch == "Y":
                    warning(
                        "FPLACE",
                        [
                            "Invalid fertilizer data in experiment file.",
                            f"Fertilizer type: {code} {self._described(fertype, code):35s}",
                            f"Amount {element} specified: {f_fmt(amount, 8, 1)} kg/ha",
                            "Check DETAIL.CDE file for valid fertilizer types.",
                            f"No {element} applied on this date.",
                        ],
                    )
            # Controlled or slow release, with the K of its curve
            hascr = properties.nrl50 > 1.0e-6
            if hascr:
                if properties.nrfnc == "LIN":
                    self.nsigk[fertype] = 0.2
                elif properties.nrfnc == "STP":
                    self.nsigk[fertype] = 2.0
                else:
                    self.nsigk[fertype] = min(max(properties.nsigk, 0.2), 2.0)

            if hasn:
                # The N applied, split into its forms; an application counts even if it has
                # no N, as in DSSAT-CSM.
                fernit = f(self.anfer[i])
                ferno3 = f(f(fernit * f(properties.no3_n_pct)) / 100.0)
                fernh4 = f(f(fernit * f(properties.nh4_n_pct)) / 100.0)
                ferurea = f(f(fernit * f(properties.urea_n_pct)) / 100.0)
                fertdata.amtfer = fertdata.amtfer + self.anfer[i]
                fertdata.napfer = fertdata.napfer + 1
            else:
                fernit = 0.0
                ferno3 = 0.0
                fernh4 = 0.0
                ferurea = 0.0

            # P and K are not slow release. An application of a material that has P or K
            # counts, whatever its amount.
            if hasp:
                ferphos = ferphos + self.apfer[i]
                fertdata.amtfer_p = fertdata.amtfer_p + self.apfer[i]
                fertdata.napfer_p = fertdata.napfer_p + 1
            else:
                ferphos = 0.0
            if hask:
                ferpot = ferpot + self.akfer[i]
                fertdata.amtfer_k = fertdata.amtfer_k + self.akfer[i]
                fertdata.napfer_k = fertdata.napfer_k + 1
            else:
                ferpot = 0.0

            if hascr:
                if len(self.slowreln) >= NSLOWRELN:
                    # DSSAT-CSM would write outside its array.
                    raise ValueError(
                        f"more than {NSLOWRELN} applications of slow-release fertilizer"
                    )
                kn = f(self.nsigk[fertype])
                self.slowreln.append(
                    SlowRelease(
                        startyrdoy=yrdoy,
                        n0=self.anfer[i],
                        # How the fertilizer is distributed between its N components
                        no3_frac=f(properties.no3_n_pct / 100.0),
                        nh4_frac=f(properties.nh4_n_pct / 100.0),
                        urea_frac=f(properties.urea_n_pct / 100.0),
                        # The release curve
                        nrl50=f(properties.nrl50),
                        kn=kn,
                        an=f(f(properties.nrl50) * kn),
                    )
                )

            if fernit > 1.0e-3 or ferphos > 1.0e-3 or ferpot > 1.0e-3:
                fertdata.fertday = yrdoy
                self._fertlayers(dlayr, ferdepth, metfer, nlayr)
                if hascr:
                    # No N is added now for a slow-release fertilizer.
                    fernh4 = 0.0
                    ferno3 = 0.0
                    ferurea = 0.0
                self._fertapply(fernh4, ferno3, ferurea, ferphos, ferpot, flood)

            # The alternative electron acceptors of the application (methane): one electron
            # for every mole of ammonium of ammonium sulfate, or of potassium of potassium
            # sulfate, from kg of N or K to kg of C. ADDSNH4 holds every application of the
            # day so far, as in DSSAT-CSM.
            for layer in range(1, nlayr + 1):
                if fertype == 2:
                    fertdata.addbuffer[layer] = f(
                        fertdata.addbuffer[layer] + f(f(fertdata.addsnh4[layer] * 12.0) / 14.0)
                    )
                elif fertype == 18:
                    fertdata.addbuffer[layer] = f(
                        fertdata.addbuffer[layer] + f(f(fertdata.addski[layer] * 12.0) / 39.0)
                    )

            # Inhibitors: only the last application of each kind is kept, down to the
            # layer that holds the application depth.
            if properties.uieff > 1.0e-6:
                fertdata.uieff = properties.uieff
                fertdata.uiend = incyd_run(yrdoy, nint(properties.uidur))
                for layer in range(1, nlayr + 1):
                    if ds[layer] > ferdepth:
                        fertdata.uilyr = layer
                        break
            if properties.nieff > 1.0e-6:
                fertdata.nieff = properties.nieff
                fertdata.niend = incyd_run(yrdoy, nint(properties.nidur))
                for layer in range(1, nlayr + 1):
                    if ds[layer] > ferdepth:
                        fertdata.nilyr = layer
                        break

        # Slow-release N of today
        for slow in self.slowreln:
            if not slow.active:
                continue
            n0 = slow.n0
            kn = slow.kn
            an = slow.an
            cumrelyesterday = slow.cumrelyesterday
            if f(n0 - cumrelyesterday) < f(0.001):
                slow.active = False
                continue

            time = float(timdif(slow.startyrdoy, yrdoy))
            cumreltoday = f(n0 / f(1.0 + precision.exp(f(an - f(kn * time)))))

            # With a low K and a (relatively) long duration the sigmoid curve starts before
            # time zero: it is replaced with a line for the first days.
            if kn < f(0.3):
                tlinear = f(slow.nrl50 / 4.0)  # Duration of the linear phase
                if time == 0.0:
                    cumreltoday = 0.0
                elif time <= tlinear:
                    curve = f(1.0 + precision.exp(f(an - f(kn * tlinear))))
                    y = f(f(f(time / tlinear) * n0) / curve)
                    cumreltoday = min(y, cumreltoday)

            # If the N is almost gone, release it all.
            if cumreltoday > f(f(0.999) * n0):
                cumreltoday = n0

            amtreltoday = f(cumreltoday - cumrelyesterday)
            ferno3 = f(amtreltoday * slow.no3_frac)
            fernh4 = f(amtreltoday * slow.nh4_frac)
            ferurea = f(amtreltoday * slow.urea_frac)
            slow.cumreltoday = cumreltoday
            slow.cumrelyesterday = cumreltoday  # Saved for tomorrow

            # It goes to the layers of the last application of any fertilizer, as in
            # DSSAT-CSM.
            self._fertapply(fernh4, ferno3, ferurea, 0.0, 0.0, flood)

        fertdata.nactivesr = 0
        fertdata.unreleasedn = 0.0
        for slow in self.slowreln:
            if slow.active:
                fertdata.nactivesr = fertdata.nactivesr + 1
                # SoilNiBal
                fertdata.unreleasedn = f(f(fertdata.unreleasedn + slow.n0) - slow.cumreltoday)
        return fertdata

    def _fertlayers(self, dlayr: Sequence[float], ferdepth: float, metfer: int, nlayr: int) -> None:
        """Work out how an application is distributed over the soil layers (``FertLayers``)."""
        # Fraction of the fertilizer that is mixed into the soil.
        if metfer in (1, 3):
            self.fmixeff = FME[0]  # Not incorporated
        elif metfer == 2 or 4 <= metfer <= 9:
            self.fmixeff = FME[9]  # Incorporated
        elif 11 <= metfer <= 20:
            self.fmixeff = FME[metfer - 11]
        else:
            self.fmixeff = FME[9]

        self.fmixeff = f(self.fmixeff)
        ferdepth = f(ferdepth)
        if self.fmixeff < f(0.98):
            self.fertdata.uninco = True

        self.kmax = 1
        self.prof = prof = [0.0] * (NL + 1)

        if metfer in (1, 3, 11):
            # On the surface
            self.kmax = 1
            prof[1] = 1.0
        elif metfer in (2, 4) or 12 <= metfer <= 18:
            # Incorporated: distributed over the layers down to the application depth.
            self.kmax = idlayr(nlayr, dlayr, ferdepth)
            if self.kmax == 1:
                prof[1] = 1.0
            else:
                # FertLayers stores PROF as REAL before FertApply multiplies by
                # the dose. A fraction such as 5/15 changes the nitrate and
                # ammonium available to the roots if kept in binary64.
                cumdep = f(dlayr[1])
                prof[1] = f(cumdep / ferdepth)
                for layer in range(2, self.kmax + 1):
                    thickness = f(dlayr[layer])
                    cumdep = f(cumdep + thickness)
                    if ferdepth <= cumdep:
                        thickness = f(ferdepth - f(cumdep - thickness))
                    prof[layer] = f(thickness / ferdepth)
        elif metfer in (7, 8, 9, 19, 20):
            # Deep placement: all in one layer, never the top one.
            kd = idlayr(nlayr, dlayr, ferdepth)
            if kd == 1:
                warning(
                    "FPLACE",
                    [
                        f"Fertilizer type {self.fertdata.fertype:3d}; Depth {f_fmt(ferdepth, 5, 2)}",
                        "Deep placement of fertilizer could not be accomodated.",
                        "Model is forcing deep placement into second layer.",
                    ],
                )
                kd = 2
            prof[kd] = 1.0
            self.kmax = kd
        elif metfer == 5:
            # Applied with the irrigation water: all in the layer of the application depth.
            kd = idlayr(nlayr, dlayr, ferdepth)
            prof[kd] = 1.0
            self.kmax = kd
        else:
            # Any other method (AP006, foliar spray, and AP010) is not active in DSSAT-CSM: no
            # fertilizer is added to the soil, though the application is counted.
            warning(
                "FPLACE",
                [
                    "Application method not currently active in CSM.",
                    "No fertilizer added.",
                    f"Method: {metfer:3d}",
                ],
            )

        if self.kmax > 1 and self.fmixeff < f(0.95):
            for i in range(1, self.kmax + 1):
                if i == 1:
                    adjusted = f(prof[i] * f(1.2))
                    if adjusted < 1.0:
                        prof[i] = adjusted
                elif i == 2:
                    prof[i] = f(1.0 - prof[i - 1])
                elif i == 3:
                    prof[i] = f(prof[i - 1] - prof[i])
                    prof[i] = max(prof[i], 0.0)
                    prof[i - 1] = f(prof[i - 1] - prof[i])
                else:
                    prof[i] = 0.0

        # The placement, for the soil P model: in bands, at points (hills) or uniform
        if metfer in (3, 4, 18):
            self.fertdata.apptype = "BANDED "
        elif metfer in (7, 8, 9, 19, 20):
            self.fertdata.apptype = "POINT  "
        else:
            self.fertdata.apptype = "UNIFORM"

    def _fertapply(
        self,
        fernh4: float,
        ferno3: float,
        ferurea: float,
        ferphos: float,
        ferpot: float,
        flood: float,
    ) -> None:
        """Add an application to the soil layers and to the flood water (``FertApply``).

        What the method does not mix into the soil goes to the flood water; without flood
        water it goes to the oxidized layer at the surface, which is part of the top layer.
        """
        fertdata = self.fertdata
        fmixeff = self.fmixeff
        surface = f(1.0 - fmixeff)
        ferno3, fernh4, ferurea = f(ferno3), f(fernh4), f(ferurea)
        ferphos, ferpot = f(ferphos), f(ferpot)
        fertdata.addfno3 = f(fertdata.addfno3 + f(ferno3 * surface))
        fertdata.addfnh4 = f(fertdata.addfnh4 + f(fernh4 * surface))
        fertdata.addfurea = f(fertdata.addfurea + f(ferurea * surface))
        fertdata.addspi[1] = f(fertdata.addspi[1] + f(ferphos * surface))
        fertdata.addski[1] = f(fertdata.addski[1] + f(ferpot * surface))
        for k in range(1, self.kmax + 1):
            fertdata.addsno3[k] = f(fertdata.addsno3[k] + f(f(ferno3 * fmixeff) * self.prof[k]))
            fertdata.addsnh4[k] = f(fertdata.addsnh4[k] + f(f(fernh4 * fmixeff) * self.prof[k]))
            fertdata.addurea[k] = f(fertdata.addurea[k] + f(f(ferurea * fmixeff) * self.prof[k]))
            fertdata.addspi[k] = f(fertdata.addspi[k] + f(f(ferphos * fmixeff) * self.prof[k]))
            fertdata.addski[k] = f(fertdata.addski[k] + f(f(ferpot * fmixeff) * self.prof[k]))

        # If there is no flood, the N goes to the oxidation layer and to the top soil layer.
        if abs(f(flood)) < f(1.0e-4):
            fertdata.addoxu = f(fertdata.addoxu + fertdata.addfurea)
            fertdata.addoxh4 = f(fertdata.addoxh4 + fertdata.addfnh4)
            fertdata.addoxn3 = f(fertdata.addoxn3 + fertdata.addfno3)

            fertdata.addurea[1] = f(fertdata.addurea[1] + fertdata.addfurea)
            fertdata.addsnh4[1] = f(fertdata.addsnh4[1] + fertdata.addfnh4)
            fertdata.addsno3[1] = f(fertdata.addsno3[1] + fertdata.addfno3)
            fertdata.addfurea = 0.0
            fertdata.addfnh4 = 0.0
            fertdata.addfno3 = 0.0
