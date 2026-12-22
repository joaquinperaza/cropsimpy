"""End-of-season tables written by CROPSIM's CRP_Output.for."""

from cropsimpy.core.fortran import single as f


def stages(s):
    """Key growth stages, in the order given by the species file."""
    for index in s.keyps[1:]:
        if index > 0:
            yield index, s.psabv[index][:-1] + "P"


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


def plant_sum(s, run):
    """Plantsum.OUT, including the key phases chosen by PSTYP (CRP_Output:1983-2048)."""
    year, day = divmod(s.plyeardoy, 1000)
    _, hnpcm, vnpcm = nitrogen(s)
    has_n = s.iswnit != "N"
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
        "HWUM": s.hwum,
        "H#AM": s.hnumam,
        "H#UM": s.hnumgm,
        "SDNAP": s.sdnap if has_n else -99.0,
        "CNAM": s.cnam if has_n else -99.0,
        "HNAM": s.hnam if has_n else -99.0,
        "RNAM": s.rnam if has_n else -99.0,
        "TNAM": max(-99.0, f(s.cnam + s.rnam)) if has_n else -99.0,
        "NUCM": s.nupac if has_n else -99.0,
        "HN%M": hnpcm,
        "VN%M": vnpcm,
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


def _measured_dap(s, row, code):
    """AREADI and Dapcalc for key growth stages, CRP_Output:773-804."""
    from datetime import date

    from cropsimpy.core.dates import to_yrdoy
    from cropsimpy.crops.cscer.output import dapcalc

    code = {"TSAT": "TSDAT", "DRAT": "DRDAT"}.get(code, code)
    value = row.get(code)
    if isinstance(value, date):
        value = int(getattr(value, "text", to_yrdoy(value)))
    if value is None or value <= 0:
        value = s.edatmx if code == "EDAT" else -99
    elif code == next(reversed(tuple(row))):
        # AREADI -> AMAKE5 -> STANDC treats the final field as text. Its start
        # shifts left at most twice. For a right-aligned seven-digit date
        # below a four-character heading this leaves one digit as a separate
        # numeric field. It is that first token which AMAKE5 selects.
        text = str(int(value))
        if len(text) > len(code) + 2:
            value = int(text[: -len(code) - 2])
    if 0 < value < 1000 and (row.get("YEAR") or 0) > 0:
        value += int(row["YEAR"]) * 1000
    # The day of planting is that of the PDATE of the experiment (PLDAY), not that of the
    # planting: with automatic planting CRP_SeasInit does not read it (`init`).
    return dapcalc(int(value), s.plyear, s.plday)[0]


