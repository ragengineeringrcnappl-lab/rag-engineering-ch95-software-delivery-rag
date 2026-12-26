"""Shared helpers for unit tests. No database or network access is needed."""

from __future__ import annotations

import time
from pathlib import Path

from app.control_plane.policy_engine import RepoRow, evaluate
from app.ingestion import connector
from app.models import DecisionRequest
from app.security.envelope import sign_decision

FIXTURES = Path(__file__).resolve().parents[1] / "data" / "fixtures"
KEY = "unit-test-signing-key-0123456789abcdef"
NOW = 1_900_000_000.0
POLICY = connector.load_access_policy(str(FIXTURES))
REPOS = [RepoRow("orders-service", "active", 1), RepoRow("payments-gateway", "active", 1)]
IDENTITIES = {i["sub"]: i for i in connector.load_identities(str(FIXTURES))}


def decide(sub: str, *, grants=None, revoked=False, repos=None, now=NOW, tenant=None, roles=None):
    identity = dict(IDENTITIES[sub]) if sub in IDENTITIES else {"sub": sub, "tenant_id": "acme-eng", "roles": []}
    if tenant:
        identity["tenant_id"] = tenant
    if roles is not None:
        identity["roles"] = roles
    granted = set(IDENTITIES.get(sub, {}).get("repo_grants", [])) if grants is None else set(grants)
    body = DecisionRequest(request_id="req-unit")
    return evaluate(POLICY, identity, repos or REPOS, granted, revoked, body, now, 300, "dec-unit")


def decision_dict(sub: str, **kwargs) -> dict:
    return decide(sub, **kwargs).model_dump()


def signed(sub: str, **kwargs):
    return sign_decision(decide(sub, **kwargs), KEY)


def live_now() -> float:
    return time.time()
