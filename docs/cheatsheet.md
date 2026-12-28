# AgentKG Cheatsheet

*Copyright © 2026 Eric G. Suchanek, PhD. All rights reserved. [Elastic License 2.0](https://www.elastic.co/licensing/elastic-license)*

---

## The `--person` Rule

`--person` identifies the **global user profile** at `~/.kgrag/profiles/<person>/`.
The default is your OS login name (`getpass.getuser()`), so it is correct automatically
on a single-user machine. Set `AGENTKG_PROFILE_ROOT` to keep profiles in another
directory; `AgentKG(..., profile_root=path)` does the same from Python.

**Only profile-scoped commands need an explicit `--person`:**
`init`, `onboard`, `profile`, `viz --profile`, `wipe --global`.

Local graph commands (`query`, `assemble`, `stats`, `sessions`, `snapshot`, `prune`,
`ingest`, `analyze`) are **repo-scoped** — `--person` has no effect on what data
they read or write.

```bash
# These two always refer to the same profile on a single-user machine:
agentkg onboard    # uses getpass.getuser() → correct
agentkg profile    # same default → correct

# Explicit only needed on shared machines or with named profiles:
agentkg onboard --person alice
agentkg profile --person alice
```

---

## Storage Layout

```
<repo-root>/
  .agentkg/
    graph.sqlite          ← conversation graph (turns, topics, entities, tasks)
    vectors.sqlite        ← vector embeddings
    snapshots/            ← point-in-time JSON snapshots

~/.kgrag/profiles/<person>/
  userprofile.sqlite      ← global user profile (never pruned)
```

---

## First-Time Setup

```bash
# 1. Pre-download the embedding model + create profile directory
agentkg init --person egs

# 2. Build your profile via the structured interview
agentkg onboard --person egs

# 3. Verify it took
agentkg profile --person egs

# 4. (Optional) Install the git pre-commit hook
agentkg install-hooks
```

---

## Core Workflow

### Ingest a turn

```bash
agentkg ingest "We decided to use OAuth2 with PKCE." --role user
agentkg ingest "Understood, I'll implement it that way." --role assistant

# Defer embedding (fast — run consolidate later)
agentkg ingest "quick note" --role user --no-embed
```

Slash commands, `"Session ended."`, and IDE-tag-only turns are silently skipped.

### Semantic search

```bash
agentkg query "authentication strategy" --k 10

# Also search profile nodes (preferences, commitments, style)
agentkg query "docstring style" --k 8 --include-profile
```

### Assemble a token-budgeted context block

```bash
# Returns Markdown ready to prepend to a prompt
agentkg assemble "what did we decide about auth?" --budget 4000
```

### Prune old turns into Summary nodes

```bash
# Keeps 20 most-recent turns verbatim; compresses the rest
agentkg prune --window 20

# Single-session graph: bypass the "cold turns" gate
agentkg prune --window 20 --force
```

---

## Summarization Backends (Pruning)

`prune` compresses cold turns into `Summary` nodes with an LLM. The backend is chosen
by the **`SYNTH_BACKEND`** environment variable (default `primary`); connection details
fall back to the fleet-wide defaults shared with the rest of KGRAG (`kg_utils.synthesis`).

| `SYNTH_BACKEND` | Default endpoint | Default model | Needs |
|---|---|---|---|
| `primary` *(default)* | Anthropic API | `claude-haiku-4-5-20251001` | `[llm]` extra + `ANTHROPIC_API_KEY` |
| `omlx` | `http://localhost:8080/v1` | `Qwen3-4B-Instruct-2507-MLX-8bit` | `[local]` extra |
| `ollama` | `http://localhost:11434/v1` | `hf.co/unsloth/Qwen3-4B-Instruct-2507-GGUF:Q8_0` | `[local]` extra |
| `openai` | `https://api.openai.com/v1` | `gpt-4o-mini` | `[local]` extra + `OPENAI_API_KEY` |

The Claude Code and Codex stop and pre-compact hooks run `prune` with `SYNTH_BACKEND=omlx`
unless the variable is already set, so the tool install they call needs the
`[local]` extra: `uv tool install "agent-kg[llm,local] @ file:///path/to/agent_kg"`.
For the omlx backend the hooks also read oMLX's API key from
`auth.api_key` in `~/.omlx/settings.json` into `VLLM_API_KEY` when that
variable is unset or empty.

Set the backend (and optional overrides) in the environment before running `prune`:

```bash
# Default — Anthropic (primary); no extra setup beyond ANTHROPIC_API_KEY
agentkg prune --window 20

# Local MLX server (fastest on Apple Silicon), fleet-default Qwen model
SYNTH_BACKEND=omlx agentkg prune --window 20 --force

# Local Ollama
SYNTH_BACKEND=ollama agentkg prune --window 20 --force

# OpenAI cloud
SYNTH_BACKEND=openai OPENAI_API_KEY=sk-... agentkg prune --window 20 --force

# Override endpoint / model explicitly (any synth backend)
SYNTH_BACKEND=omlx SYNTH_ENDPOINT=http://box:8080/v1 SYNTH_MODEL=my-model \
  agentkg prune --window 20 --force
```

| Env var | Applies to | Default | Notes |
|---|---|---|---|
| `SYNTH_BACKEND` | all | `primary` | `primary` \| `omlx` \| `ollama` \| `openai` |
| `SYNTH_ENDPOINT` | omlx/ollama/openai | per-backend | Override base URL (must end in `/v1`) |
| `SYNTH_MODEL` | omlx/ollama/openai | per-backend | Override model id |
| `SYNTH_API_KEY` | openai | — | Bearer token; falls back to `OPENAI_API_KEY` |
| `AGENTKG_SUMMARIZER_PRIMARY_MODEL` | primary | `claude-haiku-4-5-20251001` | Claude model for `primary` |

Install the local/cloud backends with the `local` extra (`pip install -e ".[local]"`,
which adds `openai`). If the chosen backend is unavailable, errors, or returns empty
output, the summarizer **degrades to a deterministic extractive summary** (first + last
sentence) rather than failing. Sampling: `max_tokens=512`, and `temperature=0.2` for
the synth backends (anthropic 2.23.0 takes no temperature).

---

## Inspection & Diagnostics

```bash
# Node/edge counts
agentkg stats

# Full Markdown analysis report
agentkg analyze

# List all sessions for this repo
agentkg sessions

# Show the UserProfile (profile-scoped — --person needed if non-default)
agentkg profile --person egs
```

### Quick health check

```bash
agentkg stats
agentkg profile --person egs
sqlite3 ~/.kgrag/profiles/egs/userprofile.sqlite \
  "SELECT kind, COUNT(*) FROM profile_nodes GROUP BY kind;"
```

---

## Claude Code and Codex Transcripts and Outcomes

```bash
# Import every transcript; each goes to the store of the repo it was recorded in,
# and only if that repo has a .agentkg/ store
agentkg import-transcripts ~/.claude/projects

# The same for Codex sessions
agentkg import-transcripts ~/.codex/sessions

# Import one project's transcripts into this repo's store
agentkg import-transcripts ~/.claude/projects/-Users-egs-repos-agent-kg --repo .

# Read every transcript again, even ones already imported
agentkg import-transcripts ~/.claude/projects --force

# Report: tool failures, permission denials, corrections, cost, friction
agentkg outcomes
agentkg outcomes --repo ~/repos/kgrag_priv --repo ~/repos/agent_kg --since 2026-11-20
agentkg outcomes --limit 30 > outcomes.md

# Add rule recurrence: corrections that resemble a rule written earlier
agentkg outcomes --rules
```

`--rules` finds the memory notes, `CLAUDE.md` and `AGENTS.md` files that a
session wrote, and compares each later correction with the file's current
text. A rule is compared only with corrections from repos whose sessions
wrote it, except `~/.claude/CLAUDE.md`, which is compared with every repo.
A match at cosine 0.75 or more is listed as a candidate to read; shared
subject matter also scores high. The date column is the first edit seen in
imported sessions, not when the rule was first written. It loads the
embedding model and writes nothing.

A transcript whose size has not changed since its import is skipped. Tool
inputs and outputs are never stored: a Bash call keeps only the names of the
programs it ran, and a Read or Edit keeps its repo-relative path.

Codex sessions are stored in the same form, so `outcomes` counts both clients
together. Their shell commands, file changes and subagents carry Claude Code's
names: `Bash`, `Edit`, `Write` and `Agent`. A subagent's events are stored under
the call that started it. Two things differ: Codex records tokens but no cost,
and no session title. Sessions that Codex has archived
(`~/.codex/archived_sessions`, compressed) are not read.

---

## Snapshots

```bash
# Capture a snapshot (stored in .agentkg/snapshots/)
agentkg snapshot
agentkg snapshot --label "before refactor"
```

---

## Wipe

```bash
# Wipe only this repo's conversation graph (repo-scoped, --person not needed)
agentkg wipe --local

# Wipe the global user profile (profile-scoped — specify --person if non-default)
agentkg wipe --global --person egs

# Wipe both without a confirmation prompt
agentkg wipe --local --global --yes
```

---

## UserProfile (onboarding & updates)

```bash
# Full structured interview (4 phases)
agentkg onboard --person egs

# Update / refine existing profile
agentkg onboard --person egs --update

# Skip the optional Personal phase
agentkg onboard --person egs --skip-optional
```

Profile picks up **implicit updates** automatically during normal ingest —
phrases like *"always do X"* or *"I prefer Y"* are extracted and stored
without needing to re-run the interview.

---

## MCP Server

```bash
agentkg mcp              # stdio transport
agentkg mcp --manifest   # the tool list as JSON, without opening the graph
```

In a repo with no store (`.agentkg/graph.sqlite`) the server creates nothing and
each tool call returns `agentkg: no graph at <path>`.
To start a store, run `agentkg stats --repo .` there once.

Claude Code plugin (it runs the global tool and replaces an `agent-kg` entry in
`.mcp.json` or `~/.claude.json`; remove that entry):

```bash
uv tool install agent-kg                         # the copy the plugin runs
/plugin marketplace add Flux-Frontiers/KGRAG     # in Claude Code
/plugin install agentkg@flux-frontiers
```

With the Claude Code plugin, each tool is named
`mcp__plugin_agentkg_agentkg__<tool>`, for example
`mcp__plugin_agentkg_agentkg__query`. Every tool and its parameters are listed
in `plugin/skills/agent-kg/references/tools.md`, which is generated from the
server.

`.mcp.json` config (Claude Code / Kilo Code):

```json
{
  "mcpServers": {
    "agent-kg": {
      "command": "agentkg",
      "args": ["mcp"],
      "env": { "AGENTKG_REPO": "/absolute/path/to/repo", "AGENTKG_PERSON": "egs" }
    }
  }
}
```

| Tool | Purpose |
|---|---|
| `stats()` | Fleet stats shape: `nodes` `{total, by_kind}`, `edges` `{total, by_rel}`, plus `session_id`, `turn_count`, `session_count`, `person_id` |
| `query(q, k=8, hop=0, max_nodes=25, rels)` | Semantic recall: ranked turns, summaries, topics, tasks (`{"query", "hits"}`); `hop=1` brings each hit's graph neighbourhood |
| `pack(q, k=6, hop=0, max_nodes=15, rels)` | Conversation snippets, summaries first, as prompt-ready text |
| `get_node(node_id)` | One node of the conversation graph |
| `neighbors(node_id, rels, direction, limit)` | A node's edges and the nodes at their other ends — a turn's topics, entities, tasks |
| `ingest(turn_text, role="user")` | Add a turn; user turns also update the profile |
| `assemble(q, budget=4000)` | Token-budgeted Markdown context block |
| `prune(window=20)` | Compress cold turns into summary nodes |
| `topics()` | Every tracked topic, with when it was last seen |
| `tasks()` | Open tasks |
| `profile(person_id=None)` | The UserProfile as Markdown |
| `analyze()` | Full Markdown analysis report |

---

## Python API

```python
from agent_kg import AgentKG
from kg_utils.embedder import get_embedder

graph = AgentKG("/path/to/repo", person_id="egs")
hits = graph.query("release checklist", k=8, min_score=0.4)   # drop scores below 0.4
snippets = graph.pack("release checklist", k=4, min_score=0.4)

# Share one loaded model between several KGs
graph = AgentKG("/path/to/repo", embedder=get_embedder())
```

Both methods return a list of dicts (`hits.nodes` is the list itself). Each
result carries `id`, `name`, `docstring`, `module_path` and `relevance`
(`semantic` is `score`; `score` is that divided by the best result's), and
each `pack()` result a `snippet` whose `start` and `end` are `None`.
`pack()` takes `context` and ignores it.

---

## Hooks (Auto-Ingest Every Prompt)

Install the shipped hook scripts for all repos:

```bash
agentkg install-hooks --global   # Claude Code: ~/.claude/settings.json
agentkg install-hooks --codex    # Codex: ~/.codex/hooks.json
```

Codex asks you to trust a new or changed hook before it runs it.

To write simpler hooks by hand instead, add to `.claude/settings.json`:

```json
{
  "hooks": {
    "UserPromptSubmit": [{
      "hooks": [{
        "type": "command",
        "command": "PROMPT=$(jq -r '.prompt'); REPO_ROOT=\"$(git rev-parse --show-toplevel)\"; agentkg-ingest \"$PROMPT\" --role user --repo \"$REPO_ROOT\" --no-embed 2>/dev/null || true",
        "async": true
      }]
    }],
    "Stop": [{
      "hooks": [{
        "type": "command",
        "command": "REPO_ROOT=\"$(git rev-parse --show-toplevel)\"; agentkg-snapshot --repo \"$REPO_ROOT\" --label \"session-end\" 2>/dev/null || true",
        "async": true
      }]
    }]
  }
}
```

- `PROMPT=$(jq -r '.prompt')` captures the **full** multiline prompt (not just the first line)
- `--no-embed` keeps hooks fast — embeddings are populated during a later consolidate pass
- The Stop hook snapshots instead of ingesting a synthetic turn
- The Stop hook script that `agentkg install-hooks` deploys also runs
  `agentkg import-transcripts` on its own session after every response, in the
  background, logging to `~/.agentkg/hook_state/hook.log`; an unchanged
  transcript is skipped

---

## All Options Reference

| Option | Commands | Default | Notes |
|---|---|---|---|
| `--person TEXT` | `init`, `onboard`, `profile`, `viz --profile`, `wipe --global` | OS username | Only needed for profile-scoped commands or non-default named profiles |
| `--repo PATH` | most | `.` | Use `$(git rev-parse --show-toplevel)` in scripts |
| `--role user\|assistant` | `ingest` | `user` | |
| `--session UUID` | `ingest`, `assemble`, `prune` | auto | Resume a specific session |
| `--no-embed` | `ingest` | off | Defer embedding; run consolidate later |
| `--include-profile` | `query` | off | Also search profile nodes (preferences, style, commitments) |
| `--k INT` | `query` | `8` | Number of results |
| `--budget INT` | `assemble` | `4000` | Token budget for context block |
| `--window INT` | `prune` | `20` | Keep N most-recent turns verbatim |
| `--force` | `prune` | off | Bypass "cold turns" readiness check |
| `--label TEXT` | `snapshot` | none | Human-readable snapshot label |
| `--update` | `onboard` | off | Re-run to refine preferences |
| `--skip-optional` | `onboard` | off | Skip Personal phase |
| `--local` | `wipe` | off | Wipe `.agentkg/` conversation graph |
| `--global` | `wipe` | off | Wipe `~/.kgrag/profiles/<person>/` |
| `--yes` / `-y` | `wipe` | off | Skip confirmation prompt |
| `--force` | `install-hooks` | off | Overwrite existing pre-commit hook |
| `--model TEXT` | `init` | `BAAI/bge-small-en-v1.5` | Embedding model to pre-download |

---

## Node Kinds

| Kind | Where stored | What it holds |
|---|---|---|
| `turn` | local graph | Raw user/assistant message |
| `topic` | local graph | N-gram topics from turns |
| `entity` | local graph | Named entities (people, tools, projects) |
| `intent` | local graph | Classified intent per turn |
| `task` | local graph | Action items extracted from conversation |
| `summary` | local graph | Compressed summaries (after prune) |
| `preference` | global profile | Coding/style preferences |
| `commitment` | global profile | Standing rules ("always do X") |
| `expertise` | global profile | Domain knowledge areas |
| `interest` | global profile | Topics the user cares about |
| `style` | global profile | Formatting/verbosity preferences |
| `context` | global profile | Role, machine, active projects |

---

## Common Issues

### Profile is empty after onboarding

```bash
# Check where data actually went
sqlite3 ~/.kgrag/profiles/egs/userprofile.sqlite \
  "SELECT kind, label FROM profile_nodes;"

# If the file is missing, re-run interactively (stdin must be a TTY)
agentkg onboard --person egs
```

### Prune says "Not enough cold turns to prune yet"

Pruning normally requires turns from completed (closed) sessions. Use `--force` to
prune the current session anyway:

```bash
agentkg prune --window 20 --force
```

### Semantic search returns `score=0.000`

Turns were ingested with `--no-embed`. Run without that flag or trigger a consolidate pass:

```bash
agentkg ingest "test" --role user   # populates the vector index
```

### Wrong repo path in hooks

Always use `$(git rev-parse --show-toplevel)` — never a hardcoded path.
A wrong path silently discards every turn (`2>/dev/null || true` swallows the error).

### Skip the pre-commit snapshot

```bash
AGENTKG_SKIP_SNAPSHOT=1 git commit ...
```
