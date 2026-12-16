"""Track individual disagreements with the CROPGRO Docker reference runs."""

import math
from collections import defaultdict


def diagnostics(row):
    """Report relative and absolute errors, including differences from a printed zero."""
    day = row.get("yrdoy") or "season"
    rel = row["percent_error"]
    relative = f"{float(rel):.3f}%" if rel else row["status"]
    return (
        f"{row['experiment']} T{row['treatment']} {day} {row['file']} {row['variable']} "
        f"DSSAT={row['reference']} Python={row['python']} "
        f"abs={row['absolute_error']} ({relative})"
    )


def cell(row):
    return (
        row["experiment"],
        row["treatment"],
        row["file"],
        row.get("yrdoy") or "-",
        row["variable"],
    )


def exceeds(error, limit):
    return error > limit and not math.isclose(error, limit, rel_tol=1e-9, abs_tol=1e-12)


def classify(rows, known):
    """Compare two audit inventories without allowing a new or larger error."""
    pending = defaultdict(list)
    regressions = []
    seen = set()
    for row in rows:
        if row["status"] in ("match", "difference"):
            continue
        key = cell(row)
        if key in seen or key not in known or row["status"] not in ("over_5pct", "from_zero"):
            regressions.append(diagnostics(row))
        else:
            group, reference, limit = known[key]
            error = float(row["absolute_error"])
            if reference != row["reference"] or exceeds(error, limit):
                regressions.append(f"{diagnostics(row)} (previous abs={limit})")
            else:
                pending[group].append(row)
        seen.add(key)
    return pending, regressions
