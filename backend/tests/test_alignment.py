"""Evidence alignment: the labelling rule. Verified only when a trace or log validates the link;
correlation without validation is a hypothesis; decoys are hypotheses; missing evidence is disclosed."""

from datetime import datetime, timedelta, timezone

from app.agents.alignment_agent import align

T0 = datetime(2026, 12, 20, 4, 5, tzinfo=timezone.utc)
DEP = {"deployment_id": "d-prod-2", "service": "orders-service", "environment": "production",
       "commit_sha": "7c0e9b4", "previous_commit_sha": "a1f3c2d", "deployed_at": T0}
DECOY = {"deployment_id": "d-pay-7", "service": "payments-gateway", "environment": "production",
         "commit_sha": "p9d2f77", "previous_commit_sha": "p4e8a10", "deployed_at": T0 + timedelta(minutes=3)}
CHANGED = {"name": "reserve_stock", "qual": "reserve_stock", "path": "app/services/inventory.py", "kind": "function",
           "start_line": 21, "end_line": 26, "reachable": True, "ref": "code:orders@7c0e9b4:app/services/inventory.py#reserve_stock:L21-L26"}
CONTEXT = {"d-prod-2": {"commit": "7c0e9b4", "repo_id": "orders-service", "changed": [CHANGED], "contract": []}}


def metric(minutes, value, dep="d-prod-2", env="production", service="orders-service"):
    t = T0 + timedelta(minutes=minutes)
    return {"signal_type": "metric", "name": "http.server.5xx_rate", "service": service, "environment": env,
            "deployment_id": dep, "time": t, "value": value, "ref": f"metric:{service}:{env}:{minutes}",
            "attributes": {"http.route": "/v1/orders", "http.request.method": "POST"}}


def trace(minutes, exc="InventoryReservationTimeout", fn="reserve_stock", path="app/services/inventory.py",
          status=500, dep="d-prod-2", sample_rate=0.1):
    return {"signal_type": "trace", "service": "orders-service", "environment": "production", "deployment_id": dep,
            "time": T0 + timedelta(minutes=minutes), "value": None, "ref": f"trace:{minutes}-{fn}-{dep}",
            "sampling_metadata": {"sample_rate": sample_rate, "sampled": True},
            "attributes": {"http.route": "/v1/orders", "http.response.status_code": status,
                           "code.function": fn, "code.filepath": path, "exception.type": exc}}


def series(spike=True):
    rows = [metric(-10, 0.004), metric(-5, 0.005)]
    rows += [metric(2, 0.006), metric(10, 0.11 if spike else 0.002), metric(15, 0.12 if spike else 0.002)]
    return rows


def run(telemetry, deployments=(DEP,), others=(), context=CONTEXT):
    return align(service="orders-service", env="production", method="POST", path="/v1/orders",
                 telemetry=telemetry, deployments=list(deployments), context=context,
                 other_deployments=list(others), lookback_hours=6)


def test_validated_when_failing_trace_names_the_changed_reachable_function():
    result = run(series() + [trace(11), trace(12)])
    assert result["status"] == "validated"
    assert result["validated_links"][0]["symbol"] == "reserve_stock"
    verified = [c for c in result["claims"] if c["label"] == "verified"]
    assert any("InventoryReservationTimeout" in c["text"] for c in verified)


def test_correlation_without_trace_stays_hypothesis_and_never_verified():
    result = run(series())
    assert result["status"] == "unvalidated"
    hyps = [c for c in result["claims"] if c["label"] == "hypothesis"]
    assert hyps and all("confirmed cause" in c["text"] or "candidate" in c["text"] for c in hyps)
    assert all("confidence" in c and c["confidence"] <= 0.6 for c in hyps)
    assert not any(c["label"] == "verified" and "InventoryReservationTimeout" in c["text"] for c in result["claims"])


def test_trace_from_another_deployment_does_not_validate():
    result = run(series() + [trace(11, dep="d-old")])
    assert result["status"] == "unvalidated"


def test_trace_naming_a_different_file_does_not_validate():
    result = run(series() + [trace(11, path="app/other.py")])
    assert result["status"] == "unvalidated"


def test_successful_trace_does_not_validate():
    result = run(series() + [trace(11, status=201, exc=None)])
    assert result["status"] == "unvalidated"


def test_no_spike_is_reported_as_verified_absence_not_as_an_incident():
    result = run(series(spike=False))
    assert result["status"] == "no_spike"
    assert result["claims"][0]["label"] == "verified"


def test_no_telemetry_in_scope_is_missing_evidence():
    result = run([])
    assert result["status"] == "no_telemetry"
    assert result["claims"][0]["label"] == "missing"


def test_no_deployment_before_spike_is_missing_evidence():
    late = DEP | {"deployed_at": T0 + timedelta(hours=1)}
    result = run(series(), deployments=[late])
    assert result["status"] == "no_deployment"


def test_time_aligned_decoy_deployment_is_a_low_confidence_hypothesis():
    result = run(series(), others=[DECOY])
    decoy = [c for c in result["claims"] if "d-pay-7" in c["text"]]
    assert decoy and decoy[0]["label"] == "hypothesis" and decoy[0]["confidence"] == 0.2
    assert "not a cause" in decoy[0]["text"]


def test_sampling_limits_are_disclosed_as_missing_evidence():
    result = run(series() + [trace(11)])
    assert any(c["label"] == "missing" and "sampled" in c["text"] for c in result["claims"])


def test_breaking_contract_change_is_verified_fact_not_cause():
    ctx = {"d-prod-2": {**CONTEXT["d-prod-2"], "contract": [
        {"kind": "required_field_added", "operation": "POST /v1/orders", "field": "customer_ref", "breaking": True,
         "detail": "customer_ref is now required", "from": "1.0.0", "to": "2.0.0", "service": "orders-service",
         "ref": "contract:orders-service:1.0.0->2.0.0:POST /v1/orders:customer_ref"}]}}
    result = run(series(), context=ctx)
    contract = [c for c in result["claims"] if "Contract fact" in c["text"]]
    assert contract and contract[0]["label"] == "verified"
    assert "not the 5xx" in contract[0]["text"]


def test_hypotheses_are_sorted_after_verified_claims_by_the_caller_contract():
    result = run(series(), others=[DECOY])
    labels = [c["label"] for c in result["claims"]]
    assert labels.index("verified") < labels.index("hypothesis")
