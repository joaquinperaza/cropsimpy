"""Build Cropy's offline search index from the same Python source as this IDE's wheel."""

import ast
from dataclasses import fields as dataclass_fields, is_dataclass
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


def compact_type(text):
    return re.sub(r"\bcropsimpy\.(?:\w+\.)+", "", text).replace("pathlib._local.Path", "pathlib.Path")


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
    text = compact_type(str(sig))
    # Callable defaults include a process address, which Windows prints in upper case.
    text = re.sub(r" at 0x[0-9a-fA-F]+>", ">", text)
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


def dataclass_mode(cls):
    return "frozen" if cls.__dataclass_params__.frozen else "mutable"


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
        record = entry(symbol, kind, use + description, url + "#" + mod + "." + symbol,
                       signature(obj, symbol))
        if kind == "class" and is_dataclass(obj):
            # Preserve optionality, containers and inherited fields, without
            # trying to recover a class schema by parsing formatted signatures.
            record["dataclass"] = dataclass_mode(obj)
            record["fields"] = {f.name: compact_type(inspect.formatannotation(f.type)).strip("'")
                                for f in dataclass_fields(obj) if not f.name.startswith("_")}
        yield record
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
            call = signature(bound, label)
            if isinstance(bound, property):
                annotation = inspect.signature(impl).return_annotation
                if annotation is not inspect.Signature.empty:
                    call += " -> " + compact_type(inspect.formatannotation(annotation)).strip("'")
            yield entry(label, kind, use + (inspect.getdoc(impl) or ""), link, call)


def example_symbols(tree):
    """Index the attributes, calls, and output codes used by each bundled script."""
    symbols = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and not node.attr.startswith("_"):
            symbols.add(node.attr)
            if isinstance(node.value, ast.Name):
                symbols.add(f"{node.value.id}.{node.attr}")
        elif isinstance(node, ast.keyword) and node.arg:
            symbols.add(node.arg)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            # Summary keys, daily output columns and DSSAT filenames.
            if re.fullmatch(r"[A-Z][A-Z0-9#_]{1,19}|[A-Za-z0-9_]+\.OUT", node.value):
                symbols.add(node.value)
    return sorted(symbols)


def example_setup(tree):
    """Index concrete SDK calls from a runnable example, without executing its code."""
    names = {
        "Experiment.from_filex": "experiment", "Weather.from_wth": "weather",
        "Soil.from_sol": "soil", "Cultivar.from_cul": "cultivar",
        "Ecotype.from_eco": "ecotype", "Species.from_spe": "species",
    }
    calls = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        name = ast.unparse(node.func)
        if name not in names or not node.args:
            continue
        path = node.args[0]
        if not (isinstance(path, ast.Constant) and isinstance(path.value, str)
                and path.value.startswith("data/")):
            continue
        if name in calls:
            return None  # Multiple setups in one script. Read the source to disambiguate.
        calls[name] = node
    if "Cultivar.from_cul" in calls and calls["Cultivar.from_cul"].args[0].value.upper().endswith("/RICER048.CUL"):
        names.pop("Ecotype.from_eco")
    if calls.keys() != names.keys():
        return None
    # Keep literal loader arguments and resolve genotype IDs from the chosen treatment.
    # This also handles templates that use a local variable for the cultivar ID.
    setup = []
    for name, variable in names.items():
        call = calls[name]
        args = [ast.unparse(arg) for arg in call.args]
        if name == "Cultivar.from_cul":
            args = [args[0], "experiment.cultivar(t.cu).ingeno"]
        elif name == "Ecotype.from_eco":
            args = [args[0], "cultivar.eco"]
        elif any(not isinstance(a, ast.Constant) for a in call.args):
            return None
        setup.append(f"{variable} = {name}({', '.join(args)})")
        if variable == "experiment":
            setup.append("t = experiment.treatment(n)")
    if "Ecotype.from_eco" not in names:
        setup.append("ecotype = None")
    return "\n".join(setup)


