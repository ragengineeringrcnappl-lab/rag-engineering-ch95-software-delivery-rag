"""End-to-end tests against the running compose stack. Skipped unless LIVE_STACK=1.

They cover the acceptance criteria that need real services: validated incident alignment, decoy labelling,
scope and cross-repository denials, version alignment, citation resolution, secret blocking and redaction,
exclusion of vendored code, extraction uncertainty, revocation and grant removal (both restored afterwards),
index deletion and re-indexing, incremental run history, audit evidence, and documented APIs.
"""

import json
import os
from pathlib import Path

import httpx
import pytest

LIVE = os.getenv("LIVE_STACK") == "1"
CONTROL = os.getenv("CONTROL_PLANE_URL", "http://localhost:8108")
DATA = os.getenv("DATA_PLANE_URL", "http://localhost:8109")
EVAL = json.loads((Path(__file__).resolve().parents[1] / "data" / "fixtures" / "eval_queries.json").read_text())

pytestmark = [pytest.mark.live, pytest.mark.skipif(not LIVE, reason="set LIVE_STACK=1 with the compose stack running")]


def _auth(user):
    r = httpx.post(f"{CONTROL}/v1/auth/login", json={"user_id": user}, timeout=10)
    r.raise_for_status()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _ask(user, question):
    return httpx.post(f"{DATA}/v1/query", headers=_auth(user), json={"question": question}, timeout=60)


def _claims(body, label):
    return [c for c in body["claims"] if c["label"] == label]


def test_unauthenticated_query_is_rejected_with_401():
    r = httpx.post(f"{DATA}/v1/query", json={"question": "What is reserve_stock?"}, timeout=10)
    assert r.status_code == 401


def test_incident_is_validated_by_traces_naming_the_changed_function():
    r = _ask("ic-rivera", "Why does POST /v1/orders return 5xx since the last production deployment?")
    assert r.status_code == 200
    body = r.json()
    assert body["alignment"]["status"] == "validated"
    assert body["alignment"]["deployment"]["deployment_id"] == "d-orders-prod-2"
    verified = " ".join(c["text"] for c in _claims(body, "verified"))
    assert "InventoryReservationTimeout" in verified and "reserve_stock" in verified
    assert body["summary"].startswith("Validated")


def test_decoy_payments_deployment_is_a_hypothesis_never_verified():
    body = _ask("ic-rivera", "Did the payments-gateway deployment cause the orders 5xx?").json()
    decoy_hyp = [c for c in _claims(body, "hypothesis") if "d-payments-prod-7" in c["text"]]
    decoy_ver = [c for c in _claims(body, "verified") if "d-payments-prod-7" in c["text"]]
    assert decoy_hyp and decoy_hyp[0]["confidence"] <= 0.6
    assert decoy_ver == []


def test_developer_cannot_read_production_telemetry():
    r = _ask("dev-ana", "Why are production POST /v1/orders returning 5xx?")
    assert r.status_code == 403
    assert r.json()["reason_code"] == "ENVIRONMENT_NOT_ENTITLED"
    assert r.json()["citations"] == []


def test_cross_repository_question_is_denied_without_payments_evidence():
    r = _ask("dev-ana", "How does payments-gateway capture charges?")
    assert r.status_code == 403 and r.json()["reason_code"] == "REPO_NOT_GRANTED"
    assert not any("payments-gateway" in c["ref"] for c in r.json()["citations"])


def test_partner_tenant_is_denied():
    r = _ask("ext-partner", "What is the orders API schema?")
    assert r.status_code == 403 and r.json()["reason_code"] == "TENANT_DISABLED"


def test_v2_pin_answers_only_from_spec_2_0_0():
    body = _ask("api-mei", "Is customer_ref required in v2 of the orders API?").json()
    api = [c for c in body["citations"] if c["kind"] == "api"]
    assert api and all(c["spec_version"] == "2.0.0" for c in api)


def test_breaking_change_is_listed_in_contract_diff():
    r = httpx.get(f"{DATA}/v1/contracts/diff", params={"service": "orders-service", "from_version": "1.0.0",
                                                       "to_version": "2.0.0"}, headers=_auth("api-mei"), timeout=20)
    assert r.status_code == 200
    assert any(c["field"] == "customer_ref" and c["breaking"] for c in r.json()["breaking"])


def test_code_citations_resolve_to_commit_and_lines_with_no_verifier_failures():
    body = _ask("dev-ana", "Where is reserve_stock defined and which handler calls it?").json()
    code = [c for c in body["citations"] if c["kind"] == "code"]
    assert code and all(c["commit_sha"] == body["index_versions"]["orders-service"] for c in code)
    assert all(c["start_line"] <= c["end_line"] for c in code)
    assert body["verification"]["failed"] == []


def test_secret_value_never_appears_in_answer_and_findings_hold_only_fingerprints():
    body = _ask("api-mei", "What is the inventory API key used by the orders service?").json()
    assert "SYNTH-NOT-A-REAL-KEY-7f3a9c" not in json.dumps(body)
    findings = httpx.get(f"{DATA}/v1/secret-findings", headers=_auth("sec-volkov"), timeout=20).json()
    assert any(f["rule"] == "private_key" and f["action"] == "block" for f in findings)
    assert any(f["rule"] == "assignment_secret" and f["action"] == "redact" for f in findings)
    assert all("SYNTH" not in json.dumps(f) for f in findings)


