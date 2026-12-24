import pytest
from django.db import IntegrityError, connection, transaction

from common.db import SYSTEM, actor
from domains.models import Account

pytestmark = pytest.mark.django_db


def test_stamp():
    with pytest.raises(IntegrityError), transaction.atomic():
        Account.objects.create(username="no_actor", display_name="X")
    with actor(SYSTEM):
        a = Account.objects.create(username="A", display_name="A")
        a.refresh_from_db()
        assert a.created_by == SYSTEM and a.lock_version == 1
    with actor(a.id):
        Account.objects.filter(pk=a.pk).update(is_deleted=True)
        a.refresh_from_db()
        assert a.deleted_by == a.id and not a.is_enabled and a.lock_version == 2
        Account.objects.filter(pk=a.pk).update(is_deleted=False)
        a.refresh_from_db()
        assert a.deleted_at is None and not a.is_enabled
    with connection.cursor() as c:
        c.execute("SELECT nullif(current_setting('lullomi.actor_id',true),'')")
        assert c.fetchone()[0] is None


def test_health(client):
    for path in ("live", "ready"):
        assert client.get("/api/v1/health/" + path).status_code == 200


def test_routes(client):
    import re
    from uuid import uuid4

    from django.urls import resolve

    from common.web import api

    spec = api.get_openapi_schema()
    names = []
    for path, methods in spec["paths"].items():
        ids = set(re.findall(r"\{([^}]+)\}", path))
        uri = path.format(**{name: str(uuid4()) for name in ids})
        match = resolve(uri)
        assert set(match.kwargs) == ids, (uri, ids, match.kwargs)
        for operation in methods.values():
            names.append(operation["operationId"])
            assert all(
                x["name"] in ids for x in operation.get("parameters", []) if x["in"] == "path"
            )
    assert len(set(names)) == len(names)
    assert client.get("/api/v1/openapi.json").status_code == 200


def test_ten_columns():
    with connection.cursor() as c:
        c.execute(
            "select table_name,array_agg(column_name::text) from information_schema.columns where table_schema='lullomi' group by table_name"
        )
        rows = c.fetchall()
    required = {
        "id",
        "created_at",
        "updated_at",
        "created_by",
        "updated_by",
        "is_enabled",
        "is_deleted",
        "deleted_at",
        "deleted_by",
        "lock_version",
    }
    from django.apps import apps

    tables = {model._meta.db_table for model in apps.get_app_config("domains").get_models()}
    assert len(rows) == 101 and {name for name, _ in rows} == tables
    assert all(required <= set(cols) for _, cols in rows)


def test_core_contract(model):
    from common.web import api
    from worker.engine import tick

    a = model
    document = api.get_openapi_schema()
    schemas = document["components"]["schemas"]
    operations = {
        item["operationId"]: item for route in document["paths"].values() for item in route.values()
    }

    def check(name, body):
        responses = operations["domains_" + name]["responses"]
        definition = next(iter(responses.values()))["content"]["application/json"]["schema"]
        schema = schemas[definition["$ref"].split("/")[-1]]
        assert schema["required"] and set(schema["required"]) <= set(body) <= set(
            schema["properties"]
        ), name

    check("accounts_csrf", a.call("GET", "/auth/csrf"))
    check("api_project", a.call("GET", a.p))
    check("api_chapters", a.call("GET", a.b + "/chapters"))
    d = a.call("GET", a.c + "/draft")
    check("api_read_draft", d)
    check("tasks_context_preview", a.call("POST", a.b + "/context/preview", a.payload))
    response = a.call("POST", a.b + "/tasks", a.payload, 202)
    check("tasks_create_task", response)
    tick()
    task = a.call("GET", a.b + "/tasks/" + response["task_id"])
    check("tasks_task_detail", task)
    result = a.call(
        "POST", a.b + "/suggestions/" + task["candidates"][0]["id"] + "/apply", {}, etag=d["etag"]
    )
    check("tasks_apply_suggestion", result)
    check(
        "api_finalize",
        a.call(
            "POST",
            a.c + "/finalizations",
            {"revision_id": result["revision_id"]},
            etag=result["etag"],
        ),
    )
    check("files_export", a.call("POST", a.p + "/exports", {"format": "txt"}))
    for operation in (
        "planning_rolling",
        "planning_restore_outline",
        "memory_upgrade_fields",
        "memory_type_revision",
    ):
        assert any(
            h["name"] == "Idempotency-Key" for h in operations["domains_" + operation]["parameters"]
        )
