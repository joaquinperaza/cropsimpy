"""Exercise the real native worker through its line-oriented protocol."""

import base64
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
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
