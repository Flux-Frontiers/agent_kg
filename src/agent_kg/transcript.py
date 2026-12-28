# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.
# SPDX-License-Identifier: Elastic-2.0

"""transcript.py -- read a Claude Code session transcript into plain facts.

A transcript is ``~/.claude/projects/<project>/<session-id>.jsonl``, one JSON
record per line, with subagent transcripts in
``<session-id>/subagents/agent-<id>.jsonl`` beside an ``agent-<id>.meta.json``.
The format is undocumented and changes between Claude Code versions, so all
knowledge of it lives in this module. Record types this module does not read
are ignored; malformed lines are counted in :attr:`SessionFacts.problems`.
Codex sessions are read by :mod:`agent_kg.transcript_codex`; the functions
here that take a path accept either client's.

Nothing here touches a store. Tool inputs and outputs are read only to derive
the allowlisted fields in :func:`_tool_meta` and :func:`_error_kind`; no input
value outside that allowlist and no output text is kept.
"""

from __future__ import annotations

import json
import os
import re
import shlex
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

#: Raise whenever parsing or the kept fields change, so that stores holding
#: rows from an older parser read every transcript again.
PARSER_VERSION = 2

_INTERRUPT_PREFIX = "[Request interrupted by user"
_NAME = re.compile(r"^[A-Za-z0-9_.+-]{1,64}$")
_PROGRAM = re.compile(r"^[A-Za-z0-9_.+-]{1,32}$")
_PATH = re.compile(r"^[\w ./~@+,=-]{1,240}$")
_HOST = re.compile(r"^[a-z0-9.-]{1,100}$")
_EXIT_CODE = re.compile(r"^Exit code (\d{1,3})\b")
# A heredoc's body, keeping the rest of the line that opens it.
_HEREDOC = re.compile(r"<<-?\s*(['\"]?)(\w+)\1([^\n]*)\n.*?\n[ \t]*\2[ \t]*(?=\n|$)", re.S)
_ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_OPERATOR_CHARS = frozenset("();<>|&")
_OPERATOR = re.compile(r"\(\(|\)\)|&&|\|\||;;|\|&|&>>?|<<<|>>|>&|<&|[();<>|&]")
# Words that run the next word as the command.
_PREFIXES = {
    "env",
    "command",
    "exec",
    "time",
    "sudo",
    "nohup",
    "npx",
    "then",
    "do",
    "else",
    "if",
    "elif",
    "while",
    "until",
    "!",
    "{",
    "}",
}
_WRAPPERS = {("poetry", "run"), ("uv", "run")}
# Words that open a clause whose words are not commands, up to the next separator.
_CLAUSES = {"for", "case", "select", "function"}
_CLOSERS = {"done", "fi", "esac"}
_SKIP_PROGRAMS = {"cd", "export", "true", "set", ".", "source"}
_MAX_PROGRAMS = 5


@dataclass
class Prompt:
    """One human prompt.

    :param id: Graph node id, ``prompt:<promptId>``.
    :param timestamp: When the prompt was sent.
    :param text: Prompt text with harness tags removed.
    :param permission_mode: Permission mode in force, if recorded.
    """

    id: str
    timestamp: datetime
    text: str
    permission_mode: str = ""


