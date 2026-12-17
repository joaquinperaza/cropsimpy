"""Local limits, reviewed hints and short-lived, redacted visible chat exchanges."""
import hashlib
import ipaddress
import json
import math
import os
import re
import sqlite3
import threading
import time

HOUR = 3600
DAY = 24 * HOUR
EXCHANGE_LIMIT = 10_000
OUTCOMES = {"pending", "answered", "executed", "saved", "recovered", "incomplete", "failed", "timeout", "cancelled"}
TOOLS = {"list_files", "read_file", "write_file", "replace_text", "run_file", "run_python",
         "list_examples", "read_example", "copy_example", "create_input", "open_file",
         "lookup_reference", "profile_csv", "search_sdk", "inspect_sdk"}

# Best-effort masking, not anonymization. Only visible chat text goes through here.
# These patterns are deliberately conservative around dates and scientific data.
_IMAGE = re.compile(r"data:image/[\w.+-]+(?:;[\w=.+-]+)*,[^\s)\"'<>]*"
                    r"(?:\r?\n[A-Za-z0-9+/=_-]{16,})*", re.I)
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S)
_EMAIL = re.compile(r"[\w.+%-]{1,64}@[\w.-]{1,253}\.[a-z]{2,63}\b", re.I)
_HOME = re.compile(r"((?:[a-z]:)?[\\/]{1,2}(?:Users|home)[\\/]{1,2})"
                   r"(?:[^/\\\r\n\"'<>]{1,100}(?=[\\/])|[\w.-]+)", re.I)
_PHONE = re.compile(
    r"(?<![\w.])(?:\+\d{1,3}[ .-]?(?:\(\d{1,4}\)[ .-]?)?\d(?:[ .-]?\d){6,13}"
    r"|(?:\(\d{3}\)|\d{3})[ -]?\d{3}[ -]\d{4}|09\d[ -]?\d{3}[ -]?\d{3})(?!\w)"
    r"|\b(?:tel[ée]fono|tel\.?|celular|m[oó]vil|whatsapp|phone|mobile|contacto?|call|llamame)"
    r"[ \t]*(?:is|es|[:=])?[ \t]*\+?\(?\d[\d() .-]{5,22}\d\b", re.I)
_CREDENTIAL = re.compile(
    r"\b(?:Bearer\s+[\w.~+/=-]+|(?:AIza|sk-|gh[pousr]_|github_pat_|hf_|xox[baprs]-|AKIA)[\w-]{12,}"
    r"|eyJ[\w-]{6,}\.[\w-]+\.[\w-]+)"
    r"""|["']?\b(?:\w+_)?(?:api[ _-]?key|(?:access[ _-]?|refresh[ _-]?)?token|password|"""
    r"""clave(?: +api)?|contrase[nñ]a|client[ _-]?secret|secret)["']?[ \t]*[:=][ \t]*"""
    r"""(?:"[^"\n]*"|'[^'\n]*'|(?!os\.|input\()[^\s&,;'"<>]+)""", re.I)
_NAME = re.compile(
    r"(?i:\b(?P<explicit>me llamo|mi nombre es|my name is)[ \t]+|"
    r"\b(?:soy|i am|i['’]m)[ \t]+(?-i:(?=[A-ZÀ-ÖØ-Þ])))"
    r"(?!(?i:Cropy)\b)(?P<name>[^\W\d_]+(?:[-'’][^\W\d_]+)*"
    r"(?:[ \t]+(?:(?:de|del|la|los|las|van|von)[ \t]+){0,2}"
    r"(?!(?i:y|soy|tengo|quiero|trabajo|necesito|en|and|i|from|with)\b)"
    r"(?(explicit)[^\W\d_]|[A-ZÀ-ÖØ-Þ])[^\W\d_]*(?:[-'’][^\W\d_]+)*){0,4})")


def _redact(text, names):
    text = _IMAGE.sub("[image]", text)
    text = _PRIVATE_KEY.sub("[secret]", text)
    text = _CREDENTIAL.sub("[secret]", text)
    text = _EMAIL.sub("[email]", text)
    text = _HOME.sub(r"\1[user]", text)
    text = _PHONE.sub("[contact]", text)

    def hide_name(match):
        name = match["name"]
        names.update(part.casefold() for part in name.split()
                     if len(part) > 2 and part.casefold() not in ("del", "las", "los", "van", "von"))
        return match[0].removesuffix(name) + "[name]"

    text = _NAME.sub(hide_name, text)
    if names:  # The visible answer may greet the user by name.
        text = re.sub(r"\b[^\W\d_]+(?:[-'’][^\W\d_]+)*\b",
                      lambda m: "[name]" if m[0].casefold() in names else m[0], text)
    return text


class Rejected(Exception):
    def __init__(self, status, message, retry=0):
        super().__init__(message)
        self.status = status
        self.retry = retry


