"""Server-only Gemini transport. The IDE is still the only tool executor."""

from contextlib import suppress
from email.utils import parsedate_to_datetime
from http.client import HTTPConnection, HTTPException
import json
import math
import re
import socket
import threading
import time

from gpu import GPUBusy, GPUContextError, GPUError

DEFAULT_MODEL = "gemini-3.5-flash-lite"
ADVANCED_MODEL = "gemini-3.8-flash"
REQUEST_LIMIT = 8 * 1024 * 1024
REPLY_LIMIT = 512 * 1024
AUTH_COOLDOWN = 3600
CHAT_SCHEMA = {
    "type": "object",
    "required": ["text"],
    "properties": {
        "text": {"type": "string"},
        "edit": {
            "type": "object",
            "required": ["path", "before", "after"],
            "properties": {k: {"type": "string"} for k in ("path", "before", "after")},
        },
    },
}


class GeminiQuota(GPUError):
    """Provider backoff, independent of Cropy's session and topic limits."""

    def __init__(self, retry):
        self.retry = max(1, math.ceil(retry))
        super().__init__("Cropy is at capacity. Please try again later.")


def _retry_after(header, payload):
    """Honor both an HTTP Retry-After and Google's structured RetryInfo."""
    delays = []
    if header:
        with suppress(ValueError, TypeError, OverflowError, OSError):
            value = (int(header) if header.isdigit()
                     else parsedate_to_datetime(header).timestamp() - time.time())
            delays.append(max(1, math.ceil(value)))
    with suppress(ValueError, TypeError, AttributeError, RecursionError, OverflowError):
        for detail in json.loads(payload).get("error", {}).get("details", []):
            delay = detail.get("retryDelay", "")
            if re.fullmatch(r"\d+(?:\.\d+)?s", delay):
                delays.append(max(1, math.ceil(float(delay[:-1]))))
    return max(delays, default=60)


def _invalid_key(status, raw):
    """Scope credential failover to auth failures, never service or policy restrictions."""
    if status not in (400, 401, 403):
        return False
    try:
        error = json.loads(raw)["error"]
        reasons = {detail.get("reason") for detail in error.get("details", [])}
        message = error.get("message", "").lower()
    except (KeyError, AttributeError, ValueError, TypeError, RecursionError):
        return status == 401
    if status == 400:
        return "API_KEY_INVALID" in reasons
    if status == 401 or reasons.intersection({
        "API_KEY_INVALID", "API_KEY_EXPIRED", "API_KEY_REVOKED",
        "API_KEY_NOT_FOUND", "API_KEY_DISABLED", "API_KEY_LEAKED",
    }):
        return True
    # E.g. Google's key-leak error is a 403 with a message but no ErrorInfo.
    return ("api key" in message and
            bool(re.search(r"\b(?:leaked|expired|revoked|invalid|not valid)\b", message)))


def _input_parts(content):
    if isinstance(content, str):
        return [{"text": content}]
    parts = []
    for part in content:
        if part["type"] == "text":
            parts.append({"text": part["text"]})
        else:
            # Turn.image_part has already checked dimensions and decoded size.
            header, _, data = part["image_url"]["url"].partition(",")
            if header not in ("data:image/png;base64", "data:image/jpeg;base64") or not data:
                raise GPUError("Only inline PNG and JPEG images are supported.")
            parts.append({"inlineData": {"mimeType": header[5:-7], "data": data}})
    return parts


