# Cropy with Qwen

The Debian service and the IDE can be released separately. Python and the 13
workspace tools execute in the IDE. The GPU host receives bounded context,
pasted images and tool results.
It never gets a workspace mount, a Python executor or a URL to fetch.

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

The GPU weights and the public SQLite database are Docker volumes named
`docker-model-runner-models` and `cropy_state`. The target host stores Docker
data under `/srv/docker`. Keep these volumes when updating. The installation
directory contains the application, private configuration, a transient IPC
socket and small SSH preview state. No OS services or global Python packages
are required. The previous general-purpose model runner should stay stopped
with restart disabled to avoid publishing its port.

## Install or update

The checked-in Compose project targets Debian with Docker Compose v5, NVIDIA
Container Toolkit and the existing Qwen bundle identified in `gpu.py`.
The installer account and group are 1001. The API runs as UID 10001, and the
GPU image uses 999 and supplemental GPU device groups 44 and 992. Check IDs
when adapting the files for another machine.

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
The check does not load Qwen or count against the question limit.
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
followed an action failure. These report technical results, not scientific
validity. Other outcomes are `pending`, `failed`, `timeout`, `cancelled`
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

Use an existing SSH login with a verified host key. With `--installed` the
launcher uses the code, private database and GPU socket in `~/cropy` directly.
The SSH lease stops the preview when disconnected. The shared GPU worker
retains its own idle timeout.

The legacy mode without `--installed` requires a running Docker Model Runner.
In that mode the launcher copies the four
service modules and trusted profile into a private versioned cache in the SSH
account. Its SQLite database is in `~/.cache/cropsimpy/qwen-preview/preview.sqlite3`.
Stop the session with Ctrl+C. There is no system service, startup task or external
listener. A lost tunnel closes the model lease. The launcher's SSH mode requires
OpenSSH and Python 3.9+ on the client and Python 3.11+ on Debian.

The local page is at `http://127.0.0.1:18765/ide/`. Its runtime manifest points
to `http://127.0.0.1:18766/v1/chat` over the SSH tunnel. With the same tunnel
active, run `npm start -- --qwen-preview` in `desktop/` after preparing the desktop
build. This option opens a temporary desktop profile and is disabled in packaged
apps. Check that the panel identifies Qwen before using it. There is no Gemini
fallback or personal-key prompt in this mode.

The reference index is rebuilt from the package source, signatures, examples,
field descriptions and documented Fortran references. It does not contain the
complete DSSAT Fortran sources. The IDE searches this index locally and returns
short excerpts. A new IDE release does not require retraining or replacing Qwen.
Regenerate the profile when changing the IDE's tool schemas or instructions.

## Private preview limits and shared data boundaries

- The legacy preview needs `nvidia-smi` and the existing `docker-model-runner`
  container with the Qwen 3.6 27B GGUF and its vision projector specified in
  `gpu.py`. Only the private llama.cpp process started by this gateway is stopped.
  The model uses a Unix socket, a 16,384-token context and one inference slot.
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
the following checks use real Qwen. Omit `--large` to use seven stations.
The large test generates 299,686,801 synthetic bytes and checks all 160,089
station-days in both formats. Run the tests serially on the single GPU slot.

```sh
BROWSER_CHANNEL=chrome node website/test_qwen_browser.mjs stop chat image wheat csv --large
(cd desktop && npm start -- --smoke-test --qwen-preview)
```
