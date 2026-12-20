"""Compare secondary reports of the existing CERES runs, without simulating them twice.

Pack stock DSSAT-CSM 4.8.6.4 reports with
`PYTHONPATH=src:tests python tests/reference/ceres_secondary.py REFERENCE_DIR`.
Use the same *_base and *_C<n> directories as tests/data/ceres_coupled/pack.py.
"""

import gzip
import json
import re
import sys
from functools import cache
from pathlib import Path

from conftest import event_differences
from reference.phosphorus import BALANCES as P_BALANCES
from reference.phosphorus import check_balance, check_session
from reference.supplemental_reports import message_fields
from reference.validate_soybean import SEASONAL, difference

from cropsimpy.core.outputs import OUTPUT_FILES
from cropsimpy.io.out import read_balance_report, read_messages, read_mgmtevent

ROOT = Path(__file__).resolve().parents[1] / "data" / "ceres_coupled"
SUMMARIES = ("SWBalSum", "SoilNBalSum", "SoilCBalSum", "Evaluate", "EnvSum")
BALANCES = ("SoilNiBal.OUT", "SoilNoBal.OUT", "SoilWatBal.OUT", "SoilCBal.OUT")
REPORTS = {
    *(name + ".OUT" for name in SUMMARIES),
    *BALANCES,
    *P_BALANCES,
    "SoilPBalSum.OUT",
    "RunList.OUT",
    "MgmtEvent.OUT",
    "OVERVIEW.OUT",
    "WARNING.OUT",
    "INFO.OUT",
}
STAMP = re.compile(r"\b[A-Z]{3} \d\d, \d{4} \d\d:\d\d:\d\d$")


def pack(source):
    """Keep the original report contents together for compression across treatments."""
    groups = {}
    for summary in sorted(source.glob("*/SWBalSum.OUT")):
        folder = summary.parent
        crop = next(
            line.split()[3]
            for line in summary.read_text("latin-1").splitlines()
            if line.strip()[:1].isdigit()
        )
        groups.setdefault(crop, {})[folder.name] = {
            name: (folder / name).read_text("latin-1")
            for name in sorted(REPORTS)
            if (folder / name).is_file()
        }
    for crop, tables in groups.items():
        raw = json.dumps(tables, separators=(",", ":")).encode("ascii")
        (ROOT / f"reports_{crop}.json.gz").write_bytes(gzip.compress(raw, mtime=0))


@cache
def _read(crop):
    return json.loads(gzip.decompress((ROOT / f"reports_{crop}.json.gz").read_bytes()))


def _data(text):
    return [line.rstrip() for line in text.splitlines() if line.strip()[:1].isdigit()]


def _compare_tables(reports, results):
    for name in SUMMARIES:
        text = reports.get(name + ".OUT")
        if not text:
            assert name == "SoilCBalSum"
            continue
        columns = next(line[1:].split() for line in text.splitlines() if line.startswith("@"))
        for line, result in zip(_data(text), results, strict=True):
            record = getattr(result, SEASONAL[name])
            if name in ("Evaluate", "EnvSum"):
                assert record["TEXT"].rstrip() == line, (name, result.run)
                continue
            if name == "SoilNBalSum":
                summary = result.summary
                record = {
                    "Run": result.run,
                    "TN": result.trtnum,
                    "FILEX": f"{summary['EXNAME']}.{summary['CR']}X",
                    "CR": summary["CR"],
                    **record,
                }
            for code, expected in zip(columns, line.split(), strict=True):
                actual = record[code]
                assert difference(expected, actual, code)[0] == "match", (
                    name,
                    result.run,
                    code,
                    expected,
                    actual,
                )


def check_reports(folder, crop, experiment, mode, results):
    """Check the reports written by DSSAT in one session, including measured FileA fields."""
    key = experiment + ("_base" if mode == "A" else f"_C{results[0].trtnum}")
    reports = _read(crop)[key]
    _compare_tables(reports, results)
    expected = reports["RunList.OUT"].splitlines()[1:]
    assert [line.split() for line in expected] == [
        list(map(str, r.run_list.values())) for r in results
    ]
    overview = "".join(r.overview for r in results)
    for ref, got in zip(reports["OVERVIEW.OUT"].splitlines(), overview.splitlines(), strict=True):
        assert STAMP.sub("", ref.rstrip()) == STAMP.sub("", got.rstrip()), key

    # Use the same native report readers as the soil and phosphorus tests.
    for name, text in reports.items():
        if "Bal" in name or name in ("WARNING.OUT", "INFO.OUT", "MgmtEvent.OUT"):
            (folder / name).write_text(text, encoding="latin-1")
    if "MgmtEvent.OUT" in reports:
        # OPOUT can omit individual runs from a batch (e.g. ITSA1415).
        by_run = {r.run: r for r in results}
        for events in read_mgmtevent(folder / "MgmtEvent.OUT"):
            result = by_run[int(events[0]["RUN"])]
            issues = event_differences(events, result.management_events)
            assert not issues, (key, result.run, issues[:3])
    for kind in ("WARNING", "INFO"):
        path = folder / f"{kind}.OUT"
        expected = [message_fields(m) for m in read_messages(path)] if path.is_file() else []
        actual = [message_fields(m) for r in results for m in r.messages if m.kind == kind]
        assert actual == expected, (key, kind)
    for name in BALANCES:
        if name not in reports:
            continue
        for report in read_balance_report(folder / name):
            record = getattr(results[report.run - 1], OUTPUT_FILES[name].attribute)
            for line, got in zip(report.season, record["season"].splitlines(), strict=True):
                for x, y in zip(line.split(), got.split(), strict=True):
                    assert x == y or difference(x, y)[0] == "match", (key, name, line, got)
    if "SoilPBalSum.OUT" in reports:
        check_session(folder, results, count=len(results) + 1)
        for name in P_BALANCES:
            check_balance(folder, results, name)


if __name__ == "__main__":
    pack(Path(sys.argv[1]))
