# Cropy with Gemma 4

The Debian service runs Gemma 4 26B A4B. Python and the MCP tools run in the
IDE. The server receives bounded context, pasted images and tool results.
It has no workspace mount or Python executor for user code. The model and
the IDE can be updated separately.

## How Agent discovers inputs

The IDE searches an index generated from the package in the current build.
Use `search_sdk` to find classes, methods and functions. Use `inspect_sdk`
to check a symbol's import path, signature, documented fields and return type.
`lookup_reference` can also retrieve DSSAT format notes and source excerpts.
A source expression may use internal variables. Check their units and how
they map to public fields before applying that expression.

The agent can search and read examples when needed. The initial analysis
context does not prescribe an example script or a particular experiment.

A call to `list_files` includes a bounded summary of the saved workspace.
It reads small sections of station, experiment and soil files, omits linked
content, and matches reader signatures to the current SDK. The summary
shows file endpoints, which cannot establish continuous daily coverage.
Only an active turn can retain this inventory after an old tool message is
trimmed. Neither the inventory nor Python diagnostics go into the chat log.
For a new Python analysis, the IDE includes a free filename in the first
inventory. Gemma plans measurable checks and can request additional facts
through read-only tools before writing the script. Every run still requires
review in the public client. Each edit is bound to the last saved text.
A concurrent edit stops the rewrite.

After a run, the browser can report the completed season count, distinct planting
years (up to 128) and number of seasons without a planting date. These counts
come from the SDK's end-of-season callback, independent of the script's printed
claims. They are optional when the runtime lacks Python monitoring support.
The service checks errors, figure counts and planned coverage when available.
A separate call to the same model reviews the question, code and measurements.
It can request a repair. Each repair requires a fresh run.
An inconclusive review leaves the task incomplete. It never certifies the
agronomic validity of a result. Plans and reviews live only for the active turn.

Before running a diagnostic or a new script that Cropy authored in this
turn, the IDE checks its Python syntax and identifiable SDK attributes. It
flags broad exception handlers that silently skip failures. The check uses
the installed SDK's annotations and does not execute the submitted source.
These checks cannot verify every dynamic attribute or the scientific validity
of a calculation. Pre-existing scripts still use the regular Run behavior.

## Debian operations

All administration goes through one script. Use the first command to check
the deployment. The other commands are independent operations.

```sh
~/cropy/cropy estado       # Show the services
~/cropy/cropy probar       # Ask one real question using a local diagnostic session
~/cropy/cropy privado      # Disconnect the tunnel, keep the private worker running
~/cropy/cropy conectar     # Restart with the configured Cloudflare tunnel
~/cropy/cropy apagar       # Stop the whole stack, including the GPU
```

The four services are one Compose project. No host ports are published. The
GPU worker has no network and mounts the existing weights read-only. It accepts
bounded requests over a private Unix socket. The non-root HTTP process has
no Docker socket, GPU device, host gateway or general outbound network. A small
proxy allows only the Turnstile verification request over verified TLS. The
outbound tunnel is the sole ingress. Protect the Cloudflare account and restrict
its administrators because they control the connector's routes.

The host stores the two Gemma files in `/srv/ml-data/cropy/gemma` and the
public SQLite database in the `cropy_state` Docker volume. Preserve both on
updates. The installation under `~/cropy` holds the application, private
configuration, IPC socket and small SSH preview state. The production stack
does not require a separate Docker Model Runner service.

## Install or update

The checked-in Compose project targets Debian with Docker Compose v5 and
NVIDIA Container Toolkit. The installer account and group are 1001. The API
runs as UID 10001. The GPU worker uses UID 999 and supplemental groups 1001,
44 and 992. Check IDs when adapting the files for another machine.

