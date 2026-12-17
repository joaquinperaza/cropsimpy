"""Exercise the private GPU socket without touching Docker or hardware."""
import base64
import os
from pathlib import Path
import socket
import stat
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

from gpu import GPU, GPUBusy, GPUContextError, GPUError, GPUTransportError
from turn import image_part
import worker

BODY = {"messages": [{"role": "user", "content": "hola"}], "temperature": 0, "max_tokens": 6}
REPLY = {"choices": [{"message": {"content": "hola"}}]}


class WorkerTests(unittest.TestCase):
    def setUp(self):
        # Keep under the Unix path limit even on macOS.
        tmp = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(tmp.cleanup)
        self.path = str(Path(tmp.name) / "gpu.sock")
        self.gpu = MagicMock()
        self.gpu.status.return_value = {"state": "cold", "minimum_mib": 23552, "idle_seconds": 30}
        self.gpu.chat.return_value = REPLY
        with socket.socket(socket.AF_UNIX) as stale:
            stale.bind(self.path)
        self.server = worker.Worker(self.path, self.gpu)
        self.thread = threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True)
        self.thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.thread.join, 1)
        self.addCleanup(self.server.shutdown)
        self.client = worker.RemoteGPU(self.path)

    def test_socket_permissions_stale_recovery_and_live_protection(self):
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o660)
        self.assertEqual(os.stat(self.path).st_gid, os.stat(os.path.dirname(self.path)).st_gid)
        with self.assertRaises(RuntimeError):
            worker.Worker(self.path, self.gpu)
        self.assertEqual(self.client.status(), self.gpu.status.return_value)
        self.assertEqual(self.client.chat(BODY), REPLY)
        self.client.close()
        self.assertEqual(self.client.status()["state"], "cold")
        self.gpu.close.assert_not_called()
        self.gpu.cancel.assert_not_called()
        self.server.shutdown()
        self.server.server_close()
        self.assertFalse(os.path.lexists(self.path))
        Path(self.path).touch()
        with self.assertRaises(RuntimeError):
            worker.Worker(self.path, self.gpu)
        self.assertTrue(Path(self.path).is_file())

    def test_rpc_never_reflects_raw_errors(self):
        for error in (GPUBusy, GPUTransportError, GPUContextError, GPUError):
            self.gpu.chat.side_effect = error("private message")
            with self.assertRaises(error) as caught:
                self.client.chat(BODY)
            self.assertNotIn("private", str(caught.exception))
        self.gpu.chat.side_effect = RuntimeError("private unexpected error")
        with self.assertRaises(GPUError) as caught:
            self.client.chat(BODY)
        self.assertNotIn("private", str(caught.exception))

    def test_never_accepts_model_controls_or_remote_media(self):
        for invalid in ({"model": "/tmp/test"}, {"stream": True}, {"max_tokens": -1},
                        {"max_tokens": 4609}, {"grammar": "x"}, {"chat_template": "x"},
                        {"seed": 123}, {"top_p": 1}, {"top_k": 100}, {"temperature": 0.7},
                        {"chat_template_kwargs": {"enable_thinking": False}},
                        {"tools": [{"type": "function", "function": {
                           "name": "shell", "description": "", "parameters": {}}}]}):
            with self.subTest(invalid=invalid), self.assertRaises(GPUError):
                self.client.chat(dict(BODY, **invalid))
        for url in ("http://localhost", "file:///etc/passwd", "data:image/jpeg;base64,abcd"):
            part = {"type": "image_url", "image_url": {"url": url}}
            with self.assertRaises(GPUError):
                self.client.chat(dict(BODY, messages=[{"role": "user", "content": [part]}]))
        for op in ("stop", "close", "exec", "cancel"):
            with self.assertRaises(GPUError):
                self.client._call({"op": op})
        self.gpu.chat.assert_not_called()
        self.gpu.cancel.assert_not_called()
        png = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + (2).to_bytes(4, "big")*2
        part = image_part({"mimeType": "image/png", "data": base64.b64encode(png).decode()})
        self.assertEqual(self.client.chat(dict(BODY, messages=[{"role": "user", "content": [
            part, {"type": "text", "text": "qué ves?"}]}])), REPLY)

    def test_declared_payload_length_capped_before_body_read(self):
        with socket.socket(socket.AF_UNIX) as probe:
            probe.connect(self.path)
            probe.sendall((worker.REQUEST_LIMIT + 1).to_bytes(4, "big"))
            self.assertEqual(worker._receive(probe, 1000, 1), {"error": "error"})
        self.gpu.chat.assert_not_called()

    def test_cancel_on_disconnect_cannot_interrupt_next_user(self):
        entered, cancelled = threading.Event(), threading.Event()
        self.gpu.cancel.side_effect = cancelled.set

        def generate(*args, **kwargs):
            entered.set()
            cancelled.wait(2)
            return REPLY

        self.gpu.chat.side_effect = generate
        errors = []

        def request():
            try:
                self.client.chat(BODY)
            except GPUError as exc:
                errors.append(exc)

        thread = threading.Thread(target=request, daemon=True)
        thread.start()
        self.assertTrue(entered.wait(1))
        other = worker.RemoteGPU(self.path)
        self.assertRaises(GPUBusy, other.chat, BODY)
        other.close()
        self.assertFalse(cancelled.is_set())
        self.client.cancel()
        self.assertTrue(cancelled.wait(1))
        thread.join(1)
        self.assertEqual(len(errors), 1)
        self.assertNotIsInstance(errors[0], GPUTransportError)
        self.assertTrue(self.server.slot.acquire(timeout=1))
        self.server.slot.release()
        self.gpu.chat.side_effect = None
        self.assertEqual(other.chat(BODY), REPLY)
        self.gpu.cancel.assert_called_once()

    def test_worker_deadline_aborts_even_if_api_remains_connected(self):
        cancelled = threading.Event()
        self.gpu.cancel.side_effect = cancelled.set
        self.gpu.chat.side_effect = lambda *a, **kw: cancelled.wait(2) and REPLY
        with patch.object(worker, "DEADLINE", 0.03), self.assertRaises(GPUError):
            self.client.chat(BODY)
        self.assertTrue(cancelled.is_set())

    @patch("gpu._check_gpu")
    @patch("gpu._reserve")
    @patch("gpu.subprocess.Popen")
    @patch("gpu.subprocess.run")
    def test_isolated_launcher_never_uses_docker(self, run, popen, reserve, check):
        run.side_effect = [MagicMock(stdout=b'{"status":"ok"}'), MagicMock(stdout=b'{"choices":[{}]}')]
        popen.return_value.poll.return_value = None
        gpu = GPU(local=True)
        self.addCleanup(gpu.close)
        gpu.chat(BODY)
        check.assert_called_once_with(23552)
        launch = popen.call_args.args[0]
        self.assertEqual(launch[0], "sh")
        self.assertEqual(launch[4], "/weights")
        self.assertEqual(launch[-1], "/app/llama-server")
        for call in run.call_args_list:
            self.assertEqual(call.args[0][0], "curl")
            self.assertIn("--unix-socket", call.args[0])
            self.assertNotIn("hola", str(call.args[0]))
        self.assertEqual(gpu.status()["idle_seconds"], 30)
