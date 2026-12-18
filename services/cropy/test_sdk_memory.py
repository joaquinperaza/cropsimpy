"""Real ADK runner and SQLite across sessions. Only Gemini's HTTP edge is replaced."""
import asyncio
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from policy import Policy, Rejected
from server import Gateway
from test_adk_agent import HAS_ADK, KEY, generated, resume
if HAS_ADK:
    from adk_agent import HostedAgent
    from sdk_memory import SdkMemory, entry

REFERENCE = "cropy-reference-01234567890123456789.json"
BUILD = "1.0.0:" + REFERENCE
CATALOG = {"reference": REFERENCE, "version": "test", "items": [
    ["Soil.from_sol", "Soil.from_sol(path: str, soil_id: str)", "from cropsimpy.soil import Soil", {}],
    ["Soil", "Soil(id: str)", "from cropsimpy.soil import Soil", {"depth": "float"}],
    ["Inventory.probe", "Inventory.probe(index: int, *, depth_scale: float)",
     "from cropsimpy.test_package import Inventory", {}],
]}
TOOLS = {n: {"type": "function", "function": {"name": n, "description": n,
         "parameters": {"type": "object", "properties": {
             k: {"type": "string"} for k in ("path", "intent", "content", "before", "after")}}}}
         for n in ("read_file", "write_file", "replace_text", "run_file")}
SCRIPT = "secret-farm-472.py"
BAD = "from cropsimpy.soil import Soil\ns = Soil.from_sol(path='hidden', farm_code='PRIVATE_4321')"
GOOD = BAD.replace("farm_code", "soil_id")
ERROR = "invalid parameter farm_code for Soil.from_sol. NEVER share me!"
IP = "192.0.2.1"


