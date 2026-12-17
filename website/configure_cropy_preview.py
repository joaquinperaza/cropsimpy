"""Configure public 0.x client builds only. Never use private credentials here."""

import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TARGETS = {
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


def configure_qwen(public, sitekey):
    """Opt in to hosted Cropy only in a fresh Web IDE export. Pass the public widget sitekey."""
    if not re.fullmatch(r"0x[\w-]{20,26}", sitekey, re.ASCII):
        raise SystemExit("Expected a public Cloudflare Turnstile sitekey.")
    manifest = public / "_runtime/runtime.json"
    html = public / "ide/index.html"
    access = public / "ide/cropy-access.js"
    if any(p.resolve() != p for p in (manifest, html, access)) or (
        access.read_bytes() != (ROOT / "website/ide/cropy-access.js").read_bytes()
    ):
        raise SystemExit("Expected a fresh Web IDE export without shared keys.")
    runtime = json.loads(manifest.read_text(encoding="utf-8"))
    content = html.read_text(encoding="utf-8")
    if "cropyEndpoint" in runtime or "Content-Security-Policy" in content or content.count("<head>") != 1:
        raise SystemExit("Expected an unconfigured Web IDE export.")
    runtime.update(cropyEndpoint="https://cropy.agronomia.uy/v1/chat", cropySitekey=sitekey)
    policy = (
        "base-uri 'self'; object-src 'none'; worker-src 'self' blob:; "
        "script-src 'self' https://accounts.google.com https://challenges.cloudflare.com "
        "https://www.googletagmanager.com; "
        "frame-src 'self' https://accounts.google.com https://challenges.cloudflare.com; "
        "connect-src 'self' https://accounts.google.com https://www.googleapis.com "
        "https://*.googleusercontent.com https://challenges.cloudflare.com https://cropy.agronomia.uy "
        "https://*.googletagmanager.com https://*.google-analytics.com "
        "https://*.analytics.google.com"
    )
    meta = f'<meta http-equiv="Content-Security-Policy" content="{policy}" />'
    html.write_text(content.replace("<head>", "<head>\n    " + meta), encoding="utf-8")
    manifest.write_text(json.dumps(runtime) + "\n", encoding="utf-8")


if __name__ == "__main__":
    sitekey = os.environ.get("CROPY_TURNSTILE_SITEKEY", "").strip()
    if sys.argv[1] == "web":
        configure_qwen(ROOT / "public", sitekey)
    else:
        configure(TARGETS[sys.argv[1]], os.environ.get("GEMINI_APIKEYS", ""))
