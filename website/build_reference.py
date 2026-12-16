"""Build Cropy's offline search index from the same Python source as this IDE's wheel."""

import ast
import hashlib
import importlib
import inspect
import json
import pkgutil
import re
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "website/ide/examples"


def signature(obj, name):
    """Show call syntax, omitting the bound receiver and redundant module qualifiers."""
    if isinstance(obj, property):
        return name
    try:
        sig = inspect.signature(obj)
    except ValueError:  # e.g. ObservedDate inherits a built-in constructor
        return name
    parameters = list(sig.parameters.values())
    if parameters and parameters[0].name in ("self", "cls"):
        sig = sig.replace(parameters=parameters[1:])
    text = re.sub(r"\bcropsimpy\.(?:\w+\.)+", "", str(sig))
    text = re.sub(r" at 0x[0-9a-f]+>", ">", text)  # callable defaults include a process address
    text = text.replace("pathlib._local.Path", "pathlib.Path")
    return name + re.sub(r"\b(?:typing\.)?Self\b", name.split(".")[0], text)


def fields(cls):
    """Include units from the field comments used to build the API documentation."""
    lines = inspect.getsource(cls).splitlines()
    for node in ast.parse("\n".join(lines)).body[0].body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            comment = lines[node.end_lineno - 1].partition("#")[2].strip()
            if comment:
                yield f"{node.target.id}: {comment}"


def entry(name, kind, text, path, call=""):
    return dict(name=name, kind=kind, signature=call, text=text.strip()[:3500], path=path)


def docs(module):
    """Use real objects, so inherited methods link back to the defining class."""
    mod = module.__name__
    url = "/reference/" + mod.replace(".", "/") + "/"
    doc = inspect.getdoc(module) or ""
    kind = "format" if mod.startswith("cropsimpy.io.") else "module"
    if doc:
        yield entry(mod, kind, doc, url)
        # Keep the original source pointers even when the full module description is long.
        sources = [p for p in doc.split("\n\n") if re.search(r"\.(?:for|f90)\b", p, re.I)]
        if sources:
            yield entry(mod, "Fortran", "\n".join(sources), url)

    for symbol, obj in vars(module).items():
        if symbol.startswith("_") or getattr(obj, "__module__", None) != mod:
            continue
        if not (inspect.isfunction(obj) or inspect.isclass(obj)):
            continue
        parent = sys.modules.get(module.__package__)
        package = parent.__name__ if getattr(parent, symbol, None) is obj else mod
        use = f"from {package} import {symbol}\n"
        description = (obj.__doc__ or "").split("Examples:")[0].strip()
        kind = "function" if inspect.isfunction(obj) else "class"
        if kind == "class":
            description = "\n".join([description, *fields(obj)])
        yield entry(symbol, kind, use + description, url + "#" + mod + "." + symbol,
                    signature(obj, symbol))
        if kind != "class":
            continue
        for method, bound in inspect.getmembers(obj):
            if method.startswith("_"):
                continue
            impl = bound.fget if isinstance(bound, property) else bound
            if not (inspect.isfunction(impl) or inspect.ismethod(impl)):
                continue
            owner = impl.__module__
            if not owner.startswith("cropsimpy."):
                continue
            # Undocumented members have no individual anchor in mkdocstrings.
            anchor = impl.__qualname__ if impl.__doc__ else impl.__qualname__.rpartition(".")[0]
            link = "/reference/" + owner.replace(".", "/") + "/#" + owner + "." + anchor
            label = f"{symbol}.{method}"
            kind = "property" if isinstance(bound, property) else "method"
            if inspect.isfunction(bound) and "self" in inspect.signature(bound).parameters:
                kind = "instance method"
            yield entry(label, kind, use + (inspect.getdoc(impl) or ""), link, signature(bound, label))


def build(folder):
    sys.path.insert(0, str(ROOT / "src"))
    import cropsimpy

    config = tomllib.loads((ROOT / "zensical.toml").read_text(encoding="utf-8"))["project"]
    entries = list(docs(cropsimpy))
    for _, name, _ in pkgutil.walk_packages(cropsimpy.__path__, "cropsimpy."):
        if not name.split(".")[-1].startswith("_"):
            entries.extend(docs(importlib.import_module(name)))
    for sample in json.loads((EXAMPLES / "examples.json").read_text(encoding="utf-8"))["examples"]:
        filename = sample["file"]
        summary = " ".join(sample[k] for k in ("crop", "topic", "title", "description"))
        source = (EXAMPLES / filename).read_text(encoding="utf-8")
        assets = sorted(set(re.findall(r"data/([\w.-]+\.\w+)", source)))
        if assets:
            summary += "\n" + ", ".join(assets)
        entries.append(entry(f"scripts/{filename}", "example", summary, "/ide/examples/" + filename))

    data = {"version": cropsimpy.__version__, "site": config["site_url"], "entries": entries}
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    # Package releases can lag API changes in a preview. Identify this exact set of entries.
    filename = f"cropy-reference-{hashlib.sha256(payload).hexdigest()[:20]}.json"
    (folder / filename).write_bytes(payload)
    return filename


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
