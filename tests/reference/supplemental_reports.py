"""Shared DSSAT comparisons for messages and detailed CROPGRO balance reports."""

from collections import Counter
from pathlib import Path

from reference.validate_soybean import difference

from cropsimpy.core.outputs import OUTPUT_FILES
from cropsimpy.io.out import read_balance_report


def _line(line):
    """Keep file names and indentation, omitting machine-specific directories and padding."""
    line = line.rstrip()
    if line.endswith((".WTH", ".WTG", ".WDA", ".ECO", ".SDA")):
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
                        if status != "match":
                            outside[name, *key, i, j] = ref, value, status
                counts[name] += 1
    assert counts == inventory
    return outside
