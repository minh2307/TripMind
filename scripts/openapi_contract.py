"""Project the deployed FastAPI routes into the v1 OpenAPI distribution."""

from __future__ import annotations

import ast
import inspect
import re
import sys
from functools import cache
from http import HTTPStatus
from pathlib import Path
from textwrap import dedent


ROOT = Path(__file__).resolve().parents[1]
METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}
PROBLEM_SCHEMA = {
    "type": "object",
    "required": ["type", "title", "status", "error_code", "detail", "trace_id"],
    "properties": {name: {"type": "integer" if name == "status" else "string"}
                   for name in ("type", "title", "status", "error_code", "detail", "trace_id")},
}
GOLD_DESTINATION = {
    "type": "object",
    "required": ["destination_id", "canonical_name", "category", "latitude", "longitude",
                 "province_code", "verification_status", "data_quality_score", "primary_source", "is_stale", "updated_at"],
    "properties": {
        "destination_id": {"type": "string", "format": "uuid"},
        "canonical_name": {"type": "string"},
        "category": {"type": "string"},
        "latitude": {"type": "number"},
        "longitude": {"type": "number"},
        "province_code": {"type": "string"},
        "opening_hours_json": {"type": "object", "nullable": True},
        "estimated_ticket_price_vnd": {"type": "integer", "nullable": True},
        "verification_status": {"type": "string", "enum": ["VERIFIED", "UNVERIFIED", "STALE"]},
        "data_quality_score": {"type": "integer", "minimum": 0, "maximum": 100},
        "primary_source": {"type": "string"},
        "is_stale": {"type": "boolean"},
        "updated_at": {"type": "string", "format": "date-time"},
    },
}


def _dependency_names(dependant) -> set[str]:
    names = {getattr(dependant.call, "__name__", "")}
    for item in dependant.dependencies:
        names.update(_dependency_names(item))
    return names


def _security(names: set[str]) -> tuple[list[dict], list[str]]:
    bearer = {"BearerAuth": []}
    api_key = {"ApiKeyAuth": []}
    if "require_admin" in names:
        return [bearer], ["ADMIN", "DATA_ADMIN"]
    if "require_tour_guide" in names:
        return [bearer], ["ADMIN", "DATA_ADMIN", "TOUR_GUIDE"]
    if "get_current_user" in names:
        return [bearer], []
    if "require_authenticated_or_b2b" in names:
        return [bearer, api_key], []
    if "resolve_caller_context" in names:
        return [{}, bearer, api_key], []
    if "get_optional_user" in names:
        return [{}, bearer], []
    return [], []


@cache
def _source_calls(fn):
    source = ast.parse(dedent(inspect.getsource(fn)))
    return [node for node in ast.walk(source) if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]


def _domain_errors(fn, seen=None) -> set[int]:
    seen = set() if seen is None else seen
    if fn in seen:
        return set()
    seen.add(fn)
    codes = set()
    for call in _source_calls(fn):
        if call.func.id == "ProblemException":
            value = call.args[0] if call.args else next((kw.value for kw in call.keywords if kw.arg == "status"), None)
            if isinstance(value, ast.Constant) and isinstance(value.value, int):
                codes.add(value.value)
            elif isinstance(value, ast.Attribute) and (match := re.match(r"HTTP_([45]\d\d)_", value.attr)):
                codes.add(int(match[1]))
        elif inspect.isfunction(helper := fn.__globals__.get(call.func.id)) and helper.__module__.startswith("app.modules."):
            codes.update(_domain_errors(helper, seen))
    return codes


def _openapi_30(node):
    if isinstance(node, list):
        return [_openapi_30(item) for item in node]
    if not isinstance(node, dict):
        return node
    result = {key: _openapi_30(value) for key, value in node.items()}
    any_of = result.get("anyOf", [])
    if {"type": "null"} in any_of:
        variants = [variant for variant in result.pop("anyOf") if variant != {"type": "null"}]
        if len(variants) == 1 and "$ref" not in variants[0]:
            result.update(variants[0])
        else:
            result["allOf" if len(variants) == 1 else "anyOf"] = variants
        result["nullable"] = True
    for bound in ("Minimum", "Maximum"):
        if isinstance(result.get(f"exclusive{bound}"), (int, float)) and not isinstance(result[f"exclusive{bound}"], bool):
            result[bound.lower()] = result[f"exclusive{bound}"]
            result[f"exclusive{bound}"] = True
    if "const" in result:
        result["enum"] = [result.pop("const")]
    return result