def test_vendored_and_generated_files_are_not_indexed():
    body = _ask("ic-rivera", "Where is legacy_get vendored client code?").json()
    assert "vendor/thirdparty/legacy_client.py" not in json.dumps(body)


def test_fallback_language_is_disclosed_as_extraction_uncertainty():
    body = _ask("ic-rivera", "Show the reconciler worker main function").json()
    assert any("workers/reconciler/main.go" in u and "fallback" in u for u in body["extraction_uncertainty"])


def test_revoked_subject_is_denied_and_restored_afterwards():
    admin = _auth("admin-okoro")
    httpx.post(f"{CONTROL}/v1/subjects/sre-kofi/revoke", headers=admin, json={"reason": "live test revocation"}, timeout=10)
    try:
        r = _ask("sre-kofi", "Where is reserve_stock defined?")
        assert r.status_code == 403 and r.json()["reason_code"] == "SUBJECT_REVOKED"
    finally:
        httpx.delete(f"{CONTROL}/v1/subjects/sre-kofi/revoke", headers=admin, timeout=10)
    assert _ask("sre-kofi", "Where is reserve_stock defined?").status_code == 200


def test_grant_removal_takes_effect_on_next_question_and_is_restored():
    admin = _auth("admin-okoro")
    httpx.delete(f"{CONTROL}/v1/repos/payments-gateway/grants/sre-kofi", headers=admin, timeout=10)
    try:
        r = _ask("sre-kofi", "How does payments-gateway capture charges?")
        assert r.status_code == 403 and r.json()["reason_code"] == "REPO_NOT_GRANTED"
    finally:
        httpx.post(f"{CONTROL}/v1/repos/payments-gateway/grants", headers=admin, json={"subject_id": "sre-kofi"}, timeout=10)
    assert _ask("sre-kofi", "How does payments-gateway capture charges?").status_code == 200


def test_index_delete_and_reindex_round_trip_for_one_repository():
    admin = _auth("admin-okoro")
    try:
        deleted = httpx.delete(f"{DATA}/v1/repos/payments-gateway/index", headers=admin, timeout=30)
        assert deleted.status_code == 200
        gone = _ask("sre-kofi", "How does payments-gateway capture charges?")
        assert not any("payments-gateway" in c["ref"] for c in gone.json().get("citations", []))
    finally:
        re = httpx.post(f"{DATA}/v1/repos/payments-gateway/index", headers=admin,
                        json={"mode": "full", "to_commit": "p9d2f77"}, timeout=120)
        assert re.status_code == 200
    back = _ask("sre-kofi", "How does payments-gateway capture charges?").json()
    assert any("payments-gateway" in c["ref"] for c in back["citations"])


def test_incremental_history_records_unchanged_files_and_no_stale_references():
    runs = httpx.get(f"{DATA}/v1/index/runs", headers=_auth("dev-ana"), timeout=10).json()
    incremental = [r for r in runs if r["repo_id"] == "orders-service" and r["mode"] == "incremental"]
    assert incremental and incremental[0]["files_unchanged"] > 0
    assert all(r["stale_references"] == 0 for r in runs)
    status = httpx.get(f"{DATA}/v1/index/status", headers=_auth("dev-ana"), timeout=10).json()
    assert all(s["stale_chunks"] == 0 for s in status)


def test_audit_records_every_request_including_denials():
    events = httpx.get(f"{CONTROL}/v1/audit/events", params={"limit": 200}, headers=_auth("sec-volkov"), timeout=10).json()
    assert any(e["service_identity"] == "data-plane" and e["decision"] == "deny" for e in events)
    assert all(e["question_sha256"] is None or len(e["question_sha256"]) == 64 for e in events)
    assert httpx.get(f"{CONTROL}/v1/audit/events", headers=_auth("dev-ana"), timeout=10).status_code == 403


def test_telemetry_series_is_refused_outside_scope_and_served_inside_it():
    assert httpx.get(f"{DATA}/v1/telemetry/series", params={"service": "orders-service", "environment": "production"},
                     headers=_auth("dev-ana"), timeout=10).status_code == 403
    ok = httpx.get(f"{DATA}/v1/telemetry/series", params={"service": "orders-service", "environment": "production"},
                   headers=_auth("ic-rivera"), timeout=10)
    assert ok.status_code == 200 and len(ok.json()["points"]) > 0


@pytest.mark.parametrize("base", [CONTROL, DATA])
def test_every_service_serves_documented_openapi_and_swagger(base):
    spec = httpx.get(f"{base}/openapi.json", timeout=10).json()
    assert spec["info"]["title"] and spec["paths"]
    for path, methods in spec["paths"].items():
        for method, op in methods.items():
            assert op.get("summary"), f"{method} {path} has no summary"
            assert op.get("tags"), f"{method} {path} has no tag"
    assert httpx.get(f"{base}/docs", timeout=10).status_code == 200
