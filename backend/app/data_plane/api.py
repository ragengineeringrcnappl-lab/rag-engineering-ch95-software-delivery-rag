"""Data plane API: the question gateway, ingestion and index management, and authorised evidence endpoints.

Every question first needs a signed control-plane decision that this service verifies itself.
Run: uvicorn app.data_plane.api:app --port 8000
Docs: http://localhost:8000/docs (Swagger)   http://localhost:8000/redoc
"""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

from app.agents import api_contract_agent, ingestion_agent
from app.agents.api_contract_agent import contract_changes
from app.audit.store import AuditStore
from app.config import load_settings
from app.data_plane.control_client import ControlPlaneClient
from app.data_plane.retrieval import commit_for_spec, operations_for, indexed_commit
from app.feature_flags import load_flags
from app.ingestion import connector
from app.llm.answerer import build_answerer
from app.llm.embeddings import build_embedder
from app.models import DecisionRequest, IndexRequest, IndexRunOut, QueryRequest, QueryResponse
from app.runtime import Deps
from app.security.envelope import EnvelopeError, verify_envelope
from app.security.tokens import TokenError, verify_token
from app.workflows.query_graph import build_query_graph

TAGS = [
    {"name": "query", "description": "Scoped question answering with labelled claims and line-level citations."},
    {"name": "indexing", "description": "Ingestion pipeline: full and incremental indexing, deletion, run history."},
    {"name": "security", "description": "Secret findings (redacted; the value is never returned)."},
    {"name": "evidence", "description": "Authorised reads: deployments, telemetry series, API contract diffs, graph edges."},
    {"name": "telemetry", "description": "Telemetry import (validated, redacted)."},
    {"name": "health", "description": "Liveness and status."},
]

