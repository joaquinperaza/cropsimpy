"""Focused tests for the two IDEs. Run with PYTHONPATH=src python website/test_inputs.py."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from runtime.webrun_inputs import edit, edit_json, reply

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "tests/data/inputs"
SOILS = (EXAMPLES / "SOIL.SOL").read_text(encoding="utf-8")
WHEAT = (EXAMPLES / "KSAS8101.WHX").read_text(encoding="utf-8")
WEATHER = (EXAMPLES / "KSAS8101.WTH").read_text(encoding="utf-8")


class TestInputs(unittest.TestCase):
    def round_trip(self, parsed, original=None):
        for fmt in ("json", "dssat"):
            saved = edit({**parsed, "action": "format", "format": fmt, "text": original})
            request = {"action": "parse", "text": saved["text"]}
            if fmt == "dssat":
                request["kind"] = parsed["kind"]
            else:
                request["path"] = "example.json"
            self.assertEqual(edit(request), {**parsed, "format": fmt})

    def test_starters_and_project_examples(self):
        for kind in ("soil", "weather"):
            with self.subTest(kind=kind):
                starter = edit({"action": "new", "kind": kind})
                text = starter.pop("text")
                self.round_trip(starter, text)
        crops = set()
        for line in (ROOT / "desktop/examples.txt").read_text().splitlines():
            path = ROOT / line.split()[0]
            if not path.suffix.endswith("X"):
                continue
            crop = path.suffix[1:3]
            crops.add(crop)
            with self.subTest(crop=crop):
                text = path.read_text(encoding="utf-8")
                starter = edit({"action": "new", "kind": "experiment", "crop": crop, "text": text})
                self.assertEqual(starter.pop("text"), text)
                self.assertEqual(starter["data"]["cultivars"][0]["cr"], crop)
                starter["data"]["plantings"][0]["ppop"] = 12.5
                self.round_trip(starter, text)
        self.assertEqual(crops, {"WH", "BA", "MZ", "CN", "SB"})

    def test_preserve_other_soils_and_comments(self):
        source = SOILS.replace("\n", "\r\n")
        soils = edit({"action": "parse", "path": "data/soil.sol", "text": source})
        profiles = soils["data"]["profiles"]
        self.assertEqual(len(profiles), 3)
        self.assertEqual(edit({**soils, "action": "format", "text": source})["text"], source)
        profiles[0]["layers"][0]["sloc"] = 2.125
        saved = edit({**soils, "action": "format", "text": source})["text"]
        self.assertEqual(saved.split("*IBWH980019")[1], source.split("*IBWH980019")[1])
        self.assertEqual(saved.split("*IBWH980018")[0], source.split("*IBWH980018")[0])
        self.round_trip(soils, source)
        profiles.pop()
        self.assertIn("error", reply({**soils, "action": "format", "text": source}))

    def test_uruguayan_soils(self):
        text = (ROOT / "website/data/UY.SOL").read_text(encoding="utf-8")
        parsed = edit({"action": "parse", "path": "UY.SOL", "text": text})
        self.assertEqual(len(parsed["data"]["profiles"]), 69)
        parsed["data"]["profiles"][40]["layers"][0]["sloc"] = 1.5
        self.round_trip(parsed, text)

    def test_weather_and_filex_comments(self):
        weather = edit({"action": "parse", "path": "station.wth", "text": WEATHER})
        weather["data"]["days"][0]["rain"] = 10
        self.round_trip(weather, WEATHER)
        source = WHEAT.replace("*PLANTING DETAILS", "*PLANTING DETAILS\n! Do not lose this")
        trial = edit({"action": "parse", "path": "trial.WHX", "text": source})
        trial["data"]["plantings"][0]["pdate"] = "1981-10-22"
        saved = edit({**trial, "action": "format", "text": source})["text"]
        self.assertIn("! Do not lose this", saved)
        self.assertEqual(saved.split("*PLANTING")[0], source.split("*PLANTING")[0])
        self.round_trip(trial, source)

    def test_invalid_or_unrepresentable_input_is_rejected(self):
        for path, text in [
            ("x.WHX", "*EXP.DETAILS: example\n"),
            ("x.WTH", "just a note"),
            ("x.SOL", "*EMPTY"),
            ("x.json", "{}"),
            ("x.json", '{"days": []}'),
            ("x.json", '{"layers": [], "id":"x", "id":"y"}'),
            ("x.SOL", SOILS.replace("SLCL", "UNKNOWN")),
            ("x.WTH", WEATHER.replace("RAIN", "OTHER")),
            ("x.WTH", WEATHER.replace(WEATHER.splitlines()[5][:5], "81000")),
            ("x.WTH", WEATHER.replace(WEATHER.splitlines()[5][5:11], "   xyz")),
            ("x.WHX", WHEAT.replace("PLNAME", "OTHER")),
            ("x.WHX", WHEAT.replace("*GENERAL", "*UNKNOWN")),
            ("x.WHX", WHEAT.replace("81289", "oops!")),
            ("x.json", '{"id":"A", "layers":[{"slb":"bad"}]}'),
            ("x.json", '{"id":"A", "layers":[{"slb":2, "unknown":3}]}'),
        ]:
            with self.subTest(path=path, source=text[:25]):
                result = reply({"action": "parse", "path": path, "text": text})
                self.assertIn("error", result)
        soil = edit({"action": "new", "kind": "soil"})
        soil["data"]["id"] = "too_long_for_a_DSSAT_ID"
        error = reply({**soil, "action": "format"})["error"]
        self.assertIn("input.id", error)
        self.assertIn("JSON", error)
        trial = edit({"action": "parse", "kind": "experiment", "text": WHEAT})
        trial["data"]["treatments"][0]["cu"] = 123
        self.assertIn("error", reply({**trial, "action": "format"}))

    def test_native_and_browser_protocols_read_data_only(self):
        requests = [
            {"action": "parse", "kind": "soil", "text": "not a soil"},
            {"action": "new", "kind": "weather"},
            {"action": "parse", "path": "experiment.WHX", "text": WHEAT},
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "must-not-be-created.SOL"
            requests.append({"action": "new", "path": str(path), "kind": "soil"})
            messages = [{"type": "input", "id": i, "request": r} for i, r in enumerate(requests)]
            events = subprocess.run(
                [sys.executable, "-B", ROOT / "desktop/runner.py"],
                input="".join(json.dumps(m) + "\n" for m in messages),
                env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
                cwd=folder,
                capture_output=True,
                text=True,
                check=True,
                timeout=15,
            )
            self.assertFalse(list(Path(folder).iterdir()))
        status, *actual = map(json.loads, events.stdout.splitlines())
        self.assertEqual(status["text"], "Ready")
        expected = [
            {"type": "reply", "id": i, **json.loads(edit_json(json.dumps(request)))}
            for i, request in enumerate(requests)
        ]
        self.assertEqual(actual, expected)
        self.assertIn("error", actual[0])
        self.assertIn("value", actual[-1])


if __name__ == "__main__":
    unittest.main()
