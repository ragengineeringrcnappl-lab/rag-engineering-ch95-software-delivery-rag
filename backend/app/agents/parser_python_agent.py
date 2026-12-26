"""Parser agent: Python source by AST (stdlib `ast`).

Extracts top-level functions, classes and methods with exact line ranges, a normalised content hash,
the names each symbol calls, and FastAPI-style route decorators (`@router.post("/v1/orders")`).
Route decorators become API edges, so a 5xx on a route can be walked back to its handler.
A file that does not parse keeps its text as 'partial' coverage with low confidence, so the gap is disclosed.
"""

from __future__ import annotations

import ast
import hashlib

from app.ingestion.chunking import split_with_lines, window_lines
from app.ingestion.types import ChunkDraft, ParseResult

PARSER = "python-ast"
PARSER_VERSION = "1.0.0"
ROUTE_METHODS = {"get", "post", "put", "patch", "delete"}


def _normalised_hash(source: str) -> str:
    collapsed = "\n".join(" ".join(line.split()) for line in source.splitlines() if line.strip())
    return hashlib.sha256(collapsed.encode("utf-8")).hexdigest()


def _route_of(node: ast.AST) -> tuple[str, str] | None:
    for decorator in getattr(node, "decorator_list", []):
        if (
            isinstance(decorator, ast.Call)
            and isinstance(decorator.func, ast.Attribute)
            and decorator.func.attr in ROUTE_METHODS
            and decorator.args
            and isinstance(decorator.args[0], ast.Constant)
            and isinstance(decorator.args[0].value, str)
            and decorator.args[0].value.startswith("/")
        ):
            return decorator.func.attr.upper(), decorator.args[0].value
    return None


def _callees(node: ast.AST) -> list[str]:
    names: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            if isinstance(child.func, ast.Name):
                names.add(child.func.id)
            elif isinstance(child.func, ast.Attribute):
                names.add(child.func.attr)
    return sorted(names)


def parse(path: str, text: str) -> ParseResult:
    try:
        tree = ast.parse(text)
    except SyntaxError as exc:
        chunks = [ChunkDraft("code", s, e, body) for s, e, body in window_lines(text)]
        return ParseResult(
            language="python", parser=PARSER, parser_version=PARSER_VERSION, coverage="partial",
            extraction_confidence=0.3, chunks=chunks,
            notes=f"syntax error at line {exc.lineno}; indexed as text windows",
        )

    lines = text.splitlines()
    result = ParseResult(language="python", parser=PARSER, parser_version=PARSER_VERSION,
                         coverage="full", extraction_confidence=0.95)
    first_symbol_line = None

    def add_symbol(node, qual: str, kind: str) -> None:
        nonlocal first_symbol_line
        start = min([node.lineno] + [d.lineno for d in node.decorator_list])
        end = node.end_lineno or node.lineno
        source = "\n".join(lines[start - 1:end])
        route = _route_of(node)
        result.symbols.append({
            "name": node.name, "qual": qual, "kind": kind, "start_line": start, "end_line": end,
            "hash": _normalised_hash(source), "calls": _callees(node),
            "route": {"method": route[0], "path": route[1]} if route else None,
        })
        if first_symbol_line is None or start < first_symbol_line:
            first_symbol_line = start
        if len(source) <= 1200:
            result.chunks.append(ChunkDraft("code", start, end, source, qual, kind))
        else:
            for s, e, body in split_with_lines(source, base_line=start):
                result.chunks.append(ChunkDraft("code", s, e, body, qual, kind))
        if route:
            result.edges.append((f"{path}#{qual}", "implements", f"{route[0]} {route[1]}"))

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            add_symbol(node, node.name, "function")
        elif isinstance(node, ast.ClassDef):
            add_symbol(node, node.name, "class")
            for child in node.body:
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    add_symbol(child, f"{node.name}.{child.name}", "method")

    header_end = (first_symbol_line - 1) if first_symbol_line else len(lines)
    header = "\n".join(lines[:header_end])
    if header.strip():
        for s, e, body in split_with_lines(header, base_line=1):
            result.chunks.append(ChunkDraft("code", s, e, body, None, "module"))
    return result
