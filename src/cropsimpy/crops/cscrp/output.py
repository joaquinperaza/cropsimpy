"""End-of-season tables written by CROPSIM's CRP_Output.for."""

from datetime import date

from cropsimpy.core.dates import to_yrdoy
from cropsimpy.core.fortran import f_fmt, i_fmt, nint
from cropsimpy.core.fortran import single as f
from cropsimpy.core.messages import warning
from cropsimpy.io.observed import areadr, real_of


def stages(s):
    """Key growth stages, in the order given by the species file."""
    for index in s.keyps[1:]:
        if index > 0:
            yield index, s.psabv[index][:-1] + "P"


def as_written(row, codes):
    """A copy of a line with the values that CRP_Output writes as text.

    It makes the text of ``AMAX1(-99.0, value)`` (CRP_Output:1380-1391): a value below -99,
    which only a crop with negative weights has, is written as missing, and so is one above
    99999, as a FileA read in the wrong columns gives (``Csopline``).
    """
    row = dict(row)
    for code in codes:
        row[code] = max(-99.0, row[code]) if row[code] <= 99999.0 else -99.0
    return row


# The columns of PlantGro.OUT and PlantN.OUT that Csopline writes
GRO_TEXT = ("GSTD", "LAID", "CAID", "SDWAD", "SNWLD", "SNWSD", "HWUD")
N_TEXT = ("GSTD", "HIND", "SNN0D", "SNN1D")
# The values that Evaluate.OUT, Plantres.OUT and Plantrem.OUT have as that text
EVALUATE_TEXT = ("HWUMM", "HIAMS", "HIAMM", "HN%MS", "HN%MM", "VN%MS", "VN%MM", "HINMS", "HINMM")
RESPONSE_TEXT = ("LAIX", "HIAM", "HN%M", "HINM")
MEASURED_RESPONSE_TEXT = ("HWUM", *RESPONSE_TEXT)


def nitrogen(s):
    """CRP_Output:1352-1378 recomputes VNPCM even with the N balance off."""
    crop_n = f(f(s.leafn + s.stemn) + s.rsn)
    crop_mass = f(f(s.lfwt + s.stwt) + s.rswt)
    vnpcm = f(f(100.0 * crop_n) / crop_mass) if crop_mass > 0 else 0.0
    if s.iswnit == "N":
        return -99.0, -99.0, vnpcm
    total_n = f(f(f(s.grainn + s.leafn) + s.stemn) + s.rsn)
    hinm = f(s.grainn / total_n) if total_n > 0 else 0.0
    return hinm, s.hnpcm, vnpcm


def maturity_values(s) -> None:
    """What CRP_Output does to the crop with its observations (CRP_Output:1351-1391).

    That part runs with the overview on, or with VBOSE = 0, and only then does a crop without
    nitrogen balance lose the values of its nitrogen, which Summary.OUT and Plantsum.OUT have
    afterwards, and are three values of Plantsum.OUT turned into text: with OVVEW = N that
    file has the text of the run before, or blanks (``None`` here) if no run made it.
    """
    _, hnpcm, vnpcm = nitrogen(s)
    if s.iswnit == "N":
        s.cnam = s.hnam = s.sdnap = s.rnam = s.nupac = -99.0
    text = as_written({"HN%M": hnpcm, "VN%M": vnpcm}, ("HN%M", "VN%M"))
    s.hwumchar = s.hwum if s.hwum <= 99999.0 else -99.0
    s.hnpcmchar, s.vnpcmchar = text.values()


