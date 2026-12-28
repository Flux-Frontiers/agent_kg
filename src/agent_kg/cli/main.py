# Copyright (c) 2026 Eric G. Suchanek, PhD. All rights reserved.
# SPDX-License-Identifier: Elastic-2.0

"""agent_kg CLI — command-line interface for AgentKG.

Commands:
  init          — Download embedding model and create profile directory (run first)
  install-hooks — Install pre-commit hook and/or Claude Code and Codex auto-ingest hooks
  ingest   — Add a turn to the conversation graph
  query    — Semantic search over the graph
  pack     — Extract context snippets
  assemble — Assemble full context block
  prune    — Run KG Context Pruning
  stats    — Show graph statistics
  analyze  — Full Markdown analysis report
  sessions — List all sessions
  snapshot — Capture a snapshot
  import-transcripts -- Import Claude Code and Codex transcripts as an event layer
  outcomes -- Report tool failures, denials, corrections, cost and friction
  onboard      — Run the UserProfile onboarding interview
  profile      — Show the UserProfile
  profile-set  — Update identity fields / add profile nodes
  profile-remove — Remove specific nodes or wipe categories
  wipe         — Erase local conversation graph and/or global user profile
  viz      — Visualize agent and/or profile trees (terminal or browser)
"""

from __future__ import annotations

import getpass
import os
from datetime import UTC, datetime
from pathlib import Path

import click
from click.core import ParameterSource
from kg_utils.embed import DEFAULT_MODEL as _DEFAULT_EMBED_MODEL
from kg_utils.mcp import add_mcp_command

from agent_kg.graph import AgentKG

# Default to the OS login name so --person is never required on a single-user machine.
_DEFAULT_PERSON = getpass.getuser()

_PERSON_HELP = (
    "Person ID — global profile at <profile root>/<person>/; the root is"
    " $AGENTKG_PROFILE_ROOT, else ~/.kgrag/profiles."
    f" Defaults to your OS username ({_DEFAULT_PERSON})."
)


def _resolve_kg(repo: str, person_id: str, session_id: str | None) -> AgentKG:
    return AgentKG(repo_path=repo, person_id=person_id, session_id=session_id or None)


@click.group()
@click.version_option()
def cli() -> None:
    """AgentKG — conversational memory as a knowledge graph."""


@cli.command()
@click.argument("text")
@click.option(
    "--role",
    "-r",
    default="user",
    show_default=True,
    type=click.Choice(["user", "assistant"]),
    help="Turn role.",
)
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
@click.option("--session", default=None, help="Session UUID to resume.")
@click.option(
    "--no-embed",
    is_flag=True,
    help=(
        "Skip embedding for this turn — the node is stored but not semantically "
        "searchable until `agentkg reindex` (or a consolidation pass) backfills it. "
        "Intended for bulk import; not used by the hooks."
    ),
)
def ingest(
    text: str, role: str, repo: str, person: str, session: str | None, no_embed: bool
) -> None:
    """Add a turn to the conversation graph."""
    kg = _resolve_kg(repo, person, session)
    result = kg.ingest(text=text, role=role, embed=not no_embed)
    if result.skipped:
        if result.skip_reason == "duplicate":
            click.echo("Turn skipped (identical turn already ingested moments ago).")
        else:
            click.echo("Turn skipped (slash command, empty, or system-only content).")
        kg.close()
        return
    click.echo(f"Ingested turn #{kg.session.turn_count - 1} (role={role})")
    click.echo(f"  Topics: {[t.label for t in result.topic_nodes]}")
    click.echo(f"  Entities: {[e.label for e in result.entity_nodes]}")
    click.echo(f"  Tasks created: {len(result.task_nodes)}")
    click.echo(f"  Profile updates: {len(result.profile_updates)}")
    kg.close()


@cli.command()
@click.argument("query_text")
@click.option("--k", "-k", default=8, show_default=True, help="Number of results.")
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
@click.option(
    "--include-profile",
    is_flag=True,
    help="Also search profile nodes (preferences, commitments, expertise, style).",
)
def query(query_text: str, k: int, repo: str, person: str, include_profile: bool) -> None:
    """Semantic search over the conversation graph.

    Use --include-profile to also search the global UserProfile (preferences,
    commitments, expertise, style).  Profile hits are ranked by keyword overlap
    and labelled with [preference], [commitment], etc.
    """
    kg = _resolve_kg(repo, person, None)
    hits = kg.query(query_text, k=k)

    if include_profile:
        profile_hits = kg.profile.search(query_text, k=k)
        # Merge and re-sort by score; deduplicate by node_id
        seen: set[str] = {h["node_id"] for h in hits}
        for ph in profile_hits:
            if ph["node_id"] not in seen:
                hits.append(ph)
                seen.add(ph["node_id"])
        hits.sort(key=lambda h: h.get("score", 0.0), reverse=True)
        hits = hits[:k]

    if not hits:
        click.echo("No results found.")
        kg.close()
        return
    for i, h in enumerate(hits, 1):
        score = h.get("score", 0.0)
        kind = h.get("kind", "?")
        source = h.get("source", "")
        source_tag = f" [{source}]" if source == "profile" else ""
        text = h.get("text", "")[:120]
        click.echo(f"{i:2}. [{kind}]{source_tag} (score={score:.3f}) {text}")
    kg.close()


@cli.command()
@click.argument("query_text")
@click.option("--budget", "-b", default=4000, show_default=True, help="Token budget.")
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
@click.option("--session", default=None, help="Session UUID.")
def assemble(query_text: str, budget: int, repo: str, person: str, session: str | None) -> None:
    """Assemble a token-budgeted context block from the graph."""
    kg = _resolve_kg(repo, person, session)
    ctx = kg.assemble_context(query_text, budget=budget)
    if not ctx:
        click.echo("_No relevant context found._", err=True)
    else:
        click.echo(ctx)
    kg.close()


