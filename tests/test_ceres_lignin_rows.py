"""The rows of the lignin section of a CERES species file, as SenLig_Ceres reads them.

DSSAT-CSM v4.8.6.4 was run with each of these species files in the maize sequence
UFGA8201.SQX (CENTURY), whose harvest residues take the lignin of the roots: every file gave
the run of ``PLIGRT  0.350`` (0.35 below), the run of the stock file (0.07), or the run of the
stock file with the note "Default values used for plant lignin fractions." (None: SenLig_Ceres
read no value and used its default).
"""

import pytest
from conftest import INPUTS

from cropsimpy.core.control import Control
from cropsimpy.core.fortran import single
from cropsimpy.core.messages import MessageLog, collect
from cropsimpy.crops.ceres import SenLig, senlig_ceres
from cropsimpy.crops.ceres.lignin import DEFAULTS, PARTS
from cropsimpy.crops.genotype import Species

NOTE = ["Default values used for plant lignin fractions."]
ROOT = "  PLIGRT  0.070     !Root lignin fraction "
OTHER = "  PLIGRT  0.350     !Root lignin fraction "


def notes(function):
    """Run a function and return the messages it writes: (kind, routine, lines)."""
    log = MessageLog(Control())
    with collect(log):
        function()
    return [(m.kind, m.errkey, m.lines) for m in log.messages]


def _species_lines() -> tuple[list[str], int, int]:
    lines = (INPUTS / "MZCER048.SPE").read_text(encoding="latin-1").splitlines()
    head = next(i for i, line in enumerate(lines) if line.startswith("*PLANT"))
    return lines, head, lines.index(ROOT)


def _row(text):
    """The species file with ``text`` in the place of the row of the roots."""
    lines, _, at = _species_lines()
    return [*lines[:at], *text, *lines[at + 1 :]]


def _before_the_section():
    lines, head, _ = _species_lines()
    return [*lines[: head - 1], OTHER, *lines[head - 1 :]]


def _second_section():
    lines, _, _ = _species_lines()
    return [*lines, "*PLANT COMPOSITION VALUES", OTHER, ""]


def _lower_case_header():
    lines, head, at = _species_lines()
    return [
        *lines[:head],
        "*plant composition values",
        *lines[head + 1 : at],
        OTHER,
        *lines[at + 1 :],
    ]


@pytest.mark.parametrize(
    ("lines", "root"),
    [
        # The last positive value of a part is the one that counts.
        pytest.param(lambda: _row([OTHER, "  PLIGRT  0.000"]), 0.35, id="then-zero"),
        pytest.param(lambda: _row([OTHER, "  PLIGRT  -0.10"]), 0.35, id="then-negative"),
        # A row of another section is not read, and FIND stops at the first section *PLANT.
        pytest.param(_before_the_section, 0.07, id="section-before"),
        pytest.param(_second_section, 0.07, id="second-section"),
        # FIND compares the first six characters of a line in capitals.
        pytest.param(_lower_case_header, 0.35, id="header-in-lower-case"),
        # The name is columns 3 to 8, as it is written.
        pytest.param(lambda: _row([" PLIGRT   0.350"]), None, id="name-one-column-left"),
        pytest.param(lambda: _row(["  pligrt  0.350"]), None, id="name-in-lower-case"),
        # A value that cannot be read is skipped, and a blank one is zero.
        pytest.param(lambda: _row(["  PLIGRT  0.3x0"]), None, id="unreadable-value"),
        pytest.param(lambda: _row(["  PLIGRT"]), None, id="blank-value"),
        # The value is columns 9 to 16 and no further: 0.350.
        pytest.param(lambda: _row(["  PLIGRT 0.350"]), 0.35, id="value-one-column-left"),
        pytest.param(lambda: _row(["  PLIGRT   0.3501"]), 0.35, id="value-to-column-17"),
    ],
)
def test_the_lignin_rows_are_read_in_their_section_and_columns(tmp_path, lines, root):
    path = tmp_path / "MZCER048.SPE"
    path.write_text("\n".join(lines()) + "\n", encoding="latin-1")
    coefficients = Species.from_spe(path).coefficients
    assert coefficients.get("PLIGRT") == (None if root is None else [root])
    memory = SenLig()
    lignin = {}
    written = notes(lambda: lignin.update(senlig_ceres(memory, "MZ", coefficients, *PARTS)))
    assert lignin["PLIGRT"] == single(root if root is not None else 0.07)
    assert written == ([("INFO", "SENLIG", NOTE)] if root is None else [])
    # The rows of the other parts are those of the stock file.
    assert {part: lignin[part] for part in PARTS if part != "PLIGRT"} == {
        part: single(value) for part, value in DEFAULTS.items() if part != "PLIGRT"
    }
