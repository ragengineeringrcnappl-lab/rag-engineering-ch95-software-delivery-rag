"""Secret scanning: positive, boundary, negative and blocking cases."""

from app.security.secret_scanner import redact_value, scan_text


def test_assignment_secret_is_redacted_and_counted():
    text = 'INVENTORY_API_KEY = "SYNTH-NOT-A-REAL-KEY-7f3a9c"\n'
    result = scan_text(text)
    assert "SYNTH-NOT-A-REAL-KEY" not in result.text
    assert "[REDACTED:assignment_secret]" in result.text
    assert [f.rule for f in result.findings] == ["assignment_secret"]
    assert result.findings[0].line == 1


def test_finding_stores_fingerprint_not_value():
    result = scan_text('token="SYNTH-LOG-TOKEN-99"')
    assert "SYNTH-LOG-TOKEN-99" not in repr(result.findings)
    assert len(result.findings[0].fingerprint) == 12


def test_private_key_blocks_the_whole_file():
    result = scan_text("-----BEGIN PRIVATE KEY-----\nabc\n-----END PRIVATE KEY-----")
    assert result.blocked is True
    assert result.text == ""
    assert result.findings[0].action == "block"


def test_short_values_are_not_flagged():
    result = scan_text('token = "x"\npassword = "short"')
    assert result.findings == []
    assert result.text == 'token = "x"\npassword = "short"'


def test_identifiers_that_only_contain_a_keyword_are_not_flagged():
    text = "token_budget = 4000\npassword_policy = \"minimum-length\"\n"
    assert scan_text(text).findings == []


def test_bearer_token_is_redacted():
    result = scan_text("Authorization: Bearer abcdef0123456789XYZ")
    assert "abcdef0123456789XYZ" not in result.text
    assert result.findings[0].rule == "bearer_token"


def test_aws_key_id_is_redacted():
    result = scan_text("id=AKIAABCDEFGHIJKLMNOP")
    assert "AKIAABCDEFGHIJKLMNOP" not in result.text


def test_redact_value_walks_nested_structures():
    value = {"msg": 'token="SYNTH-LOG-TOKEN-99"', "attrs": [{"x": "plain"}]}
    out = redact_value(value)
    assert "SYNTH-LOG-TOKEN-99" not in str(out)
    assert out["attrs"][0]["x"] == "plain"


def test_clean_text_passes_through_unchanged():
    text = "def reserve_stock(sku, quantity):\n    return sku\n"
    assert scan_text(text).text == text