DENIAL_TEXT = {
    "UNAUTHENTICATED": "The bearer token is missing, invalid or expired.",
    "TENANT_DISABLED": "Your tenant is not enabled for this knowledge base.",
    "SUBJECT_REVOKED": "Your access has been revoked by an administrator.",
    "NO_ROLE": "Your identity has no role in the access policy.",
    "SIGNAL_NOT_ENTITLED": "Your role may not read any of the evidence this question needs.",
    "REPO_NOT_GRANTED": "You have no grant for the repository this question names.",
    "ENVIRONMENT_NOT_ENTITLED": "Your role may not read telemetry for the environment this question names.",
    "POLICY_UNAVAILABLE": "The control plane could not issue a decision. The request fails closed.",
    "DECISION_REJECTED": "The decision envelope failed verification. The request fails closed.",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    flags = load_flags()
    pool = ConnectionPool(settings.database_url, min_size=1, max_size=10, open=True, timeout=30,
                          kwargs={"row_factory": dict_row})
    manifests = {m["repo_id"]: m for m in connector.list_repo_manifests(settings.fixtures_dir)}
    aliases = {}
    for repo_id, m in manifests.items():
        aliases[repo_id] = repo_id
        aliases[m["service_name"]] = repo_id
        aliases[m["service_name"].split("-")[0]] = repo_id
    deps = Deps(
        settings=settings, flags=flags, pool=pool,
        control=ControlPlaneClient(settings.control_plane_url, settings.service_secret,
                                   settings.control_plane_timeout_seconds),
        embedder=build_embedder(settings, flags), answerer=build_answerer(flags),
        audit=AuditStore(pool), repos=manifests, aliases=aliases,
    )
    app.state.deps = deps
    app.state.graph = build_query_graph(deps)
    app.state.policy = connector.load_access_policy(settings.fixtures_dir)
    if settings.index_on_start:
        for repo_id, m in manifests.items():
            if indexed_commit(pool, repo_id) is None:
                ingestion_agent.run_index(pool, deps.embedder, settings.fixtures_dir, flags,
                                          settings.index_generated_and_vendor, repo_id, "full", m["commits"][0]["sha"])
            ingestion_agent.run_index(pool, deps.embedder, settings.fixtures_dir, flags,
                                      settings.index_generated_and_vendor, repo_id, "incremental")
        ingestion_agent.load_deployments(pool, settings.fixtures_dir)
        ingestion_agent.load_telemetry(pool, settings.fixtures_dir)
    yield
    await deps.control.close()
    pool.close()


app = FastAPI(
    title="Software Delivery RAG — Data Plane",
    version="1.0.0",
    summary="Scoped retrieval over code, API contracts, CI, runbooks and telemetry; alignment and verification (Chapter 95).",
    description=(
        "Answers cite commit SHA, file and line range, API spec version or telemetry time window. Claims are labelled "
        "verified, hypothesis or missing. Correlation is a hypothesis unless a trace or log validates it."
    ),
    openapi_tags=TAGS,
    lifespan=lifespan,
)


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    return authorization[len("Bearer "):]


async def authorize(request: Request, authorization: str | None, signals: list[str], repos: list[str] | None = None,
                    environments: list[str] | None = None) -> dict:
    """Get a verified signed decision for the caller. Raises 401 or 403 when it is not allowed."""
    deps: Deps = request.app.state.deps
    token = _bearer(authorization)
    try:
        claims = verify_token(token, deps.settings.identity_secret)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    envelope = await deps.control.decide(token, DecisionRequest(
        request_id=uuid.uuid4().hex, requested_signals=signals, requested_repos=repos or [],
        requested_environments=environments or []))
    decision = verify_envelope(envelope, deps.settings.decision_signing_key, time.time(), subject_id=claims["sub"])
    if not decision.allow:
        raise HTTPException(status_code=403, detail=decision.reason_code)
    return decision.model_dump()


def _require_role(request: Request, authorization: str | None, roles: list[str]) -> dict:
    token = _bearer(authorization)
    try:
        claims = verify_token(token, request.app.state.deps.settings.identity_secret)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    if not set(claims.get("roles", [])) & set(roles):
        raise HTTPException(status_code=403, detail=f"one of {', '.join(roles)} is required")
    return claims


def require_admin(request: Request, authorization: str | None = Header(default=None)) -> dict:
    return _require_role(request, authorization, request.app.state.policy["admin_roles"])


def require_auditor(request: Request, authorization: str | None = Header(default=None)) -> dict:
    return _require_role(request, authorization, request.app.state.policy["audit_roles"])


def require_user(request: Request, authorization: str | None = Header(default=None)) -> dict:
    token = _bearer(authorization)
    try:
        return verify_token(token, request.app.state.deps.settings.identity_secret)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@app.get("/health", tags=["health"], summary="Liveness")
def health() -> dict:
    return {"status": "ok", "service": "data-plane"}


@app.get("/v1/status", tags=["health"], summary="Feature flags, embedding model, control-plane reachability")
async def status(request: Request) -> dict:
    deps: Deps = request.app.state.deps
    reachable = await deps.control.health()
    return {
        "service": "data-plane",
        "control_plane_reachable": reachable,
        "embedding_model": deps.embedder.__class__.__name__,
        "embedding_dimensions": deps.settings.embedding_dimensions,
        "answer_model": deps.answerer.model_id,
        "flags": deps.flags,
        "repositories": sorted(deps.repos),
    }


@app.post(
    "/v1/query",
    tags=["query"],
    response_model=QueryResponse,
    summary="Ask a question over the repositories, APIs, docs, CI and telemetry the caller may read",
    responses={
        200: {"description": "Allowed. Claims are labelled; citations resolve to commit, lines, spec version or time window."},
        401: {"description": "Missing, invalid or expired token"},
        403: {"description": "Denied by policy or scope. reason_code and claims explain why."},
    },
)
async def query(body: QueryRequest, request: Request, authorization: str | None = Header(default=None)) -> JSONResponse:
    """Runs the LangGraph workflow: identity, route, policy, enforcement, code, docs/CI, API, telemetry,
    graph, alignment, answer, citation verification, audit. A denied step stops the flow and is audited."""
    started = time.perf_counter()
    deps: Deps = request.app.state.deps
    state = await request.app.state.graph.ainvoke({
        "request_id": str(uuid.uuid4()), "token": _bearer(authorization), "question": body.question,
        "top_k": body.top_k, "allowed": None, "reason_code": "", "passages": [], "evidence": {},
        "contract_changes": [], "claims_out": [], "citations_out": [], "scope_notes": [],
    })
    if state.get("reason_code") == "UNAUTHENTICATED":
        raise HTTPException(status_code=401, detail=state.get("error", "unauthenticated"))

    allowed = bool(state.get("allowed"))
    decision = state.get("decision") or {}
    claims = state.get("claims_out") or []
    if not allowed:
        claims = [{"label": "missing", "text": DENIAL_TEXT.get(state.get("reason_code", ""), "Request denied."),
                   "citations": [], "validation_steps": []}]
    alignment = state.get("alignment")
    response = QueryResponse(
        request_id=state["request_id"],
        allowed=allowed,
        reason_code=state.get("reason_code") or "UNKNOWN",
        route=(state.get("route") or {}).get("modalities", []),
        decision_id=decision.get("decision_id"),
        policy_version=decision.get("policy_version"),
        scope=state.get("scope") or {},
        summary=state.get("summary") if allowed else None,
        claims=claims,
        citations=state.get("citations_out", []) if allowed else [],
        alignment=_public_alignment(alignment) if allowed and alignment else None,
        verification=state.get("verification", {}),
        extraction_uncertainty=_extraction_uncertainty(deps, (state.get("scope") or {}).get("repos", [])) if allowed else [],
        index_versions={r: indexed_commit(deps.pool, r) or "none" for r in (state.get("scope") or {}).get("repos", [])},
        model_id=state.get("model_id") if allowed else None,
        latency_ms=round((time.perf_counter() - started) * 1000, 2),
    )
    return JSONResponse(status_code=200 if allowed else 403, content=response.model_dump())


def _public_alignment(alignment: dict) -> dict:
    dep = alignment.get("deployment")
    return {
        "status": alignment["status"],
        "deployment": None if not dep else {
            "deployment_id": dep["deployment_id"], "service": dep["service"], "environment": dep["environment"],
            "commit_sha": dep["commit_sha"], "previous_commit_sha": dep["previous_commit_sha"],
            "deployed_at": dep["deployed_at"].isoformat(),
        },
        "validated_links": alignment.get("validated_links", []),
        "mean_5xx_before": alignment.get("mean_before"),
        "mean_5xx_after": alignment.get("mean_after"),
    }


def _extraction_uncertainty(deps: Deps, repos: list[str]) -> list[str]:
    if not repos:
        return []
    out = []
    with deps.pool.connection() as conn:
        for repo_id in repos:
            commit = indexed_commit(deps.pool, repo_id)
            if not commit:
                continue
            rows = conn.execute(
                """SELECT path, coverage, parser, extraction_confidence, notes FROM data.file_versions
                   WHERE repo_id=%s AND commit_sha=%s AND coverage NOT IN ('full', 'excluded')
                   ORDER BY path""", (repo_id, commit)).fetchall()
            for r in rows:
                out.append(f"{repo_id}:{r['path']} is {r['coverage']} coverage ({r['parser']}, confidence "
                           f"{r['extraction_confidence']}): {r['notes']}")
    return out


@app.get("/v1/index/status", tags=["indexing"], summary="Indexed commit, chunk counts and stale-reference count per repository")
def index_status(request: Request, _user: dict = Depends(require_user)) -> list[dict]:
    with request.app.state.deps.pool.connection() as conn:
        rows = conn.execute(
            """SELECT r.repo_id, r.indexed_commit, r.index_version,
                      (SELECT count(*) FROM data.chunks c WHERE c.repo_id = r.repo_id) AS chunks,
                      (SELECT count(*) FROM data.api_operations a WHERE a.repo_id = r.repo_id AND a.commit_sha = r.indexed_commit) AS api_operations,
                      (SELECT count(*) FROM data.chunks c WHERE c.repo_id = r.repo_id AND c.commit_sha <> r.indexed_commit) AS stale_chunks
               FROM data.repo_state r ORDER BY r.repo_id""").fetchall()
    return rows


@app.post(
    "/v1/repos/{repo_id}/index",
    tags=["indexing"],
    response_model=IndexRunOut,
    summary="Index a repository commit (full or incremental)",
    responses={403: {"description": "platform_admin required"}, 404: {"description": "Unknown repository"},
               422: {"description": "The commit is not part of the repository"}},
)
def index_repo(repo_id: str, body: IndexRequest, request: Request, _admin: dict = Depends(require_admin)) -> IndexRunOut:
    deps: Deps = request.app.state.deps
    if repo_id not in deps.repos:
        raise HTTPException(status_code=404, detail="unknown repository")
    try:
        return ingestion_agent.run_index(deps.pool, deps.embedder, deps.settings.fixtures_dir, deps.flags,
                                         deps.settings.index_generated_and_vendor, repo_id, body.mode, body.to_commit)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.delete("/v1/repos/{repo_id}/index", tags=["indexing"],
            summary="Delete a repository's index (chunks, operations, graph, file history, findings)")
def delete_index(repo_id: str, request: Request, _admin: dict = Depends(require_admin)) -> dict:
    deps: Deps = request.app.state.deps
    if repo_id not in deps.repos:
        raise HTTPException(status_code=404, detail="unknown repository")
    return {"repo_id": repo_id, "deleted": ingestion_agent.delete_repo_index(deps.pool, repo_id)}


@app.get("/v1/index/runs", tags=["indexing"], summary="Ingestion run history (latest first)")
def index_runs(request: Request, _user: dict = Depends(require_user), limit: int = Query(default=50, ge=1, le=200)) -> list[dict]:
    with request.app.state.deps.pool.connection() as conn:
        rows = conn.execute("SELECT * FROM data.ingestion_runs ORDER BY id DESC LIMIT %s", (limit,)).fetchall()
    for r in rows:
        r["started_at"] = r["started_at"].isoformat()
    return rows


@app.get("/v1/secret-findings", tags=["security"],
         summary="Secret scanner findings: rule, file, line and a fingerprint. Values are never returned.")
def secret_findings(request: Request, _claims: dict = Depends(require_auditor)) -> list[dict]:
    with request.app.state.deps.pool.connection() as conn:
        return conn.execute(
            """SELECT repo_id, commit_sha, path, rule, line, fingerprint, action, found_at
               FROM data.secret_findings ORDER BY id DESC LIMIT 200""").fetchall()


@app.get("/v1/deployments", tags=["evidence"], summary="Deployments of repositories the caller may read (CI metadata)")
async def deployments(request: Request, authorization: str | None = Header(default=None)) -> list[dict]:
    decision = await authorize(request, authorization, ["ci"])
    deps: Deps = request.app.state.deps
    repos = decision["allowed_repos"]
    services = [deps.repos[r]["service_name"] for r in repos]
    with deps.pool.connection() as conn:
        rows = conn.execute(
            """SELECT deployment_id, repo_id, service, environment, commit_sha, previous_commit_sha, deployed_at,
                      ci_run_id, spec_version FROM data.deployments WHERE service = ANY(%s) ORDER BY deployed_at""",
            (services,)).fetchall()
    for r in rows:
        r["deployed_at"] = r["deployed_at"].isoformat()
    return rows


@app.get("/v1/telemetry/series", tags=["evidence"],
         summary="5xx-rate metric series for one route, with deployments, for an environment the caller may read")
async def telemetry_series(request: Request, service: str, environment: str, method: str = "POST",
                           route: str = "/v1/orders", authorization: str | None = Header(default=None)) -> dict:
    decision = await authorize(request, authorization, ["telemetry"], environments=[environment])
    deps: Deps = request.app.state.deps
    repos = [r for r in decision["allowed_repos"] if deps.repos[r]["service_name"] == service]
    if not repos or environment not in decision["allowed_environments"]:
        raise HTTPException(status_code=403, detail="service or environment outside your scope")
    with deps.pool.connection() as conn:
        points = conn.execute(
            """SELECT time_start AS time, value, deployment_id, trace_or_metric_ref AS ref FROM data.telemetry_evidence
               WHERE service=%s AND environment=%s AND name='http.server.5xx_rate'
                 AND attributes->>'http.route'=%s AND attributes->>'http.request.method'=%s ORDER BY time_start""",
            (service, environment, route, method)).fetchall()
        deps_rows = conn.execute(
            """SELECT deployment_id, deployed_at, commit_sha FROM data.deployments WHERE service=%s AND environment=%s
               ORDER BY deployed_at""", (service, environment)).fetchall()
    for p in points:
        p["time"] = p["time"].isoformat()
    for d in deps_rows:
        d["deployed_at"] = d["deployed_at"].isoformat()
    return {"service": service, "environment": environment, "route": f"{method} {route}", "points": points,
            "deployments": deps_rows}


@app.get("/v1/contracts/diff", tags=["evidence"], summary="Breaking and non-breaking changes between two spec versions")
async def contract_diff(request: Request, service: str, from_version: str, to_version: str,
                        authorization: str | None = Header(default=None)) -> dict:
    decision = await authorize(request, authorization, ["api"])
    deps: Deps = request.app.state.deps
    repo_ids = [r for r in decision["allowed_repos"] if deps.repos[r]["service_name"] == service]
    if not repo_ids:
        raise HTTPException(status_code=403, detail="service outside your scope")
    repo_id = repo_ids[0]
    old_commit = commit_for_spec(deps.pool, repo_id, from_version)
    new_commit = commit_for_spec(deps.pool, repo_id, to_version)
    if not old_commit or not new_commit:
        raise HTTPException(status_code=404, detail="spec version not indexed")
    changes = contract_changes(operations_for(deps.pool, repo_id, old_commit),
                               operations_for(deps.pool, repo_id, new_commit))
    return {"service": service, "from": from_version, "to": to_version,
            "breaking": [c for c in changes if c["breaking"]],
            "non_breaking": [c for c in changes if not c["breaking"]]}


@app.post("/v1/telemetry/import", tags=["telemetry"], summary="Import the telemetry fixture (validated and redacted)")
def import_telemetry(request: Request, _admin: dict = Depends(require_admin)) -> dict:
    deps: Deps = request.app.state.deps
    return ingestion_agent.load_telemetry(deps.pool, deps.settings.fixtures_dir)
