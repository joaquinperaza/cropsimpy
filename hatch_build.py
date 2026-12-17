"""Hatch wheel hook for optional CPython or cross-compiled numerical primitives."""

import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from hatchling.builders.hooks.plugin.interface import BuildHookInterface


class NativeWheel(BuildHookInterface):
    def dependencies(self):
        if os.environ.get("CROPSIMPY_BUILD_NATIVE") == "1" and not os.getenv(
            "CROPSIMPY_NATIVE_FILE"
        ):
            return ["setuptools>=75"]
        return []

    def initialize(self, version, build_data):
        if version == "editable":
            return
        binary = os.getenv("CROPSIMPY_NATIVE_FILE")
        tag = os.getenv("CROPSIMPY_NATIVE_TAG")
        if binary:
            path = Path(binary).resolve(strict=True)
            if not tag or not path.name.startswith("_cast.") or path.suffix not in {".so", ".pyd"}:
                raise ValueError(
                    "Cross builds need an _cast binary and a complete native wheel tag"
                )
        elif os.getenv("CROPSIMPY_BUILD_NATIVE") == "1":
            self._temp = TemporaryDirectory()
            path = self._compile(Path(self._temp.name))
        elif tag:
            raise ValueError("CROPSIMPY_NATIVE_TAG requires a binary")
        else:
            return
        if tag:
            from packaging.tags import parse_tag

            if len(tag.split("-")) != 3 or any(
                t.platform == "any" or t.abi == "none" for t in parse_tag(tag)
            ):
                raise ValueError("Expected an interpreter-ABI-platform wheel tag")
            build_data["tag"] = tag
        else:
            build_data["infer_tag"] = True
        build_data["pure_python"] = False
        build_data["force_include"][str(path)] = f"cropsimpy/core/{path.name}"

    def _compile(self, temp):
        from setuptools import Distribution, Extension
        from setuptools.command.build_ext import build_ext

        flags = (
            ["/O2", "/std:c11", "/fp:strict"]
            if sys.platform == "win32"
            else ["-O3", "-fno-fast-math", "-ffp-contract=off"]
        )
        ext = Extension("cropsimpy.core._cast", ["native/_cast.c"], extra_compile_args=flags)
        command = build_ext(Distribution({"ext_modules": [ext]}))
        command.build_lib = str(temp / "lib")
        command.build_temp = str(temp / "obj")
        command.ensure_finalized()
        command.run()
        return Path(command.get_ext_fullpath(ext.name)).resolve(strict=True)

    def finalize(self, version, build_data, artifact_path):
        if hasattr(self, "_temp"):
            self._temp.cleanup()
