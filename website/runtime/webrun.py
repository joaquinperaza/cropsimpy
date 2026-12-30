"""Support for running Python in the browser: the documentation's live examples and the Web IDE.

Both run the reader's code with Pyodide, in a web worker. This module is loaded before that
code. It sends to the page what the code shows besides printed text:

- matplotlib figures, when the code calls `plt.show()` and when it ends (as in a notebook);
- tables, with `display(table)`: a pandas DataFrame or Series, a list of dictionaries (such as
  the daily records of a simulation) or a dictionary;
- the value of the last expression, when it is not `None`.

It also gives the Web IDE completions, help and signatures from jedi.
"""

import builtins
import datetime
import io
import json
import math
import os
import re
import sys
import tokenize

# Figures are drawn with Agg into PNG images: there is no screen in a web worker.
os.environ["MPLBACKEND"] = "module://webrun_backend"

MAX_ROWS = 2000
MAX_COLUMNS = 200
MAX_COMPLETIONS = 300

_post = None  # The page's callback: _post(kind, payload)
_stop = None  # The page's interrupt buffer, if it has one


def setup(post, stop=None) -> None:
    """Connect the module to the page, and make `display` available everywhere.

    `stop` is the page's interrupt buffer when it has one (a Uint8Array shared with the page):
    index 0 is Pyodide's, index 1 says that the user pressed Stop.
    """
    global _post, _stop
    _post = post
    _stop = stop
    builtins.display = display
    _interruptible_sleep()


def _interruptible_sleep() -> None:
    """Let Stop interrupt `time.sleep`.

    In Pyodide `time.sleep` waits on the event loop, and an interruption that arrives meanwhile
    is raised in the loop's callback, not in the sleeping code, which then goes on. Here a sleep
    is cut into short ones, and after each the code stops if the user pressed Stop.
    """
    import time

    original = time.sleep

    def sleep(seconds: float) -> None:
        end = time.monotonic() + seconds
        while True:
            remaining = end - time.monotonic()
            if remaining <= 0:
                break
            original(min(remaining, 0.1))
            if _stop is not None and _stop[1]:
                raise KeyboardInterrupt

    sleep.__doc__ = original.__doc__
    time.sleep = sleep


def _project_name(requirement: str) -> str:
    """The normalized name of the project a requirement asks for: "Foo_Bar>=1" gives "foo-bar"."""
    name = requirement
    for separator in "<>=!~[;@ ":
        name = name.split(separator)[0]
    return name.lower().replace("_", "-").replace(".", "-")


async def pip_install(requirements: list[str]) -> None:
    """Install packages for this session: a `%pip install` line of the code becomes this call.

    micropip installs pure-Python packages from PyPI and the packages Pyodide compiles for the
    browser, with their dependencies. They are installed in the memory of this Python, and are
    gone when it restarts or the page is reloaded.
    """
    import micropip

    if not requirements:
        raise ValueError("%pip install needs the name of a package, such as %pip install tqdm")
    installed = {_project_name(name) for name in micropip.list()}
    missing = [item for item in requirements if _project_name(item) not in installed]
    if not missing:
        return
    print(f"Installing {', '.join(missing)}…", flush=True)
    try:
        await micropip.install(missing)
    except ValueError as error:
        raise ModuleNotFoundError(
            f"{error}\nOnly pure-Python packages, and the packages that Pyodide compiles for the "
            "browser, can be installed here."
        ) from None
    print("Installed, until Python restarts or the page is reloaded.", flush=True)


