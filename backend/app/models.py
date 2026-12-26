"""Typed contracts shared by the control plane and the data plane.

Names follow the PRD (Chapter 95, section 6): CodeChunk, ApiOperation, TelemetryEvidence.
Access decisions and the signed envelope follow the same pattern as Chapter 91.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

Signal = Literal["code", "api", "doc", "ci", "telemetry"]
Label = Literal["verified", "hypothesis", "missing"]


class LoginRequest(BaseModel):
    user_id: str = Field(description="Demo identity id, e.g. dev-ana", examples=["dev-ana"])


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    subject_id: str
    display_name: str
    tenant_id: str
    roles: list[str]


class DecisionRequest(BaseModel):
    """Body of POST /v1/decisions. The subject comes from the verified user token, never from the body."""

    request_id: str
    requested_signals: list[str] = Field(default_factory=list)
    requested_repos: list[str] = Field(default_factory=list)
    requested_environments: list[str] = Field(default_factory=list)


class PolicyDecision(BaseModel):
    decision_id: str
    subject_id: str
    tenant_id: str
    roles: list[str]
    allow: bool
    reason_code: str
    policy_version: str
    allowed_repos: list[str]
    allowed_signals: list[str]
    allowed_environments: list[str]
    denied_repo_count: int
    acl_version: int
    obligations: list[str]
    issued_at: float
    expires_at: float


class SignedDecision(BaseModel):
    """Integrity-protected decision envelope. The data plane verifies it before any retrieval."""

    decision: PolicyDecision
    alg: str = "HMAC-SHA256"
    kid: str
    signature: str


class GrantRequest(BaseModel):
    subject_id: str = Field(min_length=3, max_length=64)


class RevokeRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=200)


class QueryRequest(BaseModel):
    question: str = Field(
        min_length=5,
        max_length=1000,
        examples=["Why does POST /v1/orders return 5xx since the last production deployment?"],
    )
    top_k: int = Field(default=5, ge=1, le=10)


class Citation(BaseModel):
    ref: str = Field(description="Stable reference. Code: repo@commit:path#symbol:Lstart-Lend. Telemetry: the event ref.")
    kind: Literal["code", "api", "doc", "ci", "telemetry", "contract"]
    repo_id: str | None = None
    commit_sha: str | None = None
    path: str | None = None
    symbol: str | None = None
    start_line: int | None = None
    end_line: int | None = None
    spec_version: str | None = None
    operation: str | None = None
    service: str | None = None
    environment: str | None = None
    time_start: str | None = None
    time_end: str | None = None
    signal_type: str | None = None
    deployment_id: str | None = None
    parser_version: str | None = None
    extraction_confidence: float | None = None
    excerpt: str = ""


class Claim(BaseModel):
    label: Label
    text: str
    confidence: float | None = Field(default=None, description="Only for hypotheses. Never set for verified facts.")
    citations: list[str] = Field(default_factory=list)
    validation_steps: list[str] = Field(default_factory=list)


class QueryResponse(BaseModel):
    request_id: str
    allowed: bool
    reason_code: str
    route: list[str] = Field(default_factory=list, description="Retrievers selected by the query router.")
    decision_id: str | None = None
    policy_version: str | None = None
    scope: dict = Field(default_factory=dict, description="Repos, signals and environments the caller may use.")
    summary: str | None = None
    claims: list[Claim] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    alignment: dict | None = None
    verification: dict = Field(default_factory=dict, description="Citation checks: how many were checked and which failed.")
    extraction_uncertainty: list[str] = Field(default_factory=list)
    index_versions: dict[str, str] = Field(default_factory=dict)
    model_id: str | None = None
    latency_ms: float


class IndexRequest(BaseModel):
    mode: Literal["full", "incremental"] = "incremental"
    to_commit: str | None = Field(default=None, description="Commit to index. Defaults to the repository head.")


class IndexRunOut(BaseModel):
    repo_id: str
    mode: str
    from_commit: str | None
    to_commit: str
    files_seen: int
    files_changed: int
    files_unchanged: int
    files_deleted: int
    files_blocked: int
    chunks_written: int
    api_operations: int
    stale_references: int
    secret_findings: int