def plant_sum(s, run):
    """Plantsum.OUT, including the key phases chosen by PSTYP (CRP_Output:1983-2048).

    The year and the day of planting are PLYEAR and PLDAY, those of the PDATE that
    CRP_SeasInit read: with automatic planting they are not those of the planting (`init`).
    """
    year, day = s.plyear, s.plday
    return {
        "RUN": run,
        "EXCODE": s.excode,
        "TRNO": s.tn,
        "RN": s.rn,
        "TNAME": s.tname,
        "REP": s.rep,
        "RUNI": 1,
        "S": s.sn,
        "O": s.on,
        "C": s.cn,
        "CR": s.crop,
        "PYEAR": year,
        "PDAT": day,
        "GDAP": s.gdap,
        "EDAP": s.edap,
        **{code: s.psdap[index] for index, code in stages(s)},
        "FLN": s.fln,
        "FLDAP": s.fldap,
        "HYEAR": s.hayear,
        "HDAY": s.hadoy,
        "SDWAP": s.sdrate,
        "CWAHC": s.cwahc,
        "CWAM": s.cwam,
        "PARUE": s.pariued,
        "HWAM": s.hwam,
        "HWAH": f(f(s.hwam * s.hpcf) / 100.0),
        "VWAM": s.vwam,
        "HWUM": s.hwumchar,
        "H#AM": s.hnumam,
        "H#UM": s.hnumgm,
        "SDNAP": s.sdnap,
        "CNAM": s.cnam,
        "HNAM": s.hnam,
        "RNAM": s.rnam,
        "TNAM": max(-99.0, f(s.cnam + s.rnam)),
        "NUCM": s.nupac,
        "HN%M": s.hnpcmchar,
        "VN%M": s.vnpcmchar,
        "TMAXG": s.tmaxgfill,
        "SRADA": s.sradcav,
        "TAVA": s.tmeancav,
        "CWADG": s.cwadgs,
        "TILWG": s.tilwtgs,
        "D1INI": s.didoy[1],
        "D2INI": s.didoy[2],
        "D3INI": s.didoy[3],
    }


def leaves(s):
    """Sizes, tillers and stresses per main-axis leaf, CRP_Output:2059-2093."""
    rows = []
    for i in range(1, int(f(s.lnum + f(0.99))) + 1):
        duration = min(1.0, f(s.lagep[i] / s.llifg))
        row = {
            "LNUM": i,
            "AREAP": s.lapotx[i],
            "AREA1": s.latl[1][i],
            "AREAT": s.lap[i],
            "AREAS": s.laps[i],
            "T#PL": s.tnuml[i],
            "T#AL": f(s.tnuml[i] * s.pltpop),
        }
        for code in ("WFLF", "NFLF", "AFLF", "TFLF"):
            stress = getattr(s, code.lower())[i]
            row[code] = f(1.0 - f(stress / duration)) if duration else float("nan")
        row["DAYSG"] = s.dglf[i]
        rows.append(row)
    return {
        "L#SD": s.lnum,
        "LNSWITCH": s.lafswitch if s.lafswitch > 0 else None,
        "LASWITCH": s.lapotxchange if s.lafswitch > 0 else None,
        "LEAVES": rows,
    }


def phases(s):
    """Averages over each completed phase, CRP_Output:2137-2153."""
    return [
        {
            "PH": i,
            "PDAYS": s.pdays[i],
            "SRADA": s.sradpav[i],
            "TMXA": s.tmaxpav[i],
            "TMNA": s.tminpav[i],
            "PREA": s.rainpav[i],
            "TWLA": s.daylpav[i],
            "CO2A": s.co2pav[i],
            "WFPA": f(1.0 - s.wfppav[i]),
            "WFGA": f(1.0 - s.wfgpav[i]),
            "NFPA": f(1.0 - s.nfppav[i]),
            "NFGA": f(1.0 - s.nfgpav[i]),
            "PHASE_END": s.psname[min(i + 1, 20)],
        }
        for i in range(1, s.psnum + 1)
        if s.stgyeardoy[i] < 9999999 and i not in (10, 11)
    ]


def _tvrfromc(text):
    """The number of a value of the FileA: Tvrfromc reads ten characters, and -99 if it cannot."""
    try:
        return real_of(text.rstrip("Rr")[:10])
    except ValueError:
        return -99.0


def _filea_row(s, observed):
    """The measurements of the treatment, by the headings of the FileA (AREADR and AREADI)."""
    levels = {"RN": s.rn, "SN": s.sn, "ON": s.on, "CN": s.cn}
    texts = areadr(observed, s.tn, levels)
    if texts is not None:
        return {code: _tvrfromc(text) for code, text in texts.items()}
    row = next(
        (
            item
            for item in observed
            if item.get("TRNO") == s.tn
            and all(item.get(code, level) == level for code, level in levels.items())
        ),
        {},
    )
    if row:
        # A value longer than the last heading, of a row that does not know its file: AMAKE5
        # keeps the first digits of a date that begins more than two columns to its left.
        code, value = next(reversed(row.items()))
        if code.endswith("DAT") and value is not None:
            if isinstance(value, date):
                value = getattr(value, "text", to_yrdoy(value))
            text = str(int(value))
            if len(text) > len(code) + 2:
                row = {**row, code: int(text[: -len(code) - 2])}
    return row


