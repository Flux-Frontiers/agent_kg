"""
test_outcomes_rules.py

``agentkg outcomes --rules``: corrections that resemble a rule written
earlier. Stores are real AgentKG stores written through ``write_session``,
and rule files are real files on disk. The encoder is a word-count vector,
so similarity means shared words: that keeps the test about which pairs are
compared and kept, not about a language model.
"""

from __future__ import annotations

import hashlib
import re
import zlib
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
from click.testing import CliRunner

from agent_kg.cli.main import cli
from agent_kg.outcomes import _rule_chunks, rule_matches, rules_report
from agent_kg.schema import Edge, EdgeRelation, Node, NodeKind
from agent_kg.store import AgentKGStore

T0 = datetime(2026, 11, 1, tzinfo=UTC)
RULE = "Commit messages are written to a file first and passed with git commit -F."
SIMILAR = "no, commit messages are written to a file first, passed with git commit -F"
UNRELATED = "no, the forest lighting looks too dark at dusk on the iPad"


def _bow(texts: list[str]) -> np.ndarray:
    """Unit word-count vectors over a hashed vocabulary."""
    out = np.zeros((len(texts), 512))
    for i, text in enumerate(texts):
        for word in re.findall(r"[a-z]+", text.lower()):
            out[i, zlib.crc32(word.encode()) % 512] += 1
    return out / np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-9)


def _store(root: Path, session: str, events: list[tuple], prompts: list[tuple]) -> Path:
    """Write one session to ``root/.agentkg``.

    :param events: ``(minutes after T0, tool, status, file)`` per event.
    :param prompts: ``(minutes after T0, text, category)`` per prompt.
    """
    root.mkdir(parents=True, exist_ok=True)
    store = AgentKGStore(
        db_path=root / ".agentkg" / "graph.sqlite",
        vectors_path=root / ".agentkg" / "vectors.sqlite",
    )
    nodes, edges = [], []
    for n, (minutes, text, category) in enumerate(prompts):
        when = T0 + timedelta(minutes=minutes)
        nodes.append(
            Node(
                kind=NodeKind.PROMPT,
                id=f"prompt:{session}-{n}",
                label=text[:80],
                text=text,
                turn_index=n,
                category=category,
                session_id=session,
                first_seen=when,
                last_seen=when,
            )
        )
    for n, (minutes, tool, status, file) in enumerate(events):
        when = T0 + timedelta(minutes=minutes)
        nodes.append(
            Node(
                kind=NodeKind.EVENT,
                id=f"event:{session}-{n}",
                label=tool,
                status=status,
                category="tool",
                session_id=session,
                first_seen=when,
                last_seen=when,
                metadata={"file": file},
            )
        )
    session_node = Node(
        kind=NodeKind.SESSION,
        id=f"session:{session}",
        label=session,
        session_id=session,
        first_seen=T0,
        last_seen=T0 + timedelta(days=1),
    )
    for node in nodes:
        rel = str(EdgeRelation.PART_OF)
        edges.append(Edge(node.id, session_node.id, rel, id=f"{rel}:{node.id}:{session_node.id}"))
    store.write_session(session_node, nodes, edges)
    store.close()
    return root / ".agentkg" / "graph.sqlite"


@pytest.fixture
def rule_file(tmp_path) -> Path:
    path = tmp_path / "home" / "memory" / "feedback_commit_file.md"
    path.parent.mkdir(parents=True)
    path.write_text(f"---\nname: commit-file\ndescription: {RULE}\n---\n\nAlways.\n")
    return path


def test_similar_later_correction_is_reported(tmp_path, rule_file):
    """Similar after the rule: reported. Similar before it, or unrelated: not."""
    db = _store(
        tmp_path / "repo",
        "s1",
        events=[(10, "Write", "ok", str(rule_file))],
        prompts=[
            (5, SIMILAR, "correction"),
            (20, SIMILAR, "correction"),
            (30, UNRELATED, "correction"),
        ],
    )
    matches, missing = rule_matches([db], _bow, threshold=0.6)
    assert [(m["when"][11:16], m["prompt"]) for m in matches] == [("00:20", SIMILAR)]
    assert matches[0]["rule"] == str(rule_file)
    assert missing == []


