"""Tillage (DSSAT-CSM ``TILLAGE`` and ``TillEvent``).

The tillage operations of the experiment are applied on their dates when the simulation option
``TILL`` is ``Y`` or ``R``. Each one names an implement of ``TILOP048.SDA``, which says how much
of the soil it mixes, how much of the surface residue it buries and by how much it changes the
runoff curve number and, layer by layer down to its working depth, the bulk density and the
saturated hydraulic conductivity. On the day of an operation `Till` passes those values to the
soil modules (`TillVals`): each of them mixes its own state variables
(`cropsimpy.soil.soilmixing`), and the soil dynamics module works out the properties of the
tilled soil with `tillevent` and lets them settle back with the rain
(`cropsimpy.soil.soildyn.Soildyn`).

Arrays keep their Fortran indices: index 0 is not used, the first tillage operation and the top
layer are 1.

Fortran source: ``Management/Tillage.for`` (``TILLAGE``), ``Management/TillEvent.for``
(``TillEvent``), the data type ``TillType`` of ``Utilities/ModuleDefs.for`` and, for what the
input module does with the tillage level of the experiment, ``InputModule/IPTILL.for``
(``IPTILL``) and the formats of ``InputModule/optempy2k.for``. The implements are those of
``Data/StandardData/TILOP048.SDA``.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cache
from importlib import resources

from cropsimpy.core.control import Control
from cropsimpy.core.dates import add_years, to_yrdoy, weather_century
from cropsimpy.core.fortran import NL, as_written, f_fmt, one_based, single
from cropsimpy.core.messages import info, warning
from cropsimpy.core.precision import rounded
from cropsimpy.management.experiment import Tillage
from cropsimpy.soil.layers import lmatch

# Tolerance for layer thicknesses in the tillage calculations, cm
TOL = 0.5


def _layers() -> list[float]:
    return [0.0] * (NL + 1)


@dataclass
class TillageOperation:
    """A tillage implement or field operation (a block of ``TILOP048.SDA``).

    The lists hold one value per layer of the implement, from index 1; the layers that the
    implement does not have are zero.
    """

    timpl: str  # Code of the implement, "TI001"...
    description: str
    cn2t: float  # Change of the runoff curve number just after the operation, %
    rinp: float  # Surface residue that is incorporated, %
    ssdt: float  # Soil surface that is disturbed, %
    mixt: float  # Mixing efficiency, %
    hpan: float  # Reduction of the hard pan, %
    nlyrs: int = 0  # Number of layers of the implement
    slb: list[float] = field(default_factory=_layers)  # Depth of the base, cm
    sbdt: list[float] = field(default_factory=_layers)  # Change of the bulk density, %
    skst: list[float] = field(default_factory=_layers)  # Change of the conductivity, %


@cache
def _tilop_lines() -> tuple[str, ...]:
    source = resources.files("cropsimpy") / "data" / "TILOP048.SDA"
    return tuple(source.read_text(encoding="latin-1").splitlines())


class _Lines:
    """The lines of a file as ``IGNORE`` of ``Utilities/READS.for`` returns them."""

    def __init__(self, lines: Sequence[str]) -> None:
        self.lines = lines
        self.next = 0
        self.char = " " * 90  # The last line read (``CHARACTER*90``)

    def ignore(self) -> tuple[int, str]:
        """Return the next line that is not blank, a comment or a header, and what it is.

        1 is a line of data, 2 a line that starts a section (``*`` or ``$`` in column 1) and 0
        the end of the file: the line returned is then the last one that was read.
        """
        while self.next < len(self.lines):
            self.char = self.lines[self.next].ljust(90)[:90]
            self.next = self.next + 1
            if self.char[0] == "\x1a":
                break
            if self.char[0] in "*$":
                return 2, self.char
            if self.char[0] not in "!@" and self.char.strip(" "):
                return 1, self.char
        return 0, self.char


def _real(text: str) -> float:
    """Read a number as a Fortran ``F`` edit descriptor does: blanks are ignored."""
    text = text.replace(" ", "")
    return float(text) if text else 0.0


def tillage_operation(tilop: str) -> TillageOperation | None:
    """Return the implement of a code as ``TILLAGE`` reads it, or ``None`` if the file lacks it."""
    lines = _Lines(_tilop_lines())
    while True:
        isect, char = lines.ignore()
        if isect == 0:
            return None  # The tillage operation was not found.
        if char[1:6] == tilop:
            break
    til_desc = char[7:39]
    # After-tillage values: FORMAT (5F6.0)
    isect, char = lines.ignore()
    cnp, rinp, ssdt, mixt, hpan = (_real(char[start : start + 6]) for start in range(0, 30, 6))
    operation = TillageOperation(tilop, til_desc.rstrip(), cnp, rinp, ssdt, mixt, hpan)
    for layer in range(1, NL + 1):
        isect, char = lines.ignore()
        if char[0] == "*":
            break
        # The changes of the bulk density and of the conductivity are percentages:
        # FORMAT (3F6.0)
        operation.slb[layer] = _real(char[0:6])
        operation.sbdt[layer] = _real(char[6:12])
        operation.skst[layer] = _real(char[12:18])
        if operation.slb[layer] < 0.01:
            break
        operation.nlyrs = layer
    return operation


class TillVals:
    """What the tillage module tells the soil modules (DSSAT-CSM's ``TillType``).

    ``size`` is the largest number of tillage operations that a day can have.
    """

    def __init__(self, size: int = 0) -> None:
        self.ntil = 0  # Number of tillage operations of the experiment
        self.tildate = 0  # Date of today's tillage, YRDOY (0: none today)
        # The largest values of today's operations
        self.tildep = 0.0  # Tillage depth, cm
        self.tilmix = 0.0  # Mixing efficiency, %
        self.tilresinc = 0.0  # Surface residue that is incorporated, %
        # Irrigation that affects the properties of the tilled soil as rain does, mm
        self.til_irr = 0.0
        # Today's operations, one after the other
        self.ntil_today = 0  # Their number
        self.nlyrs: list[int] = [0] * (size + 1)  # Layers of the implement
        self.cnp: list[float] = [0.0] * (size + 1)  # Change of the curve number, %
        self.tdep: list[float] = [0.0] * (size + 1)  # Tillage depth, cm
        # By layer of the implement: depth of its base (cm) and changes of the bulk density
        # and of the saturated hydraulic conductivity (%)
        self.dep: list[list[float]] = [[0.0] * (NL + 1) for _ in range(size + 1)]
        self.bdp: list[list[float]] = [[0.0] * (NL + 1) for _ in range(size + 1)]
        self.swcnp: list[list[float]] = [[0.0] * (NL + 1) for _ in range(size + 1)]


class Till:
    """The tillage module: one method per phase."""

    def __init__(
        self,
        level: Tillage | None,
        iswtil: str,
        yrsim: int,
        control: Control | None = None,
        first_weather_date: int = -99,
        before: TillVals | None = None,
    ) -> None:
        """Read the tillage operations of the experiment (the ``INIT`` phase).

        ``level`` is the tillage level of the treatment, if it has one, ``iswtil`` the tillage
        option of the simulation controls and ``yrsim`` the start of the simulation. With
        ``control`` the dates are those of its run or season (`move_dates`), and so are those
        that the warnings about the depths name. ``first_weather_date`` gives the century of the
        dates (`cropsimpy.core.dates.weather_century`). ``before`` is what the module told the
        soil modules last, in the season or the run before.
        """
        self.iswtil = iswtil
        self.tilldate: list[int] = [0]  # Dates of the operations, YRDOY
        self.tilop: list[str] = [""]  # Codes of their implements
        self.tdep: list[float] = [0.0]  # Depths, cm
        self.operations: list[TillageOperation | None] = [None]  # Their implements
        self.tillno = 0  # Tillage operations so far

        # Input module (IPTILL): it checks the tillage level of the treatment whatever the
        # tillage option is. The depth is written to the temporary file with one decimal.
        ntil = 0
        if level is not None:
            if not level.events:
                raise ValueError(f"tillage level {level.level} has no tillage operations")
            for event in level.events:
                # The code of the implement, five characters: its last three are its number.
                timpl = (event.timpl or "-99").rjust(5)[:5]
                try:
                    timpln = int(timpl[2:5].replace(" ", "") or "0")
                except ValueError:
                    timpln = 0
                if timpln <= 0 or timpln >= 999:
                    raise ValueError(f"tillage implement {timpl.strip()!r} is not valid")
                if event.tdate is None:
                    raise ValueError("a tillage operation has no date")
                tdate = weather_century(to_yrdoy(event.tdate), first_weather_date)
                if tdate < yrsim:
                    raise ValueError("a tillage operation is dated before the simulation starts")
                if event.tdep is None or event.tdep < 0:
                    raise ValueError("a tillage operation has no depth")
                ntil = ntil + 1
                self.tilldate.append(tdate)
                self.tilop.append(timpl)
                self.tdep.append(as_written(event.tdep, 1))

        # TILLAGE, INIT
        if iswtil not in ("Y", "R"):
            ntil = 0
        self.ntil = ntil
        if control is not None:
            self.move_dates(control)
        for i in range(1, ntil + 1):
            found = tillage_operation(self.tilop[i])
            if found is None:
                raise ValueError(
                    f"tillage operation {self.tilop[i].strip()!r} is not in TILOP048.SDA"
                )
            if found.nlyrs < 1:
                raise ValueError(f"tillage operation {found.timpl} has no layers in TILOP048.SDA")
            operation = found
            self.operations.append(operation)
            dep = operation.slb
            nlyrs = operation.nlyrs
            yr, idate = divmod(self.tilldate[i], 1000)
            head = f"{self.tilop[i][:5]:5s}: {operation.description[:32]:32s}"
            if self.tdep[i] < dep[nlyrs]:
                # The depth of the experiment is less than that of the implement: the layers
                # of the implement are scaled to it.
                warning(
                    "TILLAG",
                    [
                        (
                            "User-specified tillage depth less than that specified by tillage "
                            "implement."
                        ),
                        f"Tillage operation date: {yr:4d}{idate:4d}",
                        head,
                        f"Implement depth =       {f_fmt(dep[nlyrs], 5, 1)} cm",
                        f"User-specified depth of {f_fmt(self.tdep[i], 5, 1)} cm will be used.",
                    ],
                )
                # FACTOR and the scaled depths are REAL: 5 cm of an implement of 15 cm used to
                # 10 cm is 3.3333335, which decides the bulk density of the tilled layers.
                factor = rounded(rounded(self.tdep[i]) / rounded(dep[nlyrs]))
                for j in range(1, nlyrs + 1):
                    dep[j] = rounded(rounded(dep[j]) * factor)
            elif self.tdep[i] - dep[nlyrs] > 0.5:
                # It is greater: the depth of the implement is used.
                warning(
                    "TILLAG",
                    [
                        (
                            "User-specified tillage depth greater than that specified by tillage "
                            "implement."
                        ),
                        f"Tillage operation date: {yr:4d}{idate:4d}",
                        head,
                        f"User-specified depth ={f_fmt(self.tdep[i], 5, 1)} cm",
                        f"Implement depth of    {f_fmt(dep[nlyrs], 5, 1)} cm will be used.",
                    ],
                )
                self.tdep[i] = dep[nlyrs]

        # LAND has one TILLVALS for the whole session, which TILLAGE sets only when the option is
        # on, but for the irrigation that settles the soil: the management module sets it on the
        # days that it calls IRRIG. A run without irrigation after an irrigated one keeps that of
        # the last day of the run before, and its tilled soil settles with it every day.
        if before is not None and iswtil not in ("Y", "R"):
            self.tillvals = before
            return
        self.tillvals = TillVals(ntil)
        self.tillvals.ntil = ntil
        if before is not None:
            self.tillvals.til_irr = before.til_irr

    def move_dates(self, control: Control) -> None:
        """Move the dates to a run of a sequence or to the season of a seasonal run.

        ``TILLAGE``'s ``INIT`` phase: by the years of the sequence (``CONTROL % YRDIF``) in a
        sequence run if the first date is before the start of the run, and by a year a season
        in the seasons after the first of a seasonal run.
        """
        ntil = self.ntil
        if control.rnmode == "Q" and len(self.tilldate) > 1 and self.tilldate[1] < control.yrsim:
            for i in range(1, ntil + 1):
                self.tilldate[i] = add_years(self.tilldate[i], control.yrdif)
        if control.multi > 1:
            for i in range(1, ntil + 1):
                self.tilldate[i] = add_years(self.tilldate[i], control.multi - 1)

    def rate(self, yrdoy: int) -> TillVals:
        """Tell whether the soil is tilled today, and how."""
        tillvals = self.tillvals
        if self.ntil <= 0:
            return tillvals

        ntil_today = 0
        tildep = 0.0
        tilmix = 0.0
        tilresinc = 0.0
        tillvals.tildate = 0

        for i in range(1, self.ntil + 1):
            operation = self.operations[i]
            if yrdoy == self.tilldate[i] and operation.nlyrs > 0 and self.tdep[i] > 0.0:
                tillvals.tildate = yrdoy

                # Tillage operations so far in this simulation
                self.tillno = self.tillno + 1

                # Several tillage passes may be made in a day.
                ntil_today = ntil_today + 1

                # The other modules mix the soil with the largest depth, mixing efficiency and
                # residue incorporation of today's operations.
                tildep = max(self.tdep[i], tildep)
                tilmix = max(operation.mixt, tilmix)
                tilresinc = max(operation.rinp, tilresinc)

                # The soil properties are updated with each pass.
                tillvals.tdep[ntil_today] = self.tdep[i]
                tillvals.cnp[ntil_today] = operation.cn2t
                tillvals.nlyrs[ntil_today] = operation.nlyrs
                for layer in range(1, NL + 1):
                    tillvals.dep[ntil_today][layer] = operation.slb[layer]
                    tillvals.bdp[ntil_today][layer] = operation.sbdt[layer]
                    tillvals.swcnp[ntil_today][layer] = operation.skst[layer]

        tillvals.tildep = tildep
        tillvals.tilmix = tilmix
        tillvals.tilresinc = tilresinc
        tillvals.ntil_today = ntil_today
        return tillvals


def tillevent(
    bd: Sequence[float],
    bd_base: Sequence[float],
    cn: float,
    cn_base: float,
    dl_base: Sequence[float],
    ds_base: Sequence[float],
    sat: Sequence[float],
    sat_base: Sequence[float],
    swcn: Sequence[float],
    sc_base: Sequence[float],
    nlayr: int,
    tillvals: TillVals,
    dlayr: Sequence[float] | None = None,
    *,
    real: bool = False,
) -> tuple[list[float], float, list[float], list[float], list[float], list[float]]:
    """Return the soil properties just after today's tillage operations (``TillEvent``).

    ``bd``, ``cn``, ``sat`` and ``swcn`` are today's bulk density, runoff curve number,
    saturated water content and saturated hydraulic conductivity; the ``base`` values are those
    of the soil that is not tilled, to which the changes of the implement are applied.
    Returns the bulk density, the curve number, the thickness and the depth of the layers, the
    saturated water content and the conductivity of the tilled soil. ``dlayr`` is today's
    thickness of the layers: with it, the routine's note on each operation (the thickness and
    the bulk density of the top three layers before and after it) goes to ``INFO.OUT``.
    """
    f = single if real else float

    def changed(value: float, percent: float) -> float:
        return f(f(value) * f(1.0 + f(f(percent) / 100.0)))

    ntil_today = tillvals.ntil_today
    cnp = tillvals.cnp
    tdep = list(tillvals.tdep)
    bdp = tillvals.bdp
    dep = tillvals.dep
    swcnp = tillvals.swcnp

    # The X values have the layers of the soil profile and are changed by each tillage
    # operation; the TEMP values have the layers of the soil combined with those of the
    # implement, which may be more.
    xbd = list(bd_base)
    xcn = cn_base
    xdl = list(dl_base)
    xds = list(ds_base)
    xsat = list(sat_base)
    xswcn = list(sc_base)

    for i in range(1, ntil_today + 1):
        # Curve number: from a change in % to absolute units.
        if cnp[i] > 0.0:
            cntemp = changed(xcn, cnp[i])
            cntemp = min(cntemp, 98.0)
            # This tillage operation is not allowed to decrease the curve number.
            cntemp = max(f(cn), cntemp)
        else:
            cntemp = changed(xcn, cnp[i])
            # This tillage operation is not allowed to increase the curve number.
            cntemp = min(f(cn), cntemp)

        # The layers of each combination of implement layer and soil layer, down to the
        # tillage depth.
        bdtemp = [0.0] * (NL + 1)
        dltemp = [0.0] * (NL + 1)
        dstemp = [0.0] * (NL + 1)
        sattemp = [0.0] * (NL + 1)
        sctemp = [0.0] * (NL + 1)
        m = 1  # Layer of the implement
        ns = 1  # Soil layer
        till = True  # Within the tillage depth
        prev_depth = 0.0
        cumdepth = 0.0
        nlayri = NL
        for layer in range(1, NL + 1):  # Combined layer
            if ns > nlayr:
                nlayri = layer - 1
                break  # Below the soil profile

            # Depth and thickness of this layer before the tillage operation
            depth = f(xds[ns])
            if till:
                depth = min(depth, f(tdep[i]))
                if dep[i][m] > 0.0:
                    depth = min(depth, f(dep[i][m]))
            thick = f(depth - prev_depth)
            prev_depth = depth

            if till:
                if bdp[i][m] <= 0.0:
                    # The soil is loosened: the bulk density decreases.
                    bdtemp[layer] = changed(xbd[ns], bdp[i][m])
                    # This tillage operation is not allowed to increase the bulk density.
                    bdtemp[layer] = min(f(bd[ns]), bdtemp[layer])

                    # The saturated water content increases, and is not reduced.
                    sattemp[layer] = f(f(0.95) * f(1.0 - f(bdtemp[layer] / f(2.66))))
                    sattemp[layer] = max(f(sat[ns]), sattemp[layer])
                else:
                    # The soil is compacted: the bulk density increases.
                    bdtemp[layer] = changed(xbd[ns], bdp[i][m])
                    # This tillage operation is not allowed to decrease the bulk density.
                    bdtemp[layer] = max(f(bd[ns]), bdtemp[layer])

                    # The saturated water content decreases, and is not increased.
                    sattemp[layer] = f(f(0.95) * f(1.0 - f(bdtemp[layer] / f(2.66))))
                    sattemp[layer] = min(f(sat[ns]), sattemp[layer])

                # Hydraulic conductivity, unless it is missing. The Fortran code tests the
                # conductivity of the combined layer's number, not that of the soil layer.
                if sc_base[layer] > 0.0:
                    if swcnp[i][m] > 0.0:
                        # The soil is loosened: the conductivity increases.
                        sctemp[layer] = changed(xswcn[ns], swcnp[i][m])
                        # This tillage operation is not allowed to decrease it.
                        sctemp[layer] = max(f(swcn[ns]), sctemp[layer])
                    else:
                        # The soil is compacted: the conductivity decreases.
                        sctemp[layer] = changed(xswcn[ns], swcnp[i][m])
                        # This tillage operation is not allowed to increase it.
                        sctemp[layer] = min(f(swcn[ns]), sctemp[layer])
                else:
                    sctemp[layer] = sc_base[ns]

                dltemp[layer] = f(f(thick * f(xbd[ns])) / bdtemp[layer])
                cumdepth = f(cumdepth + dltemp[layer])
                dstemp[layer] = cumdepth

                if abs(xds[ns] - depth) < TOL:
                    xds[ns] = dstemp[layer]
                    if ns == 1:
                        xdl[ns] = xds[ns]
                    else:
                        xdl[ns] = f(xds[ns] - xds[ns - 1])
                    ns = ns + 1  # Next soil layer
                if abs(dep[i][m] - depth) < TOL:
                    m = m + 1  # Next layer of the implement
                if abs(tdep[i] - depth) < TOL:
                    till = False
                    # The tillage depth becomes the depth that was reached.
                    tdep[i] = depth
            else:
                # Below the tillage depth the soil keeps today's values.
                bdtemp[layer] = bd[ns]
                dltemp[layer] = thick
                cumdepth = f(cumdepth + thick)
                dstemp[layer] = cumdepth
                xds[ns] = cumdepth
                if ns == 1:
                    xdl[ns] = xds[ns]
                else:
                    xdl[ns] = f(xds[ns] - xds[ns - 1])
                sattemp[layer] = sat[ns]
                sctemp[layer] = swcn[ns]
                ns = ns + 1

        # From the combined layers to the soil layers. The values become those of the soil if
        # another tillage operation follows today.
        depths = dstemp[1 : nlayri + 1]
        target = xds[1 : nlayr + 1]
        xbd = one_based(lmatch(depths, bdtemp[1 : nlayri + 1], target, real=real), -99.0)
        xsat = one_based(lmatch(depths, sattemp[1 : nlayri + 1], target, real=real), -99.0)
        xswcn = one_based(lmatch(depths, sctemp[1 : nlayri + 1], target, real=real), -99.0)
        xcn = cntemp

        if dlayr is not None:
            # The thickness and bulk density of the top three layers before and after the
            # operation, to INFO.OUT
            before = (*dlayr[1:4], *bd[1:4], *bd_base[1:4])
            after = (*xdl[1:4], *xbd[1:4])
            info(
                "TILEVENT",
                [
                    "             -- Lyr Thick (cm)--  --Blk dens (g/cm3)- ---- SOM-BD --------",
                    "               DL1    DL2    DL3    BD1    BD2    BD3   BDS1   BDS2   BDS3",
                    "Before till" + "".join(f_fmt(value, 7, 3) for value in before),
                    "After till " + "".join(f_fmt(value, 7, 3) for value in after),
                ],
            )

    return xbd, xcn, xdl, xds, xsat, xswcn
