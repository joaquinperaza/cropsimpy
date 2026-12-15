"""Notebook-style installs in a private environment for one desktop session."""

import importlib
import importlib.metadata
import io
import os
import re
import shlex
import subprocess
import sys
import tokenize
import venv
from pathlib import Path

from packaging.requirements import Requirement

COMMAND = re.compile(r"^[ \t]*[%!]?pip[ \t]+install\b(.*)$", re.M)


def translate_installs(source):
    """Keep line numbers and control flow intact. Never evaluate a line while parsing."""
    if not COMMAND.search(source):
        return source
    lines = source.splitlines(keepends=True)
    first = True
    try:
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type in (tokenize.INDENT, tokenize.DEDENT, tokenize.COMMENT, tokenize.NL):
                continue
            if first and token.string in ("%", "!", "pip"):
                row, col = token.start
                line = lines[row - 1]
                match = COMMAND.match(line)
                if match:
                    args = match[1].strip()
                    lines[row - 1] = line[:col] + f"__cropsimpy_install__({args!r})" + line[match.end():]
            first = token.type == tokenize.NEWLINE
    except (tokenize.TokenError, IndentationError):
        # Let the normal parser report invalid Python with its original filename.
        pass
    return "".join(lines)


def satisfied(spec):
    requirement = Requirement(spec)
    if requirement.url:
        raise ValueError("Use a PyPI project name or a .whl file from the workspace.")
    if requirement.extras:
        return False
    try:
        version = importlib.metadata.version(requirement.name)
    except importlib.metadata.PackageNotFoundError:
        return False
    return requirement.specifier.contains(version, prereleases=True)


class SessionPackages:
    def __init__(self, workspace):
        self.workspace = workspace
        self.env = workspace.parent / "packages"
        self.python = None
        lib = "Lib" if os.name == "nt" else f"lib/python{sys.version_info.major}.{sys.version_info.minor}"
        self.site = str(self.env / lib / "site-packages")

    def activate(self):
        if self.python is not None and self.site not in sys.path:
            index = next((i for i, path in enumerate(sys.path) if path.endswith("site-packages")), len(sys.path))
            sys.path.insert(index, self.site)

    def install(self, arguments):
        specs = []
        options = []
        needed = False
        for word in shlex.split(arguments, comments=True):
            if word in ("-q", "--quiet", "--no-deps", "--no-index"):
                options.append(word)
            elif word.startswith("-"):
                raise ValueError(f"Unsupported pip option {word}. Packages are installed for this session only.")
            elif word.lower().endswith(".whl"):
                wheel = Path(word).resolve()
                # Windows temporary paths can use a short name such as RUNNER~1.
                # Compare canonical paths on both sides of the workspace boundary.
                if not wheel.is_relative_to(self.workspace.resolve()) or not wheel.is_file():
                    raise ValueError(f"Wheel not found in this workspace: {word}")
                specs.append(str(wheel))
                needed = True
            else:
                if not satisfied(word):
                    needed = True
                specs.append(word)
        if not specs:
            raise ValueError("Provide a package name, for example %pip install tqdm")
        if not needed:
            return
        if self.python is None:
            # Reuse the app's scientific stack. pip can only write into this venv.
            venv.EnvBuilder(system_site_packages=True, symlinks=os.name != "nt").create(self.env)
            self.python = self.env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            self.activate()
        print(f"Installing {arguments} for this Python session…", flush=True)
        result = subprocess.run(
            [str(self.python), "-I", "-B", "-X", "utf8", "-m", "pip", "--isolated",
             "--require-virtualenv", "--disable-pip-version-check", "--no-input", "install",
             "--progress-bar", "off", *options, *specs],
            cwd=self.env, env={**os.environ, "PIP_CONFIG_FILE": os.devnull},
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.stdout:
            print(result.stdout.rstrip(), flush=True)
        importlib.invalidate_caches()
        if result.returncode:
            raise ImportError("pip could not complete the installation. See the pip output above.")
