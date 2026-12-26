"""Agent 10 - Evidence alignment. Aligns a symptom with a deployment window, code changes and traces.

The labelling rule is the core of this agent (PRD section 9):
  * verified     - observed in the evidence: a metric shift, a trace or log that names the deployment and the
                   changed code, a breaking contract change in the spec.
  * hypothesis   - time-aligned or code-adjacent, but not validated by a trace or log. Never called a cause.
  * missing      - evidence that was needed and not available (out of scope, not sampled, not indexed).

A changed function is validated only when a failing trace or log of the same deployment names it in
code.function and code.filepath. Without that link the function stays a hypothesis, with a confidence
that is capped and never reaches the verified label.
"""

from __future__ import annotations

from datetime import timedelta
from statistics import mean

THRESHOLD = 0.02


def _series(telemetry: list[dict], service: str, env: str, method: str, path: str) -> list[dict]:
    rows = [
        t for t in telemetry
        if t["signal_type"] == "metric" and t["name"] == "http.server.5xx_rate" and t["service"] == service
        and t["environment"] == env and (t.get("attributes") or {}).get("http.route") == path
        and (t.get("attributes") or {}).get("http.request.method") == method
    ]
    return sorted(rows, key=lambda r: r["time"])


def _is_failing_trace(t: dict) -> bool:
    attrs = t.get("attributes") or {}
    status = attrs.get("http.response.status_code") or 0
    return t["signal_type"] == "trace" and int(status) >= 500


