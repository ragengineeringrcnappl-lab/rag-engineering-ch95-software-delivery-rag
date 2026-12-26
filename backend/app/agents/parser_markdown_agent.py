"""Parser agent: ADRs and runbooks (Markdown). Splits on headings so each section keeps its title and lines."""

from __future__ import annotations

import re

from app.ingestion.chunking import split_with_lines
from app.ingestion.types import ChunkDraft, ParseResult

PARSER = "markdown-heading"
PARSER_VERSION = "1.0.0"
_HEADING = re.compile(r"^#{1,3}\s+(.*)$")


def parse(path: str, text: str) -> ParseResult:
    lines = text.splitlines()
    sections: list[tuple[str, int, list[str]]] = []
    first_h1 = next((m.group(1).strip() for m in (re.match(r"^#\s+(.*)$", l) for l in lines) if m), path)
    title = first_h1
    current_title, current_start, buffer = "preamble", 1, []
    for number, line in enumerate(lines, start=1):
        match = _HEADING.match(line)
        if match:
            if buffer and any(b.strip() for b in buffer):
                sections.append((current_title, current_start, buffer))
            current_title, current_start, buffer = match.group(1).strip(), number, [line]
        else:
            buffer.append(line)
    if buffer and any(b.strip() for b in buffer):
        sections.append((current_title, current_start, buffer))

    result = ParseResult(language="markdown", parser=PARSER, parser_version=PARSER_VERSION,
                         coverage="full", extraction_confidence=0.96)
    for heading, start, body in sections:
        body_text = "\n".join(body)
        prefix = f"{title} / {heading}:\n"
        for s, e, chunk in split_with_lines(body_text, base_line=start, chunk_chars=900, overlap=90):
            result.chunks.append(ChunkDraft("doc", s, e, prefix + chunk, heading, "section"))
    return result