@cli.command()
@click.option(
    "--window", "-w", default=20, show_default=True, help="Keep N most-recent turns verbatim."
)
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
@click.option("--session", default=None, help="Session UUID.")
@click.option(
    "--force",
    is_flag=True,
    help="Skip the readiness check and prune even if turns are in the current session.",
)
def prune_cmd(window: int, repo: str, person: str, session: str | None, force: bool) -> None:
    """Run KG Context Pruning — compress old turns into Summary nodes.

    By default, only turns from completed (closed) sessions are eligible for
    pruning — these are called "cold turns".  If all your turns are in the
    current session, use --force to prune anyway.
    """
    kg = _resolve_kg(repo, person, session)
    if not force and not kg.should_prune():
        all_turns = kg._store.get_all_turns()
        cold_count = max(0, len(all_turns) - window)
        click.echo(
            f"Not enough cold turns to prune yet "
            f"({cold_count} cold, need {3 * 2} minimum from completed sessions).\n"
            "Use --force to prune the current session anyway, "
            "or --window to reduce the hot window."
        )
        kg.close()
        return
    report = kg.prune(window=window, session_id=session or None)
    click.echo(f"Pruning pass {report.pruning_pass} complete.")
    click.echo(f"  Summaries created: {report.summaries_created}")
    click.echo(f"  Turns pruned: {report.turns_pruned}")
    click.echo(f"  Nodes removed: {report.nodes_removed}")
    click.echo(f"  Token savings ~{report.token_savings_approx}")
    kg.close()


# Register prune under the name 'prune'
cli.add_command(prune_cmd, name="prune")


@cli.command()
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
@click.option(
    "--check",
    is_flag=True,
    help="Report drift and exit non-zero if any node is missing; write nothing.",
)
def reindex(repo: str, person: str, check: bool) -> None:
    """Backfill embeddings for nodes missing from the vector index.

    SQLite is the source of truth; the vector index is derived. They drift
    apart whenever nodes are ingested with ``--no-embed`` or while the
    embedding model is unavailable, because nothing backfills afterwards.
    This reconciles the two. It is idempotent and cheap when already in sync.
    """
    kg = _resolve_kg(repo, person, None)
    store = kg.index
    missing = store.missing_embedding_ids()
    total = store.stats().get("node_count", 0)

    if check:
        if missing:
            pct = len(missing) / total * 100 if total else 0
            click.echo(f"{len(missing)} of {total} nodes missing embeddings ({pct:.0f}%)")
            kg.close()
            raise SystemExit(1)
        click.echo(f"In sync — all {total} nodes embedded.")
        kg.close()
        return

    if not missing:
        click.echo(f"In sync — all {total} nodes embedded. Nothing to do.")
        kg.close()
        return

    click.echo(f"Reindexing {len(missing)} of {total} nodes …")
    result = store.reindex(progress=True)
    click.echo(f"  embedded: {result['embedded']}")
    if result["failed"]:
        click.echo(f"  failed:   {result['failed']}")
    kg.close()
    if result["failed"]:
        raise SystemExit(1)


@cli.command()
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
def stats(repo: str, person: str) -> None:
    """Show graph statistics."""
    kg = _resolve_kg(repo, person, None)
    s = kg.stats()
    click.echo(f"AgentKG: {repo}")
    click.echo(f"  Nodes:     {s['nodes']['total']}")
    click.echo(f"  Edges:     {s['edges']['total']}")
    click.echo(f"  Session:   {s['session_id'][:8]}...")
    click.echo(f"  Turns:     {s['turn_count']}")
    click.echo(f"  Sessions:  {s['session_count']}")
    for title, counts in (
        ("By kind:", s["nodes"]["by_kind"]),
        ("By relation:", s["edges"]["by_rel"]),
    ):
        if counts:
            click.echo(f"  {title}")
            for name, count in sorted(counts.items()):
                click.echo(f"    {name:15} {count}")
    kg.close()


@cli.command("import-transcripts")
@click.argument("paths", nargs=-1, required=True, type=click.Path(exists=True))
@click.option(
    "--repo",
    "-p",
    default=None,
    help="Import into this repo's store instead of the one each transcript records.",
)
@click.option("--force", is_flag=True, help="Read transcripts the store already holds.")
def import_transcripts(paths: tuple[str, ...], repo: str | None, force: bool) -> None:
    """Import Claude Code and Codex transcripts as session, prompt and event nodes.

    Each PATH is a session transcript or a directory searched for them, such as
    ``~/.claude/projects`` or ``~/.codex/sessions``. A transcript goes to the
    store of the repository it was recorded in, and only if that store exists.
    """
    from collections import Counter  # noqa: PLC0415

    from agent_kg import importer, transcript  # noqa: PLC0415

    stores: dict[Path, importer.AgentKGStore] = {}
    pending: list[tuple[transcript.SessionFacts, Path]] = []
    unrouted: list[str] = []
    problems: Counter[str] = Counter()
    skipped = 0
    try:
        for path in (f for p in paths for f in transcript.iter_transcripts(p)):
            store_dir = importer.route(importer.first_cwd(path), repo)
            if store_dir is None:
                unrouted.append(str(path))
                continue
            store = stores.get(store_dir) or stores.setdefault(
                store_dir, importer.open_store(store_dir)
            )
            mark = importer.watermark(transcript.transcript_size(path))
            if not force and importer.is_current(store, transcript.session_id(path), mark):
                skipped += 1
                continue
            facts = transcript.read_session(path)
            problems.update(facts.problems)
            pending.append((facts, store_dir))

        # Oldest first, so an original session owns the history a fork copies.
        pending.sort(key=lambda item: item[0].first_ts or datetime.max.replace(tzinfo=UTC))
        per_store: Counter[Path] = Counter()
        prompts = events = 0
        for facts, store_dir in pending:
            result = importer.import_session(facts, stores[store_dir], str(store_dir.parent))
            per_store[store_dir] += 1
            prompts += result.prompts
            events += result.events
    finally:
        for store in stores.values():
            store.close()

    click.echo(
        f"Imported {len(pending)} sessions ({prompts} prompts, {events} events);"
        f" {skipped} already current; {len(unrouted)} with no store."
    )
    for store_dir, count in sorted(per_store.items()):
        click.echo(f"  {count:4}  {store_dir.parent}")
    if unrouted:
        click.echo("No store for:")
        for path in unrouted:
            click.echo(f"  {path}")
    if problems:
        click.echo("Unreadable records: " + ", ".join(f"{k}={v}" for k, v in problems.items()))