def _generate(body, model):
    """Translate the gateway's private transcript into generateContent parts."""
    contents = body.get("adk_contents", [])
    limit = body["max_tokens"]
    config = {"maxOutputTokens": max(128, limit)}
    if model.startswith("gemini-3") and "flash" in model:
        config["thinkingConfig"] = {"thinkingLevel": "LOW" if (body.get("tools") or model.startswith(("gemini-3.8-", "gemini-3.5-"))) else "MINIMAL"}
    if limit <= 6:  # A short IN/OUT classification.
        config["maxOutputTokens"] = 1024
        config["temperature"] = 0
        if model.startswith("gemini-2.5-flash"):
            config["thinkingConfig"] = {"thinkingBudget": 0}
    if fmt := body.get("response_format"):
        config["responseMimeType"] = "application/json"
        if fmt["type"] == "json_object":
            config["responseJsonSchema"] = fmt.get("schema", CHAT_SCHEMA)
    request = {"contents": contents, "generationConfig": config}
    if body.get("tools"):
        declarations = []
        for tool in body["tools"]:
            fn = tool["function"]
            declarations.append({"name": fn["name"], "description": fn["description"],
                                 "parametersJsonSchema": fn["parameters"]})
        request["tools"] = [{"functionDeclarations": declarations}]
        if "adk_contents" in body and model.startswith(("gemini-3.8-", "gemini-3.5-")):
            # Dynamic IDE permissions can remove a previously used tool.
            request["toolConfig"] = {"functionCallingConfig": {"mode": "VALIDATED"}}

    pending = {}
    for msg in body["messages"]:
        role = msg["role"]
        if role == "system":
            request["systemInstruction"] = {"parts": [{"text": msg["content"]}]}
        elif role == "tool":
            call = pending.pop(msg["tool_call_id"])
            response = {"name": call["name"], "response": json.loads(msg["content"])}
            if "id" in call:
                response["id"] = call["id"]
            contents[-1]["parts"].append({"functionResponse": response})
        elif msg.get("tool_calls"):
            # Preserve signed parts, including text preceding a call and the
            # first signature in a parallel batch. Never use IDE-supplied IDs
            # as Google's call IDs. All results follow the entire model batch.
            parts = msg["gemini_parts"]
            calls = (p["functionCall"] for p in parts if "functionCall" in p)
            for tool, call in zip(msg["tool_calls"], calls, strict=True):
                if tool["function"]["name"] != call["name"]:
                    raise ValueError
                pending[tool["id"]] = call
            contents.extend([{"role": "model", "parts": parts}, {"role": "user", "parts": []}])
        else:
            contents.append({"role": "model" if role == "assistant" else "user",
                             "parts": _input_parts(msg["content"])})
    if pending:
        raise ValueError
    return json.dumps(request, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def _answer(raw):
    result = json.loads(raw)
    if result.get("promptFeedback", {}).get("blockReason"):
        raise GPUError("Cropy could not process this request. Try rephrasing it.")
    candidate = result["candidates"][0]
    reason = candidate.get("finishReason", "STOP")
    if reason == "MAX_TOKENS":
        return {"choices": [{"finish_reason": "length", "message": {}}]}
    if reason != "STOP":
        raise GPUError("Cropy could not complete this response. Please rephrase your request.")
    parts = candidate["content"]["parts"]
    text, tools = [], []
    for part in parts:
        if part.get("thought"):
            continue
        if "text" in part:
            text.append(part["text"])
        if "functionCall" in part:
            call = part["functionCall"]
            name, args = call["name"], call.get("args", {})
            if not isinstance(name, str) or not isinstance(args, dict):
                raise ValueError
            tools.append({"function": {"name": name, "arguments": args}})
    message = {"content": "".join(text)}
    if tools:
        message.update(tool_calls=tools, gemini_parts=parts)
    elif not message["content"].strip():
        raise ValueError
    return {"choices": [{"finish_reason": "stop", "message": message}]}


class Gemini:
    """One cancellable request at a time, under the gateway's existing queue."""

    provider = "gemini"

    def __init__(self, keys, model=DEFAULT_MODEL, *, host="verify", port=8081, timeout=85):
        if not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.\-]{0,95}", model):
            raise ValueError("Invalid Gemini model name.")
        if isinstance(keys, str):
            keys = keys.splitlines()
        self._keys = tuple(dict.fromkeys(k.strip() for k in keys if k.strip()))
        if any(not re.fullmatch(r"[!-~]{1,512}", k) for k in self._keys):
            raise ValueError("Invalid Gemini key configuration.")
        self.model = model
        self.host, self.port, self.timeout = host, port, timeout
        self._lock = threading.Lock()
        self._closed = False
        self._active = self._socket = None
        self._cooldown = [0.0] * len(self._keys)
        self._invalid_until = [0.0] * len(self._keys)

    def status(self):
        with self._lock:
            state = "closed" if self._closed else "unconfigured" if not self._keys else (
                "busy" if self._active else "ready")
            return {"state": state, "provider": self.provider, "model": self.model}

    def cancel(self, owner=None):
        with self._lock:
            if self._active and (owner is None or owner is self._active):
                self._active.set()
                if self._socket:
                    with suppress(OSError):
                        self._socket.shutdown(socket.SHUT_RDWR)

    def close(self):
        with self._lock:
            self._closed = True
        self.cancel()

    def chat(self, body, *, cancelled=None):
        with self._lock:
            if self._closed:
                raise GPUError("Cropy is shutting down.")
            if not self._keys:
                raise GPUError("Cropy is not configured yet. Please try again later.")
            if self._active:
                raise GPUBusy("Cropy is busy. Please retry shortly.")
            self._active = event = threading.Event()
        deadline = time.monotonic() + self.timeout
        timer = threading.Timer(self.timeout, self.cancel, args=(event,))
        timer.daemon = True
        timer.start()
        try:
            payload = _generate(body, self.model)
            if len(payload) > REQUEST_LIMIT:
                raise GPUContextError("Shorten your request or use fewer images.")
            for index, key in enumerate(self._keys):
                now = time.monotonic()
                if event.is_set() or (cancelled and cancelled.is_set()):
                    raise GPUError("Cropy request cancelled.")
                if now >= deadline:
                    raise GPUError("Cropy timed out. Please try again.")
                if now < max(self._cooldown[index], self._invalid_until[index]):
                    continue
                status, retry, raw = self._post(key, payload, deadline - now, event)
                if event.is_set() or (cancelled and cancelled.is_set()):
                    raise GPUError("Cropy request interrupted.")
                if status == 429:
                    self._cooldown[index] = time.monotonic() + _retry_after(retry, raw)
                    continue
                if status == 413:
                    raise GPUContextError("Shorten your request or use fewer images.")
                if _invalid_key(status, raw):
                    self._invalid_until[index] = time.monotonic() + AUTH_COOLDOWN
                    continue
                if status == 403:
                    raise GPUError("Cropy's provider denied access to this request.")
                if status != 200:
                    raise GPUError("Cropy's provider could not complete this request. Try again later.")
                response = _answer(raw)
                rendered = json.dumps(response, allow_nan=False)
                if any(k in rendered for k in self._keys):
                    raise GPUError("Cropy received an invalid response.")
                return response
            now = time.monotonic()
            waiting = [delay for delay, invalid in zip(self._cooldown, self._invalid_until)
                       if now >= invalid]
            if not waiting:
                raise GPUError("Cropy could not authenticate with its provider.")
            raise GeminiQuota(min(waiting) - now)
        except (OSError, HTTPException):
            raise GPUError("Cropy's provider is unavailable. Please try again later.") from None
        except (KeyError, IndexError, TypeError, ValueError, AttributeError, RecursionError):
            raise GPUError("Cropy received an invalid response. Please try again.") from None
        finally:
            timer.cancel()
            with self._lock:
                self._active = None

    def _post(self, key, payload, timeout, event):
        # The isolated proxy pins Google's hostname, checks TLS and rejects
        # redirects / arbitrary paths. Credentials are never part of the URL.
        conn = HTTPConnection(self.host, self.port, timeout=timeout)
        try:
            conn.connect()
            with self._lock:
                if event.is_set():
                    raise GPUError("Cropy request cancelled.")
                self._socket = conn.sock
            conn.request("POST", f"/v1beta/models/{self.model}:generateContent", payload,
                         {"Content-Type": "application/json", "x-goog-api-key": key})
            reply = conn.getresponse()
            raw = reply.read(REPLY_LIMIT + 1)
            if len(raw) > REPLY_LIMIT:
                raise GPUError("Cropy received a response that was too large.")
            return reply.status, reply.getheader("Retry-After"), raw
        finally:
            with self._lock:
                self._socket = None
            conn.close()
