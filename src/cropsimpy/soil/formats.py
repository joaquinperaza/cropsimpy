"""Text helpers of the reports of the soil modules.

The reports of the soil balances (``SoilWatBal.OUT``, ``SoilNiBal.OUT``, ``SoilNoBal.OUT``,
``SoilCBal.OUT``) are text. Their numbers are written with the edit descriptors of
`cropsimpy.core.fortran` (`f_fmt`, `i_fmt`, `tab`); these helpers put the lines together.
"""


def report_text(lines: list[str]) -> str:
    """Join the lines of a report, without the blank lines at its start and end."""
    first = 0
    while first < len(lines) and not lines[first].strip():
        first = first + 1
    last = len(lines)
    while last > first and not lines[last - 1].strip():
        last = last - 1
    return "\n".join(line.rstrip() for line in lines[first:last])


def filex_name(name: str) -> str:
    """Return the name of the experiment file as ``CONTROL % FILEX`` holds it.

    ``name`` is the name of the experiment (``KSAS8101WH``), which gives the file name
    (``KSAS8101.WHX``); a name that already has an extension is returned as it is.
    """
    if "." in name:
        return name
    return f"{name[:8]}.{name[8:10]}X"
