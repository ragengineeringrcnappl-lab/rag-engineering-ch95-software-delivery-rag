"""Plain data carried between parser agents and the ingestion pipeline."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ChunkDraft:
    modality: str  # code | api | doc | ci
    start_line: int
    end_line: int
    content: str
    symbol: str | None = None
    symbol_kind: str | None = None


@dataclass
class ParseResult:
    language: str
    parser: str
    parser_version: str
    coverage: str  # full | partial | fallback | text
    extraction_confidence: float
    chunks: list[ChunkDraft] = field(default_factory=list)
    symbols: list[dict] = field(default_factory=list)
    api_operations: list[dict] = field(default_factory=list)
    edges: list[tuple[str, str, str]] = field(default_factory=list)  # (src, relation, dst)
    notes: str = ""
