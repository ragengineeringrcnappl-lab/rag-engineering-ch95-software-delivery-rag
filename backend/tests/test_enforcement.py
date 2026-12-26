"""Enforcement: cross-repository restriction, environment restriction, signal restriction and disclosure."""

from app.agents.enforcement_agent import compute_scope
from tests.helpers import decision_dict


def route(modalities, repos=(), env=None):
    return {"modalities": list(modalities), "repo_mentions": list(repos), "environment": env}


def test_denied_decision_stops_before_any_scope():
    d = decision_dict("dev-ana", revoked=True)
    allowed, reason, scope, _ = compute_scope(route(["code"]), d)
    assert allowed is False and reason == "SUBJECT_REVOKED" and scope == {}


def test_named_ungranted_repo_is_denied_for_developer():
    d = decision_dict("dev-ana")
    allowed, reason, _, _ = compute_scope(route(["code"], repos=["payments-gateway"]), d)
    assert (allowed, reason) == (False, "REPO_NOT_GRANTED")


def test_mixed_named_repos_exclude_the_ungranted_one_and_disclose_it():
    d = decision_dict("ic-rivera", grants=["orders-service"])
    allowed, reason, scope, notes = compute_scope(route(["code"], repos=["orders-service", "payments-gateway"]), d)
    assert allowed and reason == "OK"
    assert scope["repos"] == ["orders-service"]
    assert any("excluded" in n for n in notes)


def test_unnamed_repo_scope_is_everything_granted():
    d = decision_dict("ic-rivera")
    _, _, scope, _ = compute_scope(route(["code"]), d)
    assert scope["repos"] == ["orders-service", "payments-gateway"]


def test_developer_cannot_name_production_telemetry():
    d = decision_dict("dev-ana")
    allowed, reason, _, _ = compute_scope(route(["telemetry"], env="production"), d)
    assert (allowed, reason) == (False, "ENVIRONMENT_NOT_ENTITLED")


def test_developer_without_environment_falls_back_to_staging_and_discloses_it():
    d = decision_dict("dev-ana")
    allowed, _, scope, notes = compute_scope(route(["code", "telemetry"]), d)
    assert allowed and scope["environments"] == ["staging"]
    assert any("production telemetry is outside" in n for n in notes)


def test_signal_outside_role_is_dropped_and_disclosed():
    d = decision_dict("sec-volkov")
    allowed, _, scope, notes = compute_scope(route(["code", "telemetry"]), d)
    assert allowed and "telemetry" not in scope["signals"]
    assert any("telemetry evidence is outside" in n for n in notes)


def test_request_with_no_allowed_signal_is_denied():
    d = decision_dict("mgr-tan")
    allowed, reason, _, _ = compute_scope(route(["code"]), d)
    assert (allowed, reason) == (False, "SIGNAL_NOT_ENTITLED")


def test_no_repos_granted_is_denied_as_repo_not_granted():
    d = decision_dict("mgr-tan")
    allowed, reason, _, _ = compute_scope(route(["doc"]), d)
    assert (allowed, reason) == (False, "REPO_NOT_GRANTED")
