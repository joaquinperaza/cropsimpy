"""The comma-separated output files of DSSAT-CSM (output format ``FMOPT = C``).

With the output switch ``FMOPT = C`` of the simulation controls, DSSAT-CSM writes some of its
output files as comma-separated values instead of text (`CSV_FILES`): the daily files of the
crop (``plantgro.csv``, ``plantn.csv``, ``plantp.csv``, for wheat and barley ``plantgr2.csv``
and ``plantgrf.csv``, and for the CROPGRO crops ``plantc.csv`` and ``etphot.csv``), of the soil
water, the soil temperature, the evapotranspiration, the soil
inorganic nitrogen, the weather, the soil organic matter, the mulch and the N2O
(``soilwat.csv``, ``soiltemp.csv``, ``et.csv``, ``soilni.csv``, ``soilpi.csv``, ``weather.csv``,
``soilorg.csv``, ``mulch.csv``, ``n2o.csv``), the pools of the CENTURY model (``somlitc.csv``
and ``somlitn.csv``, written with its N file), and the files of the season (``summary.csv``,
``evaluate.csv``, ``EnvSum.csv``). The text files they replace are not written (CSCER, the
CERES wheat and barley model, writes its text files too). CROPSIM wheat and barley (CSCRP)
keep the plant and evaluation tables in text only. ``Summary.OUT`` is replaced by
``Version.OUT``, which holds the version and the date of the run.

`write_csv` writes a file as DSSAT writes it from the results of a run, or of the runs of a
session, which DSSAT puts in one file. Each line holds the identifiers of the run (``RUN``,
the experiment, the treatment, the rotation, the replication) and the values of the routine
that writes the text file, with all the digits of their single-precision value, as gfortran's
``G0`` edit descriptor writes them (`g0`): ``382.695312``, ``0.600464344E-1``. The values
come from the records of the result (`cropsimpy.core.simulation.SimulationResult`), and some
from what only the comma-separated files hold, which a simulation keeps in
``SimulationResult.csv_values`` when one of them is asked for (`simulate(...,
outputs={"et.csv"})`, see `cropsimpy.core.outputs`).

DSSAT keeps the lines of every run of a session in memory and writes the files when the
session ends. Their headers name the columns of the soil layers by the largest number of
layers among the runs, and the files of the crop (``plantgro.csv``, ``plantn.csv``,
``evaluate.csv``) are those of the crop model of the last run: a session that ends with a
fallow (a model, CROPGRO, that writes no ``plantgro.csv``) writes no ``plantgro.csv``. Their
lines are those of the runs whose routines share the list of that model
(`cropsimpy.core.outputs.CSV_LIST_OF_MODEL`): IXIM runs in the routines of CERES-Maize, so a
session of IXIM and then CERES-Maize has the lines of both in its ``plantgro.csv``, and one
that ends with IXIM, for which DSSAT has no list, no file of the crop. Files with no line are
not written. SUBSTOR-Potato writes two files of its own instead, ``PlantGro.csv`` and
``PlantN.csv``, as the season goes on: they have the lines of the potato runs of the session,
whatever its last run, with a header for each season.

Fortran source: ``Utilities/CsvOuts/csvoutput.f90`` (the lines), ``Utilities/CsvOuts/
csvlinklist.f90`` (the headers and the files, ``CsvOutputs`` of ``csvoutput.f90``), and the
routines that call them: ``Plant/CERES-Wheat_Barley/CER_Output.for``,
``Plant/CERES-Maize/MZ_OPGROW.for``, ``MZ_OPNIT.for``, ``Plant/CROPGRO/Opgrow.for``,
``Plant/SUBSTOR-Potato/PT_OPGROW.for``,
``SPAM/OPETPHOT.for``, ``Soil/SoilWater/OPWBAL.for``,
``SPAM/OpStemp.for``, ``SPAM/SPSUBS.for`` (``OPSPAM``), ``Soil/Inorganic_N/OPSOILNI.for``,
``Weather/OPWEATH.for``, ``Soil/CERES_OrganicMatter/OpSoilOrg.for``,
``Plant/Generic-PlantP/OpPlantP.for``, ``Soil/Inorganic_P/OpSoilPi.for``,
``Soil/Mulch/OPMULCH.for``, ``Soil/GHG/GHG_mod.for`` (``OpN2O``),
``Soil/CENTURY_OrganicMatter/OPSOMLIT_C.for`` and ``Utilities/OPSUM.for``.
"""

from collections.abc import Callable, Sequence
from math import copysign, isinf, isnan
from os import PathLike
from pathlib import Path
from typing import Any

from cropsimpy.core.fortran import f_fmt, nint, single
from cropsimpy.core.outputs import (
    CSV_CROP_FILES,
    CSV_CROP_LISTS,
    CSV_LIST_OF_MODEL,
    POTATO_CSV_FILES,
)
from cropsimpy.crops.cscer.output import csopline

# The comma-separated files that DSSAT-CSM writes for the modules that cropsimpy has
CSV_FILES = (
    "plantgro.csv",
    "plantn.csv",
    "plantgr2.csv",
    "plantgrf.csv",
    "evaluate.csv",
    "soilwat.csv",
    "soiltemp.csv",
    "et.csv",
    "soilni.csv",
    "weather.csv",
    "summary.csv",
    "EnvSum.csv",
    "soilorg.csv",
    "mulch.csv",
    "n2o.csv",
    "somlitc.csv",
    "somlitn.csv",
    "plantp.csv",
    "soilpi.csv",
    "plantc.csv",
    "etphot.csv",
    *POTATO_CSV_FILES,
)

MAXSTAG = 5  # The phases of EnvSum.csv (MaxStag of ModuleDefs.for)


def g0(value: float) -> str:
    """Write a ``REAL`` as gfortran's ``G0`` edit descriptor does (``WRITE(...,'(g0)')``).

    The value is rounded to single precision and written with nine significant digits, the
    trailing zeros kept: in fixed notation when its magnitude is at least 0.1 and below
    10**9 (``382.695312``, ``0.358752221``, ``100000000.``, ``-99.0000000``), with a
    mantissa below one and an exponent otherwise (``0.600464344E-1``, ``0.100000000E+10``).
    Zero is ``0.00000000``. Rounding is to the nearest, ties to even, from the exact binary
    value, as both gfortran and Python do it.

    Examples:
        ```python
        g0(0.1)  # '0.100000001'
        g0(0.06004643)  # '0.600464344E-1'
        ```
    """
    x = single(value)
    if isnan(x):
        return "NaN"
    if isinf(x):
        return "Infinity" if x > 0 else "-Infinity"
    sign = "-" if copysign(1.0, x) < 0.0 else ""
    n = abs(x)
    if n == 0.0:
        return sign + "0.00000000"
    mantissa, exponent = f"{n:.8e}".split("e")
    k = int(exponent) + 1  # digits before the point of the rounded value (0 below one)
    if 0 <= k <= 9:
        text = f"{n:.{9 - k}f}"
        return sign + (text + "." if k == 9 else text)
    digits = mantissa.replace(".", "")
    return f"{sign}0.{digits}E{k:+d}"


def _i(value: float) -> str:
    """An ``INTEGER`` written with ``G0``: its digits."""
    return str(int(value))


def _n(value: float) -> str:
    """``NINT`` of a value, written with ``G0``."""
    return str(nint(value))


