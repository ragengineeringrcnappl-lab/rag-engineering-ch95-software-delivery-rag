"""Dependency container for the data plane. Built once at startup and passed to every agent."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Deps:
    settings: Any
    flags: dict[str, bool]
    pool: Any
    control: Any
    embedder: Any
    answerer: Any
    audit: Any
    repos: dict[str, dict] = field(default_factory=dict)  # repo_id -> manifest
    aliases: dict[str, str] = field(default_factory=dict)  # lowercase alias -> repo_id
