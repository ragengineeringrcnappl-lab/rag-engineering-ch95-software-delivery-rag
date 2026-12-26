"""Agent 3 - Policy. Asks the control plane for a signed decision and verifies the envelope itself
(signature, key id, expiry, subject binding). An unverifiable decision is treated as a denial."""

from __future__ import annotations

import time
import uuid

import httpx

from app.models import DecisionRequest
from app.security.envelope import EnvelopeError, verify_envelope


async def run(state: dict, deps) -> dict:
    body = DecisionRequest(request_id=state["request_id"], requested_signals=state["route"]["modalities"],
                           requested_repos=state["route"]["repo_mentions"],
                           requested_environments=[state["route"]["environment"]] if state["route"]["environment"] else [])
    try:
        envelope = await deps.control.decide(state["token"], body)
        decision = verify_envelope(envelope, deps.settings.decision_signing_key, time.time(),
                                   subject_id=state["claims"]["sub"])
    except (httpx.HTTPError, EnvelopeError) as exc:
        return {"allowed": False, "reason_code": "POLICY_UNAVAILABLE" if isinstance(exc, httpx.HTTPError)
                else "DECISION_REJECTED", "error": type(exc).__name__, "decision": None}
    return {"decision": decision.model_dump(), "decision_id": decision.decision_id,
            "policy_version": decision.policy_version, "allowed": decision.allow,
            "reason_code": decision.reason_code}