def _ns(value: float) -> str:
    """``NINT`` of a single-precision value (CSCER's integers), written with ``G0``."""
    return str(nint(single(value)))


def write_csv(results: Any, name: str, path: str | PathLike[str] | None = None) -> str | None:
    """Return a comma-separated file of DSSAT-CSM, and write it to ``path`` if given.

    ``results`` is a `cropsimpy.core.simulation.SimulationResult`, or the list of the
    results of a session (`cropsimpy.core.session`), whose runs DSSAT writes one after the
    other in one file. ``name`` is the name of the file as DSSAT writes it (`CSV_FILES`).
    ``None`` is returned, and nothing written, when DSSAT writes no such file for these runs:
    no run has a line of it, or the crop model of the last run writes another file.

    The results must hold what the file is made of: the records of its text file, and the
    values that only the comma-separated files hold, which a simulation keeps when the file is
    asked for (``outputs``); ``ValueError`` says which file to ask for. A session gives one
    file for all its runs: `write_csv(simulate_treatments(..., outputs={"summary.csv"}),
    "summary.csv")`.

    Examples:
        Simulate a treatment, asking for a comma-separated file, and write it. Change ``FILE``
        to see another one (``et.csv``, ``plantgro.csv``, ``soilwat.csv``...).

        ```pyrun
        from cropsimpy.core.simulation import simulate
        from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
        from cropsimpy.io.csvout import write_csv
        from cropsimpy.management import Experiment
        from cropsimpy.soil import Soil
        from cropsimpy.weather import Weather

        FILE = "summary.csv"

        cultivar = Cultivar.from_cul("WHCER048.CUL", "IB0488")
        result = simulate(
            Experiment.from_filex("KSAS8101.WHX"),
            3,
            weather=Weather.from_wth("KSAS8101.WTH", "KSAS8201.WTH"),
            soil=Soil.from_sol("SOIL.SOL", "IBWH980018"),
            cultivar=cultivar,
            ecotype=Ecotype.from_eco("WHCER048.ECO", cultivar.eco),
            species=Species.from_spe("WHCER048.SPE"),
            outputs={FILE},
        )
        text = write_csv(result, FILE)  # write_csv(result, FILE, FILE) also writes the file
        for line in text.splitlines()[:3]:
            print(line[:120])
        ```
    """
    if name not in _WRITERS:
        raise ValueError(f"not a comma-separated file of DSSAT-CSM: {name!r}")
    if not isinstance(results, Sequence):
        results = [results]
    results = list(results)
    for result in results:
        if "run" not in result.csv_values:
            raise ValueError(
                f"the result holds no values of the comma-separated files: simulate it with "
                f"outputs that include {name!r}"
            )
    # CsvOutputs writes the files of the crop from the lists of the crop model of the last
    # run: none for IXIM, CSCRP and NWheat, and only the plantgro.csv of CERES-Rice
    if results and name in CSV_CROP_FILES and _list_written(results, name) is None:
        return None
    header, lines = _WRITERS[name](results)
    if not lines and not (header and name in POTATO_CSV_FILES):
        return None
    text = "\n".join([header, *lines]) + "\n"
    if path is not None:
        Path(path).write_text(text, encoding="utf-8")
    return text


# ----------------------------------------------------------------------------------------------
# What every line starts with


def _run(result: Any) -> dict[str, Any]:
    return result.csv_values["run"]


def _ids(result: Any) -> list[str]:
    """``RUN, EXPNAME, CONTROL%TRTNUM, CONTROL%ROTNUM, CONTROL%REPNO`` of a daily line."""
    run = _run(result)
    return [str(result.run), run["EXPNAME"], str(run.get("TRTNUM", result.trtnum)),
            str(result.rotnum), str(result.repno)]  # fmt: skip


def _date(record: dict) -> list[str]:
    return [_i(record["YEAR"]), _i(record["DOY"]), _i(record["DAS"])]


def _max_layers(results: list) -> int:
    """``maxnlayers`` of LAND: the largest number of soil layers of the runs (at least 1)."""
    layers = 1
    for result in results:
        layers = max(layers, _run(result)["NLAYR"])
    return layers


def _layer_codes(prefix: str, count: int) -> str:
    """``SW1D,SW2D,...,SW10D``: the codes of the layers of a header."""
    return ",".join(f"{prefix}{layer}D" for layer in range(1, count + 1))


def _model(result: Any) -> str:
    return result.summary.site.get("MODEL", "")[:5]


def _list_written(results: list, name: str) -> str | None:
    """The list of a file of the crop that CsvOutputs writes for the last run, if any."""
    return CSV_CROP_LISTS.get(_model(results[-1]), {}).get(name)


def _in_list(results: list, name: str) -> list:
    """The runs whose routines add their lines of a file of the crop to the list that
    CsvOutputs writes: those of IXIM and CERES-Sorghum too, when it is CERES-Maize's."""
    written = _list_written(results, name)
    return [r for r in results if CSV_LIST_OF_MODEL[name].get(_model(r)) == written]


# ----------------------------------------------------------------------------------------------
# The crop: plantgro.csv, plantn.csv, plantgr2.csv, plantgrf.csv


_CSCER_PLANTGRO = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,ON,REP,CN,YEAR,DOY,DAS,DAP,TMEAN,TKILL,GSTD,L#SD,PARID,PARUD,"
    "AWAD,LAID,SAID,CAID,TWAD,SDWAD,RWAD,CWAD,LWAD,SWAD,HWAD,HIAD,CHWAD,EWAD,RSWAD,SNWPD,SNWLD,"
    "SNWSD,RS%D,H#AD,HWUD,T#AD,SLAD,RDPD,PTFD,SWXD,WAVRD,WUPRD,WFTD,WFPD,WFGD,NFTD,NFPD,NFGD,"
    "NUPRD,TFPD,TFGD,VRNFD,DYLFD"
)
# The values of a line of CsvOut_cscer after DAP: the codes of PlantGro.OUT and how G0 writes
# them (r: REAL, i: NINT, c: the text of Csopline)
_CSCER_GRO_VALUES = (
    ("TMEAN", "r"), ("TKILL", "r"), ("GSTD", "r"), ("L#SD", "r"), ("PARID", "r"),
    ("PARUD", "r"), ("AWAD", "r"), ("LAID", "r"), ("SAID", "r"), ("CAID", "r"), ("TWAD", "i"),
    ("SDWAD", "i"), ("RWAD", "i"), ("CWAD", "i"), ("LWAD", "i"), ("SWAD", "i"), ("HWAD", "i"),
    ("HIAD", "r"), ("CHWAD", "i"), ("EWAD", "i"), ("RSWAD", "i"), ("SNWPD", "i"),
    ("SNWLD", "c"), ("SNWSD", "c"), ("RS%D", "r"), ("H#AD", "i"), ("HWUD", "c"), ("T#AD", "i"),
    ("SLAD", "i"), ("RDPD", "r"), ("PTFD", "r"), ("SWXD", "r"), ("WAVRD", "r"), ("WUPRD", "r"),
    ("WFTD", "r"), ("WFPD", "r"), ("WFGD", "r"), ("NFTD", "r"), ("NFPD", "r"), ("NFGD", "r"),
    ("NUPRD", "r"), ("TFPD", "r"), ("TFGD", "r"), ("VRNFD", "r"), ("DYLFD", "r"),
)  # fmt: skip
_MZCER_PLANTGRO = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,DAP,L#SD,GSTD,LAID,LWAD,SWAD,GWAD,RWAD,VWAD,CWAD,"
    "G#AD,GWGD,HIAD,PWAD,P#AD,WSPD,WSGD,NSTD,EWSD,PST1A,PST2A,KSTD,LN%D,SH%D,HIPD,PWDD,PWTD,SLAD,"
    "CHTD,CWID,RDPD,CDAD,LDAD,SDAD,SNW0C,SNW1C,DTTD,"
)
# The values of a line of CsvOut_mzcer after DAP, before the root length densities
_MZCER_GRO_VALUES = (
    ("L#SD", "r"), ("GSTD", "I"), ("LAID", "r"), ("LWAD", "i"), ("SWAD", "i"), ("GWAD", "i"),
    ("RWAD", "i"), ("VWAD", "i"), ("CWAD", "i"), ("G#AD", "i"), ("GWGD", "r"), ("HIAD", "r"),
    ("PWAD", "i"), ("P#AD", "i"), ("WSPD", "r"), ("WSGD", "r"), ("NSTD", "r"), ("EWSD", "r"),
    ("PST1A", "r"), ("PST2A", "r"), ("KSTD", "r"), ("LN%D", "r"), ("SH%D", "r"), ("HIPD", "r"),
    ("PWDD", "i"), ("PWTD", "i"), ("SLAD", "r"), ("CHTD", "r"), ("CWID", "r"), ("RDPD", "r"),
    ("CDAD", "i"), ("LDAD", "i"), ("SDAD", "i"), ("SNW0C", "i"), ("SNW1C", "i"), ("DTTD", "r"),
)  # fmt: skip


