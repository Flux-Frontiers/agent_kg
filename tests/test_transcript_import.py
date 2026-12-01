# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.
# SPDX-License-Identifier: Elastic-2.0

"""Importing Claude Code transcripts as the session/prompt/event layer.

The fixture in ``tests/fixtures/transcripts`` is synthetic but follows the
recorded format: one session with a subagent, and a fork that copies the
session's first prompt and tool call. It plants ``sk-FAKE-SECRET-123`` in
every place raw text appears (tool inputs and outputs, thinking, hook output,
error text, the subagent's prompt) and nowhere the importer keeps.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import anyio
import numpy as np
import pytest
from click.testing import CliRunner
from kg_utils.stats import stats_problems
from mcp.shared.memory import create_connected_server_and_client_session

from agent_kg.cli.main import cli
from agent_kg.graph import AgentKG
from agent_kg.importer import route
from agent_kg.mcp.server import build_server
from agent_kg.schema import Node, NodeKind
from agent_kg.transcript import bash_programs, read_session

_FIXTURE = Path(__file__).parent / "fixtures" / "transcripts" / "-work-demo"
_S1 = "11111111-1111-4111-8111-111111111111"
_S2 = "22222222-2222-4222-8222-222222222222"
_SECRET = b"sk-FAKE-SECRET-123"


class _FakeModel:
    def encode(self, text: str, normalize_embeddings: bool = True):
        vec = np.ones(384, dtype=np.float32)
        return vec / np.linalg.norm(vec)


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTKG_PROFILE_ROOT", str(tmp_path / "profiles"))
    monkeypatch.setattr("agent_kg.store._load_sentence_transformer", lambda _name: _FakeModel())


@pytest.fixture
def repo(tmp_path) -> Path:
    """A repository with an empty AgentKG store."""
    root = tmp_path / "repo"
    root.mkdir()
    AgentKG(root, person_id="tester").close()
    return root


def _import(repo: Path, *extra: str):
    result = CliRunner().invoke(
        cli, ["import-transcripts", str(_FIXTURE), "--repo", str(repo), *extra]
    )
    assert result.exit_code == 0, result.output
    return result.output


def _db(repo: Path) -> sqlite3.Connection:
    db = sqlite3.connect(repo / ".agentkg" / "graph.sqlite")
    db.row_factory = sqlite3.Row
    return db


def _layer_counts(repo: Path) -> tuple[dict[str, int], int]:
    with _db(repo) as db:
        kinds = dict(
            db.execute(
                "SELECT kind, COUNT(*) FROM nodes"
                " WHERE kind IN ('session', 'prompt', 'event') GROUP BY kind"
            ).fetchall()
        )
        edges = db.execute("SELECT COUNT(*) FROM edges WHERE relation = 'PART_OF'").fetchone()[0]
    return kinds, edges


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


def test_session_facts():
    facts = read_session(_FIXTURE / f"{_S1}.jsonl")
    assert facts.session_id == _S1
    assert facts.cwd == "/work/demo"
    assert facts.title == "Run the tests"
    assert facts.versions == ["2.1.230", "2.1.231"]
    assert facts.cost["cost_usd"] == 1.25, "the last cost-state record is the total"
    assert facts.cost["lines_added"] == 10
    assert facts.prs == [{"repo": "acme/demo", "number": 7}]
    assert facts.problems == {"bad_line": 2}


def test_only_human_prompts_count():
    """Task notifications, compact summaries, slash commands and interrupts are not prompts."""
    prompts = read_session(_FIXTURE / f"{_S1}.jsonl").prompts
    assert [p.id for p in prompts] == ["prompt:p1", "prompt:p2"]
    assert prompts[0].text == "please run the tests", "the IDE tag is stripped"
    assert prompts[0].permission_mode == "auto"


def test_events():
    events = {e.id: e for e in read_session(_FIXTURE / f"{_S1}.jsonl").events}
    assert events["event:tu1"].meta == {"programs": ["pytest", "curl", "jq"]}
    assert events["event:tu1"].status == "ok"
    assert (events["event:tu1"].end - events["event:tu1"].start).total_seconds() == 3

    failed = events["event:tu2"]
    assert failed.meta["programs"] == ["make", "printf"], "no argument or array word"
    assert (failed.status, failed.meta["error_kind"], failed.meta["exit_code"]) == (
        "error",
        "exit_code",
        2,
    )
    assert events["event:tu3"].status == "ok", "is_error None on Read is not an error"
    assert events["event:tu3"].meta == {"file": "src/app.py"}
    assert events["event:tu4"].meta["denial_kind"] == "automode-blocked"
    assert events["event:tu4"].meta["permission_source"] == "classifier"
    assert events["event:tu5"].meta["denial_kind"] == "user-rejected"

    by_category: dict[str, list[str]] = {}
    for e in events.values():
        by_category.setdefault(e.category, []).append(e.status)
    assert by_category["interrupt"] == ["interrupted"]
    assert by_category["compact"] == ["ok"]
    assert by_category["api_error"] == ["error", "error"]
    assert sorted(by_category["hook"]) == ["cancelled", "error"], "a zero-exit hook is not an event"

    agent = events["event:tu6"]
    assert agent.meta["agent_type"] == "Explore" and agent.meta["spawn_depth"] == 1
    sub = events["event:stu1"]
    assert (sub.parent_id, sub.prompt_id) == ("event:tu6", "")
    assert sub.meta == {"sidechain": True, "agent_id": "abc123"}


@pytest.mark.parametrize(
    ("command", "programs"),
    [
        ("git status", ["git"]),
        ("cd /x && env -u VIRTUAL_ENV -u POETRY_ACTIVE poetry run pytest -q", ["pytest"]),
        ("FOO=1 BAR=2 make test | tee out.log; rg x", ["make", "tee", "rg"]),
        ("/opt/homebrew/bin/rg -n foo", ["rg"]),
        ("uv run ruff check && npx prettier .", ["ruff", "prettier"]),
        ("curl -H 'Authorization: Bearer sk-x' https://h", ["curl"]),
        ("a; b; c; d; e; f; g", ["a", "b", "c", "d", "e"]),
        ("echo $(cat secret)", ["echo", "cat"]),
        (
            "python3 - <<'EOF' 2>&1 | tail -3\nimport json\nfor x in y: print(x)\nEOF",
            ["python3", "tail"],
        ),
        ("cat <<EOF > f\nrm -rf /\nEOF\nls", ["cat", "ls"]),
        ("for f in *.py; do ruff check $f; done", ["ruff"]),
        ("if [ -f x ]; then make; fi", ["make"]),
        ("rg -n 'a|b; c' src && git log", ["rg", "git"]),
        ("curl \\\n  -H tok \\\n  https://h", ["curl"]),
        ("n=$(rg --files | wc -l) && arr=(tok x) && echo `tok` && ls", ["rg", "wc", "echo", "ls"]),
        ("( cd sub && make ) && echo $(cat f)", ["make", "echo", "cat"]),
        ('del(){ rm -f "$1"; }\ndel a b', ["rm", "del"]),
        ("test -f ~/.env && . ~/.env 2>/dev/null; gh pr list", ["test", "gh"]),
        ('python3 -c "\ntry:\n    del x\nexcept: pass\n"', ["python3"]),
        ("echo 'unbalanced", []),
        ("n=$((n+1)); x=$(python3 -c 'print(1)') 2>/dev/null; ls", ["python3", "ls"]),
        ("(cd a && make) 2>&1 | tail -3", ["make", "tail"]),
    ],
)
def test_bash_programs(command, programs):
    assert bash_programs(command) == programs


# ---------------------------------------------------------------------------
# Importing
# ---------------------------------------------------------------------------


def test_import_writes_the_layer(repo):
    out = _import(repo)
    assert "Imported 2 sessions" in out
    kinds, edges = _layer_counts(repo)
    # S1: 2 prompts, 13 events. The fork owns only its own prompt and call.
    assert kinds == {"session": 2, "prompt": 3, "event": 14}
    assert edges == 2 + 13 + 2


def test_a_fork_does_not_take_over_copied_history(repo):
    _import(repo)
    with _db(repo) as db:
        owner = dict(
            db.execute(
                "SELECT id, session_id FROM nodes WHERE id IN ('prompt:p1', 'event:tu1', 'prompt:p3')"
            ).fetchall()
        )
        fork_edges = db.execute(
            "SELECT source_id FROM edges WHERE target_id = ?", (f"session:{_S2}",)
        ).fetchall()
    assert owner == {"prompt:p1": _S1, "event:tu1": _S1, "prompt:p3": _S2}
    assert [r[0] for r in fork_edges] == ["prompt:p3"]


def test_edges_follow_prompt_and_subagent(repo):
    _import(repo)
    with _db(repo) as db:
        target = dict(db.execute("SELECT source_id, target_id FROM edges").fetchall())
    assert target["prompt:p1"] == f"session:{_S1}"
    assert target["event:tu2"] == "prompt:p1"
    assert target["event:tu6"] == "prompt:p2"
    assert target["event:stu1"] == "event:tu6"


def test_session_node(repo):
    _import(repo)
    with _db(repo) as db:
        row = db.execute("SELECT * FROM nodes WHERE id = ?", (f"session:{_S1}",)).fetchone()
    node = Node.from_dict(dict(row))
    assert node.kind is NodeKind.SESSION and node.label == "Run the tests"
    assert node.metadata["cost_usd"] == 1.25
    assert node.metadata["models"]["claude-opus-5-5"]["output"] == 50
    assert node.metadata["repo_root"] == str(repo)
    assert node.metadata["transcript"]["parser_version"] == 1


def test_reimport_is_skipped_and_force_changes_nothing(repo):
    _import(repo)
    before = _layer_counts(repo)
    assert "0 sessions" in _import(repo) and "2 already current" in _import(repo)
    _import(repo, "--force")
    assert _layer_counts(repo) == before


def test_no_secret_reaches_the_store(repo):
    _import(repo)
    store_dir = repo / ".agentkg"
    files = [p for p in store_dir.rglob("*") if p.is_file()]
    assert "graph.sqlite" in {p.name for p in files}
    for path in files:
        assert _SECRET not in path.read_bytes(), path.name


def test_the_layer_is_never_embedded(repo):
    _import(repo)
    kg = AgentKG(repo, person_id="tester")
    try:
        missing = set(kg.index.missing_embedding_ids())
        report = kg.index.reindex()
    finally:
        kg.close()
    assert not any(i.startswith(("session:", "prompt:", "event:")) for i in missing)
    assert report["embedded"] == 0


def test_prune_leaves_the_layer(repo):
    from agent_kg.prune import prune
    from agent_kg.summarize import Summarizer, SummarizerConfig

    _import(repo)
    kg = AgentKG(repo, person_id="tester")
    try:
        for i in range(30):
            kg.index.upsert_node(
                Node(
                    kind=NodeKind.TURN,
                    text=f"turn {i} about the build",
                    role="user",
                    turn_index=i,
                    token_count=12,
                    session_id=_S1,
                )
            )
        before = _layer_counts(repo)
        report = prune(kg.index, Summarizer(SummarizerConfig(backend="extractive")), window=5)
    finally:
        kg.close()
    assert report.turns_pruned > 0
    assert _layer_counts(repo) == before


def test_route(tmp_path):
    root = tmp_path / "proj"
    (root / "sub").mkdir(parents=True)
    assert route(str(root / "sub")) is None, "no store, no route"
    AgentKG(root, person_id="tester").close()
    assert route(str(root)) == root / ".agentkg"
    assert route(None) is None
    assert route("/nonexistent/x", repo=str(root)) == root / ".agentkg"


def test_unrouted_sessions_are_listed(tmp_path):
    result = CliRunner().invoke(cli, ["import-transcripts", str(_FIXTURE)])
    assert result.exit_code == 0, result.output
    assert "2 with no store" in result.output


def test_mcp_tools_read_the_layer(repo):
    _import(repo)

    async def main():
        async with create_connected_server_and_client_session(build_server(repo)) as client:
            return (
                await client.call_tool("stats", {}),
                await client.call_tool("get_node", {"node_id": "event:tu2"}),
                await client.call_tool("neighbors", {"node_id": "prompt:p1"}),
            )

    stats, node, near = anyio.run(main)
    assert not stats.isError and stats_problems(stats.structuredContent) == []
    assert stats.structuredContent["nodes"]["by_kind"]["event"] == 14
    assert not node.isError and node.structuredContent["metadata"]["exit_code"] == 2
    assert not near.isError
    ends = {e["src"] for e in near.structuredContent["edges"]} | {
        e["dst"] for e in near.structuredContent["edges"]
    }
    assert {"event:tu1", "event:tu2", f"session:{_S1}"} <= ends


def test_a_call_without_a_result_is_not_ok(tmp_path):
    """A call cut off before its result (an interrupt, a crash) gets its own status."""
    lines = [
        {
            "type": "user",
            "uuid": "u1",
            "timestamp": "2026-11-20T10:00:00Z",
            "promptId": "p",
            "origin": {"kind": "human"},
            "message": {"role": "user", "content": "go"},
        },
        {
            "type": "assistant",
            "uuid": "a1",
            "timestamp": "2026-11-20T10:00:01Z",
            "message": {
                "role": "assistant",
                "content": [
                    {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}
                ],
            },
        },
    ]
    path = tmp_path / "s.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in lines))
    (event,) = read_session(path).events
    assert event.status == "no_result"


def test_prompts_carry_their_intent(repo):
    _import(repo)
    with _db(repo) as db:
        category = dict(
            db.execute("SELECT id, category FROM nodes WHERE kind = 'prompt'").fetchall()
        )
    assert category["prompt:p2"] == "correction"
