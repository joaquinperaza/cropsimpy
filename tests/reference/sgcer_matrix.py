"""Compare a cropsimpy session with every output file of a DSSAT-CSM run directory.

    PYTHONPATH=src:tests python tests/reference/sgcer_matrix.py RUN_DIR

``RUN_DIR`` is a folder written by ``tests/reference/sgcer_variants.py`` in which DSSAT-CSM
4.8.6.4 has run: its file ``COMMAND`` holds the arguments of ``dscsm048`` (model, run mode,
FileX or batch file, treatment). The session that the command runs is simulated and every
output file of the folder is compared, each value at the precision DSSAT printed and each text
line as it is. Where DSSAT-CSM stopped (``ERROR.OUT``), cropsimpy must stop too.
"""

import re
import sys
from pathlib import Path

from conftest import event_differences
from reference.supplemental_reports import message_fields
from reference.validate_soybean import difference

from cropsimpy.core.outputs import OUTPUT_FILES
from cropsimpy.core.overview import OUTPUT_CDE
from cropsimpy.core.session import Session, run_model
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.csvout import CSV_FILES, write_csv
from cropsimpy.io.observed import read_observed_text
from cropsimpy.io.out import (
    read_balance_report,
    read_messages,
    read_mgmtevent,
    read_out_text,
    read_summary_text,
)
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

DATA = Path("/data")  # dssat-csm-data, when it is mounted: weather and soils not in the tests
INPUTS = Path(__file__).resolve().parents[1] / "data" / "inputs"
STAMP = re.compile(r"\b[A-Z][A-Za-z]{2} \d\d, \d{4}[; ] ?\d\d:\d\d:\d\d")
DAILY = {
    name: file.attribute
    for name, file in OUTPUT_FILES.items()
    if name.endswith(".OUT")
    and name[:-4]
    in [
        "PlantGro",
        "PlantN",
        "PlantP",
        "Pest",
        "Weather",
        "ET",
        "SoilWat",
        "SoilTemp",
        "SoilNi",
        "SoilPi",
        "N2O",
        "GHG",
        "Mulch",
        "SoilOrg",
        "SoilDyn",
        "SoilWater",
        "MgmtOps",
        "SOMLITC",
        "SOMLITN",
        "SOMLITP",
        "Methane",
        "FloodW",
        "FloodN",
        "PlantC",
        "ETPhot",
        "FreshWt",
    ]
}
TEXT_LINES = {"Evaluate.OUT": "evaluate", "EnvSum.OUT": "env_summary"}
BALANCES = {
    "SoilWatBal.OUT": "soil_water_balance",
    "SoilNiBal.OUT": "inorganic_n_balance",
    "SoilNoBal.OUT": "organic_n_balance",
    "SoilCBal.OUT": "carbon_balance",
    "SoilPiBal.OUT": "inorganic_p_balance",
    "SoilPoBal.OUT": "organic_p_balance",
    "PlantPBal.OUT": "plant_p_balance",
}
RUN_TABLES = {
    "SWBalSum.OUT": "water_balance_summary",
    "SoilNBalSum.OUT": "n_balance",
    "SoilCBalSum.OUT": "carbon_balance_summary",
    "SoilPBalSum.OUT": "p_balance_summary",
}