def _value(record: dict, code: str, kind: str) -> str:
    value = record[code]
    if kind == "r":
        return g0(value)
    if kind == "i":
        return _n(value)
    if kind == "s":
        return _ns(value)
    if kind == "I":
        return _i(value)
    if kind == "c":
        return csopline(value)
    raise ValueError(kind)


def _cscer_ids(result: Any, excode_length: int = 10) -> list[str]:
    """``RUN, EXCODE, TN, RN, SN, ON, REP, CN`` of CSCER's daily lines."""
    run = _run(result)
    return [str(result.run), run["EXCODE"][:excode_length], str(run["TN"]), str(run["RN"]),
            str(run["SN"]), str(run["ON"]), str(run["REP"]), str(run["CN"])]  # fmt: skip


_CRGRO_PLANTGRO = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,DAP,L#SD,GSTD,LAID,LWAD,SWAD,GWAD,LIWAM,LINTP,"
    "RWAD,VWAD,CWAD,G#AD,GWGD,HIAD,PWAD,P#AD,WSPD,WSGD,NSTD,PST1A,PST2A,KSTD,EWSD,LN%D,SH%D,"
    "HIPD,PWDD,PWTD,SLAD,CHTD,CWID,NWAD,RDPD,RLAD,SNW0C,SNW1C,"
)
# The values of a line of CsvOut_crgro after DAP, before the root length densities: the codes
# of PlantGro.OUT and how G0 writes them (r: REAL, I: INTEGER; the integers of the record are
# the NINT that OPGROW and CsvOut_crgro take). LIWAM, LINTP, RLAD, SNW0C and SNW1C come from
# the values that only the comma-separated file holds (the lint of every crop, and the root
# length and the senesced matter as REAL).
_CRGRO_GRO_VALUES = (
    ("L#SD", "r"), ("GSTD", "I"), ("LAID", "r"), ("LWAD", "I"), ("SWAD", "I"), ("GWAD", "I"),
    ("LIWAM", "I"), ("LINTP", "r"), ("RWAD", "I"), ("VWAD", "I"), ("CWAD", "I"), ("G#AD", "I"),
    ("GWGD", "r"), ("HIAD", "r"), ("PWAD", "I"), ("P#AD", "I"), ("WSPD", "r"), ("WSGD", "r"),
    ("NSTD", "r"), ("PST1A", "r"), ("PST2A", "r"), ("KSTD", "r"), ("EWSD", "r"), ("LN%D", "r"),
    ("SH%D", "r"), ("HIPD", "r"), ("PWDD", "I"), ("PWTD", "I"), ("SLAD", "r"), ("CHTD", "r"),
    ("CWID", "r"), ("NWAD", "r"), ("RDPD", "r"), ("RLAD", "r"), ("SNW0C", "r"), ("SNW1C", "r"),
)  # fmt: skip
_CRGRO_PLANTN = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,DAP,CNAD,GNAD,VNAD,GN%D,VN%D,NFXC,NUPC,LNAD,SNAD,"
    "LN%D,SN%D,SHND,RN%D,NFXD,SNN0C,SNN1C"
)
_CRGRO_PLANTC = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,DAP,TWAD,PHAD,CMAD,CGRD,GRAD,MRAD,CHAD,CL%D,CS%D,"
    "TGNN,TGAV,GN%D,GL%D,GC%D"
)
_ETPHOT = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,LI%D,PHAD,PHAN,LI%N,SLLN,SLHN,N%LN,N%HN,LMLN,LMHN,"
    "TGNN,TGAV"
)


def _crgro_plantgro(results: list) -> tuple[str, list[str]]:
    """``plantgro.csv`` of the CROPGRO crops (``CsvOut_crgro``, ``ListtofilePlantgrCrGro``)."""
    nl = min(10, max(4, _max_layers(results)))
    header = _CRGRO_PLANTGRO + _layer_codes("RL", nl)
    lines = []
    for result in results:
        if _model(result) != "CRGRO" or not result.daily:
            continue
        extras = result.csv_values.get("plantgro.csv")
        if extras is None or len(extras) != len(result.daily):
            raise ValueError("simulate with outputs that include 'plantgro.csv'")
        # OPGROW: N_LYR = MIN(10, MAX(4, NLAYR)), with zeros below the profile
        n_lyr = min(10, max(4, _run(result)["NLAYR"]))
        for record, extra in zip(result.daily, extras):
            values = record | extra
            fields = _ids(result) + _date(record) + [_i(record["DAP"])]
            fields += [_value(values, code, kind) for code, kind in _CRGRO_GRO_VALUES]
            fields += [g0(record.get(f"RL{layer}D", 0.0)) for layer in range(1, n_lyr + 1)]
            lines.append(",".join(fields))
    return header, lines


def _crgro_daily(results: list, header: str, attribute: str) -> tuple[str, list[str]]:
    """A daily file of the CROPGRO crops whose values are the columns of its text file."""
    codes = header.split(",")[9:]
    lines = []
    for result in results:
        if _model(result) != "CRGRO":
            continue
        for record in getattr(result, attribute):
            fields = _ids(result) + _date(record) + [_i(record["DAP"])]
            fields += [_i(record[c]) if c == "TWAD" else g0(record[c]) for c in codes]
            lines.append(",".join(fields))
    return header, lines


def _plantc(results: list) -> tuple[str, list[str]]:
    """``plantc.csv`` (``CsvOutPlCCrGro``): CROPGRO, when it is the model of the last run."""
    if _model(results[-1]) != "CRGRO":
        return _CRGRO_PLANTC, []
    return _crgro_daily(results, _CRGRO_PLANTC, "plant_c")


