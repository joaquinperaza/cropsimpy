"""Exercise the real ADK Runner offline, replacing only Gemini's HTTP POST."""
from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
import io
import json
import logging
import unittest
from unittest.mock import Mock

from gemini import GeminiQuota
from gpu import GPUError
from policy import Policy, Rejected
from server import Gateway
from turn import Turn

HAS_ADK = find_spec("google") is not None and find_spec("google.adk") is not None
if HAS_ADK:
    from adk_agent import AdkGemini, HostedAgent

KEY, SECOND = "test-credential-alpha", "test-credential-bravo"
ASK = {"build": "adk-test", "question": "Compare the rainfall files."}
SCHEMAS = {
    name: {"type": "function", "function": {
        "name": name, "description": name.replace("_", " "),
        "parameters": {"type": "object", "required": ["path"],
                       "properties": {field: {"type": "string"} for field in fields}},
    }} for name, fields in (("read_file", ["path", "intent"]), ("write_file", ["path", "content"]))
}
PROFILE = {"agent": "Use IDE tools.", "chat": "Explain the chart.", "initial": SCHEMAS, "tools": SCHEMAS}


def generated(*parts, reason="STOP"):
    parts = [{"text": p} if isinstance(p, str) else p for p in parts]
    candidate = {"finishReason": reason, "content": {"role": "model", "parts": parts}}
    return 200, None, json.dumps({"candidates": [candidate]}).encode()


def resume(reply, tools, *values):
    results = [{"id": c["id"], "name": c["name"], "response": value}
               for c, value in zip(reply["calls"], values, strict=True)]
    return {"continuation": reply["continuation"], "tools": tools, "results": results}


