"""Shared Cropy task gateway and a loopback-only HTTP server for private previews."""
import argparse
import hashlib
import select
import socket
import sqlite3
import json
import os
import secrets
import signal
import sys
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from gpu import GPU, GPUBusy, GPUError, GPUTransportError
from policy import Policy, Rejected, client_ip
from turn import Turn, require, validate_tools


TASK_SECONDS = 210
QUEUE_SECONDS = 60
MAX_WAITING = 10


class Slot:
    """One inference owner, with a bounded FIFO only for authenticated web requests."""

    def __init__(self, public):
        self.public = public
        self.condition = threading.Condition()
        self.current = None
        self.waiting = []

    def locked(self):
        with self.condition:
            return self.current is not None

    def position(self, owner):
        """Return only this session's place. Zero owns the inference slot, one waits next."""
        with self.condition:
            if self.current == owner:
                return 0
            if owner in self.waiting:
                return self.waiting.index(owner) + 1
            return None

    @contextmanager
    def hold(self, owner, connection):
        with self.condition:
            if self.current or self.waiting:
                if not self.public or len(self.waiting) >= MAX_WAITING:
                    raise Rejected(503, "Cropy is busy. Please retry shortly.", 5)
                for queued in [self.current, *self.waiting]:
                    if queued and queued[1] == owner[1]:
                        raise Rejected(429, "This session already has a request running or waiting.", 5)
            deadline = time.monotonic() + QUEUE_SECONDS
            self.waiting.append(owner)
            try:
                while True:
                    if isinstance(connection, threading.Event) and connection.is_set():
                        raise ConnectionAbortedError
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise Rejected(503, "Cropy is busy. Please retry shortly.", 5)
                    if self.current is None and self.waiting[0] == owner:
                        self.current = owner
                        break
                    self.condition.wait(min(remaining, 0.2))
            finally:
                self.waiting.remove(owner)
                self.condition.notify_all()
        try:
            yield
        finally:
            with self.condition:
                self.current = None
                self.condition.notify_all()


class Inference:
    """Watch just the active request. Join before the next user can start an inference."""

    def __init__(self, gpu, connection, remaining=None):
        self.gpu = gpu
        self.provider = getattr(gpu, "provider", None)
        self.connection = connection
        self.done = threading.Event()
        self.interrupted = threading.Event()
        self.watcher = None
        self.deadline = time.monotonic() + remaining if remaining is not None else None
        self.check()
        if connection is not None or self.deadline is not None:
            self.watcher = threading.Thread(target=self.watch, daemon=True)
            self.watcher.start()

    def disconnected(self):
        if self.connection is None:
            return False
        if isinstance(self.connection, threading.Event):
            return self.connection.is_set()
        try:
            readable = select.select([self.connection], [], [], 0)[0]
            return bool(readable) and not self.connection.recv(1, socket.MSG_PEEK)
        except (OSError, ValueError):
            return True

    def check(self):
        if self.deadline is not None and time.monotonic() >= self.deadline:
            raise Rejected(422, "Cropy reached its time limit. Split this task into smaller steps.")
        if self.interrupted.is_set() or self.disconnected():
            raise ConnectionAbortedError

    def watch(self):
        while not self.done.is_set():
            wait = 0.2 if self.connection is not None else TASK_SECONDS
            if self.deadline is not None:
                wait = min(wait, self.deadline - time.monotonic())
            if self.done.wait(max(0, wait)):
                return
            try:
                self.check()
            except (Rejected, ConnectionAbortedError):
                self.interrupted.set()
                self.gpu.cancel()
                return

    def chat(self, body):
        # Retry only the interrupted inference. The IDE already completed any
        # preceding file writes or Python runs. Never ask it to replay them.
        for attempt in range(2):
            self.check()
            try:
                response = self.gpu.chat(body)
            except GPUTransportError:
                # The cloud transport owns its key attempts and deadline.
                if self.provider == "gemini" or attempt or self.interrupted.wait(0.5):
                    self.check()
                    raise
            else:
                self.check()
                return response

    def close(self):
        self.done.set()
        if self.watcher:
            self.watcher.join()