@cli.command()
@click.option(
    "--repo",
    "-p",
    "repos",
    multiple=True,
    default=(".",),
    show_default=True,
    help="Repo whose store to read; repeat for several.",
)
@click.option(
    "--since",
    default=None,
    help="Only sessions active on or after this date (YYYY-MM-DD).",
)
@click.option("--limit", default=15, show_default=True, help="Rows in each ranked list.")
@click.option(
    "--rules",
    is_flag=True,
    help="Add rule recurrence: corrections that resemble a memory note, CLAUDE.md"
    " or AGENTS.md rule written earlier. Loads the embedding model.",
)
def outcomes(repos: tuple[str, ...], since: str | None, limit: int, rules: bool) -> None:
    """Report tool failures, denials, corrections, cost and friction.

    Reads the session, prompt and event nodes that ``import-transcripts``
    writes, and prints Markdown. Stores are opened read-only.
    """
    from agent_kg.outcomes import outcomes_report, rules_report  # noqa: PLC0415

    if since is not None:
        try:
            datetime.fromisoformat(since)
        except ValueError as exc:
            raise click.BadParameter(f"not an ISO date: {since}", param_hint="--since") from exc
    paths = []
    for repo in repos:
        path = Path(repo).expanduser().resolve() / ".agentkg" / "graph.sqlite"
        if not path.is_file():
            raise click.BadParameter(f"no AgentKG store at {path}", param_hint="--repo")
        paths.append(path)
    click.echo(outcomes_report(paths, since=since, limit=limit), nl=False)
    if rules:
        from kg_utils.embed import DEFAULT_MODEL  # noqa: PLC0415

        from agent_kg.store import _load_sentence_transformer  # noqa: PLC0415

        model = _load_sentence_transformer(DEFAULT_MODEL)
        click.echo("")
        click.echo(
            rules_report(
                paths,
                lambda texts: model.encode(texts, normalize_embeddings=True),
                since=since,
                limit=limit,
            ),
            nl=False,
        )


@cli.command()
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
def analyze(repo: str, person: str) -> None:
    """Print a full Markdown analysis report."""
    kg = _resolve_kg(repo, person, None)
    click.echo(kg.analyze())
    kg.close()


@cli.command()
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
def sessions(repo: str, person: str) -> None:
    """List all sessions for this repo."""
    kg = _resolve_kg(repo, person, None)
    all_sessions = kg._store.list_sessions()
    if not all_sessions:
        click.echo("No sessions found.")
        kg.close()
        return
    click.echo(f"{'ID':10} {'Start':20} {'Turns':6} {'Prune':6}")
    click.echo("-" * 50)
    for s in all_sessions:
        sid = s["id"][:8] + "..."
        start = s.get("start_time", "")[:19]
        tc = s.get("turn_count", 0)
        pp = s.get("pruning_passes", 0)
        click.echo(f"{sid:10} {start:20} {tc:6} {pp:6}")
    kg.close()


@cli.command()
@click.argument("version", metavar="VERSION", default="", required=False)
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
@click.option("--label", "-l", default=None, help="Human-readable snapshot label.")
@click.option(
    "--subject",
    default="",
    type=str,
    help="What was measured, e.g. 'repo:agent-kg' or 'person:eric'.",
)
def snapshot(repo: str, person: str, label: str | None, version: str, subject: str) -> None:
    """Capture a point-in-time snapshot.

    Pass VERSION as the release tag when snapshotting a repo release; omit it
    for a conversation graph, which has no tag, and get a UTC timestamp
    instead. The tag becomes the snapshot's key.
    """
    kg = _resolve_kg(repo, person, None)
    # An explicit VERSION is a release tag and becomes the key. An
    # auto-detected one is the measuring tool's version and must not be.
    snap = kg.snapshot(label=label, key=version or "", subject=subject)
    click.echo(f"Snapshot captured: {snap.key}")
    click.echo(f"  Timestamp: {snap.timestamp}")
    click.echo(f"  Nodes: {snap.metrics['total_nodes']}, Edges: {snap.metrics['total_edges']}")
    click.echo(
        f"  Turns: {snap.metrics.get('turn_count', 0)}, "
        f"Summaries: {snap.metrics.get('summary_count', 0)}"
    )
    kg.close()


@cli.command()
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
@click.option("--update", is_flag=True, help="Run in update mode (re-run to refine preferences).")
@click.option("--skip-optional", is_flag=True, help="Skip the optional Personal phase.")
def onboard(repo: str, person: str, update: bool, skip_optional: bool) -> None:
    """Run the structured UserProfile onboarding interview."""
    kg = _resolve_kg(repo, person, None)
    from agent_kg.onboard import run_onboard_interview

    run_onboard_interview(
        profile=kg.profile,
        skip_optional=skip_optional,
    )
    kg.close()


@cli.command()
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
def profile(repo: str, person: str) -> None:
    """Show the UserProfile for this person."""
    kg = _resolve_kg(repo, person, None)
    click.echo(kg.profile.render_markdown())
    kg.close()


