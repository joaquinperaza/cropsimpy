"""Offline end-to-end checks of new analysis turns, using only scripted model replies."""
import json
import unittest
from unittest.mock import Mock

from policy import Policy, Rejected
from turn import Turn, draft_problem, unpack_json


def reply(value):
    if isinstance(value, dict):
        value = json.dumps(value)
    return {"choices": [{"message": {"content": value}}]}


class TestAnalysis(unittest.TestCase):
    def setUp(self):
        self.gpu = Mock()
        policy = Policy()
        self.addCleanup(policy.db.close)
        self.tools = dict.fromkeys(("list_files", "lookup_reference", "read_file", "write_file",
                                    "replace_text", "run_file"), {})
        self.turn = Turn({"question": "Verify this analysis", "agent": True, "sdk": "SDK_DATA",
                          "build": "test"}, policy, {"agent": "test", "sdk": {"agent": "test"},
                                                    "initial": self.tools, "tools": self.tools})
        self.gpu.chat.return_value = {"choices": [{"message": {"tool_calls": [{"function": {
            "name": "write_file", "arguments": {"intent": "create_script", "path": "existing.py",
                                                "content": "premature"}}}]}}]}
        self.assertEqual(self.step()["name"], "list_files")
        self.accept({"inventory": "INVENTORY_DATA", "new_script": "analysis (2).py"})
        self.plan = {"checks": ["check the requested measurement"], "run": True}
        self.saved = {"path": "analysis (2).py"}

    def step(self, *outputs):
        if outputs:
            self.gpu.chat.side_effect = [reply(o) for o in outputs]
        result = self.turn.reply(self.gpu, list(self.tools))
        if "calls" in result:
            self.assertEqual(len(result["calls"]), 1)
            return result["calls"][0]
        return result["text"]

    def accept(self, value):
        call, = self.turn.pending
        self.turn.accept([{"name": call["name"], "id": call["id"], "response": value}])

    def run_saved(self):
        self.accept(self.saved)
        self.assertEqual(self.step()["name"], "run_file")
        self.assertEqual(self.turn.result_status(), "incomplete")

    def test_sdk_search_can_lead_to_an_exact_inspection(self):
        self.tools.update(search_sdk={}, inspect_sdk={})
        search = {"name": "search_sdk", "args": {"query": "Weather"}}
        inspect = {"name": "inspect_sdk", "args": {"symbol": "Weather.from_wth"}}
        self.plan["lookups"] = [search, {"name": "search_sdk", "args": {"query": " WEather "}}]
        self.assertEqual(self.step(self.plan)["name"], "search_sdk")
        self.accept({"matches": ["Weather.from_wth"]})
        call = self.step({"lookups": [search, inspect, {"name": "write_file", "args": {}}]})
        self.assertEqual((call["name"], call["args"]), ("inspect_sdk", inspect["args"]))
        self.accept({"signature": "SIGNATURE_FROM_INDEX"})
        self.assertEqual(self.step("print(1)")["name"], "write_file")
        self.assertIn("SIGNATURE_FROM_INDEX", self.gpu.chat.call_args.args[0]["messages"][-1]["content"])

    def test_inspect_error_before_rewriting_the_script(self):
        self.tools.update(inspect_sdk={})
        self.assertEqual(self.step(self.plan, "print(list(weather))")["name"], "write_file")
        self.run_saved()
        error = "TypeError: 'Weather' object is not iterable"
        self.accept({"ok": False, "error": error})
        call = self.step()
        self.assertEqual((call["name"], call["args"]), ("inspect_sdk", {"symbol": "Weather"}))
        self.accept({"signature": "WEATHER_PUBLIC_MEMBERS"})
        self.assertEqual(self.step("print(weather)")["name"], "write_file")
        self.assertIn("WEATHER_PUBLIC_MEMBERS", self.gpu.chat.call_args.args[0]["messages"][-1]["content"])
        self.run_saved()
        self.accept({"ok": False, "error": error})
        self.assertEqual(self.step("print(type(weather))")["name"], "write_file")

    def test_no_new_sdk_call_to_an_older_client(self):
        self.plan["lookups"] = [{"name": "inspect_sdk", "args": {"symbol": "Soil"}}]
        self.assertEqual(self.step(self.plan, "print(10)")["name"], "write_file")

    def test_allow_only_a_single_fenced_json_object(self):
        fenced = '```json\n{"run":true}\n```'
        self.assertEqual(unpack_json(fenced), {"run": True})
        self.assertIsNone(unpack_json("preface " + fenced))
        self.assertIsNone(unpack_json(fenced + " more"))

    def test_rejects_substitutes_before_saving_and_can_ask_for_inputs(self):
        self.plan["simulation"] = True
        fake = "from cropsimpy.core.simulation import simulate\nimport random\nprint(random.uniform(0, 1))"
        self.assertEqual(self.step(self.plan, fake, {"missing": "¿Qué cultivar?"}), "¿Qué cultivar?")
        self.assertFalse(self.turn.pending)
        self.assertFalse(self.turn.saved)
        self.assertTrue(draft_problem("class MockExperiment: pass", True))
        self.assertFalse(draft_problem(fake + "\nsimulate(exp, 1, **kwargs)", True))
        self.assertFalse(draft_problem("import random\nprint(random.random())", False))
        self.assertTrue(draft_problem("from unittest.mock import MagicMock\ne = MagicMock()", True))
        self.assertTrue(draft_problem("import unittest.mock as m\ne = m.Mock()", True))
        self.assertNotIn("random.uniform", self.gpu.chat.call_args.args[0]["messages"][-1]["content"])

    def test_malformed_or_mock_retries_never_reach_the_workspace(self):
        self.plan["simulation"] = True
        with self.assertRaises(Rejected):
            self.step(self.plan, "bad syntax!", "class FakeTrial: pass", {"missing": ""})
        self.assertFalse(self.turn.pending)
        self.assertFalse(self.turn.saved)

    def test_reads_once_and_checks_evidence_in_a_fresh_context(self):
        query = {"name": "lookup_reference", "args": {"query": "A"}}
        self.plan["lookups"] = [query, query, {"name": "write_file", "args": self.saved}]
        self.assertEqual(self.step(self.plan)["name"], "lookup_reference")
        self.accept({"results": ["REAL_SYMBOL"]})
        draft = self.step("print(12)")
        self.assertEqual(draft["name"], "write_file")
        self.assertEqual(draft["args"]["path"], self.saved["path"])
        self.assertIn("REAL_SYMBOL", self.gpu.chat.call_args.args[0]["messages"][-1]["content"])
        self.run_saved()
        self.accept({"ok": True, "output": "12"})
        self.assertEqual(self.step({"status": "verified", "message": "result 12"}), "result 12")
        self.assertEqual(self.turn.result_status(), "executed")
        system, user = self.gpu.chat.call_args.args[0]["messages"]
        for term in ("INVENTORY_DATA", "SDK_DATA", "print(12)", "Verify this analysis"):
            self.assertNotIn(term, system["content"])
            self.assertIn(term, user["content"])

    def test_does_not_run_a_write_only_request(self):
        self.plan["run"] = False
        self.assertEqual(self.step(self.plan, "print(12)")["name"], "write_file")
        self.accept(self.saved)
        self.assertIn("without running", self.step())
        self.assertEqual(self.turn.result_status(), "saved")

    def test_not_verified_until_the_repaired_file_has_run(self):
        self.step(self.plan, "print(12)")
        self.run_saved()
        self.accept({"ok": True, "output": "12"})
        patch = self.step({"status": "repair", "message": "fix calculation", "before": "12", "after": "15"})
        self.assertEqual(patch["name"], "replace_text")
        self.assertEqual(patch["args"]["path"], self.saved["path"])
        self.run_saved()
        self.accept({"ok": True, "output": "15"})
        self.assertEqual(self.step({"status": "verified", "message": "15"}), "15")
        self.assertIn("print(15)", self.gpu.chat.call_args.args[0]["messages"][-1]["content"])

    def test_missing_chart_or_no_actual_simulation_cannot_be_verified(self):
        self.plan.update(plot=True, simulation=True)
        self.step(self.plan, "print(12)")
        self.run_saved()
        self.accept({"ok": True, "output": "success", "figures": 0})
        self.assertEqual(self.step("print(13)")["name"], "write_file")
        self.run_saved()
        self.accept({"ok": True, "figures": 1, "output": "success", "evidence": {"seasons": 0}})
        self.assertEqual(self.step("print(14)")["name"], "write_file")
        self.run_saved()
        self.accept({"ok": True, "figures": 0})
        self.assertIn("Could not verify", self.step())
        self.assertEqual(self.turn.result_status(), "incomplete")

    def test_collision_never_runs_a_different_file(self):
        self.step(self.plan, "print(12)")
        self.accept({"ok": False, "error": "Concurrent editor change"})
        with self.assertRaises(Rejected):
            self.step()
        self.assertEqual(self.turn.result_status(), "failed")

    def test_incomplete_or_malformed_plans_cannot_start_execution(self):
        with self.assertRaises(Rejected):
            self.step({"checks": [], "run": "yes"})
        self.assertEqual(self.turn.pending, [])
        self.assertEqual(self.turn.result_status(), "incomplete")

    def test_rejects_undercoverage_before_asking_model_to_sign_off(self):
        self.plan.update(simulation=True, min_seasons=3, planting_years=[2010, 2012])
        self.step(self.plan, "print(1)")
        for count in (2, 3):
            self.run_saved()
            self.accept({"ok": True, "evidence": {"seasons": count, "plantingYears": [2010, 2012]}})
            self.assertEqual(self.step(f"print({count})")["name"], "write_file")
        self.run_saved()
        self.accept({"ok": True, "evidence": {"seasons": 3, "plantingYears": [2010, 2011, 2012]}})
        self.assertEqual(self.step({"status": "verified", "message": "ok"}), "ok")

    def test_unparseable_review_does_not_lose_the_run_or_count_as_verified(self):
        self.step(self.plan, "print(12)")
        self.run_saved()
        self.accept({"ok": True, "output": "12"})
        self.assertIn("Could not verify", self.step('{"status":"verified"} extra'))
        self.assertEqual(self.turn.result_status(), "incomplete")
        self.assertFalse(self.turn.pending)

    def test_multiline_table_in_review(self):
        self.step(self.plan, "print(12)")
        self.run_saved()
        self.accept({"ok": True, "output": "12"})
        self.assertEqual(self.step('{"status":"verified","message":"value\n12"}'), "value\n12")

    def test_comment_only_repair_never_triggers_another_write_or_run(self):
        self.step(self.plan, "result = missing()  # attempt")
        self.run_saved()
        self.accept({"ok": False, "error": "NameError"})
        self.assertIn("Could not verify", self.step("# retry\n\nresult=missing()"))
        self.assertFalse(self.turn.pending)
        self.assertEqual(self.turn.result_status(), "failed")