def test_rule_applies_only_to_the_repo_that_wrote_it(tmp_path, rule_file):
    """A memory note is not loaded in another project, so its corrections don't count."""
    writer = _store(
        tmp_path / "writer",
        "s1",
        events=[(10, "Write", "ok", str(rule_file))],
        prompts=[(20, SIMILAR, "correction")],
    )
    other = _store(tmp_path / "other", "s2", events=[], prompts=[(30, SIMILAR, "correction")])
    matches, _ = rule_matches([writer, other], _bow, threshold=0.6)
    assert [m["repo"] for m in matches] == ["writer"]


def test_failed_write_does_not_start_a_rule(tmp_path, rule_file):
    db = _store(
        tmp_path / "repo",
        "s1",
        events=[(10, "Edit", "error", str(rule_file))],
        prompts=[(20, SIMILAR, "correction")],
    )
    assert rule_matches([db], _bow, threshold=0.6)[0] == []


def test_only_corrections_are_compared(tmp_path, rule_file):
    """A prompt that is not a likely correction is never matched."""
    db = _store(
        tmp_path / "repo",
        "s1",
        events=[(10, "Write", "ok", str(rule_file))],
        prompts=[(20, SIMILAR, "request")],
    )
    assert rule_matches([db], _bow, threshold=0.6)[0] == []


def test_deleted_rule_file_is_listed(tmp_path):
    gone = tmp_path / "home" / "memory" / "feedback_gone.md"
    db = _store(
        tmp_path / "repo",
        "s1",
        events=[(10, "Write", "ok", str(gone))],
        prompts=[(20, SIMILAR, "correction")],
    )
    report = rules_report([db], _bow, threshold=0.6)
    assert "no longer exist" in report and "feedback_gone.md" in report


def test_memory_index_is_not_a_rule(tmp_path):
    index = tmp_path / "home" / "memory" / "MEMORY.md"
    index.parent.mkdir(parents=True)
    index.write_text(f"- [Commit file]({RULE})\n")
    db = _store(
        tmp_path / "repo",
        "s1",
        events=[(10, "Edit", "ok", str(index))],
        prompts=[(20, SIMILAR, "correction")],
    )
    assert rule_matches([db], _bow, threshold=0.6)[0] == []


def test_claude_md_is_split_into_rules(tmp_path):
    path = tmp_path / "CLAUDE.md"
    path.write_text(
        "# Rules\n\n- Use ripgrep for every text search, never grep.\n"
        "- Write commit messages to a file first and pass them with -F.\n\n"
        "A paragraph of prose that explains the setup in more detail.\n\n"
        "1. **Think before coding.** State assumptions before writing code.\n"
        "2. **Simplicity first.** Write the minimum code that solves it.\n"
    )
    assert _rule_chunks(path) == [
        "- Use ripgrep for every text search, never grep.",
        "- Write commit messages to a file first and pass them with -F.",
        "A paragraph of prose that explains the setup in more detail.",
        "1. **Think before coding.** State assumptions before writing code.",
        "2. **Simplicity first.** Write the minimum code that solves it.",
    ]


def test_stores_are_not_written(tmp_path, rule_file):
    db = _store(
        tmp_path / "repo",
        "s1",
        events=[(10, "Write", "ok", str(rule_file))],
        prompts=[(20, SIMILAR, "correction")],
    )
    agentkg = db.parent
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in agentkg.iterdir()}
    assert "Rule recurrence" in rules_report([db], _bow, threshold=0.6)
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in agentkg.iterdir()}
    assert after == before


class _BowModel:
    def encode(self, texts, normalize_embeddings=True):
        return _bow(list(texts))


def test_cli_rules_section(tmp_path, rule_file, monkeypatch):
    monkeypatch.setenv("AGENTKG_PROFILE_ROOT", str(tmp_path / "profiles"))
    monkeypatch.setattr("agent_kg.store._load_sentence_transformer", lambda _name: _BowModel())
    _store(
        tmp_path / "repo",
        "s1",
        events=[(10, "Write", "ok", str(rule_file))],
        prompts=[(20, SIMILAR, "correction")],
    )
    result = CliRunner().invoke(cli, ["outcomes", "--repo", str(tmp_path / "repo"), "--rules"])
    assert result.exit_code == 0, result.output
    assert "## Rule recurrence" in result.output
    assert "feedback_commit_file.md" in result.output
    plain = CliRunner().invoke(cli, ["outcomes", "--repo", str(tmp_path / "repo")])
    assert "Rule recurrence" not in plain.output
