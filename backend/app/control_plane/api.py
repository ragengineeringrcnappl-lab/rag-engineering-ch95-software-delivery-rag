"""Control plane API: identity, repository catalog, grants, revocation, signed decisions and audit reads.

Run: uvicorn app.control_plane.api:app --port 8001
Docs: http://localhost:8001/docs (Swagger)   http://localhost:8001/redoc
"""

from __future__ import annotations

import hmac
import time
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from app.audit.store import AuditStore
from app.config import load_settings
from app.control_plane.identity_store import IdentityStore
from app.control_plane.policy_engine import RepoRow, evaluate
from app.ingestion import connector
from app.models import DecisionRequest, GrantRequest, LoginRequest, RevokeRequest, SignedDecision, TokenResponse
from app.security.envelope import sign_decision
from app.security.tokens import TokenError, verify_token

TAGS = [
    {"name": "auth", "description": "Demo login. Issues a signed token for a fixture identity."},
    {"name": "repos", "description": "Repository catalog: sensitivity, status, and who may read each repository."},
    {"name": "access", "description": "Grants, revocation, the policy and the access matrix (admin and auditor roles)."},
    {"name": "decisions", "description": "Signed access decisions. Called by the data plane, never by a browser."},
    {"name": "audit", "description": "Append-only audit events. Readable by security and platform roles only."},
    {"name": "health", "description": "Liveness."},
]


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = load_settings()
    pool = ConnectionPool(settings.database_url, min_size=1, max_size=8, open=True, timeout=30,
                          kwargs={"row_factory": dict_row})
    policy = connector.load_access_policy(settings.fixtures_dir)
    identities = IdentityStore(settings.fixtures_dir)
    with pool.connection() as conn:
        for manifest in connector.list_repo_manifests(settings.fixtures_dir):
            conn.execute(
                """INSERT INTO control.repositories (repo_id, service_name, display_name, sensitivity)
                   VALUES (%s,%s,%s,%s) ON CONFLICT (repo_id) DO NOTHING""",
                (manifest["repo_id"], manifest["service_name"], manifest["display_name"], manifest["sensitivity"]),
            )
        if conn.execute("SELECT count(*) AS n FROM control.repo_grants").fetchone()["n"] == 0:
            for identity in identities.all():
                for repo_id in identity["repo_grants"]:
                    conn.execute("INSERT INTO control.repo_grants (repo_id, subject_id) VALUES (%s,%s) "
                                 "ON CONFLICT DO NOTHING", (repo_id, identity["sub"]))
    app.state.settings = settings
    app.state.pool = pool
    app.state.policy = policy
    app.state.identities = identities
    app.state.audit = AuditStore(pool)
    yield
    pool.close()


app = FastAPI(
    title="Software Delivery RAG — Control Plane",
    version="1.0.0",
    summary="Identity, repository access, revocation and signed decisions (Chapter 95).",
    description=(
        "The control plane decides which repositories, signals (code, api, doc, ci, telemetry) and environments "
        "a caller may use. The data plane verifies the signed decision before it retrieves anything."
    ),
    openapi_tags=TAGS,
    lifespan=lifespan,
)


def _bearer(authorization: str | None) -> str:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="missing bearer token")
    return authorization[len("Bearer "):]


def current_user(request: Request, authorization: str | None = Header(default=None)) -> dict:
    try:
        return verify_token(_bearer(authorization), request.app.state.settings.identity_secret)
    except TokenError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


def _require_role(request: Request, claims: dict, roles: list[str], message: str) -> None:
    if not set(claims.get("roles", [])) & set(roles):
        raise HTTPException(status_code=403, detail=message)


def require_admin(request: Request, claims: dict = Depends(current_user)) -> dict:
    _require_role(request, claims, request.app.state.policy["admin_roles"], "platform_admin role is required")
    return claims


def require_auditor(request: Request, claims: dict = Depends(current_user)) -> dict:
    _require_role(request, claims, request.app.state.policy["audit_roles"],
                  "security_engineer or platform_admin role is required")
    return claims


def require_service(request: Request, x_service_secret: str | None = Header(default=None)) -> None:
    if not x_service_secret or not hmac.compare_digest(x_service_secret, request.app.state.settings.service_secret):
        raise HTTPException(status_code=401, detail="service authentication failed")


@app.get("/health", tags=["health"], summary="Liveness")
def health() -> dict:
    return {"status": "ok", "service": "control-plane"}


@app.post("/v1/auth/login", tags=["auth"], response_model=TokenResponse,
          summary="Demo login for a fixture identity",
          responses={403: {"description": "Demo identities are disabled"}, 404: {"description": "Unknown identity"}})
