"""Public Cropy adapter. Only cloudflared shares its inbound network."""
import asyncio
import hmac
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import threading
import time
from urllib.parse import urlencode

from gpu import GPUBusy, GPUError
from policy import Policy, Rejected
from server import Gateway
from gemini import ADVANCED_MODEL, DEFAULT_MODEL, GeminiQuota

IDE = "cropsimpy.agronomia.uy"
ORIGIN = "https://" + IDE
HOST = "cropy.agronomia.uy"
TTL = 1800
CHAT = "/v1/chat"
SESSION = "/v1/session"
QUEUE = "/v1/queue"
KEYS = Path("/run/keys")
CORS = [(b"access-control-allow-origin", ORIGIN.encode()),
        (b"access-control-allow-methods", b"POST, OPTIONS"),
        (b"access-control-allow-headers", b"Content-Type, Authorization"),
        (b"access-control-expose-headers", b"Retry-After"),
        (b"cache-control", b"no-store"), (b"x-content-type-options", b"nosniff"),
        (b"content-type", b"application/json")]


class Sessions:
    def __init__(self, key, clock=time.time):
        if len(key) < 32:
            raise RuntimeError("Missing signing key")
        self.key, self.clock = key, clock
        self.attempts = []

    def sign(self, ip, payload):
        return hmac.digest(self.key, (ip + "|" + payload).encode(), "sha256").hex()

    def issue(self, ip, previous=""):
        try:
            sid = self.validate(ip, previous, grace=1200)
        except Rejected:
            sid = secrets.token_hex(16)
        payload = f"{sid}.{int(self.clock())+TTL}"
        return {"token": payload + "." + self.sign(ip, payload), "expires_in": TTL}

    def validate(self, ip, header, grace=0):
        match = re.fullmatch(r"Bearer ([a-f0-9]{32})\.([0-9]{1,12})\.([a-f0-9]{64})", header)
        if match:
            sid, deadline, tag = match.groups()
            if (int(deadline) + grace > self.clock()
                    and hmac.compare_digest(tag, self.sign(ip, sid + "." + deadline))):
                return sid
        raise Rejected(401, "Please verify your Cropy session.")

    def limit(self):
        # Called on the single event loop, before contacting Siteverify.
        now = self.clock()
        self.attempts = [t for t in self.attempts if t > now - 60]
        if len(self.attempts) >= 60:
            raise Rejected(429, "Too many verification attempts. Retry in a minute.", 60)
        self.attempts.append(now)


def verification_result(result):
    # Use a fixed vocabulary. Never log challenge responses, addresses or messages.
    if not isinstance(result, dict):
        return "malformed"
    if result.get("success") is not True:
        errors = result.get("error-codes", [])
        for code in ("invalid-input-secret", "missing-input-secret", "invalid-input-response",
                     "missing-input-response", "timeout-or-duplicate", "bad-request", "internal-error"):
            if isinstance(errors, list) and code in errors:
                return code
        return "rejected"
    if result.get("hostname") != IDE:
        return "wrong-hostname"
    if result.get("action") != "cropy":
        return "wrong-action"
    return "ok"


def verify(token, ip):
    # No outbound network in the API. The small proxy pins TLS and one URL.
    secret = (KEYS/"turnstile").read_text().strip()
    if not secret:
        raise Rejected(503, "Cropy is in private testing.")
    conn = http.client.HTTPConnection("verify", 8081, timeout=8)
    try:
        payload = urlencode({"secret": secret, "response": token, "remoteip": ip})
        conn.request("POST", "/verify", payload, {"Content-Type": "application/x-www-form-urlencoded"})
        response = conn.getresponse()
        if response.status not in (200, 400):
            print("Turnstile upstream HTTP", response.status, flush=True)
            raise Rejected(503, "Verification unavailable. Try again later.")
        result = json.loads(response.read(16384))
    except (ValueError, OSError, http.client.HTTPException):
        raise Rejected(503, "Verification unavailable. Try again later.") from None
    finally:
        conn.close()
    outcome = verification_result(result)
    if outcome != "ok" or response.status != 200:
        print("Turnstile verification", outcome, flush=True)
        if outcome in ("invalid-input-secret", "missing-input-secret", "internal-error", "malformed"):
            raise Rejected(503, "Verification unavailable. Try again later.")
        raise Rejected(403, "Verification failed. Please try again.")


def address(scope):
    # The API publishes no port. Only the connector is on its ingress network.
    peer = scope["client"][0]
    if peer != "127.0.0.1":  # container-local administration still needs signed sessions
        try:
            if peer != socket.gethostbyname("tunnel"):
                raise Rejected(403, "Unknown upstream.")
        except OSError:
            raise Rejected(403, "Tunnel offline.") from None
    headers = {}
    for key, value in scope["headers"]:
        name = key.decode("ascii").lower()
        if name in headers and name in ("host", "origin", "cf-connecting-ip", "authorization",
                                        "content-type", "content-length", "x-forwarded-proto"):
            raise Rejected(400, "Ambiguous request.")
        headers[name] = value.decode("latin1")
    if (headers.get("host") != HOST or headers.get("origin") != ORIGIN
            or headers.get("x-forwarded-proto") != "https"):
        raise Rejected(403, "Use the cropsimpy Web IDE.")
    raw = headers.get("cf-connecting-ip", "")
    if "%" in raw:
        raise Rejected(400, "Invalid client address.")
    addr = ipaddress.ip_address(raw)
    return str(getattr(addr, "ipv4_mapped", None) or addr), headers


