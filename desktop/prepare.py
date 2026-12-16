"""Stage an offline editor and a private, relocatable CPython installation."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BUILD = HERE / "build"
NATIVE = BUILD / "native"
SITE = BUILD / "site"
PYTHON = "3.13.18"
INTERPRETER = NATIVE / "python" / ("python.exe" if sys.platform == "win32" else "bin/python3.13")


def prepare_interpreter():
    tools = BUILD / "tools"
    subprocess.run(["uv", "python", "install", "--no-bin", "--install-dir", tools, PYTHON], check=True)
    distribution, = tools.glob(f"cpython-{PYTHON}-*")
    target = NATIVE / "python"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(distribution, target, symlinks=sys.platform != "win32")
    # Install only into the copied runtime. Never change the user's Python or the build host.
    packages = target / ("Lib/site-packages" if sys.platform == "win32" else "lib/python3.13/site-packages")
    install = ["uv", "pip", "install", "--python", INTERPRETER, "--target", packages, "--link-mode", "copy"]
    subprocess.run([*install, "--only-binary", ":all:", "-r", HERE / "requirements.txt"], check=True)
    subprocess.run([*install, ROOT], check=True)
    # Ignore scripts with absolute build-machine paths. The app starts the interpreter itself.
    shutil.rmtree(packages / "bin", ignore_errors=True)
    for link in packages.glob("cropsimpy-*.dist-info/direct_url.json"):
        link.unlink()
    subprocess.run([INTERPRETER, "-I", "-B", "-c",
                    "import cropsimpy, numpy, pandas, scipy, matplotlib, jedi, pip, tqdm; print(cropsimpy.__version__)"],
                   check=True)


def prepare_site():
    if SITE.exists():
        shutil.rmtree(SITE)
    ide = SITE / "ide"
    runtime = SITE / "_runtime"
    files = runtime / "files"
    files.mkdir(parents=True)
    shutil.copytree(ROOT / "website/ide", ide, ignore=shutil.ignore_patterns("drive*.js", "drive*.json", "__pycache__"))
    html = ide / "index.html"
    lines = html.read_text(encoding="utf-8").splitlines()
    html.write_text("\n".join(s for s in lines if "accounts.google.com/gsi/client" not in s) + "\n", encoding="utf-8")
    for source in (HERE / "examples.txt").read_text().splitlines():
        name, *rename = source.split()
        shutil.copy2(ROOT / name, files / (rename[0] if rename else Path(name).name))
    shutil.copytree(ROOT / "website/data", files, dirs_exist_ok=True)
    for filename in ["LICENSE", "NOTICE"]:
        shutil.copy2(ROOT / filename, NATIVE / filename)
    for filename in ["webrun.py", "webrun_backend.py", "webrun_inputs.py"]:
        shutil.copy2(ROOT / "website/runtime" / filename, NATIVE / filename)
    for filename in ["runner.py", "session_packages.py"]:
        shutil.copy2(HERE / filename, NATIVE / filename)
    editor = HERE / "node_modules/monaco-editor"
    monaco = runtime / "monaco"
    shutil.copytree(editor / "min/vs", monaco / "vs")
    worker, = (monaco / "vs/assets").glob("editor.worker-*.js")
    shutil.copy2(worker, monaco / "editor.worker.js")
    for filename in ["LICENSE", "ThirdPartyNotices.txt"]:
        shutil.copy2(editor / filename, monaco / filename)
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    reference = subprocess.check_output(
        [sys.executable, ROOT / "website/build_reference.py", runtime], text=True
    ).strip()
    manifest = {
        "ideVersion": json.loads((HERE / "package.json").read_text(encoding="utf-8"))["version"],
        "reference": reference,
        "python": PYTHON,
        "wheel": f"cropsimpy-{version}-py3-none-any.whl",
        "packages": ["numpy", "pandas", "matplotlib", "scipy", "jedi", "tqdm"],
        "files": sorted(p.name for p in files.iterdir() if p.is_file()),
    }
    (runtime / "runtime.json").write_text(json.dumps(manifest, indent=2))
    (runtime / "THIRD-PARTY.txt").write_text(
        "See native/NOTICE, native/LICENSE and the dependency licenses in native/python.\n"
        "Monaco Editor: see monaco/LICENSE and monaco/ThirdPartyNotices.txt.\n"
        "Electron: see LICENSE.electron.txt and LICENSES.chromium.html.\n")
    subprocess.run(["node", "-e", """
        const fs = require("fs");
        const {Resvg} = require("@resvg/resvg-js");
        const icon = new Resvg(fs.readFileSync("../website/ide/icon.svg"), {fitTo:{mode:"width",value:1024}});
        fs.writeFileSync("build/icon.png",icon.render().asPng());
    """], cwd=HERE, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--site-only", action="store_true", help="Reuse an existing staged interpreter")
    if not parser.parse_args().site_only:
        prepare_interpreter()
    prepare_site()