def login(body: LoginRequest, request: Request) -> TokenResponse:
    settings = request.app.state.settings
    if not settings.demo_identity_enabled:
        raise HTTPException(status_code=403, detail="demo identities are disabled")
    issued = request.app.state.identities.login(body.user_id, settings.identity_secret)
    if issued is None:
        raise HTTPException(status_code=404, detail="unknown identity")
    token, claims = issued
    return TokenResponse(access_token=token, expires_in=3600, subject_id=claims["sub"],
                         display_name=claims["display_name"], tenant_id=claims["tenant_id"], roles=claims["roles"])


@app.get("/v1/repos", tags=["repos"], summary="Repository catalog with sensitivity, status and grant count")
def list_repos(request: Request, _claims: dict = Depends(current_user)) -> list[dict]:
    with request.app.state.pool.connection() as conn:
        rows = conn.execute(
            """SELECT r.repo_id, r.service_name, r.display_name, r.sensitivity, r.status, r.acl_version,
                      (SELECT count(*) FROM control.repo_grants g WHERE g.repo_id = r.repo_id) AS grant_count
               FROM control.repositories r ORDER BY r.repo_id""").fetchall()
    return rows


@app.post("/v1/repos/{repo_id}/grants", tags=["access"], summary="Grant a subject read access to a repository",
          responses={403: {"description": "platform_admin required"}, 404: {"description": "Unknown repository"}})