@cli.command("profile-set")
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
@click.option("--name", default=None, help="Full name.")
@click.option("--email", default=None, help="Email address.")
@click.option("--phone", default=None, help="Phone number.")
@click.option("--address", default=None, help="Home / mailing address.")
@click.option("--birth-date", "birth_date", default=None, help="Birth date (YYYY-MM-DD).")
@click.option("--gender", default=None, help="Gender.")
@click.option(
    "--cognitive-score",
    "cognitive_score",
    type=int,
    default=None,
    help="Cognitive clarity score 0-100.",
)
@click.option(
    "--delta-year",
    "delta_year",
    type=int,
    default=None,
    help="Year offset from birth for diary entry timestamps (0-150).",
)
@click.option(
    "--education",
    "education_entries",
    multiple=True,
    help="Add an education entry (repeatable). E.g. --education 'PhD CS, MIT, 1998'.",
)
@click.option("--preference", "preferences", multiple=True, help="Add a preference (repeatable).")
@click.option(
    "--commitment",
    "commitments",
    multiple=True,
    help="Add a standing rule/commitment (repeatable).",
)
@click.option(
    "--expertise", "expertise_entries", multiple=True, help="Add an expertise (repeatable)."
)
@click.option("--interest", "interests", multiple=True, help="Add an interest (repeatable).")
@click.option("--style", "styles", multiple=True, help="Add a style note (repeatable).")
def profile_set(
    repo: str,
    person: str,
    name: str | None,
    email: str | None,
    phone: str | None,
    address: str | None,
    birth_date: str | None,
    gender: str | None,
    cognitive_score: int | None,
    delta_year: int | None,
    education_entries: tuple[str, ...],
    preferences: tuple[str, ...],
    commitments: tuple[str, ...],
    expertise_entries: tuple[str, ...],
    interests: tuple[str, ...],
    styles: tuple[str, ...],
) -> None:
    """Update identity fields and/or add knowledge-graph profile nodes.

    Only the options you pass are written — unspecified fields are unchanged.
    Node options (--preference, --commitment, etc.) are all repeatable.

    Examples::

        agentkg profile-set --name "Alice Smith" --email alice@example.com
        agentkg profile-set --commitment "always write pytest tests for new code"
        agentkg profile-set --preference "concise responses" --style ":param: docstrings"
        agentkg profile-set --education "BSc Physics, Oxford, 1990" \\
                              --education "PhD CS, MIT, 1995"
    """
    from agent_kg.schema import NodeKind

    kg = _resolve_kg(repo, person, None)

    # Update identity fields (only non-None)
    has_identity = any(
        v is not None
        for v in (name, email, phone, address, birth_date, gender, cognitive_score, delta_year)
    )
    if has_identity:
        updated = kg.profile.set_identity(
            name=name,
            email=email,
            phone=phone,
            address=address,
            birth_date=birth_date,
            gender=gender,
            cognitive_score=cognitive_score,
            delta_year=delta_year,
        )
        click.echo("Identity updated:")
        for k, v in updated.items():
            if v not in ("", 0, None) or k in ("cognitive_score", "delta_year"):
                click.echo(f"  {k}: {v}")

    # Knowledge-graph profile nodes
    node_groups = [
        (NodeKind.EDUCATION, education_entries, "Education"),
        (NodeKind.PREFERENCE, preferences, "Preference"),
        (NodeKind.COMMITMENT, commitments, "Commitment"),
        (NodeKind.EXPERTISE, expertise_entries, "Expertise"),
        (NodeKind.INTEREST, interests, "Interest"),
        (NodeKind.STYLE, styles, "Style"),
    ]
    any_nodes = False
    for kind, entries, label in node_groups:
        for entry in entries:
            kg.profile.upsert(kind=kind, label=entry[:120], text=entry)
            click.echo(f"{label} added: {entry}")
            any_nodes = True

    if not has_identity and not any_nodes:
        click.echo("Nothing to update — pass at least one option. Use --help for options.")

    kg.close()


@cli.command("profile-remove")
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
@click.option(
    "--preference", "preferences", multiple=True, help="Remove a preference by label (repeatable)."
)
@click.option(
    "--commitment", "commitments", multiple=True, help="Remove a commitment by label (repeatable)."
)
@click.option(
    "--expertise",
    "expertise_entries",
    multiple=True,
    help="Remove an expertise by label (repeatable).",
)
@click.option(
    "--interest", "interests", multiple=True, help="Remove an interest by label (repeatable)."
)
@click.option("--style", "styles", multiple=True, help="Remove a style note by label (repeatable).")
@click.option(
    "--education",
    "education_entries",
    multiple=True,
    help="Remove an education entry by label (repeatable).",
)
@click.option("--clear-preferences", is_flag=True, help="Wipe all preferences.")
@click.option("--clear-commitments", is_flag=True, help="Wipe all commitments.")
@click.option("--clear-expertise", is_flag=True, help="Wipe all expertise nodes.")
@click.option("--clear-interests", is_flag=True, help="Wipe all interests.")
@click.option("--clear-styles", is_flag=True, help="Wipe all style notes.")
@click.option("--clear-education", is_flag=True, help="Wipe all education entries.")
@click.option("--clear-all", is_flag=True, help="Wipe every profile node (identity is preserved).")
def profile_remove(
    repo: str,
    person: str,
    preferences: tuple[str, ...],
    commitments: tuple[str, ...],
    expertise_entries: tuple[str, ...],
    interests: tuple[str, ...],
    styles: tuple[str, ...],
    education_entries: tuple[str, ...],
    clear_preferences: bool,
    clear_commitments: bool,
    clear_expertise: bool,
    clear_interests: bool,
    clear_styles: bool,
    clear_education: bool,
    clear_all: bool,
) -> None:
    """Remove specific profile nodes or wipe entire categories.

    Examples::

        agentkg profile-remove --commitment "always write pytest tests for new code"
        agentkg profile-remove --clear-preferences
        agentkg profile-remove --clear-all
    """
    from agent_kg.schema import NodeKind

    kg = _resolve_kg(repo, person, None)
    did_something = False

    # Wipe entire categories
    clear_map = [
        (clear_all or clear_preferences, NodeKind.PREFERENCE, "preferences"),
        (clear_all or clear_commitments, NodeKind.COMMITMENT, "commitments"),
        (clear_all or clear_expertise, NodeKind.EXPERTISE, "expertise"),
        (clear_all or clear_interests, NodeKind.INTEREST, "interests"),
        (clear_all or clear_styles, NodeKind.STYLE, "styles"),
        (clear_all or clear_education, NodeKind.EDUCATION, "education"),
    ]
    for flag, kind, label in clear_map:
        if flag:
            n = kg.profile.clear_kind(kind)
            click.echo(f"Cleared {n} {label}.")
            did_something = True

    # Remove specific nodes by label
    node_groups = [
        (NodeKind.PREFERENCE, preferences, "Preference"),
        (NodeKind.COMMITMENT, commitments, "Commitment"),
        (NodeKind.EXPERTISE, expertise_entries, "Expertise"),
        (NodeKind.INTEREST, interests, "Interest"),
        (NodeKind.STYLE, styles, "Style"),
        (NodeKind.EDUCATION, education_entries, "Education"),
    ]
    for kind, entries, label in node_groups:
        for entry in entries:
            found = kg.profile.delete(kind=kind, label=entry)
            if found:
                click.echo(f"{label} removed: {entry}")
            else:
                click.echo(f"{label} not found: {entry}")
            did_something = True

    if not did_something:
        click.echo("Nothing to remove — pass at least one option. Use --help for options.")

    kg.close()


