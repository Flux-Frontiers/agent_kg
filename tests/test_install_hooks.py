"""
test_install_hooks.py

``agentkg install-hooks --claude`` must wire its own hooks into
settings.json without removing hooks that other tools put on the same
events, with or without ``--force``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from agent_kg.cli import main as cli_main

OTHER = {"type": "command", "command": "/home/me/.claude/hooks/table-report.sh"}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A repo dir as cwd, with the deploy dir moved under tmp_path."""
    monkeypatch.setattr(cli_main, "_HOOKS_DEPLOY_DIR", tmp_path / "deploy")
    root = tmp_path / "repo"
    (root / ".claude").mkdir(parents=True)
    monkeypatch.chdir(root)
    return root


def _settings(root: Path) -> dict:
    return json.loads((root / ".claude" / "settings.json").read_text())


def _commands(settings: dict, event: str) -> list[str]:
    return [h["command"] for e in settings["hooks"].get(event, []) for h in e["hooks"]]


def _install(*args: str) -> None:
    result = CliRunner().invoke(cli_main.cli, ["install-hooks", "--claude", *args])
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize("force", [False, True])
def test_other_hooks_survive(repo, force):
    """A hook another tool put on UserPromptSubmit stays, and agentkg's is added."""
    (repo / ".claude" / "settings.json").write_text(
        json.dumps({"hooks": {"UserPromptSubmit": [{"hooks": [OTHER]}]}})
    )
    _install(*(["--force"] if force else []))

    cmds = _commands(_settings(repo), "UserPromptSubmit")
    assert OTHER["command"] in cmds
    assert any(c.endswith("agent_kg_user_prompt_hook.sh") for c in cmds)


def test_force_twice_keeps_one_agentkg_entry(repo):
    """Reinstalling replaces agentkg's own entry instead of adding a second."""
    (repo / ".claude" / "settings.json").write_text(
        json.dumps({"hooks": {"Stop": [{"hooks": [OTHER]}]}})
    )
    _install("--force")
    _install("--force")

    cmds = _commands(_settings(repo), "Stop")
    assert cmds.count(OTHER["command"]) == 1
    assert sum(c.endswith("agent_kg_stop_hook.sh") for c in cmds) == 1


def test_without_force_existing_agentkg_entry_is_kept(repo):
    """Without --force, an agentkg entry already present is left untouched."""
    old = {"type": "command", "command": "/old/place/agent_kg_stop_hook.sh"}
    (repo / ".claude" / "settings.json").write_text(
        json.dumps({"hooks": {"Stop": [{"hooks": [old]}]}})
    )
    _install()

    assert _commands(_settings(repo), "Stop") == [old["command"]]
