"""Compare coupled Python soybean or canola simulations with saved DSSAT-CSM 4.8.6.4 runs.

Run from the checkout with ``PYTHONPATH=src python tests/reference/validate_soybean.py
--reference /path/to/baseline --data /path/to/dssat-csm-data --out /tmp/soy-check``.
For canola, add --crop CN. The reference directory has one folder per experiment with FileX, FileT and OUT
files from a DSSAT run in mode A. The data directory supplies Soil and Weather.
Use ``--only CLMO8501 UFGA7802:2`` to report a subset. The validator also
simulates earlier treatments, since a few soil variables persist
between treatments in mode A. No model executable is used.

Each daily row is matched by date and occurrence within the date. Missing
and extra records are listed separately and fail both coverage checks. The
reference value determines the last decimal place. A discrepancy is a difference
larger than half a unit at that place. Percent differences use the absolute
DSSAT value as denominator. A discrepancy from zero has no finite percentage
and is included in the large-error file, as are differences in missing status.
Calendar dates, day counts, identifiers and crop status are exact. With
--check-tolerance any field outside tolerance or coverage gap causes exit 1.
--strict also rejects smaller differences at the precision DSSAT prints.
"""

import argparse
import csv
import json
import math
import re
import sys
import time
import traceback
from collections import Counter, defaultdict, deque
from contextlib import ExitStack
from dataclasses import asdict, dataclass
from decimal import Decimal
from functools import cache
from itertools import pairwise
from pathlib import Path

from cropsimpy.core.outputs import OUTPUT_FILES
from cropsimpy.core.session import Session
from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
from cropsimpy.io.observed import read_observed_text
from cropsimpy.management import Experiment
from cropsimpy.soil import Soil
from cropsimpy.weather import Weather

if __package__:
    from .soybean_plant_n_balance import read_plant_n_balance
else:
    from soybean_plant_n_balance import read_plant_n_balance

DAILY = {
    "PlantGro": "daily",
    "PlantN": "plant_n",
    "PlantP": "plant_p",
    "PlantC": "plant_c",
    "ETPhot": "etphot",
    "Pest": "pest",
    "FreshWt": "fresh_weight",
    "Weather": "weather",
    "ET": "et",
    "SoilWat": "soil_water",
    "SoilTemp": "soil_temperature",
    "SoilNi": "soil_n",
    "SoilPi": "soil_p",
    "N2O": "n2o",
    "Mulch": "mulch",
    "SoilOrg": "soil_organic",
    "SoilDyn": "soil_dynamics",
    "SoilWater": "soil_water_layers",
    "GHG": "ghg",
    "MgmtOps": "management",
    "SOMLITC": "som_carbon",
    "SOMLITN": "som_nitrogen",
    "SOMLITP": "som_phosphorus",
}
SEASONAL = {
    "Summary": "summary",
    "PlantNBal": "plant_n_balance",
    "SoilNBalSum": "n_balance",
    "SoilCBalSum": "carbon_balance_summary",
    "SWBalSum": "water_balance_summary",
    "EnvSum": "env_summary",
    "Evaluate": "evaluate",
}
# The fields before SDAT use fixed widths, including a potentially blank name.
SITE_ENDS = (9, 16, 19, 22, 25, 28, 37, 46, 72, 81, 90, 96, 107, 124, 140, 150)
IDENTIFIERS = ("experiment", "treatment", "run", "file")
EXACT = {
    "TRNO",
    "RUNNO",
    "YEAR",
    "DOY",
    "DAS",
    "DAP",
    "SDAT",
    "PDAT",
    "EDAT",
    "ADAT",
    "MDAT",
    "HDAT",
    "EDAP",
    "ADAP",
    "MDAP",
    "CRST",
    "NDCH",
    "NDCH1",
    "NDCH2",
    "NDCH3",
    "NDCH4",
    # Evaluate.OUT appends S (simulated) or M (measured) to each stage age.
    *(
        phase + suffix
        for phase in ("EDAP", "ADAP", "PD1P", "PDFP", "MDAP", "R8AP")
        for suffix in "SM"
    ),
}
DETAIL = ("variable", "reference", "python", "status", "absolute_error", "percent_error")
DEFAULT_GENOTYPES = Path(__file__).resolve().parents[1] / "data/inputs"