def _etphot(results: list) -> tuple[str, list[str]]:
    """``etphot.csv`` (``CsvOutETPhot``): the leaf photosynthesis of the CROPGRO crops."""
    # The columns of ETPhot.OUT after DAS: the temperature at noon is TGON there
    codes = [{"TGNN": "TGON"}.get(code, code) for code in _ETPHOT.split(",")[8:]]
    lines = []
    for result in results:
        for record in result.etphot:
            fields = _ids(result) + _date(record) + [g0(record[code]) for code in codes]
            lines.append(",".join(fields))
    return _ETPHOT, lines


# CsvOut_RICER prints the five root lengths twice. Its header appends the
# standard layer labels even when their number differs from the five values.
_RICER_GROWTH = (
    "L#SD,GSTD,LAID,LWAD,SWAD,GWAD,RWAD,EWAD,CWAD,G#AD,GWGD,HIAD,T#AD,WSPD,WSGD,EWSD,"
    "NSTD,KSTD,LN%D,SH%D,SLAD,CHTD,CWID,RDPD,RL1D,RL2D,RL3D,RL4D,RL5D,SNW0C,SNW1C,DTTC"
)
_RICER_INTEGER = {
    "GSTD",
    "LWAD",
    "SWAD",
    "GWAD",
    "RWAD",
    "EWAD",
    "CWAD",
    "G#AD",
    "T#AD",
    "SNW0C",
    "SNW1C",
    "DTTC",
}


def _rice_growth(results: list) -> tuple[str, list[str]]:
    """Write RI_OPGROW as Utilities/CsvOuts/csvoutput.f90 does."""
    header = "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,DAP," + _RICER_GROWTH
    header += "," + _layer_codes("RL", min(10, max(4, _max_layers(results))))
    fields = [(code, _n if code in _RICER_INTEGER else g0) for code in _RICER_GROWTH.split(",")]
    lines = []
    for result in results:
        if _model(result) != "RICER":
            continue
        for record in result.daily:
            row = _ids(result) + _date(record) + [_i(record["DAP"])]
            row.extend(fmt(record[code]) for code, fmt in fields)
            row.extend(g0(record[f"RL{layer}D"]) for layer in range(1, 6))
            lines.append(",".join(row))
    return header, lines


def _plantgro(results: list) -> tuple[str, list[str]]:
    model = _model(results[-1])
    lines = []
    if model == "CSCER":
        header = _CSCER_PLANTGRO
        for result in results:
            if _model(result) != "CSCER":
                continue
            for record in result.daily:
                fields = _cscer_ids(result) + _date(record) + [_i(record["DAP"])]
                for code, kind in _CSCER_GRO_VALUES:
                    fields.append(_value(record, code, "s" if kind == "i" else kind))
                lines.append(",".join(fields))
        return header, lines
    if model in ("MZCER", "SGCER"):
        nl = min(10, max(4, _max_layers(results)))
        header = _MZCER_PLANTGRO + _layer_codes("RL", nl)
        for result in _in_list(results, "plantgro.csv"):  # MZ_OPGROW: IXIM too
            n_lyr = min(10, max(4, _run(result)["NLAYR"]))
            for record in result.daily:
                fields = _ids(result) + _date(record) + [_i(record["DAP"])]
                fields += [_value(record, code, kind) for code, kind in _MZCER_GRO_VALUES]
                fields += [g0(record.get(f"RL{layer}D", 0.0)) for layer in range(1, n_lyr + 1)]
                lines.append(",".join(fields))
        return header, lines
    if model == "CRGRO":
        return _crgro_plantgro(results)  # no line for a fallow
    if model == "RICER":
        return _rice_growth(results)
    return "", []


_CSCER_PLANTN = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,DAP,TMEAN,GSTD,NUAC,TNAD,SDNAD,RNAD,CNAD,LNAD,SNAD,"
    "HNAD,HIND,RSNAD,SNNPD,SNN0D,SNN1D,RN%D,LN%D,SN%D,HN%D,SDN%D,VN%D,LN%RD,SN%RD,RN%RD,VCN%,VMN%,"
    "NUPRD,NDEMD"
)
_MZCER_PLANTN = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,DAP,CNAD,GNAD,VNAD,GN%D,VN%D,NUPC,LNAD,SNAD,LN%D,"
    "SN%D,RN%D,SNN0C,SNN1C"
)


def _plantn(results: list) -> tuple[str, list[str]]:
    model = _model(results[-1])
    lines = []
    if model == "CSCER":
        header = _CSCER_PLANTN
        codes = header.split(",")[9:]
        for result in results:
            if _model(result) != "CSCER":
                continue
            run = _run(result)
            for record in result.plant_n:
                # CsvOutPlNCsCer: RUN, EXCODE, TN, RN, REP
                fields = [str(result.run), run["EXCODE"], str(run["TN"]), str(run["RN"]),
                          str(run["REP"])] + _date(record) + [_i(record["DAP"])]  # fmt: skip
                for code in codes:
                    kind = "c" if code in ("SNN0D", "SNN1D") else "r"
                    fields.append(_value(record, code, kind))
                lines.append(",".join(fields))
        return header, lines
    if model in ("MZCER", "SGCER"):
        header = _MZCER_PLANTN
        codes = header.split(",")[9:]
        for result in _in_list(results, "plantn.csv"):  # MZ_OPNIT: IXIM too
            for record in result.plant_n:
                fields = _ids(result) + _date(record) + [_i(record["DAP"])]
                fields += [g0(record[code]) for code in codes]
                lines.append(",".join(fields))
        return header, lines
    if model == "CRGRO":
        return _crgro_daily(results, _CRGRO_PLANTN, "plant_n")
    return "", []


# PT_OPGROW: the experiment comes before the run, whatever the header says, and every line ends
# with a comma.
_PTSUB_PLANTGRO = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,DAP,GSTD,LAID,UYAD,LWAD,SWAD,UWAD,RWAD,VWAD,CWAD,"
    "DWAD,HIAD,EWAD,E#AD,WSPD,WSGD,NSTD,LN%D,SH%D,SLAD,CHTD,CWID,EWSD,RDPD,TRLV,RL1D,RL2D,RL3D,"
    "RL4D,RL5D,SNW0C,SNW1C"
)
_PTSUB_PLANTN = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,DAP,TUNA,UNAD,VNAD,UN%D,VN%D, NUPC,LNAD,SNAD,LN%D,"
    "SN%D,RN%D,SNN0C,SNN1C"
)


def _potato(results: list, name: str, header: str) -> tuple[str, list[str]]:
    """Return a file of SUBSTOR-Potato: a header and the lines of every day for each season."""
    codes = [code.strip() for code in header.split(",")[9:]]
    text = []
    for result in results:
        if name not in result.csv_values:
            continue
        text.append(header)
        run, experiment, *numbers = _ids(result)
        ids = [experiment.ljust(8), run, *numbers]
        for record in result.csv_values[name]:
            fields = ids + _date(record) + [_i(record["DAP"])]
            for code in codes:
                if code == "GSTD":
                    fields.append(_i(record[code]))
                elif code == "VWAD":
                    fields.append(g0(single(record["LWAD"] + record["SWAD"])))
                else:
                    fields.append(g0(record["RLAD" if code == "TRLV" else code]))
            text.append(",".join(fields) + ",")
    return (text[0], text[1:]) if text else ("", [])


def _potato_growth(results: list) -> tuple[str, list[str]]:
    return _potato(results, "PlantGro.csv", _PTSUB_PLANTGRO)


