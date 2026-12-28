#!/bin/bash
# AGENT-KG STOP HOOK
#
# Claude Code and Codex "Stop" hook. After every assistant response:
#   1. Ingests the assistant turn into the graph, embedding it inline
#   2. Every CONSOLIDATE_INTERVAL human exchanges, runs `agentkg prune`
#      asynchronously to compress old turns into summaries
#   3. Snapshots the graph asynchronously
#   4. Imports this session's transcript as session, prompt and event nodes,
#      asynchronously (`agentkg import-transcripts`)
#
# === INSTALL ===
# In ~/.claude/settings.json (or .claude/settings.local.json):
#
#   "hooks": {
#     "Stop": [{
#       "hooks": [{
#         "type": "command",
#         "command": "/absolute/path/to/hooks/agent_kg_stop_hook.sh",
#         "timeout": 30
#       }]
#     }]
#   }
#
# === INPUT (from Claude Code via stdin) ===
#   session_id              — unique session identifier
#   stop_hook_active        — true if we already blocked this cycle
#   last_assistant_message  — the assistant's response text
#   transcript_path         — path to the JSONL session transcript

CONSOLIDATE_INTERVAL=20   # Run prune every N human messages
# Summarize on the local oMLX server by default. The Anthropic "primary"
# backend needs API credit and fails silently to a stub summary without it.
# An explicit SYNTH_BACKEND in the environment still wins.
export SYNTH_BACKEND="${SYNTH_BACKEND:-omlx}"

