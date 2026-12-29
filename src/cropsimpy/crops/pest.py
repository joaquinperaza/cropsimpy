"""Pest and disease damage: the generic pest module that every crop model of DSSAT-CSM shares.

Fortran sources: ``Plant/Generic-Pest/PEST.for``, ``IPPEST.for``, ``IPPARM.for``,
``IPPROG.for``, ``LINDM.for``, ``PESTCP.for``, ``ASMDM.for``, ``SEEDDM.for``, ``VEGDM.for``,
``ROOTDM.for`` and ``OPPEST.for``; ``Utilities/READS.for`` (``PARSE_HEADERS``, ``IGNORE``,
``IGNORE2``); ``InputModule/ipexp.for`` (the name and the folder of the pest file).

The module needs two files:

- the **pest coefficient file** of the crop model (``SBGRO048.PST``, ``MZCER048.PST``...): each
  pest has a damage type (``PCTID``) and up to six coupling points (``PCPID``), the parts of
  the crop that it damages, each with a coefficient (``PDCF1``);
- the **FileT** of the experiment: the columns whose header is the code of a pest hold its
  level through the season (insects per square metre, a percentage of defoliation...).

Each day `Pest` interpolates the level of every pest (``LINDM``), turns the levels into damage
at the coupling points (``PESTCP``) and that damage into rates for the crop model: assimilate
(``ASMDM``), seeds and shells (``SEEDDM``), leaves, stems and nodes (``VEGDM``) and roots
(``ROOTDM``). The damage types are:

| ``PCTID`` | Meaning                                                               |
| --------- | --------------------------------------------------------------------- |
| 1         | absolute daily damage rate                                            |
| 2         | observed damage, as a percentage of all the leaf or stem ever grown   |
| 3         | daily damage rate, as a percentage                                    |
| 4         | absolute daily damage rate with preference and competition            |

`Pest` works on the variables that subroutine ``PEST`` takes as arguments, under their Fortran
names in lowercase: each crop model hands it an object that has them (CROPGRO its state,
CERES-Maize the few that it sets), as each one calls ``PEST`` with variables of its own.

DSSAT-CSM is compiled to stop on an array index out of bounds and on a division by zero. Where
the Fortran of this module can do either (a pest with a seventh coupling point, more than six
pest columns in a FileT, a preference of a pest whose coefficient is zero...), the routines
here raise ``IndexError``, ``ValueError`` or ``FloatingPointError`` with a message that says
what stops DSSAT-CSM.
"""

from importlib import resources
from os import PathLike
from pathlib import Path
from typing import Any

from cropsimpy.core.dates import timdif, y4k_doy, yr_doy
from cropsimpy.core.fortran import nint
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import crop_season, warning

MAXPEST = 500  # Maximum number of pests of a coefficient file (ModuleDefs)
NCOHORTS = 300  # Maximum number of cohorts (ModuleDefs)

# The pest coefficient files that DSSAT-CSM v4.8.6.4 distributes (Data/Pest). A crop model
# that asks for another one finds no file, and DSSAT-CSM stops.
DSSAT_PEST_FILES = frozenset(
    f"{name}048.PST"
    for name in (
        "BGGRO",
        "BHGRO",
        "BMFRM",
        "BNGRO",
        "BRFRM",
        "BRGRO",
        "BSCER",
        "CHGRO",
        "CIGRO",
        "COGRO",
        "CPGRO",
        "FBGRO",
        "GBGRO",
        "GYGRO",
        "LTGRO",
        "MLCER",
        "MZCER",
        "MZIXM",
        "PNGRO",
        "PPGRO",
        "QUGRO",
        "SBGRO",
        "SGCER",
        "SUOIL",
        "TMGRO",
        "VBGRO",
        "WHAPS",
    )
)

# REAL constants of the Fortran, which the comparisons need as DSSAT stores them
_1E4 = f(1.0e-4)
_1E6 = f(1.0e-6)
_001 = f(0.001)


def _divide(a: float, b: float, where: str) -> float:
    """Divide two REALs where the Fortran does not test the divisor first."""
    if b == 0.0:
        raise FloatingPointError(
            f"{where}: division by zero, on which DSSAT-CSM stops with a floating point exception"
        )
    return f(a / b)


def observation_file(source: Path, crop: str, kind: str = "T") -> Path:
    """Locate FileT (or FileA, ``kind`` "A") for a FileX without an explicit path (IPEXP)."""
    # IPEXP uses the code in the filename, including SQ for sequences and the
    # experiment's crop for fallow. The SDK also accepts arbitrary FileX names.
    ext = source.suffix
    code = ext[1:3] if len(ext) == 4 and ext[-1].upper() == "X" else crop
    suffix = f".{code}{kind}"
    # Try the literal Fortran spelling first, then conventional casing on Linux.
    for candidate in (suffix, suffix.upper(), suffix.lower()):
        path = source.with_suffix(candidate)
        if path.is_file():
            return path
    return source.with_suffix(suffix)


def pest_file(
    crop: str,
    model: str,
    folder: str | PathLike[str] | None = None,
    *,
    experiment_dir: Path | None = None,
) -> Path:
    """Return the pest coefficient file of a crop model (``FILEP`` and ``PATHPE`` of IPEXP).

    Its name is the crop code and the last three letters of the model with the version
    (``SB`` and ``CRGRO`` give ``SBGRO048.PST``). IPEXP first checks the run directory, then
    DSSAT's pest directory. We use the FileX directory as the run directory, also check
    beside FileT (``folder``) for standalone inputs, then use the packaged coefficients.

    A crop model without a pest file stops DSSAT-CSM when pests are simulated (``IPPARM``
    cannot open it, as with canola, ``CNGRO048.PST``): ``ValueError``. A file that DSSAT-CSM
    distributes and cropsimpy does not yet is ``NotImplementedError``.
    """
    filep = f"{crop.upper()}{model.upper()[2:5]}048.PST"
    for directory in (experiment_dir, folder):
        if directory is None:
            continue
        local = Path(directory) / filep
        if local.is_file():
            return local
    packaged = resources.files("cropsimpy") / "data" / filep
    if packaged.is_file():
        return Path(str(packaged))
    if filep in DSSAT_PEST_FILES:
        raise NotImplementedError(
            f"pests and diseases (DISES = Y): the pest coefficient file {filep} of DSSAT-CSM "
            "is not distributed with cropsimpy yet; put it beside the experiment"
        )
    raise ValueError(
        f"pests and diseases (DISES = Y): there is no pest coefficient file {filep}, neither "
        "beside the experiment nor in DSSAT-CSM, which stops (IPPARM cannot open the file)"
    )


def _real_field(text: str, decimals: int, what: str) -> float:
    """Read a REAL as an ``F`` edit descriptor does: blanks ignored, a blank field is zero."""
    text = text.replace(" ", "")
    if not text:
        return 0.0
    try:
        value = float(text) if "." in text else float(text) / 10.0**decimals
    except ValueError:
        raise ValueError(f"{what}: {text!r} is not a number: DSSAT-CSM stops") from None
    return f(value)


def ipparm(
    filepp: str | PathLike[str],
    codes: list[str] | None = None,
) -> tuple[list[str], list[int], list[list[str]], list[list[float]]]:
    """Read a pest coefficient file: the pests, their damage type and coupling points.

    ``codes`` are the pest codes of the file read before in the session. IPPARM starts the
    other arrays, but not ``PID``: a number that this file does not use keeps its old code.

    Returns ``pid``, ``pctid``, ``pcpid`` and ``pdcf1``, indexed from 1 by the number of the
    pest in the file and, the last two, by the coupling point (1 to 6). A coupling point that
    the file does not give is ``'xxxxx'``.
    """
    name = Path(filepp).name
    pid = list(codes) if codes is not None else ["     "] * (MAXPEST + 1)
    pctid = [0] * (MAXPEST + 1)
    pcpid = [["xxxxx"] * 7 for _ in range(MAXPEST + 1)]
    pdcf1 = [[0.0] * 7 for _ in range(MAXPEST + 1)]
    ln = cpn = 0
    for record in Path(filepp).read_text(encoding="latin-1").splitlines():
        # IGNORE: comments, blank lines and header lines are skipped. A line that starts a
        # section (`*` or `$`) returns ISECT = 2, which IPPARM does not read either.
        c200 = record[:200]
        if c200[:1] == chr(26):
            break
        if c200[:1] in ("*", "$", "!", "@") or not c200.strip():
            continue
        newlin = c200[:2].ljust(2)
        if newlin != "  ":
            # FORMAT(I2,1X,A5,1X,A20,1X,I1,1X,A5,1X,F10.5): first line of a pest
            try:
                ln = int(newlin)
                pctid_ln = int(c200[30:31] or "0") if c200[30:31].strip() else 0
            except ValueError:
                raise ValueError(f"{name}: cannot read {c200!r}: DSSAT-CSM stops") from None
            if not 1 <= ln <= MAXPEST:
                raise IndexError(f"{name}: pest number {ln} is out of bounds: DSSAT-CSM stops")
            pid[ln] = c200[3:8].ljust(5)
            pctid[ln] = pctid_ln
            cpn = 1
        else:
            # FORMAT(32X,A5,1X,F10.5): another coupling point of the pest
            cpn += 1
            if ln == 0 or cpn > 6:
                raise IndexError(
                    f"{name}: a coupling point without a pest, or a seventh coupling point "
                    "of a pest: DSSAT-CSM stops (index out of bounds in IPPARM)"
                )
        pcpid[ln][cpn] = c200[32:37].ljust(5)
        pdcf1[ln][cpn] = _real_field(c200[38:48], 5, name)
    return pid, pctid, pcpid, pdcf1