@unittest.skipUnless(HAS_ADK, "Requires the Cropy API's google-adk dependency")
class TestMemory(unittest.TestCase):
    def setUp(self):
        self.now = 12_345_678
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "state.sqlite3"
        self.start()

    def start(self, catalog=CATALOG):
        self.policy = Policy(self.path, clock=lambda: self.now)
        self.addCleanup(self.policy.db.close)
        self.memory = SdkMemory(self.policy, catalog)
        self.client = HostedAgent([KEY], "gemini-3.5-flash-lite", "gemini-3.8-flash")
        self.addCleanup(self.client.close)
        self.client.primary._post = Mock()
        self.client.advanced._post = Mock()
        profile = dict(chat="Chat", agent="Agent", tools=TOOLS, initial=TOOLS, memory=self.memory)
        self.gateway = Gateway(self.client, self.policy, profile, public=True)

    def call(self, body, session="first"):
        return self.gateway.request(IP, body, session=session)

    def rows(self):
        return self.policy.db.execute("SELECT key, hits FROM lessons ORDER BY key").fetchall()

    def ask(self, question, session, build=BUILD):
        self.client.primary._post.side_effect = [generated("IN"), generated('{"text":"OK"}')]
        self.call(dict(question=question, build=build, history=[], chat="b"*32), session)
        return json.loads(self.client.primary._post.call_args.args[1])

    def test_new_user_after_restart_gets_only_relevant_sdk_correction(self):
        def tool(name, **kw):
            return generated({"functionCall": {"name": name, "args": dict(path=SCRIPT, **kw)},
                              "thoughtSignature": "signed"})
        self.client.primary._post.side_effect = [generated('{"scope":"IN","advanced":true}')]
        self.client.advanced._post.side_effect = [
            tool("write_file", content=BAD, intent="create_script"), tool("run_file"),
            tool("replace_text", before="farm_code", after="soil_id"), tool("run_file"), generated("OK")]
        first = self.call(dict(question="Make PRIVATE_4321", build=BUILD, tools=list(TOOLS),
                               agent=True, chat="a"*32))
        for result in ({"path": SCRIPT}, {"path": SCRIPT, "ok": False, "error": ERROR}, {"path": SCRIPT}):
            first = self.call(resume(first, list(TOOLS), result))
            self.assertEqual(self.rows(), [])
        success = resume(first, list(TOOLS), {"path": SCRIPT, "ok": True, "output": "PRIVATE_4321"})
        self.assertEqual(self.call(success), {"text": "OK"})
        with self.assertRaises(Rejected):
            self.call(success)
        self.assertEqual(self.rows(), [("Soil.from_sol:soil_id", 1)])
        self.policy.db.close()
        self.start()
        body = self.ask("How do I call Soil.from_sol?", "new", "1.0.1:" + REFERENCE)
        self.assertIn("soil_id=", body["systemInstruction"]["parts"][0]["text"])
        for secret in ("PRIVATE_4321", "hidden", SCRIPT, "farm_code", "NEVER share me", "signed"):
            self.assertNotIn(secret, str(body))
        for q, build in (("Plot wheat yields", BUILD), ("Soil.from_sol", "other:old.json")):
            self.assertNotIn("soil_id=", str(self.ask(q, "another", build)))
        self.now += 91*86400
        self.assertNotIn("soil_id=", str(self.ask("Soil.from_sol", "late")))
        self.assertEqual(self.rows(), [])

    def test_different_symbol_not_known_by_the_application(self):
        # Even a new, synthetic SDK method can be learned without its error message in the rules.
        repair = self.memory.for_task(BUILD, "science")
        before = "print(Inventory.probe(1, test_private=2))"
        after = before.replace("test_private", "depth_scale")
        for tool, args, value in (
            ("read_file", {}, dict(content=before, start_line=1, truncated=False)),
            ("run_file", {}, dict(error="test_private is invalid", ok=False)),
            ("write_file", dict(content=after), {}),
            ("run_file", {}, dict(ok=True))):
            repair.observe(tool, dict(path=SCRIPT, **args), dict(path=SCRIPT, **value))
        self.assertEqual(repair.pending, {"Inventory.probe:depth_scale"})
        self.assertEqual(self.memory.changed_facts("s.top", "s.depth", "Soil has no field top"), {"Soil.depth"})

    def test_existing_file_must_be_read_before_its_first_edit(self):
        for read_first in (False, True):
            repair = self.memory.for_task(BUILD, "run it")
            repair.observe("run_file", dict(path=SCRIPT), dict(path=SCRIPT, ok=False, error=ERROR))
            if read_first:
                repair.observe("read_file", dict(path=SCRIPT),
                               dict(path=SCRIPT, content=BAD, start_line=1, truncated=False))
            repair.observe("write_file", dict(path=SCRIPT, content=GOOD), dict(path=SCRIPT))
            repair.observe("run_file", dict(path=SCRIPT), dict(path=SCRIPT, ok=True))
            self.assertEqual(repair.pending, {"Soil.from_sol:soil_id"} if read_first else set())

    def test_cannot_store_raw_memory_or_untrusted_names(self):
        async def attempt():
            await self.memory.add_session_to_memory("PRIVATE")
            await self.memory.add_memory(app_name="cropy", user_id="anonymous",
                memories=[entry("bogus:PRIVATE", "PRIVATE"), entry("Soil.from_sol:soil_id", "PRIVATE")])
        asyncio.run(attempt())
        self.assertNotIn("PRIVATE", "\n".join(self.policy.db.iterdump()))
        self.assertNotIn("PRIVATE", str(self.ask("Soil.from_sol", "independent")))
        self.start(dict(CATALOG, version="incompatible"))
        self.assertNotIn("soil_id=", str(self.ask("Soil.from_sol", "after-upgrade")))

    def test_unrelated_changes_and_unverified_runs_do_not_teach(self):
        for change, path, edit_ok, result in (
            (BAD + "\nprint(1)", SCRIPT, True, {"ok": True}),
            (GOOD, "other.py", True, {"ok": True}),
            (GOOD, SCRIPT, False, {"ok": True}),
            (GOOD, SCRIPT, True, {"ok": True, "error": "failure"}),
            (GOOD, SCRIPT, True, {"ok": False}),
            (GOOD, SCRIPT, True, {}),
            (BAD.replace("farm_code", "private_value"), SCRIPT, True, {"ok": True})):
            repair = self.memory.for_task(BUILD, "science")
            repair.observe("write_file", dict(path=SCRIPT, content=BAD), dict(path=SCRIPT))
            repair.observe("run_file", dict(path=SCRIPT), dict(path=SCRIPT, error=ERROR, ok=False))
            repair.observe("write_file", dict(path=SCRIPT, content=change), dict(path=SCRIPT, ok=edit_ok))
            repair.observe("run_file", dict(path=path), dict(path=path, **result))
            self.assertFalse(repair.pending, change)
