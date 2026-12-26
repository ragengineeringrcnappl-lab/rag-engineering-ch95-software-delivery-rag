"""Approximate token counts for budgets. About 1.3 tokens per word; conservative for enforcement."""

from __future__ import annotations

TOKENS_PER_WORD = 1.3


def approx_tokens(text: str) -> int:
    return max(1, int(len(text.split()) * TOKENS_PER_WORD))


def truncate_to_tokens(text: str, max_tokens: int) -> str:
    limit = max(1, int(max_tokens / TOKENS_PER_WORD))
    return " ".join(text.split()[:limit])