def measurements(s, observed, daily, verbose):
    """Resolve FileA aliases, missing values and FileT supplements in CROPSIM order."""
    row = next(
        (
            item
            for item in observed
            if item.get("TRNO") == s.tn
            and all(
                item.get(key, x) == x
                for key, x in (("RN", s.rn), ("SN", s.sn), ("ON", s.on), ("CN", s.cn))
            )
        ),
        {},
    )

    def read(*codes):
        value = -99.0
        for code in codes:
            item = row.get(code)
            value = f(item) if item is not None else -99.0
            if value > 0:
                break
        return value

    measured = {"EDAP": _measured_dap(s, row, "EDAT"), "GDAP": _measured_dap(s, row, "GDAT")}
    for i in s.keyss[1:]:
        if i > 0:
            measured[s.ssabv[i][:-1] + "P"] = _measured_dap(s, row, s.ssabv[i])
    for i, code in stages(s):
        measured[code] = _measured_dap(s, row, s.psabv[i])
    m = measured
    m["CWAA"], m["CNAA"] = read("CWAA"), read("CNAA")
    m["HWAM"] = read("HWAM", "GWAM")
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
    m["HN%M"] = read("HN%M", "HNPCM", "GN%M", "GNPCM")
    m["VN%M"] = read("VN%M", "VNPCM")
    m["HIAM"], m["HINM"], m["CWAC"] = read("HIAM"), -99.0, -99.0
    if m["HIAM"] >= 1:
        m["HIAM"] = f(m["HIAM"] / 100)
    if verbose == "A":
        # Only LAID takes the maximum. The others take the last positive observation.
        supplements = {}
        for item in daily:
            if item.get("TRNO") != s.tn:
                continue
            for source, target in (
                ("LAID", "LAIX"),
                ("T#AD", "T#AM"),
                ("CWAD", "CWAM"),
                ("HWAD", "HWAM"),
                ("HIAD", "HIAM"),
                ("HWUD", "HWUM"),
                ("H#AD", "H#AM"),
                ("H#ED", "H#UM"),
            ):
                value = item.get(source)
                if value is None and source.startswith("HW"):
                    value = item.get("GW" + source[2:])
                if value is not None and value > 0:
                    if source == "LAID":
                        value = max(value, supplements.get(target, 0))
                    if source == "HIAD" and value >= 1:
                        value = f(value / 100)
                    supplements[target] = f(value)
        for key, value in supplements.items():
            if m[key] <= 0:
                m[key] = value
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
    if m["H#UM"] <= 0 and m["T#AM"] > 0 and m["H#AM"] > 0:
        m["H#UM"] = f(m["H#AM"] / m["T#AM"])
    if m["T#AM"] <= 0 and m["H#AM"] > 0 and m["H#UM"] > 0:
        m["T#AM"] = f(m["H#AM"] / m["H#UM"])
    if m["CNAM"] <= 0 and m["VNAM"] > 0 and read("GNAM") > 0:
        m["CNAM"] = f(m["VNAM"] + read("GNAM"))
    if m["VNAM"] <= 0 and m["HNAM"] >= 0 and m["CNAM"] > 0:
        m["VNAM"] = f(m["CNAM"] - m["HNAM"])
    if m["HNAM"] > 0 and m["CNAM"] > 0:
        m["HINM"] = f(m["HNAM"] / m["CNAM"])
    for organ in ("V", "H"):
        if m[organ + "N%M"] <= 0 and m[organ + "WAM"] > 0 and m[organ + "NAM"] > 0:
            m[organ + "N%M"] = f(f(m[organ + "NAM"] / m[organ + "WAM"]) * 100.0)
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
    year, day = divmod(s.plyeardoy, 1000)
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
        "PDAT": s.plyeardoy % 1000,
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
    from cropsimpy.core.fortran import nint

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
        elif target > 0 and (actual > 0 or code in ("EDAP", "MDAP")):
            difference = f(actual - target)
            if code in ("H#GM", "LAIX", "L#SM", "S#AM"):
                percent = f(100 * f(difference / target))
            else:
                percent = f(f(100 * difference) / target)
        row[code] = actual
        row[code + "E"] = int(percent) if code in ("EDAP", "ADAP", "MDAP") else nint(percent)
    return row


def time_course(s, daily):
    """Measured.OUT keeps the original FileT fields and appends DAP, DAS and YEARDOY."""
    from datetime import date

    from cropsimpy.core.dates import to_yrdoy
    from cropsimpy.crops.cscer.output import cstimdif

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
        row.update(
            DAP=max(0, cstimdif(s.plyeardoy, when)),
            DAS=max(0, cstimdif(s.yearsim, when)),
            YEARDOY=when,
        )
        rows.append(row)
    return rows


def harvest(s, result, *, run, observed, daily, switches, wants, seasend=False):
    """Populate the requested CRP_Output tables at harvest or season end."""
    if seasend and s.ihari == "M":
        # CRP_Output:60-69: the season ended before the harvest at maturity, the cycle was
        # not completed (a crop that was never planted too).
        s.laix = s.cwahc = s.nupac = s.hwam = s.hiam = s.sennatc = -99.0
        s.gfdur = -99
    if wants("Plantsum.OUT"):
        result.plant_sum = plant_sum(s, run)
    if wants("Leaves.OUT"):
        result.leaves = leaves(s)
    if wants("Phases.OUT"):
        result.phases = phases(s)
    if wants("Measured.OUT"):
        result.measured = time_course(s, daily)
    verbose = switches.idetl == "A" or (switches.idetl == "D" and switches.ideto != "N")
    if not wants("Evaluate.OUT") and not wants("OVERVIEW.OUT") and not verbose:
        return
    measured = measurements(s, observed, daily, switches.idetl)
    evaluated = evaluate(s, run, measured)
    if wants("OVERVIEW.OUT"):
        from .overview import overview

        s.overview = overview(s, run, measured, evaluated, seasend)
    if wants("Evaluate.OUT"):
        result.evaluate = evaluated
    if not verbose:
        return
    has_data = bool(observed) or (switches.idetl == "A" and bool(daily))
    if wants("Phenols.OUT"):
        result.phenology_simulated = phenology(s)
    if has_data and wants("Phenolm.OUT"):
        result.phenology_measured = phenology(s, measured)
    if wants("Plantres.OUT") or wants("Plantera.OUT"):
        simulated = response(s, run, evaluated)
        if wants("Plantres.OUT"):
            result.plant_res = simulated
        if has_data and switches.idetl == "A" and wants("Plantera.OUT"):
            result.plant_errors_a = errors(s, run, simulated, measured)
    if has_data and wants("Plantrem.OUT"):
        result.plant_rem = response(s, run, evaluated, measured)
