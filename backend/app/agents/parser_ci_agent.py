"""Parser agent: CI/CD workflow files (GitHub Actions style YAML).

One chunk per job, with its needs, environment and run commands. Jobs that deploy are linked to
their environment, so a deployment can be traced to the workflow that produced it.
"""

from __future__ import annotations

import re

import yaml

from app.ingestion.types import ChunkDraft, ParseResult

PARSER = "ci-yaml"
PARSER_VERSION = "1.0.0"


def parse(path: str, text: str) -> ParseResult | None:
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict) or not isinstance(doc.get("jobs"), dict):
        return None
    workflow = str(doc.get("name", path))
    lines = text.splitlines()
    result = ParseResult(language="yaml", parser=PARSER, parser_version=PARSER_VERSION,
                         coverage="full", extraction_confidence=0.97)
    for job_name, job in doc["jobs"].items():
        if not isinstance(job, dict):
            continue
        needs = job.get("needs", [])
        needs = [needs] if isinstance(needs, str) else list(needs or [])
        environment = job.get("environment")
        env_name = environment.get("name") if isinstance(environment, dict) else environment
        commands = [str(step.get("run")) for step in job.get("steps", []) if isinstance(step, dict) and step.get("run")]
        start = next((i for i, l in enumerate(lines, start=1) if re.match(rf"^\s*{re.escape(job_name)}:", l)), 1)
        end = start + max(1, len(commands) * 2 + 3)
        content = (
            f"Workflow {workflow} ({path}), job {job_name}. Needs: {', '.join(needs) or 'none'}. "
            f"Environment: {env_name or 'none'}. Run steps: {'; '.join(commands) or 'none'}."
        )
        result.chunks.append(ChunkDraft("ci", start, end, content, job_name, "ci_job"))
        if env_name and "deploy" in job_name:
            result.edges.append((f"{path}#{job_name}", "deploys_to", f"environment:{env_name}"))
    return result
