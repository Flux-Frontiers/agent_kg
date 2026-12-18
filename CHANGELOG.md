# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Changed

- The `agent-kg` Claude Code skill moved to `plugin/skills/agent-kg/`.
  `.claude/skills/agent-kg` is now a symlink to it; `scripts/install-skill.sh`,
  `/agentkg` and `/sync-mcp-docs` use the new path.

### Removed

- The `skill-creator` and `documentation-lookup` skills in
  `.claude/skills`. They are general-purpose skills, not part of agent-kg.
- The copies of the `pycodekg` and `pycodekg-thorough-analysis` Claude Code
  skills in `.claude/skills`. The skills now live in pycode_kg at
  `plugin/skills/`.
- The copy of the `dockg` Claude Code skill in `.claude/skills/dockg`. The
  skill now lives in doc_kg at `plugin/skills/dockg/SKILL.md`.

## [0.17.0] - 2026-12-10

### Added

- **`query()` and `pack()` keep the kg_utils contract** (kgmodule-utils
  0.35.0, fleet item 82 step 5), so kg-rag can serve AgentKG through its
  generic adapter. Both still return a list; it is now a
  `kg_utils.contract.NodeList`, whose `.nodes` is the list itself. Each
  result gains `id`, `name` (the first 80 characters of its text),
  `docstring` (the first 200), `module_path` (the store) and `relevance`,
  beside the old keys; `pack()` results also gain `snippet`, with no line
  span, since a turn lives only in the store. Both methods take
  `min_score`, which drops results scoring below it. `pack()` takes
  `context` and has no lines to widen.
- **`AgentKG` takes `embedder=`.** Given a `kg_utils.embedder.Embedder`,
  the store embeds with it and loads no model of its own, so kg-rag serves
  a conversation graph from the model it already holds. The vectors are
  the same normalized ones. With none, nothing changes.

### Changed

- **Requires kgmodule-utils 0.35.0**, the release with the contract checks
  and `embedder=` on `KGModule`. `sentence-transformers` is capped below 6,
  as kgmodule-utils caps it. The lock moves filelock from 4.2.7 to 4.4.2,
  which closes 30 security alerts.

## [0.16.0] - 2026-12-02

### Added

- **`agentkg outcomes --rules`: corrections that repeat a written rule.**
  It finds the memory notes, `CLAUDE.md` and `AGENTS.md` files that a
  session wrote or edited, splits each into rules (a memory note is one
  rule; `CLAUDE.md` and `AGENTS.md` split by paragraph, bullet and
  numbered item), and lists later corrections, from repos whose sessions
  wrote the rule (every repo for `~/.claude/CLAUDE.md`), whose embedding
  is within cosine 0.75 of a rule's current text. Embeddings are computed
  in memory when the report runs: prompts stay unembedded, searches are
  unchanged and stores are still opened read-only. Rule files that no
  longer exist are listed. The cut was set by reading every pair from
  three real stores; the matches are candidates to read, because a shared
  subject also scores high.

### Changed

- **Ingest classifies intent on user turns only, and stores tag-stripped
  text.** Assistant turns no longer get an `intent` node: assistant prose
  was being filed as corrections (197 of the correction intents in one
  store). Turn text is now stored without the harness's own blocks:
  `system-reminder`, `ide_opened_file`, `ide_selection`, `ide_diagnostics`,
  the `command-*` and `local-command-*` tags and `user-prompt-submit-hook`,
  each with its contents. Anything else in angle brackets, including pasted
  content, is kept, and so are line breaks. Existing nodes are not changed.

## [0.15.1] - 2026-12-01

### Fixed

- **`install-hooks --claude/--global` keeps other tools' hooks.** It used
  to replace every hook on `UserPromptSubmit`, `Stop` and `PreCompact` with
  its own under `--force`, and to skip an event entirely without `--force`
  when another tool already had a hook there. It now replaces only its own
  entries and leaves the rest in place.
- **Corrections phrased as commands are classified as corrections.** With
  the spaCy model installed, a turn such as "no, that's wrong, use the
  other config file" was read as an imperative and filed as a `request`,
  so `agentkg outcomes` undercounted corrections. The correction patterns
  now run before spaCy, as they already did without the model. Stores
  imported earlier keep the old label until re-imported with
  `agentkg import-transcripts --force`.

## [0.15.0] - 2026-12-01

### Added

- **The Stop hook imports its own session's transcript.** After the
  ingest, prune and snapshot steps it runs `agentkg import-transcripts` on
  the session's transcript in the background, into the same store, and logs
  the result to `~/.agentkg/hook_state/hook.log`. An unchanged transcript is
  skipped, so a session's event layer stays current without a separate
  backfill. Takes effect after `agentkg install-hooks --force`.
- **`agentkg outcomes`: a report on the imported sessions.** It prints
  Markdown with six sections: sessions per repo; tool failures by tool,
  repo, error kind and Bash program; permission denials by kind, tool and
  program; prompts that look like corrections (classified as one, or sent
  right after an interrupt or a rejected tool call) with what failed in
  the exchange before; cost per repo, per 100 changed lines, per prompt
  and per model; and friction (interrupts, compactions, API errors, hook
  failures, calls with no result). `--repo` repeats to combine stores,
  `--since YYYY-MM-DD` limits the range, and stores are opened read-only.
  The README, cheatsheet and design doc now cover both commands and the
  three new node kinds.
- **`agentkg import-transcripts`: an event layer from Claude Code
  transcripts.** It reads `~/.claude/projects/<project>/<session>.jsonl`
  and its subagent files into three new node kinds -- `session` (title,
  branch, cost, lines changed, models, linked PRs), `prompt` (each human
  prompt with its intent) and `event` (tool calls with status, error kind,
  exit code and permission denial; interrupts; compactions; API errors;
  hook timeouts) -- joined by `PART_OF` edges. Tool inputs and outputs are
  never stored: a call keeps only allowlisted fields, such as the program
  names a Bash command runs or a Read's repo-relative path. Ids come from
  the transcript, so a repeat import changes nothing, and a file whose
  size has not changed is skipped. Each transcript goes to the store of
  the repository it was recorded in, and only if that store exists. Prune
  never touches the new kinds, nothing embeds them, and the HTML and
  Streamlit graph views leave them out.

- **An Art Techno logo.** The dialogue: turns by the user (copper) and the
  agent (gold) hang off one bus into a memory die, with topic, entity and task
  nodes below it, and the tagline CONVERSATION AS MEMORY.
  `scripts/build_logo.py` draws the mark, a 64 px icon and a banner as SVG
  under `assets/` and writes the PNGs. The README header shows the banner, and
  `docs/logo.png`, which the Streamlit app shows, replaces the old CodeKG
  brain. It also writes `src/logo.png` for the pdoc task and
  `assets/logo-md-256x256.png` for `scripts/generate_wiki.py`, which both
  expected and neither found.

### Changed

- **The lock moves to kgmodule-utils 0.33.0.** The floor stays at 0.30.2;
  nothing here needs the newer API.

### Fixed

- **The Stop and PreCompact hooks reply with JSON only.** `agentkg
  snapshot` printed its summary to the hooks' stdout, which Claude Code reads
  as the hook's JSON reply; the PreCompact hook printed it before its `{}`.
  The snapshot's output now goes to `/dev/null`.

- **CI installs one cuBLAS again.** The 0.14.1 lock was written by Poetry
  2.5.1, which marked the second `nvidia-cublas` and `nvidia-cuda-nvrtc`
  entries `platform_system == "Linux"` instead of "Linux, but not x86_64 or
  aarch64". On a Linux x86_64 runner both versions installed over each other
  and importing torch crashed. The lock is regenerated with Poetry 2.4.3 from
  the last good lock; only kgmodule-utils moves (0.29.0 to 0.30.2).
  `tests/test_lock_markers.py` now fails when the lock would install two
  versions of a package on Linux x86_64, macOS arm64 or Windows. The
  published 0.14.1 package is unaffected; the lock does not ship in it.
