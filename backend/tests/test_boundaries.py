"""Enforce the direction of DayBites imports independently of HTTP coverage."""

import ast
from importlib.util import resolve_name
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "daybites"
TRANSPORT = {"fastapi", "starlette", "daybites.web", "daybites.lab"}
OUTER = {
    "daybites.application",
    "daybites.infrastructure",
    "daybites.agent",
    "daybites.database",
    "daybites.model",
    "sqlite3",
    "httpx",
    "requests",
    "os",
}


def dependencies(path):
    package = ".".join(path.parent.relative_to(APP.parent).parts)
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            for item in node.names:
                yield item.name
        if isinstance(node, ast.ImportFrom):
            base = resolve_name("." * node.level + (node.module or ""), package)
            yield base
            for item in node.names:
                yield base + "." + item.name


@pytest.mark.parametrize("layer", ["domain", "application", "agent", "infrastructure"])
def test_boundary(layer):
    blocked = TRANSPORT | OUTER if layer == "domain" else TRANSPORT
    source = list((APP / layer).rglob("*.py"))
    assert source
    violations = [
        (str(p.relative_to(APP)), dependency)
        for p in source
        for dependency in dependencies(p)
        if any(
            dependency == name or dependency.startswith(name + ".") for name in blocked
        )
    ]
    assert violations == []
