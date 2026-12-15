"""WARNING.OUT, INFO.OUT and OUTPUT.LST of the 189 soybean runs, DSSAT-CSM 4.8.6.4."""

from pathlib import Path

import pytest
from conftest import DATA

from cropsimpy.io.out import read_messages

EXPERIMENTS = sorted(path.stem for path in (DATA / "soybean").glob("*/*.SBX"))


def _line(line):
    """Keep file names and indentation, omitting machine-specific directories and padding."""
    line = line.rstrip()
    if line.endswith((".WTH", ".WDA", ".ECO")):
        path = line.lstrip()
        return line[: len(line) - len(path)] + Path(path).name
    return line


def _message(message):
    return message.run, message.errkey, message.yrdoy, [_line(line) for line in message.lines]


@pytest.mark.parametrize("experiment", EXPERIMENTS)
@pytest.mark.parametrize("kind", ["WARNING", "INFO"])
def test_messages_in_file_order(experiment, kind, soybean_reference, soybean_supplemental):
    # Each mode-A file spans the whole experiment. Repeated events on the
    # same day (e.g. several tillage operations) must keep their multiplicity.
    path = soybean_reference / experiment / f"{kind}.OUT"
    expected = read_messages(path) if path.exists() else []
    actual = [
        _message(message)
        for (name, _), result in soybean_supplemental.items()
        if name == experiment
        for message in result.messages
        if message.kind == kind
    ]
    assert actual == [_message(message) for message in expected]


@pytest.mark.parametrize("experiment", EXPERIMENTS)
def test_files_written_by_experiment(experiment, soybean_reference, soybean_supplemental):
    # DSSAT lists files opened by any run. The Python results give a list per
    # run in the same OUTPUT.CDE order, with the same names and descriptions.
    path = soybean_reference / experiment / "OUTPUT.LST"
    expected = [line.rstrip() for line in path.read_text(encoding="latin-1").splitlines()]
    listed = set()
    for (name, run), result in soybean_supplemental.items():
        if name != experiment:
            continue
        actual = [line.rstrip() for line in result.output_list.splitlines()]
        assert actual[:3] == expected[:3]
        entries = set(actual[3:])
        assert actual[3:] == [line for line in expected[3:] if line in entries], run
        listed.update(entries)
    assert listed == set(expected[3:])