def example_cultivars(cul, eco):
    """Offer up to six distinct named cultivars in the order of this example's CUL."""
    from cropsimpy.crops.genotype import Ecotype
    from cropsimpy.io.genotype_table import genotype_table

    table, _, _ = genotype_table(cul.read_text(encoding="latin-1"), "CUL", cul)
    generic = re.compile(r"\b(?:DEFAULT|DFAULT|MINIMA|MAXIMA|GENERIC|GROUP|GDD|SEASON)\b", re.I)
    result = []
    names = set()
    seen = set()
    for variety in table["records"]:
        identifier = variety["id"]
        if identifier in seen:
            continue  # SDK lookups select the first row with this ID.
        seen.add(identifier)
        name = variety["name"].casefold()
        if not name or name in names or generic.search(name) or not variety["coefficients"]:
            continue
        if eco is None:
            result.append({"id": identifier, "name": variety["name"], "eco": None})
            names.add(name)
            if len(result) == 6:
                break
            continue
        if not variety["eco"] or variety["eco"] == "DFAULT":
            continue
        try:
            ecotype = Ecotype.from_eco(eco, variety["eco"])
        except KeyError:
            continue
        # CROPGRO may return DFAULT when the requested ecotype is missing.
        if ecotype.id != variety["eco"] or not ecotype.coefficients:
            continue
        result.append({"id": identifier, "name": variety["name"], "eco": ecotype.id})
        names.add(name)
        if len(result) == 6:
            break
    return result


def experiment_api():
    """Build the treatment access map from the installed public API, independent of the task."""
    from cropsimpy.core.simulation import simulate
    from cropsimpy.crops.genotype import Cultivar, Ecotype, Species
    from cropsimpy.management import CultivarEntry, Experiment, Field, Treatment
    from cropsimpy.soil import Soil
    from cropsimpy.weather import Weather, WeatherDay

    from datetime import date
    from typing import get_args, get_origin, get_type_hints

    def date_paths(hint, prefix="", depth=2):
        """Discover dated management records, including nested controls and applications."""
        if type(None) in get_args(hint):
            hint = next(t for t in get_args(hint) if t is not type(None))
        if hint is date:
            yield prefix
        elif get_origin(hint) is list:
            yield from date_paths(get_args(hint)[0], prefix + "[i]", depth)
        elif depth and is_dataclass(hint):
            for key, child in get_type_hints(hint).items():
                yield from date_paths(child, prefix + "." + key, depth - 1)

    links = []
    accessors = {Cultivar: "cultivar"}
    for field in fields(Treatment):
        code, _, description = field.partition(": ")
        if not description.endswith(" level"):
            continue
        name = description.removesuffix(" level").replace(" ", "_")
        for candidate in (name, name.removesuffix("s"), name.partition("_")[0]):
            method = getattr(Experiment, candidate, None)
            if callable(method) and "level" in inspect.signature(method).parameters:
                hint = get_type_hints(method)["return"]
                for record in get_args(hint):
                    if is_dataclass(record):
                        accessors[record] = f"experiment.{candidate}(t.{code})"
                dates = list(date_paths(hint))
                note = " [dates: " + ", ".join(dates) + "]" if dates else ""
                result_type = compact_type(inspect.formatannotation(hint))
                links.append(f"experiment.{candidate}(t.{code}) -> {result_type}" + note)
                break
    # The relationship between two identifiers is domain knowledge. Resolve
    # the source record, access path and reader arguments from this wheel.
    identifiers = []
    for record, key, reader in (
        (CultivarEntry, "ingeno", Cultivar.from_cul),
        (Cultivar, "eco", Ecotype.from_eco),
        (Field, "id_soil", Soil.from_sol),
    ):
        if record not in accessors or key not in get_type_hints(record):
            continue
        params = list(inspect.signature(reader).parameters)
        if len(params) == 2 and params[0] == "path" and params[1].endswith("_id"):
            extension = reader.__name__.removeprefix("from_")
            identifiers.append(f"{reader.__qualname__}(path={extension}_path, {params[1]}={accessors[record]}.{key})")
    if list(inspect.signature(Species.from_spe).parameters) == ["path"]:
        identifiers.append(f"{Species.from_spe.__qualname__}(path=spe_path)")
    weather = f"Weather ({dataclass_mode(Weather)} dataclass), WeatherDay ({dataclass_mode(WeatherDay)} dataclass)."
    if dataclass_mode(WeatherDay) == "mutable" and get_type_hints(Weather).get("days") == list[WeatherDay]:
        weather += (" Use copy.deepcopy on Weather to preserve station metadata"
                    " and file boundaries, assign fields on copied days. No _replace.")
    call = signature(simulate, simulate.__name__).replace("collections.abc.", "").replace("typing.", "")
    return (f"from {simulate.__module__} import {simulate.__name__}\n"
            f"{call}\n"
            "t = experiment.treatment(n), t.n is treatment number. Level 0 = absent:\n"
            + ", ".join(links)
            + "\nEach *_path is a workspace file with that extension. Check for missing IDs. Reader arguments: " + ", ".join(identifiers)
            + ".\n" + weather
            + "\nfrom cropsimpy.management import Experiment, FertilizerApplication, InitialLayer"
            + "\nfrom cropsimpy.weather import Weather\nfrom cropsimpy.soil import Soil"
            + "\nfrom cropsimpy.crops.genotype import Cultivar, Ecotype, Species"
            + "\nresult.summary['HWAM'] yield kg/ha, IRCM irrigation mm, NICM applied N kg/ha, "
              "PDAT planting, ADAT anthesis, MDAT maturity, HDAT harvest: convert positive date codes "
              "with cropsimpy.core.dates.from_yrdoy. Weather.days: day.date, rain (mm), tmax, tmin, srad.")


