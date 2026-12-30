"""Persistent native Python worker for cropsimpy Desktop.

The host starts us with python -I -u runner.py in a private temporary directory and
terminates the process group on Stop. Workspace transfer is confined to a scratch
directory. The user's Python itself runs with the privileges of the desktop user.
"""

import ast
import asyncio
import base64
import codecs
import contextlib
import importlib
import importlib.machinery
import inspect
import io
import json
import linecache
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path, PureWindowsPath
from types import ModuleType

HERE = Path(__file__).resolve().parent
SUPPORT = HERE if (HERE / "webrun.py").is_file() else HERE.parent / "website" / "runtime"
sys.path.insert(0, str(SUPPORT))
if SUPPORT != HERE:
    sys.path.insert(0, str(HERE))
webrun = importlib.import_module("webrun")
inputs = importlib.import_module("webrun_inputs")
packages = importlib.import_module("session_packages")

EDITOR = {
    "complete": webrun.complete,
    "describe": webrun.describe,
    "help": webrun.help_at,
    "signatures": webrun.signatures,
}


def encode(data):
    return base64.b64encode(data).decode("ascii")


def relative(path):
    """Only accept unambiguous workspace paths, including on a different host OS."""
    if (
        not isinstance(path, str)
        or "\\" in path
        or "\x00" in path
        or PureWindowsPath(path).drive
        or (os.name == "nt" and ":" in path)
        or any(part in ("", ".", "..") for part in path.split("/"))
    ):
        raise ValueError("Invalid workspace path")
    return path


def is_link(info):
    # Windows directory junctions are reparse points but may not be symbolic links.
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def mirror(root, files):
    # Only populate a newly created directory. Never overlay a previous script's symlinks.
    if root.is_symlink():
        root.unlink()
    elif root.exists() and is_link(root.lstat()):
        root.rmdir()
    elif root.exists():
        shutil.rmtree(root)
    root.mkdir(mode=0o700)
    for name, value in files.items():
        target = root / relative(name)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(base64.b64decode(value, validate=True))


def stage_linked(root, linked):
    """Give native scripts disposable copies, never writable links to the originals."""
    def validate(reader, item):
        info = os.fstat(reader.fileno())
        if (
            info.st_size != item["size"]
            or abs(info.st_mtime_ns // 1_000_000 - item["modified"]) > 1
        ):
            raise ValueError("The linked input has changed. Select it again.")

    folder = root / "linked"
    folder.mkdir(mode=0o700)
    for item in linked:
        name = relative(item["name"])
        if "/" in name or Path(name).suffix.lower() not in {".csv", ".tsv"} or ":" in name:
            raise ValueError("Invalid linked input name")
        try:
            source = Path(item["source"])
            if not source.is_absolute() or source.suffix.lower() not in {".csv", ".tsv"}:
                raise ValueError("Select a local CSV or TSV file")
            info = source.lstat()
            if is_link(info) or not stat.S_ISREG(info.st_mode):
                raise ValueError("Select a regular CSV or TSV file")
            with source.open("rb") as reader, (folder / name).open("xb") as writer:
                validate(reader, item)
                shutil.copyfileobj(reader, writer, length=1024 * 1024)
                validate(reader, item)
            if os.name != "nt":
                (folder / name).chmod(0o400)
        except OSError:
            raise ValueError(f"Could not stage {name}. Check the file and free disk space.") from None


def regular_files(directory, *, skip_linked=False):
    for path in directory.iterdir():
        info = path.lstat()
        if is_link(info) or path.name == "__pycache__" or (skip_linked and path.name == "linked"):
            continue
        if stat.S_ISDIR(info.st_mode):
            yield from regular_files(path)
        elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
            yield path


def changes(root, files, *, skip_linked=False):
    """Ignore links, caches and special files such as named pipes."""
    changed = {}
    deleted = set(files)
    info = root.lstat()
    if is_link(info) or not stat.S_ISDIR(info.st_mode):
        raise ValueError("The workspace directory was moved or replaced")

    def open_regular(path, flags):
        return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))

    for path in regular_files(root, skip_linked=skip_linked):
        name = relative(path.relative_to(root).as_posix())
        with open(path, "rb", opener=open_regular) as stream:
            data = encode(stream.read())
        deleted.discard(name)
        if data != files.get(name):
            changed[name] = data
    return changed, sorted(deleted)


