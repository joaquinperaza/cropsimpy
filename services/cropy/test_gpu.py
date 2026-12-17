"""Exercise the lifecycle without touching a GPU or a Docker daemon."""
import errno
import json
import subprocess
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

import gpu


class AdmissionTests(unittest.TestCase):
    def test_every_cold_start_requires_known_free_capacity(self):
        for processes, sample in (("176", "24112, 0"), ("", "23551, 0"), ("", "24112, 2")):
            with self.subTest(processes=processes, sample=sample), patch.object(
                subprocess, "check_output", side_effect=[processes, sample]
            ), self.assertRaises(gpu.GPUBusy):
                gpu._check_gpu(23552)
        for error in (OSError(), "N/A", "23552, N/A"):
            with self.subTest(error=error), patch.object(
                subprocess, "check_output", side_effect=["", error]
            ), self.assertRaises(gpu.GPUError):
                gpu._check_gpu(23552)
        with patch.object(subprocess, "check_output", side_effect=["", "23552, 0"]):
            gpu._check_gpu(23552)

    def test_second_gateway_cannot_race_first(self):
        with patch.object(gpu.socket, "socket") as new, self.assertRaises(gpu.GPUBusy):
            new.return_value.bind.side_effect = OSError(errno.EADDRINUSE, "in use")
            gpu._reserve()
        new.return_value.close.assert_called_once()

    def test_private_transport_does_not_put_prompt_in_command_or_diagnostics(self):
        with patch.object(subprocess, "run") as run:
            run.return_value.stdout = b'{"error":{"message":"context exceeded (private)"}}'
            with self.assertRaises(gpu.GPUContextError) as caught:
                gpu._api("/v1/chat/completions", "/tmp/test.sock", 2, {"prompt": "private"})
            self.assertNotIn("private", str(caught.exception))
            command = run.call_args.args[0]
            self.assertNotIn("private", str(command))
            self.assertEqual(command[command.index("--unix-socket") + 1], "/tmp/test.sock")
            self.assertEqual(json.loads(run.call_args.kwargs["input"]), {"prompt": "private"})
            run.side_effect = subprocess.TimeoutExpired(command, 5)
            self.assertRaises(gpu.GPUError, gpu._api, "/health", "/tmp/test.sock", 2)


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        def mock(target):
            p = patch(target)
            self.addCleanup(p.stop)
            return p.start()

        self.check = mock("gpu._check_gpu")
        self.reserve = mock("gpu._reserve")
        self.api = mock("gpu._api")
        self.popen = mock("gpu.subprocess.Popen")
        self.popen.return_value.poll.return_value = None
        self.model = gpu.GPU()
        self.addCleanup(self.model.close)
        self.chat = self.model.chat
        self.reply = {"choices": [{"message": {"content": "hola"}}]}
        self.api.side_effect = self.answer
        self.model._closed.wait = MagicMock(side_effect=lambda seconds: self.model._closed.is_set())

    def answer(self, path, *_):
        return {"status": "ok"} if path == "/health" else self.reply

    def test_failed_preflight_releases_reservation_and_blocks_start(self):
        self.check.side_effect = gpu.GPUBusy("not enough memory")
        self.assertRaises(gpu.GPUBusy, self.chat, {})
        self.reserve.return_value.close.assert_called_once()
        self.assertEqual(self.model.status()["state"], "cold")
        self.popen.assert_not_called()

    def test_early_exit_during_warmup_does_not_send_a_request(self):
        self.popen.return_value.poll.return_value = 1
        self.assertRaises(gpu.GPUError, self.chat, {})
        self.popen.return_value.stdin.close.assert_called_once()
        self.api.assert_not_called()
        self.assertEqual(self.model.status()["state"], "cold")

    def test_config_and_warm_reuse(self):
        self.assertEqual(self.model.status()["idle_seconds"], 30)
        self.assertEqual(self.chat({"model": "another", "stream": True}), self.reply)
        self.assertEqual(self.model.status()["state"], "ready")
        self.assertEqual(self.chat({}), self.reply)
        self.check.assert_called_once_with(23552)
        self.popen.assert_called_once()
        launch = self.popen.call_args.args[0]
        self.assertEqual(launch[:2], ["sh", "-c"])
        self.assertEqual(launch[4], "/srv/ml-data/cropy/gemma")
        self.assertEqual(launch[-1], "llama-server")
        self.assertIn("--ctx-size 16384 --parallel 1", launch[2])
        self.assertIn('--mmproj "$1/model.mmproj"', launch[2])
        self.assertIn("--reasoning on --reasoning-budget 512 --reasoning-format deepseek", launch[2])
        address = launch[-2]
        self.assertRegex(address, r"^/tmp/cropy-[0-9a-f]{32}\.sock$")
        for call in self.api.call_args_list[1:]:
            path, socket, _, payload = call.args
            self.assertEqual(path, "/v1/chat/completions")
            self.assertEqual(socket, address)
            self.assertFalse(payload["stream"])
            self.assertEqual(payload["model"], "gemma")
            self.assertFalse(payload["chat_template_kwargs"]["enable_thinking"])
        self.model.close()
        self.model.close()
        self.assertEqual(self.model.status()["state"], "closed")
        self.assertRaises(gpu.GPUError, self.chat, {})
        self.popen.return_value.stdin.close.assert_called_once()
        self.reserve.return_value.close.assert_called_once()

    def test_classifier_keeps_its_six_token_limit(self):
        self.chat({"temperature": 0, "max_tokens": 6})
        payload = self.api.call_args.args[-1]
        self.assertEqual(payload["max_tokens"], 6)
        self.assertEqual(payload["temperature"], 0)
        self.assertFalse(payload["chat_template_kwargs"]["enable_thinking"])

    def test_reasoning_budget_and_response_boundary(self):
        self.reply["choices"] = [
            {"message": {"content": "hola", "reasoning_content": "private"}},
            {"message": {"tool_calls": [{"id": "lookup"}], "reasoning": "private"}},
        ]
        source = {"max_tokens": 4608, "temperature": 0.1, "tools": [{"type": "function"}]}
        result = self.chat(source)
        payload = self.api.call_args.args[-1]
        self.assertEqual(source["max_tokens"], 4608)
        self.assertEqual(payload["max_tokens"], 5208)
        self.assertEqual(payload["tools"], source["tools"])
        self.assertEqual(payload["temperature"], 0.7)
        self.assertEqual(payload["top_p"], 0.95)
        self.assertEqual(payload["top_k"], 64)
        self.assertEqual(payload["seed"], 1226)
        self.assertTrue(payload["chat_template_kwargs"]["enable_thinking"])
        self.assertEqual(result["choices"], [
            {"message": {"content": "hola"}},
            {"message": {"tool_calls": [{"id": "lookup"}]}},
        ])

    def test_dead_process_is_never_reused(self):
        self.chat({})
        self.popen.return_value.poll.return_value = 1
        self.check.side_effect = gpu.GPUBusy()
        self.assertRaises(gpu.GPUBusy, self.chat, {})
        self.assertEqual(self.check.call_count, 2)
        self.popen.assert_called_once()

    def test_request_timeout_stops_server_and_rechecks_before_retry(self):
        self.chat({})
        self.api.side_effect = gpu.GPUError("timeout")
        self.assertRaises(gpu.GPUError, self.chat, {})
        self.assertEqual(self.model.status()["state"], "cold")
        self.popen.return_value.stdin.close.assert_called_once()
        self.api.side_effect = self.answer
        self.chat({})
        self.assertEqual(self.check.call_count, 2)
        self.assertEqual(self.popen.call_count, 2)
        self.assertNotEqual(*[call.args[0][-2] for call in self.popen.call_args_list])

    def test_recoverable_overflow_rearms_idle_timer(self):
        self.chat({})
        timer = self.model._timer
        self.api.side_effect = gpu.GPUContextError()
        self.assertRaises(gpu.GPUContextError, self.chat, {})
        self.assertEqual(self.model.status()["state"], "ready")
        self.assertTrue(timer.finished.is_set())
        self.assertIsNot(timer, self.model._timer)
        self.popen.return_value.stdin.close.assert_not_called()

    def test_close_interrupts_generation_and_never_restarts_timer(self):
        self.chat({})
        def interrupted(*_):
            self.model.close()
            raise gpu.GPUError("closed")

        self.api.side_effect = interrupted
        with self.assertRaises(gpu.GPUError):
            self.chat({})
        self.assertIsNone(self.model._timer)
        self.assertEqual(self.model.status()["state"], "closed")
        self.popen.return_value.stdin.close.assert_called_once()

    def test_unavailable_timer_does_not_leave_weights_resident(self):
        with patch.object(threading.Timer, "start", side_effect=RuntimeError()):
            self.assertEqual(self.chat({}), self.reply)
        self.assertEqual(self.model.status()["state"], "cold")
        self.popen.return_value.stdin.close.assert_called_once()
        self.reserve.return_value.close.assert_called_once()

    def test_no_idle_shutdown_during_inference_or_overlap(self):
        entered, resume = threading.Event(), threading.Event()
        self.model.idle_seconds = 0.08
        self.chat({})

        def generate(*_):
            entered.set()
            resume.wait(2)
            return self.reply

        self.api.side_effect = generate
        thread = threading.Thread(target=self.chat, args=({},))
        thread.start()
        try:
            self.assertTrue(entered.wait(1))
            self.assertEqual(self.model.status()["state"], "busy")
            self.assertRaises(gpu.GPUBusy, self.chat, {})
            time.sleep(0.12)
            self.popen.return_value.stdin.close.assert_not_called()
        finally:
            resume.set()
            thread.join(1)
        self.assertEqual(self.model.status()["state"], "ready")
        self.model._timer.join(1)
        self.assertEqual(self.model.status()["state"], "cold")
        self.popen.return_value.stdin.close.assert_called_once()
        self.reserve.return_value.close.assert_called_once()
        self.api.side_effect = self.answer
        self.chat({})
        self.assertEqual(self.check.call_count, 2)


if __name__ == "__main__":
    unittest.main()
