"""Retrieval over pgvector and the typed tables.

Chunks: vector search (cosine, HNSW) and lexical overlap (symbol names weigh most), fused with
reciprocal rank fusion. Every query is filtered by the repositories and modalities the decision allows.
Telemetry and API operations are structured lookups, not embeddings: time windows and exact fields matter.
"""

from __future__ import annotations

import re

from app.llm.embeddings import vector_literal

_WORD = re.compile(r"[a-z0-9_]+")
STOPWORDS = {
    "the", "and", "for", "are", "what", "which", "how", "does", "with", "from", "that", "this", "can",
    "when", "where", "why", "did", "was", "were", "since", "after", "before", "about", "show", "give",
    "tell", "is", "it", "in", "of", "to", "a", "an", "on", "by", "or", "be", "do", "any", "all",
}
RRF_K = 60


def question_terms(question: str) -> set[str]:
    return {t for t in _WORD.findall(question.lower()) if len(t) > 2 and t not in STOPWORDS}


def _lexical_score(terms: set[str], row: dict) -> float:
    if not terms:
        return 0.0
    symbol_terms = set(_WORD.findall((row.get("symbol") or "").lower()))
    body_terms = set(_WORD.findall(row["content"].lower()))
    return 3.0 * len(terms & symbol_terms) + len(terms & body_terms)


def search_chunks(pool, *, repo_ids: list[str], modalities: list[str], embedding: list[float],
                  embedding_model: str, question: str, top_k: int) -> list[dict]:
    if not repo_ids or not modalities:
        return []
    literal = vector_literal(embedding)
    columns = ("id, repo_id, commit_sha, path, modality, symbol, symbol_kind, language, start_line, end_line, "
               "content, parser_version, extraction_confidence")
    with pool.connection() as conn:
        vector_rows = conn.execute(
            f"""SELECT {columns} FROM data.chunks
                WHERE repo_id = ANY(%s) AND modality = ANY(%s) AND embedding_model = %s
                ORDER BY embedding <=> %s::vector LIMIT %s""",
            (repo_ids, modalities, embedding_model, literal, top_k * 4),
        ).fetchall()
        all_rows = conn.execute(
            f"""SELECT {columns} FROM data.chunks
                WHERE repo_id = ANY(%s) AND modality = ANY(%s) AND embedding_model = %s""",
            (repo_ids, modalities, embedding_model),
        ).fetchall()
    terms = question_terms(question)
    lexical = sorted(all_rows, key=lambda r: _lexical_score(terms, r), reverse=True)
    lexical = [r for r in lexical if _lexical_score(terms, r) > 0][: top_k * 4]

    fused: dict[int, float] = {}
    rows_by_id: dict[int, dict] = {}
    for ranking in (vector_rows, lexical):
        for rank, row in enumerate(ranking, start=1):
            fused[row["id"]] = fused.get(row["id"], 0.0) + 1.0 / (RRF_K + rank)
            rows_by_id[row["id"]] = row
    ordered = sorted(fused, key=lambda rid: fused[rid], reverse=True)[:top_k]
    out = []
    for rid in ordered:
        row = dict(rows_by_id[rid])
        row["score"] = round(fused[rid], 5)
        row["lexical_score"] = _lexical_score(terms, row)
        out.append(row)
    return out


def search_telemetry(pool, *, services: list[str], environments: list[str], deployment_id: str | None,
                     start, end) -> list[dict]:
    if not services or not environments:
        return []
    with pool.connection() as conn:
        rows = conn.execute(
            """SELECT trace_or_metric_ref, service, environment, deployment_id, time_start, signal_type, name,
                      value, trace_id, span_id, correlation_id, message, attributes, sampling_metadata
               FROM data.telemetry_evidence
               WHERE service = ANY(%s) AND environment = ANY(%s)
                 AND (%s::text IS NULL OR deployment_id = %s)
                 AND (%s::timestamptz IS NULL OR time_start >= %s)
                 AND (%s::timestamptz IS NULL OR time_start <= %s)
               ORDER BY time_start LIMIT 5000""",
            (services, environments, deployment_id, deployment_id, start, start, end, end),
        ).fetchall()
    for row in rows:
        row["time"] = row.pop("time_start")
        row["ref"] = row["trace_or_metric_ref"]
    return rows


def operations_for(pool, repo_id: str, commit_sha: str) -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(
            """SELECT * FROM data.api_operations WHERE repo_id=%s AND commit_sha=%s ORDER BY path, method""",
            (repo_id, commit_sha),
        ).fetchall()


def commit_for_spec(pool, repo_id: str, spec_version: str) -> str | None:
    with pool.connection() as conn:
        row = conn.execute(
            """SELECT commit_sha FROM data.api_operations WHERE repo_id=%s AND spec_version=%s
               ORDER BY commit_sha LIMIT 1""", (repo_id, spec_version)).fetchone()
    return row["commit_sha"] if row else None


def indexed_commit(pool, repo_id: str) -> str | None:
    with pool.connection() as conn:
        row = conn.execute("SELECT indexed_commit FROM data.repo_state WHERE repo_id=%s", (repo_id,)).fetchone()
    return row["indexed_commit"] if row else None


def file_symbols(pool, repo_id: str, commit_sha: str) -> list[dict]:
    """Symbols of every indexed file at one commit: {path, name, qual, kind, start_line, end_line, hash, calls, route}."""
    with pool.connection() as conn:
        rows = conn.execute("SELECT path, symbols FROM data.file_versions WHERE repo_id=%s AND commit_sha=%s",
                            (repo_id, commit_sha)).fetchall()
    out = []
    for row in rows:
        for sym in row["symbols"] or []:
            out.append({"path": row["path"], **sym})
    return out


def deployments(pool, services: list[str]) -> list[dict]:
    with pool.connection() as conn:
        return conn.execute(
            """SELECT deployment_id, repo_id, service, environment, commit_sha, previous_commit_sha, deployed_at,
                      ci_run_id, spec_version FROM data.deployments WHERE service = ANY(%s) ORDER BY deployed_at""",
            (services,)).fetchall()


def spec_rows(pool, repo_id: str) -> list[tuple[str, str]]:
    """(spec_version, commit_sha) for each commit that has API operations, oldest commit first."""
    with pool.connection() as conn:
        rows = conn.execute(
            """SELECT DISTINCT spec_version, commit_sha FROM data.api_operations WHERE repo_id=%s""",
            (repo_id,)).fetchall()
    rows.sort(key=lambda r: r["spec_version"])
    return [(r["spec_version"], r["commit_sha"]) for r in rows]