def _potato_nitrogen(results: list) -> tuple[str, list[str]]:
    return _potato(results, "PlantN.csv", _PTSUB_PLANTN)


_PLANTGR2 = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,SN,ON,CN,YEAR,DOY,DAS,DAP,TMEAN,GSTD,RSTD,LAIPD,LAISD,LAID,CHTD,"
    "SDWAD,SNWLD,SNWSD,H#AD,HWUD,SHRTD,PTFD,RDPD," + _layer_codes("RL", 10)
)
_PLANTGR2_VALUES = (
    ("TMEAN", "r"), ("GSTD", "c"), ("RSTD", "r"), ("LAIPD", "c"), ("LAISD", "r"), ("LAID", "c"),
    ("CHTD", "c"), ("SDWAD", "r"), ("SNWLD", "c"), ("SNWSD", "c"), ("H#AD", "s"), ("HWUD", "c"),
    ("SHRTD", "r"), ("PTFD", "r"), ("RDPD", "r"),
)  # fmt: skip
_PLANTGRF = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,SN,ON,CN,YEAR,DOY,DAS,DAP,TMEAN,GSTD,DU,VRNFD,DYLFD,TFGEM,WFGE,"
    "TFPD,WFPD,NFPD,CO2FD,RSFPD,TFGD,WFGD,NFGD,WFTD,NFTD,WAVRD,WUPRD,SWXD,EOPD,SNXD,LN%RD,SN%RD,"
    "RN%RD"
)


def _plantgr2(results: list) -> tuple[str, list[str]]:
    lines = []
    if _model(results[-1]) == "CSCER":
        for result in results:
            if _model(result) != "CSCER":
                continue
            for record in result.plant_gr2:
                fields = _cscer_ids(result, 8) + _date(record) + [_i(record["DAP"])]
                fields += [_value(record, code, kind) for code, kind in _PLANTGR2_VALUES]
                fields += [g0(record[f"RL{layer}D"]) for layer in range(1, 11)]
                lines.append(",".join(fields))
    return _PLANTGR2, lines


def _plantgrf(results: list) -> tuple[str, list[str]]:
    lines = []
    codes = _PLANTGRF.split(",")[12:]
    if _model(results[-1]) == "CSCER":
        for result in results:
            if _model(result) != "CSCER":
                continue
            for record in result.plant_grf:
                fields = _cscer_ids(result, 8) + _date(record) + [_i(record["DAP"])]
                fields += [g0(record[code]) for code in codes]
                lines.append(",".join(fields))
    return _PLANTGRF, lines


# ----------------------------------------------------------------------------------------------
# The evaluation: evaluate.csv


_CSCER_EVALUATE = (
    "RUN,EXCODE,TRNO,RN,REP,CR,EDAPS,EDAPM,DRAPS,DRAPM,TSAPS,TSAPM,ADAPS,ADAPM,MDAPS,MDAPM,HWAMS,"
    "HWAMM,HWUMS,HWUMM,H#AMS,H#AMM,H#GMS,H#GMM,LAIXS,LAIXM,L#SMS,L#SMM,T#AMS,T#AMM,CWAMS,CWAMM,"
    "VWAMS,VWAMM,HIAMS,HIAMM,HN%MS,HN%MM,VN%MS,VN%MM,CNAMS,CNAMM,HNAMS,HNAMM,HINMS,HINMM"
)
# How CsvOutEvalCsCer writes each value: I an INTEGER, i NINT of a REAL, r a REAL, a a text
_CSCER_EVALUATE_KINDS = {
    "EDAP": "I", "DRAP": "I", "TSAP": "I", "ADAP": "I", "MDAP": "I", "HWAM": "i", "HWUM": "a",
    "H#AM": "i", "H#GM": "r", "LAIX": "r", "L#SM": "r", "T#AM": "i", "CWAM": "i", "VWAM": "i",
    "HIAM": "a", "HN%M": "r", "VN%M": "a", "CNAM": "i", "HNAM": "i", "HINM": "a",
}  # fmt: skip


def _evaluate(results: list) -> tuple[str, list[str]]:
    model = _model(results[-1])
    lines: list[str] = []
    if model == "CSCER":
        for result in results:
            record = result.evaluate
            if _model(result) != "CSCER" or not record:
                continue
            run = _run(result)
            fields = [str(record["RUN"]), record["EXCODE"], str(record["TRNO"]),
                      str(record["RN"]), str(run["REP"]), record["CR"]]  # fmt: skip
            for code in _CSCER_EVALUATE.split(",")[6:]:
                kind = _CSCER_EVALUATE_KINDS[code[:-1]]
                value = record[code]
                if kind == "a":
                    # CER_Output's six characters: F6.3, or -99.0 for a value not positive
                    fields.append(" -99.0" if value <= 0.0 else f_fmt(single(value), 6, 3))
                elif kind == "r":
                    fields.append(g0(value))
                elif kind == "i":
                    fields.append(_ns(value))
                else:
                    fields.append(_i(value))
            lines.append(",".join(fields))
        return _CSCER_EVALUATE, lines
    # OPSUM (CsvOutEvOpsum): CERES-Maize and CROPGRO (a fallow). The header names the values
    # of the last run that sent some (csvOLAP), padded to 700 characters.
    olap: list[str] = []
    for result in results:
        own = _model(result) in ("CSCER", "CSCRP")
        record = result.evaluate_opsum if own else result.evaluate
        if not record:
            continue
        if "OLAP" not in record:
            raise ValueError("simulate with outputs that include 'evaluate.csv'")
        olap = codes = record["OLAP"]
        if not codes:
            continue  # ICOUNT = 0: no line
        text = record["TEXT"]
        values = [text[27 + 8 * i : 35 + 8 * i].ljust(8) for i in range(2 * len(codes))]
        fields = [str(record["RUN"]), record["EXCODE"][:8].ljust(8), record["CG"],
                  str(record["TN"]), str(record["RN"]), record["CR"]]  # fmt: skip
        # Csvline = TRIM(tmp): a blank measurement at the end of the line has no characters
        lines.append((",".join(fields) + "," + ",".join(values).lstrip()).rstrip(" "))
    names = olap or [""]
    header = "RUN,EXCODE,CG,TN,RN,CR," + ",".join(f"{code}S,{code}M" for code in names)
    return header.ljust(700), lines


# ----------------------------------------------------------------------------------------------
# The soil and the atmosphere: soilwat.csv, soiltemp.csv, et.csv, soilni.csv, n2o.csv,
# soilorg.csv, mulch.csv, weather.csv


_SOILWAT = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,SWTD,SWXD,ROFC,DRNC,PREC,IR#C,IRRC,DTWT,MWTD,TDFD,"
    "TDFC,ROFD,"
)


