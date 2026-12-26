"""Ingestion agent: connectors -> path rules -> secret scan -> parser agents -> embeddings -> typed store.

Full and incremental modes share one code path:
  * incremental: plan_incremental() compares content hashes with the previously indexed commit.
    Changed and added files are re-parsed and re-embedded. Unchanged files keep their embeddings and
    are re-stamped with the new commit. Deleted files lose their chunks and API operations.
  * after every run, a stale-reference check counts chunks that still point at an old commit or at a
    path that no longer exists. A non-zero count fails the run's report.
Secrets are scanned before parsing, so no raw value reaches a chunk, an embedding or a log.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import PurePosixPath

from psycopg.types.json import Jsonb

from app.agents import parser_ci_agent, parser_fallback_agent, parser_markdown_agent
from app.agents import parser_openapi_agent, parser_python_agent
from app.agents.parser_telemetry_agent import TelemetryRejected, parse_line
from app.ingestion import connector
from app.ingestion.chunking import window_lines
from app.ingestion.diff import plan_incremental
from app.ingestion.types import ParseResult
from app.llm.embeddings import vector_literal
from app.models import IndexRunOut
from app.security.secret_scanner import scan_text

EXCLUDED_DIRS = {"vendor", "generated", "node_modules", ".git"}


@dataclass
class PathDecision:
    action: str  # index | exclude
    reason: str = ""


def classify_path(path: str, index_generated: bool) -> PathDecision:
    parts = PurePosixPath(path).parts
    if not index_generated and any(part in EXCLUDED_DIRS for part in parts):
        return PathDecision("exclude", "vendored, generated or dependency path")
    return PathDecision("index")


def dispatch(path: str, text: str, structure_aware: bool) -> ParseResult:
    """Choose the parser agent for a file. Structure-aware mode is the default; text-only is the baseline."""
    if not structure_aware:
        return ParseResult(language="text", parser="text-window", parser_version="1.0.0", coverage="text",
                           extraction_confidence=0.6,
                           chunks=[_draft(s, e, body) for s, e, body in window_lines(text)],
                           notes="text-only baseline: no structure")
    if path.endswith(".py"):
        return parser_python_agent.parse(path, text)
    if path.endswith((".yaml", ".yml")):
        parsed = parser_openapi_agent.parse(path, text) or parser_ci_agent.parse(path, text)
        if parsed is not None:
            return parsed
    if path.endswith(".md"):
        return parser_markdown_agent.parse(path, text)
    return parser_fallback_agent.parse(path, text)


def _draft(start: int, end: int, content: str):
    from app.ingestion.types import ChunkDraft

    return ChunkDraft("code", start, end, content)


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def run_index(pool, embedder, fixtures_dir: str, flags: dict[str, bool], index_generated: bool,
              repo_id: str, mode: str = "incremental", to_commit: str | None = None) -> IndexRunOut:
    manifest = connector.load_manifest(fixtures_dir, repo_id)
    commits = [c["sha"] for c in manifest["commits"]]
    head = to_commit or commits[-1]
    if head not in commits:
        raise ValueError(f"{head} is not a commit of {repo_id}")
    structure = flags["structure_aware_indexing"]
    secret_scanning = flags["secret_scanning_enabled"]

    with pool.connection() as conn:
        row = conn.execute("SELECT indexed_commit FROM data.repo_state WHERE repo_id=%s", (repo_id,)).fetchone()
    previous = row["indexed_commit"] if row else None
    incremental = (mode == "incremental" and flags["incremental_indexing_enabled"]
                   and previous is not None and previous != head)
    if previous == head and mode == "incremental":
        return IndexRunOut(repo_id=repo_id, mode="noop", from_commit=previous, to_commit=head, files_seen=0,
                           files_changed=0, files_unchanged=0, files_deleted=0, files_blocked=0,
                           chunks_written=0, api_operations=0, stale_references=0, secret_findings=0)

    snapshot = connector.read_snapshot(fixtures_dir, repo_id, head)
    current: dict[str, str] = {}
    texts: dict[str, str] = {}
    blocked: dict[str, ParseResult] = {}
    findings_rows: list[tuple] = []
    excluded: dict[str, str] = {}
    for path, raw in snapshot.items():
        decision = classify_path(path, index_generated)
        if decision.action == "exclude":
            excluded[path] = decision.reason
            current[path] = _digest(raw)
            continue
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError:
            excluded[path] = "binary file"
            current[path] = _digest(raw)
            continue
        current[path] = _digest(raw)
        if secret_scanning:
            scan = scan_text(text)
            for f in scan.findings:
                findings_rows.append((repo_id, head, path, f.rule, f.line, f.fingerprint, f.action))
            if scan.blocked:
                blocked[path] = ParseResult(language="text", parser="secret-scanner", parser_version="1.0.0",
                                            coverage="blocked", extraction_confidence=1.0,
                                            notes="file blocked by secret scanner (private key)")
                continue
            text = scan.text
        texts[path] = text

    previous_hashes: dict[str, str] = {}
    if incremental:
        with pool.connection() as conn:
            rows = conn.execute("SELECT path, content_hash FROM data.file_versions WHERE repo_id=%s AND commit_sha=%s",
                                (repo_id, previous)).fetchall()
        previous_hashes = {r["path"]: r["content_hash"] for r in rows}
    plan = plan_incremental(previous_hashes, current)
    if not incremental:
        plan.added, plan.changed, plan.unchanged, plan.deleted = sorted(current), [], [], []

    parsed: dict[str, ParseResult] = {}
    for path in plan.to_parse:
        if path in blocked:
            parsed[path] = blocked[path]
        elif path in excluded:
            parsed[path] = ParseResult(language="text", parser="path-rule", parser_version="1.0.0",
                                       coverage="excluded", extraction_confidence=1.0, notes=excluded[path])
        else:
            parsed[path] = dispatch(path, texts[path], structure)
    for path in list(blocked) + list(excluded):
        if path not in parsed:
            parsed[path] = blocked.get(path) or ParseResult(
                language="text", parser="path-rule", parser_version="1.0.0", coverage="excluded",
                extraction_confidence=1.0, notes=excluded[path])
    unchanged_set = set(plan.unchanged)

    # Embed every chunk that will be written in one batch.
    to_embed: list[tuple[str, int, object]] = []
    for path in plan.to_parse:
        for index, chunk in enumerate(parsed[path].chunks):
            to_embed.append((path, index, chunk))
    vectors = embedder.embed_documents([f"{c.symbol or ''} {c.content}" for _p, _i, c in to_embed]) if to_embed else []

    chunks_written = 0
    api_count = 0
    with pool.connection() as conn:
        with conn.transaction():
            if not incremental:
                for table in ("data.chunks", "data.api_operations", "data.graph_edges", "data.file_versions", "data.secret_findings"):
                    conn.execute(f"DELETE FROM {table} WHERE repo_id=%s", (repo_id,))
            for path in plan.deleted:
                conn.execute("DELETE FROM data.chunks WHERE repo_id=%s AND path=%s", (repo_id, path))
            for path in plan.changed + plan.added:
                conn.execute("DELETE FROM data.chunks WHERE repo_id=%s AND path=%s", (repo_id, path))
                conn.execute("DELETE FROM data.api_operations WHERE repo_id=%s AND commit_sha=%s AND source_path=%s",
                             (repo_id, head, path))
                conn.execute("DELETE FROM data.graph_edges WHERE repo_id=%s AND commit_sha=%s AND split_part(src,'#',1)=%s",
                             (repo_id, head, path))
            if incremental and plan.unchanged:
                conn.execute("UPDATE data.chunks SET commit_sha=%s WHERE repo_id=%s AND path = ANY(%s)",
                             (head, repo_id, plan.unchanged))
                conn.execute(
                    """INSERT INTO data.file_versions (repo_id, commit_sha, path, content_hash, language, parser,
                           parser_version, coverage, extraction_confidence, symbols, notes)
                       SELECT repo_id, %s, path, content_hash, language, parser, parser_version, coverage,
                              extraction_confidence, symbols, notes
                       FROM data.file_versions WHERE repo_id=%s AND commit_sha=%s AND path = ANY(%s)""",
                    (head, repo_id, previous, plan.unchanged))
                conn.execute(
                    """INSERT INTO data.api_operations SELECT repo_id, %s, service, spec_version, method, path,
                           operation_id, summary, schema_ref, request_required, request_fields, response_codes, source_path
                       FROM data.api_operations WHERE repo_id=%s AND commit_sha=%s AND source_path = ANY(%s)""",
                    (head, repo_id, previous, plan.unchanged))
                conn.execute(
                    """INSERT INTO data.graph_edges SELECT repo_id, %s, src, relation, dst
                       FROM data.graph_edges WHERE repo_id=%s AND commit_sha=%s AND split_part(src,'#',1) = ANY(%s)""",
                    (head, repo_id, previous, plan.unchanged))

            for path in sorted(parsed):
                if path in unchanged_set:
                    continue
                result = parsed[path]
                conn.execute(
                    """INSERT INTO data.file_versions (repo_id, commit_sha, path, content_hash, language, parser,
                           parser_version, coverage, extraction_confidence, symbols, notes)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (repo_id, head, path, current[path], result.language, result.parser, result.parser_version,
                     result.coverage, result.extraction_confidence, Jsonb(result.symbols), result.notes),
                )
                for src, relation, dst in result.edges:
                    conn.execute("INSERT INTO data.graph_edges VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                                 (repo_id, head, src, relation, dst))
                for op in result.api_operations:
                    api_count += 1
                    conn.execute(
                        """INSERT INTO data.api_operations VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                        (repo_id, head, manifest["service_name"], op["spec_version"], op["method"], op["path"],
                         op["operation_id"], op["summary"], op["schema_ref"], op["request_required"],
                         op["request_fields"], op["response_codes"], path),
                    )
            for (path, index, chunk), vector in zip(to_embed, vectors):
                conn.execute(
                    """INSERT INTO data.chunks (repo_id, commit_sha, path, chunk_index, modality, symbol, symbol_kind,
                           language, start_line, end_line, content_hash, parser_version, extraction_confidence,
                           content, embedding, embedding_model)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector,%s)""",
                    (repo_id, head, path, index, chunk.modality, chunk.symbol, chunk.symbol_kind,
                     parsed[path].language, chunk.start_line, chunk.end_line, current[path],
                     parsed[path].parser_version, parsed[path].extraction_confidence, chunk.content,
                     vector_literal(vector), embedder.__class__.__name__),
                )
                chunks_written += 1
            for row in findings_rows:
                conn.execute("INSERT INTO data.secret_findings (repo_id, commit_sha, path, rule, line, fingerprint, action)"
                             " VALUES (%s,%s,%s,%s,%s,%s,%s)", row)
            # Commit-level file versions for every file of the head (blocked and excluded included).
            # Unchanged files were copied above; deleted files are not part of head.
            conn.execute(
                """INSERT INTO data.repo_state (repo_id, indexed_commit, index_version, updated_at)
                   VALUES (%s,%s,%s,now())
                   ON CONFLICT (repo_id) DO UPDATE SET indexed_commit=EXCLUDED.indexed_commit,
                       index_version=EXCLUDED.index_version, updated_at=now()""",
                (repo_id, head, f"{head}-{len(current)}f"),
            )

        with conn.cursor() as cur:
            cur.execute("SELECT count(*) AS n FROM data.chunks WHERE repo_id=%s AND commit_sha<>%s", (repo_id, head))
            stale = cur.fetchone()["n"]
            cur.execute("SELECT count(*) AS n FROM data.chunks WHERE repo_id=%s AND path <> ALL(%s)",
                        (repo_id, list(current.keys())))
            stale += cur.fetchone()["n"]
        conn.execute(
            """INSERT INTO data.ingestion_runs (repo_id, mode, from_commit, to_commit, files_seen, files_changed,
                   files_unchanged, files_deleted, files_blocked, chunks_written, api_operations, stale_references,
                   secret_findings)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
            (repo_id, "incremental" if incremental else "full", previous if incremental else None, head,
             len(current), len(plan.to_parse), len(plan.unchanged), len(plan.deleted), len(blocked),
             chunks_written, api_count, stale, len(findings_rows)),
        )
    return IndexRunOut(
        repo_id=repo_id, mode="incremental" if incremental else "full",
        from_commit=previous if incremental else None, to_commit=head, files_seen=len(current),
        files_changed=len(plan.to_parse), files_unchanged=len(plan.unchanged), files_deleted=len(plan.deleted),
        files_blocked=len(blocked), chunks_written=chunks_written, api_operations=api_count,
        stale_references=stale, secret_findings=len(findings_rows),
    )