def _day_of_the_year(row, value):
    """Whether AREADI gave a day of the year and the file has a YEAR for it (CRP_Output:784-786)."""
    return 0 < value < 1000 and (row.get("YEAR") or 0) > 0


def _measured_date(s, row, code, any_value=False, year=True):
    """AREADI of the date of a growth stage, CRP_Output:773-805.

    A date that is not above zero is no date for the key stages; those of the others
    (``any_value``) are used as they are, a zero too. A day of the year gets the YEAR of the
    file, but not in the EDAT and the GDAT read before the stages (``year``).
    """
    code = {"TSAT": "TSDAT", "DRAT": "DRDAT"}.get(code, code)
    value = row.get(code)
    if isinstance(value, date):
        value = int(getattr(value, "text", to_yrdoy(value)))
    if value is None or (value <= 0 and not any_value):
        value = s.edatmx if code == "EDAT" else -99
    if year and _day_of_the_year(row, value):
        year = int(row["YEAR"])  # CSYDOY: of 1900 or 2000 on, without the century
        value += (year - 2000 if year >= 2000 else year - 1900 if year >= 1900 else year) * 1000
    return int(value)


def _stage_dates(s, row):
    """PSDATM, the measured dates of the principal stages, as CRP_Output:779-793 leaves them.

    The YEAR of the file goes with a day of the year in ``PSDATM = CSYDOY(YEARM,PSDATM(L))``,
    which gives that date to the whole array: also to the stages read before. ``Dapcalc``
    changes its argument, a date with the year that is not after planting, to what is left
    without the year of planting.
    """
    from cropsimpy.crops.cscer.output import dapcalc

    dates = {}
    for i in range(1, s.psnum + 1):
        code = s.psabv[i].strip()
        when = _measured_date(s, row, code)
        if _day_of_the_year(row, _measured_date(s, row, code, year=False)):
            dates = dict.fromkeys(dates, when)
        dates[i] = dapcalc(when, s.plyear, s.plday)[1] if when > 0 else when
    return dates


def _dap(s, yeardoy):
    """Dapcalc of a measured date, CRP_Output:789 and 1328-1343.

    The day of planting is that of the PDATE of the experiment (PLDAY), not that of the
    planting: with automatic planting CRP_SeasInit does not read it (`init`).
    """
    from cropsimpy.crops.cscer.output import dapcalc

    return dapcalc(int(yeardoy), s.plyear, s.plday)[0]


def _measured_dap(s, row, code, any_value=False, year=True):
    """AREADI and Dapcalc of the date of a growth stage, CRP_Output:773-805."""
    return _dap(s, _measured_date(s, row, code, any_value, year))


def _file_name(s, letter):
    """FILEA and FILET, in the folder of the run (CRP_Output:662-679 and 810-822)."""
    return f"{s.excode[:8]}.{s.excode[8:10]}{letter}"


def _filet_date(item):
    """The date of a line of the FileT as CRP_Output:925-940 makes it, or None."""
    raw = item.get("DATE")
    if isinstance(raw, date):
        raw = int(getattr(raw, "text", to_yrdoy(raw) % 100000))
    if raw is not None:
        return int(raw) + (1900000 if raw > 40001 else 2000000)
    if "DOY" in item or "DAY" in item:
        return int(item["YEAR"] % 100) * 1000 + int(item.get("DOY", item.get("DAY")))
    return None


def _time_course_values(s, daily):
    """What CRP_Output:978-1008 picks from the FileT of the treatment with VBOSE = A.

    The leaf area index is the largest of the file; the others are the last positive value.
    The dates of anthesis and of maturity are those of the first line whose growth stage
    (GSTD) is past them. CRP_Output picks them from a file headed ``*EXP.DATA (T)`` (GROUP),
    as the files of DSSAT are.
    """
    t = dict.fromkeys(("LAIX", "T#AM", "CWAM", "HWAM", "HIAM", "HWUM", "H#AM", "H#UM"), -99.0)
    dates = {"ADAT": -99, "MDAT": -99}
    for item in daily:
        if item.get("TRNO") != s.tn:
            continue

        def value(code, item=item):
            if code.startswith("HW"):  # A heading GW.. is read as HW..: the first of both
                code = next((key for key in item if key in (code, "GW" + code[2:])), code)
            number = item.get(code)
            return f(number) if isinstance(number, int | float) else -99.0

        t["LAIX"] = max(t["LAIX"], value("LAID"))
        for source, target in (
            ("T#AD", "T#AM"),
            ("CWAD", "CWAM"),
            ("HWAD", "HWAM"),
            ("HIAD", "HIAM"),
            ("HWUD", "HWUM"),
            ("H#AD", "H#AM"),
            ("H#ED", "H#UM"),
        ):
            number = value(source)
            if number > 0.0:
                t[target] = number
            if source == "HIAD" and t["HIAM"] >= 1.0:
                t["HIAM"] = f(t["HIAM"] / 100.0)
        stage = value("GSTD")
        when = _filet_date(item)
        if when is not None:
            if stage > float(s.astg * 10) and dates["ADAT"] <= 0:
                dates["ADAT"] = when
            if stage > float(s.mstg * 10) and dates["MDAT"] <= 0:
                dates["MDAT"] = when
    return t, dates