def build_openapi_contract() -> dict:
    for path in (str(ROOT), str(ROOT / "services/api")):
        if path not in sys.path:
            sys.path.insert(0, path)
    from fastapi.routing import APIRoute
    from app.main import create_app

    app = create_app()
    spec = _openapi_30(app.openapi())
    spec["openapi"] = "3.0.3"
    spec["info"] = {"title": "TripMind Gold Data & Observability API", "version": "1.0.0",
                    "description": "Gold data, trip planning, guide, finance and observability endpoints in the v1 runtime."}
    spec["servers"] = [{"url": "http://localhost:8000", "description": "Local FastAPI development server"}]
    components = spec.setdefault("components", {})
    schemas = components.setdefault("schemas", {})
    schemas.pop("HTTPValidationError", None)
    schemas.pop("ValidationError", None)
    schemas.update({"ProblemDetails": PROBLEM_SCHEMA, "GoldDestination": GOLD_DESTINATION})
    components["securitySchemes"] = {
        "BearerAuth": {"type": "http", "scheme": "bearer", "bearerFormat": "JWT"},
        "ApiKeyAuth": {"type": "apiKey", "in": "header", "name": "X-API-Key"},
    }
    responses = components.setdefault("responses", {})
    for route in app.routes:
        if not isinstance(route, APIRoute) or not route.include_in_schema:
            continue
        security, roles = _security(_dependency_names(route.dependant))
        for method in route.methods:
            operation = spec["paths"][route.path_format][method.lower()]
            operation["security"] = security
            if roles:
                operation["x-allowed-roles"] = roles
            if "parameters" in operation:
                operation["parameters"] = [row for row in operation["parameters"]
                                           if not (row["in"] == "header" and row["name"].lower() in {"authorization", "x-api-key"})]
            error_statuses = _domain_errors(route.endpoint)
            if operation["responses"].pop("422", None):
                error_statuses.add(400)  # The global RequestValidationError handler returns 400.
            if security:
                error_statuses.add(401)
            if roles:
                error_statuses.add(403)
            if route.path.startswith("/api/v1/"):
                error_statuses.update((429, 503))  # Rate limiting and its Redis dependency run before the route.
            for code in sorted(error_statuses):
                ref = f"Problem{code}"
                responses[ref] = {"description": HTTPStatus(code).phrase,
                                  "content": {"application/problem+json": {"schema": {"$ref": "#/components/schemas/ProblemDetails"}}}}
                operation["responses"][str(code)] = {"$ref": f"#/components/responses/{ref}"}
    for path in ("/api/v1/destinations", "/api/v1/destinations/nearby", "/api/v1/destinations/{destinationId}"):
        poi = {"$ref": "#/components/schemas/GoldDestination"}
        schema = poi if path.endswith("}") else {
            "type": "object",
            "properties": {"items": {"type": "array", "items": poi}, "total": {"type": "integer"}},
        }
        spec["paths"][path]["get"]["responses"]["200"]["content"]["application/json"]["schema"] = schema
    return spec


def normalized_operations(spec: dict) -> dict:
    result = {}
    for path, methods in spec["paths"].items():
        params = {name: f"param{i}" for i, name in enumerate(re.findall(r"\{([^}]+)\}", path))}
        normalized = re.sub(r"\{([^}]+)\}", lambda match: "{" + params[match[1]] + "}", path)
        for method, operation in methods.items():
            if method not in METHODS:
                continue
            key = (normalized, method)
            assert key not in result, f"OpenAPI drift: duplicate {method.upper()} {normalized}"
            result[key] = {
                **{key: operation.get(key) for key in ("security", "x-allowed-roles", "requestBody", "responses")},
                "parameters": sorted(
                    ({**row, "name": params.get(row["name"], row["name"]) if row["in"] == "path" else row["name"]}
                     for row in operation.get("parameters", [])),
                    key=lambda row: (row["in"], row["name"]),
                ),
            }
    return result
