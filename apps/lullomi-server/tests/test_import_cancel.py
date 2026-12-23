"""取消导入和作者在另一窗口保存作品资料间的互斥。"""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from django.db import connection, connections
from django.test import Client

from domains import models as m
from tests.test_files import import_preview


def empty_preview(a, **extra):
    project = a.call("POST", "/projects", {"title": "新书", **extra}, 201)
    a.p = "/projects/" + project["id"]
    a.b = a.p + "/branches/" + project["main_branch_id"]
    job = import_preview(a)
    return (
        project,
        a.p + "/imports/" + job["id"] + "?discard_empty=true",
        '"' + str(project["lock_version"]) + '"',
    )


def test_discard_after_reselecting_file(author):
    p, url, etag = empty_preview(author)
    author.call("DELETE", url.split("?")[0])
    job = import_preview(author)
    author.call("DELETE", author.p + "/imports/" + job["id"] + "?discard_empty=true", etag=etag)
    assert m.Project.objects.get(pk=p["id"]).is_deleted


@pytest.mark.parametrize(
    "kind",
    [
        "plotlines",
        "foreshadows",
        "style",
        "goals",
        "memory",
        "grant",
        "skills",
        "language",
        "workspace",
        "synopsis",
    ],
)
def test_discard_protects_author_work(author, kind):
    a = author
    initial = {"language": {"language": "en"}, "synopsis": {"synopsis": "新书梗概"}}.get(kind, {})
    p, url, etag = empty_preview(a, **initial)
    if kind in ("plotlines", "foreshadows"):
        a.call("POST", a.b + "/" + kind, {"title": "归途"})
    elif kind == "style":
        path = a.p + "/style-profiles"
        style = a.call("POST", path, {"method_text": "短句"})
        a.call("POST", path + "/" + style["id"] + "/approve", {"decision": "approve"})
    elif kind == "goals":
        a.call("PUT", a.p + "/goals", {"period": "daily", "metric": "chapters", "target": 2})
    elif kind == "memory":
        a.call("PUT", a.p + "/memory-policy", {"mode": "strict"})
    elif kind == "grant":
        note = a.call("POST", "/resources", {"title": "港口", "body": "笔记"})
        a.call("PUT", "/resources/" + note["id"] + "/grants", {"project_id": p["id"]})
    elif kind == "skills":
        a.call(
            "POST",
            "/skills",
            {"title": "海风", "definition": {"text": "海风"}, "project_id": p["id"]},
        )
    elif kind == "workspace":
        a.call("PUT", a.b + "/workspace", {"layout_key": "manual", "state_json": {}})
    result = a.call("DELETE", url, status=409, etag=etag)
    assert result["code"] == "project_changed"
    a.call("GET", a.p)
    assert m.ImportJob.objects.get(project_id=p["id"]).status == "preview"
    a.call("DELETE", url.split("?")[0])
    a.call("GET", a.p)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("kind", ["outlines", "worlds", "goals", "style-profiles"])
def test_discard_racing_creation(author, monkeypatch, kind):
    from domains import trash

    a = author
    p, url, etag = empty_preview(a)
    path, body = {
        "outlines": (a.b, {"title": "归途"}),
        "worlds": (a.b, {"name": "新世界"}),
        "goals": (a.p, {"period": "daily", "metric": "chapters", "target": 2}),
        "style-profiles": (a.p, {"method_text": "短句"}),
    }[kind]
    started, observed = Event(), Event()
    original = trash.transition

    def before_recycle(*args, **kwargs):
        started.set()
        assert observed.wait(5)
        return original(*args, **kwargs)

    monkeypatch.setattr(trash, "transition", before_recycle)

    def create():
        try:
            other = Client()
            other.cookies.update(a.client.cookies)
            assert started.wait(5)

            def observe(execute, sql, params, many, context):
                if "FOR UPDATE" in sql or "INSERT INTO" in sql:
                    observed.set()
                return execute(sql, params, many, context)

            with connection.execute_wrapper(observe):
                method = other.put if kind == "goals" else other.post
                return method(
                    "/api/v1" + path + "/" + kind, body, content_type="application/json"
                ).status_code
        finally:
            observed.set()
            connections.close_all()

    with ThreadPoolExecutor(1) as pool:
        created = pool.submit(create)
        a.call("DELETE", url, etag=etag)
        assert created.result(timeout=5) in (404, 409)
    assert m.Project.objects.get(pk=p["id"]).is_deleted
