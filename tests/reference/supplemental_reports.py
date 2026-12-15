"""Shared DSSAT comparisons for messages and detailed CROPGRO balance reports."""

from collections import Counter
from decimal import Decimal
from pathlib import Path

from reference.validate_soybean import difference

from cropsimpy.core.outputs import OUTPUT_FILES
from cropsimpy.io.out import read_balance_report


def _line(line):
    """Keep file names and indentation, omitting machine-specific directories and padding."""
    line = line.rstrip()
    if line.endswith((".WTH", ".WDA", ".ECO")):
        path = line.lstrip()
        return line[: len(line) - len(path)] + Path(path).name
    return line


def message_fields(message):
    return message.run, message.errkey, message.yrdoy, [_line(line) for line in message.lines]


def compare_balances(reference, runs, inventory):
    """Check labels, dates, numeric fields and report boundaries for a set of seasonal reports."""
    counts = Counter()
    outside = {}
    for name in inventory:
        for path in sorted(reference.glob("*/" + name)):
            for expected in read_balance_report(path):
                key = (path.parent.name, expected.run)
                report = getattr(runs[key], OUTPUT_FILES[name].attribute)
                assert expected.rows == report["daily"] == [], (key, name)
                actual = report["season"].splitlines()
                for i, (left, right) in enumerate(zip(expected.season, actual, strict=True), 1):
                    for j, (ref, value) in enumerate(
                        zip(left.split(), right.split(), strict=True), 1
                    ):
                        if ref == value:
                            continue
                        status, *_ = difference(ref, value)
                        if status in ("match", "difference"):
                            continue
                        assert status in ("over_5pct", "from_zero"), (key, name, left, right)
                        # Every known difference is in the final residual, never in a flux or stock.
                        assert i == len(actual) and j == len(right.split()), (
                            key,
                            name,
                            left,
                            right,
                        )
                        ident = (name, *key)
                        assert ident not in outside
                        outside[ident] = ref, value
                counts[name] += 1
    assert counts == inventory
    return outside


def check_residuals(balance_residuals, limits):
    """Any new or larger residual discrepancy is a hard failure, including from zero."""
    records = limits.read_text("ascii").splitlines()
    known = {}
    for record in records[1:]:
        name, experiment, run, printed, limit = record.split()
        key = (name, experiment, int(run))
        assert key not in known
        known[key] = printed, Decimal(limit)
    for key, (ref, value) in balance_residuals.items():
        assert key in known, (key, ref, value)
        reference, limit = known[key]
        assert reference == ref
        assert abs(Decimal(value) - Decimal(ref)) <= limit, (key, ref, value)
