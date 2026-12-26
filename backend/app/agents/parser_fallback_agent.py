"""Parser agent: languages without a structure parser (here Go and other unknown text).

It cuts the file into 40-line windows and says so. Confidence is 0.5 and coverage is 'fallback',
which the answer reports as extraction uncertainty. This is the honest path: no symbols are invented.
"""

from __future__ import annotations

from app.ingestion.chunking import window_lines
from app.ingestion.types import ChunkDraft, ParseResult

PARSER = "fallback-window"
PARSER_VERSION = "1.0.0"


def language_of(path: str) -> str:
    suffix = path.rsplit(".", 1)[-1].lower() if "." in path else "text"
    return {"go": "go", "ts": "typescript", "js": "javascript", "java": "java", "md": "markdown"}.get(suffix, suffix)


def parse(path: str, text: str) -> ParseResult:
    chunks = [ChunkDraft("code", s, e, body) for s, e, body in window_lines(text)]
    return ParseResult(
        language=language_of(path), parser=PARSER, parser_version=PARSER_VERSION, coverage="fallback",
        extraction_confidence=0.5, chunks=chunks,
        notes="no structure parser for this language; symbols are not extracted",
    )
