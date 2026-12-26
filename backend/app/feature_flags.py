"""Feature flags. Each flag can be overridden with an FF_<NAME> environment variable.

The Azure flags switch Azure OpenAI resources on or off without a code change.
Structure-aware indexing is the default; turning it off gives the text-only baseline used in the evaluation.
"""

from __future__ import annotations

import os
from collections.abc import Mapping

DEFAULT_FLAGS: dict[str, bool] = {
    # Use Azure OpenAI text-embedding-3-large instead of the offline hashing embedder.
    "azure_embeddings_enabled": False,
    # Use an Azure OpenAI chat deployment to polish the answer text. Claims and citations never come from the model.
    "azure_chat_enabled": False,
    # Parse code by symbol, API operations by operation, CI by job. When off, every file is cut into text windows.
    "structure_aware_indexing": True,
    # Re-index only changed files when a new commit is indexed.
    "incremental_indexing_enabled": True,
    # Scan for secrets before indexing and before storing telemetry.
    "secret_scanning_enabled": True,
}

_TRUTHY = {"1", "true", "yes", "on"}


def load_flags(environ: Mapping[str, str] | None = None) -> dict[str, bool]:
    env = os.environ if environ is None else environ
    flags = dict(DEFAULT_FLAGS)
    for name in DEFAULT_FLAGS:
        key = f"FF_{name.upper()}"
        if key in env:
            flags[name] = env[key].strip().lower() in _TRUTHY
    return flags