class Gateway:
    def __init__(self, gpu, policy, profile, *, public=False):
        self.profile = profile
        self.gpu = gpu
        self.policy = policy
        self.public = public
        self.turns = {}
        self.slot = Slot(public)
        self.lock = threading.Lock()

    def expire(self):
        # The public service already runs this sweep every 15 seconds, even when idle.
        if self.public:
            self.policy.purge_exchanges()
        with self.lock:
            now = time.monotonic()
            for key, (deadline, _, turn) in list(self.turns.items()):
                if deadline <= now:
                    del self.turns[key]
                    self.abandon(turn)

    def abandon(self, turn):
        if turn.outcome == "pending":
            self.record(turn, "incomplete")

    def record(self, turn, outcome, answer=""):
        if not self.public or not turn.chat:
            return
        # The opaque conversation group is separate from the IP-bound session.
        # Only allowlisted tool names and outcomes leave the in-memory trace.
        trace = turn.trace + [(call["name"], "pending") for call in turn.pending]
        turn.outcome = outcome
        try:
            turn.exchange = self.policy.record_exchange(
                turn.chat, turn.question, answer, outcome=outcome, tools=trace, rowid=turn.exchange)
        except (sqlite3.Error, UnicodeError):
            print("Could not save Cropy exchange.", file=sys.stderr)

    @contextmanager
    def tracking(self, turn):
        try:
            yield
        except ConnectionAbortedError:
            self.record(turn, "cancelled")
            raise
        except GPUBusy:
            # A continuation can be retried without replaying completed tools.
            if turn.trace:
                self.record(turn, "pending")
            raise
        except Rejected as exc:
            if exc.status == 422 and turn.remaining is not None and turn.remaining <= 0:
                self.record(turn, "timeout", str(exc))
            elif exc.status in (422, 429):
                self.record(turn, "failed", str(exc))
            else:
                self.record(turn, "failed")
            raise
        except Exception:
            self.record(turn, "failed")
            raise

    def owner(self, ip, session):
        # The HTTP adapter authenticates this identity. Never use a session from the JSON body.
        if self.public and (not isinstance(session, str) or not 1 <= len(session) <= 4096):
            raise Rejected(401, "A valid Cropy session is required.")
        return ip, hashlib.sha256(session.encode()).digest() if self.public else None

    def position(self, ip, session):
        return self.slot.position(self.owner(ip, session))

    def request(self, ip, data, connection=None, *, session=None):
        owner = self.owner(ip, session)
        require(isinstance(data, dict))
        # Addresses can be shared by a classroom or carrier. Only the signed
        # session owns public quotas. The address still binds continuation tokens.
        subject = "session:" + session if self.public else ip
        self.policy.check(subject)
        validate_tools(data.get("tools", []), self.profile)
        with self.slot.hold(owner, connection):
            self.expire()
            token = data.get("continuation")
            if token is not None:
                require(isinstance(token, str) and len(token) <= 128 and
                        set(data) == {"continuation", "results", "tools"})
                with self.lock:
                    item = self.turns.get(token)
                    if item is None or item[1] != owner:
                        raise Rejected(409, "This task expired. Send a new message to continue.")
                    turn = item[2]
                fingerprint = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).digest()
                if turn.pending:
                    turn.accept(data["results"])
                    turn.accepted = fingerprint
                else:
                    # Resuming a busy slot is only valid for the same tool response.
                    require(turn.accepted == fingerprint)
            else:
                turn = Turn(data, self.policy, self.profile)
                self.policy.admit(subject, public=self.public)
                turn.remaining = TASK_SECONDS if self.public else None

            with self.tracking(turn):
                # Queueing and local tool execution are free. Classification, warmup,
                # interrupted attempts and every model round share one time budget.
                inference = Inference(self.gpu, connection, turn.remaining)
                reply = None
                try:
                    if token is None:
                        turn.classify(inference, subject)
                    reply = turn.reply(inference, data.get("tools", []))
                finally:
                    inference.close()
                    if self.public:
                        turn.remaining = inference.deadline - time.monotonic()
                    # A failed attempt can resume with identical tool results only
                    # while budget remains. A completed response consumes the token.
                    if token is not None and (reply is not None or (self.public and turn.remaining <= 0)):
                        with self.lock:
                            self.turns.pop(token, None)
                    inference.check()
                if reply.get("calls"):
                    key = secrets.token_urlsafe(32)
                    with self.lock:
                        # Context exists in RAM only, for a bounded period while the IDE executes tools.
                        while len(self.turns) >= 12:
                            self.abandon(self.turns.pop(next(iter(self.turns)))[2])
                        self.turns[key] = time.monotonic()+1200, owner, turn
                    reply["continuation"] = key
                    self.record(turn, "pending")
                elif self.public and turn.chat:
                    visible = turn.visible_answer(reply["text"])
                    self.record(turn, turn.result_status() if visible.strip() else "failed", visible)
            return reply


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def allowed(self):
        origin = self.headers.get("Origin")
        host = self.headers.get("Host")
        if host != f"127.0.0.1:{self.server.server_port}":
            return False
        return origin is None or origin in self.server.origins

    def respond(self, status, value, retry=0):
        body = json.dumps(value, ensure_ascii=False).encode() if value is not None else b""
        self.send_response(status)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Vary", "Origin")
        if self.allowed() and self.headers.get("Origin"):
            self.send_header("Access-Control-Allow-Origin", self.headers["Origin"])
            self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Expose-Headers", "Retry-After")
        if retry:
            self.send_header("Retry-After", str(retry))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_OPTIONS(self):
        self.respond(204 if self.allowed() else 403, None)

    def do_GET(self):
        if self.path == "/health" and self.allowed():
            self.respond(200, self.server.gateway.gpu.status())
        else:
            self.respond(404, {})

    def do_POST(self):
        try:
            if not self.allowed() or self.path != "/v1/chat":
                raise Rejected(403, "This IDE origin is not allowed.")
            ip = client_ip(self.client_address[0], self.headers, self.server.trusted_proxy)
            self.server.gateway.policy.check(ip)
            if self.headers.get("Transfer-Encoding") or len(self.headers.get_all("Content-Length", [])) != 1:
                raise Rejected(400, "Expected one body length.")
            if self.headers.get_content_type() != "application/json":
                raise Rejected(415, "Expected JSON.")
            size = int(self.headers.get("Content-Length", "0"))
            if not 1 <= size <= 7*1024*1024:
                raise Rejected(413, "Check attachment size.")
            data = json.loads(self.rfile.read(size))
            self.respond(200, self.server.gateway.request(ip, data, self.connection))
        except Rejected as error:
            self.respond(error.status, {"error": str(error)}, error.retry)
        except GPUBusy as error:
            self.respond(503, {"error": str(error)}, 10)
        except GPUError as error:
            self.respond(502, {"error": str(error)})
        except (ValueError, RecursionError, TypeError, KeyError, IndexError):
            self.respond(400, {"error": "Invalid Cropy request or response."})
        except (TimeoutError, ConnectionError):
            pass
        except Exception:
            self.respond(500, {"error": "Cropy could not finish this request."})


