"""The fetch-score-store pipeline, and rescoring of stored papers."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Mapping

from . import db
from .config import Config, load_config
from .filters import PaperFilter, log_drops, summarise
from .scoring import Scorer
from .scoring import background as bg
from .sources import build_client, fetch_biorxiv, fetch_pubmed

log = logging.getLogger(__name__)

# PubMed keeps indexing papers for days after they appear, so each run re-reads
# a few days back. Re-seen papers are updated, not duplicated.
DEFAULT_LOOKBACK_DAYS = 2


def today_utc() -> date:
    return datetime.now(timezone.utc).date()


def build_scorer(config: Config, conn=None) -> Scorer:
    """Build a Scorer with the stored background vector applied."""
    embedder = None
    vector = None
    if conn is not None:
        from .scoring.embed import get_embedder

        embedder = get_embedder(config.embedding.backend, config.embedding.model)
        vector, _ = bg.load(conn, embedder.dim, embedder.name)
    return Scorer(config, embedder=embedder, background=vector)


def build_filter(config: Config) -> PaperFilter:
    """The drop filters for this config: predatory venues and the IF floor."""
    return PaperFilter(config.filters)


def refresh_background(conn, scorer: Scorer) -> bool:
    """Re-estimate the background vector if the corpus has grown enough.

    Returns True when it changed, which means stored scores are stale.
    """
    corpus = conn.execute("SELECT COUNT(*) AS n FROM papers").fetchone()["n"]
    current = int(db.get_meta(conn, bg.META_COUNT, "0") or 0)
    owned_by = db.get_meta(conn, bg.META_EMBEDDER)
    has_vector = scorer.background is not None and owned_by == scorer.embedder.name

    if not bg.should_refresh(current, corpus, has_vector):
        return False

    vector, count = bg.compute(conn, scorer.embedder)
    if vector is None:
        return False
    bg.save(conn, vector, count, scorer.embedder.name)
    conn.commit()
    log.info("Background vector refreshed from %d papers", count)
    return True


def dedupe_against_db(conn, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop a preprint when the same DOI is already stored as a journal paper.

    Preprints get published. Without this the digest shows the preprint and the
    final paper as two separate entries.
    """
    dois = {r["doi"] for r in records if r.get("doi") and not r.get("is_preprint")}
    if dois:
        placeholders = ",".join("?" * len(dois))
        conn.execute(
            f"DELETE FROM papers WHERE is_preprint = 1 AND doi IN ({placeholders})",
            list(dois),
        )

    published_dois: set[str] = set()
    for row in conn.execute("SELECT doi FROM papers WHERE is_preprint = 0 AND doi IS NOT NULL"):
        published_dois.add(row["doi"])

    kept, dropped = [], 0
    for rec in records:
        if rec.get("is_preprint") and rec.get("doi") in published_dois:
            dropped += 1
            continue
        kept.append(rec)
    if dropped:
        log.info("Dropped %d preprints already stored as journal papers", dropped)
    return kept


