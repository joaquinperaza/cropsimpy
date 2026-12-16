"""Configure public 0.x client builds only. Never use private credentials here."""

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = {
    "web": ROOT / "public/ide/cropy-access.js",
    "desktop": ROOT / "desktop/build/site/ide/cropy-access.js",
}


def configure(target, value):
    """Only overwrite the empty module in a disposable build, never the source tree."""
    source = ROOT / "website/ide/cropy-access.js"
    if (
        target.resolve() != target
        or target.samefile(source)
        or target.read_bytes() != source.read_bytes()
    ):
        raise SystemExit("Expected the unconfigured Cropy module in a fresh build.")
    package = json.loads((ROOT / "desktop/package.json").read_text(encoding="utf-8"))
    version = package["version"]
    if not version.startswith("0."):
        return
    keys = list(dict.fromkeys(line.strip() for line in value.splitlines() if line.strip()))
    if not keys or any(
        not (20 <= len(key) <= 512) or not key.isascii() or not key.isprintable() or " " in key
        for key in keys
    ):
        raise SystemExit("Expected one preview key per line. Check GEMINI_APIKEYS.")
    # The entire output is public. Do not log individual values or put them into Git.
    target.write_text("export const previewKeys = " + json.dumps(keys) + ";\n", encoding="utf-8")


if __name__ == "__main__":
    configure(TARGETS[sys.argv[1]], os.environ.get("GEMINI_APIKEYS", ""))