def _soilwat(results: list) -> tuple[str, list[str]]:
    header = _SOILWAT + _layer_codes("SW", min(10, max(4, _max_layers(results))))
    lines = []
    for result in results:
        n_lyr = min(10, max(4, _run(result)["NLAYR"]))
        left = [*_run(result)["SW"], *[0.0] * 6]  # Below the profile (`Watbal.keep_sw`)
        for record in result.soil_water:
            # CsvOutSW_crgro writes the real values: the extractable water in cm (PESW), and
            # on the line of the initial conditions a mean depth of the water table of zero
            # (OPWBAL writes it before it computes one) and the flow of the tile drains and the
            # runoff that WATBAL has then.
            dtwt, drains, runoff = record["DTWT"], record["TDFD"], record["ROFD"]
            if record["DAS"] == 0:
                dtwt = 0.0
                drains, runoff = result.csv_values.get("soilwat.csv", (drains, runoff))
            fields = _ids(result) + _date(record) + [
                g0(record["SWTD"]), g0(record["SWXD"] / 10.0), g0(record["ROFC"]),
                g0(record["DRNC"]), g0(record["PREC"]), _i(record["IR#C"]), g0(record["IRRC"]),
                g0(dtwt), g0(record["MWTD"]), g0(drains), g0(record["TDFC"]),
                g0(runoff),
            ]  # fmt: skip
            fields += [g0(record.get(f"SW{layer}D", left[layer])) for layer in range(1, n_lyr + 1)]
            lines.append(",".join(fields))
    return header, lines


def _soiltemp(results: list) -> tuple[str, list[str]]:
    nl = min(10, max(4, _max_layers(results)))
    header = "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,TS0D," + _layer_codes("TS", nl)
    lines = []
    for result in results:
        for record in result.soil_temperature:
            # SoilTemp.OUT's columns after DAS: the surface, then the layers (TS10 for the
            # tenth), as many as OpStemp prints, which its line of the CSV file has too
            values = [value for code, value in record.items() if code not in ("YEAR", "DOY", "DAS")]
            lines.append(",".join(_ids(result) + _date(record) + [g0(v) for v in values]))
    return header, lines


_ET = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,SRAA,TMAXA,TMINA,REFA,EOAA,EOPA,EOSA,ETAA,EPAA,ESAA,"
    "EFAA,EMAA,EOAC,ETAC,EPAC,ESAC,EFAC,EMAC,KCAA,KBSA,KEAA,TRWUD,TWUPD,"
)
_ET_VALUES = (
    "SRAA", "TMAXA", "TMINA", "REFA", "EOAA", "EOPA", "EOSA", "ETAA", "EPAA", "ESAA", "EFAA",
    "EMAA", "EOAC", "ETAC", "EPAC", "ESAC", "EFAC", "EMAC",
)  # fmt: skip


def _et(results: list) -> tuple[str, list[str]]:
    nl = _max_layers(results)
    if nl < 11:
        header = _ET + _layer_codes("ES", nl)
    else:
        header = _ET + _layer_codes("ES", 9) + ",ES10D"
    lines = []
    for result in results:
        daily = result.csv_values.get("et.csv")
        if daily is None:
            if not result.et:
                continue  # OPSPAM has no line of a run without the water balance
            raise ValueError("simulate with outputs that include 'et.csv'")
        by_das = {}
        for values in daily:
            by_das.setdefault(values["DAS"], []).append(values)
        last_das = 0
        for record in result.et:
            das = record["DAS"]
            # The means of OPSPAM since its line before: the crop coefficients over the
            # reference (without a reference evapotranspiration, a ratio to -99 that ET.OUT
            # does not print) and the root water uptake. The evaporation of each layer is
            # that of the day.
            days = [v for d in range(last_das + 1, das + 1) for v in by_das.get(d, [])[-1:]]
            if das <= last_das:
                days = []  # The line that OPSPAM writes again at the end of a first day
            means = _means(days, ("KCAA", "KBSA", "KEAA", "TRWUD", "TWUPD"))
            today = by_das[das][-1] if das in by_das else None
            fields = _ids(result) + _date(record) + [g0(record[code]) for code in _ET_VALUES]
            fields += [g0(means[code]) for code in ("KCAA", "KBSA", "KEAA", "TRWUD", "TWUPD")]
            fields += [g0(value) for value in (today["ES"] if today is not None else [])]
            lines.append(",".join(fields))
            last_das = max(last_das, das)
    return header, lines


def _means(days: list[dict], codes: Sequence[str]) -> dict[str, float]:
    """The means over some days, as DSSAT sums and divides them (single precision)."""
    navwb = max(1, len(days))
    means = {}
    for code in codes:
        total = 0.0
        for day in days:
            total = single(total + single(day[code]))  # the value of each day is a REAL
        means[code] = single(total / navwb)
    return means


def _soilni(results: list) -> tuple[str, list[str]]:
    header = (
        "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,NAPC,NI#M,NLCC,NIAD,NITD,NHTD,"
        + _layer_codes("NI", 10) + "," + _layer_codes("NH", 10) + ","
        + "NMNC,NITC,NDNC,NIMC,AMLC,NNMNC,NUCM"
    )  # fmt: skip
    lines = []
    for result in results:
        for record in result.soil_n:
            fields = _ids(result) + _date(record) + [
                _i(record["NAPC"]), _i(record["NI#M"]), g0(record["NLCC"]), g0(record["NIAD"]),
                g0(record["NITD"]), g0(record["NHTD"]),
            ]  # fmt: skip
            for code in ("NI", "NH"):
                # The layers that SoilNi.OUT prints (at least 4), then -99 up to the tenth
                layers = [record[f"{code}{i}D"] for i in range(1, 10) if f"{code}{i}D" in record]
                if f"{code}10" in record:
                    layers.append(record[f"{code}10"])
                fields += [g0(value) for value in layers] + ["-99"] * (10 - len(layers))
            fields += [g0(record[code]) for code in ("NMNC", "NITC", "NDNC", "NIMC", "AMLC")]
            fields += [g0(record["NNMNC"]), g0(record["NUCM"])]
            lines.append(",".join(fields))
    return header, lines


_N2O = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,N2OEC,N2EC,NOEC,NDNC,NITC,N2ODC,N2ONC,N2FLC,NOFLC,"
    "N2OED,N2ED,NOED,NDND,NITRD,N2ODD,N2OND,N2FLD,NOFLD"
)
_N2O_GROUPS = ("NDN", "NIT", "N2O", "N2F", "NOF")


def _n2o(results: list) -> tuple[str, list[str]]:
    nl = _max_layers(results)
    if nl < 10:
        layers = [f"{group}{i}D" for group in _N2O_GROUPS for i in range(1, nl + 1)]
    else:
        layers = [
            code
            for group in _N2O_GROUPS
            for code in [f"{group}{i}D" for i in range(1, 10)] + [f"{group}10"]
        ]
    header = _N2O + "," + ",".join(layers)
    lines = []
    for result in results:
        # OpN2O writes every day, also when N2O.OUT is written every FROPT days: the
        # records of every day are then among the values of the comma-separated files.
        for record in result.csv_values.get("n2o.csv", result.n2o):
            values = list(record.values())[3:]  # after YEAR, DOY, DAS: N2O.OUT's columns
            fields = _ids(result) + _date(record)
            fields += [g0(value) for value in values[:13]]  # N2OEC ... NDND
            fields.append(_n(values[13]))  # NITRD, an INTEGER
            fields += [g0(value) for value in values[14:]]
            lines.append(",".join(fields))
    return header, lines


_PLANTP = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,DAP,PSHOD,PRTOD,PSLOD,PSDOD,PSHMD,PRTMD,PSLMD,"
    "PSDMD,SHPPD,RTPPD,SLPPD,SDPPD,PLPPD,SHPAD,RTPAD,SLPAD,SDPAD,PPAD,PST1A,PST2A,PUPD,PUPC,"
    "SNP0C,SNP1C,PHFR1,PHFR2,SHWAD,RWAD,SHAD,GWAD,PSTRAT,NTOPD,PTDD"
)
_SOILPI = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,PIAD,PAVLD,PSOLD,PLABD,PACTD,PSTAD,PAPC,PMNC,"
    "PIMC,PUPC,PAV1D,PAV2D,PAV3D,PAV4D,PAV5D,PUP1D,PUP2D,PUP3D,PUP4D,PUP5D,PLAB1,PLAB2,"
    "PLAB3,PLAB4,PLAB5"
)