def grant(repo_id: str, body: GrantRequest, request: Request, claims: dict = Depends(require_admin)) -> dict:
    with request.app.state.pool.connection() as conn:
        with conn.transaction():
            if conn.execute("SELECT 1 FROM control.repositories WHERE repo_id=%s", (repo_id,)).fetchone() is None:
                raise HTTPException(status_code=404, detail="unknown repository")
            conn.execute("INSERT INTO control.repo_grants (repo_id, subject_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                         (repo_id, body.subject_id))
            conn.execute("UPDATE control.repositories SET acl_version = acl_version + 1, updated_at = now() WHERE repo_id=%s",
                         (repo_id,))
    request.app.state.audit.record(request_id=uuid.uuid4().hex, service_identity="control-plane", resource=repo_id,
                                   action="grant", decision="allow", subject_id=claims["sub"],
                                   detail={"granted_to": body.subject_id})
    return {"repo_id": repo_id, "subject_id": body.subject_id, "granted": True}


@app.delete("/v1/repos/{repo_id}/grants/{subject_id}", tags=["access"],
            summary="Remove a subject's read access. Takes effect on the next decision (no cache).")
def revoke_grant(repo_id: str, subject_id: str, request: Request, claims: dict = Depends(require_admin)) -> dict:
    with request.app.state.pool.connection() as conn:
        with conn.transaction():
            cur = conn.execute("DELETE FROM control.repo_grants WHERE repo_id=%s AND subject_id=%s",
                               (repo_id, subject_id))
            conn.execute("UPDATE control.repositories SET acl_version = acl_version + 1, updated_at = now() WHERE repo_id=%s",
                         (repo_id,))
    request.app.state.audit.record(request_id=uuid.uuid4().hex, service_identity="control-plane", resource=repo_id,
                                   action="revoke_grant", decision="allow", subject_id=claims["sub"],
                                   detail={"removed": subject_id, "rows": cur.rowcount})
    return {"repo_id": repo_id, "subject_id": subject_id, "removed": cur.rowcount == 1}


@app.post("/v1/repos/{repo_id}/archive", tags=["repos"], summary="Archive a repository (removes it from every scope)")
def archive(repo_id: str, request: Request, claims: dict = Depends(require_admin)) -> dict:
    return _set_status(request, repo_id, "archived", claims)


@app.post("/v1/repos/{repo_id}/restore", tags=["repos"], summary="Restore an archived repository")
def restore(repo_id: str, request: Request, claims: dict = Depends(require_admin)) -> dict:
    return _set_status(request, repo_id, "active", claims)


def _set_status(request: Request, repo_id: str, status: str, claims: dict) -> dict:
    with request.app.state.pool.connection() as conn:
        cur = conn.execute("UPDATE control.repositories SET status=%s, acl_version = acl_version + 1, updated_at=now() "
                           "WHERE repo_id=%s", (status, repo_id))
    if cur.rowcount != 1:
        raise HTTPException(status_code=404, detail="unknown repository")
    request.app.state.audit.record(request_id=uuid.uuid4().hex, service_identity="control-plane", resource=repo_id,
                                   action=f"set_status_{status}", decision="allow", subject_id=claims["sub"])
    return {"repo_id": repo_id, "status": status}


@app.post("/v1/subjects/{subject_id}/revoke", tags=["access"], summary="Revoke every decision for a subject")
def revoke_subject(subject_id: str, body: RevokeRequest, request: Request, claims: dict = Depends(require_admin)) -> dict:
    with request.app.state.pool.connection() as conn:
        conn.execute(
            """INSERT INTO control.revoked_subjects (subject_id, reason, revoked_by) VALUES (%s,%s,%s)
               ON CONFLICT (subject_id) DO UPDATE SET reason=EXCLUDED.reason, revoked_by=EXCLUDED.revoked_by,
               revoked_at=now()""", (subject_id, body.reason, claims["sub"]))
    request.app.state.audit.record(request_id=uuid.uuid4().hex, service_identity="control-plane", resource="subject",
                                   action="revoke", decision="allow", subject_id=claims["sub"],
                                   detail={"subject": subject_id, "reason": body.reason})
    return {"subject_id": subject_id, "revoked": True}


@app.delete("/v1/subjects/{subject_id}/revoke", tags=["access"], summary="Lift a subject revocation")
def restore_subject(subject_id: str, request: Request, claims: dict = Depends(require_admin)) -> dict:
    with request.app.state.pool.connection() as conn:
        conn.execute("DELETE FROM control.revoked_subjects WHERE subject_id=%s", (subject_id,))
    request.app.state.audit.record(request_id=uuid.uuid4().hex, service_identity="control-plane", resource="subject",
                                   action="unrevoke", decision="allow", subject_id=claims["sub"],
                                   detail={"subject": subject_id})
    return {"subject_id": subject_id, "revoked": False}


@app.get("/v1/access/policy", tags=["access"], summary="Role scopes and enabled tenants (the active policy)")
def policy(request: Request, _claims: dict = Depends(current_user)) -> dict:
    return request.app.state.policy


@app.get("/v1/access/matrix", tags=["access"], summary="Repository to subjects matrix, with revocations")
def matrix(request: Request, _claims: dict = Depends(require_auditor)) -> dict:
    with request.app.state.pool.connection() as conn:
        grants = conn.execute("SELECT repo_id, subject_id FROM control.repo_grants ORDER BY repo_id, subject_id").fetchall()
        revoked = [r["subject_id"] for r in conn.execute("SELECT subject_id FROM control.revoked_subjects").fetchall()]
    by_repo: dict[str, list[str]] = {}
    for row in grants:
        by_repo.setdefault(row["repo_id"], []).append(row["subject_id"])
    return {"policy_version": request.app.state.policy["version"], "grants": by_repo, "revoked_subjects": revoked}


@app.post("/v1/decisions", tags=["decisions"], response_model=SignedDecision,
          summary="Issue a signed decision for the caller (called by the data plane)",
          responses={401: {"description": "User token or service secret missing or invalid"}})
def decide(body: DecisionRequest, request: Request, claims: dict = Depends(current_user),
           _service: None = Depends(require_service)) -> SignedDecision:
    state = request.app.state
    identity = state.identities.get(claims["sub"]) or {"sub": claims["sub"], "tenant_id": claims.get("tenant_id"),
                                                       "roles": claims.get("roles", [])}
    with state.pool.connection() as conn:
        repos = [RepoRow(r["repo_id"], r["status"], r["acl_version"])
                 for r in conn.execute("SELECT repo_id, status, acl_version FROM control.repositories").fetchall()]
        grants = {r["repo_id"] for r in conn.execute(
            "SELECT repo_id FROM control.repo_grants WHERE subject_id=%s", (claims["sub"],)).fetchall()}
        revoked = conn.execute("SELECT 1 FROM control.revoked_subjects WHERE subject_id=%s",
                               (claims["sub"],)).fetchone() is not None
    now = time.time()
    decision = evaluate(state.policy, {**identity, "sub": claims["sub"], "roles": claims.get("roles", [])},
                        repos, grants, revoked, body, now, state.settings.decision_ttl_seconds, uuid.uuid4().hex)
    envelope = sign_decision(decision, state.settings.decision_signing_key)
    state.audit.record(request_id=body.request_id, service_identity="control-plane", resource="decision",
                       action="issue", decision="allow" if decision.allow else "deny",
                       subject_id=claims["sub"], tenant_id=decision.tenant_id, decision_id=decision.decision_id,
                       policy_version=decision.policy_version, reason_code=decision.reason_code,
                       detail={"repos": decision.allowed_repos, "signals": decision.allowed_signals,
                               "environments": decision.allowed_environments})
    return envelope


@app.get("/v1/audit/events", tags=["audit"], summary="Latest audit events (newest first)")
def audit_events(request: Request, limit: int = 100, _claims: dict = Depends(require_auditor)) -> list[dict]:
    limit = max(1, min(limit, 500))
    return request.app.state.audit.list_events(limit)
