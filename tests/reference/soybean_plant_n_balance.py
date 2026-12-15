"""Read the component and input tables in CROPGRO's PlantNBal.OUT for validation."""

import re
from pathlib import Path

# PlantNBal.for prints vertical tables without machine-readable column codes.
# The first seven rows give the harvest, loss and total for each component.
_CODES = [
    "WTNLF",
    "WTNLO",
    "WTNLA",
    "WTNST",
    "WTNSO",
    "WTNSA",
    "WTNSH",
    "WTNSHO",
    "WTNSHA",
    "WTNSD",
    "WTNSDO",
    "WTNSDA",
    "WTNRT",
    "WTNRO",
    "WTNRA",
    "WTNNOD",
    "WTNNO",
    "WTNNA",
    "WTNHAR",
    "WTNOFF",
    "WTNALL",
    "TNLEAK",
    "N_OUTPUT",
    "SEEDNI",
    "WTNFX",
    "WTNUP",
    "N_INPUT",
]


def read_plant_n_balance(path: Path) -> dict[int, dict[str, str]]:
    """Return the 27 printed values per run, preserving decimal places and overflow."""
    runs = {}
    for block in path.read_text(encoding="latin-1").split("*RUN")[1:]:
        run = int(block.partition(":")[0])
        table = block.split("PLANT COMPONENT", 1)[1].partition("* Lost")[0]
        fields = re.findall(r"-?\d+\.\d+|\*{2,}", table)
        runs[run] = dict(zip(_CODES, fields, strict=True))
    return runs