For a new installation, use the [pinned Gemma 4 GGUF files](https://huggingface.co/unsloth/gemma-4-26B-A4B-it-GGUF/tree/c099eb48e663fd284577b04978a94ffccb261841).
Place `gemma-4-26B-A4B-it-UD-Q4_K_M.gguf` at
`/srv/ml-data/cropy/gemma/model.gguf` and `mmproj-F16.gguf` at
`/srv/ml-data/cropy/gemma/model.mmproj`. The second file supports images.
Allow group 1001 to traverse the model directory and read both files.
Compose mounts that directory read-only at `/weights`. Verify the files on
Debian before starting the worker.

```sh
cd /srv/ml-data/cropy/gemma
sha256sum -c - <<'HASHES'
f2c28b3dc4776931ac6f879e11f203dec637ea0f14267a86ec8f6165f63f293f  model.gguf
418a6d8723067cd712235facbbc5cba6c8fbbd413fc1292d2aace5a027d5a42f  model.mmproj
HASHES
```

Build the profile from the same source as the IDE. Copy just the runtime files
to the owner-only directory on the host. Set `HOST` to the trusted SSH alias.

```sh
node services/cropy/export-profile.mjs > services/cropy/cropy-profile.json
cd services/cropy
ssh "$HOST" 'umask 077 && mkdir -p ~/cropy && chmod 700 ~/cropy'
scp .dockerignore Dockerfile compose.yaml verify.conf cropy cropy-profile.json \
  gpu.py worker.py turn.py policy.py server.py public_api.py smoke.py "$HOST:cropy/"
ssh "$HOST" 'cd ~/cropy && chmod 700 cropy && ./cropy preparar'
```

For a new installation, run `./cropy privado` and `./cropy probar` on Debian
before connecting the tunnel. The private command also works before keys
are configured. On a terminal, run `./cropy configurar` to enter the tunnel
command or token, the public widget sitekey and the private widget secret.
Input is hidden. The script extracts the token without executing shell text.
Use `./cropy conectar` to pick up an updated image or new credentials. This
restarts the stack, so wait for running tasks to finish first. To rotate
a compromised signing key, stop the stack and replace `config/signing`
with 32 random bytes encoded as hex before reconnecting.

## Cloudflare and the Web IDE

Create a remotely managed Cloudflare Tunnel with the published application
`cropy.agronomia.uy` targeting `http://api:8080`. Keep the original Host
header and Cloudflare client IP header. Use a managed Turnstile widget for
`cropsimpy.agronomia.uy`. The API enforces this hostname, the action `cropy`,
the HTTPS origin and the tunnel peer. Only POST and OPTIONS are served on
`/v1/session`, `/v1/chat` and `/v1/queue`. A browser first completes Turnstile. The API
validates the proof with Cloudflare and issues an IP-bound, signed 30-minute
bearer kept only in page memory. A renewal requires another valid proof.

Before publishing the IDE, set the GitHub Actions **variable**
`CROPY_TURNSTILE_SITEKEY` to the public sitekey only. The official web build
fails if the sitekey is missing or malformed. Never publish the private Turnstile key, session
signing key or tunnel token. The public adapter is web-only. Validate the live
widget from the authorized IDE hostname during a controlled rollout.
The web agent shows the exact code and checks for concurrent edits on each
Python approval. Code can still access web storage and the network through
Pyodide. Run only trusted scripts and input files.

Each verified session can start five questions per minute and 40 per hour.
The service also limits new questions and verification attempts to 60 each
per minute globally. The GPU serves one request at a time. Up to ten requests
from different sessions wait in arrival order for at most 60 seconds. A task
has 210 seconds of cumulative GPU time across all model rounds and each HTTP
call has a 105-second deadline. During a chat request the IDE can POST `{}` to
`/v1/queue` with the same bearer to check its position. A positive integer
is the place in line, zero means processing and null means no pending request.
The check does not load Gemma or count against the question limit.
Tool continuations require the same session and IP. They do not consume new
question credits. The eleventh unrelated question in a rolling hour pauses
only that session for one hour. The IP address binds the bearer and tool
continuations, without grouping classmates behind a shared router. The session
identity survives normal token renewal. Creating a new anonymous session can
reset the individual limits. The global limits still apply.

## Public chat diagnostics

Only the web client with the notice sends a random chat identifier, held in
memory and rotated on **New chat** or workspace reset. The server stores a
keyed digest for grouping, independent of the verification session and IP.
The existing SQLite database keeps the last 10,000 exchanges for up to 30
days. Cleanup runs on startup and daily, even when the service is idle.

The `exchanges` table contains the question and visible answer, the task
outcome and ordered pairs of tool name and status. It excludes file contents
from tools, attachments, IDE context, model prompts, edit proposals, tool
arguments and outputs. Text typed into chat or quoted in a reply can still
contain personal details. Common identifiers and secrets are masked on a
best-effort basis. There is no public read endpoint or feedback into the model.

`answered` records a reply without a run, `saved` records an edit and
`executed` records a successful run. `recovered` means a successful run
followed an action failure. These outcomes describe the actions taken. They cannot establish
scientific validity. Other outcomes are `pending`, `failed`, `timeout`, `cancelled`
and `incomplete`. For example, a pending tool without a reply becomes
incomplete when its continuation expires. To check counts without disclosing
any chat text, run this from the service directory.

```sh
docker compose exec -T api python3 -B -c 'import sqlite3
db = sqlite3.connect("file:/data/cropy.sqlite3?mode=ro", uri=True)
print(db.execute("SELECT outcome, count(*) FROM exchanges GROUP BY outcome").fetchall())'
```

## Start a private session

Use a built Web IDE `_runtime` that contains the wheel, the matching reference
index in `runtime.json`, Pyodide, the web worker and the bundled inputs. Generate
the trusted tool schemas and model instructions from that same checkout, then
start a foreground session from the root of this repository.

```sh
RUNTIME=/path/to/_runtime
node services/cropy/export-profile.mjs > "$RUNTIME/cropy-profile.json"
python3 -B services/cropy/preview.py "$RUNTIME" --ssh your-ssh-alias --installed --open
```

Use an existing SSH login with a verified host key. With `--installed`, the
launcher uses the code, profile, private database and GPU socket in `~/cropy`.
Update the installed profile first if tool schemas or instructions changed.
The SSH lease stops the preview when disconnected. The shared GPU worker
retains its own idle timeout.

The standalone mode without `--installed` requires `llama-server`, `curl` and
`nvidia-smi` on the Debian host's PATH and the same Gemma files under
`/srv/ml-data/cropy/gemma`. It copies the service modules and trusted profile
into the SSH account's versioned cache. The existing preview database path
remains `~/.cache/cropsimpy/qwen-preview/preview.sqlite3` for compatibility.
Stop the session with Ctrl+C. A lost tunnel closes the model lease. The launcher
requires OpenSSH and Python 3.9+ on the client and Python 3.11+ on Debian.

The local page is at `http://127.0.0.1:18765/ide/`. Its runtime manifest points
to `http://127.0.0.1:18766/v1/chat` over the SSH tunnel. With the same tunnel
active, run `npm start -- --qwen-preview` in `desktop/` after preparing the desktop
build. This option opens a temporary desktop profile and is disabled in packaged
apps. Check that the panel identifies Gemma 4 before using it. There is no Gemini
fallback or personal-key prompt in this mode.

The reference index is rebuilt from the package source, signatures, examples,
field descriptions and documented Fortran references. It does not contain the
complete DSSAT Fortran sources. The IDE searches this index locally and returns
short excerpts. A new IDE release does not require retraining or replacing Gemma.
Regenerate the profile when changing the IDE's tool schemas or instructions.

## Private preview limits and shared data boundaries

- The model uses a Unix socket, a 16,384-token context and one inference slot.
  Gemma has a 512-token reasoning budget for generation. The short topic
  classifier runs without reasoning. The worker drops private reasoning
  fields before returning a response to the gateway.
- Before every cold load, reserve GPU 0, require 23 GiB of free VRAM, check that
  there are no other compute clients and require utilization at or below 1%.
  Unload after 30 seconds without inference. A long Python step may release
  the model and start it again after the results arrive. A failed inference
  retry never re-executes Python.
- The caller supplies an allowed subset of tool names. The gateway takes
  instructions and schemas only from the trusted local profile. Continuations
  expire after 20 minutes, are bound to the client address and match pending
  tool calls. The server keeps at most 12 interrupted tasks in memory.
- A task has at most 40 model rounds and 80 tool calls. The preview caps new
  tasks at 20/minute and 120/hour per address, and 60/minute in total. These
  defaults are for testing. Eleven clearly unrelated questions in a rolling
  hour block the address for one hour. HTTP 429 includes `Retry-After`. Tool
  continuations do not count as questions. SSH forwarding shares a single
  loopback address, so it cannot distinguish multiple public clients.
- The private preview database stores keyed address and build digests, counters, expiry times
  and identifiers for reviewed tips. A tip requires a matching failed script,
  relevant edit and successful rerun. Raw user code, prompts, images and paths
  are not saved to the database. Treat messages and excerpts as sensitive.
- A user must turn on Agent to run Python. Use only trusted workspaces. Native
  Python runs with the local account's permissions. The IDE's file conflict and
  deletion checks do not sandbox native code or block all Python network access.

## Verification

```sh
(cd services/cropy && python3 -B -m unittest discover -v)
node --test website/test_qwen.mjs website/test_cropy_reference.mjs
CROPSIMPY_TEST_RUNTIME="$RUNTIME" node --test website/test_linked_files.mjs
PYTHONPATH=src python3 -B website/test_weather_stream.py
```

With an active private preview, a local installation of Playwright and Chrome,
the following checks use the running Gemma service. Omit `--large` to use seven stations.
The large test generates 299,686,801 synthetic bytes and checks all 160,089
station-days in both formats. Run the tests serially on the single GPU slot.

```sh
BROWSER_CHANNEL=chrome node website/test_qwen_browser.mjs stop chat image wheat csv --large
(cd desktop && npm start -- --smoke-test --qwen-preview)
```
