# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.
# SPDX-License-Identifier: Elastic-2.0

"""``agentkg outcomes`` over the imported transcript fixture.

The fixture (see ``test_transcript_import.py``) holds one session with two
prompts and a fork with one prompt of its own. In the session: Bash succeeds,
fails with exit 2 and is blocked by auto mode; a Write is rejected by the user;
the first prompt is interrupted; the second prompt corrects it. The numbers
asserted here follow from that by hand.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from click.testing import CliRunner

from agent_kg.cli.main import cli
from agent_kg.graph import AgentKG

_FIXTURE = Path(__file__).parent / "fixtures" / "transcripts" / "-work-demo"


class _FakeModel:
    def encode(self, text: str, normalize_embeddings: bool = True):
        vec = np.ones(384, dtype=np.float32)
        return vec / np.linalg.norm(vec)


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("AGENTKG_PROFILE_ROOT", str(tmp_path / "profiles"))
    monkeypatch.setattr("agent_kg.store._load_sentence_transformer", lambda _name: _FakeModel())


def _repo(tmp_path: Path, name: str) -> Path:
    root = tmp_path / name
    root.mkdir()
    AgentKG(root, person_id="tester").close()
    result = CliRunner().invoke(cli, ["import-transcripts", str(_FIXTURE), "--repo", str(root)])
    assert result.exit_code == 0, result.output
    return root


def _report(*args: str) -> str:
    result = CliRunner().invoke(cli, ["outcomes", *args])
    assert result.exit_code == 0, result.output
    return result.output


@pytest.fixture
def report(tmp_path) -> str:
    return _report("--repo", str(_repo(tmp_path, "demo")))


def test_sections_in_order(report):
    heads = [line for line in report.splitlines() if line.startswith("## ")]
    assert heads == [
        "## Sessions",
        "## Tool failures",
        "## Permission denials",
        "## Corrections",
        "## Cost",
        "## Friction",
    ]


def test_sessions_count_owned_prompts(report):
    """The fork repeats the first prompt; it is counted once, for its owner."""
    assert "| demo | 2 | 3 | 14 | 2026-11-20 | 2026-11-20 |" in report


def test_tool_failures(report):
    assert "| Bash | 4 | 1 | 1 | 0 | 50.0% |" in report
    assert "| Write | 1 | 0 | 1 | 0 | 100.0% |" in report
    assert "| Bash | exit_code | 1 |" in report
    assert "| make | 2 | 1 | 0 | 50.0% |" in report, "the fork also runs make -n"


def test_denials(report):
    assert "| automode-blocked | Bash | 1 |" in report
    assert "| user-rejected | Write | 1 |" in report
    assert "| rm | automode-blocked | 1 |" in report


def test_corrections(report):
    assert (
        "1 of 3 prompts (33.3%) look like corrections: 1 classified as one,"
        " 1 after an interrupt, 1 after a rejected tool call."
    ) in report
    (row,) = [line for line in report.splitlines() if "no, that's wrong" in line]
    assert "classified; after interrupt; after rejection" in row
    assert "Bash error" in row and "Bash denied" in row and "Write denied" in row


def test_cost(report):
    # 1.25 USD over 12 changed lines and 3 prompts; the fork recorded no cost.
    assert "| demo | 2 | 1.25 | 12 | 10.42 | 0.42 |" in report
    assert "| claude-opus-5-5 | 1.25 | 50 |" in report


def test_friction(report):
    assert "| demo | 3 | 1 | 33.3 | 1 | 2 | 2 | 0 |" in report


def test_since_excludes_older_sessions(tmp_path):
    out = _report("--repo", str(_repo(tmp_path, "demo")), "--since", "2027-01-01")
    assert "No imported sessions in range." in out
    assert "No tool calls in range." in out


def test_several_repos(tmp_path):
    out = _report("--repo", str(_repo(tmp_path, "one")), "--repo", str(_repo(tmp_path, "two")))
    assert "| one | 2 | 3 | 14 |" in out and "| two | 2 | 3 | 14 |" in out
    assert "| Bash | 8 | 2 | 2 | 0 | 50.0% |" in out


def test_reads_without_writing(tmp_path):
    root = _repo(tmp_path, "demo")
    store = root / ".agentkg"
    before = {p.name: p.read_bytes() for p in store.iterdir() if p.is_file()}
    _report("--repo", str(root))
    after = {p.name: p.read_bytes() for p in store.iterdir() if p.is_file()}
    assert after == before


def test_a_store_without_the_layer(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    AgentKG(root, person_id="tester").close()
    assert "No imported sessions in range." in _report("--repo", str(root))


def test_bad_arguments(tmp_path):
    runner = CliRunner()
    bad_date = runner.invoke(cli, ["outcomes", "--repo", str(tmp_path), "--since", "soon"])
    assert bad_date.exit_code == 2
    missing = runner.invoke(cli, ["outcomes", "--repo", str(tmp_path / "nope")])
    assert missing.exit_code == 2 and "no AgentKG store" in missing.output
