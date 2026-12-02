# Release Notes -- v0.15.1

> Released: 2026-12-01

This patch fixes two bugs. `agentkg install-hooks --claude` and `--global` no longer remove hooks that other tools put in `settings.json`. Corrections phrased as commands are now counted as corrections.

## What changed

**The hook installer keeps other tools' hooks.** With `--force`, the installer used to replace the whole hook list on `UserPromptSubmit`, `Stop` and `PreCompact` with its own, so any other hook on those events was deleted. Without `--force`, it skipped any of those events that already had another tool's hook, so agentkg was never wired there. It now removes only its own entries, keeps everything else, and adds its own.

**Corrections phrased as commands are classified as corrections.** With the spaCy model installed, a turn such as "no, that's wrong, use the other config file" was read as an imperative and filed as a request, so `agentkg outcomes` undercounted corrections. The correction patterns now run before spaCy, as they already did when the model is absent.

## Upgrading

Upgrade the package, then run `agentkg install-hooks --global --force` (or `--claude --force`) to rewire safely. If an earlier `--force` run removed one of your hooks, add it back by hand; this release does not restore it. To relabel prompts imported under 0.15.0, run `agentkg import-transcripts ~/.claude/projects --force`.

---

_Full changelog: [CHANGELOG.md](CHANGELOG.md)_
