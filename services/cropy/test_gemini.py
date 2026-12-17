"""Offline checks for the private transport and Gemini's serialized tool protocol."""
import json
import threading
import unittest
from unittest.mock import Mock, patch

from gemini import DEFAULT_MODEL, REPLY_LIMIT, Gemini, GeminiQuota, _retry_after
from gpu import GPUBusy, GPUContextError, GPUError

KEY = "test-credential-alpha"
SECOND = "test-credential-bravo"
BODY = {"messages": [{"role": "system", "content": "Server instructions."},
                     {"role": "user", "content": "How much rain?"}], "max_tokens": 2000}


def reply(status=200, *, parts=None, raw=None, reason="STOP", retry=None):
    response = Mock(status=status)
    response.getheader.return_value = retry
    if raw is None:
        raw = json.dumps({"candidates": [{"finishReason": reason, "content": {
            "role": "model", "parts": parts if parts is not None else [{"text": "12 mm"}]}}]}).encode()
    response.read.return_value = raw
    return response


class TestGemini(unittest.TestCase):
    def setUp(self):
        patcher = patch("gemini.HTTPConnection")
        self.connection = patcher.start()
        self.addCleanup(patcher.stop)
        self.http = self.connection.return_value
        self.http.getresponse.return_value = reply()
        self.client = Gemini([KEY])
        self.addCleanup(self.client.close)

    def posted(self):
        return json.loads(self.http.request.call_args.args[2])

    def used(self):
        return [args[3]["x-goog-api-key"] for args, _ in self.http.request.call_args_list]

    def test_chat_sends_server_only_header_and_inline_images(self):
        body = dict(BODY, response_format={"type": "json_object"})
        body["messages"] = [*BODY["messages"], {"role": "assistant", "content": "12 mm"},
                            {"role": "user", "content": [
                                {"type": "image_url", "image_url": {"url": "data:image/png;base64,abc="}},
                                {"type": "text", "text": "Check this chart."}]}]
        self.http.getresponse.return_value = reply(parts=[
            {"thought": True, "text": "hidden"}, {"text": '{"text":"ok"}'},
        ])
        choice = self.client.chat(body)["choices"][0]
        self.assertEqual(choice["message"], {"content": '{"text":"ok"}'})
        method, endpoint, payload, headers = self.http.request.call_args.args
        self.assertEqual((method, endpoint), ("POST", f"/v1beta/models/{DEFAULT_MODEL}:generateContent"))
        self.assertEqual(headers["x-goog-api-key"], KEY)
        self.assertNotIn(KEY.encode(), payload)
        posted = self.posted()
        self.assertEqual(posted["systemInstruction"]["parts"], [{"text": "Server instructions."}])
        self.assertEqual([m["role"] for m in posted["contents"]], ["user", "model", "user"])
        self.assertEqual(posted["contents"][-1]["parts"][0],
                         {"inlineData": {"mimeType": "image/png", "data": "abc="}})
        config = posted["generationConfig"]
        self.assertEqual(config["responseMimeType"], "application/json")
        self.assertEqual(config["responseJsonSchema"]["required"], ["text"])
        self.assertIn("edit", config["responseJsonSchema"]["properties"])

    def test_parallel_tools_preserve_signed_parts_and_pair_provider_ids(self):
        tools = [{"type": "function", "function": {
            "name": name, "description": name, "parameters": {"type": "object", "properties": {}}}}
            for name in ("list_files", "search_sdk")]
        parts = [{"text": "Looking up the data.", "thoughtSignature": "opaque-a"},
                 {"functionCall": {"name": "list_files", "id": "google-id", "args": {}},
                  "thoughtSignature": "opaque-b"},
                 {"functionCall": {"name": "search_sdk", "args": {"query": "Weather"}}}]
        self.http.getresponse.side_effect = [reply(parts=parts), reply()]
        answer = self.client.chat(dict(BODY, tools=tools))["choices"][0]["message"]
        self.assertEqual(answer["gemini_parts"], parts)
        self.assertNotIn("opaque", str(answer["tool_calls"]))
        decl = self.posted()["tools"][0]["functionDeclarations"]
        self.assertEqual(decl[0]["parametersJsonSchema"], tools[0]["function"]["parameters"])
        self.assertNotIn("parameters", decl[0])
        calls = [dict(c, id="private-" + str(i)) for i, c in enumerate(answer["tool_calls"])]
        history = [*BODY["messages"], {"role": "assistant", "tool_calls": calls,
                                      "gemini_parts": answer["gemini_parts"], "content": ""}]
        history.extend({"role": "tool", "tool_call_id": c["id"], "content": json.dumps({"i": i})}
                       for i, c in enumerate(calls))
        self.client.chat(dict(BODY, messages=history, tools=tools))
        sent = self.posted()["contents"]
        self.assertEqual(sent[-2], {"role": "model", "parts": parts})
        self.assertEqual(sent[-1], {"role": "user", "parts": [
            {"functionResponse": {"name": "list_files", "id": "google-id", "response": {"i": 0}}},
            {"functionResponse": {"name": "search_sdk", "response": {"i": 1}}},
        ]})
        self.assertNotIn("private-", str(sent))

    def test_classification_and_custom_model(self):
        client = Gemini(KEY, model="gemini-2.5-flash", host="private-proxy", port=8085)
        client.chat(dict(BODY, max_tokens=6))
        self.assertEqual(self.connection.call_args.args, ("private-proxy", 8085))
        self.assertIn("gemini-2.5-flash:", self.http.request.call_args.args[1])
        config = self.posted()["generationConfig"]
        self.assertEqual(config["thinkingConfig"], {"thinkingBudget": 0})
        self.assertNotIn("responseMimeType", config)
        for model in ("../other", "gemini-test?key=value", "gemini-test/xyz"):
            with self.assertRaises(ValueError):
                Gemini([KEY], model=model)

    def test_429_fails_over_once_and_suspends_the_key_for_retry_after(self):
        client = Gemini(f" {KEY}\n{KEY}\r\n\n{SECOND}\n")
        self.http.getresponse.side_effect = [reply(429, retry="45"), reply(), reply(), reply()]
        with patch("gemini.time.monotonic", return_value=100) as now:
            self.assertEqual(client.chat(BODY)["choices"][0]["message"]["content"], "12 mm")
            now.return_value = 144
            client.chat(BODY)
            now.return_value = 145
            client.chat(BODY)
        self.assertEqual(self.used(), [KEY, SECOND, SECOND, KEY])

    def test_all_keys_cooling_down_returns_earliest_retry_without_request(self):
        client = Gemini([KEY, SECOND, KEY])
        raw = b'{"error":{"details":[{"retryDelay":"12.5s"}]}}'
        self.http.getresponse.side_effect = [reply(429, retry="30"), reply(429, raw=raw), reply()]
        with patch("gemini.time.monotonic", return_value=500) as now:
            for age, delay in ((0, 13), (10, 3)):
                now.return_value = 500 + age
                with self.assertRaises(GeminiQuota) as caught:
                    client.chat(BODY)
                self.assertEqual(caught.exception.retry, delay)
                self.assertNotIn(KEY, str(caught.exception))
                self.assertNotIn(SECOND, str(caught.exception))
            self.assertEqual(self.used(), [KEY, SECOND])
            now.return_value = 513
            client.chat(BODY)
        self.assertEqual(self.used(), [KEY, SECOND, SECOND])
        self.assertEqual(_retry_after(None, b"invalid"), 60)
        with patch("gemini.time.time", return_value=100):
            self.assertEqual(_retry_after("Thu, 01 Jan 1970 00:02:00 GMT", raw), 20)

    def test_invalid_credentials_fall_back_and_remain_paused(self):
        invalid = b'{"error":{"details":[{"reason":"API_KEY_INVALID"}]}}'
        leak = b'{"error":{"message":"Your API key was reported as leaked."}}'
        for status, raw in ((400, invalid), (403, leak), (403, invalid), (401, b"")):
            with self.subTest(status=status, raw=raw):
                client = Gemini([KEY, SECOND])
                self.http.reset_mock()
                self.http.getresponse.side_effect = [reply(status, raw=raw), reply(), reply(), reply()]
                with patch("gemini.time.monotonic", return_value=100) as clock:
                    client.chat(BODY)
                    clock.return_value += 3599
                    client.chat(BODY)
                    clock.return_value += 1
                    client.chat(BODY)
                self.assertEqual(self.used(), [KEY, SECOND, SECOND, KEY])

    def test_service_restrictions_and_noncredential_errors_never_fall_back(self):
        for status, message in ((403, "User location is not supported."),
                                (403, "Terms of Service violation."),
                                (403, "Free tier unavailable for this project."),
                                (403, "Safety policy violation."),
                                (400, "Invalid API key without structured reason")):
            with self.subTest(status=status, message=message):
                self.http.reset_mock()
                client = Gemini([KEY, SECOND])
                raw = json.dumps({"error": {"message": message}}).encode()
                self.http.getresponse.side_effect = [reply(status, raw=raw), reply()]
                with self.assertRaises(GPUError) as caught:
                    client.chat(BODY)
                self.assertNotIn(message, str(caught.exception))
                self.assertEqual(self.used(), [KEY])

    def test_auth_failure_is_not_quota_and_mixed_keys_only_count_healthy_projects(self):
        client = Gemini([KEY, SECOND])
        self.http.getresponse.side_effect = [reply(401, raw=KEY.encode()), reply(401, raw=SECOND.encode())]
        for _ in range(2):
            with self.assertRaisesRegex(GPUError, "authenticate") as caught:
                client.chat(BODY)
            self.assertNotIsInstance(caught.exception, GeminiQuota)
            self.assertNotIn(KEY, str(caught.exception))
            self.assertNotIn(SECOND, str(caught.exception))
        self.assertEqual(self.used(), [KEY, SECOND])
        client = Gemini([KEY, SECOND])
        self.http.getresponse.side_effect = [reply(429, retry="20"), reply(401)]
        with self.assertRaises(GeminiQuota) as caught:
            client.chat(BODY)
        self.assertEqual(caught.exception.retry, 20)

    def test_nonquota_errors_do_not_rotate_or_leak_details(self):
        client = Gemini([KEY, SECOND])
        attempts = [reply(status, raw=KEY.encode()) for status in (302, 400, 403, 500, 503)]
        attempts.extend([reply(raw=b"not JSON"), reply(reason="SAFETY"), reply(raw=b"x"*(REPLY_LIMIT + 1)),
                         reply(parts=[{"text": KEY}]), OSError(KEY), reply(parts=[])])
        self.http.getresponse.side_effect = attempts
        for _ in attempts:
            with self.assertRaises(GPUError) as raised:
                client.chat(BODY)
            self.assertNotIn(KEY, str(raised.exception))
        self.assertEqual(self.used(), [KEY] * len(attempts))
        self.assertNotIn(KEY, str(client.status()))
        self.assertEqual(self.http.close.call_count, len(attempts))

    def test_missing_keys_or_external_image_never_starts_request(self):
        empty = Gemini(" \r\n\n")
        self.assertEqual(empty.status()["state"], "unconfigured")
        with self.assertRaisesRegex(GPUError, "not configured"):
            empty.chat(BODY)
        external = dict(BODY, messages=[{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": "https://example.invalid/file"}}]}])
        with self.assertRaises(GPUError):
            self.client.chat(external)
        self.connection.assert_not_called()

    def test_truncation_never_executes_a_partial_call(self):
        self.http.getresponse.side_effect = [reply(reason="MAX_TOKENS", parts=[
            {"functionCall": {"name": "write_file", "args": {}}}]), reply(413)]
        choice = self.client.chat(BODY)["choices"][0]
        self.assertEqual(choice, {"finish_reason": "length", "message": {}})
        with self.assertRaises(GPUContextError):
            self.client.chat(BODY)

    def test_deadline_covers_all_credentials(self):
        client = Gemini([KEY, SECOND], timeout=1)
        with patch("gemini.time.monotonic", return_value=10) as now:
            def slow():
                now.return_value += 2
                return reply(429, retry="10")

            self.http.getresponse.side_effect = slow
            with self.assertRaisesRegex(GPUError, "timed out"):
                client.chat(BODY)
        self.assertEqual(self.used(), [KEY])

    def test_cancellation_interrupts_the_active_socket_and_keeps_next_turn_usable(self):
        waiting, interrupted = threading.Event(), threading.Event()
        failures = []

        def block():
            waiting.set()
            interrupted.wait(3)
            raise OSError("closed")

        def run():
            try:
                self.client.chat(BODY)
            except GPUError as exc:
                failures.append(exc)

        self.http.getresponse.side_effect = block
        self.http.sock.shutdown.side_effect = lambda how: interrupted.set()
        worker = threading.Thread(target=run)
        worker.start()
        self.assertTrue(waiting.wait(1))
        self.assertEqual(self.client.status()["state"], "busy")
        with self.assertRaises(GPUBusy):
            self.client.chat(BODY)
        self.client.cancel()
        worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertTrue(interrupted.is_set())
        self.assertEqual(len(failures), 1)
        self.assertEqual(self.client.status()["state"], "ready")
        self.http.getresponse.side_effect = None
        self.client.chat(BODY)
        self.client.close()
        self.assertEqual(self.client.status()["state"], "closed")
        with self.assertRaises(GPUError):
            self.client.chat(BODY)