def align(*, service: str, env: str, method: str, path: str, telemetry: list[dict], deployments: list[dict],
          context: dict[str, dict], other_deployments: list[dict], lookback_hours: float = 6.0,
          threshold: float = THRESHOLD) -> dict:
    """Pure alignment. Returns status, the chosen deployment, and claims with labels, refs and validation steps."""
    route_key = f"{method} {path}"
    series = _series(telemetry, service, env, method, path)
    if not series:
        return {"status": "no_telemetry", "deployment": None, "validated_links": [], "claims": [{
            "label": "missing", "text": f"No 5xx metric for {route_key} in {env} is in your scope.",
            "citations": [], "validation_steps": ["Ask a role with telemetry access for the environment."]}]}

    spike = next((p for p in series if p["value"] is not None and p["value"] >= threshold), None)
    if spike is None:
        return {"status": "no_spike", "deployment": None, "validated_links": [], "claims": [{
            "label": "verified",
            "text": f"The 5xx rate for {route_key} in {env} stayed below {threshold:.0%} in all {len(series)} windows.",
            "citations": [series[0]["ref"], series[-1]["ref"]], "validation_steps": []}]}

    window = timedelta(hours=lookback_hours)
    candidates = [d for d in deployments if d["service"] == service and d["environment"] == env
                  and d["deployed_at"] <= spike["time"] and spike["time"] - d["deployed_at"] <= window]
    if not candidates:
        return {"status": "no_deployment", "deployment": None, "validated_links": [], "claims": [{
            "label": "missing", "text": f"No deployment of {service} to {env} in the {lookback_hours:g} hours before the spike.",
            "citations": [spike["ref"]], "validation_steps": []}]}
    dep = max(candidates, key=lambda d: d["deployed_at"])
    dep_id = dep["deployment_id"]
    before = [p["value"] for p in series if p["time"] < dep["deployed_at"]]
    after = [p for p in series if p["time"] >= dep["deployed_at"]]
    claims: list[dict] = []
    mean_before = mean(before) if before else None
    mean_after = mean(p["value"] for p in after)
    claims.append({
        "label": "verified",
        "text": (f"The 5xx rate for {route_key} in {env} rose from {mean_before:.1%} before {dep_id} to "
                 f"{mean_after:.1%} after it ({len(after)} metric windows)."
                 if mean_before is not None else
                 f"The 5xx rate for {route_key} in {env} is {mean_after:.1%} after {dep_id}."),
        "citations": [series[len(before) - 1]["ref"] if before else spike["ref"], spike["ref"]],
        "validation_steps": [],
    })

    ctx = context.get(dep_id, {})
    changed = ctx.get("changed", [])
    reachable_changed = [c for c in changed if c["reachable"] and c.get("kind") != "class"]
    failing = [t for t in telemetry if t["deployment_id"] == dep_id and t["environment"] == env
               and t["service"] == service and _is_failing_trace(t)]
    links: dict[tuple, dict] = {}
    for t in failing:
        attrs = t.get("attributes") or {}
        for c in reachable_changed:
            if attrs.get("code.function") == c["name"] and attrs.get("code.filepath") == c["path"]:
                key = (attrs.get("exception.type"), c["name"], c["path"])
                link = links.setdefault(key, {"count": 0, "refs": [], "change": c, "first": t["time"]})
                link["count"] += 1
                if len(link["refs"]) < 3:
                    link["refs"].append(t["ref"])
    validated = []
    for (exc_type, name, path_), link in links.items():
        validated.append({"exception": exc_type, "symbol": name, "path": path_, "count": link["count"],
                          "deployment_id": dep_id})
        claims.append({
            "label": "verified",
            "text": (f"{link['count']} failing traces of {route_key} in {dep_id} end in {exc_type} raised by {name} "
                     f"({path_}). {name} changed in {ctx.get('commit', 'the deployed commit')} and is reachable from "
                     f"the handler. This validates the code path for these errors, not every cause."),
            "citations": link["refs"] + [link["change"]["ref"]],
            "validation_steps": [],
        })

    validated_names = {(v["symbol"], v["path"]) for v in validated}
    for c in reachable_changed:
        if (c["name"], c["path"]) in validated_names:
            continue
        time_aligned = spike["time"] - dep["deployed_at"] <= timedelta(minutes=30)
        confidence = 0.35 + (0.2 if c["reachable"] else 0.0) + (0.1 if time_aligned else 0.0)
        claims.append({
            "label": "hypothesis", "confidence": round(min(confidence, 0.6), 2),
            "text": (f"{c['name']} changed in {ctx.get('commit')} "
                     f"{'and is on the path of ' + route_key if c['reachable'] else 'but is not on the route path'}. "
                     f"No failing trace or log of {dep_id} names it, so it is a candidate, not a confirmed cause."),
            "citations": [c["ref"]],
            "validation_steps": [
                f"Filter production traces for {route_key} with status 500 and deployment.id={dep_id}; group by code.function.",
                f"Reproduce {c['name']} in staging with the SKU class that fails in production.",
            ],
        })

    for contract in ctx.get("contract", []):
        claims.append({
            "label": "verified",
            "text": (f"Contract fact: {contract['operation']} in {contract['to']} changed "
                     f"({contract['kind'].replace('_', ' ')}: {contract['field'] or 'operation'}). {contract['detail']}. "
                     f"This explains client 422 errors, not the 5xx."),
            "citations": [contract["ref"]],
            "validation_steps": [],
        })

    for other in other_deployments:
        if other["deployment_id"] == dep_id or other["environment"] != env:
            continue
        if not (dep["deployed_at"] - timedelta(hours=lookback_hours) <= other["deployed_at"] <= spike["time"]):
            continue
        claims.append({
            "label": "hypothesis", "confidence": 0.2,
            "text": (f"{other['service']} deployed {other['deployment_id']} at {other['deployed_at'].isoformat()} in the "
                     f"same window. No trace or log references its files, so it is an alternative to rule out, "
                     f"not a cause."),
            "citations": [],
            "validation_steps": [f"Filter traces by deployment.id={other['deployment_id']} and service={other['service']}."],
        })

    sampled = [t for t in failing if (t.get("sampling_metadata") or {}).get("sample_rate", 1.0) < 1.0]
    if sampled:
        rate = sampled[0]["sampling_metadata"]["sample_rate"]
        claims.append({
            "label": "missing",
            "text": (f"Traces are sampled at {rate:.0%} in {env}. A missing trace does not prove that a code path "
                     f"did not run, so the validation above is a lower bound."),
            "citations": [], "validation_steps": [],
        })

    status = "validated" if validated else "unvalidated"
    return {"status": status, "deployment": dep, "validated_links": validated,
            "mean_before": mean_before, "mean_after": mean_after, "claims": claims}


async def run(state: dict, deps) -> dict:
    op = state["route"]["operation"]
    if not state.get("telemetry") or not op or "telemetry" not in state["scope"]["signals"]:
        return {}
    env = state["scope"]["environments"][0] if state["scope"]["environments"] else None
    if env is None:
        return {}
    evidence = dict(state.get("evidence", {}))
    handler_repo = None
    for repo_id in state["scope"]["repos"]:
        if any(d["repo_id"] == repo_id for d in state.get("deployments", [])):
            handler_repo = repo_id
            break
    if handler_repo is None:
        return {}
    service = deps.repos[handler_repo]["service_name"]
    context = state.get("change_context", {})
    deployments_rows = [d for d in state.get("deployments", []) if d["service"] == service]
    others = [d for d in state.get("deployments", []) if d["service"] != service]
    result = align(service=service, env=env, method=op["method"], path=op["path"], telemetry=state["telemetry"],
                   deployments=deployments_rows, context=context, other_deployments=others,
                   lookback_hours=deps.settings.alignment_lookback_hours)
    return {"alignment": result}