# Directory where hook scripts are deployed on the user's machine.
_HOOKS_DEPLOY_DIR = Path.home() / ".agentkg" / "hooks"

# Scripts bundled inside the package (src/agent_kg/hooks/). The resolver is a
# helper the three hooks invoke, not a hook itself, but it deploys alongside
# them because they locate it relative to their own directory.
_HOOK_SCRIPTS = [
    "agent_kg_user_prompt_hook.sh",
    "agent_kg_stop_hook.sh",
    "agent_kg_precompact_hook.sh",
    "resolve_repo_root.py",
]


def _hooks_entry(script_name: str, timeout: int | None = None) -> dict:
    """Build a Claude Code hook entry pointing to a deployed script."""
    entry: dict = {"type": "command", "command": str(_HOOKS_DEPLOY_DIR / script_name)}
    if timeout is not None:
        entry["timeout"] = timeout
    return entry


def _claude_hooks(deploy_dir: Path) -> dict:
    """Return the Claude Code hooks block pointing to deployed scripts."""
    return {
        "UserPromptSubmit": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": str(deploy_dir / "agent_kg_user_prompt_hook.sh"),
                        "timeout": 30,
                    }
                ]
            }
        ],
        "Stop": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": str(deploy_dir / "agent_kg_stop_hook.sh"),
                        "timeout": 30,
                    }
                ]
            }
        ],
        "PreCompact": [
            {
                "hooks": [
                    {
                        "type": "command",
                        "command": str(deploy_dir / "agent_kg_precompact_hook.sh"),
                        "timeout": 60,
                    }
                ]
            }
        ],
    }


