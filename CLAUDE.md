# cropsimpy

This repository uses a single shared instructions file for all agents (Claude Code, Codex UI,
and Antigravity).

**Read and follow [`instructions.md`](instructions.md) before making any changes.**

Check [`agents_planning.md`](agents_planning.md) (generated from `orchestration/state.json`)
for current tasks, PR links, review assignments, overlaps, and next steps. Run all Python
(including `orchestration/board.py`, `pytest`, and `ruff`) **inside Docker only** — never use
system Python:

```bash
docker compose --profile dev run --rm dev python orchestration/board.py status
```

Do not edit `agents_planning.md` or `orchestration/dashboard.html` by hand.
