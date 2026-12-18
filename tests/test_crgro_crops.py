"""Every CROPGRO crop of DSSAT-CSM 4.8.6.4 against its unmodified example experiments.

Each crop runs all the treatments of its experiments in one session per experiment, in the
order of the file (mode A), and every value of every report must agree with DSSAT at the
precision DSSAT printed: the numeric reports of ``validate_soybean`` (including ``FreshWt.OUT``
for crops sold fresh and ``SoilDyn.OUT`` for sunflower) and, line by line, ``OVERVIEW.OUT``, ``RunList.OUT``, ``OUTPUT.LST``,
the warnings and notes, the management events and the four detailed balances.

The brachiaria and peanut experiments with pests or diseases (``DISES = Y``) require
coefficient files distributed separately. We check which file the pest module requests.
"""

import re
import zipfile
from collections import Counter
from contextlib import ExitStack
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from conftest import DATA, INPUTS, event_differences
from reference.supplemental_reports import message_fields
from reference.validate_soybean import Inputs, difference, open_reports, validate

from cropsimpy.core.outputs import OUTPUT_FILES
from cropsimpy.core.session import Session
from cropsimpy.io.out import read_balance_report, read_messages, read_mgmtevent
from cropsimpy.management import Experiment
from cropsimpy.soil.century import init as century_init

CASES = DATA / "crgro"
DRIVERS = INPUTS / "crgro"
BALANCES = ("SoilNiBal.OUT", "SoilNoBal.OUT", "SoilWatBal.OUT", "SoilCBal.OUT")
SUPPLEMENTAL = {"RunList.OUT", "OVERVIEW.OUT", "OUTPUT.LST", "MgmtEvent.OUT", "WARNING.OUT"}
SUPPLEMENTAL |= {"INFO.OUT", *BALANCES}
STAMP = re.compile(r"\b[A-Z]{3} \d\d, \d{4} \d\d:\d\d:\d\d$")

# Crop: experiments, treatments, numeric fields compared and lines of OVERVIEW.OUT
CROPS = {
    "AM": (2, 12, 381_078, 1_784),
    "BC": (6, 18, 1_669_608, 2_860),
    "BG": (2, 8, 501_688, 1_281),
    "BN": (6, 65, 2_337_790, 10_361),
    "CB": (4, 33, 246_442, 3_380),
    "CH": (6, 60, 1_866_174, 9_594),
    "CI": (3, 9, 628_419, 1_399),
    "CO": (3, 5, 342_559, 819),
    "CP": (4, 15, 400_348, 1_970),
    "FB": (2, 6, 393_460, 938),
    "FX": (2, 2, 96_286, 313),
    "GB": (1, 5, 154_783, 784),
    "GY": (5, 39, 2_062_980, 6_109),
    "HM": (4, 15, 1_616_671, 2_354),
    "LT": (10, 92, 12_198_955, 13_980),
    "PN": (13, 59, 3_334_248, 9_239),
    "PP": (2, 3, 274_232, 472),
    "PR": (1, 5, 285_025, 724),
    "QU": (2, 16, 594_456, 2_322),
    "SF": (5, 28, 988_761, 4_149),
    "SR": (4, 7, 206_185, 720),
    "SU": (9, 117, 7_522_155, 18_353),
    "TM": (10, 10, 203_076, 1_172),
    "VB": (3, 12, 911_330, 1_739),
}
# These experiments require BRGRO048.PST or PNGRO048.PST beside the FileX or FileT.
EXTERNAL_PEST_FILES = {
    "BR": ("CBAN8401", "CCCA8001", "CCCA8091", "CCQU7901", "CCYU8101", "CNCH8201", "SAUR9001"),
    "PN": (
        "GHNY9701", "GHNY9801", "GHWA0205", "GHWA0305", "UFGA7602", "UFGA8601", "UFGA8602",
        "UFGA8701",
    ),
}  # fmt: skip


