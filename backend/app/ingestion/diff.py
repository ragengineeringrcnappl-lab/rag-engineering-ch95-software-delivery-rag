"""Incremental indexing plan. Pure function: compares content hashes of two commits.

changed    present in both commits with a different content hash -> re-parse and re-embed
added      present only in the new commit -> parse and embed
unchanged  same hash -> keep the embeddings and only re-stamp the chunks with the new commit
deleted    present only in the old commit -> remove its chunks and API operations
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class IndexPlan:
    added: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)

    @property
    def to_parse(self) -> list[str]:
        return sorted(self.added + self.changed)


def plan_incremental(previous: dict[str, str], current: dict[str, str]) -> IndexPlan:
    plan = IndexPlan()
    for path, digest in sorted(current.items()):
        if path not in previous:
            plan.added.append(path)
        elif previous[path] != digest:
            plan.changed.append(path)
        else:
            plan.unchanged.append(path)
    plan.deleted = sorted(set(previous) - set(current))
    return plan
