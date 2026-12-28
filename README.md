<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/Flux-Frontiers/agent_kg/main/assets/agentkg_banner.png">
    <img src="https://raw.githubusercontent.com/Flux-Frontiers/agent_kg/main/assets/agentkg_banner_paper.png" alt="AgentKG" width="720"/>
  </picture>
</p>

[![Python](https://img.shields.io/badge/python-3.12%20%7C%203.13-blue.svg)](https://www.python.org/)
[![License: Elastic-2.0](https://img.shields.io/badge/License-Elastic%202.0-blue.svg)](https://www.elastic.co/licensing/elastic-license)
[![Version](https://img.shields.io/badge/version-0.20.0-blue.svg)](https://github.com/Flux-Frontiers/agent_kg/releases)
[![Poetry](https://img.shields.io/endpoint?url=https://python-poetry.org/badge/v0.json)](https://python-poetry.org/)
[![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.21250047-blue.svg)](https://zenodo.org/badge/latestdoi/1186774406)

**AgentKG** — Conversational Memory as a Live, Queryable Knowledge Graph

*Author: Eric G. Suchanek, PhD*

*Flux-Frontiers, Liberty TWP, OH*

---

## Overview

AgentKG stores every conversation turn, topic, entity, intent, task, and user preference as a node in a **persistent knowledge graph** (SQLite + sqlite-vec). Edges encode relationships between turns, sessions, and profile facts. The result is a queryable, prunable, semantically searchable memory that survives context resets and accumulates across projects.

The graph is split into two stores:

- **Per-repo conversation graph** (`.agentkg/`) — turns, topics, entities, intents, tasks, summaries
- **Global user profile** (`~/.kgrag/profiles/<person>/`) — preferences, expertise, style, commitments, interests; never pruned

Embeddings use `BAAI/bge-small-en-v1.5` (384-dim) via `sentence-transformers` + sqlite-vec. Structure is treated as ground truth; semantic search is strictly a retrieval accelerant.

---

## Features

- **Incremental ingest** — every turn indexed in real-time; topics, entities, and intents extracted automatically via spaCy + keyword fallback
- **Hybrid query** — semantic seeding (sqlite-vec) + structural expansion (graph traversal)
- **Global UserProfile tree** — preference, expertise, style, commitment, interest, and context nodes accumulated across all repos
- **Structured onboarding** — four-phase interview populates the profile on first use
- **Implicit profile updates** — NLP pipeline extracts standing rules from natural language ("always do X", "I prefer Y")
- **Context assembly** — token-budgeted context block built from the graph for LLM prompt injection
- **KG Context Pruning** — old turns compressed into Summary nodes when the graph grows large
- **Temporal snapshots** — point-in-time JSON snapshots for diffing session state
- **Session outcomes** -- `import-transcripts` reads Claude Code and Codex transcripts into session, prompt and event nodes (tool failures, permission denials, interrupts, cost), and `outcomes` reports on them; no tool input or output is stored
- **MCP server** — exposes the full query pipeline as structured tools for AI agent integration
- **Script-based hooks** — three hooks for Claude Code and Codex (UserPromptSubmit, Stop, PreCompact) deployed as shell scripts via `install-hooks`
- **One-line installer** -- `install-skill.sh` provisions the agent skill files, the `/agentkg` slash command, the hooks, the embedding model, and the MCP configs for Claude Code, Kilo Code, GitHub Copilot, and Cline

---

## Quick Start

```bash
# 1. Install the agentkg command, for use from any directory
uv tool install agent-kg

# 2. Download the embedding model and create your profile directory
agentkg init --person <you>

# 3. Run the onboarding interview
agentkg onboard --person <you>

# 4. Check your profile
agentkg profile --person <you>
```

Embeddings are on by default. `init` pre-warms the model cache so the first `ingest` does not pause to download.

`agentkg` is a tool, installed once and run from any repository; the Claude Code plugin runs that copy. To import AgentKG as a library instead, `pip install agent-kg`. The bootstrap script, the Poetry setup and the optional extras are in [Installation](#installation).

---

## Person ID

`--person` identifies the **global user profile** at `~/.kgrag/profiles/<person>/`.
The default is your OS login name (`getpass.getuser()`), which is correct automatically
on a single-user machine — you rarely need to set it explicitly.

To keep profiles somewhere else, set `AGENTKG_PROFILE_ROOT` to the directory that
should hold them; the CLI, the MCP server and the explorer app all follow it. From
Python, `AgentKG(..., profile_root=path)` does the same for one instance and takes
precedence over the variable. Use a separate root for agents that are not you, so
their profiles never mix with yours.

**`--person` only affects profile-scoped commands:** `init`, `onboard`, `profile`,
`viz --profile`, `wipe --global`. Local graph commands (`query`, `assemble`, `stats`,
`sessions`, `snapshot`, `prune`, `ingest`, `analyze`) are repo-scoped and ignore it.

```bash
# Single-user machine: default is correct, no flag needed
agentkg onboard    # writes to ~/.kgrag/profiles/<your-os-username>/
agentkg profile    # reads the same path ← correct

# Multi-user or named profiles: be explicit on profile commands only
agentkg onboard --person alice
agentkg profile --person alice
agentkg query "auth strategy"   # no --person needed here
```

If `agentkg profile` returns an empty `# UserProfile`, check which `--person` value
was used during `onboard`. The completion message prints the exact path.

---

## CLI Reference

All commands accept `--repo <path>` (default `.`). `--person <id>` defaults to your OS
username and is only needed for profile-scoped commands (`init`, `onboard`, `profile`,
`viz --profile`, `wipe --global`).

| Command | Description |
|---|---|
| `agentkg init` | Download embedding model and create profile directory (run first) |
| `agentkg install-hooks` | Deploy hook scripts and wire them into Claude Code (`--global`, `--claude`) or Codex (`--codex`) |
| `agentkg onboard` | Run the structured UserProfile onboarding interview |
| `agentkg profile` | Show the UserProfile as Markdown |
| `agentkg ingest` | Add a turn to the conversation graph |
| `agentkg query` | Semantic search over the graph |
| `agentkg assemble` | Assemble a token-budgeted context block |
| `agentkg prune` | Compress old turns into Summary nodes |
| `agentkg stats` | Show node/edge counts by kind and relation, turns and sessions |
| `agentkg analyze` | Print a full Markdown analysis report |
| `agentkg sessions` | List all sessions for this repo |
| `agentkg snapshot` | Capture a point-in-time snapshot |
| `agentkg import-transcripts PATH...` | Import Claude Code and Codex transcripts as session, prompt and event nodes |
| `agentkg outcomes` | Report tool failures, denials, corrections, cost and friction; `--repo` repeats, `--since YYYY-MM-DD`, `--rules` adds corrections that resemble a rule already written down |
| `agentkg mcp` | Start the MCP server (stdio or streamable-HTTP); `--manifest` prints its tools |

Each command also ships as a dedicated `agentkg-<name>` script — no `poetry run` needed:

```bash
agentkg-init     --person egs          # profile-scoped
agentkg-onboard  --person egs          # profile-scoped
agentkg-profile  --person egs          # profile-scoped
agentkg-stats    --repo .
agentkg-query    "authentication strategy" --k 8 --repo .
agentkg-assemble "what did we decide about auth?" --budget 4000 --repo .
agentkg-prune    --window 20 --repo .
agentkg-mcp
```

---

## Installation

**Requirements:** Python ≥ 3.12, < 3.14

### Bootstrap script (recommended)

To install AgentKG and wire it into your AI coding agents in one step, run
`install-skill.sh` from the repository you want to give memory to:

```bash
curl -fsSL https://raw.githubusercontent.com/Flux-Frontiers/agent_kg/main/scripts/install-skill.sh | bash
```

The script is idempotent. Re-run it to pick up a new release.

It performs ten steps:

1. Installs `SKILL.md` into the Claude Code, Kilo Code, and generic agent skill
   directories
2. Installs the `/agentkg` slash command into `~/.claude/commands/`
3. Installs the `/agentkg` slash command into the target repository for Cline
4. Installs `agent-kg` if the `agentkg` CLI is not already present
5. Runs `agentkg init` to download the embedding model, then installs the spaCy
   `en_core_web_sm` model
6. Runs `agentkg stats --repo` on the target repository, which creates its
   conversation store, `.agentkg/graph.sqlite`
7. Runs `agentkg install-hooks` to deploy the three auto-ingest hooks
8. Writes `.mcp.json` for Claude Code and Kilo Code, and optionally registers a
   user-scope MCP server in `~/.claude.json`
9. Writes `.vscode/mcp.json` for GitHub Copilot
10. Writes `cline_mcp_settings.json` for Cline

Unlike the other KGRAG tools, there is no graph build step. The conversation graph
fills in as you converse.

To preview the changes without writing anything, use `--dry-run`:

```bash
bash scripts/install-skill.sh --dry-run
```

#### Options

| Flag | Description |
|---|---|
| `--providers <list>` | Comma-separated provider names, or `all` (default: `all`). Valid names: `claude`, `kilo`, `copilot`, `cline` |
| `--person <id>` | Profile ID under `~/.kgrag/profiles/` (default: your OS username) |
| `--hooks <mode>` | Where to wire the auto-ingest hooks: `global` (default), `claude`, or `none` |
| `--global-mcp` | Also register `agent-kg` as a user-scope MCP server in `~/.claude.json` |
| `--force` | Overwrite existing hook scripts and `settings.json` entries |
| `--skip-init` | Skip the embedding-model download |
| `--dry-run` | Print what would be done without making any changes |

Examples:

```bash
# Claude Code only, hooks scoped to this repo
bash scripts/install-skill.sh --providers claude --hooks claude

# Every provider, plus a user-scope MCP server for all repos
bash scripts/install-skill.sh --providers all --global-mcp --person egs
```

### Poetry

```bash
git clone https://github.com/Flux-Frontiers/agent_kg.git
cd agent_kg
poetry install
```

To install the `dockg` and `pycodekg` CLIs that this repository's pre-commit hook
and release workflow call, add the `kg` group:

```bash
poetry install --with dev,kg
```

### As a dependency

```toml
[tool.poetry.dependencies]
agent-kg = {git = "https://github.com/Flux-Frontiers/agent_kg.git"}
```

### Optional extras

```bash
poetry install -E llm    # Anthropic summarizer backend
poetry install -E viz    # Streamlit explorer UI + pyvis graph visualization
poetry install -E local  # httpx for local LLM backends
poetry install -E all    # everything above
```

spaCy is a **required** dependency (not an extra) — it is always installed and drives topic and entity extraction. The `en_core_web_sm` model must be downloaded separately:

```bash
python -m spacy download en_core_web_sm
```

Without the model, extraction falls back to keyword/regex heuristics automatically.
The fallback never raises, so a missing model degrades extraction quality silently.
Verify the model is loadable in the same environment that owns the `agentkg` CLI:

```bash
python -c "import spacy; spacy.load('en_core_web_sm')" && echo OK
```

In a `uv`-managed environment, `spacy download` shells out to `uv pip`, which resolves
against the active environment rather than the target interpreter. It can report success
having installed the model elsewhere. If the check above fails after a download, install
the wheel directly into the interpreter that owns `agentkg`:

```bash
uv pip install --python "$(dirname "$(command -v agentkg)")/python" \
  "en_core_web_sm @ https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl"
```

`install-skill.sh` performs this check and falls back to the pinned wheel automatically.

---

## Data Layout

```
<repo-root>/.agentkg/
  graph.sqlite          # nodes + edges (conversation graph)
  vectors.sqlite        # vector embeddings
  snapshots/            # point-in-time JSON snapshots

~/.kgrag/profiles/<person>/
  userprofile.sqlite    # global UserProfile tree (never pruned)
```

---

## Node Kinds

| Kind | What it stores |
|---|---|
| `turn` | Raw user/assistant message text |
| `topic` | N-gram topics extracted from turns |
| `entity` | Named entities (people, tools, projects) |
| `intent` | Classified intent category per turn |
| `task` | Action items extracted from conversation |
| `summary` | Pruned turn summaries (after prune pass) |
| `preference` | User coding/style preferences (profile) |
| `commitment` | Standing rules — "always do X" (profile) |
| `expertise` | Domain knowledge areas (profile) |
| `interest` | Topics the user cares about (profile) |
| `style` | Formatting/docstring/verbosity preferences (profile) |
| `context` | Role, machine, projects context (profile) |
| `education` | Educational background entries (profile) |
| `session` | One imported Claude Code or Codex session: client, title, branch, cost, lines changed, models, linked PRs |
| `prompt` | One human prompt from a transcript, tags stripped, with its intent |
| `event` | A tool call (status, error kind, exit code, denial) or an interrupt, compaction, API error or hook timeout |

`session`, `prompt` and `event` come only from `agentkg import-transcripts`.
They are joined by `PART_OF` edges, never embedded, and never pruned.

---

## MCP Server

AgentKG ships a **Model Context Protocol (MCP) server**, built on the fleet's shared
base `kg_utils.mcp`. It serves the fleet's five canonical tools, under the same names as
every other KG server, and AgentKG's own seven:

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

`stats`, `get_node` and `neighbors` read the graph only and never load the embedding
model. `agentkg mcp --manifest` prints the live tool list as JSON without opening the
graph. `agentkg-mcp` is the same command under its older name.

```bash
agentkg mcp   # stdio transport
```

The server starts only for a repository that has a conversation store,
`.agentkg/graph.sqlite` (or the file `--db` names). In any other repository it exits
with `agentkg: no graph at <path>` and creates nothing. To start a store in a
repository, run a repo-scoped command there once:

```bash
agentkg stats --repo .
```

`install-skill.sh` does this for the repository it runs in.

Configure in `.mcp.json` (Claude Code / Kilo Code):

```json
{
  "mcpServers": {
    "agent-kg": {
      "command": "agentkg",
      "args": ["mcp"],
      "env": {
        "AGENTKG_REPO": "/absolute/path/to/repo",
        "AGENTKG_PERSON": "egs"
      }
    }
  }
}
```

### Claude Code plugin

In Claude Code, the `agentkg` plugin replaces the `.mcp.json` entry above. It starts
the server for the open project and adds the `agent-kg` skill.

1. Install the tool globally. The plugin runs it and never installs Python:

   ```bash
   uv tool install agent-kg
   ```

2. Add the fleet marketplace and install the plugin:

   ```
   /plugin marketplace add Flux-Frontiers/KGRAG
   /plugin install agentkg@flux-frontiers
   ```

3. In `/plugin`, turn on auto-update for the `flux-frontiers` marketplace to get each
   release.

Under the plugin, tools are named `mcp__plugin_agentkg_agentkg__<tool>` and the skill
`agentkg:agent-kg`. Remove any `agent-kg` entry from the project's `.mcp.json` and from
`~/.claude.json`, or Claude Code starts a second server for the same graph.

The plugin passes the project directory as `--repo` and sets no environment variables.
The server serves the `default` profile unless `AGENTKG_PERSON` is set in its
environment. In a project with no conversation store, the server creates nothing and
each tool call returns an error, unless `AGENTKG_REPO` names a store to use instead. To
start a store, run `agentkg stats --repo .` in the project.

The same plugin installs in Codex, where it forwards `AGENTKG_REPO`, `AGENTKG_PERSON`,
`AGENTKG_SESSION` and `AGENTKG_PROFILE_ROOT` from your environment:

```bash
codex plugin marketplace add Flux-Frontiers/KGRAG
codex plugin add agentkg@flux-frontiers
```

The plugin does not install the auto-ingest hooks, in either client. To install them, see
[Hooks (Auto-Ingest)](#hooks-auto-ingest).

To regenerate the plugin's files after changing a tool, run
`agentkg mcp --write-plugin plugin` from the repo root; `tests/test_plugin.py` fails
until you do.

### Environment variables

The server takes the fleet's standard flags (`--repo`, `--db`, `--vectors`, `--model`,
`--transport stdio|streamable-http`, `--host`, `--port`, `--manifest`). A `--repo`
given on the command line wins over `AGENTKG_REPO`; the person and session come only
from the environment:

| Variable | Default | Purpose |
|---|---|---|
| `AGENTKG_REPO` | `.` (the server's working directory) | Repository whose conversation graph the tools read, when `--repo` is not given or its project has no store |
| `AGENTKG_PERSON` | `default` | Profile ID under the profile root |
| `AGENTKG_PROFILE_ROOT` | `~/.kgrag/profiles` | Directory that holds every person's profile |
| `AGENTKG_SESSION` | unset | Session UUID to resume |

Set `AGENTKG_PERSON` explicitly. It defaults to the literal string `default`, not to
your OS username, so leaving it unset reads an empty profile even when your real
profile is populated.

### Register once for every repository

To expose the memory tools in every repository without adding a per-repo `.mcp.json`,
register the server at user scope in `~/.claude.json`:

```bash
bash scripts/install-skill.sh --global-mcp --person egs
```

Leave `AGENTKG_REPO` unset in a user-scope entry. The server then resolves `.` against
each project's working directory, so one entry serves every repository that has a
conversation store. Point `command`
at an absolute path rather than a single repository's `.venv`, because MCP servers do
not reliably inherit the login shell `PATH`.

---

## Python API

From Python, open the graph with `AgentKG`:

```python
from agent_kg import AgentKG

graph = AgentKG("/path/to/repo", person_id="egs")

hits = graph.query("release checklist", k=8, min_score=0.4)
for hit in hits:
    print(f"{hit['relevance']['semantic']:.3f}  {hit['name']}")

snippets = graph.pack("release checklist", k=4)
for snippet in snippets:
    print(snippet["content"])
```

`query()` and `pack()` return a list of dicts. The list is a
`kg_utils.contract.NodeList`, so `hits.nodes` is the list itself. Beside
`node_id`, `kind`, `score` and `text` (`content` in a pack), each result
carries the keys the kg_utils contract names:

| Key | Value |
|---|---|
| `id` | The node id |
| `name` | The first 80 characters of the text |
| `docstring` | The first 200 characters |
| `module_path` | The path of the store |
| `relevance` | `semantic` is `score`; `score` is that divided by the best result's |
| `snippet` | `path`, `text`, `start` and `end` (`pack()` only) |

Both methods take `min_score`, which drops results scoring below it.
`pack()` also takes `context` and ignores it: a turn lives only in the
store and has no lines to widen, so `start` and `end` are `None`.

To share one loaded model between several KGs, pass `embedder=`. The store
then embeds with it and loads no model of its own:

```python
from kg_utils.embedder import get_embedder

embedder = get_embedder()               # BAAI/bge-small-en-v1.5
graph = AgentKG("/path/to/repo", embedder=embedder)
```

Without `embedder=`, `AgentKG` loads its model on first use.

---

## Hooks (Auto-Ingest)

AgentKG ships three hook scripts, used by both Claude Code and Codex, that are deployed by
the installer:

| Hook | Script | What it does |
|---|---|---|
| `UserPromptSubmit` | `agent_kg_user_prompt_hook.sh` | Ingests each user turn with embeddings |
| `Stop` | `agent_kg_stop_hook.sh` | Ingests assistant turn; runs `prune` async every 20 exchanges; snapshots; imports the session's transcript async (`import-transcripts`) |
| `PreCompact` | `agent_kg_precompact_hook.sh` | Runs `prune` + snapshot **synchronously** before context compaction — ensures no turns are lost |

### Install

```bash
# Deploy scripts to ~/.agentkg/hooks/ and wire into ~/.claude/settings.json (all repos)
agentkg install-hooks --global

# Or wire into .claude/settings.json for this repo only
agentkg install-hooks --claude

# Wire the same scripts into ~/.codex/hooks.json (all repos)
agentkg install-hooks --codex

# Replace agentkg's own scripts and hook entries (other tools' hooks are kept)
agentkg install-hooks --global --force
```

Codex asks you to trust a new or changed hook before it runs it.

`install-skill.sh` runs this step for Claude Code. Use `agentkg install-hooks` directly to
change the hook wiring without re-running the full installer.

The installer:
1. Copies the three `.sh` scripts and the `resolve_repo_root.py` helper from the
   package into `~/.agentkg/hooks/` (executable)
2. Merges `UserPromptSubmit`, `Stop`, and `PreCompact` entries into the target `settings.json` or `hooks.json`

The scripts are portable. Each resolves the repository from the session transcript
using `resolve_repo_root.py`, falls back to `git rev-parse --show-toplevel`, and only
fires when a `.agentkg/` directory is present.

### Hook state and logs

```
~/.agentkg/hook_state/
  hook.log                          # timestamped log of all hook activity, including each transcript import
  <session_id>_last_consolidate     # exchange counter for periodic prune
```

---

## Project Structure

```
agent_kg/
├── README.md
├── pyproject.toml
├── hooks/                            # reference copies of hook scripts
│   ├── agent_kg_user_prompt_hook.sh
│   ├── agent_kg_stop_hook.sh
│   └── agent_kg_precompact_hook.sh
├── scripts/
│   ├── install-skill.sh              # one-line installer (skill, hooks, MCP configs)
│   └── generate_wiki.py              # GitHub wiki generator
├── .claude/
│   ├── commands/
│   │   └── agentkg.md                # /agentkg slash command
│   └── skills/
│       └── agent-kg/
│           └── SKILL.md              # agent skill reference
├── src/
│   └── agent_kg/
│       ├── __init__.py
│       ├── graph.py                  # AgentKG orchestrator
│       ├── store.py                  # SQLite + sqlite-vec storage
│       ├── index.py                  # sqlite-vec semantic indexing
│       ├── ingest.py                 # Phase 1 incremental turn ingest
│       ├── user_profile.py           # Global UserProfile tree
│       ├── onboard.py                # Structured onboarding interview
│       ├── session.py                # Session lifecycle
│       ├── query.py                  # Hybrid semantic + graph query
│       ├── assemble.py               # Token-budgeted context assembly
│       ├── prune.py                  # KG Context Pruning
│       ├── consolidate.py            # Deferred embedding consolidation
│       ├── summarize.py              # LLM-backed summarization
│       ├── snapshots.py              # Point-in-time snapshot capture
│       ├── schema.py                 # Node/Edge dataclasses
│       ├── kg.py                     # High-level KG facade
│       ├── app.py                    # Streamlit explorer UI
│       ├── viz.py                    # Visualization helpers (Rich + pyvis)
│       ├── hooks/                    # bundled hook scripts (deployed by install-hooks)
│       │   ├── agent_kg_user_prompt_hook.sh
│       │   ├── agent_kg_stop_hook.sh
│       │   ├── agent_kg_precompact_hook.sh
│       │   └── resolve_repo_root.py  # repo resolution helper used by all three
│       ├── cli/
│       │   ├── main.py               # Click CLI entry points
│       │   └── __init__.py
│       ├── mcp/
│       │   └── server.py             # MCP server
│       └── nlp/                      # NLP pipeline (spaCy + regex fallback)
│           ├── entities.py
│           ├── intent.py
│           ├── preferences.py
│           └── topics.py
└── tests/
```

---

## Citation

Cite AgentKG as:

[![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.21250047-blue.svg)](https://doi.org/10.5281/zenodo.21250047)

**APA**

> Suchanek, E. G. (2026). *AgentKG: Conversational Memory as a Knowledge Graph* (Version 0.20.0) [Software]. Flux-Frontiers. https://doi.org/10.5281/zenodo.21250047

**BibTeX**

```bibtex
@software{suchanek_agent_kg,
  author    = {Suchanek, Eric G.},
  title     = {{AgentKG}: Conversational Memory as a Knowledge Graph},
  version   = {0.20.0},
  year      = {2026},
  publisher = {Flux-Frontiers},
  url       = {https://github.com/Flux-Frontiers/agent_kg},
  doi       = {10.5281/zenodo.21250047},
}
```

Citation metadata is also available in [CITATION.cff](CITATION.cff).

---

## License

[Elastic License 2.0](https://www.elastic.co/licensing/elastic-license) — see [LICENSE](LICENSE).

Free to use, modify, and distribute. You may not offer the software as a hosted or managed service to third parties. Commercial use internally is permitted.
