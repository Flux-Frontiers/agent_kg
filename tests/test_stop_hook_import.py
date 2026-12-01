# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.
# SPDX-License-Identifier: Elastic-2.0

"""The Stop hook imports its own session's transcript.

Runs the real ``agent_kg_stop_hook.sh`` with the real ``agentkg`` from this
environment, in a sandboxed ``HOME``, against the synthetic transcript fixture.
The import runs in the background, so each test waits for its line in the hook
log.
"""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from agent_kg.graph import AgentKG

_HOOK = Path(__file__).resolve().parents[1] / "src/agent_kg/hooks/agent_kg_stop_hook.sh"
_FIXTURE = Path(__file__).parent / "fixtures" / "transcripts" / "-work-demo"
_SESSION = "11111111-1111-4111-8111-111111111111"
_AGENTKG = Path(sys.executable).parent / "agentkg"

pytestmark = pytest.mark.skipif(not _AGENTKG.exists(), reason="agentkg script not installed")


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    """A home, a project with a store, and a copy of the fixture transcript."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("AGENTKG_PROFILE_ROOT", str(tmp_path / "profiles"))
    project = tmp_path / "project"
    project.mkdir()
    AgentKG(project, person_id="tester").close()
    transcripts = tmp_path / "transcripts"
    shutil.copytree(_FIXTURE, transcripts)
    return home, project, transcripts / f"{_SESSION}.jsonl"


def _run_hook(home: Path, project: Path, transcript: Path, hook: Path = _HOOK) -> None:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_") and k != "CLAUDE_PROJECT_DIR"
    }
    env.update(
        HOME=str(home),
        PATH=f"{_AGENTKG.parent}{os.pathsep}{env.get('PATH', '')}",
        CLAUDE_PROJECT_DIR=str(project),
        SYNTH_BACKEND="extractive",
    )
    payload = json.dumps({"session_id": _SESSION, "transcript_path": str(transcript)})
    proc = subprocess.run(
        ["bash", str(hook)],
        input=payload,
        capture_output=True,
        text=True,
        env=env,
        timeout=60,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "{}"


def _wait_for(log: Path, text: str, count: int = 1, timeout: float = 60) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        content = log.read_text() if log.exists() else ""
        if content.count(text) >= count:
            return content
        time.sleep(0.2)
    raise AssertionError(f"{text!r} not in hook log after {timeout}s:\n{content}")


def _layer(project: Path) -> dict[str, int]:
    with sqlite3.connect(project / ".agentkg" / "graph.sqlite") as db:
        return dict(
            db.execute(
                "SELECT kind, COUNT(*) FROM nodes"
                " WHERE kind IN ('session', 'prompt', 'event') GROUP BY kind"
            ).fetchall()
        )


def test_stop_imports_the_session(sandbox):
    home, project, transcript = sandbox
    _run_hook(home, project, transcript)
    _wait_for(home / ".agentkg" / "hook_state" / "hook.log", "Imported 1 sessions")
    assert _layer(project) == {"session": 1, "prompt": 2, "event": 13}


def test_an_unchanged_transcript_is_skipped(sandbox):
    home, project, transcript = sandbox
    log = home / ".agentkg" / "hook_state" / "hook.log"
    _run_hook(home, project, transcript)
    _wait_for(log, "Imported 1 sessions")
    _run_hook(home, project, transcript)
    _wait_for(log, "1 already current")
    assert _layer(project) == {"session": 1, "prompt": 2, "event": 13}


def test_a_grown_transcript_is_read_again(sandbox):
    home, project, transcript = sandbox
    log = home / ".agentkg" / "hook_state" / "hook.log"
    _run_hook(home, project, transcript)
    _wait_for(log, "Imported 1 sessions")
    record = {
        "type": "user",
        "uuid": "late-prompt",
        "timestamp": "2026-11-20T11:00:00Z",
        "promptId": "p9",
        "origin": {"kind": "human"},
        "message": {"role": "user", "content": "one more thing"},
    }
    with transcript.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")
    _run_hook(home, project, transcript)
    _wait_for(log, "Imported 1 sessions", count=2)
    assert _layer(project)["prompt"] == 3


def test_no_store_no_import(sandbox):
    home, project, transcript = sandbox
    shutil.rmtree(project / ".agentkg")
    _run_hook(home, project, transcript)
    time.sleep(1)
    log = home / ".agentkg" / "hook_state" / "hook.log"
    assert "Imported" not in (log.read_text() if log.exists() else "")


def test_precompact_replies_with_json_only(sandbox):
    """The snapshot's summary must not reach stdout, which Claude Code parses."""
    home, project, transcript = sandbox
    # A snapshot of an empty store is refused and prints nothing, so fill it first.
    subprocess.run(
        [str(_AGENTKG), "import-transcripts", str(transcript), "--repo", str(project)],
        check=True,
        capture_output=True,
    )
    _run_hook(home, project, transcript, hook=_HOOK.with_name("agent_kg_precompact_hook.sh"))
