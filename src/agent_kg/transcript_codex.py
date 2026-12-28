# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.
# SPDX-License-Identifier: Elastic-2.0

"""transcript_codex.py -- read a Codex session into the same plain facts.

A Codex session is ``~/.codex/sessions/YYYY/MM/DD/rollout-<time>-<id>.jsonl``,
one JSON record per line, opening with a ``session_meta`` record. A subagent
has a rollout file of its own that starts with a copy of its parent's history.
The copied records keep their ids, which is how they are told apart: the
``subagent_history_start_ordinal`` that should mark the boundary has been seen
at the end of the file, past the subagent's own records. The format is undocumented and
changes between Codex versions, so all knowledge of it lives in this module.

Shell commands, file changes and subagents get the labels Claude Code uses
(``Bash``, ``Edit``, ``Write``, ``Agent``), so ``agentkg outcomes`` counts both
clients together. As in :mod:`agent_kg.transcript`, only allowlisted fields are
kept: no script, argument, diff, search query, answer or output text.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from agent_kg.transcript import (
    _NAME,
    Event,
    Prompt,
    SessionFacts,
    _clean_prompt,
    _records,
    _short_path,
    _ts,
    _version_key,
    bash_programs,
)

_AGENT_THREAD = re.compile(r'"agent_thread_id":\s*"([0-9a-f-]{36})"')
_SCRIPT_TOOL = re.compile(r"\btools\.(\w+)\(")
# The command of a tools.exec_command() call, when it is a double-quoted literal.
_SCRIPT_CMD = re.compile(r'\bcmd:\s*("(?:[^"\\\n]|\\.)*")')
_SCRIPT_EXIT = re.compile(r'^\{"chunk_id":"[^"]*",[^{}]{0,80}?"exit_code":(\d{1,3})\b')


def codex_meta(path: Path) -> dict[str, Any] | None:
    """Return a rollout file's ``session_meta`` payload, or None for other files.

    :param path: A ``.jsonl`` file.
    """
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            record = json.loads(fh.readline())
    except (OSError, ValueError):
        return None
    if not isinstance(record, dict) or record.get("type") != "session_meta":
        return None
    payload = record.get("payload")
    return payload if isinstance(payload, dict) and isinstance(payload.get("id"), str) else None


def is_subagent(meta: dict[str, Any]) -> bool:
    """Return True if a ``session_meta`` payload belongs to a subagent.

    :param meta: The payload.
    """
    return meta.get("thread_source") == "subagent"


def rollout_files(path: Path) -> list[Path]:
    """Return a session's rollout file, then those of its subagents.

    :param path: The session's own rollout file.
    """
    files = [path]
    # .../sessions/YYYY/MM/DD/rollout-*.jsonl; a subagent may start on a later day.
    root = path.parents[3] if len(path.parents) > 3 else None
    if root is None or root.name != "sessions":
        return files
    for current in files:
        text = current.read_text(encoding="utf-8", errors="replace")
        for thread in dict.fromkeys(_AGENT_THREAD.findall(text)):
            for found in sorted(root.glob(f"*/*/*/rollout-*-{thread}.jsonl")):
                meta = codex_meta(found)
                if found not in files and meta is not None and is_subagent(meta):
                    files.append(found)
    return files


def _seconds(value: Any) -> float:
    """Return a ``{"secs": ..., "nanos": ...}`` duration in seconds."""
    if not isinstance(value, dict):
        return 0.0
    try:
        return float(value.get("secs") or 0) + float(value.get("nanos") or 0) / 1e9
    except (TypeError, ValueError):
        return 0.0


def _output_blocks(output: Any) -> Iterator[str]:
    """Yield the text blocks of a tool output, which is a string or a list."""
    if isinstance(output, str):
        yield output
    elif isinstance(output, list):
        for block in output:
            if isinstance(block, dict) and isinstance(block.get("text"), str):
                yield block["text"]


class _CodexReader:
    """Accumulates one session's facts across its own and its subagents' files."""

    def __init__(self, facts: SessionFacts) -> None:
        self.facts = facts
        self.events: dict[str, Event] = {}
        self.agent_calls: dict[str, str] = {}
        self.turn_prompts: dict[str, str] = {}
        self.prompt_ids: set[str] = set()
        self.known: set[str] = set()  # event ids of the files already read
        self.responses: set[str] = set()
        self.usage: dict[str, Counter[str]] = {}
        self.versions: list[str] = []
        self.duration_ms = 0
        self.turn = ""

    def read(self, path: Path, meta: dict[str, Any], *, agent: bool = False) -> None:
        """Read one rollout file.

        :param path: The file.
        :param meta: Its ``session_meta`` payload.
        :param agent: True for a subagent's file.
        """
        facts = self.facts
        self.agent_id = meta["id"] if agent else ""
        self.parent_id = self.agent_calls.get(self.agent_id, "")
        if agent and not self.parent_id:
            facts.problems["subagent_without_parent"] += 1
        self.mode = ""
        self.scripts: list[Event] = []
        self.commands = 0
        for record in _records(path, facts.problems):
            payload = record.get("payload")
            ts = _ts(record.get("timestamp"))
            if not isinstance(payload, dict) or ts is None:
                continue
            if not agent:
                facts.first_ts = ts if facts.first_ts is None else min(facts.first_ts, ts)
                facts.last_ts = ts if facts.last_ts is None else max(facts.last_ts, ts)
            kind = record.get("type")
            if kind == "session_meta":
                self._session(payload)
            elif kind == "turn_context":
                self._turn(payload)
            elif kind == "token_usage_record":
                self._usage(payload)
            elif kind == "response_item":
                self._response(payload, ts)
            elif kind == "event_msg":
                self._message(payload, ts)
        self.known |= set(self.events)
        if self.commands:
            # This Codex version records each command as an item of its own, so
            # a script that only runs commands would count them twice.
            for event in self.scripts:
                self.events.pop(event.id, None)

    def finish(self) -> None:
        """Move the accumulated events and totals into the facts."""
        facts = self.facts
        facts.events = list(self.events.values())
        if self.versions:
            ordered = sorted(self.versions, key=_version_key)
            facts.versions = [ordered[0], ordered[-1]]
        if self.usage or self.duration_ms:
            facts.cost = {
                "duration_ms": self.duration_ms,
                "models": {model: dict(counts) for model, counts in self.usage.items()},
            }

    # -- records --------------------------------------------------------

    def _session(self, payload: dict[str, Any]) -> None:
        facts = self.facts
        version = payload.get("cli_version")
        if isinstance(version, str) and version not in self.versions:
            self.versions.append(version)
        if self.agent_id:
            return
        if not facts.cwd and isinstance(payload.get("cwd"), str):
            facts.cwd = payload["cwd"]
        origin = payload.get("originator")
        if not facts.entrypoint and isinstance(origin, str):
            name = origin.replace(" ", "-")
            facts.entrypoint = name if _NAME.match(name) else ""
        git = payload.get("git")
        if not facts.git_branch and isinstance(git, dict) and isinstance(git.get("branch"), str):
            facts.git_branch = git["branch"]

    def _turn(self, payload: dict[str, Any]) -> None:
        mode = payload.get("approval_policy")
        self.mode = mode if isinstance(mode, str) and _NAME.match(mode) else ""

    def _usage(self, payload: dict[str, Any]) -> None:
        model, usage = payload.get("model"), payload.get("usage")
        if not isinstance(model, str) or not _NAME.match(model) or not isinstance(usage, dict):
            return
        response = payload.get("response_id")
        if response in self.responses:
            return  # the parent's, copied into a subagent's file
        if isinstance(response, str):
            self.responses.add(response)
        counts = self.usage.setdefault(model, Counter())
        cached = int(usage.get("cached_input_tokens") or 0)
        counts["input"] += int(usage.get("input_tokens") or 0) - cached
        counts["cache_read"] += cached
        counts["output"] += int(usage.get("output_tokens") or 0)

    def _event(
        self, key: Any, label: str, ts: datetime, turn: Any, *, category: str = "tool"
    ) -> Event | None:
        """Return the event for a Codex id, creating it on first sight.

        None if the id is unusable, or belongs to a file already read.
        """
        if not isinstance(key, str) or not key:
            self.facts.problems["event_without_id"] += 1
            return None
        if not _NAME.match(label):
            self.facts.problems["bad_tool_name"] += 1
            return None
        node_id = f"event:{key}"
        if node_id in self.known:
            return None
        event = self.events.get(node_id)
        if event is None:
            event = Event(
                id=node_id,
                category=category,
                label=label,
                status="no_result",
                start=ts,
                end=ts,
                prompt_id="" if self.agent_id else self.turn_prompts.get(str(turn), ""),
                parent_id=self.parent_id,
            )
            if self.agent_id:
                event.meta.update(sidechain=True, agent_id=self.agent_id)
            self.events[node_id] = event
        return event

    def _response(self, payload: dict[str, Any], ts: datetime) -> None:
        kind = payload.get("type")
        if kind in ("function_call", "custom_tool_call"):
            passthrough = payload.get("internal_chat_message_metadata_passthrough")
            turn = passthrough.get("turn_id") if isinstance(passthrough, dict) else None
            name = str(payload.get("name", ""))
            space = payload.get("namespace")
            if isinstance(space, str) and space.startswith("mcp__"):
                name = f"{space}__{name}"
            script = payload.get("input") if name == "exec" else None
            shell = isinstance(script, str) and set(_SCRIPT_TOOL.findall(script)) == {
                "exec_command"
            }
            label = {"spawn_agent": "Agent"}.get(name, "Bash" if shell else name)
            event = self._event(payload.get("call_id"), label, ts, turn)
            if event is not None and shell:
                event.meta["programs"] = _script_programs(str(script))
                self.scripts.append(event)
        elif kind in ("function_call_output", "custom_tool_call_output"):
            node_id = f"event:{payload.get('call_id')}"
            if node_id in self.known:
                return
            event = self.events.get(node_id)
            if event is None:
                self.facts.problems["result_without_call"] += 1
                return
            event.end = max(ts, event.end)
            if event.status == "no_result":
                _classify(event, payload.get("output"))

    def _message(self, payload: dict[str, Any], ts: datetime) -> None:
        kind = payload.get("type")
        turn = payload.get("turn_id")
        if kind == "item_completed" and isinstance(payload.get("item"), dict):
            self._item(payload["item"], ts, turn)
        elif kind == "user_message":  # sessions recorded in "legacy" history mode
            self._prompt(payload, str(payload.get("message", "")), ts, self.turn)
        elif kind == "mcp_tool_call_end":
            call = payload.get("invocation")
            result = payload.get("result")
            done = result.get("Ok") if isinstance(result, dict) else None
            failed = not isinstance(done, dict) or done.get("isError") is True
            if isinstance(call, dict):
                self._mcp(payload.get("call_id"), call, failed, payload, ts, turn)
        elif kind == "task_started":
            self.turn = str(turn)
        elif kind == "task_complete" and not self.agent_id:
            if isinstance(payload.get("duration_ms"), int):
                self.duration_ms += payload["duration_ms"]
        elif (
            kind == "turn_aborted"
            and payload.get("reason") == "interrupted"
            and not self.agent_id  # a subagent is stopped by its parent, not the user
        ):
            event = self._event(f"abort:{turn}", "interrupt", ts, turn, category="interrupt")
            if event is not None:
                event.status = "interrupted"

    def _item(self, item: dict[str, Any], ts: datetime, turn: Any) -> None:
        kind = item.get("type")
        if kind == "UserMessage":
            content = item.get("content")
            blocks = content if isinstance(content, list) else []
            text = "\n".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict))
            self._prompt(item, text, ts, turn)
        elif kind == "CommandExecution":
            self._command(item, ts, turn)
        elif kind == "McpToolCall":
            self._mcp(item.get("id"), item, item.get("status") == "failed", item, ts, turn)
        elif kind == "FileChange":
            self._files(item, ts, turn)
        elif kind == "WebSearch":
            event = self._event(item.get("id"), "WebSearch", ts, turn)
            if event is not None:
                event.status = "ok"
        elif kind == "ContextCompaction":
            event = self._event(item.get("id"), "compact", ts, turn, category="compact")
            if event is not None:
                event.status = "ok"
        elif kind == "SubAgentActivity" and item.get("kind") == "started":
            event = self.events.get(f"event:{item.get('id')}")
            thread = item.get("agent_thread_id")
            if event is None or not isinstance(thread, str):
                return
            self.agent_calls[thread] = event.id
            model = item.get("model")
            if isinstance(model, str) and _NAME.match(model):
                event.meta["model"] = model

    def _prompt(self, source: dict[str, Any], text: str, ts: datetime, turn: Any) -> None:
        if self.agent_id:
            return
        # The composer's client_id, else the item's own id. "item-1" is only a
        # position in the session; the turn id stands in for it.
        key = source.get("client_id") or source.get("id")
        if not isinstance(key, str) or key.startswith("item-"):
            key = str(turn)
        node_id = f"prompt:{key}"
        self.turn_prompts[str(turn)] = node_id
        if node_id in self.prompt_ids:
            return
        self.prompt_ids.add(node_id)
        self.facts.prompts.append(
            Prompt(id=node_id, timestamp=ts, text=_clean_prompt(text), permission_mode=self.mode)
        )

    def _command(self, item: dict[str, Any], ts: datetime, turn: Any) -> None:
        event = self._event(item.get("id"), "Bash", ts, turn)
        if event is None:
            return
        self.commands += 1
        event.start = ts - timedelta(seconds=_seconds(item.get("duration")))
        command = item.get("command")
        if isinstance(command, list) and command:
            event.meta["programs"] = bash_programs(str(command[-1]))
        code = item.get("exit_code")
        event.status = "ok"
        if item.get("status") == "declined":
            event.status = "denied"
            event.meta.update(is_error=True, error_kind="denied", denial_kind="declined")
        elif isinstance(code, int) and code != 0:
            event.status = "error"
            event.meta.update(is_error=True, error_kind="exit_code", exit_code=code)
        elif item.get("status") == "failed":
            event.status = "error"
            event.meta.update(is_error=True, error_kind="other")

    def _mcp(
        self,
        key: Any,
        call: dict[str, Any],
        failed: bool,
        timed: dict[str, Any],
        ts: datetime,
        turn: Any,
    ) -> None:
        server, tool = str(call.get("server", "")), str(call.get("tool", ""))
        event = self._event(key, f"mcp__{server}__{tool}", ts, turn)
        if event is None:
            return
        event.start = min(event.start, ts - timedelta(seconds=_seconds(timed.get("duration"))))
        event.meta.update(mcp_server=server, mcp_tool=tool)
        event.status = "error" if failed else "ok"
        if failed:
            event.meta.update(is_error=True, error_kind="other")

    def _files(self, item: dict[str, Any], ts: datetime, turn: Any) -> None:
        changes = item.get("changes")
        if not isinstance(changes, dict):
            return
        for index, (path, change) in enumerate(changes.items()):
            added = isinstance(change, dict) and change.get("type") == "add"
            key = item.get("id") if index == 0 else f"{item.get('id')}:{index}"
            event = self._event(key, "Write" if added else "Edit", ts, turn)
            if event is None:
                return
            name = _short_path(path, self.facts.cwd)
            if name:
                event.meta["file"] = name
            status = item.get("status")
            event.status = {"completed": "ok", "declined": "denied"}.get(str(status), "error")
            if event.status != "ok":
                event.meta.update(
                    is_error=True, error_kind="denied" if event.status == "denied" else "other"
                )


def _script_programs(script: str) -> list[str]:
    """Return the programs run by the shell commands in an ``exec`` script."""
    programs: list[str] = []
    for literal in _SCRIPT_CMD.findall(script):
        try:
            command = json.loads(literal)
        except ValueError:
            continue
        programs += [p for p in bash_programs(command) if p not in programs]
    return programs[:5]


def _classify(event: Event, output: Any) -> None:
    """Set a tool event's status from the start of its output, which is discarded."""
    blocks = list(_output_blocks(output))
    head = blocks[0] if blocks else ""
    event.status = "ok"
    if head.startswith("Script failed"):
        event.status = "error"
        event.meta.update(is_error=True, error_kind="script_failed")
    elif head.startswith("aborted before dispatch"):
        event.status = "interrupted"
    elif event.label == "Bash":
        codes = [int(m.group(1)) for b in blocks[1:] if (m := _SCRIPT_EXIT.match(b))]
        failed = next((c for c in codes if c), 0)
        if failed:
            event.status = "error"
            event.meta.update(is_error=True, error_kind="exit_code", exit_code=failed)


def read_codex_session(path: str | os.PathLike[str]) -> SessionFacts:
    """Read a Codex session's rollout file and those of its subagents.

    :param path: The session's own ``rollout-*.jsonl`` file.
    :return: The session's facts.
    """
    path = Path(path)
    meta = codex_meta(path)
    if meta is None:
        raise ValueError(f"not a Codex rollout file: {path}")
    files = rollout_files(path)
    facts = SessionFacts(
        session_id=meta["id"],
        path=path,
        client="codex",
        size=sum(f.stat().st_size for f in files),
    )
    reader = _CodexReader(facts)
    reader.read(path, meta)
    for sub in files[1:]:
        reader.read(sub, codex_meta(sub) or {}, agent=True)
    reader.finish()
    return facts
