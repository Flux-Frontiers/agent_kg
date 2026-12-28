# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.
# SPDX-License-Identifier: Elastic-2.0

"""Importing Codex sessions into the same layer as Claude Code's.

The fixture in ``tests/fixtures/codex`` is synthetic but follows the recorded
format: a session, its subagent (whose file copies the session's history), and
a resumed session in Codex's "legacy" history mode.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
from collections import Counter
from pathlib import Path

import pytest
from click.testing import CliRunner

from agent_kg.cli.main import cli
from agent_kg.graph import AgentKG
from agent_kg.importer import first_cwd
from agent_kg.transcript import iter_transcripts, read_session, transcript_size

_ROOT = Path(__file__).parent / "fixtures" / "codex" / "sessions"
_MAIN = "0aaaaaaa-0000-7000-8000-000000000001"
_SUB = "0aaaaaaa-0000-7000-8000-000000000002"
_LEGACY = "0aaaaaaa-0000-7000-8000-000000000003"
_SECRET = b"sk-FAKE-SECRET-123"
_STOP_HOOK = Path(__file__).parents[1] / "src/agent_kg/hooks/agent_kg_stop_hook.sh"


def _file(sid: str) -> Path:
    return next(_ROOT.rglob(f"*{sid}.jsonl"))


def _events(sid: str) -> dict[str, tuple[str, str]]:
    return {e.id: (e.label, e.status) for e in read_session(_file(sid)).events}


@pytest.fixture
def repo(tmp_path, monkeypatch) -> Path:
    """A repository with an empty AgentKG store."""
    monkeypatch.setenv("AGENTKG_PROFILE_ROOT", str(tmp_path / "profiles"))
    root = tmp_path / "repo"
    root.mkdir()
    AgentKG(root, person_id="tester").close()
    return root


def _import(repo: Path, source: Path = _ROOT, *extra: str) -> str:
    result = CliRunner().invoke(
        cli, ["import-transcripts", str(source), "--repo", str(repo), *extra]
    )
    assert result.exit_code == 0, result.output
    return result.output


def _rows(repo: Path, sql: str) -> list[tuple]:
    with sqlite3.connect(repo / ".agentkg" / "graph.sqlite") as db:
        return db.execute(sql).fetchall()


def test_session_facts():
    facts = read_session(_file(_MAIN))
    assert facts.session_id == _MAIN, "the id the hooks file turns under, not the file name"
    assert (facts.client, facts.cwd, facts.git_branch) == ("codex", "/work/demo", "main")
    assert facts.entrypoint == "Codex-Desktop"
    assert facts.problems == {"bad_line": 1}


def test_prompts_are_what_the_user_typed():
    prompts = read_session(_file(_MAIN)).prompts
    assert [(p.id, p.text) for p in prompts] == [
        ("prompt:c1", "Run the tests, please"),
        ("prompt:0d0d0d0d-1", "No, use the other file"),
    ]
    assert prompts[0].permission_mode == "never"


def test_events_use_claude_codes_labels():
    assert _events(_MAIN) == {
        "event:call_1": ("Bash", "error"),
        "event:call_2": ("exec", "ok"),
        "event:exec-m1": ("mcp__dockg__query", "error"),
        "event:call_3": ("Agent", "ok"),
        "event:exec-f1": ("Write", "ok"),
        "event:exec-f1:1": ("Edit", "ok"),
        "event:exec-w1": ("WebSearch", "ok"),
        "event:call_4": ("Bash", "error"),
        "event:0c0c0c0c-1": ("compact", "ok"),
        "event:call_5": ("list_agents", "interrupted"),
        "event:abort:t3": ("interrupt", "interrupted"),
        "event:call_9": ("Bash", "ok"),
    }


def test_event_metadata():
    events = {e.id: e for e in read_session(_file(_MAIN)).events}
    assert events["event:call_1"].meta == {
        "programs": ["pytest"],
        "is_error": True,
        "error_kind": "exit_code",
        "exit_code": 1,
    }
    assert events["event:call_4"].meta["error_kind"] == "script_failed"
    assert events["event:exec-f1:1"].meta == {"file": "src/b.py"}
    assert events["event:call_3"].meta == {"model": "gpt-6"}


def test_subagent_events_hang_under_the_call_that_started_it():
    """Only the subagent's own call, not the history its file copies."""
    subs = [e for e in read_session(_file(_MAIN)).events if e.meta.get("sidechain")]
    assert [(e.id, e.parent_id, e.meta["agent_id"]) for e in subs] == [
        ("event:call_9", "event:call_3", _SUB)
    ]


def test_tokens_count_each_response_once():
    assert read_session(_file(_MAIN)).cost == {
        "duration_ms": 14000,
        "models": {"gpt-6": {"input": 70, "cache_read": 40, "output": 10}},
    }


def test_legacy_session_resumed():
    """A command recorded as its own item is not counted again as a script."""
    facts = read_session(_file(_LEGACY))
    assert [p.id for p in facts.prompts] == ["prompt:c3", "prompt:c4"]
    assert facts.versions == ["0.179.0", "0.180.0"]
    assert _events(_LEGACY) == {
        "event:exec-c1": ("Bash", "error"),
        "event:exec-m2": ("mcp__swiftkg__stats", "ok"),
    }
    assert all(e.prompt_id == "prompt:c3" for e in facts.events)


