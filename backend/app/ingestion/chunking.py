"""Chunking with LangChain's recursive splitter. Every chunk keeps its exact line range.

Line ranges matter: a citation must resolve to the commit and the lines it names. The splitter's
`add_start_index` gives the character offset of each chunk, and the offset is converted to a line.
"""

from __future__ import annotations

from langchain_text_splitters import RecursiveCharacterTextSplitter

CODE_CHUNK_CHARS = 1200
CODE_CHUNK_OVERLAP = 120
DOC_CHUNK_CHARS = 900
DOC_CHUNK_OVERLAP = 90
WINDOW_LINES = 40


def split_with_lines(text: str, base_line: int = 1, chunk_chars: int = CODE_CHUNK_CHARS,
                     overlap: int = CODE_CHUNK_OVERLAP) -> list[tuple[int, int, str]]:
    """Return (start_line, end_line, content) for each chunk of `text`. `base_line` is the first line of text."""
    if not text.strip():
        return []
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_chars,
        chunk_overlap=overlap,
        separators=["\n\n", "\n", " ", ""],
        add_start_index=True,
    )
    pieces: list[tuple[int, int, str]] = []
    for doc in splitter.create_documents([text]):
        content = doc.page_content.strip("\n")
        if not content.strip():
            continue
        start_index = doc.metadata["start_index"]
        start_line = base_line + text.count("\n", 0, start_index)
        end_line = start_line + content.count("\n")
        pieces.append((start_line, end_line, content))
    return pieces


def window_lines(text: str, window: int = WINDOW_LINES) -> list[tuple[int, int, str]]:
    """Fixed-size line windows. Used when no structure parser applies, and by the text-only baseline."""
    lines = text.splitlines()
    out: list[tuple[int, int, str]] = []
    for offset in range(0, len(lines), window):
        block = lines[offset:offset + window]
        if not any(line.strip() for line in block):
            continue
        out.append((offset + 1, offset + len(block), "\n".join(block)))
    return out
