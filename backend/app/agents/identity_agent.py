"""Agent 1 - Identity. Verifies the bearer token. Nothing else in the workflow trusts the request body for identity."""

from __future__ import annotations

from app.security.tokens import TokenError, verify_token


async def run(state: dict, deps) -> dict:
    try:
        claims = verify_token(state["token"], deps.settings.identity_secret)
    except TokenError as exc:
        return {"allowed": False, "reason_code": "UNAUTHENTICATED", "error": str(exc), "claims": {}}
    return {"claims": claims}
