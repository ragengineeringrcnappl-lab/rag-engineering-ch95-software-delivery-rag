"""Stable evidence references and citation builders. Every citation the answer shows is built from one of
these, and the verifier later checks that each one still resolves in the database."""

from __future__ import annotations


def code_ref(repo_id: str, commit_sha: str, path: str, symbol: str | None, start: int, end: int) -> str:
    name = f"#{symbol}" if symbol else ""
    return f"code:{repo_id}@{commit_sha}:{path}{name}:L{start}-L{end}"


def api_ref(service: str, spec_version: str, method: str, path: str) -> str:
    return f"api:{service}@{spec_version}:{method} {path}"


def contract_ref(service: str, from_version: str, to_version: str, operation: str) -> str:
    return f"contract:{service}:{from_version}->{to_version}:{operation}"


def citation_for_chunk(row: dict, repo_id: str) -> dict:
    return {
        "ref": code_ref(repo_id, row["commit_sha"], row["path"], row.get("symbol"), row["start_line"], row["end_line"]),
        "kind": row["modality"],
        "repo_id": repo_id,
        "commit_sha": row["commit_sha"],
        "path": row["path"],
        "symbol": row.get("symbol"),
        "start_line": row["start_line"],
        "end_line": row["end_line"],
        "parser_version": row.get("parser_version"),
        "extraction_confidence": row.get("extraction_confidence"),
        "excerpt": row["content"][:320],
    }


def citation_for_telemetry(row: dict) -> dict:
    t = row["time"].isoformat() if hasattr(row["time"], "isoformat") else str(row["time"])
    attrs = row.get("attributes") or {}
    return {
        "ref": row["ref"],
        "kind": "telemetry",
        "service": row["service"],
        "environment": row["environment"],
        "deployment_id": row.get("deployment_id"),
        "time_start": t,
        "time_end": t,
        "signal_type": row["signal_type"],
        "excerpt": (row.get("message") or f"{row['name']}={row.get('value')}")[:320],
        "symbol": attrs.get("code.function"),
        "path": attrs.get("code.filepath"),
        "extraction_confidence": 1.0,
    }
