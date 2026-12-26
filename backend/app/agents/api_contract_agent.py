"""Agent 7 - API contract. Answers from the OpenAPI operations of one spec version and diffs two versions.

Version alignment: a question that pins a major version ("v1", "spec 2.0.0") is answered only from operations
whose spec_version has that major. Without a pin, the indexed head is used and the version is stated.
"""

from __future__ import annotations

import asyncio

from app.data_plane.retrieval import indexed_commit, operations_for, spec_rows
from app.evidence import api_ref, contract_ref

ALIGN_NOTE = "answers are pinned to spec major {major}"


def contract_changes(old_ops: list[dict], new_ops: list[dict]) -> list[dict]:
    """Breaking-change rules for two versions of one API. Pure function, unit tested."""
    old = {(o["method"], o["path"]): o for o in old_ops}
    new = {(o["method"], o["path"]): o for o in new_ops}
    changes: list[dict] = []
    for key in sorted(set(old) - set(new)):
        changes.append({"kind": "operation_removed", "operation": f"{key[0]} {key[1]}", "field": None,
                        "breaking": True, "detail": "operation no longer exists"})
    for key in sorted(set(new) - set(old)):
        changes.append({"kind": "operation_added", "operation": f"{key[0]} {key[1]}", "field": None,
                        "breaking": False, "detail": "new operation"})
    for key in sorted(set(old) & set(new)):
        op = f"{key[0]} {key[1]}"
        o, n = old[key], new[key]
        for code in sorted(set(o["response_codes"]) - set(n["response_codes"])):
            changes.append({"kind": "response_removed", "operation": op, "field": code, "breaking": True,
                            "detail": f"documented response {code} removed"})
        for field in sorted(set(n["request_required"]) - set(o["request_required"])):
            changes.append({"kind": "required_field_added", "operation": op, "field": field, "breaking": True,
                            "detail": f"{field} is now required; clients that omit it receive 422"})
        for field in sorted((set(n["request_fields"]) - set(o["request_fields"]))
                            - set(n["request_required"])):
            changes.append({"kind": "optional_field_added", "operation": op, "field": field, "breaking": False,
                            "detail": f"{field} is optional"})
        for field in sorted(set(o["request_fields"]) - set(n["request_fields"])):
            changes.append({"kind": "field_removed", "operation": op, "field": field, "breaking": True,
                            "detail": f"{field} was removed from the request"})
    return changes


def spec_versions(pool, repo_id: str) -> list[tuple[str, str]]:
    """(spec_version, commit_sha) pairs for one repository, oldest commit first."""
    return spec_rows(pool, repo_id)


def _pick_ops(pool, repo_id: str, pin: str | None) -> tuple[str | None, list[dict]]:
    if pin is None:
        head = indexed_commit(pool, repo_id)
        return (head, operations_for(pool, repo_id, head)) if head else (None, [])
    major = pin.split(":", 1)[1]
    matches = [(v, c) for v, c in spec_versions(pool, repo_id) if v.split(".")[0] == major]
    if not matches:
        return None, []
    version, commit = matches[-1]
    return commit, operations_for(pool, repo_id, commit)


async def run(state: dict, deps) -> dict:
    if "api" not in state["scope"]["signals"]:
        return {}
    pin = state["route"]["version_pin"]
    operation = state["route"]["operation"]
    evidence = dict(state.get("evidence", {}))
    passages: list[dict] = []
    contracts: list[dict] = []
    for repo_id in state["scope"]["repos"]:
        service = deps.repos[repo_id]["service_name"]
        commit, ops = await asyncio.to_thread(_pick_ops, deps.pool, repo_id, pin)
        if not commit:
            continue
        for op in ops:
            if operation and (op["method"], op["path"]) != (operation["method"], operation["path"]):
                continue
            ref = api_ref(service, op["spec_version"], op["method"], op["path"])
            citation = {
                "ref": ref, "kind": "api", "repo_id": repo_id, "commit_sha": commit, "path": op["source_path"],
                "symbol": op["operation_id"], "spec_version": op["spec_version"],
                "operation": f"{op['method']} {op['path']}", "service": service,
                "excerpt": f"{op['summary']}. Required: {', '.join(op['request_required']) or 'none'}. "
                           f"Responses: {', '.join(op['response_codes'])}.",
            }
            evidence[ref] = citation
            passages.append({"ref": ref, "row": None, "api": op})
        if state["route"]["wants_breaking"]:
            versions = spec_versions(deps.pool, repo_id)
            if len(versions) >= 2:
                (old_v, old_c), (new_v, new_c) = versions[0], versions[-1]
                for change in contract_changes(operations_for(deps.pool, repo_id, old_c),
                                               operations_for(deps.pool, repo_id, new_c)):
                    ref = contract_ref(service, old_v, new_v, change["operation"] + ":" + (change["field"] or change["kind"]))
                    evidence[ref] = {"ref": ref, "kind": "contract", "repo_id": repo_id, "commit_sha": new_c,
                                     "spec_version": new_v, "operation": change["operation"], "service": service,
                                     "symbol": change["field"], "excerpt": f"{change['kind']}: {change['detail']}"}
                    contracts.append({**change, "ref": ref, "service": service, "from": old_v, "to": new_v})
    return {"passages": state.get("passages", []) + passages, "evidence": evidence,
            "contract_changes": state.get("contract_changes", []) + contracts}
