"""Source connectors. This project reads synthetic fixtures (repo snapshots, specs, CI files, deployments,
telemetry). A production connector would call the Git host, the deployment API and the telemetry store
through the same functions, so the rest of the pipeline does not change.
"""

from __future__ import annotations

import json
from pathlib import Path


def _root(fixtures_dir: str) -> Path:
    return Path(fixtures_dir)


def list_repo_manifests(fixtures_dir: str) -> list[dict]:
    return [json.loads((p / "repo.json").read_text(encoding="utf-8"))
            for p in sorted((_root(fixtures_dir) / "repos").iterdir()) if (p / "repo.json").exists()]


def load_manifest(fixtures_dir: str, repo_id: str) -> dict:
    path = _root(fixtures_dir) / "repos" / repo_id / "repo.json"
    if not path.exists():
        raise KeyError(repo_id)
    return json.loads(path.read_text(encoding="utf-8"))


def read_snapshot(fixtures_dir: str, repo_id: str, commit_sha: str) -> dict[str, bytes]:
    """Every file of one commit, keyed by repository-relative POSIX path."""
    base = _root(fixtures_dir) / "repos" / repo_id / "snapshots" / commit_sha
    if not base.is_dir():
        raise KeyError(f"no snapshot for {repo_id}@{commit_sha}")
    return {p.relative_to(base).as_posix(): p.read_bytes() for p in sorted(base.rglob("*")) if p.is_file()}


def load_deployments(fixtures_dir: str) -> list[dict]:
    return json.loads((_root(fixtures_dir) / "deployments.json").read_text(encoding="utf-8"))


def load_identities(fixtures_dir: str) -> list[dict]:
    return json.loads((_root(fixtures_dir) / "identities.json").read_text(encoding="utf-8"))["identities"]


def load_access_policy(fixtures_dir: str) -> dict:
    return json.loads((_root(fixtures_dir) / "access_policy.json").read_text(encoding="utf-8"))


def iter_telemetry_lines(fixtures_dir: str):
    path = _root(fixtures_dir) / "telemetry" / "telemetry.jsonl"
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                yield line