def _first_day(path):
    for line in path.read_text(encoding="latin-1").splitlines():
        token = line[:7].split()[0] if line[:7].strip() else ""
        if token.isdigit() and len(token) in (5, 7) and line[:1] not in "@*!$":
            day = int(token)
            if len(token) == 5:
                day += (1900 if day // 1000 > 35 else 2000) * 1000
            return day
    return 0


class Inputs:
    """Resolve the files that a treatment names: the run folder first, then DSSAT's data."""

    def __init__(self, folder, extra=()):
        self.folder = Path(folder)
        # Where else to look: the folders given (the weather of the seasonal runs, unpacked),
        # DSSAT's data when it is mounted, and the inputs of the tests.
        self.extra = [Path(path) for path in extra]
        self._weather = {}
        self._soil = {}

    def weather(self, station, generated=False):
        """The weather of a station: its ``.WTH`` files, or its ``.WTG`` ones (``WTHER = G``)."""
        station = (station or "")[:4].upper()
        key = station, generated
        if key not in self._weather:
            paths = []
            folders = (self.folder, DATA / "Weather" / "Gen") if generated else ()
            for folder in (*folders, self.folder, *self.extra, DATA / "Weather", INPUTS):
                pattern = f"{station}????.WT{'G' if generated and folder in folders else 'H'}"
                paths = sorted(folder.glob(pattern), key=_first_day)
                if paths:
                    break
            self._weather[key] = Weather.from_wth(*paths) if paths else None
        return self._weather[key]

    def climate(self, station):
        from cropsimpy.weather.climate import Climate

        station = (station or "")[:4].upper()
        for folder in (
            self.folder,
            *self.extra,
            INPUTS,
            DATA / "Weather" / "Climate",
            DATA / "Weather",
        ):
            for path in sorted(folder.glob(f"{station}*.CLI")):
                return Climate.from_cli(path)
        return None

    def soil(self, ident):
        if ident not in self._soil:
            found = None
            files = [
                *sorted(self.folder.glob("*.SOL")),
                *sorted(INPUTS.glob("*.SOL")),
                *sorted((DATA / "Soil").glob("*.SOL")),
            ]
            for path in files:
                if f"*{ident}" in path.read_text(encoding="latin-1"):
                    found = Soil.from_sol(path, ident)
                    break
            self._soil[ident] = found
        return self._soil[ident]

    def genotype(self, entry, model):
        if entry is None or (entry.cr or "").upper() == "FA" or model is None:
            return None, None, None
        stem = f"{entry.cr.upper()}{model[2:5]}048"
        folder = self.folder if (self.folder / f"{stem}.CUL").is_file() else INPUTS
        cultivar = Cultivar.from_cul(folder / f"{stem}.CUL", entry.ingeno)
        eco = self.folder / f"{stem}.ECO"
        eco = eco if eco.is_file() else INPUTS / f"{stem}.ECO"
        ecotype = Ecotype.from_eco(eco, cultivar.eco) if eco.is_file() and cultivar.eco else None
        spe = self.folder / f"{stem}.SPE"
        species = Species.from_spe(spe if spe.is_file() else INPUTS / f"{stem}.SPE")
        return cultivar, ecotype, species

    def observed(self, filex, letter):
        path = self.folder / (filex[:-1] + letter)
        return read_observed_text(path) if path.is_file() else None


def batch_lines(path):
    lines = []
    for line in Path(path).read_text(encoding="latin-1").splitlines():
        if not line.strip() or line[0] in "$@!*":
            continue
        name = line[:92].strip()
        numbers = [int(x) for x in line[92:].split()]
        lines.append((Path(name).name, *numbers[:3]))
    return lines


def simulate(folder, mode, file, treatment=None, outputs=None, model="SGCER048", extra=()):
    """Run the session that `dscsm048 MODEL MODE FILE [TRT]` runs and return its results."""
    folder = Path(folder)
    inputs = Inputs(folder, extra)
    experiments = {}

    def experiment(name):
        if name not in experiments:
            experiments[name] = Experiment.from_filex(folder / name)
        return experiments[name]

    if mode in ("A", "C", "I"):
        exp = experiment(file)
        numbers = [treatment] if mode == "C" else [t.n for t in exp.treatments]
        lines = [(file, n, 1, 0) for n in numbers]
        sequence = False
    else:
        lines = batch_lines(folder / file)
        sequence = mode in ("Q", "F")
    if outputs is None:
        outputs = {standard_name(p.name) for p in folder.iterdir()} & set(OUTPUT_FILES)
    session = Session(mode, outputs=outputs)
    results = []

    def run(name, trtno, rotation):
        exp = experiment(name)
        from cropsimpy.core.simulation import treatment_entry

        # The farm model does not look for the rotation number in the experiment.
        entry = treatment_entry(exp, trtno, 0 if mode == "F" else rotation)
        field = exp.field(entry.fl)
        cultivar, ecotype, species = inputs.genotype(
            exp.cultivar(entry.cu), run_model(exp, entry, model)
        )
        first = field
        if sequence:
            first = exp.field(next(e for e in exp.treatments if e.n == trtno).fl)
        controls = exp.simulation_control(entry.sm)
        wther = (controls.methods.wther or "M").upper() if controls and controls.methods else "M"
        return session.run(
            exp,
            trtno,
            rotation,
            weather=inputs.weather(first.wsta, generated=wther == "G"),
            climate=inputs.climate(first.wsta),
            soil=inputs.soil(first.id_soil),
            cultivar=cultivar,
            ecotype=ecotype,
            species=species,
            observed=inputs.observed(name, "A"),
            observed_daily=inputs.observed(name, "T"),
            model=model,
        )

    hedley = folder / (file[:-1] + "H")
    if mode == "C" and hedley.is_file():
        # The Hedley fractions of the soil P (PHOSP = H), which a single run takes.
        from cropsimpy.core.simulation import simulate as simulate_one
        from cropsimpy.io.hedley import read_hedley

        exp = experiment(file)
        entry = exp.treatment(treatment)
        field = exp.field(entry.fl)
        cultivar, ecotype, species = inputs.genotype(
            exp.cultivar(entry.cu), run_model(exp, entry, model)
        )
        return [
            simulate_one(
                exp,
                treatment,
                weather=inputs.weather(field.wsta),
                soil=inputs.soil(field.id_soil),
                cultivar=cultivar,
                ecotype=ecotype,
                species=species,
                observed=inputs.observed(file, "A"),
                observed_daily=inputs.observed(file, "T"),
                outputs=outputs,
                hedley=read_hedley(hedley),
                model=model,
            )
        ]
    try:
        if sequence:
            # CSM: the lines of the batch are the components; the rotation repeats until the
            # years are over, and the sequence is replicated NREPS times. The farm model runs
            # each line once.
            while True:
                k = 0
                while True:
                    name, trtno, _, sq = lines[k % len(lines)]
                    results.extend(run(name, trtno, sq))
                    k += 1
                    if session.sequence_done or (mode == "F" and k == len(lines)):
                        break
                if mode == "F" or not session.next_replication():
                    break
        else:
            for name, trtno, _, sq in lines:
                results.extend(run(name, trtno, 0 if mode not in ("Q", "F") else sq))
    except Exception as error:
        error.results = results
        raise
    return results


def _same(text, value, code):
    """Whether a value agrees with the text DSSAT printed, at the precision printed.

    A field of asterisks is a number too wide for its FORMAT: it only shows that the value
    does not fit, so the value must be too large for a field of that width.
    """
    if text and set(text) == {"*"}:
        try:
            return len(f"{float(value):.0f}") >= len(text) - 3
        except (TypeError, ValueError):
            return False
    status = difference(text, value, code)[0]
    return status == "match"


def compare_daily(path, attribute, results):
    """Compare a daily file: the table of each run, or of each replication of a sequence.

    Most routines head the lines of every run; in a sequence (mode ``Q``) those of the soil
    and of the weather head only the first run of each replication, and the lines of the
    runs that follow go on under it.
    """
    fields, found = 0, []
    tables = read_out_text(path)
    having = [r for r in results if getattr(r, attribute)]
    if any(r.rotnum for r in results) and len(tables) != len(having):
        replications = sorted({r.repno for r in results})
        groups = [[r for r in having if r.repno == repno] for repno in replications]
        if len(groups) != len(tables):
            return 0, [f"{len(tables)} tables in DSSAT, {len(having)} runs with lines in cropsimpy"]
    elif len(tables) == len(having) and any(r.rotnum for r in results):
        groups = [[r] for r in having]
    else:
        by_run = {r.run: r for r in results}
        groups = [[by_run[run]] if run in by_run else [] for run, _, _, _ in tables]
    for (_, _, codes, rows), group in zip(tables, groups):
        run = group[0].run if group else "?"
        records = [record for result in group for record in getattr(result, attribute)]
        if len(records) != len(rows):
            found.append(f"run {run}: {len(rows)} rows in DSSAT, {len(records)} in cropsimpy")
        if records and list(records[0]) != codes:
            mine = list(records[0])
            found.append(
                f"run {run}: columns differ: DSSAT-only {[c for c in codes if c not in mine]}, "
                f"cropsimpy-only {[c for c in mine if c not in codes]}"
            )
        for row, record in zip(rows, records):
            for code, text in row.items():
                fields += 1
                if code not in record:
                    continue
                if not _same(text, record[code], code):
                    day = f"{row.get('YEAR', '')}-{row.get('DOY', '')}"
                    found.append(f"run {run} {day} {code}: DSSAT {text}, cropsimpy {record[code]}")
    return fields, found


def _summary_rows(path):
    """The lines of Summary.OUT; a value as wide as its field touches the one before it."""
    rows = read_summary_text(path)
    lines = path.read_text(encoding="latin-1").splitlines()
    header = next(line for line in lines if line.startswith("@"))
    ends = [(m.group(), m.end()) for m in re.finditer(r"\S+", header) if m.start() >= 150]
    data = [line for line in lines if line.strip() and line[0] not in "*!$@"]
    for row, line in zip(rows, data):
        if len(line[150:].split()) != len(ends):
            start = 150
            for code, end in ends:
                row[code] = line[start:end].strip()
                start = end
    return rows


def compare_summary(path, results):
    fields, found = 0, []
    rows = _summary_rows(path)
    if len(rows) != len(results):
        found.append(f"{len(rows)} lines in DSSAT, {len(results)} in cropsimpy")
    for row, result in zip(rows, results):
        summary = result.summary
        for code, text in row.items():
            fields += 1
            try:
                value = summary[code]
            except KeyError:
                value = {"RUNNO": result.run, "TRNO": result.trtnum, "R#": result.rotnum}.get(code)
                if value is None:
                    found.append(f"run {row['RUNNO']} {code}: not in cropsimpy ({text})")
                    continue
            if isinstance(value, str):
                if value.strip() != text.strip():
                    found.append(f"run {row['RUNNO']} {code}: DSSAT {text!r}, cropsimpy {value!r}")
            elif not _same(text, value, code):
                found.append(f"run {row['RUNNO']} {code}: DSSAT {text}, cropsimpy {value}")
    return fields, found


def _lines(text):
    return [STAMP.sub("<stamp>", line.rstrip()) for line in text.splitlines()]


def compare_text(expected, actual, numeric=False):
    fields, found = 0, []
    left, right = _lines(expected), _lines(actual)
    if len(left) != len(right):
        found.append(f"{len(left)} lines in DSSAT, {len(right)} in cropsimpy")
    for number, (a, b) in enumerate(zip(left, right), 1):
        fields += 1
        if a != b:
            found.append(f"line {number}:\n    DSSAT     {a!r}\n    cropsimpy {b!r}")
    return fields, found


def _no_blank(text):
    return "\n".join(line for line in text.splitlines() if line.strip())


def compare_data_lines(path, attribute, results):
    """Evaluate.OUT and EnvSum.OUT: the data line of each run, as text.

    OPSUM writes the line of a season without phases after the header of EnvSum.OUT, in the
    same line of the file.
    """
    text = re.sub(r"(?m)^(@.*NSTA)(?= +\d+ +\d)", r"\1\n", path.read_text(encoding="latin-1"))
    lines = [line.rstrip() for line in text.splitlines() if line.strip()[:1].isdigit()]
    mine = [getattr(r, attribute).get("TEXT", "").rstrip() for r in results]
    mine = [line for line in mine if line]
    fields, found = 0, []
    if len(lines) != len(mine):
        found.append(f"{len(lines)} lines in DSSAT, {len(mine)} in cropsimpy")
    for number, (a, b) in enumerate(zip(lines, mine), 1):
        fields += len(a.split())
        if a != b:
            pairs = [(x, y) for x, y in zip(a.split(), b.split()) if x != y]
            found.append(f"line {number}: {pairs[:6]}\n    DSSAT     {a!r}\n    cropsimpy {b!r}")
    return fields, found


def _plain(line):
    """A line that is the path of a file, without its folder (that of the machine)."""
    text = line.strip()
    if "/" in text and " " not in text:
        return line[: len(line) - len(line.lstrip())] + text.rsplit("/", 1)[1]
    return line


def compare_messages(path, kind, results):
    def fields(message):
        # The name of the batch file (FILEB), which a session of cropsimpy has not, is left out.
        run, errkey, yrdoy, lines = message_fields(message)
        return run, errkey, yrdoy, [_plain(x) for x in lines if not x.startswith("FILEB")]

    expected = [fields(m) for m in read_messages(path)]
    actual = [fields(m) for r in results for m in r.messages if m.kind == kind]
    fields, found = len(expected), []
    if len(expected) != len(actual):
        found.append(f"{len(expected)} messages in DSSAT, {len(actual)} in cropsimpy")
    for number, (a, b) in enumerate(zip(expected, actual), 1):
        if a != b:
            found.append(f"message {number}:\n    DSSAT     {a}\n    cropsimpy {b}")
            break
    if len(expected) != len(actual) and not any("message " in f for f in found):
        extra = (expected if len(expected) > len(actual) else actual)[
            min(len(expected), len(actual))
        ]
        found.append(f"first unmatched: {extra}")
    return fields, found


def compare_balance(path, attribute, by_run):
    fields, found = 0, []
    number = re.compile(r"[-+]?\d+\.\d+")
    for report in read_balance_report(path):
        result = by_run.get(report.run)
        if result is None:
            found.append(f"run {report.run}: no such run in cropsimpy")
            continue
        record = getattr(result, attribute)
        if not record:
            found.append(f"run {report.run}: no report in cropsimpy")
            continue
        daily = record.get("daily", [])
        if len(daily) != len(report.rows):
            found.append(
                f"run {report.run}: {len(report.rows)} daily rows in DSSAT, {len(daily)} in cropsimpy"
            )
        for row, mine in zip(report.rows, daily):
            for code, text in row.items():
                fields += 1
                if code in mine and not _same(text, mine[code], code):
                    found.append(
                        f"run {report.run} {row.get('YEAR')}-{row.get('DOY')} {code}: DSSAT {text}, cropsimpy {mine[code]}"
                    )
        season = record["season"].rstrip().removesuffix("*" * 80).rstrip().splitlines()
        while season and (not season[-1].strip() or season[-1] == "!" + "=" * 79):
            season.pop()
        if len(season) != len(report.season):
            found.append(
                f"run {report.run}: {len(report.season)} season lines in DSSAT, {len(season)} in cropsimpy"
            )
        for line, got in zip(report.season, season):
            fields += 1
            if line.rstrip() == got.rstrip():
                continue
            if number.sub("", line).split() != number.sub("", got).split():
                found.append(f"run {report.run}:\n    DSSAT     {line!r}\n    cropsimpy {got!r}")
                continue
            for x, y in zip(number.findall(line), number.findall(got)):
                if difference(x, y)[0] != "match":
                    found.append(
                        f"run {report.run}: {x} != {y}\n    DSSAT     {line!r}\n    cropsimpy {got!r}"
                    )
                    break
    return fields, found


def compare_run_table(path, attribute, results):
    fields, found = 0, []
    lines = path.read_text(encoding="latin-1").splitlines()
    header = next(line[1:].split() for line in lines if line.startswith("@"))
    rows = [line.split() for line in lines if line.strip()[:1].isdigit()]
    mine = []
    for result in results:
        record = getattr(result, attribute)
        records = record if isinstance(record, list) else [record] if record else []
        for item in records:
            summary = result.summary
            mine.append(
                {
                    "Run": result.run,
                    # SoilNBalSum and SoilCBal number a run of a sequence by its component (but
                    # not one of the farm model, whose treatment SoilCBal gives).
                    "TN": result.carbon_balance_summary.get("TN", result.rotnum or result.trtnum),
                    "FILEX": f"{summary['EXNAME']}.{summary['CR']}X",
                    "CR": summary["CR"],
                    **item,
                }
            )
    if len(rows) != len(mine):
        found.append(f"{len(rows)} lines in DSSAT, {len(mine)} in cropsimpy")
    for row, record in zip(rows, mine):
        for code, text in zip(header, row):
            fields += 1
            if code == "FILEX":
                continue
            if code not in record:
                found.append(f"{code}: not in cropsimpy")
                continue
            if not _same(text, record[code], code):
                found.append(f"run {row[0]} {code}: DSSAT {text}, cropsimpy {record[code]}")
    return fields, found


def compare_events(path, by_run):
    fields, found = 0, []
    seen = set()
    for events in read_mgmtevent(path):
        run = int(events[0]["RUN"])
        seen.add(run)
        result = by_run.get(run)
        if result is None:
            found.append(f"run {run}: no such run in cropsimpy")
            continue
        fields += sum(len(e) for e in events)
        found.extend(
            f"run {run} {issue}" for issue in event_differences(events, result.management_events)
        )
    return fields, found


def compare_run_list(path, results):
    expected = [
        line.split() for line in path.read_text(encoding="latin-1").splitlines()[1:] if line.strip()
    ]
    actual = [list(map(str, r.run_list.values())) for r in results if r.run_list]
    found = [] if expected == actual else [f"DSSAT {expected[:3]} cropsimpy {actual[:3]}"]
    return sum(map(len, expected)), found


def standard_name(name):
    """The usual name of an output file named after the experiment (``FNAME = Y``)."""
    stem, _, extension = name.rpartition(".")
    if len(stem) == 8 and len(extension) == 3 and extension[0] == "O":
        for usual, opcode, _ in OUTPUT_CDE:
            if opcode == extension[1:]:
                return usual
    return name


def compare(folder, results, verbose=3):
    """Compare every output file of ``folder`` and return {file: (fields, differences)}."""
    folder = Path(folder)
    by_run = {r.run: r for r in results}
    report = {}
    for path in sorted(folder.iterdir()):
        name = standard_name(path.name)
        if name in DAILY:
            report[name] = compare_daily(path, DAILY[name], results)
        elif name == "Summary.OUT":
            report[name] = compare_summary(path, results)
        elif name in TEXT_LINES:
            report[name] = compare_data_lines(path, TEXT_LINES[name], results)
        elif name in ("WARNING.OUT", "INFO.OUT"):
            report[name] = compare_messages(path, name[:-4], results)
        elif name in BALANCES:
            report[name] = compare_balance(path, BALANCES[name], by_run)
        elif name in RUN_TABLES:
            report[name] = compare_run_table(path, RUN_TABLES[name], results)
        elif name == "MgmtEvent.OUT":
            report[name] = compare_events(path, by_run)
        elif name == "RunList.OUT":
            report[name] = compare_run_list(path, results)
        elif name == "OVERVIEW.OUT":
            report[name] = compare_text(
                path.read_text("latin-1"), "".join(r.overview for r in results)
            )
        elif name == "OUTPUT.LST":
            report[name] = compare_text(path.read_text("latin-1"), results[-1].output_list)
        elif name == "SOMLIT1.OUT":
            # The blank line between the parts of two runs belongs to neither.
            report[name] = compare_text(
                _no_blank(path.read_text("latin-1")),
                _no_blank("".join(r.som_layers for r in results)),
            )
        elif name in CSV_FILES or name.endswith(".csv"):
            text = write_csv(results, name)
            report[name] = (
                (0, ["cropsimpy writes no such csv"])
                if text is None
                else compare_text(path.read_text("latin-1"), text)
            )
        elif name == "PlantNBal.OUT":
            continue  # The seasonal N balance of CROPGRO, for the other crops of a sequence
        elif name.endswith((".OUT", ".LST")) and name not in ("Version.OUT", "ERROR.OUT"):
            report[name] = (0, ["NOT COMPARED: no comparison for this file"])
    # A run produces the files it is asked for, so OUTPUT.LST is what tells the files that
    # cropsimpy says DSSAT-CSM writes: each of them must be there.
    listed = {line.split()[0] for line in results[-1].output_list.splitlines()[3:] if line.strip()}
    there = {p.name for p in folder.iterdir()}
    extra = sorted(listed - there)
    report["(file list)"] = (
        len(listed),
        [f"cropsimpy lists, DSSAT did not write: {extra}"] if extra else [],
    )
    return report


def command(folder):
    """Return (model, mode, file, treatment) of the DSSAT-CSM command of a run folder."""
    words = (Path(folder) / "COMMAND").read_text().split()
    model = words.pop(0) if len(words[0]) > 1 else None
    mode, file = words[:2]
    return model, mode, file, int(words[2]) if len(words) > 2 else None


def dssat_error(folder):
    """How DSSAT-CSM stopped in the folder, or None: the text of ERROR.OUT, or its exit code.

    ``EXIT`` holds the exit status of the reference run: 136 is a floating-point exception,
    which leaves no ERROR.OUT.
    """
    path = Path(folder) / "ERROR.OUT"
    if path.is_file():
        return path.read_text(encoding="latin-1")
    status = Path(folder) / "EXIT"
    if status.is_file() and status.read_text().strip() not in ("", "0"):
        return f"exit status {status.read_text().strip()}"
    return None


def last_day(folder):
    """The last day that DSSAT-CSM wrote to a daily file of the folder before it stopped.

    After a floating-point exception the lines still in the buffers of the files are lost, so
    the day of the crash is later than this day by up to a buffer of the file that got furthest.
    """
    days = [0]
    for path in Path(folder).iterdir():
        if standard_name(path.name) in DAILY:
            for _, _, _, rows in read_out_text(path)[-1:]:
                if rows and "YEAR" in rows[-1]:
                    days.append(int(rows[-1]["YEAR"]) * 1000 + int(rows[-1]["DOY"]))
    return max(days) or None


def stop_day(error):
    """The day on which a simulation raised ``error``: the day of the Land in its traceback."""
    trace = error.__traceback__
    day = None
    while trace is not None:
        land = trace.tb_frame.f_locals.get("self")
        if type(land).__name__ == "Land":
            day = getattr(land, "yrdoy", day)
        trace = trace.tb_next
    return day


def run_cell(folder, extra=()):
    """Simulate the command of a folder; return (results, exception or None)."""
    model, mode, file, treatment = command(folder)
    try:
        return simulate(folder, mode, file, treatment, model=model, extra=extra), None
    except (ArithmeticError, LookupError, ValueError, NotImplementedError) as error:
        # Where DSSAT-CSM stops, with a message or a floating-point exception
        return getattr(error, "results", []), error


def check(folder, extra=()):
    """Simulate a run folder and compare it: what the manifest of the fixtures records.

    ``runs`` is the number of runs, ``files`` and ``fields`` what was compared, ``known`` the
    differences by file (the day and code of each, without the values) and ``stop`` how both
    programs stopped, if they did: the exception of cropsimpy, the day it was raised on and
    the last day DSSAT-CSM wrote.
    """
    results, error = run_cell(folder, extra)
    stopped = dssat_error(folder)
    report = compare(folder, results) if results else {}
    record = {
        "command": (Path(folder) / "COMMAND").read_text().strip(),
        "runs": len(results),
        "files": len(report),
        "fields": sum(fields for fields, _ in report.values()),
        "known": {
            name: [line.split(":")[0] for line in found]
            for name, (_, found) in report.items()
            if found
        },
    }
    if stopped or error is not None:
        record["stop"] = {
            "dssat": _stop_text(stopped),
            "error": type(error).__name__ if error is not None else None,
            # Without the folders of the machine in the paths of the message (of Windows too)
            "message": re.sub(r"[^\s'\"]*[\\/]", "", str(error))[:60] if error else None,
            "day": stop_day(error) if error is not None else None,
            "last_day": last_day(folder),
        }
    return record, report, error


def _stop_text(stopped):
    """The message of ERROR.OUT (its last lines), or the exit status of a crash."""
    if not stopped:
        return None
    lines = [line.strip() for line in stopped.splitlines() if line.strip()]
    lines = [line for line in lines if not line.startswith(("Additional", "Please"))]
    return " | ".join(lines[-2:])[:160]


KEPT = (".OUT", ".LST", ".csv", ".v48", ".CUL", ".ECO", ".WTH", ".WTG", ".CLI")


def pack(runs, out, names):
    """Write ``out/<cell>.tar.xz`` with the inputs and the outputs of DSSAT-CSM of each cell."""
    import io
    import lzma
    import tarfile

    for name in names:
        folder = Path(runs) / name
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as archive:
            for path in sorted(folder.iterdir()):
                keep = (
                    path.suffix in KEPT
                    or path.name in ("COMMAND", "EXIT")
                    or path.suffix[1:3] in ("SG", "SN", "SQ")
                    or standard_name(path.name) != path.name
                )
                if not keep or path.name in ("EXIT",) and path.read_text().strip() == "0":
                    continue
                info = tarfile.TarInfo(path.name)
                data = path.read_bytes()
                info.size = len(data)
                info.mode = 0o644
                archive.addfile(info, io.BytesIO(data))
        packed = lzma.compress(buffer.getvalue(), preset=9 | lzma.PRESET_EXTREME)
        (Path(out) / f"{name}.tar.xz").write_bytes(packed)
        print(f"{name}: {len(packed)} bytes")


def unpack(archive, folder):
    """Unpack a cell of the fixtures into ``folder``."""
    import tarfile

    with tarfile.open(archive, mode="r:xz") as tar:
        tar.extractall(folder, filter="data")


def main():
    import json

    if sys.argv[1] == "--pack":
        runs, out = sys.argv[2:4]
        pack(runs, out, sys.argv[4:])
        return
    if sys.argv[1] == "--manifest":
        runs, target = sys.argv[2:4]
        extra = sys.argv[4:]
        manifest = {}
        for folder in sorted(Path(runs).iterdir()):
            if (folder / "COMMAND").is_file():
                manifest[folder.name] = check(folder, extra)[0]
                print(folder.name, json.dumps(manifest[folder.name])[:150], flush=True)
        Path(target).write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")
        return
    folder = sys.argv[1]
    record, report, error = check(folder, sys.argv[2:])
    stopped = dssat_error(folder)
    if stopped:
        print("DSSAT STOPPED:", record["stop"]["dssat"])
    if error is not None:
        import traceback

        traceback.print_exception(error, limit=-5)
        print(f"STOP: {type(error).__name__}: {error}")
        print(
            f"STOP DAY: cropsimpy {stop_day(error)}, last day written by DSSAT {last_day(folder)}"
        )
    bad = 0
    for name, (fields, found) in report.items():
        mark = "ok  " if not found else "DIFF"
        bad += bool(found)
        print(f"{mark} {name:18s} {fields:8d} fields, {len(found)} differences")
        for line in found[:3]:
            print("      " + line)
    stop = (
        "both stop"
        if stopped and error
        else "ONLY DSSAT STOPS"
        if stopped
        else "ONLY CROPSIMPY STOPS"
        if error
        else "no stop"
    )
    print(
        f"TOTAL {record['files']} files, {record['fields']} fields, {bad} files differ, "
        f"runs {record['runs']}, {stop}"
    )
    sys.exit(1 if bad or bool(stopped) != (error is not None) else 0)


if __name__ == "__main__":
    main()
