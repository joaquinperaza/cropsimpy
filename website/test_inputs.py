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


class TestCultivars(unittest.TestCase):
    def parse(self, path, text):
        value = edit({"action": "parse", "path": path, "text": text})
        self.assertEqual((value["kind"], value["format"]), ("cultivar", "dssat"))
        return value

    def test_bundled_genotypes_preserve_text_and_copies_load_with_the_sdk(self):
        from cropsimpy.crops.genotype import Cultivar, Ecotype

        for family in ("WHCER", "BACER", "MZCER", "SBGRO", "CNGRO"):
            for extension in ("CUL", "ECO"):
                name = f"{family}048.{extension}"
                with self.subTest(file=name), tempfile.TemporaryDirectory() as folder:
                    text = (EXAMPLES / name).read_bytes().decode("utf-8")
                    parsed = self.parse(name.lower(), text)
                    self.assertEqual(edit({**parsed, "action": "new", "text": text})["text"], text)
                    save = dict(**parsed, action="format", text=text)
                    self.assertEqual(edit(save)["text"], text)
                    data = parsed["data"]
                    self.assertEqual(data["extension"], extension)
                    rows = data["records"]
                    source = next(i for i, row in enumerate(rows)
                                  if row["id"] not in ("999991", "999992", "DFAULT"))
                    new = dict(rows[source], id="ZZ0110", copyOf=source,
                               coefficients=rows[source]["coefficients"].copy())
                    if data["named"]:
                        new["name"] = "Trial line"
                    key = data["codes"][-1]
                    new["coefficients"][key] = 12.5
                    rows.append(new)
                    saved = edit(save)["text"]
                    self.assertEqual(edit({**save, "text": saved})["text"], saved)
                    self.assertEqual([line for line in saved.splitlines(keepends=True)
                                      if not line.startswith("ZZ0110")], text.splitlines(keepends=True))
                    path = Path(folder) / name
                    path.write_bytes(saved.encode("utf-8"))
                    read = Cultivar.from_cul if extension == "CUL" else Ecotype.from_eco
                    actual = read(path, new["id"])
                    self.assertEqual(actual.id, new["id"])
                    self.assertEqual(actual.coefficients, {
                        k: v for k, v in new["coefficients"].items() if v is not None
                    })
                    if extension == "CUL":
                        self.assertEqual((actual.name, actual.eco), ("Trial line", new["eco"]))

    def test_all_catalogs_use_the_sdk_layout_and_preserve_unedited_bytes(self):
        from cropsimpy.crops.genotype import Cultivar, Ecotype

        catalogs = sorted(p for p in EXAMPLES.glob("*048.*")
                          if p.suffix in (".CUL", ".ECO") and p.stem[2:5] in ("GRO", "CER"))
        self.assertGreaterEqual(len(catalogs), 60)
        for path in catalogs:
            with self.subTest(file=path.name), tempfile.TemporaryDirectory() as tmp:
                text = path.read_bytes().decode("latin-1")
                parsed = self.parse(path.name, text)
                rows = parsed["data"]["records"]
                save = dict(**parsed, action="format", path=path.name, text=text)
                self.assertEqual(edit(save)["text"], text)
                read = Cultivar.from_cul if path.suffix == ".CUL" else Ecotype.from_eco
                seen = set()
                for row in rows:
                    # Legacy maize IB0067 occurs twice. The SDK selects the first.
                    if row["id"] in seen:
                        continue
                    seen.add(row["id"])
                    actual = read(path, row["id"])
                    self.assertEqual(actual.id, row["id"])
                    self.assertEqual(actual.coefficients, {
                        k: v for k, v in row["coefficients"].items() if v is not None
                    })
                source = next(i for i, r in enumerate(rows)
                              if r["id"] not in ("999991", "999992", "DFAULT"))
                copy = dict(rows[source], id="ZZ0199", copyOf=source,
                            coefficients=rows[source]["coefficients"].copy())
                key = parsed["data"]["codes"][-1]
                copy["coefficients"][key] = 3.25 if copy["coefficients"][key] == 2.75 else 2.75
                # Cells that the model uses in pairs (PBASE and PSAT of sorghum) go together.
                for pair in parsed["data"]["pairs"]:
                    if key in pair:
                        copy["coefficients"].update(dict.fromkeys(pair, copy["coefficients"][key]))
                rows.append(copy)
                out = Path(tmp) / path.name
                out.write_bytes(edit(save)["text"].encode("latin-1"))
                self.assertEqual(read(out, copy["id"]).coefficients, {
                    k: v for k, v in copy["coefficients"].items() if v is not None
                })

    def test_cropgro_columns_are_positional_and_check_fortran_width_on_edit(self):
        text = (EXAMPLES / "CNGRO048.ECO").read_text()
        swapped = text.replace("PL-EM EM-V1", "EM-V1 PL-EM")
        self.assertNotEqual(text, swapped)
        with self.assertRaisesRegex(ValueError, "column order"):
            self.parse("renamed.ECO", swapped)
        # A real F5.0 on input ignores the first character of its six-column slot.
        line = next(line for line in text.splitlines() if line.startswith("CN0001"))
        custom = line[:36] + "12.345" + line[42:].rstrip() + " ! calibrated"
        text = text.replace(line, custom)
        parsed = self.parse("renamed.ECO", text)
        row = next(r for r in parsed["data"]["records"] if r["id"] == "CN0001")
        self.assertEqual(row["coefficients"]["PL-EM"], 2.345)
        save = dict(**parsed, action="format", path="renamed.ECO", text=text)
        row["coefficients"]["PL-EM"] = 12.345
        with self.assertRaisesRegex(ValueError, "5 characters"):
            edit(save)
        row["coefficients"]["PL-EM"] = 3.25
        saved = edit(save)["text"]
        self.assertEqual(saved, text.replace("12.345", "1 3.25"))
        self.assertEqual(self.parse("renamed.ECO", saved), parsed)

    def test_cell_patch_keeps_comments_line_endings_and_independent_draft_copies(self):
        line = "IB0488 NEWTON             1,6 USWH01 48.45 73.50  ! keep"
        text = "\ufeff! heading\r\n@VAR#  VAR-NAME........  EXP#   ECO#   P1V   P1D\r\n" + line + "\x1aend"
        parsed = self.parse("wheat.CUL", text)
        rows = parsed["data"]["records"]
        rows.append(dict(rows[0], copyOf=0, id="LAB001", coefficients=rows[0]["coefficients"].copy()))
        rows[0]["coefficients"]["P1V"] = 49.25
        rows.append(dict(rows[1], copyOf=1, id="LAB002"))
        saved = edit({**parsed, "action": "format", "text": text})["text"]
        self.assertEqual(saved, text.replace(line, "\r\n".join([
            line.replace("48.45", "49.25"), line.replace("IB0488", "LAB001"),
            line.replace("IB0488", "LAB002"),
        ])))

    def test_missing_cropgro_cells_and_six_character_fields(self):
        text = (EXAMPLES / "SBGRO048.ECO").read_text()
        parsed = self.parse("soy.ECO", text)
        row = parsed["data"]["records"][0]
        self.assertIsNone(row["coefficients"]["MG"])
        self.assertIsNone(row["coefficients"]["XMAGE"])
        row["coefficients"].update(MG=3, XMAGE=33.123, XFPHT=12.345)
        saved = edit({**parsed, "action": "format", "text": text})["text"]
        self.assertEqual(self.parse("soy.ECO", saved), parsed)
        self.assertIn("33.12312.345", saved)

    def test_split_ecotype_tables_and_source_only_duplicate_ids(self):
        text = "@ECO#     P1\nAAA001    10\nBBB001    20\n@ECO#     P2\nBBB001    40\nAAA001    30\n"
        parsed = self.parse("trial.ECO", text)
        rows = parsed["data"]["records"]
        self.assertEqual(rows[0]["coefficients"], {"P1": 10, "P2": 30})
        rows[0]["coefficients"]["P2"] = 31
        rows.append(dict(rows[0], copyOf=0, id="CCC001"))
        saved = edit({**parsed, "action": "format", "text": text})["text"]
        self.assertIn("CCC001    10\n@ECO#", saved)
        self.assertTrue(saved.endswith("AAA001    31\nCCC001    31\n"))
        rows[2]["id"] = "BBB001"
        with self.assertRaisesRegex(ValueError, "Duplicate ID"):
            edit({**parsed, "action": "format", "text": text})

    def test_malformed_text_and_unrepresentable_edits_fail_before_save(self):
        text = (EXAMPLES / "WHCER048.CUL").read_text()
        for invalid in ("no table", "! \ufffd\n" + text, text.replace("48.45", " oops"),
                        text.replace("48.45", "  inf"),
                        text.replace(" P1V ", " P1D "), text.replace("@VAR#", "@ECO#")):
            with self.subTest(source=invalid[:30]), self.assertRaises(ValueError):
                self.parse("trial.CUL", invalid)
        for key, value in (("id", "TOO_LONG"), ("id", "BAD ID"), ("name", "line\n!oops"),
                           ("name", "a" * 17), ("eco", "LONG_ID"), ("P1V", 12345.6789),
                           ("P1V", True), ("P1V", None), ("P1V", float("nan"))):
            parsed = self.parse("trial.cul", text)
            row = parsed["data"]["records"][0]
            (row["coefficients"] if key == "P1V" else row)[key] = value
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                edit({**parsed, "action": "format", "text": text})

    def test_whitespace_separated_tables_keep_a_blank_before_each_value(self):
        from cropsimpy.crops.genotype import Cultivar, Ecotype

        for name, key in (("WHCER048.CUL", "P5"), ("MZCER048.CUL", "P5"), ("WHCER048.ECO", "P1")):
            text = (EXAMPLES / name).read_bytes().decode("utf-8")
            for value, written in ((500.25, None), (0.1234, ".1234"), (500.5, "500.5")):
                parsed = self.parse(name, text)
                row = next(row for row in parsed["data"]["records"]
                           if row["id"] not in ("999991", "999992", "DFAULT"))
                row["coefficients"][key] = value
                request = {**parsed, "action": "format", "text": text}
                with self.subTest(file=name, value=value):
                    if written is None:
                        with self.assertRaisesRegex(ValueError, f"{key} must fit in 5 characters"):
                            edit(request)
                        continue
                    saved = edit(request)["text"]
                    self.assertIn(" " + written, saved)
                    with tempfile.TemporaryDirectory() as folder:
                        path = Path(folder) / name
                        path.write_bytes(saved.encode("utf-8"))
                        read = Cultivar.from_cul if name.endswith("CUL") else Ecotype.from_eco
                        self.assertEqual(read(path, row["id"]).coefficients[key], value)

    def test_tables_read_by_position_round_trip_with_their_blank_optional_cells(self):
        from cropsimpy.crops.genotype import Cultivar, Ecotype

        # DSSAT's files of models that are not ported: the model of each, and the cells that
        # may be blank because the model has a default for them.
        files = {
            "SGCER048.CUL": ("SGCER", ["PBASE", "PSAT"]), "SGCER048.ECO": ("SGCER", []),
            "RICER048.CUL": ("RICER", []), "WHAPS048.CUL": ("WHAPS", []),
            "WHAPS048.ECO": ("WHAPS", ["TSEN", "CDAY"]),
            "MZIXM048.CUL": ("MZIXM", ["AX", "ALL"]), "MZIXM048.ECO": ("MZIXM", []),
            "WHCRP048.CUL": ("CSCRP", []), "WHCRP048.ECO": ("CSCRP", []),
            "BACRP048.CUL": ("CSCRP", []), "BACRP048.ECO": ("CSCRP", []),
            "PTSUB048.CUL": ("PTSUB", []), "PTSUB048.ECO": ("PTSUB", []),
        }
        for name, (model, optional) in files.items():
            with self.subTest(file=name), tempfile.TemporaryDirectory() as folder:
                text = (EXAMPLES / name).read_bytes().decode("latin-1")
                parsed = self.parse(name, text)
                data = parsed["data"]
                self.assertEqual((data["model"], data["optional"]), (model, optional))
                # Unedited, the file comes back byte for byte: a blank cell stays blank.
                save = dict(**parsed, action="format", path=name, text=text)
                self.assertEqual(edit(save)["text"], text)
                self.assertEqual(edit({**parsed, "action": "new", "text": text})["text"], text)
                rows = data["records"]
                blank = [row for row in rows if None in row["coefficients"].values()]
                self.assertEqual(bool(blank), name in ("SGCER048.CUL", "WHAPS048.ECO", "MZIXM048.CUL"))
                for row in blank:
                    missing = {k for k, v in row["coefficients"].items() if v is None}
                    self.assertLessEqual(missing, set(optional))
                # A copy with a compulsory cell changed loads with the SDK, blank cells and all.
                source = next(i for i, row in enumerate(rows)
                              if row["id"] not in ("999991", "999992", "DFAULT"))
                key = next(code for code in data["codes"] if code not in optional)
                copy = dict(rows[source], id="ZZ0177", copyOf=source,
                            coefficients=dict(rows[source]["coefficients"], **{key: 3.25}))
                rows.append(copy)
                saved = edit(save)["text"]
                self.assertEqual([line for line in saved.splitlines(keepends=True)
                                  if not line.startswith("ZZ0177")], text.splitlines(keepends=True))
                out = Path(folder) / name
                out.write_bytes(saved.encode("latin-1"))
                read = Cultivar.from_cul if name.endswith("CUL") else Ecotype.from_eco
                self.assertEqual(read(out, "ZZ0177").coefficients, {
                    k: v for k, v in copy["coefficients"].items() if v is not None
                })

    def test_ixim_pear_preserves_the_integer_cday_overlay(self):
        name = "MZIXM048.ECO"
        stock = (EXAMPLES / name).read_text()
        corrected = "\n".join(line[:85].ljust(85) + "   15" if line.startswith("IB000") else line
                              for line in stock.splitlines()) + "\n"
        for source in (stock, corrected):
            with self.subTest(corrected=source == corrected):
                parsed = self.parse(name, source)
                row = next(r for r in parsed["data"]["records"] if r["id"] == "IB0001")
                self.assertEqual(row["coefficients"]["PEAR"], 0.15)
                row["coefficients"]["TBASE"] = 8.5
                request = dict(**parsed, action="format", path=name, text=source)
                saved = edit(request)["text"]
                per_ear = lambda text: next(r for r in text.splitlines() if r.startswith("IB0001"))[85:90]
                self.assertEqual(per_ear(saved), per_ear(source))
                row["coefficients"]["PEAR"] = 0.17
                with self.assertRaisesRegex(ValueError, "PEAR.*CDAY"):
                    edit(request)

    def test_optional_cells_can_be_given_cleared_and_checked_as_the_model_reads_them(self):
        from cropsimpy.crops.genotype import Cultivar, Ecotype

        def edited(name, identifier, **changes):
            text = (EXAMPLES / name).read_bytes().decode("latin-1")
            parsed = self.parse(name, text)
            row = next(r for r in parsed["data"]["records"] if r["id"] == identifier)
            row["coefficients"].update(changes)
            return text, edit(dict(**parsed, action="format", path=name, text=text))["text"]

        def line(text, identifier):
            return next(ln for ln in text.split("\r\n") if ln.startswith(identifier))

        def sdk(name, saved, identifier):
            with tempfile.TemporaryDirectory() as folder:
                out = Path(folder) / name
                out.write_bytes(saved.encode("latin-1"))
                read = Cultivar.from_cul if name.endswith("CUL") else Ecotype.from_eco
                return read(out, identifier).coefficients

        # Sorghum: PBASE and PSAT, the two cells of its second photoperiod method, are read independently.
        text, saved = edited("SGCER048.CUL", "IB0040", PBASE=12.5, PSAT=13.25)
        self.assertEqual(line(saved, "IB0040"), line(text, "IB0040") + "  12.5 13.25")
        self.assertEqual(saved.replace("  12.5 13.25", ""), text)
        values = sdk("SGCER048.CUL", saved, "IB0040")
        self.assertEqual((values["PBASE"], values["PSAT"], values["G2"]), (12.5, 13.25, 5.954))
        for one in ({"PBASE": 12.5}, {"PSAT": 13.25}):
            with self.subTest(only=one):
                _, partial = edited("SGCER048.CUL", "IB0040", **one)
                values = sdk("SGCER048.CUL", partial, "IB0040")
                self.assertEqual({k: values[k] for k in ("PBASE", "PSAT") if k in values}, one)
        cleared = self.parse("SGCER048.CUL", saved)
        row = next(r for r in cleared["data"]["records"] if r["id"] == "IB0040")
        row["coefficients"].update(PBASE=None, PSAT=None)
        again = edit(dict(**cleared, action="format", path="SGCER048.CUL", text=saved))["text"]
        self.assertEqual(line(again, "IB0040").rstrip(), line(text, "IB0040"))
        self.assertNotIn("PBASE", sdk("SGCER048.CUL", again, "IB0040"))
        # A compulsory cell cannot be emptied.
        with self.assertRaisesRegex(ValueError, "Check P3 on line 84"):
            edited("SGCER048.CUL", "IB0040", P3=None)

        # IXIM: AX and ALL are independent, and IPVAR computes the one that is blank.
        text, saved = edited("MZIXM048.CUL", "PC0001", ALL=840.5)
        self.assertEqual(line(saved, "PC0001"), line(text, "PC0001") + "       840.5")
        values = sdk("MZIXM048.CUL", saved, "PC0001")
        self.assertEqual((values["ALL"], "AX" in values), (840.5, False))

        # The IXIM ecotype: F5.1 cells keep a decimal point (170 would be read as 17.0), and
        # what stands under TSEN and CDAY, which the model does not read, is left as it is.
        name = "MZIXM048.ECO"
        text = (EXAMPLES / name).read_bytes().decode("latin-1")
        stems = line(text, "IB0002")
        text = text.replace(stems, stems + "   6.0    15")
        parsed = self.parse(name, text)
        self.assertEqual(parsed["data"]["codes"][-2:], ["PSTM", "PEAR"])
        row = next(r for r in parsed["data"]["records"] if r["id"] == "IB0002")
        row["coefficients"].update(DSGFT=180, PSTM=0.2)
        saved = edit(dict(**parsed, action="format", path=name, text=text))["text"]
        self.assertEqual(line(saved, "IB0002"),
                         (stems + "   6.0    15").replace("  170.", "  180.").replace("  0.10", "   0.2"))
        values = sdk(name, saved, "IB0002")
        self.assertEqual((values["DSGFT"], values["PSTM"], len(values)), (180.0, 0.2, 11))

        # NWheat: the cold cells are read from columns 321 to 325 and 327 to 331, each alone.
        text, saved = edited("WHAPS048.ECO", "IB0001", CDAY=12)
        self.assertEqual(line(saved, "IB0001"), line(text, "IB0001").ljust(326) + "   12")
        values = sdk("WHAPS048.ECO", saved, "IB0001")
        self.assertEqual((values["CDAY"], "TSEN" in values, len(values)), (12.0, False, 50))
        with self.assertRaisesRegex(ValueError, "Check CDAY on line 59"):
            edited("WHAPS048.ECO", "IB0001", CDAY=12.5)  # An integer cell (I5)
        text, saved = edited("WHAPS048.ECO", "IB0099", TSEN=None, CDAY=None)
        self.assertEqual(line(saved, "IB0099").rstrip(), line(text, "IB0099")[:318])
        self.assertEqual(len(sdk("WHAPS048.ECO", saved, "IB0099")), 49)

        # A renamed sorghum file is known by its title, and still by its header without it.
        text = (EXAMPLES / "SGCER048.CUL").read_bytes().decode("latin-1")
        for label, source in (("Sorghum.CUL", text), ("mine.CUL", text.replace("*SORGHUM", "!SORGHUM"))):
            data = self.parse(label, source)["data"]
            self.assertEqual((data["model"], data["pairs"]), ("SGCER", []))
        # The tables of the crops that run today: no model-specific cells.
        for name, model in (("WHCER048.CUL", "CSCER"), ("MZCER048.ECO", "MZCER"), ("SBGRO048.ECO", "CRGRO")):
            data = self.parse(name, (EXAMPLES / name).read_text())["data"]
            self.assertEqual((data["model"], data["optional"], data["pairs"]), (model, [], []))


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
        self.assertEqual(crops, {"WH", "BA", "MZ", "CN", "SB", "SG", "RI", "PT"})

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
            {"action": "parse", "path": "wheat.CUL", "text": (EXAMPLES / "WHCER048.CUL").read_text()},
            {"action": "parse", "path": "soy.ECO", "text": (EXAMPLES / "SBGRO048.ECO").read_text()},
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
