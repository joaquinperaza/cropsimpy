"""Check internal CROPGRO states on every integration day, before output rounding."""

import gzip
from collections import defaultdict
from math import isfinite

from cropsimpy.core.fortran import single
from cropsimpy.crops.crgro.model import Crgro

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
    """Every daily state must equal its DSSAT REAL, including tiny nonzero rates."""
    trt = {(r["experiment"], r["run"]): r["treatment"] for r in runs}
    totals = defaultdict(lambda: [0.0, 0.0])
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
                assert single(py) == ref, (key, field, ref, py)
    assert not records, list(records)[:3]
    assert len(totals) == 189
    for treatment, (expected_n, actual_n) in totals.items():
        assert actual_n == expected_n, treatment