class Output(io.RawIOBase):
    """Route print, stderr and binary writes to the worker stream as they happen."""

    def __init__(self, send, stream):
        self.send = send
        self.stream = stream
        self.decoder = codecs.getincrementaldecoder("utf-8")("replace")

    def writable(self):
        return True

    def fileno(self):
        return 1 if self.stream == "stdout" else 2

    def write(self, data):
        text = self.decoder.decode(data)
        if text:
            self.send("output", stream=self.stream, text=text)
        return len(data)


def execute(source, filename, namespace, loop):
    """Execute a cell once, retaining its final expression and any future imports."""
    linecache.cache[filename] = (len(source), None, source.splitlines(True), filename)
    translated = packages.translate_installs(source)
    tree = ast.parse(translated, filename)
    key = "__cropsimpy_last_expression__"
    if tree.body and isinstance(tree.body[-1], ast.Expr) and not source.rstrip().endswith(";"):
        last = tree.body[-1]
        assign = ast.Assign(targets=[ast.Name(id=key, ctx=ast.Store())], value=last.value)
        tree.body[-1] = ast.fix_missing_locations(ast.copy_location(assign, last))
    program = compile(tree, filename, "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    if translated != source or program.co_flags & inspect.CO_COROUTINE:
        # Spawned processes cannot reparse an IDE cell as an ordinary script.
        # Treat it like an interactive main module. Workers live in importable files.
        namespace["__spec__"] = importlib.machinery.ModuleSpec("__main__", loader=None)
    coroutine = eval(program, namespace)
    if coroutine is not None:
        loop.run(coroutine)
    webrun.finish(namespace.pop(key, None))


def user_traceback(error, filename):
    frame = error.__traceback__
    while frame and frame.tb_frame.f_code.co_filename != filename:
        frame = frame.tb_next
    return "".join(traceback.format_exception(type(error), error, frame)).rstrip()


class Session:
    def __init__(self, root, send, loop):
        self.root = root
        self.packages = packages.SessionPackages(root)
        self.send = send
        self.loop = loop
        self.module = None
        self.current = None
        # The web helper installs a polling time.sleep for the browser's Stop button.
        sleep = time.sleep
        webrun.setup(self.show)
        time.sleep = sleep
        webrun._send_figure = self.figure

    def show(self, kind, payload):
        if kind == "table":
            self.event("table", table=json.loads(payload))

    def figure(self, figure):
        # webrun's web version converts these bytes to a Pyodide JavaScript object.
        buffer = io.BytesIO()
        figure.savefig(buffer, format="png", dpi=120, bbox_inches="tight")
        self.event("figure", png=encode(buffer.getvalue()))

    def event(self, kind, **payload):
        if self.current is not None:
            self.send(kind, id=self.current, **payload)

    def run(self, request):
        filename = relative(request.get("filename") or "<exec>")
        files = request.get("files") or {}
        mirror(self.root, files)
        linked = request.get("linked") or []
        if linked:
            stage_linked(self.root, linked)
        if request.get("fresh", True) or self.module is None:
            self.module = ModuleType("__main__")
            # An edited helper.py must replace the previous run's imported module.
            for key, module in list(sys.modules.items()):
                source = getattr(module, "__file__", None)
                if isinstance(source, str) and Path(source).is_relative_to(self.root):
                    sys.modules.pop(key, None)
        importlib.invalidate_caches()
        script = self.root / filename
        self.module.__file__ = str(script)
        self.module.__dict__["__cropsimpy_install__"] = self.packages.install
        previous = sys.modules["__main__"], sys.argv, sys.path[:]
        self.current = request["id"]
        self.send("status", text="Running…")
        started = time.perf_counter()
        try:
            # The real __main__ module and script path also support multiprocessing spawn.
            sys.modules["__main__"] = self.module
            sys.argv = [str(script)]
            sys.path[1:1] = [str(script.parent), str(self.root)]
            with contextlib.chdir(self.root), contextlib.ExitStack() as stack:
                for name, redirect in (
                    ("stdout", contextlib.redirect_stdout),
                    ("stderr", contextlib.redirect_stderr),
                ):
                    stream = io.TextIOWrapper(
                        Output(self.event, name),
                        encoding="utf-8",
                        errors="replace",
                        newline="\n",
                        write_through=True,
                    )
                    stack.enter_context(redirect(stream))
                try:
                    execute(request["code"], filename, self.module.__dict__, self.loop)
                except BaseException:
                    with contextlib.suppress(Exception):
                        webrun.flush_figures()
                    raise
        finally:
            sys.modules["__main__"], sys.argv, sys.path = previous
            self.packages.activate()
            self.current = None
        seconds = time.perf_counter() - started
        changed, deleted = changes(self.root, files, skip_linked=bool(linked))
        return {"seconds": seconds, "changed": changed, "deleted": deleted}

    def handle(self, message):
        kind = message.get("type")
        ident = message.get("id")
        if kind == "run":
            try:
                result = self.run(message)
            except BaseException as error:  # noqa: BLE001 - report even SystemExit to the IDE
                self.send(
                    "error",
                    id=ident,
                    text=user_traceback(error, message.get("filename") or "<exec>"),
                    pythonType=type(error).__name__,
                )
            else:
                self.send("done", id=ident, **result)
        elif kind == "input":
            self.send("reply", id=ident, **inputs.reply(message.get("request")))
        elif kind in EDITOR:
            try:
                filename = message.get("filename")
                path = str(self.root / relative(filename)) if filename else None
                rest = [message["name"]] if kind == "describe" else []
                result = EDITOR[kind](
                    message["code"], message["line"], message["column"], path, *rest
                )
                self.send("reply", id=ident, value=json.loads(result))
            except Exception as error:  # noqa: BLE001 - optional editor services
                self.send("reply", id=ident, value=None, error=str(error))
        elif kind == "start":
            self.send("status", text="Ready")
        else:
            self.send("reply", id=ident, value=None, error="Unknown worker request")


def main():
    # Keep protocol descriptors private. input() sees EOF and child process output
    # can go to stderr without injecting data into the newline-delimited JSON pipe.
    incoming = os.fdopen(os.dup(0), encoding="utf-8")
    outgoing = os.fdopen(os.dup(1), "w", encoding="utf-8", buffering=1)
    with open(os.devnull, "rb") as empty:
        os.dup2(empty.fileno(), 0)
    os.dup2(2, 1)
    lock = threading.Lock()

    def send(kind, **payload):
        record = json.dumps({"type": kind, **payload}, separators=(",", ":"))
        with lock:
            outgoing.write(record + "\n")

    sys.dont_write_bytecode = True
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as home, asyncio.Runner() as loop:
        # Use the packaged typefaces. A cold scan of all system fonts can stall
        # the first plot for minutes on macOS. Keep the cache private to this app.
        os.environ["MPLCONFIGDIR"] = str(Path(home) / "matplotlib")
        os.environ.setdefault("MPL_IGNORE_SYSTEM_FONTS", "1")
        session = Session(Path(home) / "workspace", send, loop)
        send("status", text="Ready")
        for line in incoming:
            try:
                session.handle(json.loads(line))
            except Exception as error:  # noqa: BLE001 - keep serving subsequent requests
                send("error", text=str(error), pythonType=type(error).__name__)


if __name__ == "__main__":
    main()