def measurements(
    s, observed, daily, switches, *, filea=True, filet=True, filet_lines=None, reads=True
):
    """Resolve FileA aliases, missing values and FileT supplements in CROPSIM order.

    ``filea`` and ``filet`` tell whether the experiment has a FileA and a FileT, and
    ``filet_lines`` the lines of the FileT, if known. ``reads`` is false when CRP_Output does
    not read the measurements (OVVEW = N, CRP_Output:590): nothing is written to WARNING.OUT.
    """

    def warn(*lines):
        if reads:
            warning("CSCRP", list(lines))

    if not filea:
        # FILEIO is the temporary file that the input module writes for CROPSIM
        warn(
            f"Could not find A-file: {_file_name(s, 'A')}",
            "Experiment file:       DSSAT48.INH",
        )
    row = _filea_row(s, observed)

    def read(*codes):
        value = -99.0
        for code in codes:
            item = row.get(code)
            value = f(item) if item is not None else -99.0
            if value > 0:
                break
        return value

    measured = {
        "EDAP": _measured_dap(s, row, "EDAT", year=False),
        "GDAP": _measured_dap(s, row, "GDAT", True, year=False),
    }
    if filea:
        for i in range(1, s.ssnum + 1):
            s.ssdapm[i] = _measured_dap(s, row, s.ssabv[i], True)
    # Without a FileA the days of the secondary stages are not set: they are those of the
    # last run that had one, or zero (`saved`).
    for i in s.keyss[1:]:
        if i > 0:
            measured[s.ssabv[i][:-1] + "P"] = s.ssdapm[i]
    for i, code in stages(s):
        measured[code] = _measured_dap(s, row, s.psabv[i])
    psdatm = _stage_dates(s, row)
    m = measured
    m["CWAA"], m["CNAA"] = read("CWAA"), read("CNAA")
    m["HWAM"] = read("HWAM")
    if m["HWAM"] <= 0 and read("GWAM") > 0:  # Without a GWAM, an HWAM of zero stays (702-708)
        m["HWAM"] = read("GWAM")
    if 0 < m["HWAM"] < 50:
        m["HWAM"] = f(m["HWAM"] * 1000.0)
    m["HWUM"] = read("HWUM", "GWUM")
    m["LAIX"], m["CWAM"], m["VWAM"] = read("LAIX"), read("CWAM"), read("BWAH")
    m["T#AM"] = read("T#AM", "TNOAM")
    m["H#AM"] = read("H#AM", "HNOAM")
    m["H#UM"] = read("H#SM", "HNOSM", "H#UM", "HNOUM")
    m["L#SM"] = read("L#SM", "LNOSM")
    m["CNAM"], m["VNAM"] = read("CNAM"), read("VNAM")
    m["HNAM"] = read("HNAM", "GNAM")
    m["GNAM"] = read("GNAM") if read("HNAM") <= 0 else -99.0  # Read only without HNAM (750)
    m["HN%M"] = read("HN%M", "HNPCM", "GN%M", "GNPCM")
    if m["HN%M"] <= 0:
        m["HN%M"] = -99.0
    m["VN%M"] = read("VN%M", "VNPCM")
    m["HIAM"], m["HINM"], m["CWAC"] = read("HIAM"), -99.0, -99.0
    if m["HIAM"] >= 1:
        m["HIAM"] = f(m["HIAM"] / 100)
    # CRP_Output:807-1183: the FileT, read for Measured.OUT and, with VBOSE = A, to complete
    # the FileA.
    if switches.idetg != "N" or switches.idetl == "A":
        if not filet:
            warn(f"Could not find T-file: {_file_name(s, 'T')}")
        elif filet_lines is not None and filet_lines < 4:
            warn("      T-file was empty ")
    if switches.idetl == "A":
        t, tdates = _time_course_values(s, daily)
        if filet:
            for code, name, final, course in (
                ("HWAM", "HWAM", "yields", "yield         "),
                ("CWAM", "CWAMM", "canopy", "canopy       "),
            ):
                if m[code] <= 0.0:
                    if t[code] > 0.0:
                        m[code] = t[code]
                        warn(f"Time-course data used for {name}")
                elif t[code] > 0.0:
                    percent = f(f(100.0 * abs(f(m[code] - t[code]))) / m[code])
                    if abs(percent) > 0.0:
                        warn(
                            f"Pc difference between final,time-course {final} ="
                            + f_fmt(percent, 8, 2),
                            f"Final {course}" + i_fmt(nint(m[code]), 6),
                            f"Time-course {course[:-6]}" + i_fmt(nint(t[code]), 6),
                        )
            # LNUMSMM never takes the value of the FileT (CRP_Output:1104)
            for code, message in (
                ("LAIX", "Time-course data used for LAIXM"),
                ("T#AM", "Time-course data used for TNUMAMM"),
                ("HIAM", "Time-course data used for HIAMM"),
                ("HWUM", "Time-course data used for HWUMM"),
                ("H#AM", " Time-course data used for H#AT"),
                ("H#UM", " Time-course data used for H#GMM"),
            ):
                if m[code] <= 0.0 and t[code] > 0.0:
                    m[code] = t[code]
                    warn(message)
        for i in psdatm:
            code = s.psabv[i].strip()
            if code in tdates and psdatm[i] <= 0 and tdates[code] > 0:
                psdatm[i] = tdates[code]
                warn(f"Time-course data used for {code}M")
    # MDATM is PSDATM(MSTG) and MDAPM its day after planting (CRP_Output:1196 and 1343), which
    # only Plantera.OUT uses: the day of the other files is PSDAPM.
    m["MDATM"] = psdatm.get(s.mstg, -99)
    m["MDAPM"] = _dap(s, m["MDATM"])
    if m["VWAM"] > 0 and m["HWAM"] > 0:
        m["CWAM"] = f(m["VWAM"] + m["HWAM"])
    if m["HWAM"] > 0 and m["CWAM"] > 0:
        m["VWAM"] = f(m["CWAM"] - m["HWAM"])
        if m["HIAM"] <= 0:
            m["HIAM"] = f(m["HWAM"] / m["CWAM"])
    if m["HWUM"] > 1:
        m["HWUM"] = f(m["HWUM"] / 1000)
    if m["HWUM"] <= 0 and m["HWAM"] > 0 and m["H#AM"] > 0:
        m["HWUM"] = f(f(m["HWAM"] * f(0.1)) / m["H#AM"])
    if m["H#AM"] <= 0 and m["H#UM"] > 0 and m["T#AM"] > 0:
        m["H#AM"] = f(m["H#UM"] * m["T#AM"])
        warn(" ShootNo * product/shoot used for H#AMM")
    if m["H#UM"] <= 0 and m["T#AM"] > 0 and m["H#AM"] > 0:
        m["H#UM"] = f(m["H#AM"] / m["T#AM"])
        warn("ProductNo/area/ShootNo used for H#GMM ")
    if m["T#AM"] <= 0 and m["H#AM"] > 0 and m["H#UM"] > 0:
        m["T#AM"] = f(m["H#AM"] / m["H#UM"])
    if m["CNAM"] <= 0 and m["VNAM"] > 0 and m["GNAM"] > 0:
        m["CNAM"] = f(m["VNAM"] + m["GNAM"])
    if m["VNAM"] <= 0 and m["HNAM"] >= 0 and m["CNAM"] > 0:
        m["VNAM"] = f(m["CNAM"] - m["HNAM"])
    if m["HNAM"] > 0 and m["CNAM"] > 0:
        m["HINM"] = f(m["HNAM"] / m["CNAM"])
    for organ in ("V", "H"):
        if m[organ + "N%M"] <= 0 and m[organ + "WAM"] > 0 and m[organ + "NAM"] > 0:
            m[organ + "N%M"] = f(f(m[organ + "NAM"] / m[organ + "WAM"]) * 100.0)
    for code in ("H#UM", "H#AM"):
        if m[code] < 0:
            m[code] = -99.0
    if m["EDAP"] > 200:
        warn("Measured emergence over 200DAP Maybe reported before planting.Check files")
    return measured


