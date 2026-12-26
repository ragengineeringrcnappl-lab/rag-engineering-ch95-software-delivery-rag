"""Parser agent: OpenAPI 3 documents (YAML or JSON).

One chunk per operation, with the request schema expanded to its required and optional fields and
the documented response codes. The spec version is taken from `info.version`, so answers can be pinned
to a version. Operations are returned as ApiOperation rows for the contract diff.
"""

from __future__ import annotations

import re

import yaml

from app.ingestion.types import ChunkDraft, ParseResult

PARSER = "openapi-yaml"
PARSER_VERSION = "1.0.0"
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def parse(path: str, text: str) -> ParseResult | None:
    """Return None when the file is not an OpenAPI document, so other parsers can take it."""
    doc = yaml.safe_load(text)
    if not isinstance(doc, dict) or "openapi" not in doc or "paths" not in doc:
        return None
    spec_version = str(doc.get("info", {}).get("version", "unknown"))
    service_title = str(doc.get("info", {}).get("title", path))
    schemas = doc.get("components", {}).get("schemas", {})
    lines = text.splitlines()
    result = ParseResult(language="yaml", parser=PARSER, parser_version=PARSER_VERSION,
                         coverage="full", extraction_confidence=0.98)

    def line_of(pattern: str, default: int = 1) -> int:
        for index, line in enumerate(lines, start=1):
            if re.search(pattern, line):
                return index
        return default

    for route, methods in (doc.get("paths") or {}).items():
        for method, op in (methods or {}).items():
            if method not in HTTP_METHODS or not isinstance(op, dict):
                continue
            op_id = str(op.get("operationId", f"{method}_{route}"))
            summary = str(op.get("summary", ""))
            body_schema = (op.get("requestBody", {}).get("content", {}).get("application/json", {})
                           .get("schema", {}))
            ref = body_schema.get("$ref")
            schema_name = ref.split("/")[-1] if ref else None
            schema = schemas.get(schema_name, {}) if schema_name else {}
            required = list(schema.get("required", []))
            fields = list(schema.get("properties", {}).keys())
            codes = sorted(str(code) for code in (op.get("responses") or {}).keys())
            op_line = line_of(rf"operationId:\s*{re.escape(op_id)}\b")
            route_line = line_of(rf"^\s*{re.escape(route)}:")
            label = f"{method.upper()} {route}"
            result.api_operations.append({
                "method": method.upper(), "path": route, "operation_id": op_id, "summary": summary,
                "schema_ref": ref, "request_required": required, "request_fields": fields,
                "response_codes": codes, "spec_version": spec_version, "line": route_line,
            })
            result.edges.append((f"{path}#{op_id}", "documents", label))
            required_text = ", ".join(required) or "none"
            field_text = ", ".join(fields) or "none"
            content = (
                f"{label} ({service_title}, spec {spec_version}). operationId {op_id}. {summary}. "
                f"Request schema {schema_name or 'none'}: required fields {required_text}; "
                f"all fields {field_text}. Documented responses: {', '.join(codes) or 'none'}."
            )
            result.chunks.append(ChunkDraft("api", route_line, max(op_line, route_line), content, op_id, "operation"))
    return result
