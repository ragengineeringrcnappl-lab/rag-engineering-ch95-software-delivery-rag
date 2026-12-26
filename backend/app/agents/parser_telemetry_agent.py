"""Parser agent: telemetry records (JSON lines of traces, logs and metric points).

Validates the required fields, parses timestamps, and redacts secrets in messages and attributes
before a row is stored. Invalid lines are rejected with a reason, never silently stored.
"""

from __future__ import annotations

import json
from datetime import datetime

from app.security.secret_scanner import redact_value

PARSER_VERSION = "1.0.0"
SIGNALS = {"trace", "log", "metric"}
REQUIRED = ("signal_type", "service", "environment", "time", "name", "ref")


class TelemetryRejected(ValueError):
    """A telemetry line failed validation. The message says which field, never the content."""


def parse_line(line: str) -> dict:
    try:
        raw = json.loads(line)
    except json.JSONDecodeError as exc:
        raise TelemetryRejected("line is not valid JSON") from exc
    for field in REQUIRED:
        if not raw.get(field):
            raise TelemetryRejected(f"missing field {field}")
    if raw["signal_type"] not in SIGNALS:
        raise TelemetryRejected(f"unknown signal_type {raw['signal_type']}")
    try:
        when = datetime.fromisoformat(str(raw["time"]).replace("Z", "+00:00"))
    except ValueError as exc:
        raise TelemetryRejected("time is not ISO 8601") from exc
    sampling = raw.get("sampling") or {}
    return {
        "trace_or_metric_ref": raw["ref"],
        "service": raw["service"],
        "environment": raw["environment"],
        "deployment_id": raw.get("deployment_id"),
        "time": when,
        "signal_type": raw["signal_type"],
        "name": raw["name"],
        "value": raw.get("value"),
        "trace_id": raw.get("trace_id"),
        "span_id": raw.get("span_id"),
        "correlation_id": raw.get("correlation_id"),
        "message": redact_value(raw.get("message")),
        "attributes": redact_value(raw.get("attributes") or {}),
        "sampling_metadata": sampling,
    }
