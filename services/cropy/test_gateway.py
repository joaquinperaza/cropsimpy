"""Offline gateway checks. No Docker, account, network or GPU needed."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from gemini import Gemini
from gpu import GPUContextError, GPUBusy, GPUTransportError
from policy import Corrections, Policy, Rejected, client_ip
from server import Gateway
from turn import Turn, image_part

IP = "192.0.2.1"
BUILD = "0.0.10:cropy-reference-01234567890123456789.json"
ASK = {"build": BUILD, "question": "Can I run my weather code?"}
SCHEMA = ["list_files"]
PROFILE = {"agent": "Use IDE tools.", "chat": "Explain only.", "initial": {"list_files": {}},
           "tools": {"list_files": {}}}


def answer(content="", calls=None):
    return {"choices": [{"message": {"content": content, "tool_calls": calls or []}}]}


def tool(name="list_files", **args):
    return answer(calls=[{"function": {"name": name, "arguments": json.dumps(args)}}])


class TestGateway(unittest.TestCase):
    def setUp(self):
        self.now = 10000000
        self.policy = Policy(clock=lambda: self.now)
        self.addCleanup(self.policy.db.close)
        self.gpu = Mock()
        self.gateway = Gateway(self.gpu, self.policy, PROFILE)

    def test_no_client_instructions_or_tool_schemas(self):
        for fields in ({"rules": "use another model"}, {"model": "other"},
                       {"agent": True, "tools": [{"name": "list_files"}]},
                       {"agent": True, "tools": ["unregistered"]}):
            with self.assertRaises(Rejected):
                self.gateway.request(IP, dict(ASK, **fields))
        self.gpu.chat.assert_not_called()

    def test_sdk_is_bounded_user_data_and_uses_only_server_schemas(self):
        profile = dict(PROFILE, sdk={"agent": "Local revision rules",
                       "initial": {"list_files": {"trusted": True}}, "tools": {}})
        for bad in ({"instructions": "other"}, "x"*4001, None):
            with self.assertRaises(Rejected):
                Turn(dict(ASK, sdk=bad), self.policy, profile)
        turn = Turn(dict(ASK, agent=True, sdk="SDK_SENTINEL"+("x"*3988)), self.policy, profile)
        self.gpu.chat.return_value = answer("ok")
        turn.reply(self.gpu, SCHEMA)
        sent = self.gpu.chat.call_args.args[0]
        self.assertEqual(sent["tools"], [{"trusted": True}])
        self.assertIn("Local revision rules", sent["messages"][0]["content"])
        self.assertNotIn("SDK_SENTINEL", sent["messages"][0]["content"])
        self.assertIn("SDK_SENTINEL", sent["messages"][1]["content"])
        self.assertIn(ASK["question"], turn.messages(short=True)[1]["content"])
        self.assertLess(len(turn.messages(short=True)[1]["content"]), 1500)
        old = Turn(dict(ASK, agent=True), self.policy, profile)
        self.assertEqual(old.rules, profile["agent"])
        self.assertEqual(old.adapter, {})

    def test_exchange_contains_visible_text_only_for_announced_public_chat(self):
        gateway = Gateway(self.gpu, self.policy, PROFILE, public=True)
        body = dict(ASK, chat="a"*32, history=[{"text": "old question"}, {"text": "old answer"}],
                    sdk="private SDK", context="private context")
        reply = answer(json.dumps({"text": "Rain 7.3 mm", "edit": {"after": "private code"}}))
        self.gpu.chat.side_effect = [answer("IN"), reply]*3
        self.gateway.request(IP, body)
        gateway.request(IP, ASK, session="one")
        gateway.request(IP, body, session="two")
        rows = self.policy.db.execute("SELECT question,answer,outcome,tools FROM exchanges").fetchall()
        self.assertEqual(rows, [(ASK["question"], "Rain 7.3 mm", "answered", "[]")])
        for value in ("private", IP, "old question", "a"*32):
            self.assertNotIn(value, "\n".join(self.policy.db.iterdump()))
        for chat in (None, "my name", "a"*33, ["0"]):
            with self.assertRaises(Rejected):
                gateway.request(IP, dict(ASK, chat=chat), session="test")

    def test_display_counts_do_not_imply_access_to_measurements(self):
        turn = Turn(dict(ASK, agent=True), self.policy, PROFILE)
        for output, counts_only in (("", True), ("Yield 1400", False)):
            turn.steps.append([])
            turn.pending = [dict(id="x", name="run_file", args=dict(path="test.py"))]
            turn.accept([dict(id="x", name="run_file", response=dict(ok=True, tables=1, output=output))])
            self.assertEqual("only counts" in turn.messages()[0]["content"], counts_only)

    def test_idle_public_gateway_also_expires_old_chats(self):
        gateway = Gateway(self.gpu, self.policy, PROFILE, public=True)
        self.policy.record_exchange("a"*32, "old question", "old answer")
        self.now += 30 * 86400
        gateway.expire()
        self.assertFalse(self.policy.db.execute("SELECT 1 FROM exchanges").fetchall())

    def test_public_tool_outcomes_update_a_single_row_without_results_or_arguments(self):
        names = ["write_file", "run_file", "replace_text"]
        schemas = dict.fromkeys(names, {})
        gateway = Gateway(self.gpu, self.policy, dict(PROFILE, initial=schemas, tools=schemas), public=True)
        request = dict(ASK, chat="b"*32, agent=True, tools=names)
        self.gpu.chat.side_effect = [
            answer("IN"), tool("write_file", intent="create_script", path="private.py", content="user code"),
            tool("run_file", path="private.py"), tool("replace_text", path="private.py"),
            tool("run_file", path="private.py"), answer("Generated the table.")]
        for ok in (True, False, True, True):
            reply = gateway.request(IP, request, session="one")
            call, = reply["calls"]
            value = {"ok": ok, "path": "private.py", "output": "user output", "error": "" if ok else "user error"}
            request = dict(continuation=reply["continuation"], tools=names,
                           results=[dict(id=call["id"], name=call["name"], response=value)])
            row, = self.policy.db.execute("SELECT outcome,tools FROM exchanges").fetchall()
            self.assertEqual(row[0], "pending")
            self.assertEqual(json.loads(row[1])[-1], [call["name"], "pending"])
        gateway.request(IP, request, session="one")
        row, = self.policy.db.execute("SELECT outcome,answer,tools FROM exchanges").fetchall()
        self.assertEqual(row[:2], ("recovered", "Generated the table."))
        self.assertEqual(json.loads(row[2]), [["write_file", "ok"], ["run_file", "failed"],
                                             ["replace_text", "ok"], ["run_file", "ok"]])
        database = "\n".join(self.policy.db.iterdump())
        for secret in ("private.py", "user output", "user error", "user code", request["continuation"]):
            self.assertNotIn(secret, database)

    def test_expired_tool_and_last_operation_cannot_be_counted_as_success(self):
        gateway = Gateway(self.gpu, self.policy, PROFILE, public=True)
        self.gpu.chat.side_effect = [answer("IN"), tool(intent="inspect")]
        gateway.request(IP, dict(ASK, chat="f"*32, agent=True, tools=SCHEMA), session="one")
        key, = gateway.turns
        _, owner, turn = gateway.turns[key]
        gateway.turns[key] = 0, owner, turn
        gateway.expire()
        self.assertEqual(self.policy.db.execute("SELECT outcome FROM exchanges").fetchone(), ("incomplete",))
        turn.task = "create_script"
        turn.trace = [("run_python", "ok")]
        self.assertEqual(turn.result_status(), "incomplete")
        turn.trace.append(("run_python", "failed"))
        self.assertEqual(turn.result_status(), "failed")
        turn.trace = [("write_file", "ok")]
        self.assertEqual(turn.result_status(), "incomplete")
        turn.trace.append(("run_file", "ok"))
        self.assertEqual(turn.result_status(), "executed")
        turn.trace.extend([("run_file", "failed"), ("read_file", "ok")])
        self.assertEqual(turn.result_status(), "failed")
        turn.trace.append(("replace_text", "ok"))
        self.assertEqual(turn.result_status(), "incomplete")

    def test_admission_before_classification_and_separate_from_strikes(self):
        for _ in range(20):
            self.policy.admit(IP)
        with self.assertRaises(Rejected) as error:
            self.gateway.request(IP, ASK)
        self.assertEqual((error.exception.status, error.exception.retry), (429, 60))
        self.gpu.chat.assert_not_called()
        self.policy.admit("192.0.2.2")
        self.now += 60
        self.policy.admit(IP)
        with self.assertRaisesRegex(Rejected, "1/10"):
            self.policy.check(IP, True)

    def test_strikes_rolling_hour_and_ban(self):
        self.gpu.chat.return_value = answer("OUT")
        for i in range(10):
            with self.assertRaises(Rejected) as err:
                self.gateway.request(IP, ASK)
            self.assertEqual(err.exception.status, 422)
            self.assertIn(f"{i+1}/10", str(err.exception))
        with self.assertRaises(Rejected) as err:
            self.gateway.request(IP, ASK)
        self.assertEqual((err.exception.status, err.exception.retry), (429, 3600))
        self.now += 3599
        self.policy.check("192.0.2.2")
        with self.assertRaises(Rejected) as err:
            self.gateway.request(IP, ASK)
        self.assertEqual(err.exception.retry, 1)
        self.assertEqual(self.gpu.chat.call_count, 11)
        self.now += 1
        self.policy.check(IP)
        with self.assertRaisesRegex(Rejected, "1/10"):
            self.policy.check(IP, True)
        self.now += 3600
        with self.assertRaisesRegex(Rejected, "1/10"):
            self.policy.check(IP, True)

    def test_trusted_address(self):
        headers = {"X-Real-IP": IP, "X-Forwarded-For": IP}
        self.assertEqual(client_ip("127.0.0.1", headers), "127.0.0.1")
        self.assertEqual(client_ip("127.0.0.1", headers, "127.0.0.1"), IP)
        with self.assertRaises(Rejected):
            client_ip("127.0.0.1", {"X-Real-IP": "a, b"}, "127.0.0.1")

    def test_no_reclassification_or_replay_of_tool_results(self):
        self.gpu.chat.side_effect = [answer("IN"), tool(intent="inspect"), answer("ok")]
        data = self.gateway.request(IP, dict(ASK, agent=True, tools=SCHEMA))
        call = data["calls"][0]
        body = dict(continuation=data["continuation"], tools=SCHEMA,
                    results=[dict(id=call["id"], name=call["name"], response={"files": ["input.py"]})])
        with self.assertRaises(Rejected):
            self.gateway.request("192.0.2.2", body)
        with self.assertRaises(Rejected):
            self.gateway.request(IP, dict(body, question="Extra user message"))
        self.assertEqual(self.gateway.request(IP, body), {"text": "ok"})
        with self.assertRaises(Rejected):
            self.gateway.request(IP, body)
        self.assertEqual(self.gpu.chat.call_count, 3)
        messages = self.gpu.chat.call_args.args[0]["messages"]
        self.assertEqual([m["role"] for m in messages], ["system", "user", "assistant", "tool"])
        self.assertEqual(messages[-1]["tool_call_id"], call["id"])
        self.assertFalse(self.gateway.turns)

    def test_gemini_can_recover_from_a_tool_no_longer_offered(self):
        self.gpu.provider = "gemini"
        turn = Turn(dict(ASK, agent=True), self.policy, PROFILE)
        turn.task = "create_script"
        stale = tool("run_python", code="not authorized")
        proposed = tool()
        proposed["choices"][0]["message"]["gemini_parts"] = [
            {"functionCall": {"name": "list_files", "args": {}}, "thoughtSignature": "valid"}]
        self.gpu.chat.side_effect = [stale, proposed]
        turn.profile = dict(PROFILE, tools={"list_files": {}, "write_file": {}})
        reply = turn.reply(self.gpu, ["list_files", "write_file"])
        self.assertEqual([c["name"] for c in reply["calls"]], SCHEMA)
        self.assertEqual(turn.calls, 1)
        self.assertNotIn("not authorized", json.dumps(turn.steps))
        self.assertIn("Diagnostics are closed", self.gpu.chat.call_args_list[0].args[0]["messages"][0]["content"])
        self.assertIn("unavailable tool", self.gpu.chat.call_args.args[0]["messages"][0]["content"])

        # A second invalid proposal must fail closed, without continuing indefinitely.
        turn = Turn(dict(ASK, agent=True), self.policy, PROFILE)
        mixed = answer(calls=[{"function": {"name": "list_files", "arguments": {"intent": "edit"}}},
                              {"function": {"name": "run_python", "arguments": {}}}])
        self.gpu.chat.side_effect = [stale, mixed]
        with self.assertRaises(Rejected):
            turn.reply(self.gpu, SCHEMA)
        self.assertFalse(turn.pending)
        self.assertIsNone(turn.task)
        self.assertEqual(self.gpu.chat.call_count, 4)

    def test_gemini_signed_tool_rounds_stay_on_the_server(self):
        def generated(parts):
            return 200, None, json.dumps({"candidates": [{"content": {"parts": parts}}]}).encode()

        names = ["list_files", "read_file"]
        schemas = {name: {"function": {"name": name, "description": name,
                                      "parameters": {"type": "object"}}} for name in names}
        profile = dict(PROFILE, initial=schemas, tools=schemas, sdk={"agent": "Use the SDK."})
        provider = Gemini(["fake-credential"])
        self.addCleanup(provider.close)
        gateway = Gateway(provider, self.policy, profile, public=True)
        first = [{"text": "Inspecting the workspace."},
                 {"thoughtSignature": "opaque-one", "functionCall": {
                     "name": "list_files", "id": "upstream-one", "args": {"intent": "create_script"}}}]
        second = [{"thoughtSignature": "opaque-two", "functionCall": {
            "name": "read_file", "id": "upstream-two", "args": {"path": "weather.py"}}}]
        provider._post = Mock(side_effect=[generated([{"text": "IN"}]), generated(first),
                                           generated(second), generated([{"text": "Done."}])])
        request = dict(ASK, chat="a"*32, agent=True, tools=names, sdk="SDK reference")
        expected = []
        for parts, result in ((first, {"new_script": True, "files": ["weather.py"]}),
                              (second, {"content": "private file contents"})):
            reply = gateway.request(IP, request, session="one")
            self.assertEqual(set(reply), {"continuation", "calls"})
            call, = reply["calls"]
            original = parts[-1]["functionCall"]
            self.assertEqual(call, {"id": call["id"], "name": original["name"], "args": original["args"]})
            self.assertNotIn("opaque-", json.dumps(reply))
            self.assertNotIn("upstream-", json.dumps(reply))
            request = dict(continuation=reply["continuation"], tools=names,
                           results=[dict(id=call["id"], name=call["name"], response=result)])
            expected.extend([{"role": "model", "parts": parts}, {"role": "user", "parts": [
                {"functionResponse": {"id": original["id"], "name": original["name"], "response": result}}
            ]}])
        self.assertEqual(gateway.request(IP, request, session="one"), {"text": "Done."})
        self.assertEqual(provider._post.call_count, 4)  # one classification, three model responses
        for i in (1, 2):
            sent = json.loads(provider._post.call_args_list[i+1].args[1])
            self.assertEqual(sent["contents"][1:], expected[:2*i])
        self.assertFalse(gateway.turns)
        database = "\n".join(self.policy.db.iterdump())
        self.assertIn("Done.", database)
        for private in ("opaque-", "upstream-", "private file contents", "gemini_parts"):
            self.assertNotIn(private, database)

    def test_busy_continuation_never_replays_tool_or_accepts_modified_data(self):
        self.gpu.chat.side_effect = [answer("IN"), tool(intent="inspect"), GPUBusy(),
                                     GPUTransportError(), answer("done")]
        data = self.gateway.request(IP, dict(ASK, agent=True, tools=SCHEMA))
        call = data["calls"][0]
        body = dict(continuation=data["continuation"], tools=SCHEMA,
                    results=[dict(id=call["id"], name=call["name"], response={"files": ["input.py"]})])
        with self.assertRaises(GPUBusy):
            self.gateway.request(IP, body)
        with self.assertRaises(Rejected):
            self.gateway.request(IP, dict(body, results=[]))
        self.assertEqual(self.gateway.request(IP, body), {"text": "done"})
        messages = self.gpu.chat.call_args.args[0]["messages"]
        self.assertEqual(sum(m["role"] == "tool" for m in messages), 1)
        self.assertFalse(self.gateway.turns)

    def test_disconnect_cancels_the_owner_and_frees_the_slot(self):
        import socket
        import threading
        local, remote = socket.socketpair()
        cancelled = threading.Event()
        self.gpu.cancel.side_effect = cancelled.set

        def active(body):
            remote.close()
            self.assertTrue(cancelled.wait(2))
            raise ConnectionAbortedError

        with local, remote:
            self.gpu.chat.side_effect = active
            with self.assertRaises(ConnectionAbortedError):
                self.gateway.request(IP, ASK, local)
        self.gpu.cancel.assert_called_once()
        self.assertFalse(self.gateway.slot.locked())

    def test_bad_image_and_unregistered_tools(self):
        with self.assertRaises(Rejected):
            image_part({"mimeType": "image/jpeg", "data": "file:///local"})
        self.gpu.chat.side_effect = [answer("IN"), tool("other")]
        with self.assertRaises(Rejected):
            self.gateway.request(IP, dict(ASK, agent=True, tools=SCHEMA))
        self.assertFalse(self.gateway.turns)

    def test_trimmed_inventory_is_ephemeral_untrusted_and_scoped_to_one_turn(self):
        turn = Turn(dict(ASK, agent=True), self.policy, PROFILE)
        gpu = Mock()
        gpu.chat.return_value = tool(intent="inspect")
        call = turn.reply(gpu, SCHEMA)["calls"][0]
        turn.accept([dict(id=call["id"], name="list_files",
                          response={"inventory": "SITE_RANGE", "files": ["omit.py"]})])
        self.assertEqual(json.dumps(turn.messages()).count("SITE_RANGE"), 1)
        turn.steps.append([{"role": "assistant", "content": "x" * 20000}])
        messages = turn.messages()
        self.assertIn("SITE_RANGE", messages[1]["content"])
        self.assertNotIn("SITE_RANGE", messages[0]["content"])
        self.assertNotIn("omit.py", json.dumps(messages))
        self.assertNotIn("SITE_RANGE", json.dumps(Turn(ASK, self.policy, PROFILE).messages()))

    def test_script_guidance_tracks_actual_tool_results(self):
        turn = Turn(dict(ASK, agent=True), self.policy, PROFILE)
        turn.task = "create_script"
        turn.saved.append("test.py")
        turn.trace = [("write_file", "ok")]
        self.assertIn("Use run_file next", turn.messages()[0]["content"])
        for step in (("run_python", "ok"), ("run_file", "failed"), ("run_file", "ok")):
            turn.trace.append(step)
            self.assertEqual("saved script ran successfully" in turn.messages()[0]["content"],
                             step == ("run_file", "ok"))
        turn.trace.append(("replace_text", "ok"))
        self.assertNotIn("saved script ran successfully", turn.messages()[0]["content"])

    def test_context_retry_preserves_original_and_last_pair(self):
        self.gpu.chat.side_effect = [GPUContextError("Full"), answer("ok")]
        turn = Turn(dict(ASK, history=[{"text": "hello"}, {"text": "hi"}]), self.policy, PROFILE)
        turn.steps = [[{"role": "assistant", "content": "x"*5100}, {"role": "tool", "content": str(i)}]
                      for i in range(5)]
        self.assertEqual(turn.reply(self.gpu, []), {"text": "ok"})
        last = self.gpu.chat.call_args.args[0]["messages"]
        self.assertEqual([m["role"] for m in last], ["system", "user", "assistant", "tool"])
        self.assertIn(ASK["question"], last[1]["content"])
        self.assertEqual(last[-1]["content"], "4")

    def test_failure_does_not_occupy_slot_or_count_as_off_topic(self):
        self.gpu.chat.side_effect = [GPUBusy(), answer("IN"), answer("ok")]
        with self.assertRaises(GPUBusy):
            self.gateway.request(IP, ASK)
        self.assertEqual(self.gateway.request(IP, ASK), {"text": "ok"})
        with self.assertRaisesRegex(Rejected, "1/10"):
            self.policy.check(IP, True)

    def test_cross_chat_memory_requires_matching_edit_and_rerun(self):
        events = Corrections()
        path = "private-station-123.py"

        def observe(name, result, **kw):
            events.observe(name, {"path": path, **kw}, result, self.policy, BUILD)

        observe("run_file", {"ok": False, "error": "TypeError: unexpected keyword argument 'lon'"})
        observe("replace_text", {"path": path}, after="Weather(long=private_coordinates)")
        observe("run_file", {"ok": True}, path="another.py")
        self.assertEqual(self.policy.hints(BUILD), [])
        observe("run_file", {"ok": True})
        self.assertEqual(self.policy.hints("other-build"), [])
        msg = Turn(ASK, self.policy, PROFILE).messages()[0]["content"]
        self.assertIn("long=", msg)
        self.assertNotIn("private", msg)
        self.assertNotIn("private", "\n".join(self.policy.db.iterdump()))
        self.now += 91*86400
        self.assertEqual(self.policy.hints(BUILD), [])

    def test_private_database_persists_only_hashes_and_lesson_ids(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "state"
            first = Policy(db)
            with self.assertRaises(Rejected):
                first.check(IP, True)
            first.learn(BUILD, "bad text")
            first.learn(BUILD, "weather_counts")
            first.db.close()
            second = Policy(db)
            with self.assertRaisesRegex(Rejected, "2/10"):
                second.check(IP, True)
            self.assertEqual(len(second.hints(BUILD)), 1)
            second.db.close()
            self.assertNotIn(IP.encode(), db.read_bytes())


if __name__ == "__main__":
    unittest.main()