# oMLX rejects requests without an API key, and a hook process does not
# inherit one from the login shell. Read it from oMLX's own settings at run
# time, only for the omlx backend and only when VLLM_API_KEY is not already
# set. The key is held in this process's environment and never printed or
# written anywhere. A missing settings file or key leaves it unset.
if [ "$SYNTH_BACKEND" = "omlx" ] && [ -z "${VLLM_API_KEY:-}" ]; then
    VLLM_API_KEY=$(python3 -c '
import json, os
try:
    with open(os.path.expanduser("~/.omlx/settings.json"), encoding="utf-8") as fh:
        key = json.load(fh)["auth"]["api_key"]
    if isinstance(key, str):
        print(key)
except Exception:
    pass
' 2>/dev/null)
    if [ -n "$VLLM_API_KEY" ]; then
        export VLLM_API_KEY
    else
        unset VLLM_API_KEY
    fi
fi
STATE_DIR="$HOME/.agentkg/hook_state"
mkdir -p "$STATE_DIR"

INPUT=$(cat)

SESSION_ID=$(echo "$INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('session_id','unknown'))" 2>/dev/null)
MSG=$(echo "$INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('last_assistant_message',''))" 2>/dev/null)
TRANSCRIPT_PATH=$(echo "$INPUT" | python3 -c "import sys,json; print(json.load(sys.stdin).get('transcript_path',''))" 2>/dev/null)

# Expand ~ in transcript path
TRANSCRIPT_PATH="${TRANSCRIPT_PATH/#\~/$HOME}"

# Resolve the repo this session belongs to. Never derive it from the process
# working directory alone: a hook inherits whatever directory the agent's shell
# last moved to, so a session that inspects a sibling repo would ingest into --
# and prune -- that repo instead of its own.
HOOK_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT=$(python3 "$HOOK_DIR/resolve_repo_root.py" "$TRANSCRIPT_PATH" 2>/dev/null)
[ -n "$REPO_ROOT" ] || REPO_ROOT=$(git rev-parse --show-toplevel 2>/dev/null || echo ".")
if [ ! -d "$REPO_ROOT/.agentkg" ]; then
    echo "{}"
    exit 0
fi

# Resolve the agentkg CLI. Hook processes do not reliably inherit the login
# shell's PATH, so fall back to the default uv tool install location.
AGENTKG=$(command -v agentkg 2>/dev/null)
if [ -z "$AGENTKG" ] && [ -x "$HOME/.local/bin/agentkg" ]; then
    AGENTKG="$HOME/.local/bin/agentkg"
fi
if [ -z "$AGENTKG" ]; then
    echo "[$(date '+%H:%M:%S')] agentkg not found on PATH — skipping" >> "$STATE_DIR/hook.log"
    echo "{}"
    exit 0
fi

# 1. Ingest assistant turn, embedding inline.
#    This previously passed --no-embed and deferred to the consolidation pass,
#    which left nodes unsearchable until (and unless) that pass reached them —
#    it was session-scoped and skipped some node kinds, so turns routinely
#    stayed unembedded forever. Embedding here costs ~3s against a 30s hook
#    timeout, and the UserPromptSubmit hook already pays the same cost.
if [ -n "$MSG" ]; then
    "$AGENTKG" ingest "$MSG" --role assistant --repo "$REPO_ROOT" \
        ${SESSION_ID:+--session "$SESSION_ID"} >/dev/null 2>&1 || true
fi

# 2. Count human messages in transcript to decide whether to consolidate
EXCHANGE_COUNT=0
if [ -f "$TRANSCRIPT_PATH" ]; then
    EXCHANGE_COUNT=$(python3 - "$TRANSCRIPT_PATH" <<'PYEOF'
import json, sys
count = 0
with open(sys.argv[1]) as f:
    for line in f:
        try:
            entry = json.loads(line)
            if entry.get('type') == 'event_msg':  # Codex
                payload = entry['payload']
                item = payload.get('item') or {}
                if payload.get('type') == 'user_message' or item.get('type') == 'UserMessage':
                    count += 1
                continue
            msg = entry.get('message', {})
            if isinstance(msg, dict) and msg.get('role') == 'user':
                content = msg.get('content', '')
                if isinstance(content, str) and '<command-message>' in content:
                    continue
                count += 1
        except Exception:
            pass
print(count)
PYEOF
2>/dev/null)
fi

LAST_CONSOLIDATE_FILE="$STATE_DIR/${SESSION_ID}_last_consolidate"
LAST_CONSOLIDATE=0
if [ -f "$LAST_CONSOLIDATE_FILE" ]; then
    LAST_CONSOLIDATE=$(cat "$LAST_CONSOLIDATE_FILE")
fi

SINCE_LAST=$((EXCHANGE_COUNT - LAST_CONSOLIDATE))

echo "[$(date '+%H:%M:%S')] Stop session=$SESSION_ID exchanges=$EXCHANGE_COUNT since_last_consolidate=$SINCE_LAST" >> "$STATE_DIR/hook.log"

# 3. Periodic consolidation (prune old turns → summaries, populate embeddings)
if [ "$SINCE_LAST" -ge "$CONSOLIDATE_INTERVAL" ] && [ "$EXCHANGE_COUNT" -gt 0 ]; then
    echo "$EXCHANGE_COUNT" > "$LAST_CONSOLIDATE_FILE"
    echo "[$(date '+%H:%M:%S')] Triggering consolidation at exchange $EXCHANGE_COUNT" >> "$STATE_DIR/hook.log"
    "$AGENTKG" prune --repo "$REPO_ROOT" --force \
        ${SESSION_ID:+--session "$SESSION_ID"} >> "$STATE_DIR/hook.log" 2>&1 &
fi

# 4. Async snapshot. Its summary must not reach stdout, which Claude Code
#    reads as this hook's JSON reply.
"$AGENTKG" snapshot --repo "$REPO_ROOT" --label "session-end" >/dev/null 2>&1 &

# 5. Async transcript import into the same store. Ids come from the transcript,
#    so each Stop re-reads the session and changes only what is new; a
#    transcript whose size is unchanged since the last import is skipped. Each
#    session is written in one short transaction, so the next prompt's ingest
#    is not locked out.
if [ -f "$TRANSCRIPT_PATH" ]; then
    "$AGENTKG" import-transcripts "$TRANSCRIPT_PATH" --repo "$REPO_ROOT" \
        >> "$STATE_DIR/hook.log" 2>&1 &
fi

echo "{}"
