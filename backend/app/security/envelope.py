"""Signed decision envelopes.

The control plane signs every PolicyDecision. The data plane verifies the signature, the key id,
the expiry and the subject binding before it trusts the scope. HMAC runs here with one shared key so
the demo is self-contained. Production should use an asymmetric key (Ed25519 in Azure Key Vault) so
data-plane services can verify decisions but never mint them. See docs/adr/ADR-001.
"""

from __future__ import annotations

import hashlib
import hmac
import json

from app.models import PolicyDecision, SignedDecision

ALG = "HMAC-SHA256"
KID = "pdp-hmac-2026-12"


class EnvelopeError(Exception):
    """The envelope failed verification. The message is safe to log and never includes the key."""


def canonical_bytes(decision: dict) -> bytes:
    return json.dumps(decision, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _mac(decision: PolicyDecision, key: str) -> str:
    return hmac.new(key.encode("utf-8"), canonical_bytes(decision.model_dump()), hashlib.sha256).hexdigest()


def sign_decision(decision: PolicyDecision, key: str) -> SignedDecision:
    return SignedDecision(decision=decision, alg=ALG, kid=KID, signature=_mac(decision, key))


def verify_envelope(envelope: SignedDecision, key: str, now: float, subject_id: str | None = None) -> PolicyDecision:
    if envelope.alg != ALG:
        raise EnvelopeError("unsupported algorithm")
    if envelope.kid != KID:
        raise EnvelopeError("unknown key id")
    if not hmac.compare_digest(_mac(envelope.decision, key), envelope.signature):
        raise EnvelopeError("signature mismatch")
    if now >= envelope.decision.expires_at:
        raise EnvelopeError("decision expired")
    if subject_id is not None and envelope.decision.subject_id != subject_id:
        raise EnvelopeError("decision is bound to another subject")
    return envelope.decision
