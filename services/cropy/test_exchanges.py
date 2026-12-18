"""Offline checks for the limited visible exchange archive."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from policy import DAY, Policy


CHAT = "0123456789abcdef" * 2
OTHER = "f" * 32


class Exchanges(unittest.TestCase):
    def setUp(self):
        self.now = 200 * DAY + 12
        self.policy = Policy(clock=lambda: self.now)
        self.addCleanup(self.policy.db.close)

    def rows(self):
        return self.policy.db.execute(
            "SELECT chat, question, answer, outcome, tools, expires_day FROM exchanges ORDER BY id"
        ).fetchall()

    def test_only_visible_pair_and_status_no_session_or_hint(self):
        question = "Hacé soja y trigo con 35 kg/ha. 2026-06-15, 16/06/2026, 20260616, 2026166"
        answer = "lat = -34.35\nprint(result.summary['HWAM'])\n12 345 678 kg/ha, 5.23 mm"
        row = self.policy.record_exchange(CHAT, question, answer)
        self.policy.record_exchange(CHAT, "y maíz?", "sí")
        self.policy.record_exchange(OTHER, "y maíz?", "sí")
        first, second, third = self.rows()
        self.assertIsInstance(row, int)
        self.assertEqual(first[0], second[0])
        self.assertNotEqual(first[0], third[0])
        self.assertNotEqual(first[0], self.policy.identity(CHAT))
        self.assertNotIn(CHAT, "\n".join(self.policy.db.iterdump()))
        self.assertEqual(first[1:], (question, answer, "answered", "[]", 230))
        columns = [c[1] for c in self.policy.db.execute("PRAGMA table_info(exchanges)")]
        self.assertEqual(columns, ["id", "chat", "question", "answer", "outcome", "tools", "expires_day"])
        self.assertEqual(self.policy.db.execute("PRAGMA secure_delete").fetchone()[0], 1)
        self.assertEqual(self.policy.db.execute("SELECT * FROM lessons").fetchall(), [])

    def test_redaction_preserves_crop_values_and_code(self):
        question = ("Me llamo José de la Cruz y tengo 25 ha. jl+datos@campo.example, +598 99 123 456. "
                    "Mi nombre es maria perez. Soy Nicolás García. Tel: 098123456\n"
                    "fecha,lluvia\n2026-09-02,0.35\n/Users/juanl/data.csv /home/marcos/work\n"
                    "GEMINI_API_KEY='private-value' token=tok-12345 clave: ejemplo-privado")
        answer = (r"Hola José. I'm Anne-Marie O'Neil. My name is Leo Fox. C:\Users\Anna Lane\docs\wheat.py"
                  "\nBearer xxxx.yyyy.zzzz data:image/png;base64,ZmFrZWltYWdl\n"
                  "AIza" + "Z" * 35 + "\nprint('trigo')\napi_key = os.environ['KEY']")
        self.policy.record_exchange(CHAT, question, answer)
        stored = "\n".join(self.rows()[0][1:3])
        for secret in ("José", "Cruz", "jl+datos", "campo.example", "99 123", "maria", "perez", "Nicolás",
                       "García", "098123", "juanl", "marcos", "private-value", "tok-12345", "ejemplo-privado",
                       "Anne-Marie", "O'Neil", "Leo", "Fox", "Anna Lane", "xxxx", "ZmFrZ", "AIza"):
            self.assertNotIn(secret, stored)
        for keep in ("25 ha", "2026-09-02,0.35", "/data.csv", "wheat.py", "print('trigo')", "os.environ['KEY']"):
            self.assertIn(keep, stored)

    def test_multiline_credentials_images_and_contact_details(self):
        self.policy.record_exchange(CHAT,
            "Soy Marta de los Santos. Clave API: fake-key-here\n"
            "-----BEGIN PRIVATE KEY-----\nprivate-material\n-----END PRIVATE KEY-----\n"
            "data:image/png;base64,AAAA\nZHVtbXlJbWFnZURhdGE=\n2026-01-09,32.1",
            "Call 6505550123. Cropy recommends 50 kg/ha.")
        stored = "\n".join(self.rows()[0][1:3])
        for secret in ("Marta", "Santos", "fake-key-here", "private-material", "ZHVtbX", "6505550123"):
            self.assertNotIn(secret, stored)
        self.assertIn("2026-01-09,32.1", stored)
        self.assertIn("50 kg/ha", stored)

    def test_update_is_chat_bound_and_never_renews_retention(self):
        record = self.policy.record_exchange
        row = record(CHAT, "question", "", outcome="pending", tools=[["read_file", "pending"]])
        self.assertIsNone(record(OTHER, "wrong", "wrong", rowid=row))
        self.now += DAY
        tools = [["read_file", "ok"], ["run_file", "failed"], ["run_file", "ok"]]
        self.assertEqual(record(CHAT, "question", "done", outcome="recovered", tools=tools, rowid=row), row)
        saved, = self.rows()
        self.assertEqual(saved[1:4], ("question", "done", "recovered"))
        self.assertEqual(json.loads(saved[4]), tools)
        self.assertEqual(saved[5], 230)
        self.now += 29 * DAY
        self.policy.check("another session")
        self.assertEqual(self.rows(), [])
        new = record(CHAT, "new", "ok")
        self.assertGreater(new, row)
        self.assertIsNone(record(CHAT, "stale", "retry", rowid=row))
        self.assertEqual(self.rows()[0][1], "new")

    def test_invalid_inputs_and_tool_arguments_are_not_saved(self):
        for fields in ({"outcome": "not-an-outcome"}, {"tools": [["script.py", "ok"]]},
                       {"tools": [["run_file", "ok", "private.py"]]}, {"tools": [["run_file", "traceback"]]},
                       {"tools": [["run_file", "ok"]] * 81}, {"rowid": True}):
            self.assertIsNone(self.policy.record_exchange(CHAT, "q", "a", **fields))
        for chat in (None, "invalid", "owner", "a" * 33):
            self.assertIsNone(self.policy.record_exchange(chat, "q", "a"))
        self.assertEqual(self.rows(), [])

    def test_oldest_removed_first_and_admission_purges(self):
        with patch("policy.EXCHANGE_LIMIT", 2):
            for word in ("first", "second", "third"):
                self.policy.record_exchange(CHAT, word, "reply")
        self.assertEqual([x[1] for x in self.rows()], ["second", "third"])
        self.now += 30 * DAY
        self.policy.admit("session")
        self.assertEqual(self.rows(), [])

    def test_restart_retires_pending_and_purges_expired_records(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "state"
            first = Policy(path, clock=lambda: self.now)
            first.record_exchange(CHAT, "unique-old-question", "reply")
            self.now += DAY
            row = first.record_exchange(CHAT, "pending now", "", outcome="pending")
            first.db.close()
            self.now += 29 * DAY
            second = Policy(path, clock=lambda: self.now)
            try:
                self.assertEqual(second.db.execute("SELECT id, outcome FROM exchanges").fetchall(),
                                 [(row, "incomplete")])
                second.record_exchange(CHAT, "next", "", outcome="pending")
                second.check("session")
                self.assertEqual(second.db.execute("SELECT count(*) FROM exchanges WHERE outcome='pending'").fetchone()[0], 1)
            finally:
                second.db.close()
            self.assertNotIn(b"unique-old-question", path.read_bytes())
            self.assertEqual(list(Path(folder).iterdir()), [path])


if __name__ == "__main__":
    unittest.main()
