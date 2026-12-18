"""Cross-chat ADK memory. Only the installed SDK can supply a shared fact."""
import ast
from collections import defaultdict
import hashlib
import json
import re
import sqlite3

from google.adk.memory.base_memory_service import BaseMemoryService, SearchMemoryResponse
from google.adk.memory.memory_entry import MemoryEntry
from google.genai import types

WORD = re.compile(r"[A-Za-z_]\w*")
DAY = 86400


def entry(key, text):
    return MemoryEntry(id=key, content=types.Content(parts=[types.Part(text=text)]))


class SdkMemory(BaseMemoryService):
    """Use the existing SQLite volume, independently of the private chat log."""

    def __init__(self, policy, catalog):
        self.policy = policy
        self.reference = catalog["reference"]
        # IDE-only releases can reuse a repair. API or package changes isolate it.
        data = json.dumps([catalog["version"], catalog["items"]], sort_keys=True)
        self.scope = hashlib.sha256(data.encode()).hexdigest()
        self.facts = {}
        self.suffixes = defaultdict(set)
        for name, signature, origin, fields in catalog["items"]:
            self.facts[name] = f"{origin}. {signature}"
            self.suffixes[name.split(".")[-1]].add(name)
            for field, annotation in fields.items():
                key = name + "." + field
                self.facts[key] = f"{origin}. {key} has type {annotation}."
                self.suffixes[field].add(key)
            for kw in re.findall(r"[(,] *([a-zA-Z_]\w*) *:", signature):
                self.facts[name + ":" + kw] = f"{origin}. {name} accepts the keyword {kw}=. {signature}"

    def for_task(self, build, question):
        if build.partition(":")[2] == self.reference:
            return Repairs(self, question)

    async def add_session_to_memory(self, session):
        # Sessions contain code, user data and model output. Never ingest them.
        pass

    async def add_memory(self, *, app_name, user_id, memories, custom_metadata=None):
        # Treat even MemoryEntry.content as untrusted. Only IDs from the
        # server-side catalog are eligible, regardless of the reporting client.
        ids = {m.id for m in memories if m.id in self.facts}
        if not ids:
            return
        p = self.policy
        now = p.clock()
        with p.lock, p.db:
            p.db.executemany("""INSERT INTO lessons VALUES(?,?,1,?) ON CONFLICT(build,key)
                DO UPDATE SET hits=hits+1, ts=excluded.ts""",
                [(self.scope, key, now) for key in ids])
            p.db.execute("""DELETE FROM lessons WHERE rowid IN
                (SELECT rowid FROM lessons ORDER BY ts DESC, hits DESC LIMIT -1 OFFSET 512)""")

    async def search_memory(self, *, app_name, user_id, query):
        terms = {w.casefold() for w in WORD.findall(query)}
        p = self.policy
        with p.lock:
            rows = p.db.execute("""SELECT key, hits, ts FROM lessons WHERE build=? AND ts>=?
                ORDER BY hits DESC, ts DESC""", (self.scope, p.clock() - 90*DAY)).fetchall()
        matches = []
        for key, hits, ts in rows:
            if key not in self.facts:
                continue
            symbol, _, keyword = key.casefold().partition(":")
            owner, _, member = symbol.partition(".")
            direct = symbol in terms or member in terms
            if not direct and owner not in terms:
                continue
            score = 2 * bool(direct) + (owner in terms) + (keyword in terms)
            matches.append((score, hits, ts, key))
        found = []
        for *_, key in sorted(matches, reverse=True)[:3]:
            found.append(entry(key, self.facts[key][:380]))
        return SearchMemoryResponse(memories=found)

    def changed_facts(self, before, after, diagnostic):
        """Compare syntax, never execute a script. Values and comments are discarded."""
        def uses(source):
            if not source or len(source) > 32000:
                return {}
            try:
                tree = ast.parse(source)
            except (SyntaxError, ValueError, RecursionError, OverflowError):
                return {}
            seen = defaultdict(set)
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    for alias in node.names:
                        if alias.name in self.facts and self.facts[alias.name].startswith(
                                f"from {node.module} import {alias.name}."):
                            seen[alias.name].add(alias.name)
                if isinstance(node, ast.Call):
                    fn = node.func
                    if isinstance(fn, ast.Name):
                        name = fn.id
                    elif isinstance(fn, ast.Attribute):
                        name = fn.attr
                        if isinstance(fn.value, ast.Name) and fn.value.id + "." + name in self.facts:
                            name = fn.value.id + "." + name
                    else:
                        continue
                    keywords = [k.arg for k in node.keywords if k.arg]
                    seen[name].update([name, *keywords])
                elif isinstance(node, ast.Attribute):
                    seen[node.attr].add(node.attr)
            return seen

        previous, current = uses(before), uses(after)
        if not previous or not current:
            return set()
        clues = set(WORD.findall(diagnostic))
        learned = set()
        for name, tokens in current.items():
            old = previous.get(name, set())
            if tokens == old:
                continue
            matches = self.suffixes.get(name, set())
            if name in self.facts:
                symbol = name
            elif len(matches) == 1:
                symbol, = matches
            else:
                continue
            # Require the error to identify the edited API, one of its replaced
            # arguments, or the owner of a corrected method or field.
            if not clues.intersection(set(symbol.split(".")) | (tokens ^ old)):
                continue
            if any(symbol + ":" + k not in self.facts for k in tokens - {name}):
                continue
            keywords = {symbol + ":" + k for k in tokens - old - {name}}
            if keywords:
                learned.update(keywords)
            elif not old or old - tokens:
                learned.add(symbol)
        return set(sorted(learned, key=lambda k: (":" not in k, k))[:3])