class Server(ThreadingHTTPServer):
    # A few slow uploads must not spawn unbounded threads or buffers.
    readers = threading.BoundedSemaphore(8)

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

    def service_actions(self):
        self.gateway.expire()

    def handle_error(self, *_):
        # Disconnects must not print request contents or addresses to logs.
        pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18766)
    parser.add_argument("--profile", default="cropy-profile.json")
    parser.add_argument("--state", default="cropy.sqlite3")
    parser.add_argument("--gpu-socket", help="Use the installed, network-isolated GPU worker.")
    parser.add_argument("--origin", action="append", default=[])
    parser.add_argument("--trusted-proxy", help="Only when a dedicated proxy overwrites X-Real-IP.")
    parser.add_argument("--stdin-lease", action="store_true", help="Stop when the SSH session closes.")
    args = parser.parse_args()
    os.umask(0o077)
    with Server(("127.0.0.1", args.port), Handler) as server:
        server.trusted_proxy = args.trusted_proxy
        server.origins = set(args.origin or ["http://127.0.0.1:18765", "app://cropsimpy"])
        if args.gpu_socket:
            from worker import RemoteGPU
            gpu = RemoteGPU(args.gpu_socket)
            gpu.status()
        else:
            gpu = GPU()
        with open(args.profile, encoding="utf-8") as file:
            server.gateway = Gateway(gpu, Policy(args.state), json.load(file))

        def stop(*_):
            threading.Thread(target=server.shutdown, daemon=True).start()

        if args.stdin_lease:
            def lease():
                sys.stdin.readline()
                stop()
            threading.Thread(target=lease, daemon=True).start()
        for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            signal.signal(sig, stop)
        print("Cropy ready on loopback.", flush=True)
        try:
            server.serve_forever()
        finally:
            server.gateway.gpu.close()
            server.gateway.policy.db.close()


if __name__ == "__main__":
    main()