# Only these reviewed patterns can become shared hints. A model or an IDE
# cannot insert arbitrary text into another user's context.
HINTS = {
    "weather_counts": (
        r"""KeyError: ['"](?:wth|json|total_days|total_files)['"]""", r"""\[['"](?:files|days)['"]\]""",
        "weather_stream.convert_csv returns totals under files, days, rows and stations. Print the returned dict."),
    "weather_reader": (
        r"(?:AttributeError|ImportError).*(?:from_csv|read_csv|read_wth|from_file|from_dataframe)",
        r"\bWeather(?:\.from_(?:wth|json)|\()",
        "For weather data use Weather.from_wth(*paths) or Weather.from_json(path). "
        "For CSV map columns to WeatherDay and construct Weather(days=..., insi=..., lat=..., long=...)."),
    "longitude": (
        r"unexpected keyword argument ['\"](?:lon|longitude)['\"]", r"\blong\s*=",
        "The Weather constructor takes long= for longitude. Check Weather in lookup_reference."),
    "simulation": (
        r"(?:ImportError|ModuleNotFoundError|AttributeError).*(?:simulate|simulation)",
        r"from cropsimpy\.core\.simulation import simulate",
        "Import simulate from cropsimpy.core.simulation and check its signature for this build."),
    "dates": (
        r"(?:str|Timestamp).*has no attribute.*(?:year|timetuple|strftime|toordinal)",
        r"\b(?:strptime|fromisoformat|date)\(",
        "Pass datetime.date objects to WeatherDay. Parse text dates with an explicit format."),
    "harvest": (
        r"AttributeError.*(?:yield|hwam|HWAM|grain)", r"""summary\[['"]HWAM['"]\]""",
        "Read harvest yield from result.summary['HWAM'] in kg/ha. Verify units in the API."),
}


def client_ip(peer, headers, trusted_proxy=None):
    address = ipaddress.ip_address(peer)
    if trusted_proxy and address == ipaddress.ip_address(trusted_proxy):
        try:
            address = ipaddress.ip_address(headers.get("X-Real-IP", ""))
        except ValueError:
            raise Rejected(400, "Missing client address from the trusted proxy.") from None
    return str(getattr(address, "ipv4_mapped", None) or address)


