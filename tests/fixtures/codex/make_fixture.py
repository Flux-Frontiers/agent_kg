# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.
# SPDX-License-Identifier: Elastic-2.0

"""Write the synthetic Codex sessions for agent_kg's importer tests.

Run from the repo root: ``python tests/fixtures/codex/make_fixture.py
tests/fixtures/codex``. The output is committed; rerun only to change it.
Record shapes follow Codex 0.180.0. Every place Codex records raw text that
the importer must drop holds the planted secret.
"""

import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1]) / "sessions"
SECRET = "sk-FAKE-SECRET-123"  # pragma: allowlist secret -- a planted fake
MAIN = "0aaaaaaa-0000-7000-8000-000000000001"
SUB = "0aaaaaaa-0000-7000-8000-000000000002"
LEGACY = "0aaaaaaa-0000-7000-8000-000000000003"
CWD = "/work/demo"


def ts(sec):
    return f"2026-11-20T10:{sec // 60:02d}:{sec % 60:02d}.000Z"


def rec(sec, kind, **payload):
    return {"timestamp": ts(sec), "type": kind, "payload": payload}


def meta(sec, sid, **kw):
    return rec(
        sec,
        "session_meta",
        id=sid,
        session_id=MAIN if sid == SUB else sid,
        creator_user_id=SECRET,
        cwd=CWD,
        originator="Codex Desktop",
        cli_version=kw.pop("version", "0.180.0"),
        base_instructions={"text": SECRET},
        git={"branch": "main", "commit_hash": "0" * 40},
        **kw,
    )


def event(sec, kind, **kw):
    return rec(sec, "event_msg", type=kind, **kw)


def item(sec, turn, kind, iid, /, **kw):
    return event(sec, "item_completed", turn_id=turn, item={"type": kind, "id": iid, **kw})


def user(sec, turn, iid, text, **kw):
    return item(sec, turn, "UserMessage", iid, content=[{"type": "text", "text": text}], **kw)


def call(sec, turn, cid, name, body, **kw):
    kind = "custom_tool_call" if name == "exec" else "function_call"
    field = "input" if name == "exec" else "arguments"
    passthrough = {"turn_id": turn}
    return rec(
        sec,
        "response_item",
        type=kind,
        call_id=cid,
        name=name,
        internal_chat_message_metadata_passthrough=passthrough,
        **{field: body},
        **kw,
    )


def output(sec, cid, *texts, kind="custom_tool_call_output"):
    blocks = [{"type": "input_text", "text": t} for t in texts]
    return rec(sec, "response_item", type=kind, call_id=cid, output=blocks)


def shell(command):
    return f'text(await tools.exec_command({{cmd:"{command}",max_output_tokens:200}}))\n'


def ran(code):
    return json.dumps(
        {"chunk_id": "ab12cd", "wall_time_seconds": 0.1, "exit_code": code, "output": SECRET},
        separators=(",", ":"),
    )


def tokens(sec, response, model, inp, cached, out):
    usage = {"input_tokens": inp, "cached_input_tokens": cached, "output_tokens": out}
    return rec(sec, "token_usage_record", response_id=response, model=model, usage=usage)


DONE = "Script completed\nWall time 0.1 seconds\nOutput:\n"

shared = [
    event(1, "task_started", turn_id="t1"),
    rec(1, "turn_context", turn_id="t1", cwd=CWD, approval_policy="never"),
    rec(
        1,
        "response_item",
        type="message",
        role="user",
        content=[{"type": "input_text", "text": f"# AGENTS.md instructions {SECRET}"}],
    ),
    user(2, "t1", "item-1", "Run the tests, please", client_id="c1"),
    call(3, "t1", "call_1", "exec", shell(f"cd /work && poetry run pytest --key {SECRET}")),
    output(5, "call_1", DONE, ran(1)),
    tokens(5, "r1", "gpt-6", 100, 40, 7),
    call(6, "t1", "call_2", "exec", f"const x = tools.mcp__dockg__query({{q:'{SECRET}'}})"),
    item(
        7,
        "t1",
        "McpToolCall",
        "exec-m1",
        server="dockg",
        tool="query",
        arguments={"q": SECRET},
        status="failed",
        result={"content": [{"type": "text", "text": SECRET}], "isError": True},
        duration={"secs": 1, "nanos": 0},
    ),
    output(8, "call_2", DONE, SECRET),
    call(
        9,
        "t1",
        "call_3",
        "spawn_agent",
        json.dumps({"task_name": "look", "message": SECRET}),
        namespace="collaboration",
    ),
    item(
        9,
        "t1",
        "SubAgentActivity",
        "call_3",
        kind="started",
        agent_thread_id=SUB,
        agent_path="/root/look",
        model="gpt-6",
    ),
]

