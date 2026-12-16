"""Optional binary primitives. The translated models and their precision are shared."""

import os
from importlib import import_module

native = None
if os.environ.get("CROPSIMPY_DISABLE_NATIVE") != "1":
    try:
        native = import_module("._cast", __package__)
    except ModuleNotFoundError as exc:
        # A missing extension is normal for portable wheels. Surface broken builds.
        if exc.name != f"{__package__}._cast":
            raise

ENABLED = native is not None
