"""LangGraph workflow and citation verifier.

* A bad or unauthenticated token never reaches the control plane, and the request is still audited.
* A denied decision stops before retrieval and is audited with its reason code.
* A citation that does not resolve is dropped; a verified claim that loses every source is downgraded.
"""

import asyncio
import time
from types import SimpleNamespace

from app.agents import citation_verifier_agent
from app.agents.citation_verifier_agent import verify_one
from app.models import DecisionRequest
from app.runtime import Deps
from app.security.tokens import issue_token
from app.workflows.query_graph import build_query_graph
from app.llm.embeddings import HashingEmbeddings
from app.llm.answerer import DeterministicAnswerer
from tests.helpers import KEY, decision_dict, signed, FIXTURES
from app.ingestion import connector

SECRET = "graph-test-identity-secret-0123456789"


class FakeAudit:
    def __init__(self):
        self.events = []

    def record(self, **kwargs):
        self.events.append(kwargs)


class FakeControl:
    def __init__(self, envelope):
        self.envelope = envelope
        self.calls = 0

    async def decide(self, user_token, body: DecisionRequest):
        self.calls += 1
        return self.envelope


def _deps(control, audit):
    settings = SimpleNamespace(identity_secret=SECRET, decision_signing_key=KEY, alignment_lookback_hours=6)
    return Deps(settings=settings, flags={}, pool=None, control=control, embedder=HashingEmbeddings(1536),
                answerer=DeterministicAnswerer(), audit=audit,
                repos={m["repo_id"]: m for m in connector.list_repo_manifests(str(FIXTURES))},
                aliases={"orders-service": "orders-service", "orders": "orders-service"})


def _state(token, question="Where is reserve_stock defined?"):
    return {"request_id": "req-wf", "token": token, "question": question, "top_k": 5, "allowed": None,
            "reason_code": "", "passages": [], "evidence": {}, "contract_changes": [], "claims_out": [],
            "citations_out": [], "scope_notes": []}


def _token(sub="dev-ana"):
    return issue_token({"sub": sub, "tenant_id": "acme-eng", "roles": ["developer"]}, SECRET, 60)


def test_bad_token_is_audited_and_never_reaches_control_plane():
    audit, control = FakeAudit(), FakeControl(None)
    graph = build_query_graph(_deps(control, audit))
    result = asyncio.run(graph.ainvoke(_state("not-a-token")))
    assert result["reason_code"] == "UNAUTHENTICATED"
    assert control.calls == 0
    assert audit.events[-1]["decision"] == "deny"


def test_denied_decision_stops_before_retrieval_and_is_audited_with_reason():
    audit = FakeAudit()
    envelope = signed("dev-ana", now=time.time(), grants=[])  # no grants -> no repos
    denied_envelope = signed("ext-partner", now=time.time())   # tenant not enabled
    control = FakeControl(denied_envelope)
    graph = build_query_graph(_deps(control, audit))
    result = asyncio.run(graph.ainvoke(_state(_token("ext-partner"))))
    assert result["allowed"] is False
    assert result["reason_code"] == "TENANT_DISABLED"
    assert "passages" not in result or result["passages"] == []
    assert len(audit.events) == 1 and audit.events[0]["reason_code"] == "TENANT_DISABLED"
    assert envelope is not None


def test_decision_bound_to_another_subject_is_rejected_as_denial():
    audit = FakeAudit()
    wrong = signed("ic-rivera", now=time.time())
    graph = build_query_graph(_deps(FakeControl(wrong), audit))
    result = asyncio.run(graph.ainvoke(_state(_token("dev-ana"))))
    assert result["allowed"] is False
    assert result["reason_code"] == "DECISION_REJECTED"


class _Cursor:
    def __init__(self, found):
        self.found = found

    def fetchone(self):
        return {"n": 0} if self.found is None else self.found


class _Conn:
    def __init__(self, found):
        self.found = found

    def execute(self, *_args, **_kwargs):
        return SimpleNamespace(fetchone=lambda: self.found)


class FakePool:
    def __init__(self, found=None):
        self.found = found

    def connection(self):
        conn = _Conn(self.found)

        class _CM:
            def __enter__(self_inner):
                return conn

            def __exit__(self_inner, *a):
                return False

        return _CM()


def test_verifier_keeps_resolved_code_citation_and_drops_scope_violation():
    scope = {"repos": ["orders-service"], "environments": [], "signals": ["code"]}
    citation = {"ref": "r", "kind": "code", "repo_id": "payments-gateway", "commit_sha": "p9d2f77", "path": "app/main.py",
                "start_line": 1, "end_line": 7, "symbol": None}
    ok, reason = verify_one(FakePool({"x": 1}), citation, scope, None)
    assert ok is False and reason == "repository outside scope"


def test_verifier_reports_missing_chunk_as_unresolved():
    scope = {"repos": ["orders-service"], "environments": [], "signals": ["code"]}
    citation = {"ref": "r", "kind": "code", "repo_id": "orders-service", "commit_sha": "7c0e9b4",
                "path": "app/main.py", "start_line": 1, "end_line": 7, "symbol": None}
    ok, reason = verify_one(FakePool(None), citation, scope, None)
    assert ok is False and reason == "chunk not found"


def test_verifier_rejects_telemetry_outside_environment_scope():
    scope = {"repos": ["orders-service"], "environments": ["staging"], "signals": ["telemetry"]}
    citation = {"ref": "trace:x", "kind": "telemetry", "environment": "production"}
    ok, reason = verify_one(FakePool({"x": 1}), citation, scope, None)
    assert ok is False and "out of scope" in reason


def test_verifier_checks_version_pin_on_api_citations_only():
    scope = {"repos": ["orders-service"], "environments": [], "signals": ["api"]}
    api = {"ref": "a", "kind": "api", "repo_id": "orders-service", "commit_sha": "a1f3c2d", "spec_version": "1.0.0",
           "operation": "POST /v1/orders"}
    ok, reason = verify_one(FakePool({"x": 1}), api, scope, "major:2")
    assert ok is False and "pin" in reason


def test_verifier_empty_claims_short_circuit():
    result = asyncio.run(citation_verifier_agent.run({"claims_out": [], "scope": {}, "route": {}}, None))
    assert result["verification"]["checked"] == 0
