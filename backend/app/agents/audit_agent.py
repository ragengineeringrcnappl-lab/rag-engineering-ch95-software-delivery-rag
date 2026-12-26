"""Agent 13 - Audit. Writes one evidence row for every request, allowed or denied. The question itself is
stored only as a SHA-256 hash. If the audit write fails the request fails: no answer leaves unrecorded."""

from __future__ import annotations

import asyncio


async def run(state: dict, deps) -> dict:
    decision = state.get("decision") or {}
    claims = state.get("claims_out") or []
    await asyncio.to_thread(
        deps.audit.record,
        request_id=state["request_id"],
        service_identity="data-plane",
        resource="software_delivery_knowledge",
        action="query",
        decision="allow" if state.get("allowed") else "deny",
        subject_id=(state.get("claims") or {}).get("sub"),
        tenant_id=(state.get("claims") or {}).get("tenant_id"),
        decision_id=decision.get("decision_id"),
        policy_version=decision.get("policy_version"),
        reason_code=state.get("reason_code") or None,
        question=state.get("question"),
        detail={
            "route": (state.get("route") or {}).get("modalities"),
            "repos": (state.get("scope") or {}).get("repos"),
            "environments": (state.get("scope") or {}).get("environments"),
            "claims": {label: sum(1 for c in claims if c["label"] == label) for label in ("verified", "hypothesis", "missing")},
            "citations": len(state.get("citations_out") or []),
            "alignment_status": (state.get("alignment") or {}).get("status"),
            "model_id": state.get("model_id"),
        },
    )
    return {"audited": True}