@dataclass
class Event:
    """One thing that happened in a session: a tool call or a harness event.

    :param id: Graph node id, ``event:<tool_use_id>`` or ``event:<record uuid>``.
    :param category: ``tool``, ``interrupt``, ``api_error``, ``compact`` or ``hook``.
    :param label: Tool name, or the event name for other categories.
    :param status: ``ok``, ``error``, ``denied``, ``no_result`` (a call whose result
        was never recorded), ``interrupted`` or ``cancelled``.
    :param start: When the event began.
    :param end: When it ended (the tool result's timestamp for a tool call).
    :param prompt_id: Node id of the prompt it belongs to, if known.
    :param parent_id: Node id of the ``Agent`` call a subagent event belongs to.
    :param meta: Allowlisted metadata.
    """

    id: str
    category: str
    label: str
    status: str
    start: datetime
    end: datetime
    prompt_id: str = ""
    parent_id: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class SessionFacts:
    """Everything kept from one session's transcript files.

    :param session_id: The client's session id.
    :param path: Path to the main transcript.
    :param client: The program that recorded it, ``claude-code`` or ``codex``.
    :param size: Total bytes of the main and subagent transcripts.
    :param last_uuid: uuid of the last record in the main transcript.
    :param cwd: First recorded working directory.
    :param first_ts: Earliest record timestamp.
    :param last_ts: Latest record timestamp.
    :param title: Custom title, else the AI-written title.
    :param git_branch: First recorded git branch.
    :param entrypoint: First recorded entrypoint (``cli``, ``claude-vscode``, ...).
    :param versions: Lowest and highest Claude Code versions recorded.
    :param cost: Totals from the last ``cost-state`` record.
    :param prs: Pull requests linked to the session.
    :param prompts: Human prompts, in order.
    :param events: Events, in order; subagent events follow the parent's.
    :param problems: Counts of lines or records that could not be read.
    """

    session_id: str
    path: Path
    client: str = "claude-code"
    size: int = 0
    last_uuid: str = ""
    cwd: str = ""
    first_ts: datetime | None = None
    last_ts: datetime | None = None
    title: str = ""
    git_branch: str = ""
    entrypoint: str = ""
    versions: list[str] = field(default_factory=list)
    cost: dict[str, Any] = field(default_factory=dict)
    prs: list[dict[str, Any]] = field(default_factory=list)
    prompts: list[Prompt] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    problems: Counter[str] = field(default_factory=Counter)


def iter_transcripts(root: str | os.PathLike[str]) -> Iterator[Path]:
    """Yield main session transcripts under ``root``, skipping subagent files.

    :param root: A transcript file, or a directory searched recursively.
    :return: Iterator of ``.jsonl`` paths.
    """
    from agent_kg.transcript_codex import codex_meta, is_subagent  # noqa: PLC0415 -- circular

    root = Path(root)
    for path in [root] if root.is_file() else sorted(root.rglob("*.jsonl")):
        if "subagents" in path.parts and path != root:
            continue
        meta = codex_meta(path)
        if meta is None or not is_subagent(meta):
            yield path


def session_id(path: str | os.PathLike[str]) -> str:
    """Return the id of the session a transcript records.

    :param path: The main transcript.
    """
    from agent_kg.transcript_codex import codex_meta  # noqa: PLC0415 -- circular

    meta = codex_meta(Path(path))
    return meta["id"] if meta else Path(path).stem


def transcript_size(path: str | os.PathLike[str]) -> int:
    """Return the total bytes of a session's main and subagent transcripts.

    :param path: The main transcript.
    """
    from agent_kg.transcript_codex import codex_meta, rollout_files  # noqa: PLC0415 -- circular

    path = Path(path)
    if codex_meta(path):
        return sum(f.stat().st_size for f in rollout_files(path))
    sub_dir = path.with_suffix("") / "subagents"
    subs = sub_dir.glob("agent-*.jsonl") if sub_dir.is_dir() else []
    return path.stat().st_size + sum(s.stat().st_size for s in subs)


def _ts(value: Any) -> datetime | None:
    """Parse a transcript timestamp, or return None."""
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _records(path: Path, problems: Counter[str]) -> Iterator[dict[str, Any]]:
    """Yield the JSON object on each line of ``path``.

    :param path: A ``.jsonl`` file.
    :param problems: Counter that receives ``bad_line`` for unreadable lines.
    """
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except ValueError:
                problems["bad_line"] += 1
                continue
            if isinstance(record, dict):
                yield record


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(p) for p in re.findall(r"\d+", version))


def _origin(record: dict[str, Any]) -> str:
    """Return who produced a user record: ``human``, ``task-notification``, ..."""
    for key in ("origin", "turnOrigin"):
        value = record.get(key)
        if isinstance(value, dict) and isinstance(value.get("kind"), str):
            return value["kind"]
    return ""


def _blocks(record: dict[str, Any]) -> list[dict[str, Any]]:
    content = (record.get("message") or {}).get("content")
    if isinstance(content, str):
        return [{"type": "text", "text": content}]
    if isinstance(content, list):
        return [b for b in content if isinstance(b, dict)]
    return []


def _text(blocks: list[dict[str, Any]]) -> str:
    return "\n".join(str(b.get("text", "")) for b in blocks if b.get("type") == "text")


def _clean_prompt(text: str) -> str:
    """Remove harness tags (and their contents) from prompt text."""
    from agent_kg.ingest import _clean_for_nlp  # noqa: PLC0415 -- spaCy-free, but heavy package

    return _clean_for_nlp(text)


