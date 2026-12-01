# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.
# SPDX-License-Identifier: Elastic-2.0

"""outcomes.py -- what happened in the imported Claude Code sessions.

Reads the event layer that ``agentkg import-transcripts`` writes (``session``,
``prompt`` and ``event`` nodes) and prints a Markdown report with five
sections: tool failures, permission denials, corrections and what preceded
them, cost, and friction. Every number is plain SQL over one or more stores,
opened read-only; nothing is written.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Restricts a query to the sessions in range; ``?`` is the ``since`` bound.
_IN_RANGE = "session_id IN (SELECT session_id FROM nodes WHERE kind = 'session' AND last_seen >= ?)"


@dataclass
class _Store:
    name: str
    db: sqlite3.Connection

    def rows(self, sql: str, *params: Any) -> list[sqlite3.Row]:
        return self.db.execute(sql, params).fetchall()


@contextmanager
def _open(paths: Sequence[Path]) -> Iterator[list[_Store]]:
    stores: list[_Store] = []
    try:
        for path in paths:
            db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            db.row_factory = sqlite3.Row
            stores.append(_Store(path.parent.parent.name, db))
        yield stores
    finally:
        for store in stores:
            store.db.close()


def _table(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    def cell(value: Any) -> str:
        if isinstance(value, float):
            return f"{value:,.2f}"
        if isinstance(value, int):
            return f"{value:,}"
        return str(value).replace("|", "/").replace("\n", " ")

    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    lines += ["| " + " | ".join(cell(v) for v in row) + " |" for row in rows]
    return lines


def _count(store: _Store, kind: str, since: str) -> int:
    """Count the nodes of ``kind`` that sessions in range own.

    Prompts are counted as nodes, not from session metadata, because a fork's
    transcript repeats prompts that belong to the session it copied.
    """
    return store.rows(f"SELECT COUNT(*) FROM nodes WHERE kind = ? AND {_IN_RANGE}", kind, since)[0][
        0
    ]


def _pct(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f}%" if whole else "-"


def _overview(stores: list[_Store], since: str) -> list[str]:
    rows = []
    for s in stores:
        r = s.rows(
            "SELECT COUNT(*) n, MIN(first_seen) first, MAX(last_seen) last"
            " FROM nodes WHERE kind = 'session' AND last_seen >= ?",
            since,
        )[0]
        if r["n"]:
            rows.append(
                (
                    s.name,
                    r["n"],
                    _count(s, "prompt", since),
                    _count(s, "event", since),
                    r["first"][:10],
                    r["last"][:10],
                )
            )
    if not rows:
        return ["No imported sessions in range. Run `agentkg import-transcripts` first."]
    return _table(("Repo", "Sessions", "Prompts", "Events", "First", "Last"), rows)


def _tool_failures(stores: list[_Store], since: str, limit: int) -> list[str]:
    tools: dict[str, Counter[str]] = defaultdict(Counter)
    kinds: Counter[tuple[str, str]] = Counter()
    programs: dict[str, Counter[str]] = defaultdict(Counter)
    by_repo = []
    for s in stores:
        for r in s.rows(
            "SELECT label, status, COUNT(*) n FROM nodes"
            f" WHERE kind = 'event' AND category = 'tool' AND {_IN_RANGE} GROUP BY 1, 2",
            since,
        ):
            tools[r["label"]][r["status"]] += r["n"]
        for r in s.rows(
            "SELECT label, json_extract(metadata, '$.error_kind') kind, COUNT(*) n FROM nodes"
            f" WHERE kind = 'event' AND status = 'error' AND category = 'tool' AND {_IN_RANGE}"
            " GROUP BY 1, 2",
            since,
        ):
            kinds[(r["label"], r["kind"] or "other")] += r["n"]
        for r in s.rows(
            "SELECT p.value program, n.status, COUNT(*) c"
            " FROM nodes n, json_each(json_extract(n.metadata, '$.programs')) p"
            f" WHERE n.kind = 'event' AND n.label = 'Bash' AND n.{_IN_RANGE} GROUP BY 1, 2",
            since,
        ):
            programs[r["program"]][r["status"]] += r["c"]
        r = s.rows(
            "SELECT COUNT(*) calls, SUM(status IN ('error', 'denied')) failed FROM nodes"
            f" WHERE kind = 'event' AND category = 'tool' AND {_IN_RANGE}",
            since,
        )[0]
        if r["calls"]:
            by_repo.append((s.name, r["calls"], r["failed"], _pct(r["failed"], r["calls"])))

    if not tools:
        return ["No tool calls in range."]

    def failed(c: Counter[str]) -> int:
        return c["error"] + c["denied"]

    ranked = sorted(tools.items(), key=lambda kv: (-failed(kv[1]), -sum(kv[1].values())))
    out = ["### By tool", ""]
    out += _table(
        ("Tool", "Calls", "Errors", "Denied", "No result", "Failed"),
        [
            (
                t,
                sum(c.values()),
                c["error"],
                c["denied"],
                c["no_result"],
                _pct(failed(c), sum(c.values())),
            )
            for t, c in ranked[:limit]
        ],
    )
    out += ["", "### By repo", ""]
    out += _table(("Repo", "Calls", "Failed", "Rate"), by_repo)
    out += ["", "### Error kinds", ""]
    out += _table(("Tool", "Kind", "Errors"), [(t, k, n) for (t, k), n in kinds.most_common(limit)])
    worst = sorted(
        ((p, c) for p, c in programs.items() if failed(c)),
        key=lambda pc: (-failed(pc[1]), -sum(pc[1].values())),
    )
    out += [
        "",
        "### Bash programs in failed commands",
        "",
        "A failed command counts against every program in it, so programs that end"
        " pipelines (`head`, `tail`) rank high without failing themselves.",
        "",
    ]
    out += _table(
        ("Program", "Commands", "Errors", "Denied", "Failed"),
        [
            (p, sum(c.values()), c["error"], c["denied"], _pct(failed(c), sum(c.values())))
            for p, c in worst[:limit]
        ],
    )
    return out


def _denials(stores: list[_Store], since: str, limit: int) -> list[str]:
    kinds: Counter[tuple[str, str]] = Counter()
    programs: Counter[tuple[str, str]] = Counter()
    for s in stores:
        for r in s.rows(
            "SELECT json_extract(metadata, '$.denial_kind') kind, label, COUNT(*) n FROM nodes"
            f" WHERE kind = 'event' AND status = 'denied' AND {_IN_RANGE} GROUP BY 1, 2",
            since,
        ):
            kinds[(r["kind"], r["label"])] += r["n"]
        for r in s.rows(
            "SELECT p.value program, json_extract(n.metadata, '$.denial_kind') kind, COUNT(*) c"
            " FROM nodes n, json_each(json_extract(n.metadata, '$.programs')) p"
            f" WHERE n.kind = 'event' AND n.status = 'denied' AND n.{_IN_RANGE} GROUP BY 1, 2",
            since,
        ):
            programs[(r["program"], r["kind"])] += r["c"]
    if not kinds:
        return ["No denials in range."]
    out = _table(("Denial", "Tool", "Count"), [(k, t, n) for (k, t), n in kinds.most_common()])
    if programs:
        out += ["", "### Denied Bash programs", ""]
        out += _table(
            ("Program", "Denial", "Count"), [(p, k, n) for (p, k), n in programs.most_common(limit)]
        )
    return out


def _corrections(stores: list[_Store], since: str, limit: int) -> list[str]:
    found: list[tuple[str, str, str, str, str]] = []
    totals: Counter[str] = Counter()
    for s in stores:
        outcomes: dict[str, Counter[str]] = defaultdict(Counter)
        for r in s.rows(
            "SELECT e.target_id prompt, n.label, n.status, n.category,"
            " json_extract(n.metadata, '$.denial_kind') denial"
            " FROM edges e JOIN nodes n ON n.id = e.source_id"
            " WHERE e.relation = 'PART_OF' AND n.kind = 'event' AND e.target_id LIKE 'prompt:%'"
        ):
            if r["category"] == "interrupt":
                outcomes[r["prompt"]]["interrupt"] += 1
            elif r["denial"] == "user-rejected":
                outcomes[r["prompt"]]["rejected"] += 1
            if r["category"] == "tool" and r["status"] in ("error", "denied"):
                outcomes[r["prompt"]][f"{r['label']} {r['status']}"] += 1
        previous: dict[str, str] = {}
        for r in s.rows(
            "SELECT id, session_id, category, label, first_seen FROM nodes"
            f" WHERE kind = 'prompt' AND {_IN_RANGE} ORDER BY session_id, turn_index",
            since,
        ):
            prev = previous.get(r["session_id"])
            previous[r["session_id"]] = r["id"]
            totals["prompts"] += 1
            before = outcomes.get(prev, Counter()) if prev else Counter()
            reasons = []
            if r["category"] == "correction":
                reasons.append("classified")
            if before["interrupt"]:
                reasons.append("after interrupt")
            if before["rejected"]:
                reasons.append("after rejection")
            if not reasons:
                continue
            for reason in reasons:
                totals[reason] += 1
            totals["any"] += 1
            failures = ", ".join(
                f"{k} x{n}" if n > 1 else k
                for k, n in before.most_common()
                if k not in ("interrupt", "rejected")
            )
            found.append(
                (
                    r["first_seen"][:16].replace("T", " "),
                    s.name,
                    "; ".join(reasons),
                    failures or "-",
                    r["label"],
                )
            )
    if not totals["prompts"]:
        return ["No prompts in range."]
    out = [
        f"{totals['any']:,} of {totals['prompts']:,} prompts ({_pct(totals['any'], totals['prompts'])})"
        f" look like corrections: {totals['classified']:,} classified as one,"
        f" {totals['after interrupt']:,} after an interrupt,"
        f" {totals['after rejection']:,} after a rejected tool call.",
        "",
        f"Most recent {min(limit, len(found))}:",
        "",
    ]
    found.sort(reverse=True)
    out += _table(("When", "Repo", "Why", "Failed in the exchange before", "Prompt"), found[:limit])
    return out


def _cost(stores: list[_Store], since: str) -> list[str]:
    rows = []
    models: dict[str, Counter[str]] = defaultdict(Counter)
    for s in stores:
        sessions = s.rows(
            "SELECT metadata FROM nodes WHERE kind = 'session' AND last_seen >= ?", since
        )
        if not sessions:
            continue
        cost = lines = 0.0
        prompts = _count(s, "prompt", since)
        for r in sessions:
            meta = json.loads(r["metadata"])
            cost += meta.get("cost_usd") or 0
            lines += (meta.get("lines_added") or 0) + (meta.get("lines_removed") or 0)
            for model, usage in (meta.get("models") or {}).items():
                models[model]["cost"] += usage.get("cost_usd") or 0
                models[model]["output"] += usage.get("output") or 0
        rows.append(
            (
                s.name,
                len(sessions),
                round(cost, 2),
                int(lines),
                f"{100 * cost / lines:.2f}" if lines else "-",
                f"{cost / prompts:.2f}" if prompts else "-",
            )
        )
    if not rows:
        return ["No sessions in range."]
    out = _table(
        ("Repo", "Sessions", "Cost USD", "Lines changed", "USD per 100 lines", "USD per prompt"),
        rows,
    )
    if models:
        out += ["", "### By model", ""]
        out += _table(
            ("Model", "Cost USD", "Output tokens"),
            [
                (m, round(c["cost"], 2), int(c["output"]))
                for m, c in sorted(models.items(), key=lambda mc: -mc[1]["cost"])
            ],
        )
    return out


def _friction(stores: list[_Store], since: str) -> list[str]:
    rows = []
    for s in stores:
        r = s.rows(
            "SELECT SUM(category = 'interrupt') interrupts, SUM(category = 'compact') compacts,"
            " SUM(category = 'api_error') api, SUM(category = 'hook') hooks,"
            " SUM(category = 'tool' AND status = 'no_result') lost"
            f" FROM nodes WHERE kind = 'event' AND {_IN_RANGE}",
            since,
        )[0]
        prompts = _count(s, "prompt", since)
        if prompts:
            interrupts = r["interrupts"] or 0
            rows.append(
                (
                    s.name,
                    prompts,
                    interrupts,
                    f"{100 * interrupts / prompts:.1f}",
                    r["compacts"] or 0,
                    r["api"] or 0,
                    r["hooks"] or 0,
                    r["lost"] or 0,
                )
            )
    if not rows:
        return ["No prompts in range."]
    return _table(
        (
            "Repo",
            "Prompts",
            "Interrupts",
            "Per 100 prompts",
            "Compactions",
            "API errors",
            "Hook failures",
            "Calls with no result",
        ),
        rows,
    )


def outcomes_report(db_paths: Sequence[Path], since: str | None = None, limit: int = 15) -> str:
    """Build the outcomes report for one or more stores.

    :param db_paths: ``graph.sqlite`` files, each in a ``<repo>/.agentkg`` directory.
    :param since: Only sessions active on or after this ISO date or timestamp.
    :param limit: Maximum rows in each ranked list.
    :return: The report as Markdown.
    """
    bound = since or ""
    with _open(db_paths) as stores:
        title = "# Session outcomes" + (f" since {since}" if since else "")
        sections = [
            [title],
            ["## Sessions", "", *_overview(stores, bound)],
            ["## Tool failures", "", *_tool_failures(stores, bound, limit)],
            ["## Permission denials", "", *_denials(stores, bound, limit)],
            ["## Corrections", "", *_corrections(stores, bound, limit)],
            ["## Cost", "", *_cost(stores, bound)],
            ["## Friction", "", *_friction(stores, bound)],
        ]
    return "\n".join(line for section in sections for line in [*section, ""]).rstrip() + "\n"