class Recording(Inputs):
    """Run as `Inputs` does, and compare the text reports of each experiment when it ends."""

    def __init__(self, crop, reference):
        super().__init__(DRIVERS, INPUTS, crop)
        self.reference = reference
        self.name = None
        self.results = []
        self.differences = []
        self.counts = Counter()

    def start_experiment(self, filex):
        self.finish()
        super().start_experiment(filex)
        self.session = Session("A", outputs=self.session.outputs | SUPPLEMENTAL)
        self.name = filex.stem

    def run(self, experiment, number):
        result = super().run(experiment, number)
        self.results.append(result)
        return result

    def finish(self):
        if self.name is not None:
            compare_texts(self.reference / self.name, self.results, self.differences, self.counts)
        self.name, self.results = None, []


def compare_texts(reference, results, found, counts):
    """Compare the reports that are text with DSSAT's, exactly but for the time of the run."""
    name = reference.name

    def differ(what, *details):
        found.append((name, what, *details))

    lines = (reference / "RunList.OUT").read_text("latin-1").splitlines()
    if [list(map(str, r.run_list.values())) for r in results] != [x.split() for x in lines[1:]]:
        differ("RunList.OUT")
    # OPNAMES lists the files of the whole session: the list of the last run is DSSAT's.
    lines = [x.rstrip() for x in (reference / "OUTPUT.LST").read_text("latin-1").splitlines()]
    if [x.rstrip() for x in results[-1].output_list.splitlines()] != lines:
        differ("OUTPUT.LST")
    path = reference / "OVERVIEW.OUT"
    if path.is_file():
        expected = path.read_text("latin-1").splitlines()
        actual = "".join(r.overview for r in results).splitlines()
        counts["overview"] += len(expected)
        if len(expected) != len(actual):
            differ("OVERVIEW.OUT", f"{len(expected)} lines in DSSAT, {len(actual)} in cropsimpy")
        for number, (ref, line) in enumerate(zip(expected, actual), 1):
            if ref.rstrip() != line.rstrip() and STAMP.sub("", ref) != STAMP.sub("", line):
                differ("OVERVIEW.OUT", number, ref, line)
    for kind in ("WARNING", "INFO"):
        path = reference / f"{kind}.OUT"
        expected = [message_fields(m) for m in read_messages(path)] if path.exists() else []
        actual = [message_fields(m) for r in results for m in r.messages if m.kind == kind]
        counts[kind] += len(expected)
        if actual != expected:
            first = next((pair for pair in zip(expected, actual) if pair[0] != pair[1]), None)
            differ(f"{kind}.OUT", len(expected), len(actual), first)
    by_run = {r.run: r for r in results}
    path = reference / "MgmtEvent.OUT"
    if path.is_file():
        # DSSAT writes the events of the runs whose controls ask for them (OPOUT).
        for events in read_mgmtevent(path):
            counts["events"] += len(events)
            result = by_run[int(events[0]["RUN"])]
            issues = event_differences(events, result.management_events)
            if issues:
                differ("MgmtEvent.OUT", result.run, issues[:3])
    for balance in BALANCES:
        path = reference / balance
        if not path.is_file():
            continue
        for expected in read_balance_report(path):
            counts[balance] += 1
            report = getattr(by_run[expected.run], OUTPUT_FILES[balance].attribute)
            actual = report["season"].splitlines()
            if len(actual) != len(expected.season):
                differ(balance, expected.run, "number of lines")
                continue
            for ref, line in zip(expected.season, actual):
                left, right = ref.split(), line.split()
                if len(left) != len(right) or any(
                    a != b and difference(a, b)[0] != "match" for a, b in zip(left, right)
                ):
                    differ(balance, expected.run, ref, line)
                    break