- **README images show on PyPI.** The README's images used repository-relative
  paths, which PyPI cannot resolve, so its project page showed broken images.
  They now use absolute `raw.githubusercontent.com` URLs pinned to `main`.

## [0.14.1] - 2026-11-17

### Changed

- **kgmodule-utils floor raised to 0.30.2.** That release stops the `omlx`
  synthesis backend from falling back to `OPENAI_API_KEY`, which sent the
  OpenAI key to oMLX whenever `VLLM_API_KEY` was unset. Together with the hook
  fix below, `agentkg prune` summarizes again on oMLX.

### Fixed

- **The Stop and PreCompact hooks give oMLX its API key.** They run
  `agentkg prune` with `SYNTH_BACKEND=omlx` by default, but a hook process
  has no `VLLM_API_KEY`, so oMLX rejected the summarization requests with
  401. When the backend is omlx and `VLLM_API_KEY` is unset or empty, the
  hooks now read `auth.api_key` from `~/.omlx/settings.json` at run time and
  export it for `prune`. The key is never printed or written to a file; a
  missing settings file or key leaves the variable unset and the hook runs
  as before. Other backends are unaffected. Re-run `agentkg install-hooks --global`
  to deploy the updated scripts.

## [0.14.0] - 2026-10-26

Step 4 of the fleet's MCP centralization (kgrag_priv
`docs/MCP_CENTRALIZATION_PLAN.md`, sweep item 93). **Needs kgmodule-utils
0.29.0**, which provides `kg_utils.mcp`: the floor is `>=0.29.0`,
whose `[mcp]` extra replaces the direct `mcp` pin.

### Changed

- **`AgentKG.stats()`, and so the `stats` tool, returns the fleet stats
  shape** (kgrag_priv `docs/FLEET_STANDARDS.md`, "KG stats shape"):
  `{"kind": "agent", "nodes": {"total", "by_kind"}, "edges": {"total",
  "by_rel"}}`, built by `kg_utils.stats.kg_stats`, with `session_id`,
  `turn_count`, `session_count` and `person_id` as extras. The bare-int
  `nodes` / `edges` keys, `node_count`, `edge_count` and `kind_counts` are
  gone from it; read `stats["nodes"]["total"]` and friends. The store's own
  `stats()` stays flat for snapshots, drops its unread bare-int `nodes` /
  `edges` and `kind`, and gains `rel_counts`, so snapshots now record
  `edge_counts` too. `agentkg stats` prints the relation breakdown and the
  session count.

- **The MCP server is built on `kg_utils.mcp`**, off the low-level `Server`.
  It serves the fleet's five canonical tools under the same names as every
  other KG server (`stats`, `query`, `pack`, `get_node`, `neighbors`), then
  AgentKG's own, unprefixed: `ingest`, `assemble`, `prune`, `topics`, `tasks`,
  `profile`, `analyze`. The server's instructions are generated from the
  tools' docstrings, and `agentkg mcp --manifest` prints the tool list as JSON
  without opening the graph. A tool that fails is now an MCP error (`isError`)
  instead of an `Error in ...` text result. Under stdio, stray prints go to
  stderr instead of corrupting the protocol stream.
- **One graph per client session.** The server opens the repository's graph
  once per MCP session, instead of reopening it (and its conversation session)
  on every tool call, and prints the store it serves to stderr.
- `agentkg mcp` takes the fleet's standard flags: `--repo`, `--db`,
  `--vectors`, `--model`, `--transport stdio|streamable-http`, `--host`,
  `--port`, `--manifest`. `AGENTKG_REPO` still scopes the server when
  `--repo` is not given, so installed configs keep working; `AGENTKG_PERSON`
  and `AGENTKG_SESSION` are unchanged. `agentkg-mcp` is the same command.
  Registering it does not import `mcp`.
- `AgentKG.query()` and `AgentKG.pack()` take keyword-only `hop`,
  `max_nodes` and `rels`. The default `hop=0` returns exactly the old hits;
  `hop` > 0 appends the graph neighbourhood of those hits, ranked after them.
  Every hit carries `hop` and `via_seed`. The MCP `query` returns
  `{"query", "hits"}` (structured JSON) instead of formatted text.
- `AgentKG(..., *, db_path=None, vectors_path=None)`, with read-only
  `repo_root`, `db_path`, `vectors_path` and `model_name` properties.

### Added

- `AgentKG.node(node_id)`, `AgentKG.neighbors(node_id, *, rels, direction,
  limit)` and `AgentKGStore.edges_touching()`: the edges touching one node and
  the nodes at their other ends, ordered by (relation, source, target). Graph
  only; no model is loaded. Same contract as
  `kg_utils.pipeline.KGModule.neighbors`.

### Removed

- **MCP tool names `agent_kg_*`**, with no aliases: `agent_kg_stats`,
  `agent_kg_query` and `agent_kg_pack` are `stats`, `query` and `pack`; the
  rest drop the prefix. Their per-call `repo`, `person_id` and `session_id`
  arguments are gone: a server serves one repository, and the person and
  session come from the environment. `query`, `pack` and `assemble` take `q`
  instead of `query`. (`profile` still takes an optional `person_id`.)

## [0.13.0] - 2026-10-21

### Added

- **Profiles can live in any directory.** `AgentKG(..., profile_root=path)`
  and the new `AGENTKG_PROFILE_ROOT` environment variable move the directory
  that holds every person's profile, which was hardcoded to
  `~/.kgrag/profiles` in seven places. An explicit `profile_root` wins, then
  the variable, then the old default, so nothing changes unless you set one.
  The CLI (`init`, `wipe --global`, `viz`), the MCP `agent_kg_profile` tool and
  the explorer app all resolve the path through the new
  `agent_kg.user_profile.profile_root` / `profile_dir` helpers. Agents that
  are not you, such as the tree agents in gutenberg_kg's moots, can now keep
  their profiles out of your own.

### Changed