def observe_simulations():
    """Observe completed seasons until the caller invokes the returned function.

    Both simulate and Session finish each season in Land._seasend. Watch only
    its successful returns, without tracing daily steps or changing the SDK.
    """
    from cropsimpy.core.simulation import Land

    monitor = getattr(sys, "monitoring", None)
    if monitor is None:  # Python 3.11
        return None
    code = Land._seasend.__code__
    # Leave the debugger, coverage, profiler and optimizer slots untouched.
    slot = next((i for i in (3, 4) if monitor.get_tool(i) is None), None)
    if slot is None:
        return None

    years = set()
    seasons = unplanted = 0
    incomplete = False

    def observe(_code, _offset, _value):
        nonlocal seasons, unplanted, incomplete
        try:
            result = sys._getframe(1).f_locals["result"]
            planted = result.summary["PDAT"]
            seasons += 1
            if type(planted) is int and 1001 <= planted <= 9999366 and 1 <= planted % 1000 <= 366:
                years.add(planted // 1000)
            else:
                unplanted += 1
        except Exception:
            # Instrumentation must never turn a valid simulation into a failure.
            incomplete = True

    def finish_observation():
        if monitor.get_tool(slot) != "cropy-seasons":
            return "null"
        try:
            monitor.set_local_events(slot, code, 0)
            monitor.register_callback(slot, monitor.events.PY_RETURN, None)
        finally:
            monitor.free_tool_id(slot)
        if incomplete:
            return "null"
        result = {"seasons": seasons, "plantingYears": sorted(years)[:128], "unplanted": unplanted}
        if len(years) > 128:
            result["truncated"] = True
        return json.dumps(result)

    monitor.use_tool_id(slot, "cropy-seasons")
    try:
        monitor.register_callback(slot, monitor.events.PY_RETURN, observe)
        monitor.set_local_events(slot, code, monitor.events.PY_RETURN)
    except BaseException:
        finish_observation()
        raise
    return finish_observation


def finish(value=None) -> None:
    """Show what a run left: its open figures, and the value of its last expression."""
    flush_figures()
    if value is not None:
        display(value)


def flush_figures() -> None:
    """Send every open matplotlib figure to the page, then close them."""
    if "matplotlib.pyplot" not in sys.modules:
        return
    from matplotlib import pyplot
    from matplotlib._pylab_helpers import Gcf

    for manager in Gcf.get_all_fig_managers():
        _send_figure(manager.canvas.figure)
    pyplot.close("all")


def _send_figure(figure) -> None:
    from pyodide.ffi import to_js

    buffer = io.BytesIO()
    figure.savefig(buffer, format="png", dpi=120, bbox_inches="tight")
    _post("figure", to_js(buffer.getvalue()))


def display(*objects, title: str | None = None) -> None:
    """Show objects in the page: a table for tabular data, an image for a figure.

    Anything else is printed. In the Web IDE tables go to the Tables panel and figures to the
    Plots panel.
    """
    for obj in objects:
        if _is_figure(obj):
            _send_figure(obj)
            continue
        table = _as_table(obj, title)
        if table is None:
            print(repr(obj))
        else:
            _post("table", json.dumps(table))


def _is_figure(obj) -> bool:
    return type(obj).__module__.startswith("matplotlib") and hasattr(obj, "savefig")


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        if math.isnan(value):
            return ""
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return f"{value:.6g}"
    if isinstance(value, (datetime.date, datetime.datetime)):
        return value.isoformat()
    return str(value)


def _as_table(obj, title):
    """Return a table as a dictionary of strings, or None if the object is not tabular."""
    module = type(obj).__module__
    if module.startswith("pandas"):
        if hasattr(obj, "to_frame") and not hasattr(obj, "columns"):  # A Series
            obj = obj.to_frame()
        if hasattr(obj, "columns") and hasattr(obj, "itertuples"):
            head = obj.iloc[:MAX_ROWS, :MAX_COLUMNS]
            index_name = obj.index.name if obj.index.name is not None else ""
            return {
                "title": title,
                "columns": [str(index_name)] + [str(column) for column in head.columns],
                "rows": [
                    [_cell(row[0])] + [_cell(value) for value in row[1:]]
                    for row in head.itertuples(index=True, name=None)
                ],
                "total_rows": len(obj),
                "total_columns": len(obj.columns),
            }
        return None
    if isinstance(obj, (list, tuple)) and obj and all(isinstance(row, dict) for row in obj):
        columns: dict[str, None] = {}
        for row in obj:
            columns.update(dict.fromkeys(row))
        names = list(columns)[:MAX_COLUMNS]
        return {
            "title": title,
            "columns": names,
            "rows": [[_cell(row.get(name)) for name in names] for row in obj[:MAX_ROWS]],
            "total_rows": len(obj),
            "total_columns": len(columns),
        }
    if isinstance(obj, dict) and obj:
        items = list(obj.items())
        return {
            "title": title,
            "columns": ["key", "value"],
            "rows": [[str(key), _cell(value)] for key, value in items[:MAX_ROWS]],
            "total_rows": len(items),
            "total_columns": 2,
        }
    return None


# Completions, help and signatures for the Web IDE --------------------------------------------


def _script(source: str, path: str | None):
    import jedi

    return jedi.Script(source, path=path, environment=jedi.InterpreterEnvironment())


def _field_comment(name, source: str) -> str:
    """Return the comment at the end of the line that defines an attribute.

    cropsimpy describes the fields of its classes this way, and the API reference reads the same
    comments (website/griffe_comments.py). A comment on the lines above is not used: it may be
    about a group of fields.
    """
    if name.line is None or name.type not in ("statement", "param"):
        return ""
    if name.module_path and name.module_path.is_file():
        with tokenize.open(name.module_path) as file:
            source = file.read()
    lines = source.splitlines(keepends=True)[name.line - 1 :]
    if not lines:
        return ""
    lines[0] = lines[0].lstrip()
    # A class field, or an attribute that a method sets. Not a local variable or a parameter of
    # a function, whose comment is about the code.
    if not lines[0].startswith("self." + name.name.rstrip("=")) and (
        (parent := name.parent()) is None or parent.type != "class"
    ):
        return ""
    comment = ""
    try:
        for token in tokenize.generate_tokens(iter(lines).__next__):
            if token.type == tokenize.NEWLINE:
                break
            comment = token.string if token.type == tokenize.COMMENT else ""
    except (SyntaxError, tokenize.TokenError):
        return ""
    comment = comment.lstrip("#:").strip()
    return "" if re.match(r"(noqa|type:|pragma:|fmt:|ruff:|pylint:)", comment) else comment


def _documentation(name, source: str) -> str:
    """Return the docstring of a name or, for an attribute without one, its comment."""
    return (name.docstring() or _field_comment(name, source))[:6000]


_completed = (None, {})  # The last completions, by name, and what they were asked for


def complete(source: str, line: int, column: int, path: str | None = None) -> str:
    """Return the completions at a position as JSON (lines start at 1, columns at 0)."""
    global _completed
    completions = _script(source, path).complete(line, column)[:MAX_COMPLETIONS]
    _completed = ((source, line, column, path), {item.name: item for item in completions})
    return json.dumps(
        [{"name": item.name, "type": item.type, "detail": item.description} for item in completions]
    )


def describe(source: str, line: int, column: int, path: str | None = None, name: str = "") -> str:
    """Return the documentation of one of the completions at a position as JSON.

    It is asked for the selected suggestion only: the documentation of all of them can take
    seconds (numpy).
    """
    if _completed[0] != (source, line, column, path):
        complete(source, line, column, path)
    item = _completed[1].get(name)
    return json.dumps((item and _documentation(item, source)) or None)


def help_at(source: str, line: int, column: int, path: str | None = None) -> str:
    """Return the documentation of the name at a position as JSON."""
    for name in _script(source, path).help(line, column):
        doc = _documentation(name, source)
        if doc:
            return json.dumps({"name": name.full_name or name.name, "doc": doc})
    return json.dumps(None)


def signatures(source: str, line: int, column: int, path: str | None = None) -> str:
    """Return the call signatures at a position as JSON."""
    return json.dumps(
        [
            {
                "label": signature.to_string(),
                "doc": signature.docstring(raw=True)[:2000],
                "parameters": [parameter.to_string() for parameter in signature.params],
                "index": signature.index,
            }
            for signature in _script(source, path).get_signatures(line, column)
        ]
    )
