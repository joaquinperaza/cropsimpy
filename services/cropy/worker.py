"""Local Gemma RPC. One bounded JSON request per Unix connection.

The API has no GPU, model files or Docker access. The worker has no network or
Docker access. Closing the chat connection is the cancel operation, including
on API failure. A separate request cannot cancel someone else's inference.
"""
from contextlib import suppress
import errno
import json
import os
import select
import signal
import socket
import socketserver
import stat
import threading
import time

from gpu import GPU, GPUBusy, GPUContextError, GPUError, GPUTransportError
from policy import Rejected
from turn import TOOLS, image_part, require

ADDRESS = "/run/cropy/gpu.sock"
REQUEST_LIMIT = 7 * 1024 * 1024
REPLY_LIMIT = 1024 * 1024
DEADLINE = 180
ERRORS = {
    "busy": (GPUBusy, "GPU in use or insufficient free video memory. Try again later."),
    "context": (GPUContextError, "Context full. Shorten the conversation and retry."),
    "transport": (GPUTransportError, "Gemma connection interrupted."),
    "error": (GPUError, "Gemma could not complete this request."),
}


def _send(conn, value, limit):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    if len(raw) > limit:
        raise ValueError
    conn.sendall(len(raw).to_bytes(4, "big") + raw)


def _receive(conn, limit, timeout):
    end = time.monotonic() + timeout

    def read(n):
        data = bytearray()
        while len(data) < n:
            remaining = end - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            conn.settimeout(remaining)
            chunk = conn.recv(min(65536, n - len(data)))
            if not chunk:
                raise ConnectionError
            data.extend(chunk)
        return data

    n = int.from_bytes(read(4), "big")
    if not 0 < n <= limit:
        raise ValueError
    value = json.loads(read(n))
    if not isinstance(value, dict):
        raise ValueError
    return value


class RemoteGPU:
    def __init__(self, address=ADDRESS):
        self.address = address
        self._lock = threading.Lock()
        self._active = None

    def _call(self, request, chat=False):
        with socket.socket(socket.AF_UNIX) as conn:
            try:
                conn.settimeout(5)
                conn.connect(self.address)
                if chat:
                    with self._lock:
                        if self._active is not None:
                            raise GPUBusy(ERRORS["busy"][1])
                        self._active = conn
                _send(conn, request, REQUEST_LIMIT)
                reply = _receive(conn, REPLY_LIMIT, DEADLINE + 10 if chat else 5)
            except (OSError, ValueError, RecursionError):
                # Do not retry a cancelled call as a transient model error.
                raise GPUError("Gemma worker unavailable.") from None
            finally:
                if chat:
                    with self._lock:
                        if self._active is conn:
                            self._active = None
        if not isinstance(reply.get("result"), dict):
            error, message = ERRORS.get(reply.get("error"), ERRORS["error"])
            raise error(message)
        return reply["result"]

    def status(self):
        return self._call({"op": "status"})

    def chat(self, body):
        return self._call({"op": "chat", "body": body}, chat=True)

    def cancel(self):
        with self._lock:
            if self._active is not None:
                with suppress(OSError):
                    self._active.shutdown(socket.SHUT_RDWR)

    close = cancel