def _parse_headers(char: str, maxcol: int = 50) -> tuple[list[str], int, list[list[int]]]:
    """Split a header line into its columns (``PARSE_HEADERS`` of Utilities/READS.for).

    Returns the headers, their number and, for each one, the first and last character of its
    column (from 1). A column starts two characters after the header before it ends.
    """
    header = [""] * (maxcol + 1)
    col = [[0, 0, 0] for _ in range(maxcol + 1)]
    count = 0
    length = len(char.rstrip(" "))  # Don't use first character
    if length <= 1:
        return header, count, col

    count = 1
    col[count][1] = 1
    spaces = True  # Allows for multiple spaces between headers
    for i in range(2, length + 1):
        ch = char[i - 1]
        if ch == "!":
            length = i - 1
            break
        if ch == " ":
            if spaces:
                continue  # Treat multiple blanks as one
            col[count][2] = i - 1
            header[count] = char[col[count][1] - 1 : col[count][2]].lstrip(" ")[:15]
            count += 1
            if count > maxcol:
                raise IndexError(
                    f"more than {maxcol} columns in a header line of FileT: DSSAT-CSM stops"
                )
            col[count][1] = i + 1
            spaces = True
        else:
            spaces = False
    col[count][2] = length
    header[count] = char[col[count][1] - 1 : col[count][2]].lstrip(" ")[:15]
    header[1] = char[1 : col[1][2]].lstrip(" ")[:15]

    # Take out trailing periods from header names
    for i in range(1, count + 1):
        header[i] = header[i].rstrip(". ")
    return header, count, col


def ipprog(
    filet: str | PathLike[str],
    pid: list[str],
    yrplt: int,
    trtnum: int,
    multi: int = 1,
    rnmode: str = "B",
    yrdif: int = 0,
    first_weather_date: int = -99,
) -> tuple[list[list[int]], int, list[int], list[int], list[str], list[list[float]]]:
    """Read the pest observations of a treatment from the FileT of the experiment (``IPPROG``).

    Returns ``idap``, ``pcn``, ``pno``, ``pobs``, ``psthd`` and ``ypl``: the days after
    planting and the levels of each pest column (``idap[i][j]`` and ``ypl[i][j]``, observation
    ``j`` of column ``i``, both from 1), the number of pest columns (at most six), the number
    in the coefficient file of the pest of each column, its number of observations and its
    header.

    A column of the FileT is a pest column when its header is *part of* the code of a pest
    (``INDEX(PID(J),TRIM(HEAD)) > 0``): the first such pest takes it. Observations on or
    before the planting day are not read, values below zero are missing, and several values of
    a pest on one day are averaged. ``first_weather_date`` gives the century of the dates
    (`cropsimpy.core.dates.y4k_doy`).
    """
    path = Path(filet)
    # Initialize variables
    idap = [[0] * (MAXPEST + 1) for _ in range(7)]
    ypl = [[0.0] * (MAXPEST + 1) for _ in range(7)]
    pcol = [0] * 7
    pobs = [0] * 7
    rep = [1.0] * 7
    psthd = ["     "] * 7
    pno = [0] * 7
    c1d = [0] * 7
    c2d = [0] * 7
    pcn = 0
    count = count_f = 0
    header: list[str] = []
    col: list[list[int]] = []
    ampsave = ""

    records = iter(path.read_text(encoding="latin-1").splitlines())

    def read() -> str | None:
        record = next(records, None)
        return None if record is None else record[:200]

    def ignore2() -> tuple[int, str]:
        while True:
            chartest = read()
            if chartest is None:
                return 0, ""
            if chartest[:1] == "*":
                return 2, chartest  # Intermediate header found
            if chartest[:1] == "@":
                return 3, chartest  # Next tier encountered
            if chartest[:1] != "!" and chartest.strip():
                return 1, chartest  # Found a good line to read

    c200: str | None = " "
    label = 100
    while True:
        if label == 100:
            # Find a header line
            while c200[:1] != "@":
                c200 = read()
                if c200 is None:
                    break
            if c200 is None:
                break
            label = 200
        if label == 200:
            # Read headers from file T and compare them to pest headers in pest coefficient
            # file. If a header matches, record the data column in the PCOL array.
            ampsave = c200
            count = 0
            header, count_f, col = _parse_headers(c200)
            if count_f == 0:
                # IPPROG advances C200 only inside the loop below. A bare @ would
                # return to label 100 with the same header forever.
                raise ValueError(f"{path.name}: empty FileT header in IPPROG")
            for colnum in range(1, count_f + 1):
                c1, c2 = col[colnum][1], col[colnum][2]
                head = header[colnum][:6].rstrip(" ")  # Removes leading blanks in header
                for j in range(1, MAXPEST + 1):
                    if head in pid[j]:
                        pcn += 1  # Total pest count
                        count += 1  # Pest count this tier
                        if pcn > 6:
                            # PCOL, PSTHD, PNO and ROW of LINDM have six elements.
                            raise ValueError(
                                "DSSAT FileT supports at most six damage columns: with "
                                "more, DSSAT-CSM stops (index out of bounds in IPPROG)"
                            )
                        pcol[count] = colnum  # Column # this tier
                        psthd[pcn] = head[:5].ljust(5)  # Pest header
                        pno[pcn] = j  # Pest number from pest file
                        # Save the position of the pest-related columns
                        c1d[pcn] = c1  # beginning
                        c2d[pcn] = c2  # ending
                        break
                c200 = c200[6:200]
            label = 500
        # label 500: read in data for each column
        if count <= 0:
            # No pests in this tier of data, check for another tier of data
            label = 100
            continue
        # Pest/disease headers are present in this tier of data
        isect, c200 = ignore2()
        if isect == 0:
            break  # End of file
        if isect == 3 and c200.rstrip(" ") != ampsave.rstrip(" "):
            # New data tier found and it is not a repeated header
            label = 200
            continue
        if isect != 1:
            break  # The start of a section, or the same header again, ends the reading
        # ISECT=1 Good line found
        tr = yrpst = None
        for coln in range(1, count_f + 1):
            c1, c2 = col[coln][1], col[coln][2]
            try:
                if header[coln] == "TRNO":
                    tr = int(c200[c1 - 1 : c2 + 1].replace(",", " ").split()[0])
                elif header[coln] == "DATE":
                    yrpst = int(c200[c1 - 1 : c2].replace(",", " ").split()[0])
            except (ValueError, IndexError):
                raise ValueError(
                    f"{path.name}: cannot read the treatment or the date of {c200!r}: "
                    "DSSAT-CSM stops"
                ) from None
        if tr is None or yrpst is None:
            raise ValueError(f"{path.name}: a pest table needs the columns TRNO and DATE")
        if tr != trtnum:
            continue
        yrpst = y4k_doy(yrpst, first_weather_date)
        yr, ipst = yr_doy(yrpst)  # GH - Fix to handle
        yrpst = (yr + multi - 1) * 1000 + ipst  # GH - multiple yrs

        # Adjust for crop rotations
        if rnmode == "Q":
            yrpst = (yr + yrdif) * 1000 + ipst

        dapp = max(0, timdif(yrplt, yrpst))
        if dapp == 0:
            continue

        csave = c200
        for j in range(1, count + 1):  # Begin Pest do loop, this tier
            i = pcn - count + j  # counter for this tier
            # IPPROG takes the columns of the pest from C1D(J) and C2D(J), not from those of
            # pest I: in a second tier with pests it reads the columns of the first pests of
            # the file. The value is read with FORMAT(1X,F5.0) from one character before the
            # column: the five characters from the start of the column, or fewer if the
            # column is narrower.
            if c1d[j] < 2:
                raise IndexError(
                    f"{path.name}: a pest in the first column of a table: DSSAT-CSM stops "
                    "(substring out of bounds in IPPROG)"
                )
            cdata = _real_field(csave[c1d[j] - 1 : min(c1d[j] + 4, c2d[j])], 0, path.name)
            if cdata >= 0.0:  # Begin 'good data' if-construct
                pobs[i] += 1
                if pobs[i] > MAXPEST:
                    raise IndexError(
                        f"{path.name}: more than {MAXPEST} observations of a pest: DSSAT-CSM "
                        "stops (index out of bounds in IPPROG)"
                    )
                # Check for replicated values and average the values with the previous data
                # if there are replicated values
                if pobs[i] > 1 and dapp == idap[i][pobs[i] - 1]:
                    rep[i] = f(rep[i] + 1.0)
                    pobs[i] -= 1
                    ypl[i][pobs[i]] = f(f(f(ypl[i][pobs[i]] * f(rep[i] - 1.0)) + cdata) / rep[i])
                else:
                    ypl[i][pobs[i]] = cdata
                    idap[i][pobs[i]] = dapp
                    rep[i] = 1.0

    # End of file, check that a pest header was found
    if pcn <= 0:
        # No Pest/disease headers found -- print warning
        with crop_season():
            warning("IPPROG", ["No valid pest types found in T file:", path.name])
    return idap, pcn, pno, pobs, psthd, ypl


