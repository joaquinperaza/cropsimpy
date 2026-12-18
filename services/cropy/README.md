# Cropy with Google Gemini

The Web IDE sends requests through the existing Cloudflare Tunnel to the
Debian API. Google ADK runs the agent on the server. The IDE runs the MCP
tools and Python. The server has no workspace mount or executor for user code.

The existing topic check also identifies tasks that need the full historical
record, a target search, a complex algorithm or a response comparison
across groups. These agent tasks use Gemini
3.8 Flash. Chat and routine tasks use Gemini 3.5 Flash-Lite. The server chooses
once per request and keeps the same model through all its tool calls.

An ADK `Runner` uses trusted tool schemas from the IDE build. Each workspace
operation is a deferred tool. The caller must return the matching results in
order. Cropy rebuilds a temporary ADK session from complete, bounded groups of
approved messages and results, so a retry cannot repeat an earlier edit. ADK
uses a custom model adapter to preserve signed Gemini parts, rate limits, key
rotation and cancellation through the existing restricted network path.

The Compose project publishes no host ports. The API runs as UID 10001,
GID 1001 on internal networks. Its only outbound route is the `verify` proxy,
which accepts POSTs to two fixed destinations over verified TLS.

- `challenges.cloudflare.com/turnstile/v0/siteverify` validates the browser.
- `generativelanguage.googleapis.com/v1beta/models/gemini-…:generateContent`
  receives the model request and the server's `X-Goog-Api-Key` header.

The proxy forwards no browser bearer, cookies or client IP headers. It rejects query strings and disables access logs.

## Install or update on Debian

Use Docker Compose and an installation account with GID 1001. Set `HOST` to
a trusted SSH alias. From the repository root, generate the trusted tool
schemas and instructions from the same checkout as the IDE and copy the
runtime files. Preserve `~/cropy/config` and the `cropy_state` volume on updates.

```sh
(
  set -e
  cd services/cropy
  node export-profile.mjs > cropy-profile.json
  ssh "$HOST" 'umask 077 && mkdir -p ~/cropy && chmod 700 ~/cropy'
  scp .dockerignore Dockerfile compose.yaml verify.conf cropy cropy-profile.json \
    requirements.lock adk_agent.py sdk_memory.py gemini.py gpu.py worker.py turn.py policy.py server.py public_api.py smoke.py "$HOST:cropy/"
  ssh "$HOST" 'cd ~/cropy && chmod 700 cropy && ./cropy preparar'
)
```

Generate the profile with Node.js and Python 3.13 available on PATH. Regenerate
and deploy it when the SDK reference, tool schemas or instructions change.
If the server catalog and IDE reference differ, Cropy can still consult the
IDE's index, but shared memory stays off for that request.

### Credentials and quotas

On Debian, run `cd ~/cropy`. When migrating from the old GPU deployment,
wait for active tasks to finish, run `./cropy apagar` and stop the previous
worker with `docker compose --profile local stop gpu`.

Run **`./cropy gemini`** in an interactive terminal. Enter one key per line at
the hidden prompt and press Enter on an empty line to finish. The script
appends new keys, skips duplicates and saves `config/gemini` with mode
`0640` in a `0700` directory. Only the API mounts it, read-only. If the list
changes while the API is running, the command recreates just the API to
reload the file. Wait for active tasks to finish before adding keys.
Keep credentials out of shell arguments, images, Git and the Web IDE bundle.

The public API requires at least one key. Set `CROPY_GEMINI_MODEL`
and `CROPY_GEMINI_ADVANCED_MODEL` in the Compose environment to override
the two defaults. Use the same name for both to run a single model. On HTTP 429,
Cropy pauses that key for Google's requested delay (60 seconds by default)
and tries the next available key. If all usable keys are paused, the IDE
receives HTTP 429 and `Retry-After`. Keys from the same Google project share
its quota. Adding keys to one project does not increase its limits.

### Cloudflare and smoke test

Keep the existing tunnel and widget on upgrades. For a new installation,
route `cropy.agronomia.uy` to `http://api:8080` with the original Host and
Cloudflare client IP headers. Use a managed Turnstile widget for
`cropsimpy.agronomia.uy`. Run `./cropy configurar` on Debian to enter the
tunnel token, Turnstile sitekey and secret. Only the **public sitekey** goes
in the web build’s GitHub Actions variable `CROPY_TURNSTILE_SITEKEY`.

During a maintenance window, run these commands in `~/cropy` on Debian.
The private check disconnects the tunnel and still calls Google.

```sh
./cropy privado && ./cropy probar
# Continue only after “Chat OK”.
./cropy conectar && ./cropy estado
```