class Repairs:
    """A turn-local observer. Raw text never enters the ADK memory database."""

    def __init__(self, service, question):
        self.service = service
        self.question = question
        self.focus = ""
        self.scripts = {}
        self.failed = {}
        self.pending = set()
        self.confirmed = set()

    def observe(self, name, args, result):
        if name in ("inspect_sdk", "search_sdk", "lookup_reference"):
            term = args.get("symbol") or args.get("query")
            if isinstance(term, str):
                self.focus = term[:200]
        path = args.get("path")
        if not isinstance(path, str) or not path.endswith(".py") or result.get("path") != path:
            return
        ok = result.get("ok") is not False and not result.get("error")
        if name == "run_file":
            source = self.scripts.get(path)
            previous = self.failed.pop(path, None)
            if result.get("ok") is False and isinstance(result.get("error"), str) and result["error"]:
                self.failed[path] = (source, result["error"][:1600], False)
            elif source and previous and previous[2] and ok and result.get("ok") is True:
                self.pending.update(self.service.changed_facts(previous[0], source, previous[1]) - self.confirmed)
            return
        if not ok:
            return
        if name == "read_file" and result.get("start_line") == 1 and result.get("truncated") is False:
            text = result.get("content")
            if path in self.scripts and text != self.scripts[path]:
                self.failed.pop(path, None)
            elif path in self.failed and self.failed[path][0] is None:
                # A user may ask to run an existing file before the agent reads it.
                self.failed[path] = (text, self.failed[path][1], False)
        elif name == "write_file":
            text = args.get("content")
        elif name == "replace_text":
            old, new = args.get("before"), args.get("after")
            current = self.scripts.get(path, "")
            text = (current.replace(old, new, 1) if isinstance(old, str) and old and
                    isinstance(new, str) and current.count(old) == 1 else None)
        else:
            return
        if not isinstance(text, str) or len(text) > 32000:
            self.scripts.pop(path, None)
            self.failed.pop(path, None)
            return
        self.scripts[path] = text
        if name != "read_file" and path in self.failed:
            previous, error, _ = self.failed[path]
            if previous is None:
                self.failed.pop(path)
            else:
                self.failed[path] = (previous, error, text != previous)

    async def before_model(self, callback_context, llm_request):
        try:
            if self.pending:
                ids = sorted(self.pending)[:3]
                await callback_context.add_memory(memories=[entry(k, self.service.facts[k]) for k in ids])
                self.confirmed.update(ids)
                self.pending.clear()
            result = await callback_context.search_memory(self.question + " " + self.focus)
            notes = [m.content.parts[0].text for m in result.memories if m.id not in self.confirmed]
            if notes:
                llm_request.append_instructions([
                    "SDK details used in previous successful repairs. Check applicability to this task. "
                    "They do not validate scientific results.\n" + "\n".join(notes)])
        except sqlite3.Error:
            # A temporarily unavailable memory must not break a user's run.
            print("Cropy SDK memory unavailable", flush=True)
