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


class TestReviewScript(unittest.TestCase):
    def review(self, source):
        request = {"action": "review_script", "text": source}
        return json.loads(edit_json(json.dumps(request)))["value"]["issues"]

    def test_sdk_fields_and_paths_are_inferred_from_the_real_types(self):
        issues = self.review(
            "from cropsimpy.management import Experiment as Trial\n"
            "experiment = Trial.from_filex('unopened.WHX')\n"
            "t = experiment.treatment(1)\n"
            "sm = experiment.simulation_control(t.sm)\n"
            "mp = experiment.planting(t.mp)\n"
            "print(t.tnum, sm.sdate, mp.pdays)\n"
        )
        self.assertEqual(len(issues), 3)
        for issue, bad, fix in zip(issues, ["tnum", "sdate", "pdays"],
                                   ["t.n", "sm.general.sdate", "mp.pdate"]):
            self.assertIn("Line 6", issue)
            self.assertIn(bad, issue)
            self.assertIn(fix, issue)

    def test_genotype_fields_use_the_installed_public_records(self):
        code = (
            "from cropsimpy.crops.genotype import Cultivar as Variety\n"
            "from cropsimpy.crops import genotype as g\n"
            "c = Variety.from_cul('unopened.CUL', cultivar_id='ABC')\n"
            "eco = g.Ecotype.from_eco('unopened.ECO', c.eco)\n"
            "sp = g.Species.from_spe(path='unopened.SPE')\n"
            "print(c.id, c.name, c.coefficients, eco.id, eco.coefficients, sp.name, sp.selectors)\n"
        )
        self.assertEqual(self.review(code), [])
        issues = self.review(code + "print(c.eco_path, c.cultivar_id, eco.ecotype_id, sp.species_id)\n")
        self.assertEqual(len(issues), 4)
        for issue, field, alternative in zip(issues, ["eco_path", "cultivar_id", "ecotype_id", "species_id"],
                                             ["c.eco", "c.id", "eco.id", "sp.name"]):
            self.assertIn("Line 7", issue)
            self.assertIn(field, issue)
            self.assertIn(alternative, issue)

    def test_reader_signatures_check_positional_and_named_arguments(self):
        issues = self.review(
            "import cropsimpy.crops.genotype as g\n"
            "from cropsimpy.soil import Soil\n"
            "from cropsimpy.management import Experiment\n"
            "g.Species.from_spe(path, species_id)\n"
            "g.Cultivar.from_cul(path)\n"
            "g.Ecotype.from_eco(path, eco_id=identifier)\n"
            "Soil.from_sol(path, soil_id, soil_id=other)\n"
            "Experiment.from_json(source=path, extra=True)\n"
        )
        self.assertEqual(len(issues), 5)
        expected = ["Species.from_spe(path)", "Cultivar.from_cul(path, cultivar_id)",
                    "Ecotype.from_eco(path, ecotype_id)", "Soil.from_sol(path, soil_id)",
                    "Experiment.from_json(source)"]
        for line, (issue, signature) in enumerate(zip(issues, expected), 4):
            self.assertIn(f"Line {line}", issue)
            self.assertIn(signature, issue)

    def test_sdk_constructor_signatures_follow_the_installed_dataclasses(self):
        issues = self.review(
            "from cropsimpy.management import Fertilizer\n"
            "import cropsimpy.weather as met\n"
            "Fertilizer()\n"
            "met.WeatherDay()\n"
            "Fertilizer(1, level=2)\n"
        )
        self.assertEqual(len(issues), 3)
        self.assertIn("Line 3: Fertilizer(level", issues[0])
        self.assertIn("'level'", issues[0])
        self.assertIn("Line 4: WeatherDay(date", issues[1])
        self.assertIn("Line 5: Fertilizer(", issues[2])
        self.assertEqual(self.review(
            "from cropsimpy.management import Fertilizer as F, FertilizerApplication\n"
            "F(1)\nF(level=n, applications=[FertilizerApplication()])\n"
            "F(*args)\nF(**options)\n"
        ), [])
        self.assertEqual(self.review(
            "from cropsimpy.management import Fertilizer\n"
            "Fertilizer = custom_factory\nFertilizer()\n"
            "from other import WeatherDay\nWeatherDay()\n"
        ), [])

    def test_reader_review_leaves_dynamic_calls_and_user_symbols_alone(self):
        self.assertEqual(self.review(
            "from cropsimpy.crops.genotype import Species, Cultivar, Ecotype\n"
            "from cropsimpy.weather import Weather\n"
            "from cropsimpy.management import Experiment\n"
            "Species.from_spe(*args)\n"
            "Cultivar.from_cul(**options)\n"
            "Weather.from_wth(file1, file2, file3)\n"
            "Experiment.from_filex(path=unknown())\n"
        ), [])
        self.assertEqual(self.review(
            "from cropsimpy.crops.genotype import Species, Cultivar, Ecotype\n"
            "Ecotype = local_class()\n"
            "Ecotype.from_eco()\n"
            "Species.from_spe = custom_reader\n"
            "Species.from_spe(path, code)\n"
            "def other(Cultivar): return Cultivar.from_cul()\n"
            "external.Reader.from_dict(path, key)\n"
        ), [])

    def test_only_broad_silent_handlers_are_reported(self):
        code = (
            "for item in items:\n"
            "    try: check(item)\n"
            "    except ValueError: continue\n"
            "    except Exception as err: report(err)\n"
            "    try: process(item)\n"
            "    except Exception: continue\n"
            "    try: save(item)\n"
            "    except: pass\n"
        )
        issues = self.review(code)
        self.assertEqual(len(issues), 2)
        self.assertIn("Line 6", issues[0])
        self.assertIn("Line 8", issues[1])

    def test_silent_zero_in_place_of_a_simulation_result_is_reported(self):
        issues = self.review(
            "from cropsimpy.core.simulation import simulate as run\n"
            "try:\n"
            "    result = run(**inputs)\n"
            "    hwam = result.summary.get('HWAM', 0.0)\n"
            "except Exception as err:\n"
            "    hwam = 0.0\n"
        )
        self.assertEqual(len(issues), 1)
        self.assertIn("Line 5", issues[0])
        self.assertIn("failed simulation", issues[0])
        self.assertIn("zero", issues[0])

    def test_session_run_results_and_return_values_are_tracked(self):
        code = (
            "import cropsimpy.core.session as driver\n"
            "session = driver.Session('Q')\n"
            "try:\n"
            "    results = session.run(trial, 1, **inputs)\n"
            "    mass = float(results[0].summary['HWAM'])\n"
            "except ValueError: mass = 0\n"
            "def calculate():\n"
            "    try: return driver.Session().run(**inputs)[0].summary['HWAM']\n"
            "    except: return 0.0\n"
        )
        issues = self.review(code)
        self.assertEqual(len(issues), 2)
        self.assertIn("Line 6", issues[0])
        self.assertIn("Line 9", issues[1])

    def test_explicit_failures_and_unrelated_defaults_are_allowed(self):
        prefix = (
            "from cropsimpy.core.simulation import simulate\n"
            "try:\n"
            "    result = simulate(**inputs)\n"
            "    mass = result.summary['HWAM']\n"
            "except Exception as err:\n"
        )
        for action in ("mass = None", "mass = float('nan')", "print(err); mass = 0",
                       "mass = 0; raise", "mass = 0; errors.append(err)", "count = 0"):
            with self.subTest(action=action):
                self.assertEqual(self.review(prefix + "    " + action), [])
        self.assertEqual(self.review(
            "from cropsimpy.core.simulation import simulate\n"
            "try: number = parse('simulate(**inputs)')\n"
            "except Exception: number = 0\n"
            "try: value = other.run(**inputs)\n"
            "except Exception: value = 0\n"
            "try: result = simulate(**inputs); value = parse(raw)\n"
            "except Exception: value = 0\n"
            "try: callback = lambda: simulate(**inputs)\n"
            "except Exception: callback = 0\n"
        ), [])
        self.assertEqual(self.review(
            "from cropsimpy.core.simulation import simulate\n"
            "def local(simulate):\n"
            "    try: return simulate()\n"
            "    except Exception: return 0\n"
        ), [])

    def test_no_execution_or_dynamic_import_and_only_known_objects(self):
        with tempfile.TemporaryDirectory() as folder:
            sentinel = Path(folder) / "not-created"
            issues = self.review(
                f"open({str(sentinel)!r}, 'w').close()\n"
                "from private_unknown_module import Trial\n"
                "t = Trial().treatment(1)\n"
                "print(t.tnum)\n"
                "def f(t): return t.missing\n"
            )
            self.assertEqual(issues, [])
            self.assertFalse(sentinel.exists())

    def test_public_members_dynamic_attributes_and_rebindings(self):
        code = (
            "%pip install example\n"
            "!pip install some_other_example\n"
            "import cropsimpy.management as mg\n"
            "e = mg.Experiment.from_json('experiment.json')\n"
            "t = e.treatments[0]\n"
            "t.new_label = 'first'\n"
            "setattr(t, 'memo', 'ok')\n"
            "print(t.n, t.new_label, t.memo, t.to_dict())\n"
            "print(e.simulation_control(t.sm).general.sdate)\n"
            "p = e.planting(t.mp)\n"
            "p = custom_record()\n"
            "print(p.pdays)\n"
        )
        self.assertEqual(self.review(code), [])
        issues = self.review(code + "print(e.treatments[0].bad_field)\n")
        self.assertEqual(len(issues), 1)
        self.assertIn("Treatment", issues[0])

    def test_large_sources_and_reports_are_bounded(self):
        self.assertEqual(self.review("#" * 50000), [])
        self.assertEqual(len(self.review("try: check()\nexcept Exception: pass\n" * 20)), 5)
        self.assertIn("Line 1", self.review("if )")[0])

    def test_bundled_scripts_pass_review(self):
        for path in (ROOT / "website/ide/examples").glob("*.py"):
            with self.subTest(script=path.name):
                self.assertEqual(self.review(path.read_text(encoding="utf-8")), [])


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
