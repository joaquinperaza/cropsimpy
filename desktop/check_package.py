"""Check that electron-builder actually shipped a relocatable runtime and editor."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from test_runner import encoded, example_wheel

installer = Path("dist") / sys.argv[1]
if not installer.is_file() or installer.stat().st_size < 10_000_000:
    raise SystemExit(f"Missing or incomplete installer: {installer}")
pattern = "mac*/*.app/Contents/Resources/native" if sys.platform == "darwin" else "*-unpacked/resources/native"
resources, = Path("dist").glob(pattern)
python = resources / "python" / ("python.exe" if sys.platform == "win32" else "bin/python3.13")
if not (resources.parent / "app.asar").is_file():
    raise SystemExit("Missing packaged editor")
wheel = "packages/cropsimpy_install_demo-1.0-py3-none-any.whl"
script = f"""import sys, cropsimpy, scipy, matplotlib, pandas, numpy, jedi
assert sys.implementation.name == 'cpython'
assert sys.platform != 'emscripten'
%pip install tqdm==4.67.1
import tqdm
assert tqdm.__version__ == '4.67.1'
%pip install --no-index {wheel}
from cropsimpy_install_demo import answer
assert answer == 42
print('packaged-native-ok', sys.executable, cropsimpy.__version__)
"""
with tempfile.TemporaryDirectory() as cwd:
    result = subprocess.run(
        [python.resolve(), "-I", "-B", "-u", "-X", "utf8", (resources / "runner.py").resolve()],
        cwd=cwd, text=True, encoding="utf-8", capture_output=True, check=True, timeout=120,
        input=json.dumps(dict(type="run", id=1, code=script, filename="main.py",
                              files={wheel: encoded(example_wheel())})) + "\n",
    )
    print(result.stdout)
    events = [json.loads(line) for line in result.stdout.splitlines()]
    if events[-1]["type"] != "done" or "packaged-native-ok" not in result.stdout:
        raise SystemExit("The packaged interpreter failed its native import test")
