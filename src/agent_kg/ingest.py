# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.
# SPDX-License-Identifier: Elastic-2.0

"""ingest.py — Phase 1 incremental turn ingestion for AgentKG.

On every conversation turn:
  1. Create a Turn node
  2. Run NLP pipeline (intent, entities, topics)
  3. Deduplicate entities + topics against existing nodes
  4. Create/update linked nodes (Intent, Entity, Topic, Task)
  5. Add structural edges (FOLLOWS, ADDRESSES, EXPRESSES, MENTIONS, CREATES)
  6. Embed all new nodes into the vector store (async-friendly: called by caller)

Also handles implicit UserProfile updates (preferences, commitments, expertise)
by delegating to the profile module.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from agent_kg.nlp import classify_intent, extract_entities, extract_preferences, extract_topics
from agent_kg.schema import Edge, EdgeRelation, Node, NodeKind, TaskStatus

# Tags injected by Claude Code (IDE context, system reminders, hook markers) that
# should be stripped from text before NLP to prevent topic/entity pollution.
_XML_TAG = re.compile(r"<[a-zA-Z_][\w_-]*(?:\s[^>]*)?>.*?</[a-zA-Z_][\w_-]*>", re.DOTALL)
_SELF_CLOSING_TAG = re.compile(r"<[a-zA-Z_][\w_-]*(?:\s[^>]*)?/>")
_SESSION_SENTINEL = re.compile(r"^\s*Session ended\.\s*$", re.MULTILINE)

# Blocks the harness adds to a turn; stored text drops these and nothing else.
_HARNESS_TAGS = (
    "system-reminder",
    "ide_opened_file",
    "ide_selection",
    "ide_diagnostics",
    "command-name",
    "command-message",
    "command-args",
    "local-command-stdout",
    "local-command-stderr",
    "local-command-caveat",
    "user-prompt-submit-hook",
)
_HARNESS_BLOCK = re.compile(rf"<({'|'.join(_HARNESS_TAGS)})(?:\s[^>]*)?>.*?</\1>", re.DOTALL)

# Slash commands (e.g. /changelog-commit) start with / followed by a word character.
_SLASH_COMMAND = re.compile(r"^\s*/\w")

# Harness event notifications (background task / subagent completion notices),
# injected as if they were user turns. Their nested tag content survives
# _XML_TAG stripping, so they need their own check.
_TASK_NOTIFICATION = re.compile(r"^\s*<task-notification>")

# Minimum characters required after XML tag stripping to be worth ingesting.
# Set to 2 to catch truly empty turns (pure system-tag content) without
# rejecting any short but valid turn like "Hi." or "OK".
_MIN_CONTENT_CHARS = 2

# Window for treating an identical turn as a repeated ingest call rather than
# the user genuinely saying the same thing again. Observed double-ingests land
# 16-60ms apart; a real repeat ("ok", "yes") is minutes later.
_DUPLICATE_WINDOW_SECONDS = 5.0

# How many recent turns to scan for that duplicate. The scan stops early once
# it passes the window, so this is only an upper bound.
_DUPLICATE_SCAN_DEPTH = 10


def _should_skip_turn(text: str) -> bool:
    """Return True if this turn should be silently skipped at ingest time.

    Turns that are noise from the Claude Code harness — slash commands,
    near-empty turns after tag stripping, session sentinels, harness event
    notifications (background task / subagent completion notices) -- pollute
    the graph with unhelpful nodes and degrade search quality.

    :param text: Raw turn text (before any cleaning).
    :return: True if the turn should not be ingested.
    """
    # Skip slash commands (e.g. /changelog-commit, /release)
    if _SLASH_COMMAND.match(text):
        return True
    # Skip session-end sentinels
    if _SESSION_SENTINEL.match(text):
        return True
    # Skip harness event notifications (not the user speaking); their nested
    # tag content can survive _XML_TAG stripping below, so check explicitly.
    if _TASK_NOTIFICATION.match(text):
        return True
    # Skip turns that are effectively empty after stripping XML tags
    stripped = _XML_TAG.sub("", text)
    stripped = _SELF_CLOSING_TAG.sub("", stripped).strip()
    if len(stripped) < _MIN_CONTENT_CHARS:
        return True
    return False


def _normalize_for_compare(text: str) -> str:
    """Normalize turn text for duplicate detection.

    :param text: Raw turn text.
    :return: Whitespace-collapsed, case-folded key.
    """
    return " ".join(text.split()).casefold()


def _is_recent_duplicate(
    text: str,
    session: Session,
    store: AgentKGStore,
    now: datetime,
) -> bool:
    """Return True if this exact text was already ingested moments ago.

    Duplicate Turn nodes arise when a caller invokes ingest twice for a single
    turn. Those land milliseconds apart, whereas a user genuinely repeating
    themselves does so much later, so the check is bounded by time rather than
    by content alone.

    :param text: Raw turn text about to be ingested.
    :param session: Active session (duplicates are only checked within it).
    :param store: Backing store to scan.
    :param now: Timestamp of the incoming turn.
    :return: True if an identical turn was ingested inside the window.
    """
    # Stored text is tag-stripped (older rows are raw), so compare cleaned forms.
    key = _normalize_for_compare(_clean_for_nlp(text))
    recent = store.get_all_turns(session_id=session.id)[-_DUPLICATE_SCAN_DEPTH:]
    for prior in reversed(recent):
        created = prior.created_at
        if created is None:
            continue
        if created.tzinfo is None:
            created = created.replace(tzinfo=UTC)
        if (now - created).total_seconds() > _DUPLICATE_WINDOW_SECONDS:
            break
        if _normalize_for_compare(_clean_for_nlp(prior.text)) == key:
            return True
    return False


def _clean_for_nlp(text: str) -> str:
    """Strip system/IDE context tags before NLP processing.

    Removes ``<ide_opened_file>``, ``<system-reminder>``, and other
    XML-like tags injected by the Claude Code harness, as well as
    session-end sentinel lines, and collapses whitespace.  The Turn node
    stores :func:`_strip_harness_tags` instead, which is narrower.

    :param text: Raw turn text, potentially containing system tags.
    :return: Cleaned text suitable for intent/topic/entity extraction.
    """
    cleaned = _XML_TAG.sub(" ", text)
    cleaned = _SELF_CLOSING_TAG.sub(" ", cleaned)
    cleaned = _SESSION_SENTINEL.sub(" ", cleaned)
    return re.sub(r"\s+", " ", cleaned).strip()


def _strip_harness_tags(text: str) -> str:
    """Remove the Claude Code harness's own blocks, keeping everything else.

    Only the tags in ``_HARNESS_TAGS`` are removed, each with its matching
    closing tag, so a ``<div>`` or a ``<placeholder>`` the user wrote stays,
    and so does pasted content. Newlines and indentation are kept.

    :param text: Raw turn text.
    :return: The text as stored on the Turn node.
    """
    cleaned = _HARNESS_BLOCK.sub(" ", text)
    cleaned = _SESSION_SENTINEL.sub(" ", cleaned)
    return cleaned.strip()


if TYPE_CHECKING:
    from agent_kg.session import Session
    from agent_kg.store import AgentKGStore

# --- Task extraction heuristics ------------------------------------------------

_TASK_IMPERATIVE = re.compile(
    r"^\s*(?:please\s+)?(?:can\s+you\s+|could\s+you\s+|would\s+you\s+)?"
    r"((?:add|create|write|implement|build|fix|update|remove|delete|refactor|"
    r"run|test|deploy|generate|make|set\s+up|configure|install|check|review)"
    r"\s+.{5,80}?)(?:\.|$)",
    re.I,
)

_TASK_RESOLUTION = re.compile(
    r"\b(?:done|finished|completed|fixed|resolved|implemented|added|removed|"
    r"working\s+now|looks\s+good|that\s+works?)\b",
    re.I,
)


def _extract_tasks(text: str) -> list[str]:
    """Extract candidate task descriptions from imperative sentences."""
    tasks = []
    for m in _TASK_IMPERATIVE.finditer(text):
        desc = m.group(1).strip().rstrip(".,;!")
        if len(desc) >= 8:
            tasks.append(desc)
    return tasks[:3]


def _looks_like_resolution(text: str) -> bool:
    """Return True if this turn appears to resolve/complete a task."""
    return bool(_TASK_RESOLUTION.search(text))


# -------------------------------------------------------------------------------


class IngestResult:
    """Result of ingesting a single turn.

    :param turn_node: The created Turn node.
    :param intent_node: The created Intent node (may be None).
    :param topic_nodes: Topic nodes created or merged.
    :param entity_nodes: Entity nodes created or merged.
    :param task_nodes: Task nodes created.
    :param edges_created: Number of new edges added.
    :param profile_updates: Preference/commitment/expertise records found.
    :param skip_reason: Why the turn was skipped, or None if it was ingested.
    """

    def __init__(self) -> None:
        self.turn_node: Node | None = None
        self.intent_node: Node | None = None
        self.topic_nodes: list[Node] = []
        self.entity_nodes: list[Node] = []
        self.task_nodes: list[Node] = []
        self.edges_created: int = 0
        self.profile_updates: list[dict[str, Any]] = []
        self.skipped: bool = False
        self.skip_reason: str | None = None

    def __repr__(self) -> str:
        if self.skipped:
            return "IngestResult(skipped=True)"
        return (
            f"IngestResult(topics={len(self.topic_nodes)}, "
            f"entities={len(self.entity_nodes)}, tasks={len(self.task_nodes)}, "
            f"profile_updates={len(self.profile_updates)})"
        )


def ingest_turn(
    text: str,
    role: str,
    session: Session,
    store: AgentKGStore,
    embed: bool = True,
) -> IngestResult:
    """Ingest a single conversation turn into the AgentKG.

    Phase 1 — runs synchronously. Embedding (vector-store writes) is included
    when ``embed=True`` (default). Set ``embed=False`` for deferred batch
    embedding via :func:`~agent_kg.consolidate.consolidate`.

    :param text: Raw turn text.
    :param role: ``"user"`` or ``"assistant"``.
    :param session: Active :class:`~agent_kg.session.Session`.
    :param store: Backing :class:`~agent_kg.store.AgentKGStore`.
    :param embed: Whether to write embeddings immediately (default True).
    :return: :class:`IngestResult` with all created/merged nodes.
    """
    result = IngestResult()

    # Skip noise turns (slash commands, empty-after-stripping, session sentinels)
    if _should_skip_turn(text):
        result.skipped = True
        result.skip_reason = "noise"
        return result

    now = datetime.now(UTC)

    # Drop a repeated ingest of the same turn before it consumes a turn index.
    if _is_recent_duplicate(text, session, store, now):
        result.skipped = True
        result.skip_reason = "duplicate"
        return result

    turn_idx = session.next_turn_index()

    # Strip IDE/system tags: NLP sees the whitespace-collapsed form, and the
    # Turn node stores the tag-free text with its layout kept.
    nlp_text = _clean_for_nlp(text)
    stored_text = _strip_harness_tags(text)

    # ------------------------------------------------------------------
    # 1. Create Turn node
    # ------------------------------------------------------------------
    token_count = len(stored_text.split())  # rough approximation
    turn_node = Node(
        kind=NodeKind.TURN,
        label=nlp_text[:80],
        text=stored_text,
        role=role,
        turn_index=turn_idx,
        token_count=token_count,
        session_id=session.id,
        created_at=now,
        updated_at=now,
        first_seen=now,
        last_seen=now,
    )
    store.upsert_node(turn_node)
    if embed:
        store.embed_node(turn_node)
    result.turn_node = turn_node

    # ------------------------------------------------------------------
    # 2. FOLLOWS edge from previous turn
    # ------------------------------------------------------------------
    all_turns = store.get_all_turns(session_id=session.id)
    prev_turns = [t for t in all_turns if t.turn_index < turn_idx and t.id != turn_node.id]
    if prev_turns:
        prev = max(prev_turns, key=lambda t: t.turn_index)
        store.add_edge(
            Edge(source_id=prev.id, target_id=turn_node.id, relation=EdgeRelation.FOLLOWS)
        )
        result.edges_created += 1

    # ------------------------------------------------------------------
    # 3. Intent classification (user turns only: intent is what the user
    #    wants, and assistant prose was being filed as corrections)
    # ------------------------------------------------------------------
    if role == "user":
        category = classify_intent(nlp_text)
        intent_node = Node(
            kind=NodeKind.INTENT,
            label=str(category),
            text=nlp_text[:200],
            category=str(category),
            session_id=session.id,
            created_at=now,
            updated_at=now,
            first_seen=now,
            last_seen=now,
        )
        store.upsert_node(intent_node)
        if embed:
            store.embed_node(intent_node)
        store.add_edge(
            Edge(source_id=turn_node.id, target_id=intent_node.id, relation=EdgeRelation.EXPRESSES)
        )
        result.intent_node = intent_node
        result.edges_created += 1

    # ------------------------------------------------------------------
    # 4. Topic extraction + dedup
    # ------------------------------------------------------------------
    topic_labels = extract_topics(nlp_text)
    seen_topic_labels: set[str] = set()
    for label in topic_labels:
        key = label.lower().strip()
        if key in seen_topic_labels:
            continue
        seen_topic_labels.add(key)
        # Try to merge with existing topic
        existing = store.find_similar_node(label, NodeKind.TOPIC, threshold=0.88)
        if existing:
            store.update_node_field(existing.id, "last_seen", now.isoformat())
            topic_node = existing
        else:
            topic_node = Node(
                kind=NodeKind.TOPIC,
                label=label,
                text=label,
                session_id=session.id,
                created_at=now,
                updated_at=now,
                first_seen=now,
                last_seen=now,
            )
            store.upsert_node(topic_node)
            if embed:
                store.embed_node(topic_node)
        store.add_edge(
            Edge(source_id=turn_node.id, target_id=topic_node.id, relation=EdgeRelation.ADDRESSES)
        )
        result.topic_nodes.append(topic_node)
        result.edges_created += 1

    # ------------------------------------------------------------------
    # 5. Entity extraction + dedup
    # ------------------------------------------------------------------
    entities = extract_entities(nlp_text)
    seen_entity_labels: set[str] = set()
    for ent in entities:
        label = ent["label"]
        key = label.lower().strip()
        if key in seen_entity_labels:
            continue
        seen_entity_labels.add(key)
        kind_str = ent.get("kind", "concept")
        existing = store.find_similar_node(label, NodeKind.ENTITY, threshold=0.90)
        if existing:
            store.update_node_field(existing.id, "last_seen", now.isoformat())
            entity_node = existing
        else:
            entity_node = Node(
                kind=NodeKind.ENTITY,
                label=label,
                text=label,
                source=kind_str,
                session_id=session.id,
                created_at=now,
                updated_at=now,
                first_seen=now,
                last_seen=now,
            )
            store.upsert_node(entity_node)
            if embed:
                store.embed_node(entity_node)
        store.add_edge(
            Edge(source_id=turn_node.id, target_id=entity_node.id, relation=EdgeRelation.MENTIONS)
        )
        result.entity_nodes.append(entity_node)
        result.edges_created += 1

    # ------------------------------------------------------------------
    # 6. Task extraction (user turns only)
    # ------------------------------------------------------------------
    if role == "user":
        task_descs = _extract_tasks(nlp_text)
        for desc in task_descs:
            task_node = Node(
                kind=NodeKind.TASK,
                label=desc[:80],
                text=desc,
                status=str(TaskStatus.OPEN),
                session_id=session.id,
                created_at=now,
                updated_at=now,
                first_seen=now,
                last_seen=now,
            )
            store.upsert_node(task_node)
            if embed:
                store.embed_node(task_node)
            store.add_edge(
                Edge(source_id=turn_node.id, target_id=task_node.id, relation=EdgeRelation.CREATES)
            )
            result.task_nodes.append(task_node)
            result.edges_created += 1

    # 6b. Task resolution detection
    if _looks_like_resolution(nlp_text):
        open_tasks = store.get_open_tasks()
        for task in open_tasks:
            # Naively resolve the most recent open task
            store.update_node_field(task.id, "status", str(TaskStatus.COMPLETED))
            store.add_edge(
                Edge(source_id=turn_node.id, target_id=task.id, relation=EdgeRelation.RESOLVES)
            )
            result.edges_created += 1
            break  # only resolve the most recent

    # ------------------------------------------------------------------
    # 7. Profile update signals (user turns only)
    # ------------------------------------------------------------------
    if role == "user":
        prefs = extract_preferences(nlp_text)
        result.profile_updates = prefs

    session.record_turn()
    return result
