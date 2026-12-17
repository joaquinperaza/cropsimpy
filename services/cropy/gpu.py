"""Single-slot Gemma 4 26B A4B inference with a local llama.cpp server.

The isolated worker reads the GGUF and vision projector from a read-only
mount. A standalone preview can use llama-server installed on the host.
"""
from contextlib import suppress
import errno
import json
import secrets
import socket
import subprocess
import threading
import time

_MODEL = "gemma"
_HOST_WEIGHTS = "/srv/ml-data/cropy/gemma"

# The parent keeps a pipe open for the lifetime of the private model process.
# EOF on shutdown or worker death also closes this lease.
_LAUNCH = r"""
umask 077
export CUDA_VISIBLE_DEVICES=0
command -v "$3" >/dev/null && test -r "$1/model.gguf" && test -r "$1/model.mmproj" || exit 1
"$3" -m "$1/model.gguf" --mmproj "$1/model.mmproj" --host "$2" \
    --ctx-size 16384 --parallel 1 --no-webui --jinja -ngl 99 -fa on \
    --reasoning on --reasoning-budget 512 --reasoning-format deepseek </dev/null >/dev/null 2>&1 &
child=$!
owned() {
    test -r "/proc/$child/cmdline" &&
        tr '\000' '\n' < "/proc/$child/cmdline" | grep -Fxq "$2"
}
cleanup() {
    if owned "$@"; then
        kill -TERM "$child" 2>/dev/null || true
        for tick in 1 2 3 4 5; do
            kill -0 "$child" 2>/dev/null || break
            sleep 1
        done
        if owned "$@"; then kill -KILL "$child" 2>/dev/null || true; fi
    fi
    wait "$child" 2>/dev/null || true
    test ! -S "$2" || unlink "$2"
}
trap 'cleanup "$@"' EXIT
trap 'exit' HUP INT TERM
read -r stop || :
"""


class GPUError(RuntimeError):
    """Safe to report without leaking prompts or Docker diagnostics."""


class GPUBusy(GPUError):
    pass


class GPUTransportError(GPUError):
    """A short interruption, safe to retry before dispatching any tool."""


class GPUContextError(GPUError):
    pass


def _check_gpu(minimum_mib):
    def query(fields):
        return subprocess.check_output(
            ["nvidia-smi", "-i", "0", fields, "--format=csv,noheader,nounits"],
            text=True, timeout=5, stderr=subprocess.DEVNULL,
        ).strip()

    try:
        processes = query("--query-compute-apps=pid")
        free, utilization = map(int, query("--query-gpu=memory.free,utilization.gpu").split(","))
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise GPUError("Cannot verify GPU availability.") from exc
    if processes or utilization > 1 or free < minimum_mib:
        raise GPUBusy("GPU in use or insufficient free video memory. Try again later.")


def _reserve():
    # Linux abstract socket: a cross-process lock, released even on a crash.
    lease = socket.socket(socket.AF_UNIX)
    try:
        lease.bind("\0cropsimpy-cropy-gpu0")
    except OSError as exc:
        lease.close()
        if exc.errno == errno.EADDRINUSE:
            raise GPUBusy("GPU reserved by another Cropy worker.") from exc
        raise GPUError("Cannot reserve the GPU.") from exc
    return lease