def evaluate(s, run, measured):
    """Simulated and measured values by FileA code, CRP_Output:1466-1517."""
    row = {"RUN": run, "EXCODE": s.excode, "TRNO": s.tn, "RN": s.rn, "CR": s.crop}
    hinm, hnpcm, vnpcm = nitrogen(s)
    simulated = {
        "EDAP": s.edap,
        **{s.ssabv[i][:-1] + "P": s.ssdap[i] for i in s.keyss[1:] if i > 0},
        **{code: s.psdap[i] for i, code in stages(s)},
        "HWAM": s.hwam,
        "HWUM": s.hwum,
        "H#AM": s.hnumam,
        "LAIX": s.laix,
        "L#SM": s.lnumsm,
        "T#AM": s.tnumam,
        "CWAM": s.cwam,
        "VWAM": s.vwam,
        "HIAM": s.hiam,
        "HN%M": hnpcm,
        "VN%M": vnpcm,
        "CNAM": s.cnam if s.iswnit != "N" else -99,
        "HNAM": s.hnam if s.iswnit != "N" else -99,
        "VNAM": s.vnam,
        "HINM": hinm,
        "CWAC": s.cwahc,
    }
    for code, value in simulated.items():
        row[code + "S"] = value
        row[code + "M"] = measured[code]
    return row