_PRE_COMMIT_HOOK = """\
#!/usr/bin/env bash
# AgentKG pre-commit hook — runs quality checks first, then rebuilds the
# CodeKG + DocKG indices and captures metrics snapshots.
# Installed by: agentkg install-hooks
# Skip with: AGENTKG_SKIP_SNAPSHOT=1 git commit ...
#
# Order matters, and it is deliberately checks-then-index:
#
#   * `pre-commit run` stashes unstaged changes and restores them afterwards.
#     Rebuilding the indices before that ran meant a build's freshly-rewritten
#     snapshots/manifest.json landed inside the stash window, where the restore
#     could fail with "patch does not apply" and abort the commit outright — or,
#     worse, let a staged deletion of a tracked snapshot slip into the commit.
#     Building afterwards keeps KG artifacts entirely outside that window.
#   * This hook rebuilds two indices. There is no reason to pay for either on a
#     commit that ruff/ty/pytest is about to reject.
#
# Snapshots are opt-in and OFF by default (2026-08-18):
#
#   AGENTKG_SNAPSHOT=1 git commit ...        opt in to a per-commit snapshot
#   AGENTKG_SKIP_SNAPSHOT=1 git commit ...   force snapshots off (wins)
#
# AGENTKG_SKIP_SNAPSHOT no longer skips the quality checks. It used to
# short-circuit the whole hook, so a variable named "skip snapshot" also
# silently skipped ruff, ty and pytest. It now gates only what it names.
#
# A per-commit snapshot records `git write-tree` and is then staged into that
# same commit, so the recorded hash can never equal the tree it names — an
# audit of 605 fleet snapshots found only 63 (10.4%) keyed to a real commit
# tree. The fix is to snapshot at release, keyed on the tag; until that lands
# this hook runs quality checks only.
# See kgrag_priv/docs/SNAPSHOT_STRATEGY.md.
set -euo pipefail

REPO_ROOT="$(git rev-parse --show-toplevel)"

cd "$REPO_ROOT"

# Quality checks first (ruff, ty, pytest, detect-secrets, ...). Delegates to
# .pre-commit-config.yaml so quality checks stay in one place. A hook that
# rewrites files also exits non-zero here, so we never index a tree that is
# about to be reformatted.
PRECOMMIT="$REPO_ROOT/.venv/bin/pre-commit"
if [ -x "$PRECOMMIT" ]; then
    "$PRECOMMIT" run || exit 1
elif command -v pre-commit &>/dev/null; then
    pre-commit run || exit 1
fi

# ---------------------------------------------------------------------------
# Opt-in index rebuild + snapshots. Everything below is skipped unless
# AGENTKG_SNAPSHOT=1 is set, and is skipped regardless if
# AGENTKG_SKIP_SNAPSHOT=1.
# ---------------------------------------------------------------------------
[ "${AGENTKG_SNAPSHOT:-0}" = "1" ] || exit 0
[ "${AGENTKG_SKIP_SNAPSHOT:-0}" = "1" ] && exit 0

# Captured after the checks so nothing further modifies the working tree. Note
# the caveat above: this still cannot match the committed tree, because the
# `git add` calls below change the index after this point.
TREE_HASH=$(git write-tree)
BRANCH=$(git rev-parse --abbrev-ref HEAD)

# Rebuild PyCodeKG index if pycodekg is available.
if command -v pycodekg &>/dev/null || [ -x "$REPO_ROOT/.venv/bin/pycodekg" ]; then
    PYCODEKG="${REPO_ROOT}/.venv/bin/pycodekg"
    [ -x "$PYCODEKG" ] || PYCODEKG="pycodekg"
    "$PYCODEKG" build --repo "$REPO_ROOT" || exit 1
    "$PYCODEKG" snapshot save \\
        --repo "$REPO_ROOT" \\
        --tree-hash "$TREE_HASH" \\
        --branch "$BRANCH" \\
      || { echo "[pycodekg] snapshot skipped (run 'pycodekg build' to initialize)" >&2; }
    git add .pycodekg/snapshots/ 2>/dev/null || true
fi

# Rebuild DocKG index if dockg is available and a docs directory exists.
if [ -d "$REPO_ROOT/docs" ] && { command -v dockg &>/dev/null || [ -x "$REPO_ROOT/.venv/bin/dockg" ]; }; then
    DOCKG="${REPO_ROOT}/.venv/bin/dockg"
    [ -x "$DOCKG" ] || DOCKG="dockg"
    # No --wipe: doc-kg dropped that flag, and a full rebuild is the default
    # now (`--update` is the opt-in incremental path). The flag lingering here
    # made `dockg build` exit non-zero on every commit, and `|| true` swallowed
    # it — so `snapshot save` below kept capturing a graph that was never
    # rebuilt.
    "$DOCKG" build --repo "$REPO_ROOT" || true
    if [ -d "$REPO_ROOT/.dockg" ]; then
        "$DOCKG" snapshot save \\
            --repo "$REPO_ROOT" \\
            --tree-hash "$TREE_HASH" \\
            --branch "$BRANCH" || true
        git add .dockg/snapshots/ 2>/dev/null || true
    fi
fi

# Snapshots are staged after `pre-commit run`, so they are not scanned by it —
# detect-secrets already excludes snapshots/ by config, which is why that is
# safe.

exit 0
"""


