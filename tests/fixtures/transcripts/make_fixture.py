# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.
# SPDX-License-Identifier: Elastic-2.0

"""Write the synthetic transcript fixture for agent_kg's importer tests.

Run from the repo root: ``python tests/fixtures/transcripts/make_fixture.py
tests/fixtures/transcripts``. The output is committed; rerun only to change it.
"""

import json
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
SECRET = "sk-FAKE-SECRET-123"  # pragma: allowlist secret -- a planted fake
S1 = "11111111-1111-4111-8111-111111111111"
S2 = "22222222-2222-4222-8222-222222222222"
CWD = "/work/demo"
n = 0


def ts(sec):
    return f"2026-11-20T10:{sec // 60:02d}:{sec % 60:02d}.000Z"


def base(sid, sec, **kw):
    global n
    n += 1
    rec = {
        "uuid": f"{sid[:8]}-rec-{n:03d}",
        "timestamp": ts(sec),
        "sessionId": sid,
        "cwd": CWD,
        "gitBranch": "main",
        "entrypoint": "claude-vscode",
        "version": kw.pop("version", "2.1.230"),
        "isSidechain": kw.pop("isSidechain", False),
        "userType": "external",
    }
    rec.update(kw)
    return rec


def prompt(sid, sec, pid, text, ide=False):
    content = [{"type": "text", "text": text}]
    if ide:
        content.insert(
            0, {"type": "text", "text": "<ide_opened_file>/work/demo/Makefile</ide_opened_file>"}
        )
    return base(
        sid,
        sec,
        type="user",
        promptId=pid,
        permissionMode="auto",
        origin={"kind": "human"},
        message={"role": "user", "content": content},
    )


def call(sid, sec, tid, name, inp, sidechain=False):
    return base(
        sid,
        sec,
        type="assistant",
        isSidechain=sidechain,
        message={
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": f"I could use {SECRET} here"},
                {
                    "type": "tool_use",
                    "id": tid,
                    "name": name,
                    "input": inp,
                    "caller": {"type": "direct"},
                },
            ],
        },
    )


def result(sid, sec, tid, pid, content, is_error=None, sidechain=False, **kw):
    block = {"type": "tool_result", "tool_use_id": tid, "content": content}
    if is_error is not None:
        block["is_error"] = is_error
    rec = base(
        sid,
        sec,
        type="user",
        isSidechain=sidechain,
        message={"role": "user", "content": [block]},
        toolUseResult=f"raw output {SECRET}",
        **kw,
    )
    if pid:
        rec["promptId"] = pid
    return rec


