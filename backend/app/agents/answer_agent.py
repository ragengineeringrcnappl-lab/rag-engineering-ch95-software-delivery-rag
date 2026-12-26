"""Agent 11 - Answer. Assembles the claims, citations and a summary from the evidence. No free text is generated
for claims: every claim is a template filled from a cited row, so a label can always be traced to evidence.
The optional chat model may only rewrite the summary (see llm/answerer.py)."""

from __future__ import annotations

from app.evidence import citation_for_telemetry, code_ref

ORDER = {"verified": 0, "hypothesis": 1, "missing": 2}


def _passage_claim(p: dict) -> dict:
    if p.get("api"):
        op = p["api"]
        text = (f"{op['method']} {op['path']} in spec {op['spec_version']} ({op['operation_id']}): required fields "
                f"{', '.join(op['request_required']) or 'none'}; documented responses {', '.join(op['response_codes'])}.")
    else:
        row = p["row"]
        where = f"{row['path']} lines {row['start_line']}-{row['end_line']}"
        symbol = f" ({row['symbol']})" if row.get("symbol") else ""
        text = f"Indexed {row['modality']} evidence in {where}{symbol}."
    return {"label": "verified", "text": text, "citations": [p["ref"]], "validation_steps": []}


def _select_passages(passages: list[dict], top_k: int) -> list[dict]:
    """At most two passages per evidence kind, so code cannot crowd out the runbook or the contract."""
    picked: list[dict] = []
    per_kind: dict[str, int] = {}
    for passage in passages:
        kind = passage["row"]["modality"] if passage.get("row") else "api"
        if per_kind.get(kind, 0) < 2:
            picked.append(passage)
            per_kind[kind] = per_kind.get(kind, 0) + 1
    return picked[: max(top_k, 4)]


async def run(state: dict, deps) -> dict:
    claims: list[dict] = []
    evidence = dict(state.get("evidence", {}))
    for note in state.get("scope_notes", []):
        claims.append({"label": "missing", "text": note, "citations": [], "validation_steps": []})
    top_k = state.get("top_k", 5)
    for passage in _select_passages(state.get("passages", []), top_k):
        claims.append(_passage_claim(passage))
    for change in state.get("contract_changes", []):
        claims.append({"label": "verified",
                       "text": f"{change['service']} API {change['from']} to {change['to']}: {change['operation']} "
                               f"{change['kind'].replace('_', ' ')} ({change['field'] or 'operation'}). {change['detail']}.",
                       "citations": [change["ref"]], "validation_steps": []})

    alignment = state.get("alignment")
    if alignment:
        claims.extend(alignment["claims"])
    if not any(c["label"] == "verified" for c in claims):
        claims.append({"label": "missing", "text": "No indexed evidence matched this question in your scope.",
                       "citations": [], "validation_steps": ["Rephrase with a symbol, endpoint or service name."]})

    # Citation lookup for telemetry, changed code and contract facts that the retrieval agents did not register.
    telemetry = {row["ref"]: row for row in state.get("telemetry", [])}
    for ctx in state.get("change_context", {}).values():
        for c in ctx.get("contract", []):
            evidence.setdefault(c["ref"], {
                "ref": c["ref"], "kind": "contract", "repo_id": c["repo_id"], "commit_sha": ctx["commit"],
                "spec_version": c["to"], "operation": c["operation"], "service": c["service"], "symbol": c["field"],
                "excerpt": f"{c['kind']}: {c['detail']}"})
        for c in ctx.get("changed", []):
            evidence.setdefault(c["ref"], {
                "ref": c["ref"], "kind": "code", "repo_id": ctx["repo_id"], "commit_sha": ctx["commit"],
                "path": c["path"], "symbol": c["qual"], "start_line": c["start_line"], "end_line": c["end_line"],
                "parser_version": "python-ast/1.0.0", "extraction_confidence": 0.95, "excerpt": ""})
    for claim in claims:
        for ref in claim["citations"]:
            if ref not in evidence and ref in telemetry:
                evidence[ref] = citation_for_telemetry(telemetry[ref])

    claims.sort(key=lambda c: ORDER[c["label"]])
    used: list[dict] = []
    seen: set[str] = set()
    for claim in claims:
        for ref in claim["citations"]:
            if ref in evidence and ref not in seen:
                seen.add(ref)
                used.append(evidence[ref])

    counts = {k: sum(1 for c in claims if c["label"] == k) for k in ORDER}
    summary = _summary(alignment, state, counts)
    facts = [c["text"] for c in claims if c["label"] == "verified"][:8]
    polished = await deps.answerer.polish(state["question"], summary, facts)
    return {"claims_out": claims, "citations_out": used, "summary": polished or summary,
            "model_id": deps.answerer.model_id, "answer_counts": counts}


def _summary(alignment: dict | None, state: dict, counts: dict) -> str:
    tail = (f" Labels: {counts['verified']} verified, {counts['hypothesis']} hypotheses, "
            f"{counts['missing']} missing-evidence items.")
    if alignment and alignment.get("status") == "validated":
        dep = alignment["deployment"]["deployment_id"]
        head = (f"Validated: failing traces of the route in {dep} run through a code path that changed in that "
                f"deployment. This shows where the errors arise. Other candidates stay hypotheses until a fix is verified.")
    elif alignment and alignment.get("status") == "unvalidated":
        head = ("A 5xx spike is confirmed by metrics, but no trace or log validates a code path. "
                "Every explanation below is a hypothesis.")
    elif alignment and alignment.get("status") == "no_spike":
        head = "No 5xx spike is visible in the environment you can read."
    elif alignment:
        head = "Alignment could not link the symptom to a deployment in your scope."
    else:
        modalities = ", ".join(state.get("route", {}).get("modalities", []))
        head = f"Answer assembled from {len(state.get('passages', []))} indexed evidence items ({modalities})."
    return head + tail