@cli.command("install-hooks")
@click.option(
    "--repo", default=".", type=click.Path(exists=True), show_default=True, help="Repository root."
)
@click.option("--force", is_flag=True, help="Overwrite existing hooks.")
@click.option(
    "--claude",
    "claude_hooks",
    is_flag=True,
    help="Install Claude Code hooks into .claude/settings.json (this repo).",
)
@click.option(
    "--global",
    "global_hooks",
    is_flag=True,
    help="Install Claude Code hooks into ~/.claude/settings.json (all repos).",
)
@click.option(
    "--codex",
    "codex_hooks",
    is_flag=True,
    help="Install the same hooks into ~/.codex/hooks.json (all repos).",
)
def install_hooks(
    repo: str, force: bool, claude_hooks: bool, global_hooks: bool, codex_hooks: bool
) -> None:
    """Install AgentKG hooks: git pre-commit and/or Claude Code and Codex auto-ingest.

    Git pre-commit hook (always installed unless --claude/--global/--codex only):
      Rebuilds CodeKG/DocKG indices and captures snapshots before each commit.
      Skip with: AGENTKG_SKIP_SNAPSHOT=1 git commit ...

    Claude Code hooks (--claude or --global):
      Deploys three shell scripts to ~/.agentkg/hooks/ then wires them into
      the target settings.json:

        UserPromptSubmit  — ingests every user turn (with embeddings)
        Stop              — ingests assistant turn; prunes every 20 exchanges;
                            snapshots asynchronously
        PreCompact        — prunes + snapshots synchronously before context
                            compaction so no turns are lost

      Use --claude for this repo only, --global for all repos.

    Codex hooks (--codex):
      Wires the same three scripts into ~/.codex/hooks.json for all repos.
      Codex asks you to trust a new or changed hook before it runs.
    """
    import importlib.resources
    import json
    import stat

    repo_root = Path(repo).resolve()
    git_dir = repo_root / ".git"

    # ── Deploy hook scripts to ~/.agentkg/hooks/ ─────────────────────────────
    if claude_hooks or global_hooks or codex_hooks:
        deploy_dir = _HOOKS_DEPLOY_DIR
        deploy_dir.mkdir(parents=True, exist_ok=True)

        pkg_hooks = importlib.resources.files("agent_kg") / "hooks"
        deployed: list[str] = []
        skipped: list[str] = []
        for script_name in _HOOK_SCRIPTS:
            dest = deploy_dir / script_name
            if dest.exists() and not force:
                skipped.append(script_name)
                continue
            script_data = (pkg_hooks / script_name).read_bytes()
            dest.write_bytes(script_data)
            mode = dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
            dest.chmod(mode)
            deployed.append(script_name)

        if deployed:
            click.echo(f"OK Deployed {len(deployed)} hook script(s) to: {deploy_dir}")
            for s in deployed:
                click.echo(f"   {s}")
        if skipped:
            click.echo(
                f"  Skipped {len(skipped)} already-present script(s) (use --force to overwrite):"
            )
            for s in skipped:
                click.echo(f"   {s}")

    # ── Claude Code settings.json ─────────────────────────────────────────────
    targets: list[Path] = []
    if global_hooks:
        targets.append(Path.home() / ".claude" / "settings.json")
    if claude_hooks:
        targets.append(repo_root / ".claude" / "settings.json")
    if codex_hooks:
        targets.append(Path.home() / ".codex" / "hooks.json")

    for settings_path in targets:
        settings_path.parent.mkdir(parents=True, exist_ok=True)
        existing: dict = {}
        if settings_path.exists():
            try:
                existing = json.loads(settings_path.read_text())
            except json.JSONDecodeError:
                click.echo(f"Warning: could not parse {settings_path} — skipping.", err=True)
                continue

        existing_hooks = existing.setdefault("hooks", {})
        hook_block = _claude_hooks(_HOOKS_DEPLOY_DIR)
        updated = False
        for event, entries in hook_block.items():
            # Only agentkg's own hooks are ours to replace; other tools' hooks
            # on the same event are kept as they are.
            current = existing_hooks.get(event, [])
            others = []
            ours_present = False
            for entry in current:
                kept = [
                    h
                    for h in entry.get("hooks", [])
                    if Path(str(h.get("command", ""))).name not in _HOOK_SCRIPTS
                ]
                if len(kept) < len(entry.get("hooks", [])):
                    ours_present = True
                if kept:
                    others.append({**entry, "hooks": kept})
            if ours_present and not force:
                click.echo(
                    f"  {event} already in {settings_path.name} — skipping (--force to overwrite)."
                )
                continue
            existing_hooks[event] = others + entries
            updated = True

        if updated:
            settings_path.write_text(json.dumps(existing, indent=2) + "\n")
            client = "Codex" if settings_path.name == "hooks.json" else "Claude Code"
            click.echo(f"OK {client} hooks written to: {settings_path}")
            click.echo("  UserPromptSubmit + Stop + PreCompact wired to ~/.agentkg/hooks/")
        else:
            click.echo(f"  No changes needed in {settings_path}.")

    # ── Git pre-commit hook ───────────────────────────────────────────────────
    if claude_hooks or global_hooks or codex_hooks:
        # If only doing agent hooks, skip git hook unless --repo was explicitly set
        if repo == ".":
            return

    if not git_dir.is_dir():
        click.echo(f"Error: {repo_root} is not a git repository.", err=True)
        raise SystemExit(1)

    git_hooks_dir = git_dir / "hooks"
    git_hooks_dir.mkdir(exist_ok=True)
    hook_path = git_hooks_dir / "pre-commit"

    if hook_path.exists() and not force:
        click.echo(f"  pre-commit hook already exists: {hook_path} (--force to overwrite).")
        return

    hook_path.write_text(_PRE_COMMIT_HOOK)
    mode = hook_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH
    hook_path.chmod(mode)
    click.echo(f"OK Installed git pre-commit hook: {hook_path}")
    click.echo("  Quality checks run on every commit.")
    click.echo("  Snapshots are OFF by default - see kgrag_priv/docs/SNAPSHOT_STRATEGY.md.")
    click.echo("  Opt in with:  AGENTKG_SNAPSHOT=1 git commit ...")
    click.echo("  Force off:    AGENTKG_SKIP_SNAPSHOT=1 git commit ...")


@cli.command()
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
@click.option(
    "--model",
    default=_DEFAULT_EMBED_MODEL,
    show_default=True,
    help="Sentence-transformers model to pre-download.",
)
def init(person: str, model: str) -> None:
    """Initialize AgentKG: download the embedding model and create the profile directory."""
    from kg_utils.embed import KNOWN_MODELS, resolve_model_path

    from agent_kg.store import _load_sentence_transformer
    from agent_kg.user_profile import profile_dir as _profile_dir

    profile_dir = _profile_dir(person)
    profile_dir.mkdir(parents=True, exist_ok=True)
    click.echo(f"Profile directory: {profile_dir}")

    local = resolve_model_path(model)
    if local.exists():
        click.echo(f"Embedding model '{model}' found in local cache: {local}")
    else:
        hf_name = KNOWN_MODELS.get(model, model)
        click.echo(f"Downloading embedding model '{hf_name}'...")

    st = _load_sentence_transformer(model)

    if not local.exists():
        # Persist to kg_utils cache so future loads are offline
        st.save(str(local))
        click.echo(f"Model saved to local cache: {local}")

    _ = st.encode(["warmup"], normalize_embeddings=True)
    click.echo(f"Model ready: {model}")
    click.echo(f"\nAll set. Run 'agentkg onboard --person {person}' to build your profile.")


@cli.command()
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option(
    "--person",
    default=_DEFAULT_PERSON,
    show_default=True,
    help=_PERSON_HELP,
)
@click.option(
    "--local", "wipe_local", is_flag=True, help="Wipe local conversation graph (.agentkg/)."
)
@click.option(
    "--global",
    "wipe_global",
    is_flag=True,
    help="Wipe global user profile (<profile root>/<person>/).",
)
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation prompt.")
def wipe(repo: str, person: str, wipe_local: bool, wipe_global: bool, yes: bool) -> None:
    """Erase the local conversation graph and/or the global user profile.

    Examples::

        # wipe only the local graph for this repo
        agentkg wipe --local --person egs

        # wipe the global profile (all repos)
        agentkg wipe --global --person egs

        # wipe everything without prompting
        agentkg wipe --local --global --person egs --yes
    """
    import shutil

    if not wipe_local and not wipe_global:
        click.echo("Nothing to wipe. Use --local, --global, or both.", err=True)
        raise SystemExit(1)

    repo_root = Path(repo).resolve()
    local_dir = repo_root / ".agentkg"
    from agent_kg.user_profile import profile_dir

    global_dir = profile_dir(person)

    targets = []
    if wipe_local:
        targets.append(("Local conversation graph", local_dir))
    if wipe_global:
        targets.append((f"Global user profile ({person})", global_dir))

    if not yes:
        click.echo("The following will be permanently deleted:")
        for label, path in targets:
            exists = "exists" if path.exists() else "does not exist"
            click.echo(f"  {label}: {path}  [{exists}]")
        click.confirm("Continue?", abort=True)

    for label, path in targets:
        if path.exists():
            shutil.rmtree(path)
            click.echo(f"Wiped: {path}")
        else:
            click.echo(f"Already gone: {path}")