@cache
def _dates(path):
    """The first and last dates of a weather file, as YYYYDDD."""
    days = []
    for line in path.read_text(encoding="latin-1").splitlines():
        token = line[:7].split()[0] if line[:7].strip() else ""
        if token.isdigit() and len(token) in (5, 7) and line[:1] != "@":
            day = int(token)
            if len(token) == 5:
                day += (1900 if day // 1000 > 35 else 2000) * 1000
            days.append(day)
    return days[0], days[-1]


def soil_file(code, paths):
    """Return the file that DSSAT reads a soil profile from, among those that have it.

    ipexp.for takes SOIL.SOL when the soil folder has one, and IPSOIL_Inp.for goes on to the
    file named by the first two characters of the identifier when the profile is not there:
    a profile that both files describe is that of SOIL.SOL. One that only another file has is
    still given, from the last of them.
    """
    by_name = {path.name.upper(): path for path in paths}
    return by_name.get("SOIL.SOL") or by_name.get(f"{code[:2].upper()}.SOL") or paths[-1]


class Inputs:
    """Resolve FileX fields using the DSSAT data distribution."""

    def __init__(self, data, genotypes, crop="SB"):
        self.crop = crop
        self.data = data
        self.genotypes = genotypes
        self.species = Species.from_spe(genotypes / f"{self.crop}GRO048.SPE")
        self.soil = cache(self.soil)
        self.weather = cache(self.weather)
        self.genotype = cache(self.genotype)
        found = {}
        for path in sorted((data / "Soil").glob("*.SOL")):
            for line in path.read_text(encoding="latin-1").splitlines():
                if line.startswith("*"):
                    found.setdefault(line[1:11].strip(), []).append(path)
        self.profiles = {code: soil_file(code, paths) for code, paths in found.items()}
        if not self.profiles:
            raise FileNotFoundError(f"no soil profiles under {data / 'Soil'}")

    def soil(self, code):
        return Soil.from_sol(self.profiles[code], code)

    def weather_for(self, experiment, trt):
        """Include all weather years through the last scheduled harvest."""
        start = experiment.simulation_control(trt.sm).general.sdate
        if start is None:
            start = experiment.planting(trt.mp).pdate
        harvest = experiment.harvest(trt.mh)
        last = start.year + 1
        if harvest:
            for event in harvest.events:
                if event.hdate:
                    last = max(last, event.hdate.year)
        return self.weather(experiment.field(trt.fl).wsta, start.year, last)

    def weather(self, station, year, last=None):
        root = self.data / "Weather"
        path = root / f"{station}.WTH"
        if path.is_file():
            # A station given as the name of its file (CORD8601): DSSAT opens the file of the
            # next year when the season goes past the end of the year.
            more = []
            if re.fullmatch(r"[A-Z0-9]{4}\d{4}", station):
                for following in range(1, max(4, (last or year) - year + 1)):
                    yy = (int(station[4:6]) + following) % 100
                    later = root / f"{station[:4]}{yy:02d}{station[6:]}.WTH"
                    # A file that goes on into the next year (IBMC9601) needs no other.
                    if (
                        not later.is_file()
                        or _dates(later)[0] <= _dates(more[-1] if more else path)[1]
                    ):
                        break
                    more.append(later)
            return Weather.from_wth(path, *more)
        # Short station codes use one file per calendar year. A perennial run
        # can cross several year boundaries within a single DSSAT season.
        paths = [root / f"{station}{year % 100:02d}01.WTH"]
        for y in range(year + 1, (last or year + 1) + 1):
            later = root / f"{station}{y % 100:02d}01.WTH"
            if not later.is_file() or _dates(later)[0] <= _dates(paths[-1])[1]:
                break
            paths.append(later)
        return Weather.from_wth(*paths)

    def genotype(self, code):
        cultivar = Cultivar.from_cul(self.genotypes / f"{self.crop}GRO048.CUL", code)
        return cultivar, Ecotype.from_eco(self.genotypes / f"{self.crop}GRO048.ECO", cultivar.eco)

    def start_experiment(self, filex):
        """Keep state between treatments of a FileX, as in a DSSAT mode A run."""
        outputs = {name + ".OUT" for name in DAILY | SEASONAL if name + ".OUT" in OUTPUT_FILES}
        self.session = Session("A", outputs=outputs)
        self.options = {}
        # Leave FileA to the same CROPGRO discovery path used by simulate() and Session.
        file_t = filex.with_suffix(f".{self.crop}T")
        if file_t.is_file():
            self.options["observed_daily"] = read_observed_text(file_t)

    def run(self, experiment, number):
        trt = experiment.treatment(number)
        field = experiment.field(trt.fl)
        cultivar, ecotype = self.genotype(experiment.cultivar(trt.cu).ingeno)
        options = dict(
            weather=self.weather_for(experiment, trt),
            soil=self.soil(field.id_soil),
            cultivar=cultivar,
            ecotype=ecotype,
            species=self.species,
            **self.options,
        )
        return self.session.run(experiment, number, **options)[0]


def read_reference(folder, reports=None):
    """Read each file once per experiment, preserving the printed decimals."""
    tables = defaultdict(dict)
    for name in DAILY | SEASONAL:
        # Optional zipfile.Path keeps the numeric fixtures compressed. The
        # existing Summary.OUT and FileX inputs stay in the experiment folder.
        root = folder if reports is None or name == "Summary" else reports
        path = root / (name + ".OUT")
        if not path.exists():
            continue
        if name == "PlantNBal":
            for run, values in read_plant_n_balance(path).items():
                tables[run][name] = values
            continue
        columns = None
        run = None
        for line in path.read_text(encoding="latin-1").splitlines():
            if line.startswith("*RUN"):
                run = int(line[4:].split(":")[0])
                columns = None
            elif line.startswith("@"):
                columns = [token.rstrip(".") for token in line[1:].split()]
                ends = [m.end() for m in re.finditer(r"\S+", line)]
            elif columns and line.strip() and line[0] not in "*!$":
                if name == "Summary":
                    fields = [
                        line[start:end].strip() for start, end in zip((0, *SITE_ENDS), SITE_ENDS)
                    ] + line[150:].split()
                    if len(fields) != len(columns):
                        # A field as wide as its column (CH4EM) touches the one before. The
                        # "@" of the headings is a word of its own.
                        fields[len(SITE_ENDS) :] = [
                            line[start:end].strip()
                            for start, end in pairwise((150, *ends[len(SITE_ENDS) + 1 :]))
                        ]
                else:
                    fields = line.split()
                    if len(fields) != len(columns):
                        # Adjacent full-width fields in PlantC.OUT may touch.
                        # (The "@" of EnvSum.OUT is a word of its own.)
                        last = ends[-len(columns) :]
                        if "FILEX" in columns:  # Left-aligned: the name goes on after its heading
                            at = columns.index("FILEX")
                            last[at] = line.index(" ", last[at])
                        fields = [line[a:b].strip() for a, b in zip([0, *last], last)]
                row = dict(zip(columns, fields, strict=True))
                if name in DAILY:
                    tables[run].setdefault(name, []).append(row)
                else:
                    tables[int(fields[0])][name] = row
    return tables


@dataclass
class Stats:
    """One treatment, file and variable."""

    compared: int = 0
    mismatches: int = 0
    large: int = 0
    unavailable: int = 0
    first_difference: int | None = None
    maximum_error: float = 0.0
    worst_date: int | None = None
    worst_reference: str = ""
    worst_python: float | None = None


def difference(text, value, code=None):
    """Classify one reference field at the precision of its printed value."""
    if value is None:
        return "absent", None, None
    if text and set(text) == {"*"}:
        return "overflow", None, None
    try:
        ref = float(text)
    except ValueError:
        return ("match" if text == str(value).strip() else "text"), None, None
    try:
        actual = float(value)
    except (TypeError, ValueError):
        return "invalid", None, None
    if not math.isfinite(actual) or not math.isfinite(ref):
        return "invalid", None, None
    error = abs(actual - ref)
    # GHG_mod.for computes these signed net fluxes from differences in
    # carbon stocks. A net flux can legitimately print as -99.
    signed_flux = code in ("CO2ENC", "CO2END", "CCEQC", "TCEQC")
    if not signed_flux and (ref == -99.0) != (actual == -99.0):
        return "missing", error, None
    if code in EXACT and error:
        return "discrete", error, None
    digits = len(text.partition(".")[2])
    # A binary64 subtraction can overshoot the exact decimal half-unit
    # (e.g. SOMCT = 168065.375 printed as 168065.38). Only accept an
    # overshoot when the value actually formats to the reference number.
    if error <= 0.5 * 10.0**-digits + 1.0e-12 or (digits and float(f"{actual:.{digits}f}") == ref):
        return "match", error, None
    if ref == 0.0:
        return "from_zero", error, None
    percent = error * 100.0 / abs(ref)
    # For printed balances, 0.020 to 0.021 is exactly 5%, even though
    # subtraction in binary64 puts it a few ulps above the boundary.
    if isinstance(value, str) and math.isclose(percent, 5.0, rel_tol=1e-14):
        exact = abs(Decimal(value) - Decimal(text)) * 100 / abs(Decimal(text))
        return ("over_5pct" if exact > 5 else "difference"), error, float(exact)
    return ("over_5pct" if percent > 5.0 else "difference"), error, percent


def compare_daily(writers, key, expected, simulated):
    """Align rows on the printed date, including repeated season-end records."""
    by_day = defaultdict(deque)
    for row in simulated:
        if "YEAR" in row and "DOY" in row:
            by_day[int(row["YEAR"]) * 1000 + int(row["DOY"])].append(row)
    stats = {code: Stats() for code in expected[0]}
    totals = Counter(reference_rows=len(expected), python_rows=len(simulated))

    @cache
    def decimals(code):
        """The decimals of a column, from the first record that shows a number."""
        for record in expected:
            text = record[code]
            if set(text) != {"*"} and "." in text:
                return len(text.partition(".")[2])
        return None

    for reference in expected:
        date = int(reference["YEAR"]) * 1000 + int(reference["DOY"])
        if not by_day[date]:
            totals["missing_rows"] += 1
            writers["rows"].writerow((*key, date, reference["DAS"], "missing"))
            continue
        row = by_day[date].popleft()
        if key[-1] == "PlantGro.OUT":
            growth = []
            for var in ("CWAD", "GWAD"):
                observed = float(reference[var])
                model = row.get(var)
                delta = model - observed if model is not None else None
                pct = delta * 100.0 / abs(observed) if observed and delta is not None else None
                growth.extend((reference[var], model, delta, pct))
            writers["growth"].writerow((*key, date, reference["DAS"], *growth))
        for code, text in reference.items():
            stat = stats[code]
            value = row.get(code)
            status, error, percent = difference(text, value, code)
            if status == "overflow" and value is not None:
                # DSSAT printed asterisks: the value did not fit its field (-10.123 in F6.3).
                # The Python value must not fit either, written with the decimals that the
                # other records of the column show.
                digits = decimals(code)
                if digits is not None:
                    fits = len(f"{float(value):.{digits}f}") <= len(text)
                    status = "overflow_fits" if fits else "match"
            if status in ("absent", "overflow"):
                stat.unavailable += 1
                continue
            stat.compared += 1
            if error is not None and error > stat.maximum_error:
                stat.maximum_error = error
                stat.worst_date = date
                stat.worst_reference = text
                stat.worst_python = value
            if status == "match":
                continue
            stat.mismatches += 1
            if stat.first_difference is None:
                stat.first_difference = date
            if status != "difference":
                stat.large += 1
                writers["large"].writerow(
                    (*key, date, reference["DAS"], code, text, value, status, error, percent)
                )
    for day, rows in by_day.items():
        for row in rows:
            totals["extra_rows"] += 1
            writers["rows"].writerow((*key, day, row.get("DAS"), "extra"))
    for code, stat in stats.items():
        writers["variables"].writerow((*key, code, *asdict(stat).values()))
        for field in ("compared", "mismatches", "large", "unavailable"):
            totals[field] += getattr(stat, field)
    return totals


def compare_season(writers, key, expected, actual):
    totals = Counter()
    for code, text in expected.items():
        value = actual.get(code)
        status, error, percent = difference(text, value, code)
        writers["seasonal"].writerow((*key, code, text, value, status, error, percent))
        if status in ("absent", "overflow"):
            totals["unavailable"] += 1
        else:
            totals["compared"] += 1
            if status != "match":
                totals["mismatches"] += 1
                if status != "difference":
                    totals["large"] += 1
    return totals


def open_reports(stack, out):
    out.mkdir(parents=True, exist_ok=True)
    writers = {}
    for name, fields in {
        "seasonal": DETAIL,
        "growth": (
            "yrdoy",
            "das",
            "CWAD_fortran",
            "CWAD_python",
            "CWAD_delta",
            "CWAD_pct",
            "GWAD_fortran",
            "GWAD_python",
            "GWAD_delta",
            "GWAD_pct",
        ),
        "large": ("yrdoy", "das", *DETAIL),
        "variables": ("variable", *asdict(Stats())),
        "rows": ("yrdoy", "das", "status"),
    }.items():
        stream = stack.enter_context((out / f"{name}.csv").open("w", newline="", encoding="utf-8"))
        writers[name] = csv.writer(stream)
        writers[name].writerow((*IDENTIFIERS, *fields))
    return writers


def validate(args, writers, *, reports=None, inputs=None):
    if inputs is None:
        inputs = Inputs(args.data, args.genotypes, getattr(args, "crop", "SB"))
    runs = []
    totals = defaultdict(Counter)
    selected = set(args.only or ())
    matched = set()
    for filex in sorted(args.reference.glob(f"*/*.{inputs.crop}X")):
        name = filex.stem
        if selected and not any(label.partition(":")[0] == name for label in selected):
            continue
        experiment = Experiment.from_filex(filex)
        reference = read_reference(filex.parent, reports / name if reports is not None else None)
        inputs.start_experiment(filex)
        pending = []
        for run, entry in enumerate(experiment.treatments, 1):
            labels = {name, f"{name}:{entry.n}"}
            if selected and not labels & selected:
                pending.append(entry.n)
                continue
            matched.update(labels & selected)
            start = time.perf_counter()
            record = {"experiment": name, "treatment": entry.n, "run": run, "files": {}}
            runs.append(record)
            try:
                tables = reference[run]
                if int(tables["Summary"]["TRNO"]) != entry.n:
                    raise ValueError("Summary.OUT and FileX treatment numbers differ")
                if pending:
                    for earlier in pending:
                        inputs.run(experiment, earlier)
                    pending.clear()
                    record["preparation_seconds"] = time.perf_counter() - start
                simulation_start = time.perf_counter()
                result = inputs.run(experiment, entry.n)
                record["simulation_seconds"] = time.perf_counter() - simulation_start
                for table, expected in tables.items():
                    key = name, entry.n, run, table + ".OUT"
                    if table in DAILY:
                        actual = getattr(result, DAILY[table], [])
                        stats = compare_daily(writers, key, expected, actual)
                    else:
                        actual = getattr(result, SEASONAL[table], {})
                        if table == "SoilNBalSum" and actual:
                            # This writer takes its identifying columns from the run header.
                            summary = result.summary
                            actual = {
                                "Run": summary["RUNNO"],
                                # CONTROL % TRTNUM: the position of the treatment (mode A)
                                "TN": run,
                                "CR": summary["CR"],
                                "FILEX": f"{summary['EXNAME']}.{summary['CR']}X",
                                **actual,
                            }
                        stats = compare_season(writers, key, expected, actual)
                    record["files"][table] = dict(stats)
                    totals[table].update(stats)
                record["status"] = "completed"
            except Exception:  # noqa: BLE001 - report the failure and continue with other runs
                record["status"] = "error"
                record["error"] = traceback.format_exc()
                print(name, entry.n, record["error"], file=sys.stderr, flush=True)
            record["elapsed_seconds"] = time.perf_counter() - start
            if not args.quiet:
                print(
                    name, entry.n, record["status"], f"{record['elapsed_seconds']:.3f}s", flush=True
                )
    if not runs or selected - matched:
        raise ValueError(
            f"no matching treatments for {sorted(selected - matched) or args.reference}"
        )
    return runs, totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crop", default="SB", help="crop code of a CROPGRO crop")
    parser.add_argument("--reference", type=Path, required=True, help="DSSAT results by experiment")
    parser.add_argument("--data", type=Path, required=True, help="DSSAT data with Weather and Soil")
    parser.add_argument("--genotypes", type=Path, default=DEFAULT_GENOTYPES)
    parser.add_argument("--out", type=Path, required=True, help="directory for diagnostics")
    parser.add_argument("--only", nargs="+", help="experiment or experiment:treatment")
    parser.add_argument("--quiet", action="store_true")
    parser.add_argument("--strict", action="store_true", help="fail on discrepancies or gaps")
    parser.add_argument(
        "--check-tolerance", action="store_true", help="fail on gaps or differences above 5%"
    )
    args = parser.parse_args()
    start = time.perf_counter()
    with ExitStack() as stack:
        runs, totals = validate(args, open_reports(stack, args.out))
    errors = len([run for run in runs if run["status"] == "error"])
    report = {
        "experiments": len({run["experiment"] for run in runs}),
        "treatments": len(runs),
        "errors": errors,
        "elapsed_seconds": time.perf_counter() - start,
        "files": totals,
        "runs": runs,
    }
    with (args.out / "validation.json").open("w", encoding="utf-8") as f:
        json.dump(report, f, indent=2, allow_nan=False)
    print(json.dumps({k: v for k, v in report.items() if k != "runs"}, indent=2))
    failed = "mismatches" if args.strict else "large"
    incomplete = any(
        t[failed] or t["missing_rows"] or t["extra_rows"] or t["unavailable"]
        for t in totals.values()
    )
    return int(bool(errors or ((args.strict or args.check_tolerance) and incomplete)))


if __name__ == "__main__":
    sys.exit(main())