@pytest.fixture(scope="module", params=sorted(CROPS))
def comparison(request, tmp_path_factory):
    """Run a crop once: the numeric comparison of `validate` and that of the text reports."""
    crop = request.param
    folder = CASES / crop
    external = EXTERNAL_PEST_FILES.get(crop, ())
    names = sorted(p.stem for p in folder.glob(f"*/*.{crop}X") if p.stem not in external)
    out = tmp_path_factory.mktemp(f"crgro-{crop}")
    with ZipFile(folder / "supplemental.zip") as archive:
        archive.extractall(out / "supplemental")
    recording = Recording(crop, out / "supplemental")
    args = SimpleNamespace(reference=folder, only=names, quiet=True, crop=crop)
    with ZipFile(folder / "reports.zip") as archive, ExitStack() as stack:
        runs, totals = validate(
            args,
            open_reports(stack, out),
            reports=zipfile.Path(archive),
            inputs=recording,
        )
    recording.finish()
    return crop, names, runs, totals, recording


def test_every_numeric_report_agrees_with_dssat(comparison):
    crop, names, runs, totals, _ = comparison
    experiments, treatments, fields, _ = CROPS[crop]
    assert len(names) == experiments
    assert len(runs) == treatments
    for run in runs:
        assert run["status"] == "completed", (run["experiment"], run["treatment"], run["error"])
    for report, counts in totals.items():
        for kind in ("mismatches", "large", "missing_rows", "extra_rows", "unavailable"):
            assert not counts[kind], (crop, report, kind, counts[kind])
    assert sum(counts["compared"] for counts in totals.values()) == fields


def test_every_text_report_agrees_with_dssat(comparison):
    crop, _, _, _, recording = comparison
    assert not recording.differences, recording.differences[:5]
    assert recording.counts["overview"] == CROPS[crop][3]


def _first_treatment(crop, name, outputs):
    """Use the public session without supplying any measurements to the model."""
    filex = CASES / crop / name / f"{name}.{crop}X"
    experiment = Experiment.from_filex(filex)
    inputs = Inputs(DRIVERS, INPUTS, crop)
    inputs.session = Session("A", outputs=outputs)
    inputs.options = {}
    return inputs.run(experiment, experiment.treatments[0].n)


@pytest.mark.parametrize(
    "crop,name,measured",
    [
        # The tomato FileA has XDAT = 0.88, not a date. Only treatment 4 is active.
        ("TM", "UFGA9602", {"CWAMM": 7260, "R8APM": 84}),
        # The peanut FileA rows contain extra fields after the last header.
        ("PN", "UFMA8301", {"HWAMM": 4646, "CWAMM": 12595, "ADAPM": 33}),
    ],
)
def test_discovers_filea_beside_filex(crop, name, measured):
    """DSSAT's measured values in Evaluate.OUT, including its yearless dates."""
    result = _first_treatment(crop, name, {"Evaluate.OUT"})
    assert {code: result.evaluate[code] for code in measured} == measured


def test_somini_keeps_the_field_history_file_name_in_a_deep_install(tmp_path, monkeypatch):
    # Only the path printed by SOMINI changes. CENTURY still reads the packaged SOMFR table.
    deep = tmp_path / ("x" * 80) / "cropsimpy"
    monkeypatch.setattr(century_init, "resources", SimpleNamespace(files=lambda name: deep))
    result = _first_treatment("PR", "UFBR9601", {"INFO.OUT"})
    files = [
        line
        for message in result.messages
        if message.errkey == "SOMINI"
        for line in message.lines
        if line.startswith("File: ")
    ]
    assert files == ["File: SOMFR048.SDA"]


@pytest.mark.parametrize(
    "crop,name", [(crop, name) for crop, names in EXTERNAL_PEST_FILES.items() for name in names]
)
def test_pest_module_identifies_the_missing_coefficient_file(crop, name):
    filex = CASES / crop / name / f"{name}.{crop}X"
    experiment = Experiment.from_filex(filex)
    inputs = Inputs(DRIVERS, INPUTS, crop)
    inputs.start_experiment(filex)
    with pytest.raises(NotImplementedError, match=rf"pest coefficient file {crop}GRO048\.PST"):
        inputs.run(experiment, experiment.treatments[0].n)
