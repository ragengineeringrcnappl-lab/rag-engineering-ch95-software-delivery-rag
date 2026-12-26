"""Async client for the control plane. Every query asks for a fresh signed decision (no decision cache),
so a revoked grant or a revoked subject stops working on the next request."""

from __future__ import annotations

import httpx

from app.models import DecisionRequest, SignedDecision


class ControlPlaneClient:
    def __init__(self, base_url: str, service_secret: str, timeout_seconds: float):
        self._client = httpx.AsyncClient(base_url=base_url, timeout=timeout_seconds)
        self._service_secret = service_secret

    async def decide(self, user_token: str, body: DecisionRequest) -> SignedDecision:
        response = await self._client.post(
            "/v1/decisions",
            json=body.model_dump(),
            headers={"Authorization": f"Bearer {user_token}", "X-Service-Secret": self._service_secret},
        )
        response.raise_for_status()
        return SignedDecision.model_validate(response.json())

    async def health(self) -> bool:
        try:
            return (await self._client.get("/health")).status_code == 200
        except httpx.HTTPError:
            return False

    async def close(self) -> None:
        await self._client.aclose()
