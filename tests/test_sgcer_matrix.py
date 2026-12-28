"""Every option run of CERES-Sorghum, against DSSAT-CSM 4.8.6.4.

Each cell of the matrix is a run of DSSAT-CSM of a variant of the sorghum experiments
distributed with DSSAT: a switch, a method, a management rule, an output control or a run
mode changed (``tests/reference/sgcer_variants.py`` writes their inputs). A fixture holds the
inputs of a cell and every output file that DSSAT-CSM wrote; the session that its command
runs is simulated and every file is compared, each value at the precision DSSAT printed and
each text line as it is (``tests/reference/sgcer_matrix.py``). Where DSSAT-CSM stops, with a
message or with a floating-point exception, cropsimpy must stop too.

``manifest.json`` records, for each cell, the runs, files and fields compared, how both
programs stopped, and the differences that are known: the few values that fall on the other
side of a rounding boundary of the decimals printed (`TIES`) and what cropsimpy does not
reproduce yet (`OPEN`). See the section CERES-Sorghum of ``tests/data/README.md``.
"""

import json
from pathlib import Path
from zipfile import ZipFile

import pytest
from reference.sgcer_matrix import check, unpack

DATA = Path(__file__).parent / "data"
FIXTURES = DATA / "sgcer_matrix"
MANIFEST = json.loads((FIXTURES / "manifest.json").read_text())

# Cells with values on the other side of a rounding boundary of the decimals that DSSAT
# printed: sums and means kept in REAL in the soil and evapotranspiration modules, which
# differ from DSSAT's in their last bit.
TIES = {
    "evapo_d", "evapo_m", "evapo_p", "evapo_s",
    "environment_evapo_d", "environment_evapo_m", "environment_evapo_p",
    "environment_evapo_s", "environment_evapo_t",
    "seasonal_simmeteo", "forecast",
}  # fmt: skip
# What cropsimpy does not reproduce yet, each recorded with the files that differ.
OPEN = {
    # A season that WTHMOD ends with an error code: missing values in Summary.OUT, the
    # notice of OVERVIEW.OUT, the ENDRUN warning.
    "environment_abort",
    # EnvSum.OUT without Summary.OUT (SUMRY = N): OPSUM leaves the texts of the summary blank.
    "sumry_n",
    # IPFERT stops a run with a missing depth or amount of N (-99).
    "fert_depth_missing", "fert_amount_missing",
    # A blank forecast date is a date of zero for IPSIM, which stops the forecast.
    "forecast_blank_date",
    # The first run of a second replication with the CERES organic matter: the surface N
    # that SoilNBalSum.OUT calls initial.
    "sequence_godwin_replicated",
}  # fmt: skip


@pytest.fixture(scope="session")
def more_inputs(tmp_path_factory):
    """The weather of Patancheru from 1975 to 1997, beside the climate of the station."""
    folder = tmp_path_factory.mktemp("sgcer_matrix_weather")
    with ZipFile(DATA / "ceres_coupled" / "seasons.zip") as archive:
        archive.extractall(folder)
    return folder, FIXTURES


@pytest.mark.parametrize("cell", sorted(MANIFEST))
def test_cell_matches_dssat(cell, tmp_path, more_inputs):
    unpack(FIXTURES / f"{cell}.tar.xz", tmp_path)
    record, report, _ = check(tmp_path, extra=more_inputs)
    expected = MANIFEST[cell]
    found = {name: lines[:5] for name, (_, lines) in report.items() if lines}
    assert record == expected, found
    stop = record.get("stop")
    if cell not in OPEN and stop is not None:
        # Both stop, and cropsimpy not before the last day that DSSAT-CSM wrote.
        assert stop["dssat"] and stop["error"]
        if stop["day"] and stop["last_day"]:
            assert stop["day"] >= stop["last_day"]


def test_the_known_differences_are_the_documented_ones():
    differing = {cell for cell, record in MANIFEST.items() if record["known"]}
    one_sided = {
        cell
        for cell, record in MANIFEST.items()
        if "stop" in record and not (record["stop"]["dssat"] and record["stop"]["error"])
    }
    assert differing | one_sided == TIES | OPEN
    assert one_sided <= OPEN


def test_the_matrix_covers_what_it_says():
    assert len(MANIFEST) >= 250
    assert sum(record["fields"] for record in MANIFEST.values()) > 18_000_000
    stops = [cell for cell, record in MANIFEST.items() if "stop" in record]
    assert len(stops) >= 25
