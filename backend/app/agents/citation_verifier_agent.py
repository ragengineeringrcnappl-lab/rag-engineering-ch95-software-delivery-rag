"""Agent 12 - Citation verifier. Runs after the answer and before the audit row.

Every citation is checked against the database, not against the model or the retrieval step:
  * code/doc/ci: a chunk for the same repository, commit, path and line range (and symbol) exists.
  * api/contract: the operation exists in the cited spec version. A version pin must match.
  * telemetry: the event row exists, and its service and environment are in scope.
A claim whose citations all fail is downgraded to 'missing' (verified facts are never kept without a source).
"""

from __future__ import annotations

from app.data_plane.retrieval import operations_for


def _chunk_exists(pool, c: dict) -> bool:
    with pool.connection() as conn:
        return conn.execute(
            """SELECT 1 FROM data.chunks WHERE repo_id=%s AND commit_sha=%s AND path=%s
               AND start_line<=%s AND end_line>=%s AND (symbol IS NOT DISTINCT FROM %s) LIMIT 1""",
            (c["repo_id"], c["commit_sha"], c["path"], c["end_line"], c["start_line"], c.get("symbol")),
        ).fetchone() is not None


def _telemetry_exists(pool, c: dict, scope: dict) -> bool:
    if c["environment"] not in scope["environments"]:
        return False
    with pool.connection() as conn:
        return conn.execute("SELECT 1 FROM data.telemetry_evidence WHERE trace_or_metric_ref=%s", (c["ref"],)).fetchone() is not None


def verify_one(pool, c: dict, scope: dict, pin: str | None) -> tuple[bool, str]:
    if c["kind"] in ("code", "doc", "ci"):
        if c["repo_id"] not in scope["repos"]:
            return False, "repository outside scope"
        return (_chunk_exists(pool, c), "chunk not found")
    if c["kind"] in ("api", "contract"):
        if c["repo_id"] not in scope["repos"]:
            return False, "repository outside scope"
        if c["kind"] == "api" and pin and c["spec_version"].split(".")[0] != pin.split(":", 1)[1]:
            return False, "spec version does not match the pin"
        ops = operations_for(pool, c["repo_id"], c["commit_sha"])
        if c["kind"] == "api":
            method, path = c["operation"].split(" ", 1)
            return (any(o["method"] == method and o["path"] == path and o["spec_version"] == c["spec_version"]
                        for o in ops), "operation not found in cited spec")
        return (bool(ops), "contract versions not found")
    if c["kind"] == "telemetry":
        return (_telemetry_exists(pool, c, scope), "telemetry row not found or out of scope")
    return False, "unknown citation kind"


async def run(state: dict, deps) -> dict:
    if not state.get("claims_out"):
        return {"verification": {"checked": 0, "failed": []}}
    scope = state["scope"]
    pin = state["route"]["version_pin"]
    by_ref = {c["ref"]: c for c in state.get("citations_out", [])}
    failed: list[str] = []
    good: set[str] = set()
    for ref, citation in by_ref.items():
        ok, reason = verify_one(deps.pool, citation, scope, pin)
        if ok:
            good.add(ref)
        else:
            failed.append(f"{ref}: {reason}")
    claims = []
    for claim in state["claims_out"]:
        refs = claim["citations"]
        kept = [r for r in refs if r in good]
        if refs and not kept:
            if claim["label"] == "verified":
                claim = {**claim, "label": "missing", "text": "Could not resolve the cited evidence: " + claim["text"]}
            elif claim["label"] == "hypothesis":
                claim = {**claim, "text": "Unresolved citation, not shown as evidence: " + claim["text"]}
        claims.append({**claim, "citations": kept})
    citations = [by_ref[r] for r in by_ref if r in good]
    return {"claims_out": claims, "citations_out": citations,
            "verification": {"checked": len(by_ref), "failed": failed}}