def test_subagent_files_are_not_sessions():
    assert {read_session(p).session_id for p in iter_transcripts(_ROOT)} == {_MAIN, _LEGACY}
    assert transcript_size(_file(_MAIN)) == sum(_file(s).stat().st_size for s in (_MAIN, _SUB))


def test_import_twice_changes_nothing(repo):
    assert "Imported 2 sessions (4 prompts, 14 events)" in _import(repo)
    layer = "SELECT id, kind, session_id, status, metadata FROM nodes WHERE kind != 'session'"
    before = _rows(repo, layer), _rows(repo, "SELECT id FROM edges")
    assert "Imported 0 sessions" in _import(repo)
    _import(repo, _ROOT, "--force")
    assert (_rows(repo, layer), _rows(repo, "SELECT id FROM edges")) == before


def test_store_records_the_client(repo):
    _import(repo)
    clients = _rows(repo, "SELECT id, metadata FROM nodes WHERE kind = 'session'")
    assert {i: json.loads(m)["client"] for i, m in clients} == {
        f"session:{_MAIN}": "codex",
        f"session:{_LEGACY}": "codex",
    }


def test_no_raw_text_is_stored(repo):
    assert _SECRET in _file(_MAIN).read_bytes()
    _import(repo)
    for path in (repo / ".agentkg").rglob("*"):
        if path.is_file():
            assert _SECRET not in path.read_bytes(), path


def test_outcomes_counts_codex_commands(repo):
    _import(repo)
    out = CliRunner().invoke(cli, ["outcomes", "--repo", str(repo)])
    assert out.exit_code == 0, out.output
    assert "pytest" in out.output


def test_session_is_routed_by_the_directory_it_started_in():
    assert first_cwd(_file(_MAIN)) == "/work/demo"


@pytest.mark.parametrize(("sid", "count"), [(_MAIN, 2), (_LEGACY, 2)])
def test_stop_hook_counts_codex_prompts(tmp_path, sid, count):
    """The count decides when the hook prunes; it was always 0 for Codex."""
    home, project, tools = tmp_path / "home", tmp_path / "project", tmp_path / "bin"
    (project / ".agentkg").mkdir(parents=True)
    tools.mkdir()
    (tools / "agentkg").write_text("#!/bin/sh\nexit 0\n")
    (tools / "agentkg").chmod(0o755)
    transcript = tmp_path / "rollout.jsonl"
    shutil.copy(_file(sid), transcript)
    done = subprocess.run(
        ["bash", str(_STOP_HOOK)],
        input=json.dumps({"session_id": sid, "transcript_path": str(transcript)}),
        env={
            "HOME": str(home),
            "PATH": f"{tools}:/usr/bin:/bin",
            "CLAUDE_PROJECT_DIR": str(project),
            "SYNTH_BACKEND": "none",
        },
        capture_output=True,
        text=True,
        check=True,
    )
    assert done.stdout.strip() == "{}"
    log = (home / ".agentkg" / "hook_state" / "hook.log").read_text()
    assert f"exchanges={count} " in log


def test_mixed_clients_share_one_store(repo):
    """A Claude Code session and a Codex session land side by side."""
    claude = Path(__file__).parent / "fixtures" / "transcripts" / "-work-demo"
    _import(repo, claude)
    _import(repo)
    rows = _rows(repo, "SELECT metadata FROM nodes WHERE kind = 'session'")
    assert Counter(json.loads(m)["client"] for (m,) in rows) == {"claude-code": 2, "codex": 2}


def test_subagent_file_given_directly_is_not_a_session(repo):
    assert "Imported 0 sessions" in _import(repo, _file(_SUB))
    assert _rows(repo, "SELECT id FROM nodes WHERE kind = 'session'") == []


def test_rewritten_smaller_file_is_read_again(repo, tmp_path):
    """Codex rewrites its files, so a session can shrink."""
    copy = tmp_path / _file(_LEGACY).name
    lines = _file(_LEGACY).read_text().splitlines(keepends=True)
    copy.write_text("".join(lines))
    assert "Imported 1 sessions" in _import(repo, copy)
    copy.write_text("".join(lines[:-3]))
    assert "Imported 1 sessions" in _import(repo, copy)


def test_sessions_of_two_repos_stay_apart(tmp_path, monkeypatch):
    """Without --repo, each session goes to the store of its own folder."""
    monkeypatch.setenv("AGENTKG_PROFILE_ROOT", str(tmp_path / "profiles"))
    folder = tmp_path / "sessions"
    folder.mkdir()
    roots = {}
    for sid in (_MAIN, _LEGACY):
        root = roots[sid] = tmp_path / sid[-1]
        root.mkdir()
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        subprocess.run(["git", "init", "-q", str(root)], check=True, env=env)
        AgentKG(root, person_id="tester").close()
        text = _file(sid).read_text().replace("/work/demo", str(root))
        (folder / _file(sid).name).write_text(text)
    result = CliRunner().invoke(cli, ["import-transcripts", str(folder)])
    assert "Imported 2 sessions" in result.output, result.output
    for sid, root in roots.items():
        assert _rows(root, "SELECT DISTINCT session_id FROM nodes WHERE kind = 'event'") == [(sid,)]
