# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.
# SPDX-License-Identifier: Elastic-2.0

"""importer.py -- write a transcript's event layer into an AgentKG store.

:func:`route` picks the store a session belongs to; :func:`import_session`
turns :class:`~agent_kg.transcript.SessionFacts` into ``session``, ``prompt``
and ``event`` nodes joined by ``PART_OF`` edges. Node ids come from the
transcript, so importing a file again changes nothing. Prune never reads these
kinds, so they outlive the turns it compresses.
"""

from __future__ import annotations

import importlib.util
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType

from agent_kg.nlp.intent import classify_intent
from agent_kg.schema import Edge, EdgeRelation, Node, NodeKind
from agent_kg.store import AgentKGStore
from agent_kg.transcript import PARSER_VERSION, SessionFacts

_STORE_DIR = ".agentkg"
_DB_NAME = "graph.sqlite"


def _resolver() -> ModuleType:
    """Load ``hooks/resolve_repo_root.py``, which ships as package data, not a module."""
    path = Path(__file__).parent / "hooks" / "resolve_repo_root.py"
    spec = importlib.util.spec_from_file_location("_agentkg_resolve_repo_root", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def route(cwd: str | None, repo: str | None = None) -> Path | None:
    """Return the store directory a session belongs in, or None.

    The session's first recorded ``cwd`` is normalized to its git work tree
    when the directory still exists. ``resolve_repo_root()`` is not used: it
    prefers ``CLAUDE_PROJECT_DIR`` and the process cwd, which are wrong for a
    transcript read after the fact.

    :param cwd: The session's first recorded working directory.
    :param repo: Repository to use instead of the recorded one.
    :return: The ``.agentkg`` directory, only if its graph already exists.
    """
    root = repo
    if root is None:
        if not cwd:
            return None
        root = cwd
        if Path(root).is_dir():
            root = _resolver().git_toplevel(root) or root
    store_dir = Path(root).expanduser() / _STORE_DIR
    return store_dir if (store_dir / _DB_NAME).is_file() else None


def first_cwd(path: Path) -> str | None:
    """Return the first ``cwd`` recorded in a transcript.

    :param path: The main transcript.
    """
    return _resolver().first_transcript_cwd(path)


def open_store(store_dir: Path) -> AgentKGStore:
    """Open the store in an ``.agentkg`` directory.

    :param store_dir: Directory holding ``graph.sqlite``.
    :return: The store; the caller closes it.
    """
    return AgentKGStore(store_dir / _DB_NAME, store_dir / "vectors.sqlite")


@dataclass
class ImportResult:
    """Outcome of importing one session.

    :param session_id: The session.
    :param skipped: True when the stored watermark matched and nothing was read.
    :param prompts: Prompt nodes in the transcript.
    :param events: Event nodes in the transcript.
    :param owned: Nodes this session owns after the write (copied history in
        a fork belongs to the original session).
    """

    session_id: str
    skipped: bool = False
    prompts: int = 0
    events: int = 0
    owned: int = 0


def watermark(size: int) -> dict[str, int]:
    """Return the values that identify an already imported transcript.

    :param size: Total bytes of the main and subagent transcripts
        (:func:`~agent_kg.transcript.transcript_size`).
    """
    return {"size": size, "parser_version": PARSER_VERSION}


def is_current(store: AgentKGStore, session_id: str, mark: dict[str, int]) -> bool:
    """Return True if the store already holds this exact transcript.

    :param store: Target store.
    :param session_id: Session to look up.
    :param mark: The transcript's current :func:`watermark`.
    """
    node = store.get_node(f"session:{session_id}")
    if node is None:
        return False
    stored = node.metadata.get("transcript") or {}
    return all(stored.get(k) == v for k, v in mark.items())


def _session_node(facts: SessionFacts, repo_root: str) -> Node:
    first = facts.first_ts or datetime.now(UTC)
    return Node(
        kind=NodeKind.SESSION,
        id=f"session:{facts.session_id}",
        label=facts.title[:200],
        session_id=facts.session_id,
        first_seen=first,
        last_seen=facts.last_ts or first,
        metadata={
            "client": facts.client,
            "repo_root": repo_root,
            "git_branch": facts.git_branch,
            "entrypoint": facts.entrypoint,
            "versions": facts.versions,
            **facts.cost,
            "prs": facts.prs,
            "prompts": len(facts.prompts),
            "transcript": {
                "path": str(facts.path),
                "last_uuid": facts.last_uuid,
                **watermark(facts.size),
                "imported_at": datetime.now(UTC).isoformat(),
            },
        },
    )


def build_graph(facts: SessionFacts, repo_root: str) -> tuple[Node, list[Node], list[Edge]]:
    """Turn a session's facts into nodes and ``PART_OF`` edges.

    :param facts: The parsed session.
    :param repo_root: Repository the session belongs to (stored on the session).
    :return: ``(session node, prompt and event nodes, edges)``.
    """
    session = _session_node(facts, repo_root)
    nodes: list[Node] = []
    edges: list[Edge] = []

    def part_of(source: str, target: str) -> None:
        rel = str(EdgeRelation.PART_OF)
        edges.append(Edge(source, target, rel, id=f"{rel}:{source}:{target}"))

    for index, prompt in enumerate(facts.prompts):
        nodes.append(
            Node(
                kind=NodeKind.PROMPT,
                id=prompt.id,
                label=prompt.text[:80],
                text=prompt.text,
                role="user",
                turn_index=index,
                token_count=len(prompt.text.split()),
                category=str(classify_intent(prompt.text)),
                session_id=facts.session_id,
                first_seen=prompt.timestamp,
                last_seen=prompt.timestamp,
                metadata={"permission_mode": prompt.permission_mode}
                if prompt.permission_mode
                else {},
            )
        )
        part_of(prompt.id, session.id)

    known = {n.id for n in nodes}
    event_ids = {e.id for e in facts.events}
    for index, event in enumerate(facts.events):
        nodes.append(
            Node(
                kind=NodeKind.EVENT,
                id=event.id,
                label=event.label,
                status=event.status,
                category=event.category,
                turn_index=index,
                session_id=facts.session_id,
                first_seen=event.start,
                last_seen=event.end,
                metadata=event.meta,
            )
        )
        if event.parent_id in event_ids:
            part_of(event.id, event.parent_id)
        elif event.prompt_id in known:
            part_of(event.id, event.prompt_id)
        else:
            part_of(event.id, session.id)
    return session, nodes, edges


def import_session(facts: SessionFacts, store: AgentKGStore, repo_root: str) -> ImportResult:
    """Write one session's event layer into ``store``.

    :param facts: The parsed session.
    :param store: Target store.
    :param repo_root: Repository the session belongs to.
    :return: Counts for the import report.
    """
    session, nodes, edges = build_graph(facts, repo_root)
    owned = store.write_session(session, nodes, edges)
    return ImportResult(
        session_id=facts.session_id,
        prompts=len(facts.prompts),
        events=len(facts.events),
        owned=owned,
    )