main = [
    base(
        S1,
        0,
        type="attachment",
        attachment={
            "type": "hook_success",
            "hookName": "SessionStart",
            "hookEvent": "SessionStart",
            "exitCode": 0,
            "stdout": SECRET,
            "command": "x",
            "durationMs": 5,
        },
    ),
    prompt(S1, 1, "p1", "please run the tests", ide=True),
    call(
        S1,
        2,
        "tu1",
        "Bash",
        {
            "command": f"cd /work/demo && env -u VIRTUAL_ENV poetry run pytest -q && "
            f"curl -H 'Authorization: Bearer {SECRET}' https://x.example | jq .",
            "description": f"run tests {SECRET}",
        },
    ),
    result(S1, 5, "tu1", "p1", f"12 passed {SECRET}", is_error=False),
    call(
        S1,
        6,
        "tu2",
        "Bash",
        {
            "command": f"make build \\\n  {SECRET} && TOKEN=$(printf {SECRET}) && "
            f"arr=({SECRET} x) && {SECRET}=1 ls && `{SECRET}`"
        },
    ),
    result(S1, 7, "tu2", "p1", f"Exit code 2\nmake: *** {SECRET}", is_error=True),
    call(S1, 8, "tu3", "Read", {"file_path": "/work/demo/src/app.py"}),
    result(S1, 9, "tu3", "p1", f"1\tprint('{SECRET}')"),
    call(S1, 10, "tu4", "Bash", {"command": f"rm -rf build {SECRET}"}),
    result(
        S1,
        11,
        "tu4",
        "p1",
        "Permission denied by auto mode",
        is_error=True,
        toolDenialKind="automode-blocked",
        permissionDecision={
            "decision": "reject",
            "source": "classifier",
            "reasonType": "x",
            "reasonCode": SECRET,
        },
    ),
    call(S1, 12, "tu5", "Write", {"file_path": "/work/demo/notes.md", "content": SECRET}),
    result(
        S1,
        13,
        "tu5",
        "p1",
        "The user doesn't want to proceed",
        is_error=True,
        toolDenialKind="user-rejected",
    ),
    base(
        S1,
        14,
        type="user",
        promptId="p1",
        message={
            "role": "user",
            "content": [{"type": "text", "text": "[Request interrupted by user]"}],
        },
    ),
    base(
        S1,
        15,
        type="user",
        origin={"kind": "task-notification"},
        message={
            "role": "user",
            "content": f"<task-notification>done {SECRET}</task-notification>",
        },
    ),
    base(
        S1,
        16,
        type="system",
        subtype="compact_boundary",
        content=SECRET,
        compactMetadata={"trigger": "auto", "preTokens": 1000, "postTokens": 100},
    ),
    base(
        S1,
        17,
        type="user",
        isCompactSummary=True,
        origin={"kind": "human"},
        message={"role": "user", "content": f"Summary of earlier work {SECRET}"},
    ),
    prompt(S1, 20, "p2", "no, that's wrong, use the other config file instead"),
    base(
        S1,
        21,
        type="system",
        subtype="api_error",
        level="error",
        error={"message": SECRET, "formatted": SECRET},
        source="connection_retry",
        retryAttempt=1,
        maxRetries=10,
        retryInMs=500,
    ),
    base(
        S1,
        22,
        type="assistant",
        error="server_error",
        isApiErrorMessage=True,
        message={"role": "assistant", "content": [{"type": "text", "text": SECRET}]},
    ),
    base(
        S1,
        23,
        type="attachment",
        attachment={
            "type": "hook_cancelled",
            "hookName": "Stop",
            "hookEvent": "Stop",
            "command": f"hook.sh {SECRET}",
            "durationMs": 30000,
            "timedOut": True,
            "timeoutMs": 30000,
        },
    ),
    base(
        S1,
        24,
        type="attachment",
        attachment={
            "type": "hook_success",
            "hookName": "PostToolUse",
            "hookEvent": "PostToolUse",
            "exitCode": 1,
            "stdout": SECRET,
            "stderr": SECRET,
            "content": SECRET,
            "command": f"lint {SECRET}",
            "durationMs": 9,
        },
    ),
    call(
        S1,
        25,
        "tu6",
        "Agent",
        {
            "subagent_type": "Explore",
            "model": "sonnet",
            "description": "look",
            "prompt": f"find {SECRET}",
        },
    ),
    result(S1, 40, "tu6", "p2", f"found it {SECRET}", is_error=False),
    {
        "type": "cost-state",
        "sessionId": S1,
        "totalCostUSD": 0.5,
        "totalDuration": 1000,
        "totalAPIDuration": 800,
        "totalToolDuration": 100,
        "totalLinesAdded": 1,
        "totalLinesRemoved": 0,
        "startTime": 1,
        "modelUsage": {},
    },
    {"type": "ai-title", "sessionId": S1, "aiTitle": "Run the tests"},
    {
        "type": "pr-link",
        "sessionId": S1,
        "prNumber": 7,
        "prRepository": "acme/demo",
        "prUrl": "https://github.com/acme/demo/pull/7",
        "timestamp": ts(41),
    },
    {
        "type": "cost-state",
        "sessionId": S1,
        "totalCostUSD": 1.25,
        "totalDuration": 40000,
        "totalAPIDuration": 30000,
        "totalToolDuration": 5000,
        "totalLinesAdded": 10,
        "totalLinesRemoved": 2,
        "startTime": 1,
        "modelUsage": {
            "claude-opus-5-5": {
                "inputTokens": 100,
                "outputTokens": 50,
                "cacheReadInputTokens": 1000,
                "costUSD": 1.25,
            }
        },
    },
    base(
        S1,
        42,
        type="user",
        version="2.1.231",
        message={"role": "user", "content": "<command-name>/model</command-name>"},
    ),
]
main[-1]["isMeta"] = False

sub = [
    base(
        S1, 26, type="user", isSidechain=True, message={"role": "user", "content": f"find {SECRET}"}
    ),
    call(S1, 27, "stu1", "Grep", {"pattern": SECRET, "path": "/work/demo"}, sidechain=True),
    result(S1, 28, "stu1", "", f"src/app.py: {SECRET}", sidechain=True),
]
meta = {
    "agentType": "Explore",
    "description": f"look {SECRET}",
    "model": "sonnet",
    "spawnDepth": 1,
    "toolUseId": "tu6",
    "isBuiltIn": True,
    "finished": True,
}

# A fork: copies the first prompt and first tool call, then adds its own prompt.
fork = [json.loads(json.dumps(r)) for r in main[1:4]]
for r in fork:
    r["sessionId"] = S2
fork.append(prompt(S2, 100, "p3", "what does the build target do?"))
fork.append(call(S2, 101, "tu7", "Bash", {"command": "make -n build"}))
fork.append(result(S2, 102, "tu7", "p3", "gcc ...", is_error=False))
fork.append({"type": "custom-title", "sessionId": S2, "customTitle": "Fork of tests"})


def write(path, records):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r) + "\n" for r in records) + "not json\n")


proj = OUT / "-work-demo"
write(proj / f"{S1}.jsonl", main)
write(proj / S1 / "subagents" / "agent-abc123.jsonl", sub)
(proj / S1 / "subagents" / "agent-abc123.meta.json").write_text(json.dumps(meta) + "\n")
write(proj / f"{S2}.jsonl", fork)
print("written", OUT)