- **Lock refreshed onto the latest releases**, with no floor changes: the
  fleet packages (#38), the dependencies behind 25 Dependabot alerts (#36),
  and `kgmodule-utils` 0.27.1, whose `pdf` and `ingest` extras now declare
  `pymupdf>=2.0` (`kgrag_priv` sweep item 86).

- **Fleet dependency floors raised and relocked** (`kgrag_priv` sweep item 46):
  `kgmodule-utils` to `>=0.23.0`. The three packages released on 2026-09-20 and put
  every consumer's lock behind them within hours; this is the routine
  currency bump that follows.

- **The `kg` Poetry group is gone** (`kgrag_priv` sweep item 50, phase 1).
  It held `doc-kg` and `pycode-kg`, tools this repo runs but never imports. Under the fleet's
  "tools are global" rule a tool is installed once with `uv tool` and is
  never a dependency of the repo; 20 of 22 clones were carrying their own
  copy, and every copy was a lock entry that drifted on each release.
  The pre-commit hook needed no change: it already preferred a `.venv` copy
  and fell back to `PATH`, which is the shape the rest of the fleet is
  moving to.

- **`pycode-kg` floor raised to `>=0.27.1`** in the maintainer-only `kg`
  group, and the `ruff` floor from `>=0.4.0` to `>=0.15` inside the existing
  `<0.16` cap (`kgrag_priv` sweep item 49, tier 1). Nothing under `src/`
  imports `pycode-kg`; it is a CLI this repo runs.

No `mcp` floor change: `agentkg-mcp` is built on the low-level
`mcp.server.Server`, not `mcp.server.fastmcp`, so sweep item 47 does not apply
here. The fleet roster had listed this repo in error until 2026-09-20, on a
grep hit that turned out to be a comment.

### Fixed

- **Synthesis integration tests reach a keyed oMLX server.** A local
  backend's key is read from `<BACKEND>_API` (`OMLX_API`, `OLLAMA_API`) and
  passed to the probe and the config. An oMLX server started with a key
  answered 401, and the probe reported it as "no omlx server reachable", so
  four tests skipped against a server that was running. The skip message now
  names the variable to set.


## [0.12.1] - 2026-09-18

### Fixed

- **Repo resolution ignores an inherited `GIT_DIR`.** `git_toplevel` ran
  `git -C <path> rev-parse --show-toplevel` with the caller's environment.
  Git exports `GIT_DIR` to hooks when a commit is made from a linked
  worktree, and with it set, git reports on that repository instead of the
  one containing `<path>`, so the resolver could return the wrong repo.
  `GIT_*` variables are now stripped from the child's environment, as the
  test helper already did for `git init`.

## [0.12.0] - 2026-09-18

### Changed

- **`kgmodule-utils` floor raised to `>=0.22.0`** (was `>=0.20.0`), for the
  fleet's current release. Nothing in this repo depends on 0.22.0's cast-path
  fix specifically; this is a currency bump.
- **`assemble_context` no longer echoes the caller's live session.** When the
  given session has turns, its turns are excluded from every section and
  "Recent Conversation" is omitted; the caller already has them. A fresh or
  absent session still gets the most recent turns across all sessions.
- **Relevance floors on recall**: past turns need a score of 0.77 and
  summaries 0.80, calibrated on a real graph. Below-floor hits are dropped.
- **"Active Topics" section removed.** It listed noun-chunk fragments of the
  query.
- **Every recalled item is dated**, and the block opens with a line saying it
  may be stale.
- **Empty assembly returns `""`** instead of a placeholder. `agentkg assemble`
  prints nothing to stdout in that case, so the prompt hook injects nothing;
  the MCP tool and Streamlit app show "No relevant context found."
- **The extractive summary fallback reports what was asked and the outcome**,
  skipping trailing questions, instead of joining the first and last sentences
  with "...".
- **The stop and pre-compact hooks summarize with `SYNTH_BACKEND=omlx`** unless
  the variable is already set.

### Fixed

- **Harness `<task-notification>` events are no longer ingested as user
  turns**, and recall ignores ones already stored: notification queries return
  nothing, notification turns are skipped, and notification blocks are
  stripped from summaries.

## [0.11.0] - 2026-09-08

### Changed

- **`SnapshotManager.__init__` is gone**, replaced by the `package_name` class
  attribute added in `kgmodule-utils` 0.20.0. Its entire body forwarded to
  `super()` to change one string, which seven of the fleet's eight KG modules
  were also doing.

  Nothing else changes here. This module was already at the target shape -- no
  `Snapshot` subclass, no `diff_snapshots` override, and a module docstring
  stating the rule the other seven had to be refactored into.

- **The floor on `kgmodule-utils` moves to `>=0.20.0`**, a hard requirement
  rather than a preference: against 0.19.x the base has no `package_name` class
  attribute, so every snapshot's `tool` field would read `"kg-utils"`.

### Fixed

- **The `doc-kg` and `pycode-kg` tooling pins** now floor on the releases that
  retired those packages' own snapshot overrides -- doc-kg 0.26.0 and
  pycode-kg 0.27.0 -- so `poetry install --with kg` cannot resolve a dockg or
  pycodekg predating the shared extension points into an environment that
  depends on them.

## [0.10.0] - 2026-09-06

### Changed

- **Snapshots are built on the shared `kg_utils.snapshots` model, not a
  hand-rolled reimplementation.** AgentKG's `capture`/`list_snapshots`/
  `diff_snapshots` predated the fleet's shared snapshot infrastructure and had
  none of it: snapshots were filed under a bare timestamp filename with no
  manifest, no tag keying, no `subject`/`tool`/`tool_version` provenance, and
  none of the fixes the rest of the fleet's snapshot handling has had --
  including the `kgmodule-utils` 0.19.1 fix for a backfilled delta silently
  dropping domain-specific fields.

  `agent_kg.snapshots` now exports a `SnapshotManager` subclassing
  `kg_utils.snapshots.SnapshotManager`, with `capture_conversation()` building
  the AgentKG metrics dict (node/edge counts, turn count, summary count, open
  task count, session count, pruning pass) and delegating to the shared
  `capture()`. `AgentKG.snapshot()` and `agentkg snapshot` both take an
  optional release tag (`VERSION` / `key=`) and `--subject` / `subject=`, the
  same convention every other KG module uses: pass the tag for a repo
  snapshot, omit it for a conversation graph, which has no tag, and get a UTC
  timestamp instead.

  `.agentkg/snapshots/` keeps its directory layout; the files in it now carry
  the shared schema (`key`, `branch`, `timestamp`, `version`, `subject`,
  `tool`, `tool_version`, `metrics`, `vs_previous`, `vs_baseline`) instead of
  the old flat dict, and a `manifest.json` index is written alongside them for
  the first time. This is a breaking format change for anything reading
  `.agentkg/snapshots/*.json` directly; nothing in this repo does.

- **Dependency floors brought current.** `kgmodule-utils` moves
  `>=0.18.0` -> `>=0.19.1` (needed for the delta-backfill fix above to take
  effect at all), `doc-kg` `>=0.22.0` -> `>=0.24.1`, `pycode-kg`
  `>=0.23.1` -> `>=0.26.0`, matching their currently-published releases.

### Added

- **A one-line installer.** `scripts/install-skill.sh` bootstraps AgentKG's
  AI-agent integration in one step: skill files, the `/agentkg` slash command,
  the CLI itself if missing, the embedding model and spaCy's `en_core_web_sm`,
  the three auto-ingest hooks, and MCP configs for Claude Code, Kilo Code,
  GitHub Copilot and Cline.

  ```bash
  curl -fsSL https://raw.githubusercontent.com/Flux-Frontiers/agent_kg/main/scripts/install-skill.sh | bash
  ```

  Supports `--dry-run`, `--providers`, `--person`, `--hooks`, `--force`,
  `--skip-init` and `--global-mcp`. Backs up `~/.claude.json` before writing a
  user-scope MCP entry into it. See the README's "Bootstrap script" section
  for the full flag reference.

- **PyPI publishing.** `v0.9.0` was tagged and GitHub-released with a wheel
  and sdist, but the release workflow had no PyPI publish step, so
  `agent-kg` never reached the index past `0.8.2`. A `publish` job now runs
  after the GitHub Release, using PyPI Trusted Publishing (OIDC) the same way
  `kgmodule-utils` and `pycode-kg` do. Requires a Trusted Publisher configured
  on the `agent-kg` PyPI project for this repo and workflow before the first
  tag push will succeed -- see the project's Publishing settings on PyPI.


## [0.9.0] - 2026-08-30

### Added

- **`Node.temporal()` — AgentKG speaks the shared `kg_utils.temporal` contract,
  and it is the fleet's clearest interval case.** A diary entry happens on a
  day. A conversational topic is first mentioned on Monday and last mentioned
  on Friday, and *occurred across that span* — so unlike every other module
  adopting the contract so far, all three keys carry real information here:
  `first_seen` → `occurred_start`, `last_seen` → `occurred_end`,
  `created_at` → `recorded_at`.

  That makes a federated `QueryScope(time_range=...)` behave the way anyone
  would expect of conversation memory: a window landing anywhere inside a
  topic's lifespan matches it, rather than only a window containing the moment
  it was first seen.

  The contract is a **derived view** of the node's own authored timestamps,
  computed on demand and never stored beside them, so the two representations
  cannot disagree. The `metadata` field stays free for whatever a caller wants
  to put there — a test pins that `temporal()` does not touch it.

  `query()` results now carry `metadata`, which is where kg-rag's agent adapter
  reads it.

  Requires `kgmodule-utils>=0.18.0`; the floor moves with it.

- **`UserPromptSubmit` now returns recalled context instead of an empty ack.**
  All three Claude Code hooks previously only ingested into the graph and
  returned `{}`, so nothing recalled ever reached the model. The hook now
  assembles a token-budgeted context block for the incoming prompt and returns
  it as `additionalContext`; prompts under 25 characters skip assembly, where
  recall rarely pays for its own cost, and the hook carries an explicit 30s
  timeout. Also fixes two bugs found while wiring this up: the hooks called a
  bare `agentkg`, which does not reliably resolve on a hook's inherited PATH,
  and `|| true` swallowed the failure so the hook exited 0 having done
  nothing — all three now fall back to `~/.local/bin/agentkg` and log when
  neither resolves. And `ingest`'s stdout summary, which `UserPromptSubmit`
  treats as context, was leaking write-side chatter into every prompt — the
  write side is now redirected to `/dev/null`.

### Changed

- **Dependency floors brought current across the fleet dependency sweep.**
  `kgmodule-utils` moved `>=0.12.1` → `>=0.13.2` → `>=0.18.0`, and
  `doc-kg`/`pycode-kg` floors were likewise raised to their currently-published
  releases, with the lock regenerated at each step. Dev tooling (pytest, ruff,
  ty, pre-commit, pdoc) also moved from a `dev` extra to an optional Poetry
  group alongside the existing `kg` group, so it can no longer be
  pip-installed and no longer ships in the wheel; the `all` aggregate extra —
  which had been re-listing dev tools as installable regardless of where they
  actually lived — is gone with it. `dockg` and `pycodekg`, which this repo's
  pre-commit hook and release tooling already assumed were on `PATH`, are now
  declared explicitly as a `[tool.poetry.group.kg]` dependency group.

- **Historical snapshot `db_path` values relativized.** Snapshots are
  committed to git; entries written before `kgmodule-utils` 0.13.2 started
  relativizing on write recorded an absolute path, publishing each
  developer's home directory and username into the repo. Only `db_path`
  changes — timestamps, metrics, hotspots and deltas are untouched, so
  snapshot history, timeline and diff all keep their full record.

### Fixed

- **Foreign keys were never enforced, so the edges table's
  `ON DELETE CASCADE` was decorative.** SQLite ignores foreign keys unless
  `PRAGMA foreign_keys` is set per connection, and it never was — every node
  deletion since the first release left its edges behind. Across sampled
  fleet graphs, 13724 of kgrag's 19935 edges and 5508 of pycode_kg's 7749
  pointed at nodes that no longer existed. Enabling the pragma outright would
  have been destructive on its own: `upsert_node` used `INSERT OR REPLACE`,
  which deletes then reinserts, and with cascades live that would erase every
  edge on a node re-upserted almost every turn — it now uses
  `ON CONFLICT DO UPDATE` instead. The topic/entity dedup migration needed the
  equivalent fix from the other direction, repointing edges onto the
  surviving node before deleting its duplicate rather than after. A one-time
  migration purges the historical damage on next open (idempotent, a no-op
  once a graph is clean), and `TestReferentialIntegrity` guards against
  regressions.

- **Duplicate turns were being stored and replayed back into context.** A
  caller invoking `ingest` twice for the same turn went uncaught, so roughly
  half the turns in production graphs were the same text stored twice (52% in
  pycode_kg, 50% in doc_kg). `ingest` now rejects a turn whose normalized text
  matches one already stored in the same session within the last five
  seconds — narrow enough that a genuinely repeated "ok" minutes later still
  records. `assemble`'s "Relevant Past Turns" exclusion set was separately
  built from only the current session while the verbatim section printed
  across all sessions, so the set was always empty and nothing was ever
  excluded; both sections now derive from one deduplicated list. The CLI's
  skip reporting also always blamed "slash command, empty, or system-only
  content" regardless of the real cause — `IngestResult` now carries an
  accurate `skip_reason`.

- **`prune()` compressed every session's turns, not just the one being
  pruned.** It read `get_all_turns()` with no session filter, so a
  consolidation or pre-compaction in one session could compress a concurrent
  conversation's turns into its own summary clusters. `prune()` now takes
  `session_id` and scopes selection to it; omitting it keeps the prior
  repo-wide behavior for a manual `agentkg prune`. The `PreCompact` hook also
  defaulted a missing session id to the literal string `"unknown"`, which
  would have been forwarded as if real — it now defaults to empty and omits
  the flag entirely.

- **Hooks inferred the wrong repository and session, and could cross-
  contaminate both.** `REPO_ROOT` came from `git rev-parse --show-toplevel`
  against the hook's inherited working directory, so a session that merely
  `cd`'d into a sibling repo to inspect it would ingest into that repo
  instead — observed live: a session working in quiltwright pruned 32 turns
  of memory_kg's history into 7 summaries. Resolution now prefers
  `CLAUDE_PROJECT_DIR`, then the first `cwd` recorded in the session
  transcript (written before any tool runs), falling back to the old
  behavior only when neither is available. Separately, neither hook passed
  `--session`, so every call took `Session.open`'s `None` path, which resumes
  any session started within the last four hours — merging genuinely
  concurrent conversations. Both hooks now pass the session id through.

- **Pre-commit hooks called `poetry run`, which resolves against whatever
  environment the calling shell happens to advertise** — an inherited
  `VIRTUAL_ENV` from a different repo silently redirected these checks,
  surfacing as unrelated-looking failures like "Command not found: ty". Hook
  entries now call `.venv/bin/<tool>` directly (`ty` additionally needs
  `--python .venv`, since it resolves site-packages from `VIRTUAL_ENV`
  regardless of which binary started it).

- **The generated pre-commit hook could skip quality checks by accident, and
  its per-commit snapshot recorded a tree hash that could never be
  correct.** `AGENTKG_SKIP_SNAPSHOT` sat above `pre-commit run`, so setting it
  also silently skipped ruff, ty and pytest; it now gates only the snapshot
  block. The snapshot itself is now opt-in via `AGENTKG_SNAPSHOT=1` (default
  off) — staging the snapshot into the same commit it describes changes the
  index after the hash is recorded, so the two could never match (an audit
  found 10.4% of fleet snapshots keyed this way). The KG index rebuild step
  was also moved to run after `pre-commit run` rather than before:
  `pre-commit run` stashes and restores unstaged changes around itself, and
  building first put freshly-rewritten snapshot files inside that stash
  window, which already caused one commit here to silently drop a staged
  snapshot deletion.

- **`app.py` imported `streamlit.components.v1` implicitly.** It called
  `st.components.v1.html()` after only `import streamlit as st`, working only
  because something else in the import graph happened to pull the submodule
  in first. Now imported explicitly. Also adds the fleet-standard "Installed
  CLI" CI job, which builds the wheel and loads every console-script entry
  point into a clean venv.

- **Security: pytest floor raised to `>=9.0.3`** (GHSA-6w46-j5rx-g56g —
  predictable temp-directory paths on UNIX). The lockfile already resolved
  9.x, so this changes the declaration, not what installs.

- **Security: `cryptography`, `gitpython`, `setuptools`, and `torch` bumped**
  to `50.0.0`, `3.1.58`, `83.0.0`, and `2.13.0` respectively, resolving
  versions an OSV.dev scan flagged as vulnerable in `poetry.lock`.

## [0.8.2] - 2026-07-29

### Added

### Changed

- **`kgmodule-utils[semantic,sqlite-vec]` floor lifted to `>=0.9.0`**; lock
  regenerated. The floor had drifted a release behind the published version.
  This was the only change still outstanding from the closed
  `chore/transformers-cve-unpin` PR — both the transformers CVE fix and the
  `kgdeps` extra removal it carried had already reached `main` by another
  route, with the lock resolving transformers to 5.14.1.

### Removed

### Fixed

## [0.8.1] - 2026-07-29

### Fixed

- **`agentkg-mcp` crashed on import for anyone installing from PyPI.** The `mcp`
  dependency was declared as `>=1.0.0` with no upper bound, so a fresh install
  resolved mcp 2.0.0, which removed the low-level `Server` decorator API that
  `agent_kg.mcp.server` registers on — `@app.list_tools()` raised
  `AttributeError` at module import, taking down the console script and any
  `.mcp.json` integration. Pinned to `mcp>=1.0.0,<2`, matching the 1.28.1 that
  the lock file and test suite have been exercising all along. Porting to the
  mcp 2.x API is deferred; it is a rewrite, not a rename.

  The lock file masked this locally: it constrains only this repo's own
  installs, never what a PyPI consumer resolves. 0.8.0 was built but never
  published to PyPI, so 0.8.1 is the first release of this line to ship there.

### Added

- **`tests/test_mcp_server.py`** — import-level regression tests for the MCP
  server. Nothing in the suite imported `agent_kg.mcp.server`, so a module that
  fails at import registered as green in CI. Verified to fail against mcp 2.0
  and pass against 1.28.1.

## [0.8.0] - 2026-07-29

### Added

- **`agentkg reindex`** — backfills embeddings for nodes present in SQLite but
  missing from the vector index, with `--check` to report drift and exit
  non-zero without writing. Idempotent and cheap when already in sync.
  Backed by `AgentKGStore.missing_embedding_ids()` and `.reindex()`.

### Changed

- **BREAKING: vector store migrated from LanceDB to sqlite-vec.** Embeddings now
  live in a single `.agentkg/vectors.sqlite` file instead of a
  `.agentkg/lancedb/` directory. **Migration: delete `.agentkg/lancedb/` and
  re-embed** — see below; nodes are re-embedded from SQLite, which remains the
  source of truth, so no conversation data is lost.
  - `AgentKGStore(db_path, vectors_path, embed_model=…)` — the `lancedb_dir`
    parameter is renamed to `vectors_path` and now names a *file*.
  - `ConversationIndex(vectors_path, model_name=…)` — likewise.
  - `ConversationGraph` derives `.agentkg/vectors.sqlite` internally.
  - `pyarrow` is no longer used (it existed only for the LanceDB table schema);
    `lancedb` dropped as a direct dependency, and `kgmodule-utils` gains the
    `[semantic,sqlite-vec]` extras.
  - **Search results are unchanged.** `AgentKGStore` already queried with an
    explicit `.metric("cosine")`, and sqlite-vec reports cosine distance, so the
    `1.0 - distance` similarity conversion carries over untouched. Verified
    against a complete same-day LanceDB control over all 620 live nodes:
    identical ranking **and** identical scores across four real queries.
  - One deliberate semantic change: `ConversationIndex.search()` returns raw
    `_distance` as `score`, and that number is now cosine rather than L2 — the
    old LanceDB table was queried without an explicit metric. Documented in the
    method's docstring.

- **`kgmodule-utils` floor lifted to `>=0.8.0`**; lock regenerated. 0.8.0
  defaults `vector_backend` to `"auto"`: sqlite-vec for fresh or
  already-migrated stores, LanceDB only when an un-migrated store already exists
  on disk, so existing corpora keep working untouched.

- **`transformers` pin realigned to `>=5.5.0,<6`**, matching what
  `kgmodule-utils[semantic]` itself declares. The previous `<4.57` ceiling
  existed only to reconcile the sibling KG packages during resolution.

### Removed

- **BREAKING (packaging): the `kgdeps` extra is gone, and `doc-kg` /
  `pycode-kg` are no longer declared anywhere.** Neither package is imported by
  `agent_kg`, so the extra bought no runtime capability — but listing them
  forced poetry's universal resolution to reconcile the `transformers` pin of
  every published sibling against this project's own, a deadlock since doc-kg
  and pycode-kg depend on each other. Install them by hand when you want the
  cross-KG integrations: `pip install doc-kg pycode-kg` (both on PyPI). Drops
  259 lines from the lock file. Mirrors the same change already made in doc_kg
  and pycode_kg.

- **`lancedb` and `pyarrow`** — `lancedb` dropped as a direct dependency (it
  still arrives transitively via `kgmodule-utils[semantic]` until KG_utils
  splits its extras); `pyarrow` is no longer imported at all, having existed
  only to declare the LanceDB table schema.

### Fixed

- **Intent nodes were never embedded.** `ingest.py` wrote them to SQLite with
  no `embed_node()` call at all — unlike turn/topic/entity/task nodes, which
  embed under `if embed:`. Intents could therefore never be found by semantic
  search. Now embedded on the same conditional as every other kind.

- **The Stop hook no longer defers embedding.** It passed `--no-embed` for
  speed and relied on the consolidation pass to catch up. That pass was the
  design flaw: it covered only four node kinds (`TURN`, `TOPIC`, `ENTITY`,
  `SUMMARY` — not `INTENT` or `TASK`), was scoped to the *current session*, and
  re-embedded every node on every run rather than only the missing ones. So any
  node from an earlier session, or of an uncovered kind, stayed unembedded
  permanently. Assistant turns are now embedded inline: ~3s measured against a
  30s hook timeout, and the UserPromptSubmit hook already paid the same cost.

- **Consolidation now reconciles instead of re-embedding blindly.** Its
  re-embed step delegates to `store.reindex()`, which is global rather than
  session-scoped, covers every node kind, and embeds only what the index is
  missing — removing the redundant full re-embed on each pass.

  Measured across the fleet before these changes: **every** `.agentkg` index
  had drifted from its SQLite source, from 15% to 100% of nodes missing
  (`kgrag`: 4018 nodes, none indexed). Re-embedding during the sqlite-vec
  migration restored full coverage in all 12 stores.

  `--no-embed` remains available for bulk import, with its help text corrected
  to say the node stays unsearchable until a reindex.

- **Embedding failures are no longer silent.** `embed_node()` caught
  `(ImportError, Exception)` and returned, so a broken embedder produced no
  signal at all. Failures now increment `AgentKGStore.embed_failures` and warn
  once per store instance, pointing at `agentkg reindex`. (This was not the
  cause of the drift above, but it is why the drift was invisible.)

## [0.7.0] - 2026-07-07

### Added

- **oMLX / Ollama / OpenAI summarization backends** — the KG-pruning summarizer now
  supports four backends (`primary` = Anthropic, default; `omlx`; `ollama`; `openai`).
  The three synth backends delegate to the shared `kg_utils.synthesis.TextSynthesizer`
  (`kgmodule-utils>=0.4.5`) over the OpenAI wire protocol, inheriting the fleet-wide
  defaults — including `Qwen3-4B-Instruct-2507-MLX-8bit` at `http://localhost:8080/v1`
  for oMLX. Install with the `local` extra (adds `openai`).

### Removed

- **pylint** — dropped from the toolchain now that ruff + ty cover linting/formatting/types.
  Removed the pre-commit `pylint` hook, the `pylint` dev/all extras, the
  `[tool.pylint.messages_control]` config, and all `# pylint: disable=` comments plus
  dead `# noqa: PLC0415`/`PLW0603` directives (those rules are not in ruff's active select).
- **`.github/workflows/publish.yml`** — removed; PyPI publishing is done manually. Tag pushes
  now trigger only the GitHub Release workflow (`release.yml`), not an automated PyPI publish.

### Changed

- **Summarizer configuration** now uses the fleet-wide `SYNTH_*` environment convention
  (`SYNTH_BACKEND`/`SYNTH_ENDPOINT`/`SYNTH_MODEL`/`SYNTH_API_KEY`). The old Ollama-native
  `/api/generate` path and the `AGENTKG_SUMMARIZER_ENDPOINT`/`_MODEL` variables are removed;
  `AGENTKG_SUMMARIZER_PRIMARY_MODEL` still selects the Claude model for the `primary` backend.

- **Breaking:** CLI entry points renamed from `agent-kg`/`agent-kg-*` to `agentkg`/`agentkg-*` (e.g. `agent-kg-query` → `agentkg-query`) to match the no-hyphen naming convention used by every sibling KGModule (`pycodekg`, `dockg`, `memorykg`, `ftreekg`, `metabokg`, `diarykg`, `gutenkg`). The PyPI package name (`agent-kg`), Python module (`agent_kg`), and MCP server identifier (`agent-kg`) are unchanged. Update any scripts, hooks, or `.claude/settings.json` permission entries that reference the old hyphenated command names.
- `.claude/commands/release.md`: Replaced stale `codekg-build-sqlite/lancedb --wipe` with `.venv/bin/pycodekg build`; corrected `.codekg/` → `.pycodekg/snapshots/`.
- `.claude/skills/dockg/SKILL.md`: Corrected build CLI semantics (default = full wipe-and-rebuild; `--update` = incremental); removed non-existent `--wipe` flag; updated embedding model to `BAAI/bge-small-en-v1.5`; added multipass pipeline docs.
- `README.md`: Version badge corrected from `0.5.1` → `0.6.0`.

- **`kgmodule-utils` replaces `kg-utils` git dep** — dependency switched from
  `kg-utils @ git+https://github.com/Flux-Frontiers/KG_utils.git` to
  `kgmodule-utils>=0.2.0` on PyPI; removes the git-install requirement and
  enables clean `pip install agent-kg` from PyPI
- **pytest `pythonpath = ["src"]`** added to `[tool.pytest.ini_options]` so
  `import agent_kg` resolves without `pip install -e .` in test environments
- **KG snapshots refreshed** — `.pycodekg` and `.dockg` snapshots updated to
  reflect current codebase state post-0.6.0 changes

## [0.6.0] - 2026-04-26

### Added

- **Script-based Claude Code hooks** — three shell scripts deployed by `install-hooks` replace
  fragile inline one-liners: `agent_kg_user_prompt_hook.sh` (UserPromptSubmit), `agent_kg_stop_hook.sh`
  (Stop — periodic prune every 20 exchanges + async snapshot), `agent_kg_precompact_hook.sh`
  (PreCompact — synchronous prune + snapshot before context compaction so no turns are lost)
- **`PreCompact` hook** — new Claude Code hook event wired by `install-hooks --global/--claude`;
  runs `agent-kg prune --force` and `agent-kg snapshot` synchronously before every context compaction
- **Periodic mid-session consolidation** — Stop hook counts human exchanges via `transcript_path`
  and triggers `agent-kg prune` asynchronously every `CONSOLIDATE_INTERVAL` (20) exchanges
- **`_load_sentence_transformer()`** — module-level helper in `store.py` that checks
  `~/.kgrag/models/<model>/` (via `kg_utils.embed.resolve_model_path`) before falling back to
  HuggingFace; shared by `_get_embedder` and `agent-kg init`
- **`TQDM_DISABLE=1`** set at `store.py` module level — silences the safetensors weight-loading
  progress bar on every model load (local or remote)
- **`CITATION.cff`** — software citation metadata (CFF 1.2.0) with ORCID, Zenodo DOI badge added
  to README

### Changed

- **`install-hooks`** deploys bundled `.sh` scripts from `src/agent_kg/hooks/` to `~/.agentkg/hooks/`
  and wires `UserPromptSubmit`, `Stop`, and `PreCompact` entries into the target `settings.json`;
  `--force` overwrites existing scripts and hook entries
- **`agent-kg init`** uses `_load_sentence_transformer` (local-cache-first) and saves newly
  downloaded models to `~/.kgrag/models/` so subsequent runs are fully offline
- **Default embed model** centralised — `graph.py`, `store.py`, and `cli/main.py` all derive the
  default from `kg_utils.embed.DEFAULT_MODEL` (`BAAI/bge-small-en-v1.5`) instead of
  hardcoded `"all-MiniLM-L6-v2"` strings
- **`spacy` removed from `[tool.poetry.extras]`** — it was silently treated as optional by Poetry
  even though it was listed as a required dep; removing it from extras ensures `poetry install`
  always installs it; `en_core_web_sm` model download noted in README

### Fixed

- **spaCy topic extraction** — `_spacy_topics` now drives extraction when `en_core_web_sm` is
  available; code-domain keywords always supplemented on top; bigrams only fire when spaCy
  unavailable AND no keywords found; `_STOP_TOPICS` expanded to filter articles/determiners
  that spaCy returns as noun chunks
- **Entity dedup** — `seen_entity_labels` / `seen_topic_labels` sets added inside `ingest_turn`
  loop prevent within-call duplicates; `UNIQUE INDEX` on `(kind, LOWER(TRIM(label)))` for
  topic/entity rows enforces uniqueness at DB level; `_migrate_dedup_before_schema()` cleans
  pre-existing duplicates on every DB open before the index is created
- **`pylint` 10/10** — `# pylint: disable=import-outside-toplevel` added at module level in
  `cli/main.py`, `store.py`, `nlp/topics.py`, `nlp/entities.py`, `nlp/intent.py`, `app.py`,
  `viz.py`, `onboard.py`, `summarize.py`, `user_profile.py`, and `mcp/server.py` to silence
  C0415 for all intentional lazy imports across the full codebase
- **Pre-commit hooks aligned with `pycode_kg`** — replaced PyCQA/pylint hub hook with local
  `poetry run pylint src/ --rcfile=pyproject.toml --jobs=12`; moved ruff before detect-secrets;
  added `exclude: '^\.claude/'`, `pass_filenames: false`, `always_run: true` to both ruff hooks;
  removed `poetry-check` hook; tightened detect-secrets exclude to `snapshots/.*` only
- **CI workflow aligned with `pycode_kg`** — added `workflow_dispatch:` trigger for manual runs;
  changed test step to `pytest -m "not integration"` to skip long-running integration tests in CI

## [0.5.1] - 2026-04-06

### Changed

- **`pyproject.toml` migrated to PEP 621 `[project]` standard** — metadata (`name`, `version`,
  `description`, `authors`, `license`, `readme`, `requires-python`), dependencies, optional
  extras, and scripts moved from deprecated `[tool.poetry.*]` keys to `[project]`,
  `[project.optional-dependencies]`, and `[project.scripts]`; `[tool.poetry]` now only
  holds `packages` (Poetry-specific); caret version constraints converted to PEP 440 ranges
- **`spacy` re-promoted to required** — essential for NLP pipeline; also kept in `nlp` extra
  for explicit opt-in installs
- **`prune` fallback to sequential windows** — when topic clustering produces no pruneable
  clusters (diverse conversations), prune now falls back to sequential `_MIN_CLUSTER_SIZE`
  windows so progress is always made when there are enough cold turns (`prune.py`)
- **`install-hooks` hook template** — removed `"async": True` from `UserPromptSubmit` and
  `Stop` ingest hooks; removed `--no-embed` from assistant-turn ingest so embeddings are
  written synchronously
- **`index.py` schema inlined** — removed shared `_make_node_schema` import from `store.py`;
  schema defined locally in `ConversationIndex._get_table()`; `warnings` suppression around
  `table_names()` removed (no longer needed in current lancedb)
- **`query.py` type annotation tightened** — `results` accumulator typed as
  `list[dict[str, Any]]` (was `list[dict]`)

### Added

- **`viz`, `local`, `kgrag` extras** documented in README installation section; note added
  that `pycode-kg` and `doc-kg` are GitHub-sourced (not on PyPI) with verification commands
- **`.agentkg/` added to `.gitignore`** — prevents the repo-local conversation graph from
  being accidentally committed
- **`.gitignore` CodeKG patterns updated** — `.codekg/` artifact paths corrected to
  `.pycodekg/` to match the installed package's directory name

### Fixed

- **`analyze` crash** — `graph.py` `analyze()` now skips the `identity` key (a dict) when
  iterating profile summary sections, preventing the `slice(None, 5, None)` unhandled error
- **`mcp/server.py` pylint** — fixed `R0402` (`import mcp.types` → `from mcp import types`),
  `C0301` long lines in `agent_kg_ingest` schema, `C0116` missing docstrings on `list_tools`
  and `call_tool`, `E0611` stale `agent_kg.profile` import (→ `agent_kg.user_profile`),
  `W0404` duplicate lazy `Path` import (moved to module-level); server now rates 10.00/10
- **Version bump 0.4.0 → 0.5.1** (`pyproject.toml`, `src/agent_kg/__init__.py`, `poetry.lock`)

## [0.4.0] - 2026-04-05

### Added

- **`UserProfileStore.set_identity()` / `get_identity()`** — singleton identity record
  with structured personal/biographical fields: `name`, `email`, `phone`, `address`,
  `birth_date`, `gender`, `cognitive_score` (0–100, clamped), `delta_year` (0–150, clamped)
- **`NodeKind.EDUCATION`** — new graph node kind for education entries
  (e.g. `"PhD CS, MIT, 1998"`); stored as repeatable nodes, shown in `profile` output
- **`UserProfileStore.delete()` / `clear_kind()`** — remove a single node by kind+label
  (case-insensitive) or wipe all nodes of a given kind; return row count
- **`UserProfileStore.education()`** — convenience accessor for EDUCATION nodes
- **`agent-kg profile-set`** CLI command — update identity fields and/or add preference,
  commitment, expertise, interest, style, or education nodes in one call; all node options
  are repeatable; only supplied options are written
- **`agent-kg profile-remove`** CLI command — remove specific nodes by label or wipe
  entire categories with `--clear-<kind>` flags; `--clear-all` wipes every node while
  preserving the identity record
- **`install-hooks --claude`** flag — writes Claude Code `UserPromptSubmit` + `Stop`
  auto-ingest hooks into `.claude/settings.json` of the target repo
- **`install-hooks --global`** flag — writes the same hooks into `~/.claude/settings.json`
  so every repo captures turns automatically
- **`Stop` hook ingests assistant turns** — `last_assistant_message` field captured from
  the Stop hook payload and ingested as an assistant turn with `--no-embed`
- **Onboarding Phase 0 (Personal Identity)** — structured identity questions (name, email,
  phone, address, birth date, gender, cognitive score, delta year) collected before the
  existing phases and written directly to the identity record
- **Onboarding Phase 0b (Education)** — free-entry loop stores each line as an EDUCATION node
- **`render_markdown()` Identity + Education sections** — profile output now opens with
  structured identity fields and education entries above the graph node sections
- **`summary()` includes `identity` and `education` keys** for PersonCorpusEntry sync

### Fixed

- **`whenever` NLP commitment pattern** — added `whenever` to `_COMMITMENT_ALWAYS` regex
  so turns like `"whenever we write new code, write pytest tests"` are auto-extracted
  as commitments without requiring manual `profile-set`
- **`profile-set` mypy error** — replaced `**identity_kwargs` unpacking (typed as
  `dict[str, str | int | None]`) with explicit keyword arguments to satisfy mypy

### Changed

- **`install-hooks` docstring and module header** updated to describe both git pre-commit
  and Claude Code hook installation paths

### Added

- **`agent-kg query --include-profile` flag** — merges keyword-searched profile
  nodes (preferences, commitments, expertise, style) into semantic query results;
  profile hits are ranked by word-overlap × confidence and tagged with their node
  kind and `[profile]` source label in the output
- **`agent-kg prune --force` flag** — bypasses the `should_prune()` readiness check
  so pruning can be triggered on single-session graphs where all turns are "hot"
- **`_should_skip_turn()` in `ingest.py`** — silently drops noise turns before graph
  insertion: slash commands (`/changelog-commit`, `/release`, etc.), session-end
  sentinels (`"Session ended."`), and turns whose content is entirely XML system tags
  (< 2 characters after stripping `<ide_opened_file>` / `<system-reminder>` markup)
- **`UserProfileStore.search()` in `profile.py`** — keyword search over profile nodes
  that matches query words against `kind + label + text`; returns scored hit dicts
  compatible with the conversation-graph hit format for unified display
- **`IngestResult.skipped` field** — set to `True` when a turn is filtered by
  `_should_skip_turn()`; CLI reports `"Turn skipped ..."` instead of fabricating
  node-count output for no-op ingestions
- **`assessments/AgentKG_assessment_claude_sonnet_4_6_2026-04-05.md`** — complete
  re-assessment (3.0/5) conducted against the current build; documents the three
  highest-impact gaps (noise ingestion, prune ergonomics, profile query isolation)
  that motivated the fixes above

### Fixed

- **`agent-kg prune` unhelpful error message** — "Not enough cold turns to prune yet"
  now includes the actual cold-turn count, the minimum required, and guidance to use
  `--force` or `--window` to satisfy the precondition
- **Hook noise pollution** — slash commands and `<ide_opened_file>` turns ingested
  by the `UserPromptSubmit` hook no longer create topic/entity/intent nodes in the
  graph, eliminating bigram noise like `"perform assessments"` and `"changelog commit"`

### Added

- **`scripts/generate_wiki.py`** — GitHub wiki generator that builds Home,
  Installation, CLI Reference, Architecture, MCP Integration, Python API, Deployment,
  and `_Sidebar` pages from living `docs/` markdown files; supports `--dry-run` and
  `--repo` flags; registered as `poe wiki` / `poe wiki-preview` tasks

### Fixed

- **`summarize.py` mypy type-narrowing** — `msg.content[0].text` access now guarded
  with `isinstance(block, anthropic.types.TextBlock)` to silence the `union-attr`
  errors raised when the Anthropic SDK returns non-text block types

### Changed

- **`src/agent_kg/profile.py` → `src/agent_kg/user_profile.py`** — module renamed
  for clarity; all internal imports in `__init__.py`, `graph.py`, `mcp/server.py`,
  `onboard.py`, and `tests/test_profile.py` updated accordingly
- **`--person` documentation and examples** throughout README.md, docs/cheatsheet.md,
  assessments/AssessmentProtocol_AgentKG.md, and SKILL.md clarified: `--person`
  defaults to the OS login name and is only required for profile-scoped commands
  (`init`, `onboard`, `profile`, `viz --profile`, `wipe --global`); local graph
  commands are repo-scoped and ignore it
- **Version bump 0.2.0 → 0.3.0** (`pyproject.toml`, `src/agent_kg/__init__.py`,
  `poetry.lock`)

- **`assessments/AgentKG_assessment_claude_sonnet_4_6_2026-04-04.md`** removed —
  superseded by the 2026-04-05 assessment which covers the same build state with a
  more rigorous protocol and complete phase coverage

- **`agent-kg viz` command** — visualize the conversation graph and/or UserProfile
  tree as Rich terminal trees, interactive pyvis HTML, or a full Streamlit browser
  explorer (`agent-kg viz --serve`); supports `--agent`, `--profile`, `--html`,
  `--out`, and `--port` flags
- **`src/agent_kg/app.py` — Streamlit Explorer** — three-tab browser UI (Agent
  Graph, Profile Graph, Stats) backed by pyvis interactive network graphs; loads
  directly from SQLite without any external server
- **`src/agent_kg/viz.py` — visualization helpers** — `build_agent_html()`,
  `build_profile_html()`, `render_agent_tree_rich()`, `render_profile_tree_rich()`,
  and `write_html()` extracted into a dedicated module for reuse by both CLI and app
- **`agent-kg wipe` command** — safely erase the local conversation graph
  (`--local`) and/or the global user profile (`--global`) with a confirmation
  prompt; `--yes` skips the prompt for scripted use
- **`viz` extras group** — `pyvis` (≥0.3.2) and `streamlit` (≥1.35.0) as optional
  dependencies; install with `pip install "agent-kg[viz]"`
- **`kgrag` extras group** — `code-kg` and `doc-kg` moved from required to optional;
  install with `pip install "agent-kg[kgrag]"`
- **`[tool.codekg]` and `[tool.dockg]` config sections** in `pyproject.toml` — sets
  `include = ["src"]` for CodeKG and standard `exclude` patterns for DocKG
- **`analysis/agent_kg_analysis_20260405.md`** — second CodeKG architectural
  analysis with updated metrics (3 973 nodes, 5 044 edges, 90.3% docstring coverage,
  grade B/80)
- **`assessments/AssessmentProtocol_AgentKG.md`** — reproducible assessment
  protocol covering orientation, semantic recall, profile, prune, comparison to
  baseline, and extraction quality analysis phases
- **`assessments/AgentKG_assessment_claude_sonnet_4_6_2026-04-04.md`** — initial
  assessment (3.1/5) identifying the two critical bugs: hook multiline capture and
  LanceDB distance metric
- **`assessments/AgentKG_assessment_claude_sonnet_4_6_2026-04-05.md`** — follow-up
  assessment (4/5) after bug fixes; confirms semantic scores now range 0.50–0.81 for
  relevant queries and < 0.25 for unrelated queries
- **`docs/cheatsheet.md`** — quick-reference card for common CLI workflows
- **New CLI entrypoints** — `agent-kg-wipe` and `agent-kg-viz` registered in
  `[tool.poetry.scripts]`

### Fixed

- **Hook — multiline prompt capture** (`read -r p` captured only the first line of
  multi-line prompts); replaced with `PROMPT=$(jq -r '.prompt')` so the full prompt
  text is always ingested and embedded correctly
- **`store.py` — LanceDB cosine metric** (default L2 metric on normalized vectors
  caused `score = 1 − L2_distance` to clamp near 0 for all but the closest match);
  added `.metric("cosine")` to the vector search call — scores now range 0.50–0.81
  for relevant content vs. < 0.25 for unrelated queries
- **Unit test suite (169 tests, 0 failures)** across 8 modules with no external
  dependency requirements: `test_schema`, `test_nlp`, `test_store`, `test_session`,
  `test_profile`, `test_snapshots`, `test_ingest` (SQLite-only via `embed=False`),
  and `test_consolidate`
- **`mcp/server.py` — MCP startup crash** (`asyncio.run(stdio_server(app))` passed
  an async-generator context manager where a coroutine was expected); replaced with
  a proper `_serve()` async function using `async with stdio_server() as (r, w)`
  and `app.run(r, w, ...)`
- **`query.py` — mypy `var-annotated` error** on the `results` accumulator; added
  explicit `list[dict]` type annotation
- **`ingest.py` — wrong import order** (`import re` appeared after first-party
  imports); moved to the stdlib block at the top of the module

### Changed

- **`--person` default** changed from the literal string `"default"` to
  `getpass.getuser()` (the OS login name) across all CLI commands — eliminates the
  most common misconfiguration on single-user machines
- **Session-end hook** changed from ingesting a `"Session ended."` turn to running
  `agent-kg snapshot --label "session-end"` — avoids polluting the graph with
  synthetic turns and captures a clean point-in-time snapshot instead
- **`spacy`** promoted from optional to a required dependency (was `optional = true`)
- **`code-kg` and `doc-kg`** demoted to optional (`kgrag` extras group) — most users
  do not need the full KG stack for basic conversational memory
- **`all` extras** updated to include `pyvis`, `streamlit`, `code-kg`, and `doc-kg`
- **`nlp/intent.py` — expanded intent taxonomy** with four coding-assistant-specific
  categories: `instruction`, `code_request`, `bug_report`, and `task`; reduced
  `unknown` classification from 44% to 0% in test corpus
- **`store.py` / `index.py` — extracted shared `_make_node_schema()`** helper to
  eliminate the duplicated `pa.schema([...])` block that existed in both modules;
  `index.py` now imports `_make_node_schema` and `_EMBED_DIM` from `store`
- **`nlp/intent.py` — added `_get_spacy_doc(text)` helper** that encapsulates the
  repeated spaCy-model-load + `nlp(text[:1024])` pattern; `entities.py` and
  `topics.py` now call this helper instead of duplicating it
- **`store.py` / `index.py` — suppressed lancedb `table_names()` deprecation
  warning** with a `warnings.catch_warnings()` guard at each call site while the
  lancedb API stabilises
- **`docs/structural_importance.md`** removed — superseded by the CodeKG analysis
  reports in `analysis/`

## [0.2.0] - 2026-04-04

### Added

- **`agent-kg init` command** — pre-downloads the embedding model and creates the
  global profile directory (`~/.kgrag/profiles/<person>/`) so the first `ingest`
  does not pause to fetch model weights
- **`agent-kg install-hooks` command** — writes a git `pre-commit` hook that
  rebuilds CodeKG + DocKG indices, captures metrics snapshots, and then runs the
  pre-commit framework checks; supports `--force` to overwrite and
  `AGENTKG_SKIP_SNAPSHOT=1` escape hatch
- **`analysis/agent_kg_analysis_20260404.md`** — full CodeKG architectural
  analysis report (baseline metrics, fan-in/fan-out, SIR ranking, docstring
  coverage, call chains, orphan detection)
- **`.claude/skills/agent-kg/SKILL.md`** — AgentKG Claude skill definition
  covering data layout, CLI reference, hooks configuration, common issues, and
  health-check recipes
- **`handoff.md`** — investigation notes for the UserProfile empty-on-first-run
  bug (wrong `--person` value, broken hook path)

### Changed

- **Version bump 0.1.0 → 0.2.0** (`pyproject.toml`, `src/agent_kg/__init__.py`,
  `poetry.lock`)
- **`--person` help text** expanded across all CLI commands to show the exact
  profile path (`~/.kgrag/profiles/<person>/`) and warn that the same value must
  be used consistently — surfaces the most common misconfiguration at the CLI
  level
- **`onboard` completion message** now prints the resolved profile path and
  repeats the `--person` consistency reminder so users know exactly where their
  data was written
- **README.md** rewritten from a two-line stub to a full project README:
  badges, feature list, quick-start, person-ID section, CLI reference table,
  installation guide, data layout, node-kind table, MCP server docs, hooks
  configuration, project structure, and license
- **`.pre-commit-config.yaml`** exclude patterns broadened to cover `.agentkg/`
  and `.dockg/` alongside the existing `.codekg/` exclusion (large-files check
  and detect-secrets baseline)

### Added (all source files)

- **Copyright headers** — `# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.`
  and `# SPDX-License-Identifier: Elastic-2.0` prepended to every `.py` file;
  attribution footers added to `handoff.md` and the analysis report; `author`
  and `license` fields added to `SKILL.md` frontmatter

## [0.1.0] - 2026-04-04

### Added

- Initial release: conversational memory as a persistent, queryable knowledge graph
- `AgentKG` / `AgentKGStore` — SQLite + LanceDB storage for turns, topics,
  entities, intents, tasks, and summaries
- `UserProfileStore` — globally persistent preference, expertise, style,
  commitment, interest, and context nodes stored at `~/.kgrag/profiles/<person>/`
- Structured onboarding interview (`agent-kg onboard`)
- Hybrid semantic + structural query and context assembly (`agent-kg query`,
  `agent-kg assemble`)
- KG Context Pruning: LLM compression of old turns into Summary nodes
  (`agent-kg prune`)
- Point-in-time temporal snapshots (`agent-kg snapshot`)
- MCP server exposing the full pipeline as structured tools (`agent-kg mcp`)
- Optional NLP pipeline: spaCy-backed topic, entity, and preference extraction
- Optional LLM summarizer backend via Anthropic API

[Unreleased]: https://github.com/Flux-Frontiers/agent_kg/compare/v0.5.1...HEAD
[0.5.1]: https://github.com/Flux-Frontiers/agent_kg/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/Flux-Frontiers/agent_kg/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/Flux-Frontiers/agent_kg/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/Flux-Frontiers/agent_kg/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Flux-Frontiers/agent_kg/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Flux-Frontiers/agent_kg/releases/tag/v0.1.0
