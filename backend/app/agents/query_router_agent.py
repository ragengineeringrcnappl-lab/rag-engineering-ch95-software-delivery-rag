"""Agent 2 - Query router. Decides which retrievers a question needs, from its wording.

Pure function, so it is unit tested. It returns modalities (code, api, doc, ci, telemetry), whether the
question is an incident question (which asks for alignment across evidence), a pinned spec version,
a named operation such as `POST /v1/orders`, an environment and the repositories it names.
"""

from __future__ import annotations

import re

API_WORDS = ("api", "endpoint", "route", "schema", "field", "required", "version", "spec", "openapi",
             "contract", "request", "response", "operation", "breaking", "v1", "v2", "status code", "parameter")
DOC_WORDS = ("adr", "decision", "runbook", "why was", "rationale", "procedure", "playbook", "consequence",
             "document", "policy", "step")
CI_WORDS = ("pipeline", "workflow", "github actions", " ci ", "job", "build", "staging deploy", "deploy job")
TELEMETRY_WORDS = ("5xx", "4xx", "error rate", "errors", "spike", "trace", "log", "metric", "latency",
                   "timeout", "incident", "after deploy", "after the deploy", "since the last", "regression",
                   "symptom", "anomaly", "outage", "p99", "returning")
INCIDENT_WORDS = ("5xx", "spike", "after deploy", "after the deploy", "since the last", "incident", "regression",
                  "outage", "returning", "cause", "started")
CODE_WORDS = ("function", "class", "symbol", "handler", "module", "file", "implement", "defined", "where",
              "calls", "code", "commit", "diff", "line", "worker", "changed", "method", "reserve", "main")
OPERATION = re.compile(r"\b(GET|POST|PUT|PATCH|DELETE)\s+(/[\w/{}.\-]+)")
SPEC = re.compile(r"\bv(\d)\b|spec\s+(\d+)\.\d+\.\d+")
ENVIRONMENT = re.compile(r"\b(production|prod|staging)\b")


def route_question(question: str, repo_aliases: dict[str, str]) -> dict:
    q = " " + question.lower() + " "
    modalities: list[str] = []

    def hit(words) -> bool:
        return any(w in q for w in words)

    if hit(API_WORDS) or OPERATION.search(question):
        modalities.append("api")
    if hit(DOC_WORDS):
        modalities.append("doc")
    if hit(CI_WORDS):
        modalities.append("ci")
    telemetry = hit(TELEMETRY_WORDS)
    if telemetry:
        modalities.append("telemetry")
    if hit(CODE_WORDS) or not modalities:
        modalities.append("code")
    incident = hit(INCIDENT_WORDS)
    if incident:
        for extra in ("telemetry", "code", "api", "doc"):
            if extra not in modalities:
                modalities.append(extra)

    op = OPERATION.search(question)
    # Paths such as /v1/orders contain "v1" but do not pin a spec version, so strip them first.
    spec = SPEC.search(re.sub(r"/[\w/{}.\-]+", " ", question))
    env = ENVIRONMENT.search(q)
    repos = sorted({repo for alias, repo in repo_aliases.items() if re.search(rf"\b{re.escape(alias)}\b", q)})
    version_pin = None
    if spec:
        major = spec.group(1) or spec.group(2)
        version_pin = f"major:{major}"
    return {
        "modalities": sorted(set(modalities), key=["code", "api", "doc", "ci", "telemetry"].index),
        "incident": incident,
        "operation": {"method": op.group(1), "path": op.group(2)} if op else None,
        "version_pin": version_pin,
        "environment": ("production" if env.group(1) == "prod" else env.group(1)) if env else None,
        "repo_mentions": repos,
        "wants_breaking": hit(("breaking", "changed between", "change between", "difference")),
    }


async def run(state: dict, deps) -> dict:
    return {"route": route_question(state["question"], deps.aliases)}
