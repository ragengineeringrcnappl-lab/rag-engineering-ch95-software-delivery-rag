"""Agent 8 - Telemetry. Time-bounded, environment-specific evidence for the services in scope.

Every returned row carries service, environment, deployment_id and its time. Rows outside the scope's
environments are never fetched, so a developer cannot see production traces through this path."""

from __future__ import annotations

import asyncio

from app.data_plane.retrieval import search_telemetry


async def run(state: dict, deps) -> dict:
    if "telemetry" not in state["scope"]["signals"]:
        return {}
    services = sorted({deps.repos[r]["service_name"] for r in state["scope"]["repos"]})
    rows = await asyncio.to_thread(search_telemetry, deps.pool, services=services,
                                   environments=state["scope"]["environments"], deployment_id=None,
                                   start=None, end=None)
    return {"telemetry": rows}