async def read_json(receive, limit):
    body = bytearray()
    async with asyncio.timeout(15):
        while True:
            event = await receive()
            if event["type"] != "http.request":
                raise ConnectionAbortedError
            body.extend(event.get("body", b""))
            if len(body) > limit:
                raise Rejected(413, "Check attachment size.")
            if not event.get("more_body"):
                break
    obj = json.loads(body.decode("utf8"))
    if not isinstance(obj, dict):
        raise Rejected(400, "Expected JSON object.")
    return obj


class App:
    def __init__(self, gateway, sessions):
        self.gateway = gateway
        self.sessions = sessions

    async def handle(self, scope, receive):
        path = scope["path"]
        if path not in (CHAT, SESSION, QUEUE) or scope.get("query_string"):
            raise Rejected(404, "Not found.")
        ip, headers = await asyncio.to_thread(address, scope)
        if scope["method"] == "OPTIONS":
            return 204, None
        if scope["method"] != "POST":
            raise Rejected(405, "POST required.")
        if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise Rejected(415, "Expected JSON.")
        auth = headers.get("authorization", "")
        if path == SESSION:
            data = await read_json(receive, 8192)
            token = data.get("token")
            if set(data) != {"token"} or not isinstance(token, str) or not 1 <= len(token) <= 2048:
                raise Rejected(400, "Expected a verification token.")
            self.sessions.limit()
            await asyncio.to_thread(verify, token, ip)
            session = self.sessions.issue(ip, auth)
            sid = self.sessions.validate(ip, "Bearer " + session["token"])
            self.gateway.policy.check("session:" + sid)
            return 200, session

        sid = self.sessions.validate(ip, auth)
        if path == QUEUE:
            # Never accept a caller-selected task or session. Polling skips
            # SQLite, Turnstile, model inference and question counters.
            if await read_json(receive, 64):
                raise Rejected(400, "Queue requests require an empty JSON object.")
            return 200, {"position": self.gateway.position(ip, sid)}
        self.gateway.policy.check("session:" + sid)
        body = await read_json(receive, 7*1024*1024)
        abort = threading.Event()
        # Cancelling the browser request closes only its own model connection.
        disconnect = asyncio.create_task(receive())
        task = asyncio.create_task(asyncio.to_thread(
            self.gateway.request, ip, body, abort, session=sid))
        try:
            done, _ = await asyncio.wait((disconnect, task), timeout=105,
                                         return_when=asyncio.FIRST_COMPLETED)
            if task in done:
                return 200, task.result()
            if disconnect in done:
                raise ConnectionAbortedError
            raise Rejected(504, "Cropy timed out. Try a smaller task.")
        finally:
            abort.set()
            disconnect.cancel()
            if not task.done():
                task.add_done_callback(lambda t: None if t.cancelled() else t.exception())

    async def __call__(self, scope, receive, send):
        headers = CORS.copy()
        try:
            status, result = await self.handle(scope, receive)
        except Rejected as exc:
            status, result = exc.status, {"error": str(exc)}
            if exc.retry:
                headers.append((b"retry-after", str(exc.retry).encode()))
        except GPUBusy:
            status, result = 503, {"error": "Cropy is busy. Try again shortly."}
            headers.append((b"retry-after", b"10"))
        except GeminiQuota as exc:
            status, result = 429, {"error": str(exc)}
            headers.append((b"retry-after", str(exc.retry).encode()))
        except GPUError as exc:
            status, result = 502, {"error": str(exc)}
        except ConnectionAbortedError:
            return
        except TimeoutError:
            status, result = 408, {"error": "Upload timed out."}
        except (KeyError, ValueError, RecursionError, TypeError, IndexError):
            status, result = 400, {"error": "Invalid Cropy request."}
        except Exception:
            status, result = 500, {"error": "Cropy could not complete this request."}
        if scope["path"] == SESSION and scope["method"] == "POST":
            print("Cropy session HTTP", status, flush=True)
        raw = json.dumps(result, allow_nan=False).encode() if status != 204 else b""
        await send({"type": "http.response.start", "status": status, "headers": headers})
        await send({"type": "http.response.body", "body": raw})


def configured_provider():
    """Read the server-only credential file once at API startup."""
    keys = (KEYS / "gemini").read_text(encoding="ascii")
    from adk_agent import HostedAgent
    client = HostedAgent(keys, os.environ.get("CROPY_GEMINI_MODEL") or DEFAULT_MODEL,
                         os.environ.get("CROPY_GEMINI_ADVANCED_MODEL") or ADVANCED_MODEL)
    if client.status()["state"] != "ready":
        raise RuntimeError("Configure at least one Gemini credential before starting Cropy.")
    return client


async def main():
    import uvicorn
    os.umask(0o077)
    profile = json.loads(Path("cropy-profile.json").read_text())
    from sdk_memory import SdkMemory
    policy = Policy("/data/cropy.sqlite3")
    profile["memory"] = SdkMemory(policy, profile.pop("catalog"))
    gateway = Gateway(configured_provider(), policy, profile, public=True)
    app = App(gateway, Sessions(bytes.fromhex((KEYS/"signing").read_text().strip())))
    server = uvicorn.Server(uvicorn.Config(
        app, host="0.0.0.0", port=8080, http="h11", ws="none", lifespan="off",
        access_log=False, log_level="critical", proxy_headers=False, server_header=False,
        limit_concurrency=32, timeout_keep_alive=5, timeout_graceful_shutdown=8))
    async def cleanup():
        while True:
            await asyncio.sleep(15)
            gateway.expire()
    purge = asyncio.create_task(cleanup())
    try:
        await server.serve()
    finally:
        purge.cancel()
        gateway.gpu.close()


if __name__ == "__main__":
    asyncio.run(main())
