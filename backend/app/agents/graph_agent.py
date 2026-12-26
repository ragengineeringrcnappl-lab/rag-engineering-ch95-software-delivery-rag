"""Agent 9 - Graph. Links code to API operations and to deployments.

* changed_symbols(): symbols whose normalised hash differs between two commits (or that are new).
* reachable(): symbols reachable from a route handler by call name. This is an over-approximation
  (name-based, no type resolution), and the answer says so.
* run(): for every deployment of the services in scope, the changed symbols between its previous and
  deployed commit, the symbols reachable from the route handler, and the breaking contract changes.
"""

from __future__ import annotations

import asyncio

from app.agents.api_contract_agent import contract_changes
from app.data_plane.retrieval import deployments, file_symbols, operations_for
from app.evidence import code_ref


def changed_symbols(previous: list[dict], current: list[dict]) -> list[dict]:
    old = {(s["path"], s["qual"]): s["hash"] for s in previous}
    changed = []
    for sym in current:
        key = (sym["path"], sym["qual"])
        if key not in old or old[key] != sym["hash"]:
            changed.append(sym)
    return changed


def reachable(symbols: list[dict], start_path: str, start_qual: str) -> set[tuple[str, str]]:
    by_name: dict[str, list[dict]] = {}
    for sym in symbols:
        by_name.setdefault(sym["name"], []).append(sym)
    by_key = {(s["path"], s["qual"]): s for s in symbols}
    seen: set[tuple[str, str]] = set()
    frontier = [(start_path, start_qual)]
    while frontier:
        key = frontier.pop()
        if key in seen or key not in by_key:
            continue
        seen.add(key)
        for callee in by_key[key].get("calls", []):
            for target in by_name.get(callee, []):
                frontier.append((target["path"], target["qual"]))
    return seen


def handler_for(symbols: list[dict], method: str, path: str) -> dict | None:
    for sym in symbols:
        route = sym.get("route")
        if route and route["method"] == method and route["path"] == path:
            return sym
    return None


def infer_operation(telemetry: list[dict], environments: list[str]) -> dict | None:
    """With no endpoint named in the question, the route with the highest 5xx rate in scope is the subject."""
    best, best_value = None, 0.0
    for t in telemetry:
        attrs = t.get("attributes") or {}
        if t["signal_type"] != "metric" or t["name"] != "http.server.5xx_rate" or t["environment"] not in environments:
            continue
        if t["value"] is not None and t["value"] > best_value and attrs.get("http.route", "").startswith("/"):
            best_value = t["value"]
            best = {"method": attrs["http.request.method"], "path": attrs["http.route"]}
    return best


async def run(state: dict, deps) -> dict:
    if "telemetry" not in state["scope"]["signals"]:
        return {}
    op = state["route"]["operation"] or infer_operation(state.get("telemetry", []), state["scope"]["environments"])
    if not op:
        return {}
    services = sorted({deps.repos[r]["service_name"] for r in state["scope"]["repos"]})
    deps_rows = await asyncio.to_thread(deployments, deps.pool, services)
    out: dict[str, dict] = {}
    for d in deps_rows:
        if d["environment"] not in state["scope"]["environments"] or not d["previous_commit_sha"]:
            continue
        repo_id = d["repo_id"]
        head_syms = await asyncio.to_thread(file_symbols, deps.pool, repo_id, d["commit_sha"])
        prev_syms = await asyncio.to_thread(file_symbols, deps.pool, repo_id, d["previous_commit_sha"])
        handler = handler_for(head_syms, op["method"], op["path"])
        reach = reachable(head_syms, handler["path"], handler["qual"]) if handler else set()
        changes = changed_symbols(prev_syms, head_syms)
        changed = []
        for sym in changes:
            changed.append({
                "name": sym["name"], "qual": sym["qual"], "path": sym["path"], "kind": sym["kind"],
                "start_line": sym["start_line"], "end_line": sym["end_line"],
                "reachable": (sym["path"], sym["qual"]) in reach,
                "ref": code_ref(repo_id, d["commit_sha"], sym["path"], sym["qual"], sym["start_line"], sym["end_line"]),
            })
        old_ops = await asyncio.to_thread(operations_for, deps.pool, repo_id, d["previous_commit_sha"])
        new_ops = await asyncio.to_thread(operations_for, deps.pool, repo_id, d["commit_sha"])
        old_v = old_ops[0]["spec_version"] if old_ops else "unknown"
        new_v = new_ops[0]["spec_version"] if new_ops else d["spec_version"]
        contract = [{**c, "from": old_v, "to": new_v, "service": d["service"], "repo_id": repo_id,
                     "ref": f"contract:{d['service']}:{old_v}->{new_v}:{c['operation']}:{c['field'] or c['kind']}"}
                    for c in contract_changes(old_ops, new_ops) if c["breaking"]]
        out[d["deployment_id"]] = {
            "service": d["service"], "commit": d["commit_sha"], "previous": d["previous_commit_sha"],
            "spec_version": d["spec_version"], "changed": changed, "contract": contract, "repo_id": repo_id,
            "handler": handler["qual"] if handler else None,
            "reachable_count": len(reach),
        }
    route = {**state["route"], "operation": op}
    return {"change_context": out, "deployments": [dict(d) for d in deps_rows], "route": route}
