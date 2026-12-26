"""Telemetry parser: valid line, redaction, and rejection of invalid lines with the reason."""

import json

import pytest

from app.agents.parser_telemetry_agent import TelemetryRejected, parse_line

GOOD = {"signal_type": "log", "service": "orders-service", "environment": "production", "time": "2026-12-20T04:11:00Z",
        "name": "app.log", "ref": "log:x", "message": 'token="SYNTH-LOG-TOKEN-99"', "attributes": {"k": "v"}}


def line(**overrides):
    return json.dumps({**GOOD, **overrides})


def test_valid_line_is_parsed_and_message_redacted():
    row = parse_line(line())
    assert row["service"] == "orders-service"
    assert "SYNTH-LOG-TOKEN-99" not in row["message"]
    assert row["time"].year == 2026


@pytest.mark.parametrize("field", ["service", "environment", "time", "name", "ref"])
def test_missing_required_field_is_rejected_with_its_name(field):
    data = {k: v for k, v in GOOD.items() if k != field}
    with pytest.raises(TelemetryRejected, match=field):
        parse_line(json.dumps(data))


def test_unknown_signal_type_is_rejected():
    with pytest.raises(TelemetryRejected, match="unknown signal_type"):
        parse_line(line(signal_type="profile"))


def test_bad_timestamp_is_rejected():
    with pytest.raises(TelemetryRejected, match="ISO 8601"):
        parse_line(line(time="yesterday"))


def test_invalid_json_is_rejected():
    with pytest.raises(TelemetryRejected, match="not valid JSON"):
        parse_line("{not json")


def test_attribute_secrets_are_redacted_too():
    row = parse_line(line(attributes={"auth": 'token="SYNTH-LOG-TOKEN-99"'}))
    assert "SYNTH-LOG-TOKEN-99" not in json.dumps(row["attributes"], default=str)
