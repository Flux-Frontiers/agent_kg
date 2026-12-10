# Release Notes -- v0.17.0

> Released: 2026-12-10

AgentKG 0.17.0 keeps the kg_utils contract, so kg-rag can serve a
conversation graph through its generic adapter, and `AgentKG` can share an
embedding model the caller already holds. The old result keys stay.

## What changed

**`query()` and `pack()` return a `NodeList`.** Both still return a list of
dicts; the list is now a `kg_utils.contract.NodeList`, whose `.nodes` is the
list itself. Each result gains `id`, `name`, `docstring`, `module_path` and
`relevance` beside the old keys, and each `pack()` result a `snippet` with
no line span. Both methods take `min_score`, which drops results scoring
below it.

**`AgentKG` takes `embedder=`.** Given a `kg_utils.embedder.Embedder`, the
store embeds with it and loads no model of its own. The vectors are the same
normalized ones. Without one, nothing changes.

**Docs.** The README and cheatsheet gain a Python API passage, and both now
name the embedding model the code uses, `BAAI/bge-small-en-v1.5`.

**Dependencies.** AgentKG requires kgmodule-utils 0.35.0 and caps
sentence-transformers below 6, as kgmodule-utils does. The lock carries
filelock 4.4.2, which closes 30 security alerts.

## Upgrading

No migration is needed; existing stores and hooks work as they are.

---

_Full changelog: [CHANGELOG.md](CHANGELOG.md)_
