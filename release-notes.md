# Release Notes -- v0.19.0

> Released: 2026-12-26

AgentKG 0.19.0 ships the `agentkg` plugin for Codex as well as Claude Code,
so both clients can read the same conversation store as the same person. The
MCP server also stops failing in projects that have no store.

## What changed

**The plugin installs in Codex.** Codex passes an MCP server only the
environment variables its plugin names. The plugin names `AGENTKG_REPO`,
`AGENTKG_PERSON`, `AGENTKG_SESSION` and `AGENTKG_PROFILE_ROOT`, so the server
uses the profile you set instead of falling back to `default`. Install it with
`codex plugin marketplace add Flux-Frontiers/KGRAG` and
`codex plugin add agentkg@flux-frontiers`. The auto-ingest hooks still cover
Claude Code only. The plugin does not pass the summarizer's `SYNTH_*` settings
or any API key, so `prune` under Codex may fall back to its extractive summary.

**The server starts without a store.** In 0.18.0 the server exited in a
project with no `.agentkg/graph.sqlite`, and the client showed it as failed.
It now starts, creates nothing, and returns the reason from each tool call. If
`AGENTKG_REPO` names a repository that has a store, the server answers from
that one.

**Dependencies.** AgentKG requires kgmodule-utils 0.40.0, which generates the
Codex files.

## Upgrading

Upgrade the global tool with `uv tool upgrade agent-kg --reinstall` (or
`pip install -U agent-kg` for library use). Existing stores need no migration.

---

_Full changelog: [CHANGELOG.md](CHANGELOG.md)_