def delete_repo_index(pool, repo_id: str) -> dict:
    with pool.connection() as conn:
        with conn.transaction():
            counts = {}
            for table in ("data.chunks", "data.api_operations", "data.graph_edges", "data.file_versions",
                          "data.secret_findings"):
                cur = conn.execute(f"DELETE FROM {table} WHERE repo_id=%s", (repo_id,))
                counts[table.split(".")[1]] = cur.rowcount
            conn.execute("DELETE FROM data.repo_state WHERE repo_id=%s", (repo_id,))
    return counts


def load_deployments(pool, fixtures_dir: str) -> int:
    rows = connector.load_deployments(fixtures_dir)
    with pool.connection() as conn:
        for d in rows:
            conn.execute(
                """INSERT INTO data.deployments VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (deployment_id) DO NOTHING""",
                (d["deployment_id"], d["repo_id"], d["service"], d["environment"], d["commit_sha"],
                 d["previous_commit_sha"], d["deployed_at"], d["ci_run_id"], d["spec_version"]),
            )
    return len(rows)


def load_telemetry(pool, fixtures_dir: str) -> dict:
    stored = rejected = 0
    with pool.connection() as conn:
        for line in connector.iter_telemetry_lines(fixtures_dir):
            try:
                row = parse_line(line)
            except TelemetryRejected:
                rejected += 1
                continue
            cur = conn.execute(
                """INSERT INTO data.telemetry_evidence (trace_or_metric_ref, service, environment, deployment_id,
                       time_start, time_end, signal_type, name, value, trace_id, span_id, correlation_id,
                       message, attributes, sampling_metadata)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (trace_or_metric_ref) DO NOTHING""",
                (row["trace_or_metric_ref"], row["service"], row["environment"], row["deployment_id"],
                 row["time"], row["time"], row["signal_type"], row["name"], row["value"], row["trace_id"],
                 row["span_id"], row["correlation_id"], row["message"], Jsonb(row["attributes"]),
                 Jsonb(row["sampling_metadata"])),
            )
            stored += cur.rowcount
    return {"stored": stored, "rejected": rejected}
