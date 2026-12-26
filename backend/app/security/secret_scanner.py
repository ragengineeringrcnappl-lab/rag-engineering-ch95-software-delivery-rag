"""Secret scanning before anything is indexed or stored as telemetry.

Rules are deliberately simple and explainable (regular expressions, no ML):
  * private_key            -> the whole file is blocked (not indexed) and a finding is recorded
  * assignment_secret      -> the value in `api_key|secret|token|password = "..."` is redacted
  * aws_access_key_id      -> the key id is redacted
  * bearer_token           -> the credential after `Bearer` is redacted

A finding stores a SHA-256 fingerprint of the value, never the value itself.
Short values (under 8 characters) are not flagged, so `token = "x"` stays readable.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field

REDACTED = "[REDACTED:{rule}]"

RULES: list[tuple[str, re.Pattern, str, int]] = [
    # name, pattern, action, group that holds the sensitive value (0 = whole match)
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----"), "block", 0),
    ("assignment_secret", re.compile(r"""(?i)(?:api[_-]?key|secret|token|password)["']?\s*[:=]\s*["']([^"'\s]{8,})["']"""), "redact", 1),
    ("aws_access_key_id", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), "redact", 0),
    ("bearer_token", re.compile(r"(?i)bearer\s+([A-Za-z0-9._\-]{16,})"), "redact", 1),
]


@dataclass
class Finding:
    rule: str
    line: int
    fingerprint: str
    action: str


@dataclass
class ScanResult:
    text: str
    findings: list[Finding] = field(default_factory=list)
    blocked: bool = False


def _fingerprint(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:12]


def scan_text(text: str) -> ScanResult:
    findings: list[Finding] = []
    for rule, pattern, action, group in RULES:
        for match in pattern.finditer(text):
            line = text.count("\n", 0, match.start()) + 1
            value = match.group(group) if group else match.group(0)
            findings.append(Finding(rule=rule, line=line, fingerprint=_fingerprint(value), action=action))
    if any(f.action == "block" for f in findings):
        return ScanResult(text="", findings=findings, blocked=True)

    redacted = text
    for rule, pattern, _action, group in RULES:
        if group == 0:
            redacted = pattern.sub(REDACTED.format(rule=rule), redacted)
        else:
            def _swap(match: re.Match, rule: str = rule, group: int = group) -> str:
                whole = match.group(0)
                value = match.group(group)
                start = match.start(group) - match.start(0)
                end = match.end(group) - match.start(0)
                return whole[:start] + REDACTED.format(rule=rule) + whole[end:]

            redacted = pattern.sub(_swap, redacted)
    return ScanResult(text=redacted, findings=findings, blocked=False)


def redact_value(value):
    """Redact every string inside a JSON-like structure (used for telemetry attributes and messages)."""
    if isinstance(value, str):
        return scan_text(value).text
    if isinstance(value, dict):
        return {key: redact_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_value(item) for item in value]
    return value
