"""Agent 4 - Enforcement. Turns the signed decision and the question into the exact scope for retrieval.

Rules, in order:
  1. A denied decision stops the request (its reason code is returned).
  2. Evidence kinds outside the role's signals are dropped and disclosed as missing evidence.
  3. Repositories named in the question must be granted. If none of the named repositories is granted,
     the request is denied (REPO_NOT_GRANTED). If some are, the others are excluded and disclosed by count.
  4. Telemetry needs an environment the role may read. A named environment that is not allowed is denied
     (ENVIRONMENT_NOT_ENTITLED). An unnamed environment falls back to the allowed ones.
"""

from __future__ import annotations


def compute_scope(route: dict, decision: dict) -> tuple[bool, str, dict, list[str]]:
    notes: list[str] = []
    if not decision["allow"]:
        return False, decision["reason_code"], {}, notes

    signals = [s for s in route["modalities"] if s in decision["allowed_signals"]]
    for s in route["modalities"]:
        if s not in signals:
            notes.append(f"{s} evidence is outside your role scope and was not searched")
    if not signals:
        return False, "SIGNAL_NOT_ENTITLED", {}, notes

    allowed_repos = decision["allowed_repos"]
    named = route["repo_mentions"]
    if named:
        granted = [r for r in named if r in allowed_repos]
        excluded = [r for r in named if r not in allowed_repos]
        if not granted:
            return False, "REPO_NOT_GRANTED", {}, notes
        if excluded:
            notes.append(f"{len(excluded)} repository named in the question is outside your access and was excluded")
        repos = granted
    else:
        repos = list(allowed_repos)
    if not repos:
        return False, "REPO_NOT_GRANTED", {}, notes

    environments: list[str] = []
    if "telemetry" in signals:
        named_env = route["environment"]
        if named_env:
            if named_env not in decision["allowed_environments"]:
                return False, "ENVIRONMENT_NOT_ENTITLED", {}, notes
            environments = [named_env]
        else:
            environments = [e for e in ("production", "staging") if e in decision["allowed_environments"]]
            if not environments:
                signals = [s for s in signals if s != "telemetry"]
                notes.append("telemetry is not available for your role in any environment")
            elif "production" not in environments:
                notes.append("production telemetry is outside your role scope; only staging was searched")

    scope = {
        "repos": repos,
        "signals": signals,
        "environments": environments,
        "excluded_repo_count": int(decision.get("denied_repo_count", 0)),
        "policy_version": decision["policy_version"],
        "acl_version": decision["acl_version"],
    }
    return True, "OK", scope, notes


async def run(state: dict, deps) -> dict:
    decision = state.get("decision")
    if not decision:
        return {"allowed": False, "reason_code": state.get("reason_code") or "NO_DECISION"}
    allowed, reason, scope, notes = compute_scope(state["route"], decision)
    return {"allowed": allowed, "reason_code": reason, "scope": scope, "scope_notes": notes}