def bash_programs(command: str) -> list[str]:
    """Return the program names a shell command runs, without arguments.

    Heredoc bodies are removed and the rest is tokenized with :mod:`shlex`,
    so quoted strings stay single tokens and are never read as commands. A
    command whose quotes do not balance yields nothing. A word counts as a
    program only in command position: at the start, or after ``;``, ``&&``,
    ``||``, ``|``, ``&`` or a parenthesis. Assignments, wrappers (``env -u X``,
    ``poetry run``, ``uv run``, ``npx``), compound-command keywords, function
    definitions, array literals and redirect targets are skipped. Only names
    matching a strict pattern are kept, and never more than five.

    :param command: The Bash tool's ``command`` input.
    :return: Program basenames in order of appearance, deduplicated.
    """
    text = _HEREDOC.sub(r" \3", command.replace("\\\n", " ")).replace("\n", " ; ")
    lexer = shlex.shlex(text, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    try:
        raw = list(lexer)
    except ValueError:
        return []
    # shlex glues neighboring operators into one token (``));``); split them.
    tokens: list[str] = []
    for tok in raw:
        if tok and set(tok) <= _OPERATOR_CHARS:
            tokens.extend(_OPERATOR.findall(tok))
        else:
            tokens.append(tok)

    programs: list[str] = []
    at_command = True
    i = 0
    while i < len(tokens) and len(programs) < _MAX_PROGRAMS:
        tok = tokens[i]
        nxt = tokens[i + 1] if i + 1 < len(tokens) else ""
        if tok and set(tok) <= _OPERATOR_CHARS:
            if "<" in tok or ">" in tok:
                i += 2  # a redirect and its target
                continue
            if tok == "((":
                while i < len(tokens) and tokens[i] != "))":
                    i += 1  # arithmetic
                i += 1
                continue
            if tok == "(" and i and tokens[i - 1].endswith("="):
                while i < len(tokens) and tokens[i] != ")":
                    i += 1  # an array literal
            # A closing parenthesis ends a command; the next word is not one.
            at_command = not tok.startswith(")")
            i += 1
            continue
        if not at_command:
            i += 1
            continue
        if tok in _CLAUSES:
            while i < len(tokens) and tokens[i] not in (";", "&&", "||", "|", "&"):
                i += 1
            continue
        if nxt == "()":
            i += 2  # a function definition (shlex joins the parentheses)
            continue
        if nxt == "(" and i + 2 < len(tokens) and tokens[i + 2] == ")":
            i += 3  # a function definition, spaced
            continue
        if tok in ("env", "command", "exec", "time", "sudo", "nohup", "npx"):
            i += 1
            while i < len(tokens) and tokens[i].startswith("-"):
                i += 2 if tokens[i] == "-u" else 1
            continue
        if tok in _PREFIXES or tok in _CLOSERS or (_ASSIGNMENT.match(tok) and not nxt == "("):
            i += 1
            continue
        if (tok, nxt) in _WRAPPERS:
            i += 2
            continue
        at_command = False
        name = os.path.basename(tok)
        if (
            name not in _SKIP_PROGRAMS
            and not name.startswith("-")
            and not name.isdigit()
            and _PROGRAM.match(name)
            and name not in programs
        ):
            programs.append(name)
        i += 1
    return programs


def _short_path(value: Any, repo_root: str) -> str | None:
    """Return a repo-relative or ``~``-abbreviated path, or None if unsafe."""
    if not isinstance(value, str) or not value:
        return None
    path = value
    if repo_root and (path == repo_root or path.startswith(repo_root.rstrip("/") + "/")):
        path = os.path.relpath(path, repo_root)
    else:
        home = os.path.expanduser("~")
        if path.startswith(home + "/"):
            path = "~" + path[len(home) :]
    return path if _PATH.match(path) else None


def _tool_meta(name: str, tool_input: Any, repo_root: str) -> dict[str, Any]:
    """Return the allowlisted metadata for one tool call.

    :param name: Tool name.
    :param tool_input: The ``tool_use`` block's ``input``.
    :param repo_root: Repository root, for relative file paths.
    :return: Metadata; every value has passed a pattern check.
    """
    meta: dict[str, Any] = {}
    args = tool_input if isinstance(tool_input, dict) else {}
    if name.startswith("mcp__"):
        parts = name.split("__")
        if len(parts) >= 3 and _NAME.match(parts[1]) and _NAME.match(parts[-1]):
            meta["mcp_server"], meta["mcp_tool"] = parts[1], parts[-1]
    elif name == "Bash" and isinstance(args.get("command"), str):
        meta["programs"] = bash_programs(args["command"])
    elif name in ("Read", "Write", "Edit", "NotebookEdit"):
        path = _short_path(args.get("file_path") or args.get("notebook_path"), repo_root)
        if path:
            meta["file"] = path
    elif name == "WebFetch" and isinstance(args.get("url"), str):
        host = (urlparse(args["url"]).hostname or "").lower()
        if _HOST.match(host):
            meta["host"] = host
    elif name == "Agent":
        for key in ("subagent_type", "model"):
            if isinstance(args.get(key), str) and _NAME.match(args[key]):
                meta[key] = args[key]
    elif name == "Skill" and isinstance(args.get("skill"), str):
        if re.match(r"^[A-Za-z0-9_.:-]{1,80}$", args["skill"]):
            meta["skill"] = args["skill"]
    return meta


def _error_kind(block: dict[str, Any]) -> tuple[str, int | None]:
    """Classify a failed tool result from the start of its text.

    The text is read here and discarded; only the class and an exit code are
    returned.

    :param block: A ``tool_result`` block with ``is_error`` set.
    :return: ``(error_kind, exit_code)``.
    """
    content = block.get("content")
    if isinstance(content, list):
        content = _text([b for b in content if isinstance(b, dict)])
    head = str(content or "")[:200].lstrip()
    match = _EXIT_CODE.match(head)
    if match:
        return "exit_code", int(match.group(1))
    if head.startswith("<tool_use_error>"):
        return "tool_use_error", None
    if "does not exist" in head[:80]:
        return "file_not_found", None
    return "other", None


class _Reader:
    """Accumulates one session's facts across its main and subagent files."""

    def __init__(self, facts: SessionFacts) -> None:
        self.facts = facts
        self.tool_events: dict[str, Event] = {}
        self.current_prompt = ""
        self.prompt_ids: set[str] = set()
        self.versions: list[str] = []
        self.custom_title = ""
        self.ai_title = ""

    def _event(self, record: dict[str, Any], category: str, label: str, status: str, **meta: Any):
        ts = _ts(record.get("timestamp"))
        uuid = record.get("uuid")
        if ts is None or not isinstance(uuid, str):
            self.facts.problems[f"{category}_without_id"] += 1
            return
        self.facts.events.append(
            Event(
                id=f"event:{uuid}",
                category=category,
                label=label,
                status=status,
                start=ts,
                end=ts,
                prompt_id=self.current_prompt,
                meta={k: v for k, v in meta.items() if v is not None},
            )
        )

    def read(self, path: Path, *, agent_id: str = "", parent_id: str = "") -> None:
        """Read one transcript file.

        :param path: Main or subagent transcript.
        :param agent_id: Subagent id, for subagent files.
        :param parent_id: Node id of the ``Agent`` call that started the subagent.
        """
        facts = self.facts
        sidechain = bool(agent_id)
        for record in _records(path, facts.problems):
            kind = record.get("type")
            ts = _ts(record.get("timestamp"))
            if ts is not None and not sidechain:
                facts.first_ts = ts if facts.first_ts is None else min(facts.first_ts, ts)
                facts.last_ts = ts if facts.last_ts is None else max(facts.last_ts, ts)
            if not sidechain:
                if isinstance(record.get("uuid"), str):
                    facts.last_uuid = record["uuid"]
                self._session_fields(record)
            if kind == "user":
                self._user(record, ts, sidechain)
            elif kind == "assistant":
                self._assistant(record, ts, agent_id, parent_id)
            elif kind == "system" and not sidechain:
                self._system(record)
            elif kind == "attachment" and not sidechain:
                self._attachment(record)

    def _session_fields(self, record: dict[str, Any]) -> None:
        facts = self.facts
        kind = record.get("type")
        if not facts.cwd and isinstance(record.get("cwd"), str):
            facts.cwd = record["cwd"]
        if not facts.git_branch and isinstance(record.get("gitBranch"), str):
            facts.git_branch = record["gitBranch"]
        if not facts.entrypoint and isinstance(record.get("entrypoint"), str):
            facts.entrypoint = record["entrypoint"]
        if isinstance(record.get("version"), str) and record["version"] not in self.versions:
            self.versions.append(record["version"])
        if kind == "custom-title" and isinstance(record.get("customTitle"), str):
            self.custom_title = record["customTitle"]
        elif kind == "ai-title" and isinstance(record.get("aiTitle"), str):
            self.ai_title = record["aiTitle"]
        elif kind == "cost-state":
            facts.cost = {
                "cost_usd": record.get("totalCostUSD"),
                "duration_ms": record.get("totalDuration"),
                "api_ms": record.get("totalAPIDuration"),
                "tool_ms": record.get("totalToolDuration"),
                "lines_added": record.get("totalLinesAdded"),
                "lines_removed": record.get("totalLinesRemoved"),
                "models": {
                    model: {
                        "cost_usd": usage.get("costUSD"),
                        "input": usage.get("inputTokens"),
                        "output": usage.get("outputTokens"),
                        "cache_read": usage.get("cacheReadInputTokens"),
                    }
                    for model, usage in (record.get("modelUsage") or {}).items()
                    if isinstance(usage, dict) and _NAME.match(str(model))
                },
            }
        elif kind == "pr-link":
            pr = {"repo": record.get("prRepository"), "number": record.get("prNumber")}
            if (
                isinstance(pr["number"], int)
                and isinstance(pr["repo"], str)
                and pr not in facts.prs
            ):
                facts.prs.append(pr)

    def _user(self, record: dict[str, Any], ts: datetime | None, sidechain: bool) -> None:
        blocks = _blocks(record)
        results = [b for b in blocks if b.get("type") == "tool_result"]
        text = _text(blocks)
        prompt_id = record.get("promptId")
        if text.lstrip().startswith(_INTERRUPT_PREFIX):
            if isinstance(prompt_id, str) and f"prompt:{prompt_id}" in self.prompt_ids:
                self.current_prompt = f"prompt:{prompt_id}"
            if not sidechain:
                self._event(
                    record,
                    "interrupt",
                    "interrupt",
                    "interrupted",
                    during_tool_use="for tool use" in text[:60],
                )
            return
        for block in results:
            self._tool_result(record, block, ts)
        if results or sidechain or record.get("isMeta") or record.get("isCompactSummary"):
            return
        if _origin(record) != "human" or ts is None:
            return
        node_id = (
            f"prompt:{prompt_id}" if isinstance(prompt_id, str) else f"prompt:{record.get('uuid')}"
        )
        self.current_prompt = node_id
        if node_id in self.prompt_ids:
            return
        self.prompt_ids.add(node_id)
        mode = record.get("permissionMode")
        self.facts.prompts.append(
            Prompt(
                id=node_id,
                timestamp=ts,
                text=_clean_prompt(text),
                permission_mode=mode if isinstance(mode, str) and _NAME.match(mode) else "",
            )
        )

    def _tool_result(
        self, record: dict[str, Any], block: dict[str, Any], ts: datetime | None
    ) -> None:
        event = self.tool_events.get(str(block.get("tool_use_id")))
        if event is None:
            self.facts.problems["result_without_call"] += 1
            return
        if ts is not None:
            event.end = max(ts, event.start)
        prompt_id = record.get("promptId")
        if (
            not event.parent_id
            and isinstance(prompt_id, str)
            and f"prompt:{prompt_id}" in self.prompt_ids
        ):
            event.prompt_id = f"prompt:{prompt_id}"
        denial = record.get("toolDenialKind")
        decision = record.get("permissionDecision")
        if isinstance(decision, dict):
            for key, out in (("decision", "permission_decision"), ("source", "permission_source")):
                if isinstance(decision.get(key), str) and _NAME.match(decision[key]):
                    event.meta[out] = decision[key]
        event.status = "ok"
        if isinstance(denial, str) and _NAME.match(denial):
            event.status = "denied"
            event.meta.update(is_error=True, error_kind="denied", denial_kind=denial)
        elif block.get("is_error") is True:
            error_kind, exit_code = _error_kind(block)
            event.status = "error"
            event.meta.update(is_error=True, error_kind=error_kind)
            if exit_code is not None:
                event.meta["exit_code"] = exit_code

    def _assistant(
        self, record: dict[str, Any], ts: datetime | None, agent_id: str, parent_id: str
    ) -> None:
        if ts is None:
            return
        error = record.get("error")
        if isinstance(error, str) and not agent_id and _NAME.match(error):
            self._event(record, "api_error", "api_error", "error", error=error)
        for block in _blocks(record):
            if block.get("type") != "tool_use" or not isinstance(block.get("id"), str):
                continue
            name = str(block.get("name", ""))
            if not _NAME.match(name):
                self.facts.problems["bad_tool_name"] += 1
                continue
            if block["id"] in self.tool_events:
                continue
            meta = _tool_meta(name, block.get("input"), self.facts.cwd)
            if agent_id:
                meta.update(sidechain=True, agent_id=agent_id)
            event = Event(
                id=f"event:{block['id']}",
                category="tool",
                label=name,
                status="no_result",
                start=ts,
                end=ts,
                prompt_id="" if agent_id else self.current_prompt,
                parent_id=parent_id,
                meta=meta,
            )
            self.tool_events[block["id"]] = event
            self.facts.events.append(event)

    def _system(self, record: dict[str, Any]) -> None:
        subtype = record.get("subtype")
        if subtype == "api_error":
            source = record.get("source")
            attempt = record.get("retryAttempt")
            self._event(
                record,
                "api_error",
                "api_error",
                "error",
                source=source if isinstance(source, str) and _NAME.match(source) else None,
                retry_attempt=attempt if isinstance(attempt, int) else None,
            )
        elif subtype == "compact_boundary":
            data = record.get("compactMetadata") or {}
            trigger = data.get("trigger")
            self._event(
                record,
                "compact",
                "compact",
                "ok",
                trigger=trigger if isinstance(trigger, str) and _NAME.match(trigger) else None,
                pre_tokens=data.get("preTokens")
                if isinstance(data.get("preTokens"), int)
                else None,
                post_tokens=data.get("postTokens")
                if isinstance(data.get("postTokens"), int)
                else None,
            )

    def _attachment(self, record: dict[str, Any]) -> None:
        data = record.get("attachment") or {}
        kind = data.get("type")
        if kind not in ("hook_cancelled", "hook_success"):
            return
        exit_code = data.get("exitCode")
        if kind == "hook_success" and (not isinstance(exit_code, int) or exit_code == 0):
            return
        names = {
            k: data[k]
            for k in ("hookName", "hookEvent")
            if isinstance(data.get(k), str) and _NAME.match(data[k])
        }
        self._event(
            record,
            "hook",
            names.get("hookName", "hook"),
            "cancelled" if kind == "hook_cancelled" else "error",
            hook_event=names.get("hookEvent"),
            timed_out=data.get("timedOut") if isinstance(data.get("timedOut"), bool) else None,
            timeout_ms=data.get("timeoutMs") if isinstance(data.get("timeoutMs"), int) else None,
            exit_code=exit_code if isinstance(exit_code, int) else None,
        )


def read_session(path: str | os.PathLike[str]) -> SessionFacts:
    """Read a session's main transcript and its subagent transcripts.

    :param path: The main transcript.
    :return: The session's facts.
    """
    from agent_kg.transcript_codex import (  # noqa: PLC0415 -- circular
        codex_meta,
        read_codex_session,
    )

    path = Path(path)
    if codex_meta(path):
        return read_codex_session(path)
    facts = SessionFacts(session_id=path.stem, path=path, size=path.stat().st_size)
    reader = _Reader(facts)
    reader.read(path)

    sub_dir = path.with_suffix("") / "subagents"
    if sub_dir.is_dir():
        for sub in sorted(sub_dir.glob("agent-*.jsonl")):
            facts.size += sub.stat().st_size
            meta = _subagent_meta(sub.with_suffix(".meta.json"))
            tool_use_id = meta.get("toolUseId")
            parent = reader.tool_events.get(tool_use_id) if isinstance(tool_use_id, str) else None
            if parent is None:
                facts.problems["subagent_without_parent"] += 1
            else:
                for key, out in (("agentType", "agent_type"), ("spawnDepth", "spawn_depth")):
                    value = meta.get(key)
                    if isinstance(value, int) or (isinstance(value, str) and _NAME.match(value)):
                        parent.meta[out] = value
            agent_id = sub.stem.removeprefix("agent-")
            reader.read(
                sub,
                agent_id=agent_id if _NAME.match(agent_id) else "unknown",
                parent_id=parent.id if parent else "",
            )

    facts.title = reader.custom_title or reader.ai_title
    if reader.versions:
        ordered = sorted(reader.versions, key=_version_key)
        facts.versions = [ordered[0], ordered[-1]]
    return facts


def _subagent_meta(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}