def phenology(s, measured=None):
    """Phenols.OUT / Phenolm.OUT, CRP_Output:2530-2600.

    Even the measured file starts with the crop's fractional germination and
    emergence times. The following dates are integer days after planting.
    """
    year, day = s.plyear, s.plday  # PLYEAR and PLDAY, as in Plantsum.OUT
    out = {
        "EXCODE": s.excode,
        "TRNO": s.tn,
        "PYEAR": year,
        "PDAT": day,
        "GDAP": s.gdapfr,
        "EDAP": s.edapfr,
    }
    for index, code in stages(s):
        out[code] = s.psdap[index] if measured is None else measured[code]
    for index in s.keyss[1:]:
        if index > 0:
            code = s.ssabv[index][:-1] + "P"
            out[code] = s.ssdap[index] if measured is None else measured[code]
    return out


def response(s, run, evaluated, measured=None):
    """Plantres.OUT and Plantrem.OUT, CRP_Output:2605-2748."""
    observed = measured is not None
    suffix = "M" if observed else "S"
    row = {
        "RUN": run,
        "EXCODE": s.excode,
        "TRNO": s.tn,
        "RN": s.rn,
        "CR": s.crop,
        "PDAT": s.plday,  # PLDAYTMP = PLDAY
        "EDAP": measured["EDAP"] if observed else s.edapfr,
    }
    for _, code in stages(s):
        row[code] = evaluated[code + suffix]
    for code in ("HWAM", "HWUM", "H#AM"):
        row[code] = evaluated[code + suffix]
    row["H#GM"] = measured["H#UM"] if observed else s.hnumgm
    for code in ("LAIX", "L#SM", "T#AM", "CWAM", "VWAM", "HIAM"):
        row[code] = evaluated[code + suffix]
    row["RWAM"] = -99.0 if observed else s.rwam
    row["HN%M"] = evaluated["HN%M" + suffix]
    row["TNAM"] = -99.0 if observed or s.iswnit == "N" else max(-99.0, f(s.cnam + s.rnam))
    row["CNAM"] = evaluated["CNAM" + suffix]
    row["HNAM"] = measured["HNAM"] if observed else s.gnam
    row["HINM"] = evaluated["HINM" + suffix]
    row["PLPOP"] = s.pltpopp if observed else s.pltpop
    # The weather fields use the first phase. Precipitation spans the season.
    row.update(
        NICM=s.amtnit,
        WFPAV=f(1 - s.wfpcav),
        NFPAV=f(1 - s.nfpcav),
        SRADA=s.sradpav[1],
        TMEAN=s.tmeanpav[1],
        TMAXA=s.tmaxpav[1],
        TMINA=s.tminpav[1],
        PRCP=s.raincc,
    )
    return row