def example_baselines():
    """Summarize the bundled FileX records before any script modifies them."""
    from cropsimpy.core.dates import from_yrdoy
    from cropsimpy.core.simulation import simulation_start
    from cropsimpy.management import Experiment

    manifest = (ROOT / "desktop/examples.txt").read_text(encoding="utf-8")
    baselines = {}
    for line in manifest.splitlines():
        files = line.split()
        if not files or not re.search(r"\.[A-Za-z]{2}X$", files[0], re.I):
            continue
        path = ROOT / files[0]
        exp = Experiment.from_filex(path)
        t = exp.treatments[0]
        general = exp.simulation_control(t.sm).general
        start = from_yrdoy(simulation_start(exp, t))
        site = (exp.general.site or "").strip() or "an unspecified site"
        initial = exp.initial_condition(t.ic)
        irrigation = exp.irrigation(t.mi) if t.mi else None
        recorded_mm = sum(event.irval or 0 for event in irrigation.events) if irrigation else 0
        fertilizer = exp.fertilizer(t.mf)
        applications = fertilizer.applications if fertilizer else []
        # A recorded zero dose and an absent fertilizer level are different inputs.
        doses = []
        for app in applications:
            when = app.fdate if app.fdate is not None else f"{app.fday} DAP"
            doses.append(f"{app.famn:g} on {when}")
        if len(doses) > 6:  # a long list would not fit: the first doses and the last one
            doses[3:-1] = [f"{len(doses) - 4} more"]
        total = sum(app.famn for app in applications)
        text = (
            f"Unmodified {path.name} at {site}, treatment n={t.n} "
            f"(SM={t.sm}, IC={t.ic}, MP={t.mp}, MF={t.mf}, MI={t.mi}, CU={t.cu}). "
            f"Recorded irrigation {recorded_mm:g} mm. START={general.start}, SDATE={general.sdate}, simulation starts {start}. "
            f"Soil ICDAT={initial.icdat if initial else 'absent'}, planting PDATE={exp.planting(t.mp).pdate}. "
            f"Recorded fertilizer total {total:g} kg N/ha. Applications (kg N/ha): {', '.join(doses) or 'none'}."
        )
        if len(text) > 420:
            raise ValueError(f"Shorten the FileX summary for {path.name}.")
        baselines[f"data/{Path(files[-1]).name}"] = (text, site)
    return baselines


def calculated_attribute_docs(text, lines):
    """Keep comments on state variables scoped to their declaring class."""
    result = []
    for cls in ast.parse(text).body:
        if not isinstance(cls, ast.ClassDef):
            continue
        docs = {}
        for method in cls.body:
            if not isinstance(method, ast.FunctionDef) or method.name != "__init__":
                continue
            for node in method.body:
                if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                    continue
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                if not isinstance(target, ast.Attribute) or ast.unparse(target.value) != "self":
                    continue
                tail = lines[node.end_lineno - 1].encode()[node.end_col_offset:].decode().strip()
                if tail.startswith("# ") and 8 <= len(tail) <= 120:
                    docs[target.attr] = tail[2:]
        if docs:
            result.append((cls.lineno, cls.end_lineno, docs))
    return result


