"""Agent 5 - Code retrieval. Searches code chunks (AST symbols, module headers, fallback windows) in scope."""

from __future__ import annotations

import asyncio

from app.data_plane.retrieval import search_chunks
from app.evidence import citation_for_chunk


async def run(state: dict, deps) -> dict:
    if "code" not in state["scope"]["signals"]:
        return {}
    rows = await asyncio.to_thread(
        search_chunks, deps.pool, repo_ids=state["scope"]["repos"], modalities=["code"],
        embedding=deps.embedder.embed_query(state["question"]),
        embedding_model=deps.embedder.__class__.__name__, question=state["question"], top_k=state["top_k"])
    evidence = dict(state.get("evidence", {}))
    passages = []
    for row in rows:
        citation = citation_for_chunk(row, row["repo_id"])
        evidence[citation["ref"]] = citation
        passages.append({"ref": citation["ref"], "row": row})
    return {"passages": state.get("passages", []) + passages, "evidence": evidence}