class Policy:
    def __init__(self, path=":memory:", clock=time.time):
        self.clock = clock
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        with self.db:
            self.db.executescript("""
                PRAGMA secure_delete = ON;
                CREATE TABLE IF NOT EXISTS exchanges (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, chat BLOB NOT NULL,
                    question TEXT NOT NULL, answer TEXT NOT NULL, outcome TEXT NOT NULL,
                    tools TEXT NOT NULL, expires_day INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS exchanges_expiry ON exchanges(expires_day);
                CREATE TABLE IF NOT EXISTS salt (id INTEGER PRIMARY KEY, key BLOB);
                CREATE TABLE IF NOT EXISTS admissions (ip BLOB, ts REAL);
                CREATE INDEX IF NOT EXISTS admissions_time ON admissions(ts);
                CREATE TABLE IF NOT EXISTS strikes (ip BLOB, ts REAL);
                CREATE INDEX IF NOT EXISTS strikes_ip ON strikes(ip, ts);
                CREATE TABLE IF NOT EXISTS blocked (ip BLOB PRIMARY KEY, expires REAL);
                CREATE TABLE IF NOT EXISTS lessons (
                    build TEXT, key TEXT, hits INTEGER, ts REAL, PRIMARY KEY (build, key));
            """)
            self.db.execute("UPDATE exchanges SET outcome='incomplete' WHERE outcome='pending'")
            self.db.execute("INSERT OR IGNORE INTO salt VALUES(1, ?)", (os.urandom(32),))
            self.salt = self.db.execute("SELECT key FROM salt WHERE id=1").fetchone()[0]

        self._purged_day = None
        self.purge_exchanges()

    def purge_exchanges(self, now=None):
        day = int((self.clock() if now is None else now) // DAY)
        with self.lock:
            if self._purged_day != day:
                with self.db:
                    self.db.execute("DELETE FROM exchanges WHERE expires_day <= ?", (day,))
                self._purged_day = day
        return day

    def record_exchange(self, chat, question, answer, *, outcome="answered", tools=(), rowid=None):
        """Store visible chat text and tool statuses only. Updates never renew retention."""
        if not (isinstance(chat, str) and re.fullmatch("[0-9a-fA-F]{32}", chat)
                and isinstance(question, str) and 0 < len(question) <= 4000
                and isinstance(answer, str) and len(answer) <= 18000
                and isinstance(outcome, str) and outcome in OUTCOMES
                and isinstance(tools, (list, tuple)) and len(tools) <= 80
                and (rowid is None or type(rowid) is int and 0 < rowid < 2**63)):
            return None
        for step in tools:
            if not (isinstance(step, (list, tuple)) and len(step) == 2 and isinstance(step[0], str)
                    and step[0] in TOOLS and step[1] in ("ok", "failed", "pending")):
                return None
        digest = self.identity("exchange:" + chat.lower())
        day = self.purge_exchanges()
        names = set()
        values = (_redact(question, names), _redact(answer, names), outcome,
                  json.dumps(tools, separators=(",", ":")))
        with self.lock, self.db:
            if rowid is not None:
                row = self.db.execute("""UPDATE exchanges SET question=?, answer=?, outcome=?, tools=?
                    WHERE id=? AND chat=?""", (*values, rowid, digest))
                return rowid if row.rowcount else None
            row = self.db.execute("""INSERT INTO exchanges(question,answer,outcome,tools,chat,expires_day)
                VALUES (?,?,?,?,?,?)""", (*values, digest, day + 30))
            self.db.execute("DELETE FROM exchanges WHERE id <= ?", (row.lastrowid - EXCHANGE_LIMIT,))
            return row.lastrowid

    def identity(self, subject):
        # The existing SQLite column named ip stores only a keyed digest.
        return hashlib.blake2s(subject.encode(), key=self.salt, digest_size=16).digest()

    def admit(self, subject, *, public=False):
        """Cap new turns ahead of inference, including the topic classifier."""
        now = self.clock()
        self.purge_exchanges(now)
        digest = self.identity(subject)
        with self.lock, self.db:
            self.db.execute("DELETE FROM admissions WHERE ts <= ?", (now-HOUR,))
            minute, hour = (5, 40) if public else (20, 120)
            for window, limit, local in ((60, minute, True), (HOUR, hour, True), (60, 60, False)):
                query = "SELECT count(*), min(ts) FROM admissions WHERE ts>?"
                query += " AND ip=?" if local else ""
                params = (now-window, digest) if local else (now-window,)
                count, oldest = self.db.execute(query, params).fetchone()
                if count >= limit:
                    wait = max(1, math.ceil(oldest+window-now))
                    raise Rejected(429, f"Too many new requests. Retry in {wait} seconds.", wait)
            self.db.execute("INSERT INTO admissions VALUES (?,?)", (digest, now))

    def check(self, subject, off_topic=False):
        now = self.clock()
        self.purge_exchanges(now)
        digest = self.identity(subject)
        with self.lock, self.db:
            self.db.execute("DELETE FROM strikes WHERE ts <= ?", (now-HOUR,))
            self.db.execute("DELETE FROM blocked WHERE expires <= ?", (now,))
            result = self.db.execute("SELECT expires FROM blocked WHERE ip=?", (digest,)).fetchone()
            retry = math.ceil(result[0] - now) if result else 0
            if off_topic and not retry:
                self.db.execute("INSERT INTO strikes VALUES (?, ?)", (digest, now))
                count = self.db.execute("SELECT count(*) FROM strikes WHERE ip=?", (digest,)).fetchone()[0]
                if count > 10:
                    self.db.execute("INSERT INTO blocked VALUES (?, ?)", (digest, now+HOUR))
                    self.db.execute("DELETE FROM strikes WHERE ip=?", (digest,))
                    retry = HOUR
        if retry:
            raise Rejected(429, "More than 10 unrelated questions. This session is paused "
                           f"for {math.ceil(retry/60)} min.", retry)
        if off_topic:
            raise Rejected(422, f"Cropy can help with crops, DSSAT and the IDE. Unrelated questions: {count}/10 "
                           "in the last hour. The next one after 10 pauses this session for one hour.")

    def learn(self, build, key):
        if key not in HINTS:
            return
        with self.lock, self.db:
            self.db.execute("DELETE FROM lessons WHERE ts < ?", (self.clock()-90*86400,))
            self.db.execute("""INSERT INTO lessons VALUES(?,?,1,?) ON CONFLICT(build,key)
                DO UPDATE SET hits=hits+1, ts=excluded.ts""", (self.identity(build), key, self.clock()))

    def hints(self, build):
        with self.lock:
            rows = self.db.execute("""SELECT key FROM lessons WHERE build=? AND ts>=?
                ORDER BY hits DESC, ts DESC LIMIT 3""", (self.identity(build), self.clock()-90*86400)).fetchall()
            return [HINTS[k][2] for k, in rows if k in HINTS]


class Corrections:
    """Match failed run -> relevant, successful edit -> passing rerun of the same script."""
    def __init__(self):
        self.pending = {}
        self.fixed = {}

    def observe(self, name, args, result, policy, build):
        path = args.get("path")
        if not isinstance(path, str) or not path.endswith(".py"):
            return
        if name == "run_file":
            if result.get("ok") is True and not result.get("error"):
                for key in self.fixed.pop(path, set()):
                    policy.learn(build, key)
                self.pending.pop(path, None)
            else:
                self.fixed.pop(path, None)
                errors = str(result.get("error", "")) + "\n" + str(result.get("output", ""))
                self.pending[path] = {k for k, (pattern, _, _) in HINTS.items() if re.search(pattern, errors)}
        elif name in ("write_file", "replace_text") and result.get("path") == path and result.get("ok") is not False:
            code = str(args.get("after", args.get("content", "")))
            self.fixed[path] = {k for k in self.pending.get(path, ()) if re.search(HINTS[k][1], code)}
