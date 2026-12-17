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
    # Callable defaults include a process address, which Windows prints in upper case.
    text = re.sub(r" at 0x[0-9a-fA-F]+>", ">", text)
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


def example_setup(source):
    """Index concrete SDK calls from a runnable example, without executing its code."""
    names = {
        "Experiment.from_filex": "experiment", "Weather.from_wth": "weather",
        "Soil.from_sol": "soil", "Cultivar.from_cul": "cultivar",
        "Ecotype.from_eco": "ecotype", "Species.from_spe": "species",
    }
    calls = {}
    for node in ast.walk(ast.parse(source)):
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
    return "\n".join(setup)


def example_cultivars(cul, eco):
    """Offer up to six distinct named cultivars in the order of this example's CUL."""
    from cropsimpy.crops.genotype import Cultivar, Ecotype

    # The SDK loads one VAR# at a time. Discover just those IDs in the bundled
    # file and let the same SDK as the IDE read the records and coefficients.
    ids = re.findall(r"^([A-Za-z0-9]{6})[ \t]", cul.read_text(encoding="latin-1"), re.M)
    generic = re.compile(r"\b(?:DEFAULT|DFAULT|MINIMA|MAXIMA|GENERIC|GROUP|GDD|SEASON)\b", re.I)
    result = []
    names = set()
    for identifier in dict.fromkeys(ids):
        variety = Cultivar.from_cul(cul, identifier)
        name = variety.name.casefold()
        if not name or name in names or generic.search(name) or not variety.coefficients:
            continue
        if not variety.eco or variety.eco == "DFAULT":
            continue
        try:
            ecotype = Ecotype.from_eco(eco, variety.eco)
        except KeyError:
            continue
        # CROPGRO may return DFAULT when the requested ecotype is missing.
        if ecotype.id != variety.eco or not ecotype.coefficients:
            continue
        result.append({"id": variety.id, "name": variety.name, "eco": ecotype.id})
        names.add(name)
        if len(result) == 6:
            break
    return result


def example_baselines():
    """Summarize the bundled FileX records before any script modifies them."""
    from cropsimpy.core.dates import from_yrdoy
    from cropsimpy.core.simulation import simulation_start
    from cropsimpy.management import Experiment

    files = (
        "inputs/KSAS8101.WHX", "inputs/IEBR8201.BAX", "inputs/UFGA8201.MZX",
        "soybean/CLMO8501/CLMO8501.SBX", "canola/NOTH1201/NOTH1201.CNX",
    )
    baselines = {}
    for relative in files:
        path = ROOT / "tests/data" / relative
        exp = Experiment.from_filex(path)
        t = exp.treatments[0]
        general = exp.simulation_control(t.sm).general
        start = from_yrdoy(simulation_start(exp, t))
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
        total = sum(app.famn for app in applications)
        text = (
            f"Unmodified {path.name} at {exp.general.site.strip()}, treatment n={t.n} "
            f"(SM={t.sm}, IC={t.ic}, MP={t.mp}, MF={t.mf}, MI={t.mi}, CU={t.cu}). "
            f"Recorded irrigation {recorded_mm:g} mm. START={general.start}, SDATE={general.sdate}, simulation starts {start}. "
            f"Soil ICDAT={initial.icdat if initial else 'absent'}, planting PDATE={exp.planting(t.mp).pdate}. "
            f"Recorded fertilizer total {total:g} kg N/ha. Applications (kg N/ha): {', '.join(doses) or 'none'}."
        )
        if len(text) > 420:
            raise ValueError(f"Shorten the FileX summary for {path.name}.")
        baselines[f"data/{path.name}"] = text
    return baselines


def build(folder):
    sys.path.insert(0, str(ROOT / "src"))
    import cropsimpy

    config = tomllib.loads((ROOT / "zensical.toml").read_text(encoding="utf-8"))["project"]
    entries = list(docs(cropsimpy))
    for _, name, _ in pkgutil.walk_packages(cropsimpy.__path__, "cropsimpy."):
        if not name.split(".")[-1].startswith("_"):
            entries.extend(docs(importlib.import_module(name)))
    baselines = example_baselines()
    inputs = ROOT / "tests/data/inputs"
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
        if setup := example_setup(source):
            example["setup"] = setup
            genotypes = {Path(a).suffix: a for a in assets if repr("data/" + a) in setup}
            pair = (inputs / genotypes[".CUL"], inputs / genotypes[".ECO"])
            if pair not in catalog:
                catalog[pair] = example_cultivars(*pair)
            example["cultivars"] = catalog[pair]
            for path, baseline in baselines.items():
                if f"Experiment.from_filex({path!r})" in setup:
                    example["baseline"] = baseline
                    break
        entries.append(example)

    data = {"version": cropsimpy.__version__, "site": config["site_url"], "entries": entries}
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    # Package releases can lag API changes in a preview. Identify this exact set of entries.
    filename = f"cropy-reference-{hashlib.sha256(payload).hexdigest()[:20]}.json"
    (folder / filename).write_bytes(payload)
    return filename


if __name__ == "__main__":
    print(build(Path(sys.argv[1])))
