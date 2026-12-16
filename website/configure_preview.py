"""Set the public Cropy endpoint. Shared credentials belong exclusively to the Worker."""

import json
import os
import re
import sys
from pathlib import Path


def configure(target: Path, endpoint: str) -> None:
    if endpoint and not re.fullmatch(
        r"https://cropsimpy-assistant\.[a-z0-9-]+\.workers\.dev/chat", endpoint
    ):
        raise ValueError("Use the /chat URL from the Cropy assistant workflow.")
    target.write_text(json.dumps({"endpoint": endpoint}), encoding="utf-8")


if __name__ == "__main__":
    configure(Path(sys.argv[1]) / "assistant-config.json", os.getenv("GEMINI_PROXY_URL", "").strip())
