import json

from adapters import provider
from domains import models as m
from tests.conftest import Author
from worker.engine import tick


def test_trash_project_visibility_and_continuation(author):
    a, other = author, Author("other")
    a.call("PATCH", a.p, {"external_allowed": True, "synopsis": "不应返回简介"})
    a.call("DELETE", a.p)
    url = "/me/trash?kind=project"
    (row,) = a.call("GET", url)["items"]
    assert row["deleted_at"] and row["is_deleted"] and row["chapter_count"] == 1
    assert "synopsis" not in row and row["title"] == "灯下"
    assert not other.call("GET", url)["items"]
    other.call("POST", a.p + "/restore", status=404)
    a.call("POST", a.p + "/restore", status=412, etag='"0"')
    restored = a.call("POST", a.p + "/restore", etag=f'"{row["lock_version"]}"')
    assert not restored["is_enabled"] and not a.call("GET", "/projects")["items"]
    a.call("POST", a.p + "/restore", status=404)
    (pending,) = a.call("GET", url)["items"]
    assert (
        pending["id"] == row["id"] and not pending["is_deleted"] and pending["deleted_at"] is None
    )
    assert not a.call("GET", "/projects?trash=true")["items"]
    other.call("POST", a.p + "/enable", status=404)
    a.call("POST", a.p + "/enable")
    assert not a.call("GET", a.p)["external_allowed"] and not a.call("GET", url)["items"]
    a.call("GET", a.c + "/draft")


def test_trash_chapter_requires_current_directory_and_preserves_history(model, monkeypatch):
    a = model
    old = a.call("GET", a.c + "/draft")
    draft = a.call("PUT", a.c + "/draft", {"plain_text": "风停了。"}, etag=old["etag"])
    a.call(
        "POST", a.c + "/finalizations", {"revision_id": draft["revision_id"]}, etag=draft["etag"]
    )
    monkeypatch.setattr(
        provider,
        "complete",
        lambda *args: (json.dumps([{"body": "风停了", "quote": "风停了"}]), {}),
    )
    a.call("POST", a.b + "/analysis", {"scope": "all", "model_profile_id": a.profile}, 202)
    tick()
    source = m.FactSource.objects.get()
    a.call("POST", a.b + "/facts/decisions", {"fact_id": str(source.fact_id), "status": "accepted"})
    url = "/me/trash?kind=chapter"
    version = a.call("GET", a.b + "/chapters")["order_version"]
    removed = a.call("DELETE", a.c, etag=f'"{version}"')
    (row,) = a.call("GET", url)["items"]
    assert row["order_version"] == removed["order_version"] and row["project_title"] == "灯下"
    assert row["id"] == a.ch and row["can_restore"] and "plain_text" not in row
    assert not Author("visitor").call("GET", url)["items"]
    assert not a.call("GET", a.b + "/search?q=风")["items"]
    a.call("DELETE", a.p)
    assert not a.call("GET", url)["items"]
    a.call("POST", a.p + "/restore")
    assert not a.call("GET", url)["items"]
    a.call("POST", a.p + "/enable")
    a.call("POST", a.b + "/chapters", {"title": "归航"}, 201)
    a.call("POST", a.c + "/restore", status=412, etag=f'"{row["order_version"]}"')
    (row,) = a.call("GET", url)["items"]
    result = a.call("POST", a.c + "/restore", etag=f'"{row["order_version"]}"')
    assert not result["is_enabled"] and not a.call("GET", url)["items"][0]["is_deleted"]
    a.call("POST", a.c + "/enable", status=412, etag=f'"{row["order_version"]}"')
    a.call("POST", a.c + "/enable", etag=f'"{result["order_version"]}"')
    assert a.call("GET", a.c + "/draft")["revision_id"] == draft["revision_id"]
    assert (
        not a.call("GET", url)["items"] and m.Fact.objects.get(pk=source.fact_id).status == "stale"
    )


def test_trash_chapter_when_volume_was_deleted(author):
    a = author
    v = a.call("POST", a.b + "/volumes", {"title": "第一卷"}, 201)["id"]
    chapter = a.call("POST", a.b + "/chapters", {"title": "靠岸", "volume_id": v}, 201)
    entry = a.b + "/chapters/" + chapter["id"]

    def mutate(path, method="DELETE"):
        version = a.call("GET", a.b + "/chapters")["order_version"]
        return a.call(method, path, etag=f'"{version}"')

    mutate(entry)
    vol = a.b + "/volumes/" + v
    mutate(vol)
    url = "/me/trash?kind=chapter"
    (row,) = a.call("GET", url)["items"]
    assert not row["can_restore"]
    a.call("POST", entry + "/restore", status=404, etag=f'"{row["order_version"]}"')
    mutate(vol + "/restore", "POST")
    mutate(vol + "/enable", "POST")
    assert a.call("GET", url)["items"][0]["can_restore"]


def test_trash_assets_are_private_paginated_and_grants_stay_revoked(author):
    a, other = author, Author("reader")
    pid = a.p.split("/")[-1]
    url = "/me/trash?kind=asset"
    for title in ("风声", "潮声", "潮汐"):
        data = a.call("POST", "/resources", {"title": title, "body": "仅授权可见"})
        path = "/resources/" + data["id"]
        a.call("PUT", path + "/grants", {"project_id": pid})
        a.call("DELETE", path)
    assert not other.call("GET", url)["items"]
    assert not a.call("GET", url + "&q=授权")["items"]
    first = a.call("GET", url + "&limit=1&q=潮")
    assert first["next_cursor"] == 1 and first["items"][0]["title"] == "潮汐"
    assert a.call("GET", url + "&limit=1&q=潮&cursor=1")["items"][0]["title"] == "潮声"
    a.call("GET", url + "&limit=0", status=422)
    a.call("GET", "/me/trash?kind=chapter&cursor=-1", status=422)
    a.call("GET", "/me/trash?kind=raw", status=422)
    other.call("POST", path + "/restore", status=404)
    a.call("POST", path + "/enable", status=404)
    a.call("POST", path + "/restore", status=412, etag=f'"{data["lock_version"]}"')
    restored = a.call("POST", path + "/restore")
    assert not restored["is_enabled"] and "body" not in restored and "body" not in first["items"][0]
    a.call("POST", path + "/restore", status=404)
    a.call("PUT", path + "/grants", {"project_id": pid}, 404)
    other.call("POST", path + "/enable", status=404)
    a.call("POST", path + "/enable", status=412, etag='"0"')
    assert a.call("POST", path + "/enable", etag=f'"{restored["lock_version"]}"')["is_enabled"]
    a.call("POST", path + "/enable", status=404)
    assert a.call("GET", "/resources")["items"][0]["body"] == "仅授权可见"
    granted = "/resources?project_id=" + pid
    assert not a.call("GET", granted)["items"]
    a.call("PUT", path + "/grants", {"project_id": pid})
    assert a.call("GET", granted)["items"][0]["id"] == data["id"]