class Pest:
    """Subroutine ``PEST`` and the routines it calls, with the variables they keep (``SAVE``).

    The methods are the phases of the Fortran routine. Their argument ``a`` holds the
    arguments of ``PEST`` under their Fortran names in lowercase, besides the day (``das``,
    ``yrdoy``) and the soil layers (``nlayr``, ``dlayr``) that the routine takes from
    ``CONTROL`` and ``SOILPROP``:

    - read: ``arealf``, ``clw``, ``csw``, ``lagsd``, ``lngpeg``, ``nr2``, ``pgavl``, ``phtim``,
      ``pltpop``, ``rtwt``, ``sla``, ``sldot``, ``ssdot``, ``stmwt``, ``topwt``, ``wlfdot``,
      ``wtlf``, ``sdwt``;
    - changed: ``rlv``, ``sdno``, ``sheln``, ``wtsd``, ``wtshe`` and ``vstage``;
    - set: ``asmdot``, ``disla``, ``npltd``, ``ppltd``, ``sddes``, ``swidot``, ``wshidt``,
      ``wlidot``, ``wridot`` and ``wsidot``, and ``pdla`` and ``betals``, the diseased leaf
      area and its exponent that ``PESTCP`` leaves for the leaf photosynthesis of ``ETPHOT``
      (``CALL PUT('PDLABETA', ...)``).

    Arrays are indexed from 1.
    """

    def __init__(
        self,
        filepp: str | PathLike[str],
        filet: str | PathLike[str] | None,
        trtnum: int,
        yrplt: int,
        *,
        phthrs8: float = 0.0,
        multi: int = 1,
        rnmode: str = "B",
        yrdif: int = 0,
        first_weather_date: int = -99,
        pid: list[str] | None = None,
    ) -> None:
        """Read the pest coefficient file (the ``RUNINIT`` phase: ``IPPEST`` and ``IPPARM``).

        ``phthrs8`` is the photothermal time from flowering to the first seed of the cultivar
        (``FL-SD``), which ``IPPEST`` reads from the cultivar line. ``pid`` are the pest codes
        that the session has from the file read before (`ipparm`).
        """
        if filet is None or not Path(filet).is_file():
            raise ValueError(
                "pests and diseases (DISES = Y) need the FileT of the experiment, with the "
                "pest observations: DSSAT-CSM stops when it cannot open it (IPPROG)"
            )
        self.filet = Path(filet)
        self.trtnum = trtnum
        self.yrplt = yrplt
        self.phthrs8 = f(phthrs8)
        self.multi, self.rnmode, self.yrdif = multi, rnmode, yrdif
        self.first_weather_date = first_weather_date
        self.pid, self.pctid, self.pcpid, self.pdcf1 = ipparm(filepp, pid)
        self.pcn = 0
        # LINDM
        self.pl = [0.0] * 7
        self.row = [1] * 7
        # ROOTDM
        self.rtfrac = [0.0] * 21
        self.cumdep = 0.0
        # The thickness of the layers in the RATE phase, for the crop models that run
        # both phases of PEST together (`rate_layers`)
        self.rate_dlayr: list[float] | None = None

    # ------------------------------------------------------------------------------------
    # PEST
    # ------------------------------------------------------------------------------------
    def seasinit(self, a: Any) -> None:
        """Read the FileT and zero the damage (the ``SEASINIT`` phase)."""
        # Subroutine IPPROG reads FILET, the pest time series file.
        self.idap, self.pcn, self.pno, self.pobs, self.psthd, self.ypl = ipprog(
            self.filet, self.pid, self.yrplt, self.trtnum, self.multi, self.rnmode, self.yrdif,
            self.first_weather_date,
        )  # fmt: skip
        # Initialize whole plant factors
        self._pestcp_seasinit(a)
        # Initialize assimilate, seed, vegetative and root pest damage factors
        self.casm = 0.0
        a.asmdot = 0.0
        self._seeddm_seasinit(a)
        self._vegdm_seasinit(a)
        self._rootdm_seasinit(a)

    def rate_layers(self, dlayr: list[float]) -> None:
        """Take the thickness of the soil layers as the ``RATE`` phase of the day sees them.

        The CERES models and NWheat call ``PEST`` in their RATE phase and again in their
        INTEGR phase, and compute nothing else in between: cropsimpy runs both calls
        together, in INTEGR. The crop is the same in both, but the soil is not: SOILDYN
        changes the thickness of the layers of a tilled soil in its INTEGR phase, as the rain
        settles it. ROOTDM adds up the root length and shares it among the layers (``TRLV``,
        ``RTFRAC``) in RATE, with the layers of the day before, and takes it from each layer
        in INTEGR, with those of the day. The driver gives the first ones here, in the RATE
        phase of every day (``dlayr`` from 1).
        """
        self.rate_dlayr = dlayr

    def rate(self, a: Any) -> None:
        """Compute the damage of the day from the pest levels (the ``RATE`` phase)."""
        if self.pcn <= 0:
            return
        # Interpolate between pest damage factors to get today's pest level.
        dap = max(0, timdif(a.yrplt, a.yrdoy))
        try:
            self._lindm(dap)
            # Compute damage applied to each coupling point.
            self._pestcp_rate(a)
            self._seeddm_rate(a)
            # Call vegetative pest damage routine and compute damage rates
            self._vegdm_rate(a)
            # Call root pest damage routine and compute damage rates
            self._rootdm_rate(a)
        except (FloatingPointError, IndexError) as stop:
            # Where DSSAT-CSM stops: say on which day
            raise type(stop)(f"{stop}, on day {a.yrdoy}") from None

    def integr(self, a: Any) -> None:
        """Apply the damage that ``PEST`` itself applies (the ``INTEGR`` phase)."""
        if self.pcn <= 0:
            return
        # Call assimilative damage routine to update assimilative damage variables.
        self._asmdm_integr(a)
        # Call routine to apply damage to seed and shell
        self._seeddm_integr(a)
        # Call routine to apply damage to leaf and stem
        self._vegdm_integr(a)
        # Call root pest damage routine and compute damage factors
        self._rootdm_integr(a)

    # ------------------------------------------------------------------------------------
    # LINDM
    # ------------------------------------------------------------------------------------
    def _lindm(self, dap: int) -> None:
        """Interpolate linearly between the pest observations."""
        pl, row, idap, ypl = self.pl, self.row, self.idap, self.ypl
        # Initialize variables
        if dap <= 1:
            for i in range(1, 7):
                pl[i] = 0.0
                row[i] = 1
        # Linearly interpolate pest levels daily
        for i in range(1, self.pcn + 1):
            # Increment Row Counter
            while idap[i][row[i]] < 0:
                row[i] += 1
            if dap > idap[i][row[i]] and idap[i][row[i]] > 0:
                row[i] += 1
            if dap < idap[i][1]:
                # Set beginning of interpolation to zero
                pl[i] = 0.0
            elif dap == idap[i][1]:
                # Set First Interpolated Value if idap(I,1) = 1
                pl[i] = ypl[i][row[i]]
                row[i] += 1
            elif row[i] > 1:
                # Linear Interpolation. LINDM adds a REAL increment each day: at an
                # observation the level can differ from the value of the file by a few ulps.
                rise = f(ypl[i][row[i]] - ypl[i][row[i] - 1])
                runn = float(idap[i][row[i]] - idap[i][row[i] - 1])
                slope = _divide(rise, runn, "LINDM")
                if dap <= 1 and idap[i][row[i] - 1] < 0:
                    # Set first interpolated value if idap < 0, that is there is some pest
                    # data before planting date. IPPROG never stores such a day.
                    pl[i] = f(ypl[i][row[i] - 1] + f(slope * float(dap - idap[i][row[i] - 1])))
                elif dap <= idap[i][row[i]]:
                    pl[i] = f(pl[i] + slope)
            # Set all damage to zero after last user entered value for damage
            if dap > idap[i][row[i]]:
                pl[i] = 0.0

    # ------------------------------------------------------------------------------------
    # PESTCP
    # ------------------------------------------------------------------------------------
    def _pestcp_zero(self) -> None:
        # -- Leaf Variables --
        self.tlfad = self.tlfmd = self.plfad = self.plfmd = 0.0
        self.pclmt = self.pclma = self.pdla = self.tdla = 0.0
        self.pvstgd = self.vstgd = 0.0
        # -- Stem Variables --
        self.wstmd = self.pstmd = self.pcstmd = 0.0
        # -- Root Variables --
        self.wrtmd = self.prtmd = self.trtlv = self.prtlv = 0.0
        self.prtlf = self.trtlf = self.prlv = 0.0
        # -- Seed Variables --
        self.nsdds = self.psdds = self.nsddm = self.psddm = 0.0
        self.nsddl = self.psddl = self.wsdds = self.wsddm = self.wsddl = 0.0
        self.wsdd = self.psdd = 0.0
        # -- Shell Variables --
        self.nshds = self.nshdm = self.nshdl = 0.0
        self.pshds = self.pshdm = self.pshdl = 0.0
        self.wshds = self.wshdm = self.wshdl = 0.0
        # -- Weed Leaf Area Variables --
        self.laiw = self.plaiw = 0.0
        # -- Photosynthesis Variables --
        self.tpsr = self.ppsr = 0.0

    def _pestcp_seasinit(self, a: Any) -> None:
        self.cppltd = 0.0
        self.pl = [0.0] * 7
        self._pestcp_zero()
        a.pdla = 0.0  # CALL PUT('PDLABETA','PDLA',0.0)
        # -- Whole Plant Variables --
        a.npltd = 0.0
        a.ppltd = 0.0

    def _pestcp_rate(self, a: Any) -> None:
        """Compute the damage to be applied to each coupling point."""
        v = self
        # Initialize coupling point damage variables each day of simulation
        v._pestcp_zero()
        npltd = 0.0
        ppltd = 0.0
        wtlf, sla, stmwt, rtwt = a.wtlf, a.sla, a.stmwt, a.rtwt
        pltpop, topwt, vstage = a.pltpop, a.topwt, a.vstage

        # PEST LOOP: K increments through pests in FILET.
        for k in range(1, v.pcn + 1):
            # Variable PNO(K) refers to the pest number from FILEP.
            i = v.pno[k]
            pctid = v.pctid[i]
            # Bypass pest coupling point loop if pest damage characterization method is
            # invalid (PCTID>4 or PCTID<1).
            if not 0 < pctid <= 4:
                continue
            plk = v.pl[k]
            remdam = 0.0
            # COUPLING POINT LOOP: J increments through coupling points in pest coefficient
            # file.
            for j in range(1, 7):
                cp = v.pcpid[i][j]
                if cp == "xxxxx":
                    break
                pdcf1 = v.pdcf1[i][j]
                dam = 0.0
                if pctid == 1:
                    # Compute damage without preference and competition
                    dam = f(plk * pdcf1)
                elif pctid == 2:
                    # Observed percent leaf or stem damage selected
                    dam = f(plk * pdcf1)
                    # If leaf damage is specified as percent of total leaf mass produced
                    # (WTLF + SENESENCE), then the internal damage variable is PCLMT
                    if "LMD" in cp or "LAD" in cp:
                        v.pclmt = f(v.pclmt + dam)
                    # Observed percent stem damage
                    if "SMD" in cp:
                        v.pcstmd = f(v.pcstmd + dam)
                elif pctid == 3:
                    # Apply damage as percent damage rate per day
                    dam = f(plk * pdcf1)

                    if "LAD" in cp:
                        v.plfad = f(v.plfad + dam)
                    if "LMD" in cp:
                        v.plfmd = f(v.plfmd + dam)
                    if "SMD" in cp:
                        v.pstmd = f(v.pstmd + dam)
                    if "RMD" in cp:
                        v.prtmd = f(v.prtmd + dam)
                    if "RLV" in cp:
                        v.prtlv = f(v.prtlv + dam)
                    if "RLF" in cp:
                        v.prtlf = f(v.prtlf + dam)
                    if "SDNS" in cp:
                        v.psdds = f(v.psdds + dam)
                    if "SDNL" in cp:
                        v.psddl = f(v.psddl + dam)
                    if "SDNM" in cp:
                        v.psddm = f(v.psddm + dam)

                    # SDMS, SDMM and SDML hold SDM too.
                    if "SDM" in cp:
                        v.psdd = f(v.psdd + dam)

                    if "SDMS" in cp:
                        v.psdds = f(v.psdds + dam)
                    if "SDMM" in cp:
                        v.psddm = f(v.psddm + dam)
                    if "SDML" in cp:
                        v.psddl = f(v.psddl + dam)
                    if "SHNS" in cp:
                        v.pshds = f(v.pshds + dam)
                    if "SHNM" in cp:
                        v.pshdm = f(v.pshdm + dam)
                    if "SHNL" in cp:
                        v.pshdl = f(v.pshdl + dam)
                    if "SHMS" in cp:
                        v.pshds = f(v.pshds + dam)
                    if "SHMM" in cp:
                        v.pshdm = f(v.pshdm + dam)
                    if "SHML" in cp:
                        v.pshdl = f(v.pshdl + dam)

                    if "VSTG" in cp:
                        v.pvstgd = f(v.pvstgd + dam)
                    if "WPD" in cp:
                        ppltd = f(ppltd + dam)
                        ppltd = min(f(100.0), ppltd)
                        v.cppltd = f(v.cppltd + ppltd)
                        v.plfmd = f(v.plfmd + dam)
                        v.pstmd = f(v.pstmd + dam)
                        v.prtmd = f(v.prtmd + dam)

                        v.psdd = f(v.psdd + dam)

                        v.psdds = f(v.psdds + dam)
                        v.psddl = f(v.psddl + dam)
                        v.psddm = f(v.psddm + dam)
                        v.pshds = f(v.pshds + dam)
                        v.pshdl = f(v.pshdl + dam)
                        v.pshdm = f(v.pshdm + dam)

                    if "PPLD" in cp:
                        ppltd = f(ppltd + dam)
                        ppltd = min(f(100.0), ppltd)
                        v.cppltd = f(v.cppltd + ppltd)
                        v.prlv = f(v.prlv + dam)

                    if "PPDN" in cp:
                        v.psdds = f(v.psdds + dam)
                        v.psddl = f(v.psddl + dam)
                        v.psddm = f(v.psddm + dam)
                        v.pshds = f(v.pshds + dam)
                        v.pshdl = f(v.pshdl + dam)
                        v.pshdm = f(v.pshdm + dam)

                    if "WLA" in cp:
                        # Note: PLAIW is calculated here, but not used anywhere.
                        v.plaiw = f(v.plaiw + dam)

                    if "PDLA" in cp:
                        # The exponent is the coefficient and the diseased area the level of
                        # the pest, not its damage. BETA is never set back.
                        a.betals = pdcf1  # CALL PUT('PDLABETA','BETA',BETALS)
                        a.pdla = plk  # CALL PUT('PDLABETA','PDLA',PNPDLA)
                        v.pdla = f(v.pdla + dam)

                    if "ASM" in cp:
                        # Accumulate daily percentages
                        v.ppsr = f(1.0 - f(f(1.0 - v.ppsr) * f(1.0 - dam)))

                    # Mowing option
                    if "TOPWT" in cp:
                        if topwt > _1E4 and topwt > f(plk / 10.0):
                            # Determine the fraction of the top weight that will be removed
                            # by mowing. Include an IF statement to protect against the
                            # condition that PL=0 (fileT with grazing or mowing has a
                            # sequence of zero damage - real damage - zero damage), would
                            # otherwise result in 100% damage.
                            if plk > _1E6:
                                dam = f(f(f(f(topwt - f(plk / 10.0)) / topwt) * 100.0) * pdcf1)
                            else:
                                dam = 0.0
                        else:
                            dam = 0.0
                        # Set the top weight to the desired value after mowing. This also
                        # corrects the LAI in subroutine VEGDM.
                        v.plfmd = f(v.plfmd + dam)
                        v.pstmd = f(v.pstmd + dam)
                        v.pvstgd = f(v.pvstgd + dam)
                else:  # pctid == 4
                    # Compute preference and competition. If there is not a coupling point
                    # following this one, then there is not a subsequent preference. Thus,
                    # do not apply the competition algorithm. Apply remaining damage to the
                    # current coupling point.
                    dam = 0.0
                    pdam = 0.0
                    ddam = 0.0
                    if plk < _1E4:
                        continue
                    # Compute food source mass or number available for consumption
                    fsm = 0.0
                    if "LAD" in cp:
                        fsm = f(f(wtlf * sla) / 10000.0)
                    if "LMD" in cp:
                        fsm = wtlf
                    if "SMD" in cp:
                        fsm = stmwt
                    if "RMD" in cp:
                        fsm = rtwt
                    if "SDNS" in cp:
                        fsm = v.tsdnos
                    if "SDNL" in cp:
                        fsm = v.tsdnol
                    if "SDNM" in cp:
                        fsm = v.tsdnom
                    if "SDMS" in cp:
                        fsm = v.tsdwts
                    if "SDML" in cp:
                        fsm = v.tsdwtl
                    if "SDMM" in cp:
                        fsm = v.tsdwtm
                    if "SHNS" in cp:
                        fsm = v.tshnos
                    if "SHNL" in cp:
                        fsm = v.tshnol
                    if "SHNM" in cp:
                        fsm = v.tshnom
                    if "SHMS" in cp:
                        fsm = v.tshwts
                    if "SHML" in cp:
                        fsm = v.tshwtl
                    if "SHMM" in cp:
                        fsm = v.tshwtm
                    if "VSTG" in cp:
                        fsm = vstage

                    # For first coupling point, potential damage (DDAM) equals entire pest
                    # level times the feeding rate. For subsequent coupling points,
                    # potential damage equals remaining damage available.
                    ddam = f(plk * pdcf1) if j == 1 else remdam
                    # Compute actual damage to be applied (DAM)
                    if fsm > _1E4:
                        if f(ddam / fsm) < 40.0:
                            pdam = _exp(f(-ddam / fsm))
                        else:
                            pdam = 0.0
                        dam = f(fsm * f(1.0 - pdam))
                    # REMDAM = Remaining potential damage for next coupling point
                    if j == 6:
                        raise IndexError(
                            "PESTCP: a pest with preference and competition (damage type 4) "
                            "and six coupling points: DSSAT-CSM stops (index out of bounds)"
                        )
                    if v.pcpid[i][j + 1] != "xxxxx":
                        remdam = _divide(
                            f(f(ddam - dam) * v.pdcf1[i][j + 1]), pdcf1, "PESTCP (REMDAM)"
                        )
                    else:
                        remdam = 0.0

                if pctid in (1, 4):
                    # Apply damage in absolute units with or without pest preference and
                    # competition effects.
                    if "LMD" in cp:
                        v.tlfmd = f(v.tlfmd + dam)
                    if "LAD" in cp:
                        v.tlfad = f(v.tlfad + dam)
                    if "PDLA" in cp:
                        v.tdla = f(v.tdla + dam)
                    if "SMD" in cp:
                        v.wstmd = f(v.wstmd + dam)
                    if "RMD" in cp:
                        v.wrtmd = f(v.wrtmd + dam)
                    if "RLV" in cp:
                        v.trtlv = f(v.trtlv + dam)
                    if "RLF" in cp:
                        v.trtlf = f(v.trtlf + dam)
                    if "SDNS" in cp:
                        v.nsdds = f(v.nsdds + dam)
                    if "SDNM" in cp:
                        v.nsddm = f(v.nsddm + dam)
                    if "SDNL" in cp:
                        v.nsddl = f(v.nsddl + dam)

                    # SDMS, SDMM and SDML hold SDM too.
                    if "SDM" in cp:
                        v.wsdd = f(v.wsdd + dam)

                    if "SDMS" in cp:
                        v.wsdds = f(v.wsdds + dam)
                    if "SDMM" in cp:
                        v.wsddm = f(v.wsddm + dam)
                    if "SDML" in cp:
                        v.wsddl = f(v.wsddl + dam)
                    if "SHNS" in cp:
                        v.nshds = f(v.nshds + dam)
                    if "SHNM" in cp:
                        v.nshdm = f(v.nshdm + dam)
                    if "SHNL" in cp:
                        v.nshdl = f(v.nshdl + dam)
                    if "SHMS" in cp:
                        v.wshds = f(v.wshds + dam)
                    if "SHMM" in cp:
                        v.wshdm = f(v.wshdm + dam)
                    if "SHML" in cp:
                        v.wshdl = f(v.wshdl + dam)
                    # Note: LAIW is calculated here, but not used anywhere.
                    if "WLA" in cp:
                        v.laiw = f(v.laiw + dam)

                    if "VSTG" in cp:
                        v.vstgd = f(v.vstgd + dam)
                    if "ASM" in cp:
                        v.tpsr = f(v.tpsr + dam)
                    if "WPD" in cp:
                        npltd = dam
                        if pltpop > _1E4:
                            ppltd = f(ppltd + f(f(100.0 * npltd) / pltpop))
                        ppltd = min(ppltd, f(100.0))
                        v.cppltd = f(v.cppltd + ppltd)
                        v.plfmd = f(v.plfmd + ppltd)
                        v.pstmd = f(v.pstmd + ppltd)
                        v.prtmd = f(v.prtmd + ppltd)

                        v.psdds = f(v.psdds + ppltd)
                        v.psddl = f(v.psddl + ppltd)
                        v.psddm = f(v.psddm + ppltd)
                        v.pshds = f(v.pshds + ppltd)
                        v.pshdl = f(v.pshdl + ppltd)
                        v.pshdm = f(v.pshdm + ppltd)
                    # WPDM holds WPD too: the plants of WPDM are counted twice.
                    if "WPDM" in cp:
                        npltd = dam
                        if pltpop > _1E4:
                            ppltd = f(ppltd + f(f(100.0 * npltd) / pltpop))
                        ppltd = min(ppltd, f(100.0))
                        v.cppltd = f(v.cppltd + ppltd)

        a.npltd = npltd
        a.ppltd = ppltd

    # ------------------------------------------------------------------------------------
    # ASMDM
    # ------------------------------------------------------------------------------------
    def _asmdm_integr(self, a: Any) -> None:
        """Calculate the assimilate damage due to pests."""
        pgavl = a.pgavl
        tpsr, ppsr = self.tpsr, self.ppsr
        asmdot = 0.0

        tpsr = max(0.0, pgavl) if tpsr > pgavl else max(0.0, tpsr)

        ppsr = f(100.0) if ppsr > 100.0 else max(0.0, ppsr)

        tpsr = f(tpsr + f(f(ppsr * pgavl) / 100.0))
        tpsr = max(0.0, pgavl) if tpsr > pgavl else max(0.0, tpsr)

        asmdot = f(asmdot + tpsr)
        self.casm = f(self.casm + tpsr)
        self.tpsr, self.ppsr = tpsr, ppsr
        a.asmdot = asmdot

    # ------------------------------------------------------------------------------------
    # SEEDDM
    # ------------------------------------------------------------------------------------
    def _seeddm_totals_zero(self) -> None:
        self.tsdwts = self.tsdnos = self.tshwts = self.tshnos = 0.0
        self.tsdwtl = self.tsdnol = self.tshwtl = self.tshnol = 0.0
        self.tsdwtm = self.tsdnom = self.tshwtm = self.tshnom = 0.0

    def _seeddm_seasinit(self, a: Any) -> None:
        self.sdwdes = [0.0] * (NCOHORTS + 1)
        self.sdndes = [0.0] * (NCOHORTS + 1)
        self.shwdes = [0.0] * (NCOHORTS + 1)
        self.shndes = [0.0] * (NCOHORTS + 1)
        a.sddes = [0.0] * (NCOHORTS + 1)

        self.sdidot = 0.0
        self.shidot = 0.0
        a.swidot = 0.0
        a.wshidt = 0.0

        self._seeddm_totals_zero()

        self.csdm = self.csdn = self.cshm = self.cshn = 0.0

    def _cohorts(self, a: Any) -> int:
        """Return the last cohort of the loops of SEEDDM, ``DAS - NR2 - 1``.

        A crop model without cohorts (``a.phtim`` is None: the CERES models, whose arrays
        stay at zero) has no cohort to loop over: every term of the loops would be zero.
        """
        last = a.das - a.nr2 - 1
        if last >= 1 and last + 1 > NCOHORTS:
            raise IndexError(
                f"SEEDDM: day {a.das} of the simulation is more than {NCOHORTS} days after "
                "the day of the first pod (NR2, which the CERES models leave at zero): "
                "DSSAT-CSM stops (index of PHTIM out of bounds)"
            )
        return last if a.phtim is not None else 0

    def _seeddm_rate(self, a: Any) -> None:
        """Calculate the pest damage in seed and shells."""
        v = self
        phtim, wtsd, wtshe, sdno, sheln, sddes = (
            a.phtim, a.wtsd, a.wtshe, a.sdno, a.sheln, a.sddes,
        )  # fmt: skip
        lagsd, lngpeg, phthrs8 = a.lagsd, a.lngpeg, v.phthrs8
        v.sdidot = 0.0
        v.shidot = 0.0
        swidot = 0.0
        wshidt = 0.0

        v.sdwdes = sdwdes = [0.0] * (NCOHORTS + 1)
        v.sdndes = sdndes = [0.0] * (NCOHORTS + 1)
        v.shwdes = shwdes = [0.0] * (NCOHORTS + 1)
        v.shndes = shndes = [0.0] * (NCOHORTS + 1)

        tsdwts = tsdnos = tshwts = tshnos = 0.0
        tsdwtl = tsdnol = tshwtl = tshnol = 0.0
        tsdwtm = tsdnom = tshwtm = tshnom = 0.0

        # Compute total seed and shell mass and number for small, large and mature pod
        # classes.
        last = v._cohorts(a)
        for npp in range(1, last + 1):
            page = f(phtim[last + 1] - phtim[npp])
            # Count small seed cohorts less than LAGSD (R3) old
            if wtsd[npp] < _001 and sdno[npp] > 0.0:
                tsdwts = f(tsdwts + wtsd[npp])
                tsdnos = f(tsdnos + sdno[npp])
                tshwts = f(tshwts + wtshe[npp])
                tshnos = f(tshnos + sheln[npp])
            # Count large seed cohorts between small and full pod (R6)
            if wtsd[npp] > 0.0 and page >= lagsd and page < phthrs8:
                tsdwtl = f(tsdwtl + wtsd[npp])
                tsdnol = f(tsdnol + sdno[npp])
                tshwtl = f(tshwtl + wtshe[npp])
                tshnol = f(tshnol + sheln[npp])
            # Count mature cohorts that are older than full pod (R6)
            if page > phthrs8:
                tsdwtm = f(tsdwtm + wtsd[npp])
                tsdnom = f(tsdnom + sdno[npp])
                tshwtm = f(tshwtm + wtshe[npp])
                tshnom = f(tshnom + sheln[npp])

        tsdnos = max(0.0, tsdnos)
        tsdwts = max(0.0, tsdwts)
        tshnos = max(0.0, tshnos)
        tshwts = max(0.0, tshwts)

        tsdnol = max(0.0, tsdnol)
        tsdwtl = max(0.0, tsdwtl)
        tshnol = max(0.0, tshnol)
        tshwtl = max(0.0, tshwtl)

        tsdnom = max(0.0, tsdnom)
        tsdwtm = max(0.0, tsdwtm)
        tshnom = max(0.0, tshnom)
        tshwtm = max(0.0, tshwtm)

        psdds, psddl, psddm = v.psdds, v.psddl, v.psddm
        pshds, pshdl, pshdm = v.pshds, v.pshdl, v.pshdm
        nsdds, nsddl, nsddm = v.nsdds, v.nsddl, v.nsddm
        nshds, nshdl, nshdm = v.nshds, v.nshdl, v.nshdm
        wsdds, wsddl, wsddm = v.wsdds, v.wsddl, v.wsddm
        wshds, wshdl, wshdm = v.wshds, v.wshdl, v.wshdm

        # Loop through cohorts and apply damage
        for npp in range(1, last + 1):
            page = f(phtim[last + 1] - phtim[npp])

            # Apply damage as percent of seed number or seed mass
            if psdds > 0.0 and wtsd[npp] < _1E4 and sdno[npp] > 0.0:
                sdwdes[npp] = f(sdwdes[npp] + f(f(psdds * wtsd[npp]) / 100.0))
                sdndes[npp] = f(sdndes[npp] + f(f(psdds * sdno[npp]) / 100.0))
                if pshds < _001 and nshds < _001:
                    sddes[npp] = f(sddes[npp] + f(f(psdds * sdno[npp]) / 100.0))

            if psddl > 0.0 and page >= lagsd and page < phthrs8:
                sdwdes[npp] = f(sdwdes[npp] + f(f(psddl * wtsd[npp]) / 100.0))
                sdndes[npp] = f(sdndes[npp] + f(f(psddl * sdno[npp]) / 100.0))
                if pshdl < _001 and nshdl < _001:
                    sddes[npp] = f(sddes[npp] + f(f(psddl * sdno[npp]) / 100.0))

            if psddm > 0.0 and page > phthrs8:
                sdwdes[npp] = f(sdwdes[npp] + f(f(psddm * wtsd[npp]) / 100.0))
                sdndes[npp] = f(sdndes[npp] + f(f(psddm * sdno[npp]) / 100.0))
                if pshdm < _001 and nshdm < _001:
                    sddes[npp] = f(sddes[npp] + f(f(psddm * sdno[npp]) / 100.0))

            # Apply damage as number of seed/m2
            if nsdds > 0.0 and wtsd[npp] < _1E4 and sdno[npp] > 0.0 and tsdnos > 0.0:
                nsdds = min(nsdds, tsdnos)
                sdwdes[npp] = f(sdwdes[npp] + f(f(wtsd[npp] * nsdds) / tsdnos))
                sdndes[npp] = f(sdndes[npp] + f(f(sdno[npp] * nsdds) / tsdnos))
                if pshds < _001 and nshds < _001:
                    sddes[npp] = f(sddes[npp] + f(f(nsdds * sdno[npp]) / tsdnos))

            if nsddl > 0.0 and page >= lagsd and page < phthrs8 and tsdnol > 0.0:
                nsddl = min(nsddl, tsdnol)
                sdwdes[npp] = f(sdwdes[npp] + f(f(wtsd[npp] * nsddl) / tsdnol))
                sdndes[npp] = f(sdndes[npp] + f(f(sdno[npp] * nsddl) / tsdnol))
                # The Fortran tests the mature shells (NSHDM) here, not the large ones.
                if pshdl < _001 and nshdm < _001:
                    sddes[npp] = f(sddes[npp] + f(f(nsddl * sdno[npp]) / tsdnol))

            if nsddm > 0.0 and page > phthrs8 and tsdnom > 0.0:
                nsddm = min(nsddm, tsdnom)
                sdwdes[npp] = f(sdwdes[npp] + f(f(wtsd[npp] * nsddm) / tsdnom))
                sdndes[npp] = f(sdndes[npp] + f(f(sdno[npp] * nsddm) / tsdnom))
                if pshdm < _001 and nshdm < _001:
                    sddes[npp] = f(sddes[npp] + f(f(nsddm * sdno[npp]) / tsdnom))

            # Apply damage as mass of seed
            if wtsd[npp] > _001:
                wps = f(sdno[npp] / wtsd[npp])

                if wsdds > 0.0 and page < lagsd and page > lngpeg and tsdnos > 0.0:
                    wsdds = min(wsdds, tsdwts)
                    sdwdes[npp] = f(sdwdes[npp] + f(f(wsdds * sdno[npp]) / tsdnos))
                    sdndes[npp] = f(sdndes[npp] + f(f(f(wsdds * sdno[npp]) * wps) / tsdnos))
                    if pshds > 0.0 and nshds > 0.0 and tsdwts > _1E4:
                        sddes[npp] = f(sddes[npp] + f(f(f(wps * wsdds) * sdno[npp]) / tsdnos))

                if wsddl > 0.0 and page >= lagsd and page < phthrs8 and tsdnol > 0.0:
                    wsddl = min(wsddl, tsdwtl)
                    sdwdes[npp] = f(sdwdes[npp] + f(f(wsddl * sdno[npp]) / tsdnol))
                    sdndes[npp] = f(sdndes[npp] + f(f(f(wsddl * sdno[npp]) * wps) / tsdnol))
                    if pshdl > 0.0 and nshdl > 0.0:
                        sddes[npp] = f(sddes[npp] + f(f(f(wps * wsddl) * sdno[npp]) / tsdnol))

                if wsddm > 0.0 and page > phthrs8 and tsdnom > 0.0:
                    wsddm = min(wsddm, tsdwtm)
                    sdwdes[npp] = f(sdwdes[npp] + f(f(wsddm * sdno[npp]) / tsdnom))
                    sdndes[npp] = f(sdndes[npp] + f(f(f(wsddm * sdno[npp]) * wps) / tsdnom))
                    if pshdm > 0.0 and nshdm > 0.0:
                        sddes[npp] = f(sddes[npp] + f(f(f(wps * wsddm) * sdno[npp]) / tsdnom))

            # Apply damage as percent shell mass
            if pshds > 0.0 and page > lngpeg and page < lagsd:
                shwdes[npp] = f(shwdes[npp] + f(f(pshds * wtshe[npp]) / 100.0))
                shndes[npp] = f(shndes[npp] + f(f(pshds * sheln[npp]) / 100.0))

            if pshdl > 0.0 and page >= lagsd and page < phthrs8:
                shwdes[npp] = f(shwdes[npp] + f(f(pshdl * wtshe[npp]) / 100.0))
                shndes[npp] = f(shndes[npp] + f(f(pshdl * sheln[npp]) / 100.0))

            if pshdm > 0.0 and page >= phthrs8:
                shwdes[npp] = f(shwdes[npp] + f(f(pshdm * wtshe[npp]) / 100.0))
                shndes[npp] = f(shndes[npp] + f(f(pshdm * sheln[npp]) / 100.0))

            # Apply damage as number of shells /m2
            if nshds > 0.0 and page > lngpeg and page < lagsd and tshnos > 0.0:
                nshds = min(nshds, tshnos)
                shwdes[npp] = f(shwdes[npp] + f(f(wtshe[npp] * nshds) / tshnos))
                shndes[npp] = f(shndes[npp] + f(f(sheln[npp] * nshds) / tshnos))

            if nshdl > 0.0 and page > lagsd and page < phthrs8 and tshnol > 0:
                nshdl = min(nshdl, tshnol)
                shwdes[npp] = f(shwdes[npp] + f(f(wtshe[npp] * nshdl) / tshnol))
                shndes[npp] = f(shndes[npp] + f(f(sheln[npp] * nshdl) / tshnol))

            if nshdm > 0.0 and page > phthrs8 and tshnom > 0.0:
                nshdm = min(nshdm, tshnom)
                shwdes[npp] = f(shwdes[npp] + f(f(wtshe[npp] * nshdm) / tshnom))
                shndes[npp] = f(shndes[npp] + f(f(sheln[npp] * nshdm) / tshnom))

            # Apply damage as weight of shell /m2. The Fortran tests the number of shells
            # of the class and divides by their mass and by the mass of the cohort.
            if wshds > 0.0 and page > lngpeg and page < lagsd and tshnos > 0.0:
                wshds = min(wshds, tshwts)
                dest = _divide(f(wshds * wtshe[npp]), tshwts, "SEEDDM (WSHDS)")
                shwdes[npp] = f(shwdes[npp] + dest)
                shndes[npp] = f(
                    shndes[npp] + _divide(f(dest * sheln[npp]), wtshe[npp], "SEEDDM (WSHDS)")
                )

            if wshdl > 0.0 and page > lagsd and page < phthrs8 and tshnol > 0.0:
                wshdl = min(wshdl, tshwtl)
                dest = _divide(f(wshdl * wtshe[npp]), tshwtl, "SEEDDM (WSHDL)")
                shwdes[npp] = f(shwdes[npp] + dest)
                shndes[npp] = f(
                    shndes[npp] + _divide(f(dest * sheln[npp]), wtshe[npp], "SEEDDM (WSHDL)")
                )

            if wshdm > 0.0 and page > phthrs8 and tshnom > 0.0:
                wshdm = min(wshdm, tshwtm)
                dest = _divide(f(wshdm * wtshe[npp]), tshwtm, "SEEDDM (WSHDM)")
                shwdes[npp] = f(shwdes[npp] + dest)
                shndes[npp] = f(
                    shndes[npp] + _divide(f(dest * sheln[npp]), wtshe[npp], "SEEDDM (WSHDM)")
                )

            # Check that mass and number destroyed are not greater than actual mass and
            # number.
            sdwdes[npp] = min(sdwdes[npp], wtsd[npp])
            sdndes[npp] = min(sdndes[npp], sdno[npp])
            shwdes[npp] = min(shwdes[npp], wtshe[npp])
            shndes[npp] = min(shndes[npp], sheln[npp])

            # Update daily total mass and number of seed and shell destroyed.
            swidot = f(swidot + sdwdes[npp])
            v.sdidot = f(v.sdidot + sdndes[npp])
            wshidt = f(wshidt + shwdes[npp])
            v.shidot = f(v.shidot + shndes[npp])

        # This section was added to compute seed damage in CERES MAIZE. The main difference
        # is that CERES assumes all seeds are the same age, thus there are no seed cohorts.
        # Apply damage as absolute (g seed/m2/d)
        if v.wsdd > 0:
            swidot = f(swidot + v.wsdd)
        # Apply damage as percent (%/d)
        if v.psdd > 0:
            swidot = f(swidot + f(a.sdwt * f(v.psdd / 100)))

        v.tsdwts, v.tsdnos, v.tshwts, v.tshnos = tsdwts, tsdnos, tshwts, tshnos
        v.tsdwtl, v.tsdnol, v.tshwtl, v.tshnol = tsdwtl, tsdnol, tshwtl, tshnol
        v.tsdwtm, v.tsdnom, v.tshwtm, v.tshnom = tsdwtm, tsdnom, tshwtm, tshnom
        v.nsdds, v.nsddl, v.nsddm = nsdds, nsddl, nsddm
        v.nshds, v.nshdl, v.nshdm = nshds, nshdl, nshdm
        v.wsdds, v.wsddl, v.wsddm = wsdds, wsddl, wsddm
        v.wshds, v.wshdl, v.wshdm = wshds, wshdl, wshdm
        a.swidot = swidot
        a.wshidt = wshidt

    def _seeddm_integr(self, a: Any) -> None:
        v = self
        v.csdm = f(v.csdm + a.swidot)
        v.csdn = f(v.csdn + v.sdidot)
        v.cshm = f(v.cshm + a.wshidt)
        v.cshn = f(v.cshn + v.shidot)

        wtsd, sdno, wtshe, sheln = a.wtsd, a.sdno, a.wtshe, a.sheln
        for npp in range(1, v._cohorts(a) + 1):
            wtsd[npp] = max(0.0, f(wtsd[npp] - v.sdwdes[npp]))
            sdno[npp] = max(0.0, f(sdno[npp] - v.sdndes[npp]))
            wtshe[npp] = max(0.0, f(wtshe[npp] - v.shwdes[npp]))
            sheln[npp] = max(0.0, f(sheln[npp] - v.shndes[npp]))

    # ------------------------------------------------------------------------------------
    # VEGDM
    # ------------------------------------------------------------------------------------
    def _vegdm_seasinit(self, a: Any) -> None:
        self.clsen = self.clfrz = 0.0
        self.clai = self.clfm = self.cstem = 0.0

        a.wsidot = 0.0
        a.wlidot = 0.0
        self.laidot = 0.0
        a.disla = 0.0
        self.dislap = 0.0

    def _vegdm_rate(self, a: Any) -> None:
        """Calculate the reduction in vegetative mass due to pest damage."""
        v = self
        wtlf, stmwt, sla = a.wtlf, a.stmwt, a.sla
        wsidot = 0.0
        wlidot = 0.0
        laidot = 0.0
        disla = 0.0

        # Desired observed cumulative stem damage. When stem damage is reported as percent
        # reduction of total cumulative stem mass produced, use this section. The total
        # stem mass produced is CSW. Part of the observed damage comes from senesence and
        # part from pests.
        if v.pcstmd > 0.0:
            # Desired stem mass DSTEM after cumulative damage
            dstem = f(a.csw * f(1.0 - f(v.pcstmd / 100.0)))
            if f(stmwt - a.ssdot) > dstem:
                sdam = f(f(stmwt - a.ssdot) - dstem)
            else:
                sdam = 0.0
            wsidot = f(wsidot + sdam)

        # Percent daily stem damage
        if v.pstmd > 0.0:
            sdam = f(f(v.pstmd * stmwt) / 100.0)
            wsidot = f(wsidot + sdam)
        # Absolute daily amount of stem mass damaged
        if v.wstmd > 0.0:
            sdam = min(v.wstmd, stmwt)
            wsidot = f(wsidot + sdam)

        wsidot = max(0.0, wsidot)
        wsidot = min(wsidot, stmwt)

        # Absolute daily leaf damage
        if v.tlfad > 0.0 and sla > 0.0:
            laidam = min(v.tlfad, f(f(wtlf * sla) / 10000.0))
            ldam = f(f(laidam * 10000.0) / sla)
            wlidot = f(wlidot + ldam)
            laidot = f(laidot + laidam)

        if v.tlfmd > 0.0:
            ldam = min(v.tlfmd, wtlf)
            laidam = f(f(ldam * sla) / 10000.0)
            wlidot = f(wlidot + ldam)
            laidot = f(laidot + laidam)
        # Percent daily leaf damage
        if v.plfad > 0.0:
            ldam = f(wtlf * f(v.plfad / 100.0))
            laidam = f(f(ldam * sla) / 10000.0)
            wlidot = f(wlidot + ldam)
            laidot = f(laidot + laidam)

        if v.plfmd > 0.0:
            ldam = f(wtlf * f(v.plfmd / 100.0))
            laidam = f(f(ldam * sla) / 10000.0)
            wlidot = f(wlidot + ldam)
            laidot = f(laidot + laidam)

        # Desired observed percent leaf damage. When damage is reported as percent reduction
        # of total cumulative leaf mass produced, use this section. The total leaf mass
        # produced is CLW. Part of the observed damage comes from senesence and freezing and
        # part comes from pests. PWTLF is the potential available leaf mass after the
        # observed leaf damage is applied.
        if v.pclmt >= _1E4:
            pwtlf = f(a.clw * f(1.0 - f(v.pclmt / 100.0)))
            remaining = f(f(wtlf - a.sldot) - a.wlfdot)
            ldam = f(remaining - pwtlf) if remaining > pwtlf else 0.0
            if ldam > 0.0:
                wlidot = f(wlidot + ldam)
                laidam = f(f(ldam * sla) / 10000.0)
                laidot = f(laidot + laidam)

        # Percent diseased leaf area; DISLA and TDLA are in units of cm2/m2
        if v.pdla > 0.0:
            disla = f(f(f(wtlf * sla) * v.pdla) / 100.0)

        if v.tdla > 0.0:
            disla = f(disla + v.tdla)

        if a.arealf > 0.0:
            v.dislap = f(f(disla / a.arealf) * 100.0)
        else:
            v.dislap = 0.0

        v.laidot = laidot
        a.wsidot, a.wlidot, a.disla = wsidot, wlidot, disla

    def _vegdm_integr(self, a: Any) -> None:
        v = self
        # Maintain cumulative values for senesenced and frozen leaf tissue.
        if a.sldot > 0.0:
            v.clsen = f(v.clsen + a.sldot)
        if a.wlfdot > 0.0:
            v.clfrz = f(v.clfrz + a.wlfdot)

        # Maintain cumulative leaf, leaf area, and stem damage variables.
        v.clfm = f(v.clfm + a.wlidot)
        v.clai = f(v.clai + v.laidot)
        v.cstem = f(v.cstem + a.wsidot)

        vstage = a.vstage
        # Percent V-stage damage
        if v.pvstgd > 0.0:
            vstage = f(vstage * f(1.0 - f(v.pvstgd / 100.0)))
        # Absolute daily amount of VSTAGE damaged
        if v.vstgd > 0.0:
            vstage = f(vstage - v.vstgd)
        a.vstage = max(0.0, vstage)

    # ------------------------------------------------------------------------------------
    # ROOTDM
    # ------------------------------------------------------------------------------------
    def _rootdm_seasinit(self, a: Any) -> None:
        self.crlv = self.crlf = self.crtm = 0.0

        self.rlvdot = 0.0
        self.rlfdot = 0.0
        a.wridot = 0.0

        self.profile(a.nlayr, a.dlayr)

    def profile(self, nlayr: int, dlayr: list[float]) -> None:
        """Compute the depth of the soil profile, cm (``ROOTDM``, ``SEASINIT``).

        ``ROOTDM`` keeps the depth of the layers as they are when the season starts, after the
        soil module has set them again: the driver calls this then.
        """
        cumdep = 0.0
        for layer in range(1, nlayr + 1):
            cumdep = f(cumdep + f(dlayr[layer]))
        self.cumdep = cumdep

    def _rootdm_rate(self, a: Any) -> None:
        """Calculate the root damage due to pests."""
        v = self
        nlayr, rlv, rtwt, cumdep = a.nlayr, a.rlv, a.rtwt, v.cumdep
        dlayr = a.dlayr if v.rate_dlayr is None else v.rate_dlayr
        v.rlvdot = 0.0
        v.rlfdot = 0.0
        a.wridot = 0.0
        # Compute total root length volume
        trlv = 0.0
        for layer in range(1, nlayr + 1):
            trlv = f(trlv + f(rlv[layer] * dlayr[layer]))
        if trlv <= _1E4:
            return

        # Calculate fraction of root mass in each soil layer. This will be used to
        # distribute RLV changes
        for layer in range(1, nlayr + 1):
            v.rtfrac[layer] = f(f(rlv[layer] * dlayr[layer]) / trlv)

        wridot = 0.0
        rlvdot = 0.0
        mean = f(trlv / cumdep)
        # Percent root mass destroyed
        if v.prtmd > 0.0:
            wridot = f(wridot + f(f(v.prtmd / 100.0) * rtwt))
            rlvdot = f(rlvdot + f(f(v.prtmd / 100.0) * mean))
        # Total root mass destroyed g/m2/day
        if v.wrtmd > 0.0:
            v.wrtmd = min(v.wrtmd, rtwt)
            wridot = f(wridot + v.wrtmd)
            rlvdot = f(rlvdot + f(_divide(v.wrtmd, rtwt, "ROOTDM (WRTMD)") * mean))
        # Percent root length volume damaged (cm/cm3)
        if v.prtlv > 0.0:
            wridot = f(wridot + f(f(v.prtlv / 100.0) * rtwt))
            rlvdot = f(rlvdot + f(f(v.prtlv / 100.0) * mean))
        # Total root length volume damaged (cm/cm3)
        if v.trtlv > 0.0:
            v.trtlv = min(v.trtlv, trlv)
            wridot = f(wridot + f(f(rtwt * v.trtlv) / mean))
            rlvdot = f(rlvdot + v.trtlv)
        # Percent root length flux (cm/cm2) destroyed
        if v.prtlf > 0.0:
            wridot = f(wridot + f(f(v.prtlf / 100.0) * rtwt))
            rlvdot = f(rlvdot + f(f(v.prtlf / 100.0) * mean))
        # Total root length flux, cm/cm2 destroyed
        if v.trtlf > 0.0 and trlv > 0.0:
            wridot = f(wridot + f(f(v.trtlf / trlv) * rtwt))
            rlvdot = f(rlvdot + f(v.trtlf / cumdep))

        wridot = max(0.0, min(wridot, rtwt))
        rlvdot = max(0.0, min(rlvdot, mean))
        v.rlfdot = f(rlvdot * cumdep)

        # When population is reduced in ceres-maize, root mass/m2 is reduced through
        # reduction in population directly. The following allows root length volume to be
        # adjusted separately. Percent root length volume damaged (cm/cm3)
        if v.prlv > 0.0:
            rlvdot = f(rlvdot + f(f(v.prlv / 100.0) * mean))

        v.rlvdot = rlvdot
        a.wridot = wridot

    def _rootdm_integr(self, a: Any) -> None:
        v = self
        # RLVDOT is distributed to layers by root mass fraction (RTFRAC) regardless of pest
        # type or method.
        if v.rlvdot > 0.0:
            rlv, dlayr = a.rlv, a.dlayr
            for layer in range(1, a.nlayr + 1):
                # CUMDEP converts from per volume to per unit area. RTFRAC(L) proportions
                # among layers. Division by DLAYR(L) converts back to per volume basis for
                # each soil layer
                rlv[layer] = f(
                    rlv[layer] - f(f(f(v.rlvdot * v.cumdep) * v.rtfrac[layer]) / dlayr[layer])
                )
                rlv[layer] = max(0.0, rlv[layer])

        # Compute cumulative root length mass, volume, and flux and daily root length flux
        # (cm root / cm2 ground) damage
        v.crtm = f(v.crtm + a.wridot)
        v.crlv = f(v.crlv + v.rlvdot)
        v.crlf = f(v.crlf + v.rlfdot)

    # ------------------------------------------------------------------------------------
    # OPPEST
    # ------------------------------------------------------------------------------------
    def output(self, a: Any, yrdoy: int, das: int) -> dict[str, float]:
        """Return the line of ``Pest.OUT`` of a day, under its header codes (``OPPEST``).

        The masses are in kg/ha. ``OPPEST`` writes it every ``FROPT`` days from the first day
        of the simulation, also before planting.
        """
        v = self
        year, doy = yr_doy(yrdoy)
        # Convert units from g/m2 to kg/ha for output
        return {
            "YEAR": year,
            "DOY": doy,
            "DAS": das,
            "DAP": max(0, timdif(a.yrplt, yrdoy)),
            "DLA": nint(a.disla),
            "DLA%": v.dislap,
            "DLAI": v.laidot,
            "DLFM": nint(f(a.wlidot * 10.0)),
            "DSTM": nint(f(a.wsidot * 10.0)),
            "DSDM": nint(f(a.swidot * 10.0)),
            "DSD#": v.sdidot,
            "DSHM": f(a.wshidt * 10.0),
            "DSH#": v.shidot,
            "DRTM": f(a.wridot * 10.0),
            "DRLV": v.rlvdot,
            "DRLF": v.rlfdot,
            "DASM": a.asmdot,
            "DPO%": a.ppltd,
            "CLAI": v.clai,
            "CLFM": nint(f(v.clfm * 10.0)),
            "CSTM": nint(f(v.cstem * 10.0)),
            "CSDM": nint(f(v.csdm * 10.0)),
            "CSD#": nint(v.csdn),
            "CSHM": f(v.cshm * 10.0),
            "CSH#": nint(v.cshn),
            "CRTM": f(v.crtm * 10.0),
            "CRLV": v.crlv,
            "CRLF": v.crlf,
            "CASM": v.casm,
            "CPO%": v.cppltd,
        }


def sequence_end_output(yrdoy: int) -> dict[str, float]:
    """Return the line of zeros that ends ``Pest.OUT`` in a run of a sequence (``OPPEST``).

    ``yrdoy`` is the day after the last day of the run. DSSAT-CSM writes the line so that the
    daily data of a long sequence graph correctly.
    """
    year, doy = yr_doy(yrdoy)
    row: dict[str, float] = {"YEAR": year, "DOY": doy}
    for code in (
        "DAS",
        "DAP",
        "DLA",
        "DLA%",
        "DLAI",
        "DLFM",
        "DSTM",
        "DSDM",
        "DSD#",
        "DSHM",
        "DSH#",
        "DRTM",
        "DRLV",
        "DRLF",
        "DASM",
        "DPO%",
        "CLAI",
        "CLFM",
        "CSTM",
        "CSDM",
        "CSD#",
        "CSHM",
        "CSH#",
        "CRTM",
        "CRLV",
        "CRLF",
        "CASM",
        "CPO%",
    ):
        row[code] = 0
    return row


def _exp(x: float) -> float:
    """``EXP`` of a REAL, as the reference build of DSSAT-CSM computes it."""
    from cropsimpy.crops.crgro._power import exp_real

    return exp_real(x)