def _api(path, address, timeout, payload=None):
    args = [
        "curl", "-q", "-sS", "--max-filesize", "1048576",
        "--noproxy", "*", "--unix-socket", address, "--max-time", str(timeout),
    ]
    if payload is not None:
        args.extend(["-H", "Content-Type: application/json", "--data-binary", "@-"])
    args.append("http://localhost" + path)
    started = time.monotonic()
    try:
        raw = subprocess.run(
            args, input=json.dumps(payload).encode() if payload is not None else b"",
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=timeout + 3, check=True,
        )
        result = json.loads(raw.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        elapsed = time.monotonic() - started
        if isinstance(exc, subprocess.TimeoutExpired) or getattr(exc, "returncode", None) == 28:
            raise GPUError("Gemma timed out. Try a smaller task.") from exc
        kind = type(exc).__name__
        if isinstance(exc, subprocess.CalledProcessError):
            kind = f"exit {exc.returncode}"
        problem = GPUTransportError if elapsed < 15 else GPUError
        raise problem(f"Gemma connection interrupted ({kind}, {elapsed:.1f}s).") from exc
    if not isinstance(result, dict):
        raise GPUError("Invalid response from Gemma.")
    if "error" in result:
        error = str(result["error"]).lower()
        if "context" in error or "n_ctx" in error:
            raise GPUContextError("Context full. Shorten the conversation and retry.")
        raise GPUError("Gemma rejected the request.")
    return result


class GPU:
    def __init__(self, idle_seconds=30, minimum_mib=23552, timeout=220, *, local=False):
        self._local = local
        self.idle_seconds = idle_seconds
        self.minimum_mib = minimum_mib
        self.timeout = timeout
        self._lock = threading.Lock()
        self._closed = threading.Event()
        self._state = "cold"
        self._timer = self._lease = self._process = self._address = None

    def status(self):
        return {"state": self._state, "idle_seconds": self.idle_seconds,
                "minimum_mib": self.minimum_mib}

    def _request(self, *args):
        return _api(*args)

    def _load(self, cancelled):
        self._state = "loading"
        self._lease = _reserve()
        self._address = "/tmp/cropy-" + secrets.token_hex(16) + ".sock"
        _check_gpu(self.minimum_mib)
        try:
            self._process = subprocess.Popen(
                ["sh", "-c", _LAUNCH, "cropy", "/weights" if self._local else _HOST_WEIGHTS,
                 self._address, "/app/llama-server" if self._local else "llama-server"],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            raise GPUError("Cannot start Gemma.") from exc

        deadline = time.monotonic() + 45
        while time.monotonic() < deadline and not self._closed.wait(0.25):
            if self._process.poll() is not None:
                raise GPUError("Cannot launch Gemma. Check llama-server and both model files.")
            if cancelled and cancelled.is_set():
                break
            try:
                if self._request("/health", self._address, 2).get("status") == "ok":
                    return
            except GPUError:
                continue
        raise GPUError("Gemma did not become ready.")

    def _stop(self):
        self._state = "stopping"
        if self._timer:
            self._timer.cancel()
            self._timer = None
        if self._process:
            # Closing stdin signals only this service's uniquely named child.
            process = self._process
            self._process = self._address = None
            with suppress(OSError):
                process.stdin.write(b"stop\n")
            with suppress(OSError):
                process.stdin.close()
            try:
                process.wait(timeout=12)
            except subprocess.TimeoutExpired:
                # Kill the local launcher if graceful shutdown failed.
                with suppress(OSError, subprocess.TimeoutExpired):
                    process.kill()
                    process.wait(timeout=3)
        if self._lease:
            self._lease.close()
            self._lease = None
        self._state = "closed" if self._closed.is_set() else "cold"

    def _idle(self):
        with self._lock:
            if self._timer is threading.current_thread() and self._state == "ready":
                self._stop()

    def chat(self, body, *, cancelled=None):
        """Accept one OpenAI chat request. Do not queue behind other users."""
        if not self._lock.acquire(blocking=False):
            raise GPUBusy("GPU is busy. Try again shortly.")
        try:
            if self._closed.is_set():
                raise GPUError("Gemma gateway closed.")
            if self._state == "busy":
                raise GPUBusy("GPU is busy. Try again shortly.")
            if self._timer:
                self._timer.cancel()
                self._timer = None
            if self._process and self._process.poll() is not None:
                self._stop()
            if not self._process:
                try:
                    self._load(cancelled)
                except BaseException:
                    self._stop()
                    raise
            if cancelled and cancelled.is_set():
                self._stop()
                raise GPUError("Request cancelled.")
            self._state = "busy"
            address = self._address
        finally:
            self._lock.release()

        try:
            # Keep the six-token topic classifier deterministic. For other calls,
            # reserve space for the capped reasoning budget and template tokens.
            thinking = body.get("max_tokens", 0) > 6
            payload = dict(body, model=_MODEL, stream=False, seed=1226,
                           chat_template_kwargs={"enable_thinking": thinking})
            if thinking:
                payload.update(max_tokens=body["max_tokens"] + 600, temperature=0.7,
                               top_p=0.95, top_k=64)
            response = self._request("/v1/chat/completions", address, self.timeout, payload)
            if not response.get("choices"):
                raise GPUError("Empty response from Gemma.")
            # Only answers and tool calls may cross the private worker socket.
            for choice in response["choices"]:
                message = choice.get("message") or {}
                message.pop("reasoning_content", None)
                message.pop("reasoning", None)
            return response
        except GPUContextError:
            raise
        except BaseException:
            # On a timeout there may still be generation in flight. Discard
            # this process before accepting more work and recheck VRAM next time.
            with self._lock:
                self._stop()
            raise
        finally:
            with self._lock:
                if self._state == "busy" and self._address == address:
                    self._state = "ready"
                    self._timer = threading.Timer(self.idle_seconds, self._idle)
                    self._timer.daemon = True
                    try:
                        self._timer.start()
                    except RuntimeError:
                        # A host short of threads must not retain the GPU forever.
                        self._stop()

    def cancel(self):
        """The gateway holds the exclusive task slot until the watcher exits."""
        with self._lock:
            if self._state == "busy":
                self._stop()

    def close(self):
        self._closed.set()
        with self._lock:
            self._stop()