def errors(s, run, simulated, measured):
    """Plantera.OUT errors, in percent of the observation (CRP_Output:2767-2940)."""
    from cropsimpy.core.fortran import nint4

    row = {"RUN": run, "EXCODE": s.excode, "TRNO": s.tn, "RN": s.rn, "CR": s.crop}
    primary = {
        "EDAP": s.edap,
        "ADAP": s.adap,
        "MDAP": s.mdap,
        "HWAH": s.hwam,
        "S#AM": s.tnumam,
        "HNAM": s.hnam,
    }
    for code, reference in (
        ("EDAP", "EDAP"),
        ("ADAP", "ADAP"),
        ("MDAP", "MDAP"),
        ("HWAH", "HWAM"),
        ("HWUM", "HWUM"),
        ("H#AM", "H#AM"),
        ("H#GM", "H#UM"),
        ("LAIX", "LAIX"),
        ("L#SM", "L#SM"),
        ("S#AM", "T#AM"),
        ("CWAM", "CWAM"),
        ("VWAM", "VWAM"),
        ("HIAM", "HIAM"),
        ("HN%M", "HN%M"),
        ("CNAM", "CNAM"),
        ("HNAM", "HNAM"),
    ):
        actual = primary[code] if code in primary else simulated[code]
        target = measured[reference]
        if code == "MDAP":
            target = measured["MDAPM"] if measured["MDATM"] > 0 else -99.0
        percent = -99.0
        if code == "ADAP":
            # ADATM is never assigned from PSDATM, though Evaluate uses PSDAPM.
            target = -99.0
        if code == "HWAH":
            if target > 0 and actual > 0 and s.hpcf > 0:
                harvest = f(target * f(s.hpcf / 100.0))
                difference = f(f(f(actual * s.hpcf) / 100.0) - harvest)
                percent = f(f(100 * difference) / f(f(harvest * s.hpcf) / 100.0))
                percent = max(-9999.0, min(99999.0, percent))
        elif code == "HNAM" and (measured["GNAM"] <= 0 or s.gnam <= 0):
            # CRP_Output:2876 asks for GNAM: that of the FileA, read only without an HNAM, and
            # that of the last crop that matured, also when this one did not.
            pass
        elif target > 0 and (actual > 0 or code in ("EDAP", "MDAP", "HNAM")):
            difference = f(actual - target)
            if code in ("H#GM", "LAIX", "L#SM", "S#AM"):
                percent = f(100 * f(difference / target))
            else:
                percent = f(f(100 * difference) / target)
        row[code] = actual
        row[code + "E"] = int(percent) if code in ("EDAP", "ADAP", "MDAP") else nint4(percent)
    return row


def time_course(s, daily):
    """Measured.OUT keeps the original FileT fields and appends DAP, DAS and YEARDOY."""
    from datetime import date

    from cropsimpy.core.dates import to_yrdoy
    from cropsimpy.crops.cscer.output import cstimdif, dapwrite_text

    rows = []
    for item in daily:
        if item.get("TRNO") != s.tn:
            continue
        row = {
            ("HW" + key[2:] if key.startswith("GW") else key): value for key, value in item.items()
        }
        raw = row.get("DATE")
        if isinstance(raw, date):
            raw = int(getattr(raw, "text", to_yrdoy(raw) % 100000))
            row["DATE"] = raw
        if raw is not None:
            when = raw + (1900000 if raw > 40001 else 2000000)
        elif "DOY" in row or "DAY" in row:
            when = int(row["YEAR"] % 100) * 1000 + int(row.get("DOY", row.get("DAY")))
        else:
            continue
        # A single text for the two numbers, which a number of four digits leaves as it was
        for code, start in (("DAP", s.plyeardoy), ("DAS", s.yearsim)):
            s.dapwrite = dapwrite_text(max(0, cstimdif(start, when)), s.dapwrite)
            row[code] = int(s.dapwrite) if s.dapwrite.strip() else None
        row["YEARDOY"] = when
        rows.append(row)
    return rows


PRODUCTIVITY = (
    ("DMPPM", "YPPM", "rain"),
    ("DMPEM", "YPEM", "et"),
    ("DMPTM", "YPTM", "ep"),
    ("DMPIM", "YPIM", "irr"),
    ("DPNAM", "YPNAM", "napp"),
    ("DPNUM", "YPNUM", "nupt"),
)


def cycle_not_completed(s) -> None:
    """CRP_Output:59-68: a season that ended before a harvest at maturity.

    At the start of the last call of the season, before its daily lines: a crop that was
    never planted too.
    """
    if s.ihari == "M":
        s.laix = s.cwahc = s.nupac = s.hwam = s.hiam = s.sennatc = -99.0
        s.gfdur = -99