@cli.command()
@click.option("--repo", "-p", default=".", show_default=True, help="Repo root path.")
@click.option("--person", default=_DEFAULT_PERSON, show_default=True, help=_PERSON_HELP)
@click.option(
    "--agent", "show_agent", is_flag=True, default=False, help="Show agent conversation tree."
)
@click.option(
    "--profile", "show_profile", is_flag=True, default=False, help="Show UserProfile tree."
)
@click.option("--html", is_flag=True, help="Render as interactive HTML (opens in browser).")
@click.option(
    "--out", default=None, type=click.Path(), help="Write HTML to this file instead of a temp file."
)
@click.option(
    "--serve", is_flag=True, help="Launch the Streamlit explorer (requires streamlit + pyvis)."
)
@click.option("--port", default="8501", show_default=True, help="Streamlit server port.")
def viz(
    repo: str,
    person: str,
    show_agent: bool,
    show_profile: bool,
    html: bool,
    out: str | None,
    serve: bool,
    port: str,
) -> None:
    """Visualize the agent conversation and/or UserProfile trees.

    Without flags, renders both trees as Rich terminal output.

    Examples::

        # Terminal trees (no deps)
        agentkg viz --person egs

        # Interactive HTML for the conversation graph
        agentkg viz --agent --html --person egs

        # Interactive HTML for the profile
        agentkg viz --profile --html --person egs --out profile.html

        # Full Streamlit explorer
        agentkg viz --serve --person egs
    """
    import importlib.util
    import subprocess
    import sys

    from agent_kg.viz import (
        build_agent_html,
        build_profile_html,
        render_agent_tree_rich,
        render_profile_tree_rich,
        write_html,
    )

    repo_root = Path(repo).resolve()
    agent_db = repo_root / ".agentkg" / "graph.sqlite"
    from agent_kg.user_profile import profile_dir

    profile_db = profile_dir(person) / "userprofile.sqlite"

    # Default: show both
    if not show_agent and not show_profile:
        show_agent = True
        show_profile = True

    # ── Streamlit explorer ────────────────────────────────────────────────────
    if serve:
        if importlib.util.find_spec("streamlit") is None:
            raise click.UsageError('streamlit is not installed. Run: pip install "agent-kg[viz]"')
        app_path = Path(__file__).parent.parent / "app.py"
        cmd = [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            str(app_path),
            "--server.port",
            port,
            "--",
            "--repo",
            str(repo_root),
            "--person",
            person,
        ]
        click.echo(f"Launching AgentKG Explorer on http://localhost:{port}")
        click.echo("  Press Ctrl+C to stop.\n")
        try:
            subprocess.run(cmd, check=True)
        except KeyboardInterrupt:
            click.echo("\nStopped.")
        return

    # ── HTML output — global first, skip missing local silently ──────────────
    if html:
        if show_profile and profile_db.exists():
            prof_html = build_profile_html(profile_db)
            prof_out = (
                Path(out) if (out and not show_agent) else profile_db.parent / "viz_profile.html"
            )
            write_html(prof_html, prof_out)
            click.echo(f"Profile graph → {prof_out}")

        if show_agent and agent_db.exists():
            agent_html = build_agent_html(agent_db)
            out_path = Path(out) if out else Path(repo_root) / ".agentkg" / "viz_agent.html"
            write_html(agent_html, out_path)
            click.echo(f"Agent graph → {out_path}")
        return

    # ── Rich terminal trees — global (profile) first, then local (agent) ─────
    if show_profile:
        render_profile_tree_rich(profile_db)

    if show_agent:
        render_agent_tree_rich(agent_db)


def _build_mcp_server(repo: Path, db: Path | None, vectors: Path | None, model: str | None):
    """Build the AgentKG server; imported lazily so other commands skip ``mcp``.

    ``--repo`` given on the command line wins; otherwise ``AGENTKG_REPO``, which
    is how the installers scope the server, then the working directory.
    """
    from agent_kg.mcp.server import build_server  # pylint: disable=import-outside-toplevel

    env_repo = os.environ.get("AGENTKG_REPO")
    ctx = click.get_current_context(silent=True)
    if env_repo and ctx is not None and ctx.get_parameter_source("repo") is ParameterSource.DEFAULT:
        repo = Path(env_repo)
    return build_server(repo, db, vectors, model)


#: Variables the MCP server reads to pick the person, session and profile root.
#: Codex passes a server only the variables its plugin names.
MCP_ENV_VARS = ("AGENTKG_PERSON", "AGENTKG_SESSION", "AGENTKG_PROFILE_ROOT")

# package= is explicit: an editable install maps no import name to its
# distribution, so kg_utils cannot find it for --write-plugin. skill= is
# explicit too: the server is named agentkg but the skill folder is agent-kg,
# and the generated references/tools.md belongs in plugin/skills/agent-kg/.
#: ``agentkg mcp [--repo DIR] [--db FILE] [--vectors FILE] [--model NAME]
#: [--transport stdio|streamable-http] [--host H] [--port N] [--manifest]``,
#: the fleet's standard MCP command from kg_utils.mcp.
mcp_command = add_mcp_command(
    cli, _build_mcp_server, package="agent-kg", skill="agent-kg", env_vars=MCP_ENV_VARS
)


if __name__ == "__main__":
    cli()
