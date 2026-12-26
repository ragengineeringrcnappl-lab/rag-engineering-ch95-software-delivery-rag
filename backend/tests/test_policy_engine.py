"""Policy evaluation: role scope, repository grants, tenant, revocation and archived repositories."""

from app.control_plane.policy_engine import RepoRow
from tests.helpers import REPOS, decide


def test_developer_gets_only_granted_repo_and_staging():
    d = decide("dev-ana")
    assert d.allow and d.reason_code == "OK"
    assert d.allowed_repos == ["orders-service"]
    assert d.allowed_environments == ["staging"]
    assert d.denied_repo_count == 1


def test_incident_commander_gets_both_repos_and_both_environments():
    d = decide("ic-rivera")
    assert d.allowed_repos == ["orders-service", "payments-gateway"]
    assert d.allowed_environments == ["production", "staging"]


def test_engineering_manager_has_documents_only_and_no_repos():
    d = decide("mgr-tan")
    assert d.allowed_signals == ["doc"]
    assert d.allowed_repos == []


def test_security_engineer_cannot_read_telemetry():
    d = decide("sec-volkov")
    assert "telemetry" not in d.allowed_signals


def test_partner_tenant_is_disabled_even_with_a_grant():
    d = decide("ext-partner")
    assert d.allow is False and d.reason_code == "TENANT_DISABLED"
    assert d.allowed_repos == [] and d.allowed_signals == []


def test_revoked_subject_is_denied_with_no_scope():
    d = decide("ic-rivera", revoked=True)
    assert d.reason_code == "SUBJECT_REVOKED"
    assert d.allowed_repos == [] and d.allowed_environments == []


def test_identity_without_known_role_is_denied():
    d = decide("nobody", roles=["visitor"])
    assert d.allow is False and d.reason_code == "NO_ROLE"


def test_archived_repository_leaves_every_scope():
    repos = [RepoRow("orders-service", "archived", 2), RepoRow("payments-gateway", "active", 1)]
    d = decide("ic-rivera", repos=repos)
    assert d.allowed_repos == ["payments-gateway"]


def test_removing_a_grant_removes_the_repo_on_next_decision():
    before = decide("dev-ana")
    after = decide("dev-ana", grants=[])
    assert before.allowed_repos == ["orders-service"]
    assert after.allowed_repos == []


def test_acl_version_is_the_highest_repository_version():
    repos = [RepoRow("orders-service", "active", 3), RepoRow("payments-gateway", "active", 7)]
    assert decide("ic-rivera", repos=repos).acl_version == 7


def test_decision_carries_obligations_and_policy_version():
    d = decide("dev-ana")
    assert "redact_secrets" in d.obligations
    assert d.policy_version == "swd-policy-2026.12.1"
    assert REPOS  # fixture repositories are present