main = [
    meta(0, MAIN, thread_source="user"),
    *shared,
    output(10, "call_3", '{"task_name":"/root/look"}', kind="function_call_output"),
    item(
        11,
        "t1",
        "FileChange",
        "exec-f1",
        status="completed",
        changes={
            f"{CWD}/src/a.py": {"type": "add", "content": SECRET},
            f"{CWD}/src/b.py": {"type": "update", "unified_diff": SECRET},
        },
    ),
    item(12, "t1", "WebSearch", "exec-w1", query=SECRET, results=[{"snippet": SECRET}]),
    call(13, "t1", "call_4", "exec", shell("ls")),
    output(14, "call_4", "Script failed\nWall time 0.0 seconds\nOutput:\n", SECRET),
    item(14, "t1", "AgentMessage", "item-2", content=[{"type": "Text", "text": SECRET}]),
    event(15, "task_complete", turn_id="t1", duration_ms=14000, last_agent_message=SECRET),
    rec(16, "compacted", message=SECRET, replacement_history=[{"text": SECRET}]),
    item(16, "t2", "ContextCompaction", "0c0c0c0c-1"),
    event(17, "task_started", turn_id="t3"),
    user(18, "t3", "0d0d0d0d-1", "No, use the other file"),
    call(19, "t3", "call_5", "list_agents", "{}", namespace="collaboration"),
    output(19, "call_5", "aborted before dispatch", kind="function_call_output"),
    event(20, "turn_aborted", turn_id="t3", reason="interrupted"),
    "not json",
]

# The boundary marker sits past the subagent's own records, as seen in real files.
sub = [
    meta(9, SUB, thread_source="subagent", subagent_history_start_ordinal=99),
    *shared,
    call(10, "t9", "call_9", "exec", shell("rg needle")),
    output(11, "call_9", DONE, ran(0)),
    tokens(11, "r9", "gpt-6", 10, 0, 3),
    event(12, "turn_aborted", turn_id="t9", reason="interrupted"),
]

# "legacy" history mode, resumed once; this version records each command itself.
legacy = [
    meta(100, LEGACY, thread_source="user", version="0.179.0"),
    event(101, "task_started", turn_id="t1"),
    event(102, "user_message", client_id="c3", message="Look around"),
    call(103, "t1", "call_1b", "exec", shell("ls missing.txt")),
    item(
        104,
        "t1",
        "CommandExecution",
        "exec-c1",
        command=["/bin/bash", "-lc", f"ls missing.txt {SECRET}"],
        aggregated_output=SECRET,
        exit_code=2,
        status="failed",
        duration={"secs": 1, "nanos": 0},
    ),
    output(104, "call_1b", DONE, ran(2)),
    event(
        105,
        "mcp_tool_call_end",
        call_id="exec-m2",
        turn_id="t1",
        invocation={"server": "swiftkg", "tool": "stats", "arguments": {"q": SECRET}},
        duration={"secs": 0, "nanos": 5},
        result={"Ok": {"content": [{"text": SECRET}], "isError": False}},
    ),
    meta(110, LEGACY, thread_source="user", version="0.180.0"),
    event(111, "task_started", turn_id="t2"),
    event(112, "user_message", client_id="c4", message="Thanks"),
]


def write(day, sid, records):
    path = OUT / "2026" / "11" / day / f"rollout-2026-11-{day}T10-00-00-{sid}.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for i, r in enumerate(records):
        if isinstance(r, dict):
            r = {**r, "ordinal": i} if sid != LEGACY else r
            r = json.dumps(r)
        lines.append(r)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


write("20", MAIN, main)
write("21", SUB, sub)
write("20", LEGACY, legacy)