def _phosphorus(results: list, name: str, header: str, attribute: str) -> tuple[str, list[str]]:
    """CsvOutPlantP and CsvOutSoilPi run every day, even between text output dates."""
    codes = header.split(",")[8:]
    integers = {"DAP", "SHWAD", "RWAD", "SHAD", "GWAD"}
    lines = []
    for result in results:
        records = result.csv_values.get(name)
        if records is None:
            if getattr(result, attribute):
                raise ValueError(f"simulate with outputs that include {name!r}")
            continue
        for record in records:
            fields = _ids(result) + _date(record)
            fields += [_i(record[k]) if k in integers else g0(record[k]) for k in codes]
            lines.append(",".join(fields))
    return header, lines


def _plantp(results: list) -> tuple[str, list[str]]:
    return _phosphorus(results, "plantp.csv", _PLANTP, "plant_p")


def _soilpi(results: list) -> tuple[str, list[str]]:
    return _phosphorus(results, "soilpi.csv", _SOILPI, "soil_p")


_SOILORG = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,OMAC,SCDD,SOCD,SC0D,SCTD,SOMCT,LCTD,ONAC,SNDD,SOND,"
    "SN0D,SNTD,SOMNT,LNTD"
)


def _soilorg(results: list) -> tuple[str, list[str]]:
    lines = []
    header = _SOILORG
    p_codes = "OPAC,SPDD,SOPD,SP0D,SPTD,SOMPT,LPTD"
    codes = _SOILORG.split(",")[8:]
    for result in results:
        for record in result.soil_organic:
            fields = _ids(result) + _date(record)
            for code in codes:
                integer = code in ("OMAC", "SCDD", "SOCD", "SC0D", "SCTD", "SOMCT")
                fields.append(_n(record[code]) if integer else g0(record[code]))
            # CsvOutSoilOrg1 appends phosphorus when N_ELEMS > 1.
            if "OPAC" in record:
                header = _SOILORG + "," + p_codes
                fields.extend(g0(record[code]) for code in p_codes.split(","))
            else:
                header = _SOILORG
            lines.append(",".join(fields))
    return header, lines


_MULCH = "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,MCFD,MDEPD,MWAD,MWTD"


def _mulch(results: list) -> tuple[str, list[str]]:
    lines = []
    for result in results:
        frop = _run(result)["FROP"]
        for record in result.mulch:
            das = record["DAS"]
            if das != 0 and das % frop != 0:
                continue  # OPMULCH writes the last day at SEASEND in Mulch.OUT only
            fields = _ids(result) + _date(record) + [
                g0(record["MCFD"]), g0(record["MDEPD"]), _n(record["MWAD"]), g0(record["MWTD"])
            ]  # fmt: skip
            lines.append(",".join(fields))
    return _MULCH, lines


_SOMLITC = (
    "RUN,EXP,TR,RN,REP,YEAR,DOY,DAS,SCS20D,C%20D,SCS40D,SC%40D,SLC20D,L%20D,SLC40D,SL%40D,SOCD,"
    "SC0D,SCTD,SC1D,SC2D,SC3D,SC4D,SC5D,S1C0D,S1CTD,S1C1D,S1C2D,S1C3D,S1C4D,S1C5D,S2CTD,S2C1D,"
    "S2C2D,S2C3D,S2C4D,S2C5D,S3CTD,S3C1D,S3C2D,S3C3D,S3C4D,S3C5D,LC0D,LCTD,LC1D,LC2D,LC3D,LC4D,"
    "LC5D,MEC0D,MECTD,MEC1D,MEC2D,MEC3D,MEC4D,MEC5D,STC0D,STCTD,STC1D,STC2D,STC3D,STC4D,STC5D,RESC,"
    "CO20C,CO2SC"
)
_PERCENTS = (1, 3, 5, 7)  # the columns of somlitc.csv in percent (of the top 20 and 40 cm)


def _somlitc(results: list) -> tuple[str, list[str]]:
    # CsvOutSomC: the percents and the litter C of MET, TSTRUCC and STR are REALs, the rest
    # NINT of the values of SOMLITC.OUT. Its format has one more item than the values: every
    # line ends with a comma.
    lines = []
    for result in results:
        reals = result.csv_values.get("somlitc.csv", [])
        if len(reals) != len(result.som_carbon):
            raise ValueError(
                "the result holds no values of somlitc.csv: simulate it with outputs that "
                "include 'somlitc.csv'"
            )
        for record, real in zip(result.som_carbon, reals, strict=True):
            values = list(record.values())[3:]
            fields = _ids(result) + _date(record)
            fields += [g0(v) if k in _PERCENTS else _i(v) for k, v in enumerate(values[:44])]
            fields += [g0(v) for v in real[:5]]  # MEC1D ... MEC5D
            fields.append(_i(values[49]))  # STC0D
            fields += [g0(v) for v in real[5:]]  # STCTD, STC1D ... STC5D
            fields += [_i(v) for v in values[56:]]  # RESC, CO20C, CO2SC
            lines.append(",".join(fields) + ",")
    return _SOMLITC, lines


_SOMLITN = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,SNS20D,SN%20D,SNS40D,SN%40D,SOND,SN0D,SNTD,SN1D,SN2D,"
    "SN3D,SN4D,SN5D,S1N0D,S1NTD,S1N1D,S1N2D,S1N3D,S1N4D,S1N5D,S2NTD,S2N1D,S2N2D,S2N3D,S2N4D,S2N5D,"
    "S3NTD,S3N1D,S3N2D,S3N3D,S3N4D,S3N5D,LN0D,LNTD,LN1D,LN2D,LN3D,LN4D,LN5D,MEN0D,MENTD,MEN1D,"
    "MEN2D,MEN3D,MEN4D,MEN5D,STN0D,STNTD,STN1D,STN2D,STN3D,STN4D,STN5D,RESNC"
)


def _somlitn(results: list) -> tuple[str, list[str]]:
    # CsvOutSomN: the values of SOMLITN.OUT, its integers (NINT) and its reals
    lines = []
    for result in results:
        for record in result.som_nitrogen:
            values = list(record.values())[3:]
            fields = _ids(result) + _date(record)
            fields += [g0(v) if k in (1, 3) else _i(v) for k, v in enumerate(values[:31])]
            fields += [g0(v) for v in values[31:52]]  # LN0D ... STN5D
            fields.append(_i(values[52]))  # RESNC
            lines.append(",".join(fields))
    return _SOMLITN, lines


_WEATHER = (
    "RUN,EXP,TRTNUM,ROTNUM,REPNO,YEAR,DOY,DAS,PRED,CPRED,DAYLD,TWLD,SRAD,PARD,CLDD,TMXD,TMND,TAVD,"
    "TDYD,TDWD,TGAD,TGRD,WDSD,CO2D,VPDF,VPD"
)


def _weather(results: list) -> tuple[str, list[str]]:
    lines = []
    codes = _WEATHER.split(",")[8:]
    for result in results:
        for record in result.weather:
            lines.append(
                ",".join(_ids(result) + _date(record) + [g0(record[code]) for code in codes])
            )
    return _WEATHER, lines


