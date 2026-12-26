"""Query router, graph agent, contract diff and reachability: normal, boundary and negative cases."""

from app.agents.api_contract_agent import contract_changes
from app.agents.graph_agent import changed_symbols, handler_for, infer_operation, reachable
from app.agents.query_router_agent import route_question

ALIASES = {"orders-service": "orders-service", "orders": "orders-service",
           "payments-gateway": "payments-gateway", "payments": "payments-gateway"}


def test_incident_question_selects_telemetry_code_api_and_doc():
    r = route_question("Why does POST /v1/orders return 5xx since the last production deployment?", ALIASES)
    assert r["incident"] is True
    assert {"telemetry", "code", "api", "doc"} <= set(r["modalities"])
    assert r["operation"] == {"method": "POST", "path": "/v1/orders"}
    assert r["environment"] == "production"


def test_api_path_does_not_pin_a_version():
    assert route_question("Is customer_ref required in POST /v1/orders?", ALIASES)["version_pin"] is None


def test_explicit_v2_pins_the_major_version():
    assert route_question("Is customer_ref required in v2 of the orders API?", ALIASES)["version_pin"] == "major:2"


def test_question_without_keywords_defaults_to_code():
    assert route_question("hello there friend", ALIASES)["modalities"] == ["code"]


def test_named_repositories_are_resolved_by_alias():
    r = route_question("Did payments change the orders deploy?", ALIASES)
    assert r["repo_mentions"] == ["orders-service", "payments-gateway"]


def test_prod_alias_normalises_to_production():
    assert route_question("5xx in prod today", ALIASES)["environment"] == "production"


def test_changed_symbols_detects_hash_change_and_new_symbols_only():
    before = [{"path": "a.py", "qual": "f", "hash": "1"}, {"path": "a.py", "qual": "g", "hash": "2"}]
    after = [{"path": "a.py", "qual": "f", "hash": "9"}, {"path": "a.py", "qual": "g", "hash": "2"},
             {"path": "b.py", "qual": "h", "hash": "3"}]
    assert {(s["path"], s["qual"]) for s in changed_symbols(before, after)} == {("a.py", "f"), ("b.py", "h")}


def test_reachability_follows_calls_and_stops_at_unrelated_code():
    syms = [
        {"path": "h.py", "qual": "handler", "name": "handler", "calls": ["service"]},
        {"path": "s.py", "qual": "service", "name": "service", "calls": ["client"]},
        {"path": "c.py", "qual": "client", "name": "client", "calls": []},
        {"path": "u.py", "qual": "unrelated", "name": "unrelated", "calls": []},
    ]
    assert reachable(syms, "h.py", "handler") == {("h.py", "handler"), ("s.py", "service"), ("c.py", "client")}


def test_reachability_terminates_on_recursion():
    syms = [{"path": "r.py", "qual": "f", "name": "f", "calls": ["f"]}]
    assert reachable(syms, "r.py", "f") == {("r.py", "f")}


def test_handler_lookup_by_method_and_path():
    syms = [{"path": "h.py", "qual": "create", "route": {"method": "POST", "path": "/v1/orders"}}]
    assert handler_for(syms, "POST", "/v1/orders")["qual"] == "create"
    assert handler_for(syms, "GET", "/v1/orders") is None


def test_infer_operation_picks_highest_5xx_route_in_environment():
    tel = [
        {"signal_type": "metric", "name": "http.server.5xx_rate", "environment": "production", "value": 0.2,
         "attributes": {"http.route": "/v1/orders", "http.request.method": "POST"}},
        {"signal_type": "metric", "name": "http.server.5xx_rate", "environment": "production", "value": 0.9,
         "attributes": {"http.route": "/v1/other", "http.request.method": "GET"}},
        {"signal_type": "metric", "name": "http.server.5xx_rate", "environment": "staging", "value": 1.0,
         "attributes": {"http.route": "/v1/staging-only", "http.request.method": "GET"}},
    ]
    assert infer_operation(tel, ["production"]) == {"method": "GET", "path": "/v1/other"}
    assert infer_operation(tel, ["dev"]) is None


V1 = [{"method": "POST", "path": "/v1/orders", "request_required": ["sku", "quantity"],
       "request_fields": ["sku", "quantity", "customer_ref"], "response_codes": ["201", "422", "503"]},
      {"method": "GET", "path": "/v1/orders/{id}", "request_required": [], "request_fields": [], "response_codes": ["200"]}]


def test_required_field_added_is_breaking():
    v2 = [{**V1[0], "request_required": ["sku", "quantity", "customer_ref"]}, V1[1]]
    changes = contract_changes(V1, v2)
    assert [(c["kind"], c["field"], c["breaking"]) for c in changes] == [("required_field_added", "customer_ref", True)]


def test_optional_field_added_is_not_breaking():
    v2 = [{**V1[0], "request_fields": ["sku", "quantity", "customer_ref", "note"]}, V1[1]]
    changes = contract_changes(V1, v2)
    assert changes == [{"kind": "optional_field_added", "operation": "POST /v1/orders", "field": "note",
                        "breaking": False, "detail": "note is optional"}]


def test_removed_operation_and_response_code_are_breaking():
    v2 = [{**V1[0], "response_codes": ["201", "422"]}]
    kinds = {(c["kind"], c["breaking"]) for c in contract_changes(V1, v2)}
    assert ("response_removed", True) in kinds and ("operation_removed", True) in kinds


def test_identical_versions_have_no_changes():
    assert contract_changes(V1, V1) == []
