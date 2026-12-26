"""Access policy evaluation. Pure function: no database, no clock except the one passed in.

Scope = role signals (which kinds of evidence), role environments (which telemetry environments),
and repository grants (which repositories the subject may read). Revocation and tenant checks come first.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.models import DecisionRequest, PolicyDecision

OBLIGATIONS = ["redact_secrets", "cite_commit_and_line_range", "label_correlation_as_hypothesis_unless_validated"]


@dataclass(frozen=True)
class RepoRow:
    repo_id: str
    status: str
    acl_version: int


def evaluate(policy: dict, identity: dict, repos: list[RepoRow], grants: set[str], revoked: bool,
             request: DecisionRequest, now: float, ttl_seconds: int, decision_id: str) -> PolicyDecision:
    roles = [r for r in identity.get("roles", []) if r in policy["roles"]]
    if identity.get("tenant_id") not in policy.get("enabled_tenants", []):
        allow, reason = False, "TENANT_DISABLED"
    elif revoked:
        allow, reason = False, "SUBJECT_REVOKED"
    elif not roles:
        allow, reason = False, "NO_ROLE"
    else:
        allow, reason = True, "OK"

    signals: set[str] = set()
    environments: set[str] = set()
    for role in roles:
        signals.update(policy["roles"][role]["signals"])
        environments.update(policy["roles"][role]["environments"])

    active = [r for r in repos if r.status == "active"]
    allowed_repos = sorted(r.repo_id for r in active if r.repo_id in grants)
    if not allow:
        allowed_repos, signals, environments = [], set(), set()
    return PolicyDecision(
        decision_id=decision_id,
        subject_id=identity["sub"],
        tenant_id=identity.get("tenant_id", ""),
        roles=roles,
        allow=allow,
        reason_code=reason,
        policy_version=policy["version"],
        allowed_repos=allowed_repos,
        allowed_signals=sorted(signals),
        allowed_environments=sorted(environments),
        denied_repo_count=len(active) - len(allowed_repos) if allow else len(active),
        acl_version=max((r.acl_version for r in repos), default=0),
        obligations=list(OBLIGATIONS),
        issued_at=now,
        expires_at=now + ttl_seconds,
    )
