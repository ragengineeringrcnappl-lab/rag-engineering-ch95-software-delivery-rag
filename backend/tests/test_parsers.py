"""Parser agents: normal, boundary, negative (not-this-format) and degraded (fallback) cases."""

from app.agents import parser_ci_agent, parser_fallback_agent, parser_markdown_agent, parser_openapi_agent
from app.agents import parser_python_agent
from app.agents.ingestion_agent import classify_path, dispatch
from tests.helpers import FIXTURES

SRC = FIXTURES / "repos" / "orders-service" / "snapshots"


def _read(snapshot, path):
    return (SRC / snapshot / path).read_text(encoding="utf-8")


def test_python_parser_finds_functions_classes_and_methods_with_lines():
    result = parser_python_agent.parse("app/handlers/orders.py", _read("a1f3c2d", "app/handlers/orders.py"))
    names = {s["qual"]: s for s in result.symbols}
    assert {"create_order", "get_order", "cancel_order"} <= set(names)
    assert names["create_order"]["kind"] == "function"
    assert names["create_order"]["start_line"] <= names["create_order"]["end_line"]
    assert result.coverage == "full"


def test_python_parser_records_route_and_edge_for_fastapi_decorator():
    result = parser_python_agent.parse("app/handlers/orders.py", _read("a1f3c2d", "app/handlers/orders.py"))
    create = next(s for s in result.symbols if s["qual"] == "create_order")
    assert create["route"] == {"method": "POST", "path": "/v1/orders"}
    assert ("app/handlers/orders.py#create_order", "implements", "POST /v1/orders") in result.edges


def test_python_parser_records_callees_for_reachability():
    result = parser_python_agent.parse("app/handlers/orders.py", _read("a1f3c2d", "app/handlers/orders.py"))
    create = next(s for s in result.symbols if s["qual"] == "create_order")
    assert "reserve_stock" in create["calls"]


def test_python_symbol_hash_ignores_whitespace_only_changes():
    a = parser_python_agent._normalised_hash("def f(x):\n    return x\n")
    b = parser_python_agent._normalised_hash("def f(x):\n        return   x\n\n")
    assert a == b


def test_python_syntax_error_is_partial_with_low_confidence_not_silent():
    result = parser_python_agent.parse("broken.py", "def f(:\n    pass\n")
    assert result.coverage == "partial"
    assert result.extraction_confidence < 0.5
    assert "syntax error" in result.notes
    assert result.chunks


def test_openapi_parser_reads_spec_version_and_operations():
    result = parser_openapi_agent.parse("openapi/orders.yaml", _read("7c0e9b4", "openapi/orders.yaml"))
    ops = {(o["method"], o["path"]): o for o in result.api_operations}
    assert ops[("POST", "/v1/orders")]["spec_version"] == "2.0.0"
    assert ops[("POST", "/v1/orders")]["request_required"] == ["sku", "quantity", "customer_ref"]
    assert "503" in ops[("POST", "/v1/orders")]["response_codes"]


def test_openapi_v1_has_optional_customer_ref():
    result = parser_openapi_agent.parse("openapi/orders.yaml", _read("a1f3c2d", "openapi/orders.yaml"))
    post = next(o for o in result.api_operations if o["method"] == "POST")
    assert post["request_required"] == ["sku", "quantity"]
    assert post["spec_version"] == "1.0.0"


def test_openapi_parser_declines_a_non_spec_yaml():
    assert parser_openapi_agent.parse("x.yml", "name: not-a-spec\n") is None


def test_ci_parser_links_deploy_job_to_its_environment():
    result = parser_ci_agent.parse(".github/workflows/deploy.yml", _read("7c0e9b4", ".github/workflows/deploy.yml"))
    jobs = {c.symbol for c in result.chunks}
    assert {"test", "deploy-staging", "deploy-production"} <= jobs
    assert any(src.endswith("#deploy-production") and rel == "deploys_to" for src, rel, _ in result.edges)


def test_ci_parser_declines_a_non_workflow_yaml():
    assert parser_ci_agent.parse("x.yml", "a: 1\n") is None


def test_markdown_parser_keeps_section_titles_and_line_ranges():
    result = parser_markdown_agent.parse("docs/adr/ADR-021.md", _read("7c0e9b4", "docs/adr/ADR-021-inventory-reservation-budget.md"))
    headings = {c.symbol for c in result.chunks}
    assert {"Decision", "Consequences"} <= headings
    decision = next(c for c in result.chunks if c.symbol == "Decision")
    assert "200 ms" in decision.content
    assert decision.start_line < decision.end_line or decision.start_line >= 1


def test_fallback_parser_declares_no_symbols_and_low_confidence():
    result = parser_fallback_agent.parse("workers/reconciler/main.go", _read("a1f3c2d", "workers/reconciler/main.go"))
    assert result.coverage == "fallback"
    assert result.extraction_confidence == 0.5
    assert all(c.symbol is None for c in result.chunks)
    assert result.language == "go"


def test_path_rules_exclude_vendor_and_generated_by_default():
    assert classify_path("vendor/thirdparty/legacy_client.py", False).action == "exclude"
    assert classify_path("generated/orders_pb2.py", False).action == "exclude"
    assert classify_path("generated/orders_pb2.py", True).action == "index"
    assert classify_path("app/main.py", False).action == "index"


def test_dispatch_text_only_mode_uses_windows_for_everything():
    result = dispatch("app/handlers/orders.py", _read("a1f3c2d", "app/handlers/orders.py"), structure_aware=False)
    assert result.parser == "text-window"
    assert all(c.modality == "code" and c.symbol is None for c in result.chunks)


def test_dispatch_routes_workflow_yaml_to_ci_and_spec_to_openapi():
    ci = dispatch(".github/workflows/deploy.yml", _read("7c0e9b4", ".github/workflows/deploy.yml"), True)
    spec = dispatch("openapi/orders.yaml", _read("7c0e9b4", "openapi/orders.yaml"), True)
    assert ci.parser == "ci-yaml" and spec.parser == "openapi-yaml"