# ----------------------------------------------------------------------------------------------
# The season: summary.csv, EnvSum.csv


_SUMMARY = (
    "RUNNO,TRNO,R#,O#,P#,CR,MODEL,EXNAME,TNAM,FNAM,WSTA,WYEAR,SOIL_ID,LAT,LONG,ELEV,SDAT,PDAT,"
    "EDAT,ADAT,MDAT,HDAT,HYEAR,DWAP,CWAM,HWAM,HWAH,BWAH,PWAM,HWUM,H#AM,H#UM,HIAM,LAIX,EYLDH,FCWAM,"
    "FHWAM,HWAHF,FBWAH,FPWAM,IR#M,IRCM,PRCM,ETCM,EPCM,ESCM,ROCM,DRCM,SWXM,NI#M,NICM,NFXM,NUCM,"
    "NLCM,NIAM,NMINC,CNAM,GNAM,N2OEM,PI#M,PICM,PUPC,SPAM,KI#M,KICM,KUPC,SKAM,RECM,ONTAM,ONAM,"
    "OPTAM,OPAM,OCTAM,OCAM,CO2EM,CH4EM,DMPPM,DMPEM,DMPTM,DMPIM,YPPM,YPEM,YPTM,YPIM,DPNAM,DPNUM,"
    "YPNAM,YPNUM,NDCH,TMAXA,TMINA,SRADA,DAYLA,CO2A,PRCP,ETCP,ESCP,EPCP,CRST"
)
# The REAL values of CsvOutSumOpsum; the others are INTEGERs (the values that SUMVALS rounds
# with NINT, and NINT of the harvested yield and by-product)
_SUMMARY_REALS = {
    "HWUM", "H#UM", "HIAM", "LAIX", "EYLDH", "N2OEM", "CO2EM", "CH4EM", "DMPPM", "DMPEM",
    "DMPTM", "DMPIM", "YPPM", "YPEM", "YPTM", "YPIM", "DPNAM", "DPNUM", "YPNAM", "YPNUM", "TMAXA",
    "TMINA", "SRADA", "DAYLA", "CO2A", "PRCP", "ETCP", "ESCP", "EPCP",
}  # fmt: skip


def _summary(results: list) -> tuple[str, list[str]]:
    lines = []
    for result in results:
        site = result.summary.site
        values = result.csv_values.get("summary.csv")
        if values is None:
            raise ValueError("simulate with outputs that include 'summary.csv'")
        # The text of the TNAM, with its commas made dashes (CommaDash), in 25 characters
        tnam = site["TNAM"].replace(",", "-").strip().ljust(25)[:25]
        fields = [
            str(site["RUNNO"]), str(site["TRNO"]), str(site["R#"]), str(site["O#"]),
            str(site["P#"]), site["CR"].ljust(2)[:2], site["MODEL"].ljust(8)[:8],
            site["EXNAME"].ljust(8)[:8], tnam, site["FNAM"].ljust(8)[:8],
            site["WSTA"].ljust(8)[:8], str(site["WYEAR"]), site["SOIL_ID"].ljust(10)[:10],
            site["XLAT"].rjust(15)[:15], site["LONG"].rjust(15)[:15], site["ELEV"].rjust(9)[:9],
        ]  # fmt: skip
        for code in _SUMMARY.split(",")[16:]:
            value = values.get(code, -99.0)
            if code == "BWAH":
                # The crops keep the by-product harvested as Summary.OUT prints it: ten times
                # what OPSUM holds, which it replaces with -9.9 when it is below -1.
                # CsvOutSumOpsum writes NINT of ten times that too, the same number.
                fields.append(_n(-99.0 if value < -10.0 else value))
            elif code in _SUMMARY_REALS:
                fields.append(g0(value))
            elif code == "CRST":
                fields.append(_i(value))
            else:
                fields.append(_n(value))
        lines.append(",".join(fields))
    return _SUMMARY, lines


_ENVSUM = (
    "RUNNO,TRNO,R#,O#,P#,CR,MODEL,EXNAME,HDAT,N2OEM,CO2EM,CH4EM,TCEQM,NDCH,DAYLA,CO2A,TMINA,TAVGA,"
    "TMAXA,SRADA,PRCP,PETP,ETCP,ESCP,EPCP,WSGA,NSTA,"
    + "".join(
        f"NDCH{i},TMIN{i},TAVG{i},TMAX{i},SRAD{i},PRCP{i},PETP{i},ETCP{i},ESCP{i},EPCP{i},"
        f"WSGA{i},NSTA{i},"
        for i in range(1, MAXSTAG + 1)
    )
    + ",".join(f"Phase{i}" for i in range(MAXSTAG + 1))
)


def _envsum(results: list) -> tuple[str, list[str]]:
    lines = []
    for result in results:
        record = result.env_summary
        if not record:
            continue
        raw = record.get("RAW")
        if raw is None:
            raise ValueError("simulate with outputs that include 'EnvSum.csv'")
        fields = [
            str(record["RUNNO"]), str(record["TRNO"]), str(record["R#"]), str(record["O#"]),
            str(record["P#"]), record["CR"].ljust(2)[:2], record["MODEL"].ljust(8)[:8],
            record["EXNAME"].ljust(8)[:8], str(record["HDAT"]),
        ]  # fmt: skip
        fields += [g0(raw[code]) for code in ("N2OEM", "CO2EM", "CH4EM", "TCEQM")]
        for i in range(MAXSTAG + 1):
            fields.append(_i(raw["NDCH"][i]))
            names = _ENV_PHASE if i else _ENV_SEASON
            fields += [g0(raw[name][i]) for name in names]
        fields += [name.ljust(23)[:23] for name in raw["PHASENAME"]]
        lines.append(",".join(fields).rstrip())
    return _ENVSUM, lines


_ENV_SEASON = ("DAYLA", "CO2A", "TMINA", "TAVGA", "TMAXA", "SRADA", "PRCP", "PETP", "ETCP",
               "ESCP", "EPCP", "WSGA", "NSTA")  # fmt: skip
_ENV_PHASE = ("TMINA", "TAVGA", "TMAXA", "SRADA", "PRCP", "PETP", "ETCP", "ESCP", "EPCP", "WSGA",
              "NSTA")  # fmt: skip


_WRITERS: dict[str, Callable[[list], tuple[str, list[str]]]] = {
    "plantgro.csv": _plantgro,
    "plantn.csv": _plantn,
    "PlantGro.csv": _potato_growth,
    "PlantN.csv": _potato_nitrogen,
    "plantgr2.csv": _plantgr2,
    "plantgrf.csv": _plantgrf,
    "evaluate.csv": _evaluate,
    "soilwat.csv": _soilwat,
    "soiltemp.csv": _soiltemp,
    "et.csv": _et,
    "soilni.csv": _soilni,
    "weather.csv": _weather,
    "summary.csv": _summary,
    "EnvSum.csv": _envsum,
    "soilorg.csv": _soilorg,
    "mulch.csv": _mulch,
    "n2o.csv": _n2o,
    "somlitc.csv": _somlitc,
    "somlitn.csv": _somlitn,
    "plantp.csv": _plantp,
    "soilpi.csv": _soilpi,
    "plantc.csv": _plantc,
    "etphot.csv": _etphot,
}
