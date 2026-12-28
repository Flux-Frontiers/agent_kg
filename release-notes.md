# Release Notes -- v0.20.0

> Released: 2026-12-27

AgentKG 0.20.0 records Codex sessions the way it already records Claude Code
sessions, so one store holds the history of both clients.

## What changed

**Codex sessions are imported.** `agentkg import-transcripts ~/.codex/sessions`
reads each session's prompts, commands, file changes, failures, interruptions
and compactions into the same nodes that Claude Code sessions use, and
`agentkg outcomes` counts both together. Each session records which client it
came from. Work done by a Codex subagent is stored under the call that started
it. As before, no tool input or output text is stored. Codex records tokens but
no cost, and its compressed archived sessions are not read.

**The hooks install in Codex.** `agentkg install-hooks --codex` adds the three
auto-ingest hooks to `~/.codex/hooks.json` and keeps other tools' hooks. Codex
asks you to trust a new or changed hook before it runs it.

**Codex sessions no longer import empty.** The Stop hook used to file a Codex
session under its file name with no prompts or events, and it never counted
Codex prompts, so its regular pruning did not run. Hooks and imports also find
a Codex session's repository from the folder it started in.

## Upgrading

Upgrade the global tool with `uv tool upgrade agent-kg --reinstall` (or
`pip install -U agent-kg` for library use). Then replace the deployed hook
scripts with `agentkg install-hooks --global --force`. Both clients run the
same scripts. If you use only Codex, run `agentkg install-hooks --codex --force`
instead.

Stores need no migration. Sessions imported before are read once more, to
record their client. Empty session nodes left by the old hook, with ids that
start with `session:rollout-`, stay in the store and are harmless.

---

_Full changelog: [CHANGELOG.md](CHANGELOG.md)_