def calculations(root):
    """Index short, documented expressions from this wheel. No example or user code."""
    for path in sorted(root.rglob("*.py")):
        if path.name.startswith("_"):
            continue
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        attribute_docs = None
        for i, line in enumerate(lines[1:], 1):
            comment = lines[i-1].strip()
            if not comment.startswith("# ") or not 8 <= len(comment) <= 120:
                continue
            # An annotated calculation may be split across local intermediates.
            # Follow only adjacent assignments that consume the previous result.
            chain = []
            indent = len(line) - len(line.lstrip())
            for row in lines[i:i + 4]:
                source = row.strip()
                if "=" not in source or len(source) > 200 or len(row) - len(row.lstrip()) != indent:
                    break
                try:
                    node, = ast.parse(source).body
                except (SyntaxError, ValueError):
                    break
                if not isinstance(node, (ast.Assign, ast.AugAssign)):
                    break
                if chain:
                    if not any(isinstance(n, ast.Name) and n.id == target.id for n in ast.walk(node.value)):
                        break
                elif isinstance(node, ast.Assign) and not any(isinstance(n, ast.BinOp) for n in ast.walk(node.value)):
                    break
                if len("\n".join([*chain, source])) > 440:
                    break
                chain.append(source)
                target = node.targets[0] if isinstance(node, ast.Assign) else node.target
                if not isinstance(target, ast.Name):
                    break
            if not chain:
                continue
            source = str(path.relative_to(root)) + ":" + str(i + 1)
            expression = "\n".join(chain)
            yield [source, comment[2:], expression]
            # Index both labels independently: a declaration can identify the
            # result and units, while the local comment explains the operation.
            if isinstance(target, ast.Attribute) and ast.unparse(target.value) == "self":
                if attribute_docs is None:
                    attribute_docs = calculated_attribute_docs(text, lines)
                for start, end, docs in attribute_docs:
                    if start <= i + 1 <= end and target.attr in docs:
                        if docs[target.attr] != comment[2:]:
                            yield [source, docs[target.attr], expression]
                        break


def build(folder):
    sys.path.insert(0, str(ROOT / "src"))
    import cropsimpy
    from cropsimpy.core.overview import CROPD

    config = tomllib.loads((ROOT / "zensical.toml").read_text(encoding="utf-8"))["project"]
    entries = list(docs(cropsimpy))
    for _, name, _ in pkgutil.walk_packages(cropsimpy.__path__, "cropsimpy."):
        if not name.split(".")[-1].startswith("_"):
            entries.extend(docs(importlib.import_module(name)))
    # GETDESC tables in this package are the source for the output glossary.
    # Include both crop families, preserving the defining module of each entry.
    from cropsimpy.crops.crgro.evaluate import _DESCRIPTIONS
    from cropsimpy.crops.mzcer.opharv import DESCRIPTIONS
    seen = set()
    for module, table in (("crgro/evaluate", _DESCRIPTIONS), ("mzcer/opharv", DESCRIPTIONS)):
        for code, description in table.items():
            if (code, description) in seen:
                continue
            seen.add((code, description))
            entries.append(entry(code, "output", description, "/reference/cropsimpy/crops/" + module + "/"))
    baselines = example_baselines()
    # Follow the same filename mapping as the desktop and the web bundle.
    manifest = (ROOT / "desktop/examples.txt").read_text(encoding="utf-8").splitlines()
    bundled = {Path(line.split()[-1]).name: ROOT / line.split()[0] for line in manifest if line.strip()}
    catalog = {}
    for sample in json.loads((EXAMPLES / "examples.json").read_text(encoding="utf-8"))["examples"]:
        filename = sample["file"]
        summary = " ".join(sample[k] for k in ("crop", "topic", "title", "description"))
        source = (EXAMPLES / filename).read_text(encoding="utf-8")
        assets = sorted(set(re.findall(r"data/([\w.-]+\.\w+)", source)))
        if assets:
            summary += "\n" + ", ".join(assets)
        example = entry(f"scripts/{filename}", "example", summary, "/ide/examples/" + filename)
        example["crop"] = sample["crop"]
        example["heading"] = sample["topic"] + " " + sample["title"]
        tree = ast.parse(source)
        example["symbols"] = example_symbols(tree)
        example["writes"] = sorted({node.attr for node in ast.walk(tree)
                                    if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Store)})
        if setup := example_setup(tree):
            example["setup"] = setup
            genotypes = {Path(a).suffix: a for a in assets if repr("data/" + a) in setup}
            pair = (bundled[genotypes[".CUL"]], bundled[genotypes[".ECO"]] if ".ECO" in genotypes else None)
            if pair not in catalog:
                catalog[pair] = example_cultivars(*pair)
            example["cultivars"] = catalog[pair]
            for path, baseline in baselines.items():
                if f"Experiment.from_filex({path!r})" in setup:
                    example["baseline"], example["site"] = baseline
                    break
        entries.append(example)

    data = {"version": cropsimpy.__version__, "site": config["site_url"], "entries": entries,
            "experimentApi": experiment_api(), "cropNames": CROPD,
            "calculations": list(calculations(ROOT / "src" / "cropsimpy"))}
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    # Package releases can lag API changes in a preview. Identify this exact set of entries.
    filename = f"cropy-reference-{hashlib.sha256(payload).hexdigest()[:20]}.json"
    (folder / filename).write_bytes(payload)
    return filename


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
