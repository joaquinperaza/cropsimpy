"""Serve the local web IDE with the SSH-only Cropy endpoint, without changing build files."""
import argparse
from contextlib import contextmanager
import hashlib
import re
import subprocess
import webbrowser
from urllib.request import build_opener, ProxyHandler
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[2]
ENDPOINT = "http://127.0.0.1:18766/v1/chat"


@contextmanager
def private_gateway(host, runtime, installed=False):
    """Forward the gateway just for this preview. The SSH lease ends on EOF."""
    if not host:
        yield None
        return
    if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.@-]*", host):
        raise SystemExit("Use an SSH alias or user@host.")
    source = Path(__file__).resolve().parent
    files = [source / name for name in ("gpu.py", "policy.py", "server.py", "turn.py")]
    files.append(runtime / "cropy-profile.json")
    version = hashlib.sha256(b"".join(file.read_bytes() for file in files)).hexdigest()[:20]
    folder = f".cache/cropsimpy/qwen-preview/{version}"
    options = ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=8"]
    if installed:
        # Run the installed code in place. No uploads, extra cache or Docker privileges.
        remote = ("cd ~/cropy && exec python3 -B -u server.py --stdin-lease "
                  "--gpu-socket ipc/gpu.sock --state data/preview.sqlite3")
    else:
        # No system install or service configuration. Only this user's versioned cache.
        subprocess.run(["ssh", *options, host, f"umask 077 && mkdir -p {folder}"], check=True)
        subprocess.run(["scp", "-q", *options, *files, f"{host}:{folder}/"], check=True)
        remote = f"cd {folder} && exec python3 -B -u server.py --stdin-lease --state ../preview.sqlite3"
    cmd = ["ssh", "-T", *options, "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=15",
           "-o", "ServerAliveCountMax=3", "-L", "127.0.0.1:18766:127.0.0.1:18766", host, remote]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as lease:
        try:
            if lease.stdout.readline().strip() != b"Cropy ready on loopback.":
                raise SystemExit("Could not start the private Cropy server. Check the SSH connection and ports.")
            with build_opener(ProxyHandler({})).open("http://127.0.0.1:18766/health", timeout=5) as health:
                if json.load(health).get("idle_seconds") != 30:
                    raise SystemExit("Unexpected Cropy server on the forwarded port.")
            yield lease
        finally:
            lease.stdin.close()
            try:
                lease.wait(timeout=18)
            except subprocess.TimeoutExpired:
                lease.terminate()


class Preview(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_HEAD(self):
        self.send_error(405)

    def do_GET(self):
        if self.headers.get("Host") != "127.0.0.1:18765":
            return self.send_error(403)
        path = unquote(urlsplit(self.path).path)
        if path in ("/", "/ide", "/ide/"):
            path = "/ide/index.html"
        folder, _, name = path[1:].partition("/")
        base = self.server.folders.get(folder)
        if base is None or not name:
            return self.send_error(404)
        file = (base / name).resolve()
        if not file.is_relative_to(base) or not file.is_file() or file.suffix in (".pyc", ".sqlite3"):
            return self.send_error(404)
        data = file.read_bytes()
        if name == "runtime.json":
            data = json.dumps({**json.loads(data), "cropyEndpoint": ENDPOINT}).encode()
        if name == "index.html":
            data = b"\n".join(line for line in data.splitlines() if b"accounts.google.com/gsi/client" not in line)
        self.send_response(200)
        self.send_header("Content-Type", mimetypes.guess_type(name)[0] or "application/octet-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("runtime", type=Path)
    parser.add_argument("--ssh", help="Copy and run the private gateway via this existing SSH login.")
    parser.add_argument("--installed", action="store_true", help="Use the isolated Debian installation.")
    parser.add_argument("--open", action="store_true", help="Open the local preview in your browser.")
    args = parser.parse_args()
    runtime = args.runtime.resolve()
    manifest = json.loads((runtime / "runtime.json").read_bytes())
    for name in (manifest["wheel"], manifest["reference"], "worker.js", "session.mjs"):
        if not (runtime / name).is_file():
            raise SystemExit("Missing preview asset: " + name)
    with ThreadingHTTPServer(("127.0.0.1", 18765), Preview) as server:
        server.folders = {"ide": (ROOT / "website/ide").resolve(), "_runtime": runtime}
        with private_gateway(args.ssh, runtime, args.installed) as lease:
            url = "http://127.0.0.1:18765/ide/"
            print("Cropy preview", url, "  (Ctrl+C to stop)", flush=True)
            if args.open:
                webbrowser.open(url)
            server.timeout = 0.5
            try:
                while lease is None or lease.poll() is None:
                    server.handle_request()
                raise SystemExit("The SSH tunnel closed.")
            except KeyboardInterrupt:
                pass