def run_fetch(
    config: Config | None = None,
    start: date | None = None,
    end: date | None = None,
    backfill_days: int = 0,
    scorer: Scorer | None = None,
    paper_filter: PaperFilter | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Fetch, score and store papers for a date window.

    Returns a summary dict. Never raises for a single-source failure: a
    PubMed outage must not lose the preprints that did come back.
    """
    config = config or load_config()
    end = end or today_utc()
    start = start or (end - timedelta(days=max(backfill_days, DEFAULT_LOOKBACK_DAYS)))
    if start > end:
        start, end = end, start

    def say(message: str) -> None:
        log.info(message)
        if progress:
            progress(message)

    say(f"Fetching {start} to {end}")

    errors: list[str] = []
    records: list[dict[str, Any]] = []

    with db.session() as conn:
        scorer = scorer or build_scorer(config, conn)
        run_id = db.start_run(conn, start, end)
        try:
            with build_client(config.pubmed.contact_email) as client:
                if config.pubmed.enabled:
                    try:
                        fetched = fetch_pubmed(client, config.topics, start, end, config.pubmed)
                        records.extend(fetched)
                        say(f"PubMed: {len(fetched)} records")
                    except Exception as exc:
                        log.exception("PubMed fetch failed")
                        errors.append(f"pubmed: {exc}")
                        say(f"PubMed failed: {exc}")

                if config.biorxiv.enabled:
                    try:
                        fetched = fetch_biorxiv(client, start, end, config.biorxiv)
                        records.extend(fetched)
                        say(f"Preprints: {len(fetched)} records")
                    except Exception as exc:
                        log.exception("Preprint fetch failed")
                        errors.append(f"biorxiv: {exc}")
                        say(f"Preprint fetch failed: {exc}")

            # Within-batch de-duplication by (source, ext_id).
            unique: dict[tuple[str, str], dict[str, Any]] = {}
            for rec in records:
                unique[(rec["source"], rec["ext_id"])] = rec
            records = list(unique.values())

            records = dedupe_against_db(conn, records)

            say(f"Scoring {len(records)} papers")
            scorer.score_records(records)

            # Strip the transient category key the preprint parser adds.
            for rec in records:
                rec.pop("category", None)

            # Drop filters run last, because the impact factor they test is
            # attached by the scorer above. A rejected paper is never stored.
            paper_filter = paper_filter or build_filter(config)
            filtered: dict[str, int] = {}
            fetched_count = len(records)
            if paper_filter.active:
                records, rejected = paper_filter.split(records)
                if rejected:
                    log_drops(rejected)
                    filtered = summarise(rejected)
                    say(
                        "Filtered out "
                        + ", ".join(f"{n} {rule}" for rule, n in sorted(filtered.items()))
                    )

            inserted, updated = db.upsert_papers(conn, records)
            db.set_meta(conn, "last_fetch_at", db.utcnow())
            db.set_meta(conn, "config_fingerprint", scorer.fingerprint)
            db.set_meta(conn, "embedder", scorer.embedder.name)

            status = "ok" if not errors else "error"
            detail = "; ".join(errors)
            db.finish_run(conn, run_id, status, fetched_count, inserted, updated, detail)
            say(f"Stored: {inserted} new, {updated} updated")

            above = sum(1 for r in records if r["relevance"] >= config.scoring.min_relevance)
            background_changed = refresh_background(conn, scorer)
            return {
                "background_refreshed": background_changed,
                "status": status,
                "window": {"from": start.isoformat(), "to": end.isoformat()},
                "fetched": fetched_count,
                "kept": len(records),
                "inserted": inserted,
                "updated": updated,
                "filtered_out": filtered,
                "above_threshold": above,
                "errors": errors,
            }
        except Exception as exc:
            log.exception("Fetch run failed")
            db.finish_run(conn, run_id, "error", len(records), detail=str(exc))
            raise


def fetch_and_rescore(
    config: Config | None = None,
    progress: Callable[[str], None] | None = None,
    **kwargs,
) -> dict[str, Any]:
    """A fetch, plus a full rescore when the background vector moved.

    The background is what makes relevance comparable between papers, so when
    it changes every stored score must be recomputed or the digest mixes two
    different scales.
    """
    config = config or load_config()
    summary = run_fetch(config=config, progress=progress, **kwargs)
    if summary.get("background_refreshed"):
        if progress:
            progress("Background vector changed; rescoring the whole corpus")
        summary["rescored"] = rescore_all(config)

    # Keep the database from growing without limit. A failure here must not
    # lose the papers the fetch just stored, so it is reported, not raised.
    try:
        summary["pruned"] = prune(config)
        summary["logs_trimmed"] = trim_logs(config)
        removed = summary["pruned"].get("papers_deleted", 0)
        if removed and progress:
            progress(f"Pruned {removed} papers older than the digest windows")
    except Exception as exc:
        log.exception("Pruning after a fetch failed")
        summary["pruned"] = {"status": "error", "detail": str(exc)}
    return summary


def purge_filtered(
    conn, config: Config, paper_filter: PaperFilter | None = None
) -> dict[str, int]:
    """Delete stored papers the current drop filters reject.

    The filters themselves run at fetch time, so nothing they reject is ever
    stored. That leaves the papers fetched before the rule existed, or under a
    lower floor: raising `min_impact_factor` or adding a venue to
    config/predatory.json has to reach them too, or the digest keeps showing
    what the rule was written to remove.

    This runs as part of a rescore, which is already the step that applies a
    changed journal table. Saved papers are kept; see db.delete_papers.
    """
    paper_filter = paper_filter or build_filter(config)
    if not paper_filter.active:
        return {}

    rejected: list[int] = []
    drops: list[tuple[dict[str, Any], Any]] = []
    cur = conn.execute(
        "SELECT id, doi, title, journal, journal_abbrev, issn, impact_factor, "
        "is_preprint, saved_at FROM papers WHERE saved_at IS NULL"
    )
    while rows := cur.fetchmany(500):
        for row in rows:
            record = dict(row)
            why = paper_filter.reject(record)
            if why is not None:
                rejected.append(row["id"])
                drops.append((record, why))

    if not rejected:
        return {}
    log_drops(drops)
    deleted = db.delete_papers(conn, rejected)
    conn.commit()
    counts = summarise(drops)
    log.info(
        "Removed %d stored papers the filters now reject (%s)",
        deleted,
        ", ".join(f"{n} {rule}" for rule, n in sorted(counts.items())),
    )
    return counts


def rescore_all(config: Config | None = None, scorer: Scorer | None = None) -> int:
    """Recompute relevance, impact and score for every stored paper.

    Run this after editing interests.yaml, journals.json or predatory.json.
    Papers the drop filters now reject are removed, not just re-ranked.
    """
    config = config or load_config()
    from .scoring.score import paper_text

    total = 0
    with db.session() as conn:
        scorer = scorer or build_scorer(config, conn)
        for rows in db.iter_all_papers(conn):
            texts = [paper_text(r["title"], r["abstract"]) for r in rows]
            relevance, topics, sims, tags = scorer.relevance(texts)
            payload = []
            for row, rel, topic, topic_sims, tag_list in zip(
                rows, relevance, topics, sims, tags
            ):
                imp, jif = scorer.impact(
                    row["journal"], row["issn"], bool(row["is_preprint"]), row["journal_abbrev"]
                )
                payload.append(
                    {
                        "id": row["id"],
                        "relevance": round(float(rel), 4),
                        "impact": round(float(imp), 4),
                        "impact_factor": jif,
                        "score": round(scorer.combine(float(rel), float(imp)), 4),
                        "top_topic": topic,
                        "tags": tag_list,
                        "topic_scores": topic_sims,
                        "scored_with": scorer.fingerprint,
                    }
                )
            total += db.apply_scores(conn, payload)
            log.info("Rescored %d papers", total)
        # After the impact factors are up to date, not before: the floor is
        # tested against the figure this rescore just wrote.
        purge_filtered(conn, config)
        db.set_meta(conn, "config_fingerprint", scorer.fingerprint)
        db.set_meta(conn, "embedder", scorer.embedder.name)
    return total


BASE_WINDOW_DAYS = {"day": 1, "week": 7, "month": 30}


def minimum_retention_days(config: Config) -> int:
    """How far back a digest can still reach, in days before the reference.

    Pruning must never go shorter than this, or the month list would start
    losing papers it is still meant to show.
    """
    return max(
        length - 1 + config.scoring.padding_for(name)
        for name, length in BASE_WINDOW_DAYS.items()
    )


def prune(
    config: Config | None = None,
    older_than: int | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Drop stored history no digest can reach, and reclaim the space.

    Paperboy takes in roughly 430 papers a day. Nothing ever removed them, so the
    database grew without limit while only the last few weeks were reachable.

    `older_than` overrides the configured retention. Either way the cutoff is
    clamped so a paper a digest could still show is never deleted, and a saved
    paper is kept however old it is.
    """
    config = config or load_config()
    requested = config.storage.retention_days if older_than is None else older_than

    if requested <= 0:
        return {"status": "disabled", "detail": "retention_days is 0; keeping everything"}

    floor = minimum_retention_days(config)
    retention = max(int(requested), floor)
    clamped = retention != int(requested)
    cutoff = today_utc() - timedelta(days=retention)

    with db.session() as conn:
        doomed = db.count_before(conn, cutoff)
        spared = db.count_saved_before(conn, cutoff)
        if dry_run:
            return {
                "status": "dry-run",
                "cutoff": cutoff.isoformat(),
                "retention_days": retention,
                "clamped_to_window_reach": clamped,
                "papers_would_delete": doomed,
                "saved_kept": spared,
            }
        papers = db.delete_before(conn, cutoff)
        runs = db.trim_runs(conn, config.storage.keep_runs)
        legacy = db.clear_legacy_summaries(conn)

    reclaimed = papers or legacy
    if reclaimed and config.storage.vacuum:
        db.vacuum()

    if papers or runs or legacy:
        log.info(
            "Pruned %d papers published before %s, %d old run records%s",
            papers, cutoff, runs,
            f", cleared {legacy} legacy summaries" if legacy else "",
        )
    return {
        "status": "ok",
        "cutoff": cutoff.isoformat(),
        "retention_days": retention,
        "clamped_to_window_reach": clamped,
        "papers_deleted": papers,
        "saved_kept": spared,
        "runs_deleted": runs,
        "legacy_summaries_cleared": legacy,
        "vacuumed": bool(reclaimed and config.storage.vacuum),
    }


def trim_logs(config: Config | None = None) -> int:
    """Halve any log file that has grown past its cap. Returns files trimmed.

    The scheduler appends to its log for every scheduled run and never
    rotates, so this keeps the tail rather than letting the file grow without
    limit.
    """
    from .paths import LOG_DIR

    config = config or load_config()
    cap = config.storage.max_log_bytes
    if cap <= 0 or not LOG_DIR.exists():
        return 0

    trimmed = 0
    for path in LOG_DIR.glob("*.log"):
        try:
            if path.stat().st_size <= cap:
                continue
            with path.open("rb") as handle:
                handle.seek(-cap // 2, 2)
                handle.readline()          # drop the partial line
                tail = handle.read()
            path.write_bytes(
                b"[earlier entries trimmed to keep this log under "
                + str(cap).encode() + b" bytes]\n" + tail
            )
            trimmed += 1
        except OSError as exc:
            log.warning("Could not trim %s: %s", path, exc)
    return trimmed


def windows(
    reference: date, padding_days: int | Mapping[str, int] = 0
) -> dict[str, tuple[date, date]]:
    """The three digest windows, each ending at the reference date.

    A window reaches `padding_days` further back than its nominal length. A
    paper worth reading today was often posted or indexed a few days earlier,
    and journals backdate, so a strict calendar day is too tight a net.
    `padding_days` is either one number for every window, or a mapping of
    window name to days, so the day list can be held tighter than the month.

    The padding only reaches backwards. Nothing is published after the
    reference date, so widening a window forwards asks for papers from the
    future: it can only ever return records whose date is wrong.

    The windows stay nested: whatever is in the day list is also in the week
    and month lists. Per-window padding could break that — a heavily padded
    day and an unpadded week would cross — so a wider window is pulled back
    to its neighbour's start rather than allowed to sit inside it.
    """

    def pad_for(name: str) -> int:
        value = padding_days.get(name, 0) if isinstance(padding_days, Mapping) else padding_days
        try:
            return max(0, int(value))
        except (TypeError, ValueError):
            return 0

    spans: dict[str, tuple[date, date]] = {}
    previous_start: date | None = None
    # BASE_WINDOW_DAYS is ordered shortest first, which is what keeps the
    # nesting check below a single comparison against the window before.
    for name, length in BASE_WINDOW_DAYS.items():
        start = reference - timedelta(days=length - 1 + pad_for(name))
        if previous_start is not None and start > previous_start:
            start = previous_start
        previous_start = start
        spans[name] = (start, reference)
    return spans


def digest(
    conn,
    window: str = "day",
    reference: date | None = None,
    limit: int = 10,
    min_relevance: float = 0.0,
    padding_days: int | Mapping[str, int] = 0,
) -> dict[str, Any]:
    """Top papers for one window."""
    reference = reference or today_utc()
    spans = windows(reference, padding_days)
    if window not in spans:
        raise ValueError(f"Unknown window {window!r}; use one of {', '.join(spans)}")
    start, end = spans[window]
    papers = db.top_papers(conn, start, end, limit, min_relevance)
    return {
        "window": window,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "reference": reference.isoformat(),
        # Derived from the span rather than the setting, so it still reads
        # true when nesting pulled this window back further than asked.
        "padding_days": (end - start).days + 1 - BASE_WINDOW_DAYS[window],
        "base_days": BASE_WINDOW_DAYS[window],
        "considered": db.count_in_window(conn, start, end, min_relevance),
        "count": len(papers),
        "papers": papers,
    }