The container health check rejects unauthorized requests and checks local
configuration without spending quota. **`./cropy probar`** uses a temporary
signed session and one real chat request about yield units. It does not test
the tunnel or the Turnstile widget. Verify both with a chat from the
authorized Web IDE after connecting. Use `./cropy apagar` to stop the stack.

## Public sessions and Agent

The API checks the tunnel peer, origin, Turnstile hostname and action
`cropy`. Only POST and OPTIONS are served on `/v1/session`, `/v1/chat` and
`/v1/queue`. The browser keeps its signed, IP-bound token in memory for
30 minutes. Sessions behind the same router have separate limits.

- Each session can start five questions per minute and 40 per hour. The
  service accepts 60 new questions and 60 verification attempts per minute
  globally. An eleventh unrelated question in one hour pauses that session
  for one hour. Tool continuations use the same session without spending
  another question credit.
- One request runs at a time. Up to ten others wait in order for up to
  60 seconds. The queue endpoint reports only the caller’s position. A task
  has 210 seconds of model time, at most 40 model rounds and 80 tool calls.
- Agent searches SDK signatures, examples and workspace summaries on demand.
  A station’s first and last dates alone do not prove daily coverage.
  The IDE checks for conflicting edits and asks for approval before each
  Python run. Review the script because Python can access the network.
  Cropy can compare errors and measured season counts with the plan.
  Check agronomic assumptions and results independently.

## What goes to Google and what stays on Debian

Gemini receives the question, recent conversation, system instructions,
pasted images and bounded context. Agent requests may also contain filenames,
file excerpts, SDK references, generated code, tool results and errors.
A large CSV can be sampled and processed in the browser. Keep confidential
information out of requests. Google may use free-tier requests and replies
for product improvement, including human review.

Cropy keeps active tasks in memory for up to 20 minutes between steps. Its
SQLite `exchanges` table retains up to 10,000 exchanges for up to 30 days,
with cleanup at startup and daily. A keyed digest groups messages until
**New chat**. The log includes visible questions and answers, task outcomes,
tool names and statuses. It excludes attachments, tool arguments and tool
output. Text pasted or quoted in a message can persist despite best-effort
masking. These limits apply only to Cropy's log. To check outcomes without
reading chat text, run the following in `~/cropy`.

```sh
docker compose exec -T api python3 -B -c 'import sqlite3
db = sqlite3.connect("file:/data/cropy.sqlite3?mode=ro", uri=True)
print(db.execute("SELECT outcome, count(*) FROM exchanges GROUP BY outcome").fetchall())'
```

### Shared SDK memory

The ADK runner uses `SdkMemory` and the existing SQLite `lessons` table.
During a task Cropy observes a failed file run, a saved edit and a successful
rerun of that file. It compares Python syntax trees and checks the changed
API names against the diagnostic and the server-generated SDK catalog. An
IDE can report a successful run, so the only reusable facts come from the
public catalog. No script, error text, path, chat identifier or result goes
into this table. The exchange log above is separate.

Each row holds a fingerprint of the package version and API, a public symbol
or argument ID, a count and a timestamp. The service keeps at most 512 rows
and stops using them after 90 days without another successful repair.
Before a model call, ADK retrieves up to three related entries using the
question and recent SDK lookups. This adds no model call. **New chat** clears
the conversation context and keeps relevant API information available.

## Optional private GPU preview

The `local` Compose profile is for a separate SSH preview only. The public
API never dispatches requests to it. On a Debian host with NVIDIA Container
Toolkit, keep the [pinned Gemma weights](https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF/tree/c099eb48e663fd284577b04978a94ffccb261841)
under `/srv/ml-data/cropy/gemma`. Name the UD-Q4_K_M weights `model.gguf` and
the F16 image projector `model.mmproj`. Grant group 1001 read access.
Start only the worker from `~/cropy` on Debian.

```sh
docker compose --profile local up -d --build --wait gpu
```

From the local checkout, use the built Web IDE runtime and a verified SSH
host. The launcher forwards the preview to loopback only.

```sh
RUNTIME=/path/to/_runtime
node services/cropy/export-profile.mjs > "$RUNTIME/cropy-profile.json"
python3 -B services/cropy/preview.py "$RUNTIME" --ssh "$HOST" --installed --open
```

Ctrl+C ends the preview. The worker unloads idle weights after 30 seconds.
Stop it on Debian with `docker compose --profile local stop gpu`.

## Tests with simulated provider responses

```sh
# In a Python 3.13 environment for the API
(cd services/cropy && python3 -m pip install -r requirements.in && python3 -B -m unittest discover -v)
node --test website/test_qwen.mjs website/test_cropy_reference.mjs
```
