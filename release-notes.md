# Release Notes -- v0.16.0

> Released: 2026-12-02

This release finishes the transcript event layer. `agentkg outcomes --rules`
shows corrections that resemble a rule you had already written down, and
ingest stops labeling assistant turns with an intent.

## What changed

**Rule recurrence.** `agentkg outcomes --rules` adds a section to the
report. It finds the memory notes, `CLAUDE.md` and `AGENTS.md` files that
your sessions edited, splits them into rules, and lists later corrections
whose wording is close to one of them (cosine 0.75 or more). A rule is
compared only with corrections from the repos whose sessions wrote it;
`~/.claude/CLAUDE.md` is compared with every repo. The matches are
candidates to read, because a shared subject also scores high. Embeddings
are computed in memory when the report runs, so stores stay read-only and
searches are unchanged.

**Cleaner ingest.** Assistant turns no longer get an intent node; assistant
prose was being filed as corrections. Turn text is now stored without the
harness's own blocks (`system-reminder`, `ide_selection` and the like),
while your own angle-bracket text, pasted content and line breaks are kept.

**CI.** The CI workflow's token is now read-only.

## Upgrading

Nothing to migrate. Existing turn and intent nodes are left as they are;
only new turns use the new rules. `--rules` loads the embedding model, so
it takes a few seconds longer than the plain report.

---

_Full changelog: [CHANGELOG.md](CHANGELOG.md)_
