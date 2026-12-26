"""Signed identity tokens and signed decision envelopes: normal, tampered, expired and misbound cases."""

import pytest

from app.models import PolicyDecision, SignedDecision
from app.security.envelope import EnvelopeError, sign_decision, verify_envelope
from app.security.tokens import TokenError, issue_token, verify_token
from tests.helpers import KEY, NOW, decide, signed

SECRET = "identity-secret-for-unit-tests-0123456789"


def test_token_round_trip_keeps_claims():
    token = issue_token({"sub": "dev-ana", "roles": ["developer"]}, SECRET, 60, now=NOW)
    claims = verify_token(token, SECRET, now=NOW + 1)
    assert claims["sub"] == "dev-ana" and claims["roles"] == ["developer"]


def test_token_with_wrong_secret_is_rejected():
    token = issue_token({"sub": "dev-ana"}, SECRET, 60, now=NOW)
    with pytest.raises(TokenError, match="bad signature"):
        verify_token(token, "another-secret-value-0123456789abcdef", now=NOW)


def test_expired_token_is_rejected():
    token = issue_token({"sub": "dev-ana"}, SECRET, 60, now=NOW)
    with pytest.raises(TokenError, match="expired"):
        verify_token(token, SECRET, now=NOW + 61)


def test_malformed_token_is_rejected():
    with pytest.raises(TokenError):
        verify_token("not-a-token", SECRET)


def test_signed_decision_verifies_for_its_subject():
    env = signed("dev-ana", now=NOW)
    decision = verify_envelope(env, KEY, now=NOW + 1, subject_id="dev-ana")
    assert decision.allowed_repos == ["orders-service"]


def test_tampered_scope_fails_signature_check():
    env = signed("dev-ana", now=NOW)
    data = env.model_dump()
    data["decision"]["allowed_repos"] = ["orders-service", "payments-gateway"]
    with pytest.raises(EnvelopeError, match="signature mismatch"):
        verify_envelope(SignedDecision(**data), KEY, now=NOW + 1)


def test_decision_for_another_subject_is_refused():
    env = signed("dev-ana", now=NOW)
    with pytest.raises(EnvelopeError, match="another subject"):
        verify_envelope(env, KEY, now=NOW + 1, subject_id="ic-rivera")


def test_expired_decision_is_refused():
    env = signed("dev-ana", now=NOW)
    with pytest.raises(EnvelopeError, match="expired"):
        verify_envelope(env, KEY, now=NOW + 10_000)


def test_unknown_key_id_is_refused():
    env = signed("dev-ana", now=NOW)
    data = env.model_dump()
    data["kid"] = "other-key"
    with pytest.raises(EnvelopeError, match="unknown key id"):
        verify_envelope(SignedDecision(**data), KEY, now=NOW + 1)


def test_envelope_is_signed_with_the_decision_content():
    decision: PolicyDecision = decide("dev-ana", now=NOW)
    assert sign_decision(decision, KEY).signature != sign_decision(decision, "other-key-0123456789abcdef0123").signature
