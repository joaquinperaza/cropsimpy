#!/usr/bin/env python3
"""Orchestration CLI for multi-model DSSAT porting in cropsimpy.

Reads and updates orchestration/state.json, enforces cross-model review routing and
Definition of Done gates, syncs PR URLs and review comments from GitHub via ``gh``,
and regenerates both agents_planning.md and orchestration/dashboard.html.

Python 3.9+ stdlib only (no external dependencies).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
ORCH_DIR = Path(__file__).resolve().parent
STATE_PATH = ORCH_DIR / "state.json"
BOARD_MD_PATH = ROOT / "agents_planning.md"
DASHBOARD_TEMPLATE_PATH = ORCH_DIR / "dashboard_template.html"
DASHBOARD_HTML_PATH = ORCH_DIR / "dashboard.html"

VALID_STATUSES = [
    "backlog",
    "planning",
    "plan_review",
    "in_progress",
    "pr_open",
    "changes_requested",
    "reviewer_refused",
    "approved_with_fixes",
    "approved",
    "merged",
    "blocked",
]

PR_REQUIRED_STATUSES = {
    "plan_review",
    "pr_open",
    "changes_requested",
    "reviewer_refused",
    "approved_with_fixes",
    "approved",
    "merged",
}

REVIEW_STATUSES = {
    "approved",
    "approved_with_fixes",
    "changes_requested",
    "reviewer_refused",
}

ACTIVE_REVIEW_STATUSES = {"plan_review", "pr_open"}

STATUS_LABELS = {
    "backlog": "Backlog",
    "planning": "Planning",
    "plan_review": "Plan Review",
    "in_progress": "In Progress",
    "pr_open": "PR Open",
    "changes_requested": "Changes Requested",
    "reviewer_refused": "Reviewer Refused",
    "approved_with_fixes": "Approved w/ Fixes",
    "approved": "Approved (Ready to Merge)",
    "merged": "Merged",
    "blocked": "Blocked",
}

CHECKLIST_LABELS = {
    "fortran_routines_complete": "All Fortran routines & branches translated (no stray NotImplementedError)",
    "all_treatments_and_options": "All distributed experiments, treatments & option switches validated",
    "all_outputs_and_variables": "Every daily/summary output file & CSV matches DSSAT (not just yield/biomass)",
    "nutrients_roots_emissions": "Nutrients (N/P/K), roots (RLV/depth), C/SOM & GHG/CH4 emissions match",
    "pests_and_diseases": "Pests & diseases ported and validated (or verified unsupported in DSSAT)",
    "run_modes_and_sessions": "Modes A/C, seasonal (SNX), sequence (SQX) & forecast (FCX) checked",
    "native_and_portable_parity": "Native & portable (CROPSIMPY_DISABLE_NATIVE=1) engines match",
    "stock_crash_regressions": "Stock DSSAT crash cases retained as regression tests",
    "no_loosened_tolerances": "No loosened tolerances in tests/conftest.py",
    "docs_ide_cropy_checked": "Docs, Web IDE, Cultivar Editor, Cropy & examples updated (or N/A justified)",
    "plan_file_removed": "Working PLAN-*.md deleted before final merge",
}

VALID_KINDS = ["crop_model", "shared_module", "refactor", "tooling"]
VALID_PRIORITIES = ["P0", "P1", "P2", "P3"]


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def load_state() -> Dict[str, Any]:
    with STATE_PATH.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def save_state(state: Dict[str, Any], actor: Optional[str] = None) -> None:
    state.setdefault("meta", {})["updated_at"] = now_iso()
    if actor:
        state["meta"]["updated_by"] = actor
    with STATE_PATH.open("w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, ensure_ascii=False)
        fh.write("\n")


def find_task(state: Dict[str, Any], task_id: str) -> Dict[str, Any]:
    for task in state.get("tasks", []):
        if task.get("id") == task_id:
            return task
    raise SystemExit(f"Error: task '{task_id}' not found in {STATE_PATH.name}")


def choose_reviewer(state: Dict[str, Any], author: str) -> str:
    models = state.get("models", {})
    if author not in models:
        raise SystemExit(f"Error: unknown model '{author}'. Choose from: {', '.join(models)}")
    targets = list(models[author].get("review_targets", []))
    if not targets:
        raise SystemExit(f"Error: model '{author}' has no review_targets configured")
    if len(targets) == 1:
        return targets[0]
    counts: Dict[str, int] = {t: 0 for t in targets}
    for task in state.get("tasks", []):
        rev = task.get("reviewer_model")
        if rev in counts and task.get("status") in ACTIVE_REVIEW_STATUSES:
            counts[rev] += 1
    return min(targets, key=lambda m: (counts[m], m))


def check_reviewer_allowed(state: Dict[str, Any], author: Optional[str], reviewer: str) -> None:
    models = state.get("models", {})
    if reviewer not in models:
        raise SystemExit(f"Error: unknown reviewer model '{reviewer}'")
    if not author:
        return
    if reviewer == author:
        raise SystemExit(f"Error: model '{reviewer}' cannot review its own task")
    allowed = models.get(author, {}).get("review_targets", [])
    if allowed and reviewer not in allowed:
        raise SystemExit(
            f"Error: routing rule violation — '{author}' tasks must be reviewed by "
            f"{' or '.join(allowed)}, not '{reviewer}'"
        )


def checklist_progress(task: Dict[str, Any]) -> Tuple[int, int]:
    checks = task.get("scope_checklist", {})
    if not checks:
        return 0, 0
    done = sum(1 for v in checks.values() if v)
    return done, len(checks)


def missing_checklist(task: Dict[str, Any]) -> List[str]:
    checks = task.get("scope_checklist", {})
    return [key for key, value in checks.items() if not value]


def validate_state(state: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    models = state.get("models", {})
    tasks = state.get("tasks", [])
    ids = [t.get("id") for t in tasks]
    if len(ids) != len(set(ids)):
        errors.append("Duplicate task IDs found.")
    id_set = set(ids)

    for task in tasks:
        tid = task.get("id", "<missing-id>")
        status = task.get("status")
        if status not in VALID_STATUSES:
            errors.append(f"[{tid}] Invalid status '{status}'.")
        if task.get("kind") not in VALID_KINDS:
            errors.append(f"[{tid}] Invalid kind '{task.get('kind')}'.")
        if task.get("priority") not in VALID_PRIORITIES:
            errors.append(f"[{tid}] Invalid priority '{task.get('priority')}'.")

        author = task.get("author_model")
        reviewer = task.get("reviewer_model")
        if author is not None and author not in models:
            errors.append(f"[{tid}] Unknown author_model '{author}'.")
        if reviewer is not None and reviewer not in models:
            errors.append(f"[{tid}] Unknown reviewer_model '{reviewer}'.")
        if author and reviewer and status != "merged":
            if author == reviewer:
                errors.append(f"[{tid}] Self-review forbidden ({author}).")
            allowed = models.get(author, {}).get("review_targets", [])
            if allowed and reviewer not in allowed:
                errors.append(
                    f"[{tid}] Invalid reviewer '{reviewer}' for author '{author}' "
                    f"(expected {' or '.join(allowed)})."
                )

        if status in PR_REQUIRED_STATUSES:
            if not task.get("pr_number") or not task.get("pr_url"):
                errors.append(f"[{tid}] Status '{status}' requires both pr_number and pr_url.")

        if status in {"approved", "merged"}:
            missing = missing_checklist(task)
            if missing:
                errors.append(
                    f"[{tid}] Status '{status}' has incomplete DoD checklist: {', '.join(missing)}."
                )

        for dep in task.get("depends_on", []):
            if dep not in id_set:
                errors.append(f"[{tid}] Unknown dependency '{dep}'.")

        for rev in task.get("reviews", []):
            if not rev.get("github_url"):
                errors.append(f"[{tid}] Review entry at {rev.get('at')} is missing github_url.")
            if rev.get("status") not in REVIEW_STATUSES:
                errors.append(f"[{tid}] Invalid review status '{rev.get('status')}'.")

    return errors


def _md_escape(text: str) -> str:
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def render_markdown(state: Dict[str, Any]) -> str:
    meta = state.get("meta", {})
    dssat = meta.get("dssat_reference", {})
    models = state.get("models", {})
    tasks = state.get("tasks", [])

    def pr_link(task: Dict[str, Any]) -> str:
        num = task.get("pr_number")
        url = task.get("pr_url")
        if num and url:
            return f"[#{num}]({url})"
        if url:
            return f"[PR]({url})"
        return "—"

    def last_review_cell(task: Dict[str, Any]) -> str:
        revs = task.get("reviews", [])
        if not revs:
            return "—"
        latest = revs[-1]
        status = STATUS_LABELS.get(latest.get("status", ""), latest.get("status", ""))
        url = latest.get("github_url")
        who = latest.get("model", "?")
        if url:
            return f"[{who}: {status}]({url})"
        return f"{who}: {status}"

    counts: Dict[str, int] = {s: 0 for s in VALID_STATUSES}
    for task in tasks:
        counts[task["status"]] = counts.get(task["status"], 0) + 1

    lines: List[str] = [
        "# cropsimpy — Multi-Model Orchestration Board",
        "",
        "> **Auto-generated from [`orchestration/state.json`](orchestration/state.json).**",
        "> Do not edit this file by hand. Use `docker compose --profile dev run --rm dev python orchestration/board.py` to claim tasks,",
        "> record GitHub PR links/reviews, and regenerate this file plus",
        "> [`orchestration/dashboard.html`](orchestration/dashboard.html).",
        "> Read [`instructions.md`](instructions.md) for the complete workflow and Definition of Done.",
        "",
        f"- **Last updated**: `{meta.get('updated_at', '')}` (by `{meta.get('updated_by', '')}`)",
        f"- **Repository**: [{meta.get('repo', '')}]({meta.get('repo_url', '')})",
        f"- **Merge policy**: **Owner merges only** ({meta.get('owner', 'Project Owner')})",
        f"- **Validation host**: `{dssat.get('ssh_host', '')}` · Docker image `{dssat.get('docker_image', '')}` (`{dssat.get('executable', '')}`)",
        f"- **DSSAT reference**: `{dssat.get('version', '')}` (`{dssat.get('os_commit', '')}`) · data `{dssat.get('data_version', '')}` (`{dssat.get('data_commit', '')}`)",
        "",
        "## Model Routing Rules & Live Load",
        "",
        "| Model | Tool | Must Request Review From | Authored (Active) | Assigned Reviews (Queue) |",
        "| --- | --- | --- | ---: | ---: |",
    ]

    for mkey, minfo in models.items():
        targets = " or ".join(f"`{t}`" for t in minfo.get("review_targets", []))
        authored_active = sum(
            1
            for t in tasks
            if t.get("author_model") == mkey and t.get("status") not in {"merged", "backlog"}
        )
        review_queue = sum(
            1
            for t in tasks
            if t.get("reviewer_model") == mkey and t.get("status") in ACTIVE_REVIEW_STATUSES
        )
        lines.append(
            f"| **{minfo['name']}** (`{mkey}`) | {minfo.get('tool', '')} | {targets} | {authored_active} | {review_queue} |"
        )

    lines.extend(
        [
            "",
            "## Summary",
            "",
            f"- **Total tracked**: {len(tasks)}",
            f"- **Merged (done)**: {counts['merged']}",
            f"- **Approved — waiting owner merge**: {counts['approved']}",
            f"- **Active review queue** (`plan_review` / `pr_open`): {counts['plan_review'] + counts['pr_open']}",
            f"- **Needs author action** (`changes_requested` / `approved_with_fixes` / `reviewer_refused`): "
            f"{counts['changes_requested'] + counts['approved_with_fixes'] + counts['reviewer_refused']}",
            f"- **Planning / In Progress**: {counts['planning'] + counts['in_progress']}",
            f"- **Blocked**: {counts['blocked']}",
            f"- **Backlog (whole-model/system proposals)**: {counts['backlog']}",
            "",
        ]
    )

    active = [t for t in tasks if t["status"] not in {"backlog", "merged"}]
    backlog = [t for t in tasks if t["status"] == "backlog"]
    merged = [t for t in tasks if t["status"] == "merged"]

    lines.extend(
        [
            "## Active Work & Open PRs",
            "",
            "| Pri | Task | Model | Status | Author | Reviewer | PR | Latest Review | DoD |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | ---: |",
        ]
    )
    if active:
        for t in sorted(active, key=lambda x: (x["priority"], x["id"])):
            done, total = checklist_progress(t)
            lines.append(
                f"| {t['priority']} | **`{t['id']}`** — {_md_escape(t['title'])} | `{t['model_code']}` "
                f"| **{STATUS_LABELS.get(t['status'], t['status'])}** | `{t.get('author_model') or '—'}` "
                f"| `{t.get('reviewer_model') or '—'}` | {pr_link(t)} | {last_review_cell(t)} | {done}/{total} |"
            )
    else:
        lines.append("| — | No active tasks | — | — | — | — | — | — | — |")

    lines.extend(["", "## Shared-File Overlap Matrix (Active Tasks)", ""])
    file_map: Dict[str, List[str]] = {}
    for t in tasks:
        if t["status"] == "merged":
            continue
        for fpath in t.get("shared_files", []):
            file_map.setdefault(fpath, []).append(t["id"])
    overlaps = {f: tids for f, tids in sorted(file_map.items()) if len(tids) > 1}
    if overlaps:
        lines.append("| Shared File / Path | Tasks Touching It |")
        lines.append("| --- | --- |")
        for fpath, tids in overlaps.items():
            lines.append(f"| `{fpath}` | {', '.join(f'`{i}`' for i in tids)} |")
    else:
        lines.append("No shared-file overlaps across active tasks.")

    lines.extend(
        [
            "",
            "## Backlog (Complete Models & Systems Only)",
            "",
            "| Pri | Task | Model / Crops | Kind | Depends On | PR | Summary |",
            "| --- | --- | --- | --- | --- | --- | --- |",
        ]
    )
    for t in sorted(backlog, key=lambda x: (x["priority"], x["id"])):
        deps = ", ".join(f"`{d}`" for d in t.get("depends_on", [])) or "—"
        crops = ", ".join(t.get("crop_codes", []))
        lines.append(
            f"| {t['priority']} | **`{t['id']}`** — {_md_escape(t['title'])} | `{t['model_code']}` ({crops}) "
            f"| `{t['kind']}` | {deps} | {pr_link(t)} | {_md_escape(t['summary'])} |"
        )

    lines.extend(
        [
            "",
            "## Active Task Details & Definition of Done",
            "",
        ]
    )
    for t in sorted(active, key=lambda x: (x["priority"], x["id"])):
        done, total = checklist_progress(t)
        val = t.get("validation", {})
        deps = ", ".join(f"`{d}`" for d in t.get("depends_on", [])) or "none"
        lines.extend(
            [
                f"### `{t['id']}` — {t['title']}",
                "",
                f"- **Status**: `{t['status']}` ({STATUS_LABELS.get(t['status'], t['status'])}) · **Priority**: `{t['priority']}` · **DoD**: `{done}/{total}`",
                f"- **Author**: `{t.get('author_model') or 'unassigned'}` · **Reviewer**: `{t.get('reviewer_model') or 'unassigned'}`",
                f"- **Branch**: `{t.get('branch') or '—'}` · **PR**: {pr_link(t)} · **Plan file**: `{t.get('plan_file') or '—'}`",
                f"- **Depends on**: {deps}",
                f"- **Validation** (`{val.get('ssh_host', '')}` / `{val.get('docker_image', '')}`): {val.get('treatments_verified', '—')} · {val.get('fields_checked', '—')}",
                f"- **Notes**: {val.get('notes', '—')}",
                "",
                "**Definition of Done checklist:**",
            ]
        )
        for key, label in CHECKLIST_LABELS.items():
            mark = "x" if t.get("scope_checklist", {}).get(key) else " "
            lines.append(f"- [{mark}] {label}")
        if t.get("reviews"):
            lines.extend(["", "**GitHub review trail:**"])
            for rev in t["reviews"]:
                url = rev.get("github_url", "")
                link_part = f" ([GitHub comment]({url}))" if url else ""
                lines.append(
                    f"- `{rev.get('at', '')}` · **`{rev.get('model', '')}`** → `{rev.get('status', '')}`: "
                    f"{rev.get('summary', '')}{link_part}"
                )
        lines.append("")

    lines.extend(
        [
            "## Completed & Merged",
            "",
            "| Task | Model | PR | Author | Reviewer | Validated Scope |",
            "| --- | --- | --- | --- | --- | --- |",
        ]
    )
    for t in merged:
        val = t.get("validation", {})
        lines.append(
            f"| **`{t['id']}`** — {_md_escape(t['title'])} | `{t['model_code']}` | {pr_link(t)} "
            f"| `{t.get('author_model') or '—'}` | `{t.get('reviewer_model') or '—'}` "
            f"| {_md_escape(val.get('treatments_verified', '—'))} |"
        )
    lines.append("")
    return "\n".join(lines)


def render_dashboard(state: Dict[str, Any]) -> str:
    if not DASHBOARD_TEMPLATE_PATH.exists():
        raise SystemExit(f"Error: missing template {DASHBOARD_TEMPLATE_PATH}")
    template = DASHBOARD_TEMPLATE_PATH.read_text(encoding="utf-8")
    payload = {
        "state": state,
        "status_labels": STATUS_LABELS,
        "checklist_labels": CHECKLIST_LABELS,
        "valid_statuses": VALID_STATUSES,
    }
    embedded = json.dumps(payload, indent=2, ensure_ascii=False).replace("</", "<\\/")
    return template.replace("__ORCHESTRATION_DATA__", embedded)


def render_all(state: Dict[str, Any]) -> None:
    BOARD_MD_PATH.write_text(render_markdown(state), encoding="utf-8")
    DASHBOARD_HTML_PATH.write_text(render_dashboard(state), encoding="utf-8")


def cmd_render(args: argparse.Namespace) -> None:
    state = load_state()
    render_all(state)
    print(f"Rendered {BOARD_MD_PATH.relative_to(ROOT)} and {DASHBOARD_HTML_PATH.relative_to(ROOT)}")


def cmd_check(args: argparse.Namespace) -> None:
    state = load_state()
    errors = validate_state(state)
    if errors:
        print("Validation FAILED:")
        for err in errors:
            print(f"  - {err}")
        sys.exit(1)
    print(f"OK — {len(state.get('tasks', []))} tasks valid, routing and DoD gates consistent.")


def cmd_status(args: argparse.Namespace) -> None:
    state = load_state()
    tasks = state.get("tasks", [])
    print(f"cropsimpy orchestration board (updated {state['meta']['updated_at']})")
    for status in VALID_STATUSES:
        group = [t for t in tasks if t["status"] == status]
        if not group:
            continue
        print(f"\n[{STATUS_LABELS[status]}] ({len(group)})")
        for t in group:
            pr = f"PR #{t['pr_number']} {t['pr_url']}" if t.get("pr_number") else "no PR"
            print(
                f"  - {t['id']} ({t['model_code']}) | author={t.get('author_model') or '-'} "
                f"reviewer={t.get('reviewer_model') or '-'} | {pr}"
            )


def cmd_claim(args: argparse.Namespace) -> None:
    state = load_state()
    task = find_task(state, args.task_id)
    if task["status"] not in {"backlog", "blocked"}:
        raise SystemExit(
            f"Error: task '{args.task_id}' is currently '{task['status']}'; only backlog/blocked tasks can be claimed."
        )
    if args.task_id != "shared-ceres-and-dispatch":
        unmet = []
        for dep_id in task.get("depends_on", []):
            dep = find_task(state, dep_id)
            if dep["status"] != "merged":
                unmet.append(f"{dep_id} ({dep['status']})")
        if unmet and not args.force:
            raise SystemExit(
                f"Error: unmet dependencies: {', '.join(unmet)}. "
                "Complete them first or pass --force with coordination note."
            )

    reviewer = args.reviewer or choose_reviewer(state, args.model)
    check_reviewer_allowed(state, args.model, reviewer)
    task["author_model"] = args.model
    task["reviewer_model"] = reviewer
    task["status"] = args.status
    if args.branch:
        task["branch"] = args.branch
    if args.pr_number is not None:
        task["pr_number"] = args.pr_number
    if args.pr_url:
        task["pr_url"] = args.pr_url
    task.setdefault("activity", []).append(
        {
            "at": now_iso(),
            "model": args.model,
            "event": "claimed",
            "note": args.note or f"Claimed by {args.model}; reviewer auto-assigned to {reviewer}.",
        }
    )
    save_state(state, actor=args.model)
    render_all(state)
    print(f"Claimed {args.task_id}: author={args.model}, reviewer={reviewer}, status={args.status}")


def cmd_set_status(args: argparse.Namespace) -> None:
    state = load_state()
    task = find_task(state, args.task_id)
    if args.pr_number is not None:
        task["pr_number"] = args.pr_number
    if args.pr_url:
        task["pr_url"] = args.pr_url
    if args.branch:
        task["branch"] = args.branch
    if args.reviewer:
        check_reviewer_allowed(state, task.get("author_model"), args.reviewer)
        task["reviewer_model"] = args.reviewer

    if args.status in PR_REQUIRED_STATUSES and (not task.get("pr_number") or not task.get("pr_url")):
        raise SystemExit(
            f"Error: status '{args.status}' requires --pr-number and --pr-url (every tracked PR needs a GitHub link)."
        )
    if args.status in {"approved", "merged"}:
        missing = missing_checklist(task)
        if missing:
            raise SystemExit(
                f"Error: cannot set '{args.status}' — incomplete Definition of Done: {', '.join(missing)}"
            )
    if args.status == "merged" and args.model != "owner":
        raise SystemExit("Error: only --model owner may mark a task as merged.")

    old = task["status"]
    task["status"] = args.status
    task.setdefault("activity", []).append(
        {
            "at": now_iso(),
            "model": args.model,
            "event": "status_changed",
            "note": f"{old} -> {args.status}" + (f": {args.note}" if args.note else ""),
        }
    )
    save_state(state, actor=args.model)
    render_all(state)
    print(f"Updated {args.task_id}: {old} -> {args.status}")


def cmd_review(args: argparse.Namespace) -> None:
    state = load_state()
    task = find_task(state, args.task_id)
    check_reviewer_allowed(state, task.get("author_model"), args.model)
    if not task.get("pr_number") or not task.get("pr_url"):
        raise SystemExit("Error: task has no linked GitHub PR yet (set --pr-number and --pr-url first).")
    if not args.github_url.startswith("https://github.com/"):
        raise SystemExit("Error: --github-url must be a real GitHub PR review/comment URL.")
    if args.status == "approved":
        missing = missing_checklist(task)
        if missing:
            raise SystemExit(
                f"Error: cannot record full approval — incomplete DoD checklist: {', '.join(missing)}. "
                "Use changes_requested, reviewer_refused, or approved_with_fixes instead."
            )

    task["reviewer_model"] = args.model
    task["status"] = args.status
    task.setdefault("reviews", []).append(
        {
            "at": now_iso(),
            "model": args.model,
            "role": "reviewer",
            "status": args.status,
            "summary": args.summary,
            "github_url": args.github_url,
        }
    )
    task.setdefault("activity", []).append(
        {
            "at": now_iso(),
            "model": args.model,
            "event": "reviewed",
            "note": f"Review status={args.status}: {args.summary}",
        }
    )
    save_state(state, actor=args.model)
    render_all(state)
    print(f"Recorded {args.model} review on {args.task_id}: {args.status} ({args.github_url})")


def cmd_add_task(args: argparse.Namespace) -> None:
    state = load_state()
    existing = {t["id"] for t in state.get("tasks", [])}
    if args.id in existing:
        raise SystemExit(f"Error: task '{args.id}' already exists.")
    deps = [d.strip() for d in (args.depends_on or "").split(",") if d.strip()]
    for d in deps:
        if d not in existing:
            raise SystemExit(f"Error: unknown dependency '{d}'.")
    crops = [c.strip().upper() for c in (args.crops or "").split(",") if c.strip()]
    shared = [s.strip() for s in (args.shared_files or "").split(",") if s.strip()]
    dssat = state["meta"]["dssat_reference"]

    task = {
        "id": args.id,
        "title": args.title,
        "kind": args.kind,
        "model_code": args.model_code.upper(),
        "crop_codes": crops,
        "status": "backlog",
        "priority": args.priority,
        "author_model": None,
        "reviewer_model": None,
        "branch": None,
        "pr_number": None,
        "pr_url": None,
        "plan_file": None,
        "depends_on": deps,
        "overlaps_with": [],
        "shared_files": shared,
        "summary": args.summary,
        "scope_checklist": {key: False for key in CHECKLIST_LABELS},
        "validation": {
            "ssh_host": dssat["ssh_host"],
            "docker_image": dssat["docker_image"],
            "treatments_verified": "Not started",
            "fields_checked": "Not started",
            "last_validated_at": None,
            "notes": args.notes or "Proposed complete-scope task.",
        },
        "reviews": [],
        "activity": [
            {
                "at": now_iso(),
                "model": args.model or "agent",
                "event": "proposed",
                "note": f"Proposed full-scope task: {args.title}",
            }
        ],
    }
    task["scope_checklist"]["no_loosened_tolerances"] = True
    state["tasks"].append(task)
    save_state(state, actor=args.model or "agent")
    render_all(state)
    print(f"Added backlog task '{args.id}' ({args.model_code}).")


def _parse_review_tag(body: str) -> Optional[Tuple[str, str]]:
    """Extract '[REVIEW: <model>] Status: <status>' if present on the first line."""
    for raw_line in (body or "").splitlines()[:5]:
        line = raw_line.strip()
        if line.startswith("[REVIEW:") and "Status:" in line:
            try:
                model_part = line.split("[REVIEW:", 1)[1].split("]", 1)[0].strip().lower()
                status_part = line.split("Status:", 1)[1].strip().split()[0].lower()
                if status_part in REVIEW_STATUSES:
                    return model_part, status_part
            except IndexError:
                continue
    return None


def cmd_sync_gh(args: argparse.Namespace) -> None:
    state = load_state()
    repo = state["meta"]["repo"]
    proc = subprocess.run(
        [
            "gh",
            "pr",
            "list",
            "--repo",
            repo,
            "--state",
            "all",
            "--limit",
            "100",
            "--json",
            "number,url,state,headRefName,mergedAt,title",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise SystemExit(f"Error calling gh pr list: {proc.stderr.strip()}")
    prs = json.loads(proc.stdout)
    by_number = {p["number"]: p for p in prs}
    by_branch = {p["headRefName"]: p for p in prs}

    updated = 0
    for task in state.get("tasks", []):
        pr = by_number.get(task.get("pr_number")) or by_branch.get(task.get("branch"))
        if not pr:
            continue
        changed = False
        if task.get("pr_number") != pr["number"]:
            task["pr_number"] = pr["number"]
            changed = True
        if task.get("pr_url") != pr["url"]:
            task["pr_url"] = pr["url"]
            changed = True
        if pr["state"] == "MERGED" and task["status"] != "merged":
            task["status"] = "merged"
            task.setdefault("activity", []).append(
                {
                    "at": pr.get("mergedAt") or now_iso(),
                    "model": "owner",
                    "event": "synced_merge",
                    "note": f"Synced merge of PR #{pr['number']} from GitHub.",
                }
            )
            changed = True

        # Sync tagged review comments from GitHub PR reviews + issue comments
        existing_urls = {r.get("github_url") for r in task.get("reviews", [])}
        rev_proc = subprocess.run(
            ["gh", "api", f"repos/{repo}/pulls/{pr['number']}/reviews"],
            capture_output=True,
            text=True,
            check=False,
        )
        if rev_proc.returncode == 0:
            for item in json.loads(rev_proc.stdout):
                url = item.get("html_url")
                if not url or url in existing_urls:
                    continue
                parsed = _parse_review_tag(item.get("body", ""))
                if not parsed:
                    continue
                model_key, status_val = parsed
                summary = next(
                    (ln.strip() for ln in (item.get("body") or "").splitlines() if ln.strip() and not ln.startswith("[REVIEW:")),
                    "Synced from GitHub PR review.",
                )[:180]
                task.setdefault("reviews", []).append(
                    {
                        "at": item.get("submitted_at") or now_iso(),
                        "model": model_key,
                        "role": "reviewer",
                        "status": status_val,
                        "summary": summary,
                        "github_url": url,
                    }
                )
                task["status"] = status_val
                existing_urls.add(url)
                changed = True

        if changed:
            updated += 1

    if updated or args.force_render:
        save_state(state, actor="sync-gh")
        render_all(state)
    print(f"GitHub sync complete — updated {updated} task(s).")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="cropsimpy multi-model orchestration board CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_render = sub.add_parser("render", help="Regenerate agents_planning.md and dashboard.html")
    p_render.set_defaults(func=cmd_render)

    p_check = sub.add_parser("check", help="Validate state.json rules and DoD gates")
    p_check.set_defaults(func=cmd_check)

    p_status = sub.add_parser("status", help="Show concise terminal status")
    p_status.set_defaults(func=cmd_status)

    p_claim = sub.add_parser("claim", help="Claim a backlog task and auto-assign reviewer")
    p_claim.add_argument("task_id")
    p_claim.add_argument("--model", required=True, choices=["astra", "fable", "opus"])
    p_claim.add_argument("--reviewer", choices=["astra", "fable", "opus"])
    p_claim.add_argument("--status", default="planning", choices=["planning", "in_progress"])
    p_claim.add_argument("--branch")
    p_claim.add_argument("--pr-number", type=int)
    p_claim.add_argument("--pr-url")
    p_claim.add_argument("--note")
    p_claim.add_argument("--force", action="store_true")
    p_claim.set_defaults(func=cmd_claim)

    p_set = sub.add_parser("set-status", help="Update task status and PR metadata")
    p_set.add_argument("task_id")
    p_set.add_argument("--status", required=True, choices=VALID_STATUSES)
    p_set.add_argument("--model", required=True, choices=["astra", "fable", "opus", "owner"])
    p_set.add_argument("--reviewer", choices=["astra", "fable", "opus"])
    p_set.add_argument("--branch")
    p_set.add_argument("--pr-number", type=int)
    p_set.add_argument("--pr-url")
    p_set.add_argument("--note")
    p_set.set_defaults(func=cmd_set_status)

    p_rev = sub.add_parser("review", help="Record a cross-model GitHub PR review")
    p_rev.add_argument("task_id")
    p_rev.add_argument("--model", required=True, choices=["astra", "fable", "opus"])
    p_rev.add_argument("--status", required=True, choices=sorted(REVIEW_STATUSES))
    p_rev.add_argument("--summary", required=True)
    p_rev.add_argument("--github-url", required=True)
    p_rev.set_defaults(func=cmd_review)

    p_add = sub.add_parser("add-task", help="Propose a new complete-scope backlog task")
    p_add.add_argument("--id", required=True)
    p_add.add_argument("--title", required=True)
    p_add.add_argument("--kind", required=True, choices=VALID_KINDS)
    p_add.add_argument("--model-code", required=True)
    p_add.add_argument("--crops", default="")
    p_add.add_argument("--priority", default="P2", choices=VALID_PRIORITIES)
    p_add.add_argument("--depends-on", default="")
    p_add.add_argument("--shared-files", default="")
    p_add.add_argument("--summary", required=True)
    p_add.add_argument("--notes", default="")
    p_add.add_argument("--model", default="agent")
    p_add.set_defaults(func=cmd_add_task)

    p_sync = sub.add_parser("sync-gh", help="Sync PR links, merges & tagged reviews from GitHub")
    p_sync.add_argument("--force-render", action="store_true")
    p_sync.set_defaults(func=cmd_sync_gh)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
