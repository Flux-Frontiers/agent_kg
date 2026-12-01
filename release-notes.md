# Release Notes -- v0.15.0

> Released: 2026-12-01

AgentKG can now record what happened in your Claude Code sessions as well as
what was said. `agentkg import-transcripts` reads the transcripts Claude Code
keeps under `~/.claude/projects` into a new event layer, and `agentkg
outcomes` reports on it: which tools fail, where permission prompts interrupt
the work, what you correct, and what each session cost.

## What changed

**An event layer from transcripts.** Three new node kinds hold it. A
`session` node carries the title, branch, cost, lines changed, models and
linked pull requests. A `prompt` node holds each human prompt with its intent.
An `event` node records a tool call (with its status, error kind, exit code
and any permission denial), an interrupt, a compaction, an API error or a
hook timeout. `PART_OF` edges join them. Tool inputs and outputs are never
stored: a Bash call keeps only the names of the programs it ran, and a Read
or Edit keeps its repo-relative path. Ids come from the transcript, so
importing again changes nothing, and each transcript goes to the store of
the repository it was recorded in. Prune never touches the new kinds,
nothing embeds them, and the graph views leave them out.

**A report on it.** `agentkg outcomes` prints Markdown in six sections:
sessions, tool failures, permission denials, likely corrections with what
failed just before them, cost per repo, line and prompt, and friction. Repeat
`--repo` to combine stores and use `--since` to limit the range. Stores are
opened read-only.

**The Stop hook keeps it current.** After each response, the Stop hook
imports its own session's transcript in the background and logs the result
to `~/.agentkg/hook_state/hook.log`. An unchanged transcript is skipped.

**Hooks reply with JSON only.** The Stop and PreCompact hooks no longer let
`agentkg snapshot` print its summary into the reply that Claude Code reads.

**Also:** an Art Techno logo, README images that show on PyPI, and a lock on
kgmodule-utils 0.33.0.

## Upgrading

A store that holds the new node kinds cannot be read by agent_kg 0.14.x or
earlier, so upgrade every install that reads a store (the global tool, a
running MCP server, and kgrag) before importing. To bring in sessions that
already exist, run `agentkg import-transcripts ~/.claude/projects` once.
Then run `agentkg install-hooks --force` to deploy the updated hooks. Claude
Code deletes transcripts after 30 days unless `cleanupPeriodDays` is raised in
`~/.claude/settings.json`.

---

_Full changelog: [CHANGELOG.md](CHANGELOG.md)_
