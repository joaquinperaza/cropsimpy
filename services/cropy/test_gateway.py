"""Offline gateway checks. No Docker, account, network or GPU needed."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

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