@unittest.skipUnless(HAS_ADK, "Requires the Cropy API's google-adk dependency")
class TestAdkAgent(unittest.TestCase):
    def setUp(self):
        self.client = AdkGemini([KEY, SECOND])
        self.addCleanup(self.client.close)
        self.client._post = Mock()
        self.policy = Policy()
        self.addCleanup(self.policy.db.close)
        self.gateway = Gateway(self.client, self.policy, PROFILE, public=True)

    def request(self, body, session="one"):
        return self.gateway.request("192.0.2.1", body, session=session)

    def sent(self, index=-1):
        return json.loads(self.client._post.call_args_list[index].args[1])

    def test_choose_once_from_gate_and_pin_signed_turn(self):
        client = HostedAgent([KEY], "gemini-3.5-flash-lite", "gemini-3.8-flash")
        self.addCleanup(client.close)
        gateway = Gateway(client, self.policy, PROFILE, public=True)
        def gate(**fields):
            return generated(json.dumps(dict(scope="IN", **fields)))
        client.primary._post = Mock(side_effect=[
            gate(full_series=True, plot=True, threshold=True), gate(advanced=False), generated("Simple")])
        call = {"functionCall": {"name": "read_file", "args": {"path": "a.csv", "intent": "inspect"}},
                "thoughtSignature": "signed"}
        client.advanced._post = Mock(side_effect=[generated(call), generated("Complete")])
        ask = dict(ASK, agent=True, tools=["read_file"])
        first = gateway.request("192.0.2.1", ask, session="one")
        response = gateway.request("192.0.2.1", resume(first, [], {"content": "data"}), session="one")
        self.assertEqual(response, {"text": "Complete"})
        self.assertEqual(client.primary._post.call_count, 1)
        self.assertEqual(client.advanced._post.call_count, 2)
        request = json.loads(client.advanced._post.call_args_list[0].args[1])
        self.assertEqual(request["toolConfig"]["functionCallingConfig"]["mode"], "VALIDATED")
        self.assertEqual(request["generationConfig"]["thinkingConfig"]["thinkingLevel"], "LOW")
        rules = request["systemInstruction"]["parts"][0]["text"]
        self.assertIn("every available year", rules)
        self.assertIn("unattained", rules)
        self.assertIn("requested plot", rules)
        self.assertEqual(gateway.request("192.0.2.1", ask, session="one"), {"text": "Simple"})
        self.assertEqual(client.primary._post.call_count, 3)
        self.assertEqual(client.advanced._post.call_count, 2)
        with self.assertRaises(Rejected):
            gateway.request("192.0.2.1", dict(ask, advanced=True), session="one")

    def test_completed_analysis_is_not_immediately_repeated(self):
        run = {"function": {"name": "run_file", "description": "Run a saved script",
                            "parameters": {"type": "object", "properties": {"path": {"type": "string"}}}}}
        profile = dict(PROFILE, tools=dict(SCHEMAS, run_file=run))
        turn = Turn(dict(ASK, agent=True), self.policy, profile)
        turn.task = "create_script"
        execute = {"functionCall": {"name": "run_file", "args": {"path": "analysis.py"}}}
        self.client._post.side_effect = [generated(execute), generated("Result")]
        first = turn.reply(self.client, ["run_file", "write_file"])
        original, = first["calls"]
        turn.accept([{"name": "run_file", "id": original["id"], "response": {"ok": True, "output": "1"}}])
        self.assertEqual(turn.reply(self.client, ["run_file", "write_file"]), {"text": "Result"})
        self.assertEqual([f["name"] for f in self.sent()["tools"][0]["functionDeclarations"]], ["write_file"])

    def test_chat_preserves_history_image_and_response_schema(self):
        # A 1x1 PNG with both '/' and '+' exercises GenAI's URL-safe base64 conversion.
        png = {"mimeType": "image/png", "data": (
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII=")}
        text = '{"text":"12 mm"}'
        self.client._post.side_effect = [generated("IN"), generated({"thought": True, "text": "hidden"}, text)]
        reply = self.request(dict(ASK, images=[png], history=[{"text": "Which station?"}, {"text": "Unión."}]))
        self.assertEqual(reply, {"text": text})
        self.assertEqual(self.client.status()["runtime"], "google-adk")
        self.assertEqual(self.client._post.call_count, 2)
        self.assertNotIn(png["data"], str(self.sent(0)))
        sent = self.sent()
        self.assertNotIn("tools", sent)
        self.assertIn(PROFILE["chat"], sent["systemInstruction"]["parts"][0]["text"])
        self.assertEqual(sent["generationConfig"]["responseMimeType"], "application/json")
        self.assertEqual(sent["generationConfig"]["responseJsonSchema"]["required"], ["text"])
        self.assertEqual(sent["contents"][:2], [
            {"role": "user", "parts": [{"text": "Which station?"}]},
            {"role": "model", "parts": [{"text": "Unión."}]},
        ])
        message = sent["contents"][2]
        self.assertEqual(message["role"], "user")
        self.assertEqual(message["parts"][0], {"inlineData": png})
        self.assertIn(ASK["question"], message["parts"][1]["text"])

    def test_parallel_calls_restore_exact_signed_parts_and_ids_across_rounds(self):
        # Same tool twice, distinct arguments, and no provider ID on the second call.
        reads = [{"text": "Comparing.", "thoughtSignature": "opaque-text"},
                 {"thoughtSignature": "opaque-first", "functionCall": {
                     "name": "read_file", "id": "provider-A", "args": {"path": "a.csv", "intent": "edit"}}},
                 {"functionCall": {"name": "read_file", "args": {"path": "b.csv"}}}]
        write = {"thoughtSignature": "opaque-next", "functionCall": {
            "name": "write_file", "id": "provider-B", "args": {"path": "diff.csv", "content": "7"}}}
        self.client._post.side_effect = [generated("IN"), generated(*reads), generated(write), generated("Done.")]
        first = self.request(dict(ASK, agent=True, tools=["read_file"], chat="a"*32))
        self.assertEqual(self.client._post.call_count, 2)
        self.assertEqual(self.sent()["tools"][0]["functionDeclarations"], [{
            "name": "read_file", "description": "read file",
            "parametersJsonSchema": SCHEMAS["read_file"]["function"]["parameters"],
        }])
        a, b = {"content": "private A"}, {"content": "private B"}
        results = resume(first, ["write_file"], a, b)
        with self.assertRaises(Rejected):
            self.request(dict(results, results=results["results"][::-1]))
        self.assertEqual(self.client._post.call_count, 2)
        second = self.request(results)
        self.assertEqual(self.client._post.call_count, 3)
        ids = set()
        for reply, parts in ((first, reads[1:]), (second, [write])):
            self.assertEqual(set(reply), {"continuation", "calls"})
            for call, part in zip(reply["calls"], parts, strict=True):
                fn = part["functionCall"]
                self.assertEqual(call, {"id": call["id"], "name": fn["name"], "args": fn["args"]})
                self.assertNotIn(call["id"], ids)
                ids.add(call["id"])
            for private in ("opaque-", "provider-", "private "):
                self.assertNotIn(private, json.dumps(reply))
        saved = {"ok": True, "path": "diff.csv"}
        self.assertEqual(self.request(resume(second, [], saved)), {"text": "Done."})
        self.assertEqual(self.client._post.call_count, 4)
        expected = [
            {"role": "model", "parts": reads},
            {"role": "user", "parts": [
                {"functionResponse": {"name": "read_file", "id": "provider-A", "response": a}},
                {"functionResponse": {"name": "read_file", "response": b}},
            ]},
            {"role": "model", "parts": [write]},
            {"role": "user", "parts": [
                {"functionResponse": {"name": "write_file", "id": "provider-B", "response": saved}}]},
        ]
        self.assertEqual(self.sent(2)["contents"][1:], expected[:2])
        self.assertEqual(self.sent(3)["contents"][1:], expected)
        self.assertNotIn("tools", self.sent(3))
        for ident in ids:
            self.assertNotIn(ident, str(self.sent(3)))
        database = "\n".join(self.policy.db.iterdump())
        self.assertIn("Done.", database)
        for private in ("opaque-", "provider-", "private ", "diff.csv"):
            self.assertNotIn(private, database)

    def test_removed_tool_retries_once_from_last_accepted_result(self):
        read = {"functionCall": {"name": "read_file", "args": {"path": "a.csv", "intent": "edit"}},
                "thoughtSignature": "signed"}
        stale = {"functionCall": {"name": "read_file", "args": {"path": "discarded.csv"}}}
        write = {"functionCall": {"name": "write_file", "args": {"path": "ok.csv", "content": "7"}}}
        self.client._post.side_effect = [generated("IN"), generated(read), generated(stale), generated(write)]
        first = self.request(dict(ASK, agent=True, tools=["read_file"]))
        reply = self.request(resume(first, ["write_file"], {"content": "7"}))
        call, = reply["calls"]
        self.assertEqual(call["name"], "write_file")
        self.assertEqual(self.client._post.call_count, 4)
        before, after = self.sent(2), self.sent(3)
        self.assertEqual(before["contents"], after["contents"])
        self.assertEqual(after["contents"][-2]["parts"], [read])
        self.assertNotIn("discarded.csv", str(after))
        self.assertIn("unavailable tool", after["systemInstruction"]["parts"][0]["text"])
        self.assertEqual([f["name"] for f in after["tools"][0]["functionDeclarations"]], ["write_file"])

    def test_repeated_mixed_batch_never_dispatches_the_allowed_subset(self):
        turn = Turn(dict(ASK, agent=True), self.policy, PROFILE)
        mixed = generated({"functionCall": {"name": "write_file", "args": {
            "path": "must-not-run.csv", "content": "test", "intent": "edit"}}},
            {"functionCall": {"name": "read_file", "args": {"path": "withdrawn.csv"}}})
        self.client._post.side_effect = [mixed, mixed]
        with self.assertRaises(Rejected) as caught:
            turn.reply(self.client, ["write_file"])
        self.assertEqual(caught.exception.status, 422)
        self.assertEqual(self.client._post.call_count, 2)
        self.assertEqual(self.sent(0)["contents"], self.sent(1)["contents"])
        self.assertEqual((turn.calls, turn.pending, turn.steps, turn.task), (0, [], [], None))

    def test_partial_and_oversized_batches_never_become_ide_actions(self):
        write = {"functionCall": {"name": "write_file", "args": {"path": "out.csv", "content": "7"}}}
        self.client._post.side_effect = [generated(write, reason="MAX_TOKENS"), generated(*([write] * 6))]
        for _ in range(2):
            turn = Turn(dict(ASK, agent=True), self.policy, PROFILE)
            with self.assertRaises(Rejected) as caught:
                turn.reply(self.client, ["write_file"])
            self.assertEqual(caught.exception.status, 422)
            self.assertEqual((turn.calls, turn.pending, turn.steps), (0, [], []))
        self.assertEqual(self.client._post.call_count, 2)

    def test_interleaved_sessions_cannot_share_history_or_replay_a_continuation(self):
        read = {"functionCall": {"name": "read_file", "args": {"path": "secret.csv"}}}
        self.client._post.side_effect = [generated("IN"), generated(read), generated("IN"),
                                         generated('{"text":"Second answer."}'), generated("First answer.")]
        first = self.request(dict(ASK, agent=True, tools=["read_file"], context="private workspace"))
        continuation = resume(first, [], {"content": "private result"})
        with self.assertRaises(Rejected) as denied:
            self.request(continuation, session="two")
        self.assertEqual(denied.exception.status, 409)
        self.request(dict(ASK, question="Second question."), session="two")
        for private in ("private workspace", "secret.csv", "private result", ASK["question"]):
            self.assertNotIn(private, str(self.sent()))
        self.assertEqual(self.request(continuation), {"text": "First answer."})
        self.assertIn("private result", str(self.sent()))
        self.assertNotIn("Second question.", str(self.sent()))
        with self.assertRaises(Rejected):
            self.request(continuation)
        self.assertEqual(self.client._post.call_count, 5)
        self.assertFalse(self.gateway.turns)

    def test_quota_failover_reuses_payload_and_preserves_retry_after(self):
        self.client._post.side_effect = [(429, "300", b"{}"), generated('{"text":"12 mm"}'), (429, "60", b"{}")]
        reply = Turn(ASK, self.policy, PROFILE).reply(self.client, [])
        self.assertEqual(json.loads(reply["text"]), {"text": "12 mm"})
        self.assertEqual(self.sent(0), self.sent(1))
        for _ in range(2):
            with self.assertRaises(GeminiQuota) as caught:
                Turn(ASK, self.policy, PROFILE).reply(self.client, [])
            self.assertGreater(caught.exception.retry, 0)
            self.assertLessEqual(caught.exception.retry, 60)
        self.assertEqual([c.args[0] for c in self.client._post.call_args_list], [KEY, SECOND, SECOND])

    def test_errors_hide_provider_data_in_responses_and_logs(self):
        output = io.StringIO()
        handler = logging.StreamHandler(output)
        logging.getLogger().addHandler(handler)
        self.addCleanup(logging.getLogger().removeHandler, handler)
        secret = "private-provider-detail-" + KEY
        self.client._post.side_effect = [(503, None, secret.encode()), RuntimeError(secret)]
        with redirect_stdout(output), redirect_stderr(output):
            for _ in range(2):
                with self.assertRaises(GPUError) as caught:
                    Turn(ASK, self.policy, PROFILE).reply(self.client, [])
                self.assertNotIn("private-provider-detail", str(caught.exception))
                self.assertNotIn(KEY, str(caught.exception))
        self.assertEqual(self.client._post.call_count, 2)
        self.assertNotIn(KEY, output.getvalue())
        self.assertNotIn("private-provider-detail", output.getvalue())
        self.assertNotIn(ASK["question"], output.getvalue())
        self.assertEqual(self.client.status()["state"], "ready")
