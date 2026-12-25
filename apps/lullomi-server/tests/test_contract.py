"""检查每条 HTTP 契约及测试客户端实际收到的 JSON 结构。"""

import re
from datetime import datetime
from functools import cache
from uuid import UUID

from common.web import api


@cache
def spec():
    return api.get_openapi_schema()


def resolve_schema(schema):
    if "$ref" not in schema:
        return schema
    return spec()["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]]


def test_explicit_contracts():
    unresolved = []
    for methods in spec()["paths"].values():
        for operation in methods.values():
            for message in [operation.get("requestBody", {}), *operation["responses"].values()]:
                media = message.get("content", {}).get("application/json")
                if not media or media["schema"].get("format") == "binary":
                    continue
                schema = resolve_schema(media["schema"])
                if "oneOf" in schema or "anyOf" in schema:
                    continue
                fields = schema.get("properties", {})
                if not fields or (
                    "items" in fields
                    and resolve_schema(fields["items"]["items"]) == {"type": "object"}
                ):
                    unresolved.append(operation["operationId"])
    assert not unresolved, (len(unresolved), unresolved)


@cache
def routes():
    return [
        (re.compile(re.sub(r"{[^}]+}", "[^/]+", path)), methods)
        for path, methods in spec()["paths"].items()
    ]


def validate(value, schema, path):
    schema = resolve_schema(schema)
    choices = schema.get("oneOf") or schema.get("anyOf")
    if choices:
        matches = 0
        for option in choices:
            try:
                validate(value, option, path)
            except (AssertionError, ValueError):
                continue
            matches += 1
        assert matches and ("oneOf" not in schema or matches == 1), path
        return
    types = schema.get("type")
    if types:
        kind = {
            dict: "object",
            list: "array",
            int: "integer",
            float: "number",
            str: "string",
            bool: "boolean",
            type(None): "null",
        }[type(value)]
        assert kind in ([types] if isinstance(types, str) else types) or (
            kind == "integer" and types == "number"
        ), (path, kind, types)
    if value is None:
        return
    if schema.get("format") == "uuid":
        UUID(value)
    if schema.get("format") == "date-time":
        assert datetime.fromisoformat(value).tzinfo is not None, path
    if isinstance(value, dict) and "properties" in schema:
        props = schema["properties"]
        assert set(schema.get("required", ())) <= value.keys(), (
            path,
            set(schema["required"]) - value.keys(),
        )
        assert value.keys() <= props.keys(), (path, value.keys() - props.keys())
        for key, item in value.items():
            validate(item, props[key], path + "." + key)
    elif isinstance(value, list) and "items" in schema:
        for item in value:
            validate(item, schema["items"], path + "[]")


def check_response(method, uri, status, data):
    path = uri.split("?", 1)[0]
    operation = next(
        methods[method.lower()]
        for pattern, methods in routes()
        if pattern.fullmatch(path) and method.lower() in methods
    )
    response = operation["responses"][status if status < 400 else "default"]
    media = response["content"].get("application/json")
    if media:
        validate(data, media["schema"], operation["operationId"])


def test_transport_contracts():
    streams = []
    uploads = []
    for path, methods in spec()["paths"].items():
        for method, operation in methods.items():
            headers = {
                param["name"] for param in operation["parameters"] if param["in"] == "header"
            }
            assert ("X-CSRFToken" in headers) == (method not in ("get", "head"))
            if "Last-Event-ID" in headers:
                streams.append(operation["operationId"])
                assert "text/event-stream" in operation["responses"][200]["content"]
            if path.endswith("/files/{file_id}"):
                response = operation["responses"][200]
                assert "Content-Disposition" in response["headers"]
                assert set(response["content"]) == {
                    "text/plain",
                    "text/markdown",
                    "image/jpeg",
                    "application/octet-stream",
                    "application/json",
                }
            media = operation.get("requestBody", {}).get("content", {}).get("multipart/form-data")
            if media:
                uploads.append(path)
                assert media["schema"]["required"] == ["file"]
                assert media["schema"]["properties"]["file"]["format"] == "binary"
    assert sorted(streams) == [
        "domains_discussions_events",
        "domains_studies_events",
        "domains_tasks_events",
    ]
    assert len(uploads) == 7
    assert "/api/v1/skills/preview" in uploads


def test_schema_references():
    def visit(obj):
        if isinstance(obj, dict):
            if "$ref" in obj:
                assert obj["$ref"].startswith("#/components/schemas/")
                assert resolve_schema(obj)
            for value in obj.values():
                visit(value)
        elif isinstance(obj, list):
            for item in obj:
                visit(item)

    visit(spec())


def test_export_inputs_are_distinct():
    def inputs(path):
        operation = spec()["paths"]["/api/v1" + path]["post"]
        schema = operation["requestBody"]["content"]["application/json"]["schema"]
        return resolve_schema(schema)["properties"]

    assert set(inputs("/projects/{project_id}/exports")) == {"format"}
    assert "include_books" in inputs("/me/exports")


def test_batch_decisions_requires_key():
    op = next(
        methods["post"]
        for path, methods in spec()["paths"].items()
        if path.endswith("/facts/batch-decisions")
    )
    headers = {p["name"]: p["required"] for p in op["parameters"] if p["in"] == "header"}
    assert headers["X-CSRFToken"] and headers.get("Idempotency-Key") is True


def test_edit_profile_headers_are_scoped_to_model_route():
    def required(path):
        params = spec()["paths"]["/api/v1" + path]["patch"]["parameters"]
        return {p["name"] for p in params if p["in"] == "header" and p["required"]}

    assert required("/me") == {"X-CSRFToken"}
    assert required("/connections/{connection_id}/profiles/{profile_id}") == {
        "X-CSRFToken",
        "Idempotency-Key",
    }


def test_conversation_budget_is_not_a_public_input():
    fields = spec()["components"]["schemas"]["ConversationInput"]["properties"]
    assert {"context_chars", "legacy_budget"}.isdisjoint(fields)