def resource_productivity(s) -> None:
    """Dry matter and yield per unit of rain, ET, transpiration, irrigation and N.

    ``DMP_Rain`` to ``GrP_NUpt`` of the module, which nothing clears between runs.
    """
    nitrogen = s.iswnit != "N"
    amounts = {
        "rain": s.raincc,
        "et": s.etcc,
        "ep": s.epcc,
        "irr": s.irramtc,
        "napp": s.amtnit if nitrogen else 0.0,
        "nupt": s.nupac if nitrogen else 0.0,
    }
    for name, amount in amounts.items():
        used = amount > f(1e-3)
        setattr(s, "dmp_" + name, f(s.cwam / amount) if used else -99.0)
        setattr(s, "grp_" + name, f(s.hwam / amount) if used else -99.0)


def harvest(
    s,
    result,
    *,
    run,
    observed,
    daily,
    switches,
    wants,
    seasend=False,
    filea=True,
    filet=True,
    filet_lines=None,
):
    """Populate the requested CRP_Output tables at harvest or season end.

    At the end of a season `cycle_not_completed` comes first, before the daily lines.
    ``filea`` and ``filet`` tell whether the experiment has a FileA and a FileT (CRP_Output
    warns when it finds none), and ``filet_lines`` the lines of the FileT, if known.
    """
    # CRP_Output:590 reads the measurements, and writes its warnings about them, with the
    # overview on or with VBOSE = 0.
    reads = switches.ideto != "N" or switches.idetl == "0"
    if reads:
        maturity_values(s)
    if wants("Plantsum.OUT"):
        result.plant_sum = plant_sum(s, run)
    if wants("Leaves.OUT"):
        result.leaves = leaves(s)
    if wants("Phases.OUT"):
        result.phases = phases(s)
    if wants("Measured.OUT"):
        result.measured = time_course(s, daily)
    if switches.idetl == "D" and switches.ideto == "N":
        warning(
            "CSCRP",
            [
                "IDETL flag called for detail files.",
                "But IDETO flag set at N so thatmeasured data not read.",
                "Therefore,could not write detailed summaries.",
            ],
        )
    verbose = switches.idetl == "A" or (switches.idetl == "D" and switches.ideto != "N")
    if switches.ideto in ("E", "N") or s.pdays[s.mstg] > 0 or s.yeardoyharf == s.yeardoy:
        # CRP_Output works out the resource productivity with the last lines of the overview
        # (1800-1853), which it writes for a crop that matured or was harvested today, and
        # for Summary.OUT when there is no overview (3292-3332). Otherwise the module keeps
        # that of the crop before.
        resource_productivity(s)
    if not wants("Evaluate.OUT") and not wants("OVERVIEW.OUT") and not verbose and not reads:
        return
    measured = measurements(
        s, observed, daily, switches, filea=filea, filet=filet, filet_lines=filet_lines, reads=reads
    )
    evaluated = evaluate(s, run, measured)
    if wants("OVERVIEW.OUT"):
        from .overview import overview

        s.overview = overview(s, run, measured, evaluated, seasend)
    if wants("Evaluate.OUT"):
        result.evaluate = as_written(evaluated, EVALUATE_TEXT)
    if not verbose:
        return
    has_data = bool(observed) or (switches.idetl == "A" and bool(daily))
    errors_written = has_data and switches.idetl == "A"
    if errors_written and measured["MDATM"] > 0 and measured["MDAPM"] == 0:
        raise FloatingPointError(
            "CRP_Output: the measured maturity (MDAT) is not after planting and Plantera.OUT "
            "divides by its days after planting: DSSAT-CSM stops with a floating point exception"
        )
    if wants("Phenols.OUT"):
        result.phenology_simulated = phenology(s)
    if has_data and wants("Phenolm.OUT"):
        result.phenology_measured = phenology(s, measured)
    if wants("Plantres.OUT") or wants("Plantera.OUT"):
        simulated = response(s, run, evaluated)
        if wants("Plantres.OUT"):
            result.plant_res = as_written(simulated, RESPONSE_TEXT)
        if errors_written and wants("Plantera.OUT"):
            result.plant_errors_a = errors(s, run, simulated, measured)
    if has_data and wants("Plantrem.OUT"):
        result.plant_rem = as_written(response(s, run, evaluated, measured), MEASURED_RESPONSE_TEXT)
