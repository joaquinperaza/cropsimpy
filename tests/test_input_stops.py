"""The values of an experiment file at which the input module of DSSAT-CSM stops, in every model.

``input_stops/runs.json`` has runs of ``dscsm048`` (v4.8.6.4) with a line of an experiment of
``session_controls/`` changed: the planting details, whose rules (``IPPLNT_Inp``) are the same for
every crop but for the weight of a transplant, which rice does not need, and are checked in a
fallow with a planting level too; the depth and the nitrogen of a fertilizer (``IPFERT``), tested as
they are in the file and not as they are rounded later; and the letter of the source of the weather
(``MAKEFILEW``), the only simulation control that has to be in capitals. ``stop`` is the error key
with which DSSAT-CSM stops, or null if it simulates the run. The missing planting date of a run
depends on the planting option of the run before (``before``): the input module has not read its own.

See "Values that stop the input module" in ``tests/data/README.md``.
"""

import json
import re
from unittest.mock import patch

import pytest
from conftest import DATA
from reference.sgcer_variants import put
from test_uncommon_options import inputs

from cropsimpy.core.session import Session
from cropsimpy.core.simulation import Land

RUNS = json.loads((DATA / "input_stops" / "runs.json").read_text(encoding="utf-8"))


class SeasonStarts(Exception):
    """The input module accepted the experiment: the season starts."""


def changed(text: str, edits: list) -> str:
    """The text of a FileX with values changed: section, code, value and, if given, the level.

    The code ``+`` adds a line to a section that has one table.
    """
    for section, code, value, *level in edits:
        if code == "+":
            head, rest = text.split(f"\n{section}", 1)
            table, rest = rest.split("\n\n", 1)
            text = f"{head}\n{section}{table}\n{value}\n\n{rest}"
        else:
            text = put(text, section, code, value, *level)
    return text


def arguments(folder, run, treatment):
    return inputs(folder, treatment, run["filex"], run["filex"][:8], run["model"])


@pytest.mark.parametrize(
    "run", RUNS, ids=[f"{r['model']}-{r['crop']}-{r['name']}".replace(" ", "") for r in RUNS]
)
def test_the_input_module_stops_where_dssat_does(run, tmp_path):
    source = DATA / "session_controls" / run["case"]
    for path in source.iterdir():
        if path.name != "reports.zip":
            (tmp_path / path.name).write_bytes(path.read_bytes())
    filex = tmp_path / run["filex"]
    text = changed(filex.read_text(encoding="latin-1"), run["edits"])
    filex.write_text(text, encoding="latin-1", newline="\n")
    session = Session("B")
    if "before" in run:
        session.run(**arguments(tmp_path, run, run["before"]))
    stops = pytest.raises(ValueError if run["stop"] else SeasonStarts)
    with patch.object(Land, "run", side_effect=SeasonStarts), stops as stop:
        session.run(**arguments(tmp_path, run, run["treatment"]))
    if run["stop"]:
        assert re.search(run["message"], str(stop.value))
