"""Check internal CROPGRO states on every integration day, before output rounding."""

import gzip
from collections import defaultdict
from math import isfinite

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.model import Crgro

from .report_differences import exceeds

FIELDS = ("rtdep", "nfixn", "wrdotn", "wtnfx")


def capture(records):
    """Observe the normal mode-A runs. No reference values enter the simulation."""
    integrate = Crgro.integr

    def observe(crop, day):
        integrate(crop, day)
        s = crop.state
        key = (crop.setup.excode.removesuffix("SB"), crop.setup.trtno, s.das, s.yrdoy)
        if key in records:
            raise AssertionError(f"duplicate integration day {key}")
        records[key] = (s.rtdep, s.nfixn, s.wrdotn, s.wtnfx)

    return observe


def compare_daily(cases, records, runs):
    """Check dates, per-day error limits, and the daily sum of fixed nitrogen."""
    trt = {(r["experiment"], r["run"]): r["treatment"] for r in runs}
    with gzip.open(cases / "process_limits.txt.gz", "rt", encoding="ascii") as stream:
        next(stream)
        limits = {}
        for line in stream:
            name, number, date, field, error = line.split()
            key = (name, int(number), int(date), field)
            assert key not in limits and field in FIELDS
            limits[key] = float(error)
    totals = defaultdict(lambda: [0.0, 0.0])
    pending = defaultdict(list)
    regressions = []
    with gzip.open(cases / "processes.txt.gz", "rt", encoding="ascii") as stream:
        assert next(stream).split()[4:] == list(FIELDS)
        for line in stream:
            name, run, das, date, *values = line.split()
            number = trt[name, int(run)]
            key = (name, number, int(das), int(date))
            actual = records.pop(key)
            expected = [single(float(x)) for x in values]
            total = totals[name, number]
            total[0] += expected[1]
            total[1] += actual[1]
            for field, ref, py in zip(FIELDS, expected, actual, strict=True):
                assert isfinite(py) and isfinite(ref), (key, field)
                error = abs(py - ref)
                if error <= 0.05 * abs(ref):
                    continue
                cell = (name, number, int(date), field)
                limit = limits.get(cell)
                detail = f"{name} T{number} DAS {das} {date} {field} DSSAT={ref} Python={py}"
                if limit is None or exceeds(error, limit):
                    regressions.append(detail)
                else:
                    pending[field].append(detail)
    assert not records, list(records)[:3]
    assert len(totals) == 189
    for treatment, (expected_n, actual_n) in totals.items():
        assert abs(actual_n - expected_n) <= 0.05 * abs(expected_n), treatment
    return pending, regressions