def _validate(body):
    """Allow only the inference settings and inline inputs emitted by Turn."""
    require(isinstance(body, dict) and set(body) <= {
        "messages", "max_tokens", "temperature", "repeat_penalty", "tools", "response_format"})
    require(type(body.get("max_tokens")) is int and 1 <= body["max_tokens"] <= 4608)
    require(body.get("temperature") in (0, 0.1) and body.get("repeat_penalty", 1.04) == 1.04)
    if "response_format" in body:
        require(body["response_format"] == {"type": "json_object"})
    tools = body.get("tools", [])
    require(isinstance(tools, list) and len(tools) <= len(TOOLS))
    schemas = json.dumps(tools)
    require(len(schemas) <= 65536 and '"$ref"' not in schemas)
    for tool in tools:
        require(isinstance(tool, dict) and set(tool) == {"type", "function"} and tool["type"] == "function")
        fn = tool["function"]
        require(isinstance(fn, dict) and set(fn) == {"name", "description", "parameters"})
        require(fn["name"] in TOOLS and isinstance(fn["parameters"], dict))
    messages = body.get("messages")
    require(isinstance(messages, list) and 1 <= len(messages) <= 128)
    images = 0
    for msg in messages:
        require(isinstance(msg, dict) and set(msg) <= {"role", "content", "tool_call_id", "tool_calls"})
        require(msg.get("role") in ("system", "user", "assistant", "tool"))
        content = msg.get("content")
        if isinstance(content, str):
            require(len(content) <= 128000)
            continue
        require(msg["role"] == "user" and isinstance(content, list) and 1 <= len(content) <= 4)
        for part in content:
            require(isinstance(part, dict))
            if part.get("type") == "text":
                require(set(part) == {"type", "text"} and isinstance(part["text"], str) and len(part["text"]) <= 128000)
                continue
            images += 1
            require(images <= 3 and part.get("type") == "image_url")
            url = part["image_url"]["url"]
            require(isinstance(url, str) and url.startswith("data:image/"))
            mime, sep, data = url[5:].partition(";base64,")
            require(sep and part == image_part({"mimeType": mime, "data": data}))


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        conn = self.request
        try:
            request = _receive(conn, REQUEST_LIMIT, 5)
            if request == {"op": "status"}:
                result = self.server.gpu.status()
            else:
                require(set(request) == {"op", "body"} and request["op"] == "chat")
                _validate(request["body"])
                result = self.infer(request["body"])
            reply = {"result": result}
        except GPUError as exc:
            reply = {"error": next(key for key, (kind, _) in ERRORS.items() if isinstance(exc, kind))}
        except (OSError, KeyError, TypeError, ValueError, RecursionError, Rejected):
            reply = {"error": "error"}
        with suppress(OSError):
            conn.settimeout(5)
            _send(conn, reply, REPLY_LIMIT)

    def infer(self, body):
        if not self.server.slot.acquire(blocking=False):
            raise GPUBusy
        done = threading.Event()
        cancelled = threading.Event()
        gpu = self.server.gpu

        def watch():
            deadline = time.monotonic() + DEADLINE
            while not done.wait(0.1):
                try:
                    if time.monotonic() < deadline and not select.select([self.request], [], [], 0)[0]:
                        continue
                except OSError:
                    pass
                cancelled.set()
                gpu.cancel()
                return

        watcher = threading.Thread(target=watch, daemon=True)
        try:
            watcher.start()
            result = gpu.chat(body, cancelled=cancelled)
            if cancelled.is_set():
                raise GPUError
            return result
        finally:
            done.set()
            if watcher.ident is not None:
                watcher.join()
            self.server.slot.release()


class Worker(socketserver.ThreadingUnixStreamServer):
    daemon_threads = True

    def __init__(self, address, gpu):
        self.gpu = gpu
        self.slot = threading.Lock()
        self.readers = threading.BoundedSemaphore(4)
        self.inode = None
        super().__init__(address, Handler)

    def server_bind(self):
        path = self.server_address
        if os.path.lexists(path):
            info = os.lstat(path)
            if not stat.S_ISSOCK(info.st_mode) or info.st_uid != os.geteuid():
                raise RuntimeError("Unexpected GPU socket path.")
            with socket.socket(socket.AF_UNIX) as probe:
                probe.settimeout(1)
                if probe.connect_ex(path) != errno.ECONNREFUSED:
                    raise RuntimeError("Another GPU worker may be running.")
            os.unlink(path)
        super().server_bind()
        self.inode = os.lstat(path).st_ino
        os.chown(path, -1, os.stat(os.path.dirname(path)).st_gid)
        os.chmod(path, 0o660)

    def server_close(self):
        super().server_close()
        with suppress(FileNotFoundError):
            if self.inode is not None and os.lstat(self.server_address).st_ino == self.inode:
                os.unlink(self.server_address)

    def process_request(self, request, client_address):
        if not self.readers.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.readers.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.readers.release()

    def handle_error(self, *_):
        # Never log payloads or exceptions containing private excerpts.
        pass


def main():
    os.umask(0o077)
    gpu = GPU(local=True, timeout=DEADLINE)
    with Worker(ADDRESS, gpu) as server:
        def stop(*_):
            threading.Thread(target=server.shutdown, daemon=True).start()

        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(sig, stop)
        try:
            server.serve_forever()
        finally:
            gpu.close()


if __name__ == "__main__":
    main()
