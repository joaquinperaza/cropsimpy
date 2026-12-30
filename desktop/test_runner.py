"""Exercise the real native worker through its line-oriented protocol."""

import base64
import hashlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
import zipfile
from pathlib import Path

RUNNER = Path(__file__).resolve().with_name("runner.py")


def encoded(data):
    return base64.b64encode(data if isinstance(data, bytes) else data.encode()).decode()


def run(code, files=None, *, fresh=True, filename="main.py"):
    code = textwrap.dedent(code)
    files = {filename: code, **(files or {})}
    return {
        "type": "run",
        "code": code,
        "filename": filename,
        "files": {name: encoded(data) for name, data in files.items()},
        "fresh": fresh,
    }


def output(events, stream="stdout"):
    return "".join(event["text"] for event in events if event.get("stream") == stream)


def example_wheel():
    """Build a dependency-free wheel to exercise real pip without reaching PyPI."""
    info = "cropsimpy_install_demo-1.0.dist-info"
    files = {
        "cropsimpy_install_demo.py": b"answer = 42\n",
        f"{info}/METADATA": b"Metadata-Version: 2.1\nName: cropsimpy-install-demo\nVersion: 1.0\n",
        f"{info}/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as wheel:
        records = []
        for name, data in files.items():
            wheel.writestr(name, data)
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            records.append(f"{name},sha256={digest},{len(data)}\n")
        wheel.writestr(f"{info}/RECORD", "".join(records) + f"{info}/RECORD,,\n")
    return buffer.getvalue()


class TestRunner(unittest.TestCase):
    def request(self, *messages):
        lines = [
            json.dumps(dict(message, id=i), ensure_ascii=False) + "\n"
            for i, message in enumerate(messages)
        ]
        with tempfile.TemporaryDirectory() as cwd:
            result = subprocess.run(
                [sys.executable, "-I", "-u", str(RUNNER)],
                check=False,
                cwd=cwd,
                input="".join(lines),
                encoding="utf-8",
                capture_output=True,
                timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse(list(Path(cwd).iterdir()))
        events = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual(events[0], {"type": "status", "text": "Ready"})
        return [[event for event in events if event.get("id") == i] for i in range(len(lines))]

    def test_linked_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "meteo.csv"
            source.write_bytes(b"date;tmax\n2025-09-01;25\n")
            info = source.stat()
            item = {
                "name": source.name,
                "source": str(source),
                "size": info.st_size,
                "modified": info.st_mtime_ns // 1_000_000,
            }
            script = run("""
                from pathlib import Path
                path = Path("linked/meteo.csv")
                print(path.read_text().strip())
                _ = Path("out.txt").write_text("done")
            """)
            normal, stale, invalid, removed = self.request(
                dict(script, linked=[item]),
                dict(script, linked=[dict(item, size=0)]),
                dict(script, linked=[dict(item, name="../elsewhere.csv")]),
                run('from pathlib import Path; print(Path("linked").exists())'),
            )
            self.assertEqual(normal[-1]["type"], "done", normal)
            self.assertEqual(normal[-1]["changed"], {"out.txt": encoded("done")})
            self.assertEqual(output(normal), source.read_text())
            self.assertIn("has changed", stale[-1]["text"])
            self.assertIn("Invalid", invalid[-1]["text"])
            self.assertEqual(output(removed), "False\n")

    def test_namespace_async_streams_and_recovery(self):
        first, selected, fresh, after = self.request(
            run("""
                import asyncio, os, sys
                await asyncio.sleep(0)
                os.write(1, b"non-protocol output")
                print("año")
                print("mensaje", file=sys.stderr)
                x = 42
                display([{"valor": x}], title="Valores")
            """),
            run("x + 1", fresh=False),
            run("x + 1"),
            run("print('recovered')"),
        )
        self.assertEqual(output(first), "año\n")
        self.assertEqual(output(first, "stderr"), "mensaje\n")
        table = next(e["table"] for e in first if e["type"] == "table")
        self.assertEqual(table["rows"], [["42"]])
        self.assertEqual(table["title"], "Valores")
        self.assertEqual(output(selected), "43\n")
        self.assertEqual(fresh[-1]["pythonType"], "NameError")
        self.assertIn('File "main.py", line 1', fresh[-1]["text"])
        self.assertNotIn("runner.py", fresh[-1]["text"])
        self.assertEqual(after[-1]["type"], "done")

    def test_pip_workspace_wheel_survives_fresh_run(self):
        wheel = "packages/cropsimpy_install_demo-1.0-py3-none-any.whl"
        first, fresh = self.request(
            run(
                f"%pip install {wheel}\nfrom cropsimpy_install_demo import answer\nprint(answer)",
                {wheel: example_wheel()},
            ),
            run("""
                import sys
                sys.modules.pop("cropsimpy_install_demo", None)
                from cropsimpy_install_demo import answer
                print(answer)
            """),
        )
        for events in (first, fresh):
            self.assertEqual(events[-1]["type"], "done", str(events[-1])[:500])
            self.assertIn("42\n", output(events))
            self.assertEqual(events[-1]["changed"], {})
            self.assertEqual(events[-1]["deleted"], [])

    def test_pip_conditional_and_bundled_tqdm(self):
        (events,) = self.request(
            run(
                """
                import sys
                from unittest.mock import patch
                with patch("subprocess.Popen", side_effect=AssertionError("unexpected pip")):
                    if sys.platform == "emscripten":
                        try:
                            %pip install not-in-desktop-app
                        except ImportError:
                            pass
                    %pip install -q tqdm==4.67.1
                from tqdm import __version__
                print(__version__)
            """,
                filename="ajuste.py",
            )
        )
        self.assertEqual(events[-1]["type"], "done", events)
        self.assertIn("4.67.1\n", output(events))

    def test_pip_preserves_literals_comments_and_traceback_lines(self):
        (events,) = self.request(
            run(
                '''\
                text = """
                %pip install --user literal
                """
                # %pip install --target ignore
                print(text.strip())
                if False:
                    %pip install unused
                raise RuntimeError("after the magic")
                ''',
                filename="ajuste.py",
            )
        )
        self.assertEqual(output(events), "%pip install --user literal\n")
        self.assertEqual(events[-1]["pythonType"], "RuntimeError")
        self.assertIn('File "ajuste.py", line 8', events[-1]["text"])

    def test_pip_rejects_destination_options_before_launching(self):
        for option in ("--target other", "--user"):
            with self.subTest(option=option):
                (events,) = self.request(
                    run(f"""
                        from unittest.mock import patch
                        with patch("subprocess.Popen", side_effect=AssertionError("unexpected pip")):
                            %pip install {option} tqdm
                    """)
                )
                self.assertEqual(events[-1]["pythonType"], "ValueError", events)

    def test_workspace_imports_edits_and_binary_changes(self):
        first, rerun = self.request(
            run(
                """
                from pathlib import Path
                import helper
                print(helper.x, Path(__file__).name)
                Path('input.bin').rename('output.bin')
                Path('sub/auxiliary.csv').write_text('abc', encoding='utf-8')
            """,
                {"sub/helper.py": "x = 5", "input.bin": b"\x00\xff"},
                filename="sub/script.py",
            ),
            run("import helper\nhelper.x", {"sub/helper.py": "x = 8"}, filename="sub/script.py"),
        )
        self.assertEqual(output(first), "5 script.py\n3\n")  # Final expression returns the bytes written.
        self.assertEqual(first[-1]["deleted"], ["input.bin"])
        self.assertEqual(
            first[-1]["changed"],
            {"sub/auxiliary.csv": encoded("abc"), "output.bin": encoded(b"\x00\xff")},
        )
        self.assertGreaterEqual(first[-1]["seconds"], 0)
        self.assertEqual(output(rerun), "8\n")
        self.assertEqual(rerun[-1]["changed"], {})

    def test_path_rejection_and_system_exit(self):
        bad, windows, backslash, absolute, exit_event, recovery = self.request(
            run("print('unexpected')", {"../escape": ""}),
            run("pass", {"C:/escape": ""}),
            run("pass", {"..\\escape": ""}),
            run("pass", filename="/outside.py"),
            run("raise SystemExit(2)"),
            run("print('safe')"),
        )
        for events in (bad, windows, backslash, absolute):
            self.assertEqual(events[-1]["pythonType"], "ValueError")
            self.assertEqual(output(events), "")
        self.assertEqual(exit_event[-1]["pythonType"], "SystemExit")
        self.assertEqual(output(recovery), "safe\n")

    @unittest.skipIf(os.name == "nt", "Creating a symbolic link can require administrator access")
    def test_no_links_or_pipes_in_changes(self):
        first, second = self.request(
            run("""
                from pathlib import Path
                import os
                Path('pointer').symlink_to(Path(__file__))
                Path('loop').symlink_to(Path.cwd(), target_is_directory=True)
                os.mkfifo("pipe")
            """),
            run("pass", {"pointer": "plain file"}),
        )
        self.assertEqual(first[-1]["changed"], {})
        self.assertEqual(second[-1]["changed"], {})

    def test_process_pool_spawn(self):
        (events,) = self.request(
            run("""
            from concurrent.futures import ProcessPoolExecutor
            from multiprocessing import get_context

            def square(n):
                return n * n

            if __name__ == "__main__":
                with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool:
                    print(list(pool.map(square, [1, 2, 3])))
        """)
        )
        self.assertEqual(output(events), "[1, 4, 9]\n", events)

    def test_spawn_with_top_level_await_and_conditional_pip(self):
        # Nuola's coordinator is an IDE script. Only the importable worker should be
        # loaded by spawn, while the original ajuste.py remains available for hashing.
        request = run(
            """
            import asyncio, multiprocessing, sys
            from concurrent.futures import ProcessPoolExecutor
            from paralelo import batch

            if sys.platform == "emscripten":
                %pip install tqdm==4.67.1
            with ProcessPoolExecutor(1, mp_context=multiprocessing.get_context("spawn")) as pool:
                result = await asyncio.get_running_loop().run_in_executor(pool, batch, 21)
                print(*result)
            """,
            {
                "paralelo.py": (
                    "from hashlib import sha256\n"
                    "from pathlib import Path\n"
                    "def batch(n):\n"
                    "    return 2*n, sha256(Path('ajuste.py').read_bytes()).hexdigest()\n"
                )
            },
            filename="ajuste.py",
        )
        (events,) = self.request(request)
        self.assertEqual(events[-1]["type"], "done", events)
        digest = hashlib.sha256(request["code"].encode()).hexdigest()
        self.assertEqual(output(events), f"42 {digest}\n")
        self.assertEqual(events[-1]["changed"], {})
        self.assertEqual(events[-1]["deleted"], [])

    @unittest.skipUnless(importlib.util.find_spec("jedi"), "Requires the desktop Jedi package")
    def test_editor_queries(self):
        complete, help_at, signatures = self.request(
            {"type": "complete", "code": "str.up", "line": 1, "column": 6},
            {"type": "help", "code": "len", "line": 1, "column": 2},
            {"type": "signatures", "code": "len(", "line": 1, "column": 4},
        )
        self.assertIn("upper", [item["name"] for item in complete[-1]["value"]])
        self.assertTrue(help_at[-1]["value"]["doc"])
        self.assertTrue(signatures[-1]["value"][0]["label"].startswith("len("))

    @unittest.skipUnless(importlib.util.find_spec("jedi"), "Requires the desktop Jedi package")
    def test_editor_field_comments(self):
        code = """\
from dataclasses import dataclass
@dataclass
class Layer:
    # A comment about the group below
    level: int
    depth: float = 0.0  # base of the layer, cm
    texture: list = (
        None
    )  # names, "a # b"
    code: int = 0  # noqa: E501
    def __init__(self):
        self.water = 1  # water, mm
    def base(self):
        \"\"\"The base.\"\"\"
        return 1  # not documentation
local = 1  # not documentation
layer = Layer()
"""
        line = code.count("\n") + 1

        def ask(kind, expression, **extra):
            return {
                "type": kind,
                "code": code + expression,
                "line": line,
                "column": len(expression),
                **extra,
            }

        expected = {
            "level": None,
            "depth": "base of the layer, cm",
            "texture": 'names, "a # b"',
            "code": None,
            "water": "water, mm",
            "base": "base()\n\nThe base.",
        }
        replies = self.request(
            *(ask("describe", "layer.", name=name) for name in expected),
            ask("describe", "loc", name="local"),
            ask("describe", "layer.", name="missing"),
            ask("help", "layer.depth"),
            ask("help", "layer.level"),
        )
        values = [events[-1]["value"] for events in replies]
        self.assertEqual(dict(zip(expected, values, strict=False)), expected)
        self.assertEqual(values[-4:-2], [None, None])
        self.assertEqual(values[-2]["doc"], "base of the layer, cm")
        self.assertIsNone(values[-1])

    @unittest.skipUnless(importlib.util.find_spec("matplotlib"), "Requires desktop Matplotlib")
    def test_figures_on_show_and_completion(self):
        (events,) = self.request(
            run("""
            import matplotlib.pyplot as plt
            plt.plot([1, 2])
            plt.show()
            plt.plot([2, 1]);
        """)
        )
        plots = [base64.b64decode(e["png"]) for e in events if e["type"] == "figure"]
        self.assertEqual(len(plots), 2, str(events[-1])[:500])
        self.assertTrue(all(png.startswith(b"\x89PNG\r\n\x1a\n") for png in plots))
        self.assertEqual(events[-1]["type"], "done")


if __name__ == "__main__":
    unittest.main()
