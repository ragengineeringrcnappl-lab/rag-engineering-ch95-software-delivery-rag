"""LangGraph workflow for one question:

    identity -> route -> policy -> enforcement -> code -> docs/ci -> api -> telemetry -> graph
             -> alignment -> answer -> citation verifier -> audit

A failed step (unauthenticated, denied decision, out of scope) jumps straight to audit, so every request,
allowed or denied, leaves an evidence row. Each node delegates to one agent module in app/agents/.
"""

from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import END, StateGraph

from app.agents import (
    alignment_agent,
    answer_agent,
    api_contract_agent,
    audit_agent,
    citation_verifier_agent,
    code_retrieval_agent,
    doc_retrieval_agent,
    enforcement_agent,
    graph_agent,
    identity_agent,
    policy_agent,
    query_router_agent,
    telemetry_agent,
)
from app.runtime import Deps


class QueryState(TypedDict, total=False):
    request_id: str
    token: str
    question: str
    top_k: int
    claims: dict[str, Any]
    route: dict[str, Any]
    decision: dict[str, Any] | None
    decision_id: str | None
    policy_version: str | None
    scope: dict[str, Any]
    scope_notes: list[str]
    allowed: bool | None
    reason_code: str
    error: str
    passages: list[dict[str, Any]]
    evidence: dict[str, dict[str, Any]]
    contract_changes: list[dict[str, Any]]
    telemetry: list[dict[str, Any]]
    deployments: list[dict[str, Any]]
    change_context: dict[str, dict[str, Any]]
    alignment: dict[str, Any] | None
    claims_out: list[dict[str, Any]]
    citations_out: list[dict[str, Any]]
    summary: str
    model_id: str | None
    verification: dict[str, Any]
    audited: bool


def _continue_if_allowed(next_node: str):
    def route(state: QueryState) -> str:
        return next_node if state.get("allowed") is not False else "audit"

    return route


def build_query_graph(deps: Deps):
    def wrap(module):
        async def node(state: QueryState) -> dict:
            return await module.run(state, deps)

        return node

    graph = StateGraph(QueryState)
    graph.add_node("identity", wrap(identity_agent))
    graph.add_node("route", wrap(query_router_agent))
    graph.add_node("policy", wrap(policy_agent))
    graph.add_node("enforce", wrap(enforcement_agent))
    graph.add_node("code", wrap(code_retrieval_agent))
    graph.add_node("docs", wrap(doc_retrieval_agent))
    graph.add_node("api", wrap(api_contract_agent))
    graph.add_node("telemetry", wrap(telemetry_agent))
    graph.add_node("graph", wrap(graph_agent))
    graph.add_node("align", wrap(alignment_agent))
    graph.add_node("answer", wrap(answer_agent))
    graph.add_node("verify", wrap(citation_verifier_agent))
    graph.add_node("audit", wrap(audit_agent))

    graph.set_entry_point("identity")
    graph.add_conditional_edges("identity", _continue_if_allowed("route"))
    graph.add_edge("route", "policy")
    graph.add_conditional_edges("policy", _continue_if_allowed("enforce"))
    graph.add_conditional_edges("enforce", _continue_if_allowed("code"))
    graph.add_edge("code", "docs")
    graph.add_edge("docs", "api")
    graph.add_edge("api", "telemetry")
    graph.add_edge("telemetry", "graph")
    graph.add_edge("graph", "align")
    graph.add_edge("align", "answer")
    graph.add_edge("answer", "verify")
    graph.add_edge("verify", "audit")
    graph.add_edge("audit", END)
    return graph.compile()
