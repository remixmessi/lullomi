"""按集成客户端的真实用法核验低频 API。"""

import json

import pytest
from asgiref.sync import async_to_sync
from django.core.files.uploadedfile import SimpleUploadedFile

from common.db import actor, change, digest, encode, one
from domains import models as m
from tests.conftest import Author


def test_admin_and_session_contracts(author, settings, tmp_path):
    a = author
    settings.BACKUPS = tmp_path
    assert a.call("GET", "/auth/options")["registration_mode"] == "open"
    assert a.call("GET", "/me")["id"] == a.id
    a.call("GET", "/admin/policy", status=403)
    with actor(a.id):
        change(one(m.Account, id=a.id), is_staff=True)
    a.call("GET", "/admin/policy")
    invite = a.call("POST", "/admin/invites", {})
    a.call("POST", "/admin/invites/" + invite["id"] + "/revoke", {})
    assert len(a.call("GET", "/admin/authors")["items"]) == 1
    for endpoint in ("jobs", "submissions"):
        a.call("GET", "/admin/" + endpoint)
    backup = a.call("POST", "/admin/backups", {})
    assert a.call("GET", "/admin/backups")["items"][0]["id"] == backup["id"]
    a.call("POST", "/auth/logout", {})
    a.call("GET", "/me", status=401)
    a.call("POST", "/auth/recovery", {"email": "synth@example.invalid"})


def test_directory_contracts(author):
    a = author
    assert a.call("GET", "/projects")["items"][0]["id"] == a.p.split("/")[-1]
    assert len(a.call("GET", a.p + "/branches")["items"]) == 1
    vol = a.call("POST", a.b + "/volumes", {"title": "上卷"}, 201)
    assert vol in a.call("GET", a.b + "/volumes")["items"]
    url = a.b + "/volumes/" + vol["id"]
    for method, path in [
        ("PATCH", url),
        ("DELETE", url),
        ("POST", url + "/restore"),
        ("POST", url + "/enable"),
        ("PATCH", a.c),
    ]:
        version = a.call("GET", a.b + "/chapters")["order_version"]
        updated = a.call(
            method, path, {"title": "更名"} if method == "PATCH" else {}, etag=f'"{version}"'
        )
        assert updated["order_version"] == version + 1
    queue = a.b + "/release-queue"
    etag = a.call("GET", queue)["etag"]
    assert (
        a.call("PUT", queue, {"chapter_ids": [None, a.ch]}, etag=etag)["blocked_reason"]
        == "missing_chapter"
    )
    a.call("DELETE", a.p)
    assert not a.call("POST", a.p + "/restore", {})["is_enabled"]
    a.call("GET", a.c + "/draft", status=404)
    assert a.call("POST", a.p + "/enable", {})["is_enabled"]
    a.call("GET", a.c + "/draft")


def test_editor_contracts(author):
    a = author
    draft = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "旧港"}, etag=draft["etag"])
    rid = d["revision_id"]
    payload = {
        "revision_id": rid,
        "paragraph_id": d["content_json"][0]["id"],
        "range_start": 0,
        "range_end": 1,
    }
    ann = a.call("POST", a.c + "/annotations", payload)
    a.call("DELETE", a.c + "/annotations/" + ann["id"])
    f = a.call("POST", a.c + "/finalizations", {"revision_id": rid}, etag=d["etag"])
    a.call("POST", a.c + "/finalizations/" + f["finalization_id"] + "/revoke", {}, etag=f["etag"])
    a.call("POST", a.b + "/snapshots", {})
    assert a.call("GET", a.b + "/snapshots")["items"]
    root = a.b + "/replacements"
    preview = a.call(
        "POST",
        root + "/preview",
        {"kind": "replace", "chapter_ids": [a.ch], "find": "旧", "replacement": "新"},
    )
    result = a.call("POST", root + "/" + preview["id"] + "/commit", {"preview": preview["preview"]})
    assert a.call(
        "POST", a.b + "/chapter-operations/" + result["operation_id"] + "/undo-preview", {}
    )["can_undo"]
    assert len(a.call("GET", a.c + "/revisions")["items"]) == 3
    d = a.call("GET", a.c + "/draft")
    restored = a.call("POST", a.c + "/revisions/" + rid + "/restore", {}, etag=d["etag"])
    assert restored["plain_text"] == "旧港" and restored["revision_id"] != rid


def test_story_contracts(model):
    a = model
    world = a.call("POST", a.b + "/worlds", {"name": "海上"})["id"]
    kind = a.call("POST", a.b + "/entity-types", {"world_id": world, "name": "人"})["id"]
    assert a.call("GET", a.b + "/entity-types")["items"][0]["id"] == kind
    entity = a.call("POST", a.b + "/entities", {"world_id": world, "type_id": kind, "name": "舟"})[
        "id"
    ]
    path = a.b + "/entities/" + entity
    a.call("PATCH", path, {"name": "小舟"})
    a.call("POST", path + "/aliases", {"alias": "sailor"})
    assert a.call("GET", a.b + "/knowledge-search?q=sailor")["entities"]["items"][0]["id"] == entity
    for name in ("plotlines", "foreshadows"):
        path = a.b + "/" + name
        item = a.call("POST", path, {"title": "渡口"})
        a.call("PATCH", path + "/" + item["id"], {"title": "旧渡口"})
        assert a.call("GET", path)["items"][0]["title"] == "旧渡口"
    a.call("GET", a.p + "/memory-policy")
    a.call(
        "POST", a.b + "/questions/preview", {"through_chapter_id": a.ch, "question": "船在哪里？"}
    )
    task = a.call("POST", a.b + "/analysis", {"scope": "all", "model_profile_id": a.profile}, 202)
    assert a.call("GET", a.b + "/tasks/" + task["task_id"] + "/items")["items"]
    a.call("GET", "/me/notifications")
    assert len(a.call("GET", "/review-checks")["items"]) == 12


def test_assets_and_versions(model):
    a = model
    skill = {"title": "检查", "definition": {"text": "标记重复句"}}
    v = a.call("POST", "/skills", skill)
    base = "/skills/" + v["id"]
    assert a.call("GET", base) == v
    assert a.call("POST", base + "/versions", skill)["version"] == 2
    assert len(a.call("GET", "/skills")["items"]) == 2
    package = a.call("POST", base + "/export", {})
    assert a.call("POST", "/skills/import", package)["definition_id"] != v["definition_id"]
    flow = {"definition": {"nodes": [{"id": "draft", "type": "write_candidate"}]}}
    groups = a.call("POST", "/workflows/validate", flow)
    url = "/workflows/" + a.call("POST", "/workflows", flow | {"title": "写作"})["id"]
    assert a.call("POST", url + "/validate", {}) == groups
    assert a.call("GET", url + "/debug?node_id=draft")["mode"] == "dry_run"
    asset = a.call("POST", "/resources", {"title": "记录", "body": "笔记"})
    a.call("DELETE", "/resources/" + asset["id"])
    path = a.p + "/style-profiles"
    style = a.call("POST", path, {"method_text": "多用短句"})
    a.call("POST", path + "/" + style["id"] + "/approve", {"decision": "approve"})
    cid = a.call("GET", "/connections")["items"][0]["id"]
    a.call("DELETE", "/connections/" + cid)
    assert not a.calls


def check_stream(a, path, terminal):
    async def collect(response):
        return [chunk.decode() async for chunk in response.streaming_content]

    def read(offset):
        res = a.client.get("/api/v1" + path + "/events", HTTP_LAST_EVENT_ID=str(offset))
        assert res.status_code == 200 and res["Content-Type"] == "text/event-stream"
        assert res["X-Accel-Buffering"] == "no"
        chunks = async_to_sync(collect)(res)
        for index, frame in enumerate(chunks, offset + 1):
            seq, event, payload = frame.strip().splitlines()
            assert seq == f"id: {index}" and event.startswith("event: ")
            assert json.loads(payload.removeprefix("data: "))["seq"] == index
        return chunks

    chunks = read(0)
    assert len(chunks) >= 2 and f"event: {terminal}\n" in chunks[-1]
    assert read(1) == chunks[1:] and not read(len(chunks))
    assert a.client.get("/api/v1" + path + "/events", HTTP_LAST_EVENT_ID="-1").status_code == 422
    assert Author("other_reader").client.get("/api/v1" + path + "/events").status_code == 404


@pytest.mark.django_db(transaction=True)
def test_write_stream(model):
    from worker.engine import tick

    a = model
    run = a.call("POST", a.b + "/tasks", a.payload, 202)
    assert tick()
    check_stream(a, a.b + "/tasks/" + run["id"], "completed")
    assert len(a.calls) == 1


@pytest.mark.django_db(transaction=True)
def test_study_controls(model):
    a = model
    source = a.call(
        "POST",
        "/studies",
        {"file": SimpleUploadedFile("虚构.txt", "第一章 雪\n雪落。".encode())},
        upload=True,
    )
    path = "/studies/" + source["study_id"]
    assert a.call("GET", "/studies")["items"][0]["id"] == source["study_id"]
    body = {"chapters": source["manifest"]}
    etag = '"' + source["version_id"] + '"'
    a.call("PUT", path + "/manifest", body, etag=etag)
    a.call("PUT", path + "/manifest", body, 412, etag=etag)
    dim = a.call("POST", "/study-dimensions", {"name": "刀法", "question": "刀从何处来？"})
    a.call("POST", "/study-templates", {"title": "武侠", "dimension_ids": [dim["id"]]})
    for root in ("/study-dimensions", "/study-templates"):
        assert a.call("GET", root)["items"]
    preview = a.call("POST", path + "/preview", {"model_profile_id": a.profile})
    run = a.call("POST", path + "/runs", {"preview_id": preview["preview_id"]}, 202)
    url = path + "/runs/" + run["run_id"]
    for verb in ("pause", "resume", "pause", "actions", "cancel"):
        body = {"expected_generation": run["generation"]}
        if verb == "actions":
            body["action"] = "resume"
        run = a.call("POST", url + "/" + verb, body)
    assert run["status"] == "cancelled" and not a.calls
    check_stream(a, url, "cancelled")
    assert not a.calls


def test_v2_to_v3_contract(author):
    from domains.archive import V2_BOOK

    a = author
    d = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "旧版章节"}, etag=d["etag"])
    a.call("POST", a.c + "/finalizations", {"revision_id": d["revision_id"]}, etag=d["etag"])
    package = a.call("POST", "/me/exports", {})
    assert a.call("GET", "/me/exports/" + package["export_id"])["status"] == "completed"
    raw = a.client.get("/api/v1/files/" + package["file_id"]).content
    v2 = json.loads(raw)
    for key in ("checksum", "libraries", "pending_styles"):
        v2.pop(key)
    v2["version"] = 2
    book = v2["books"][0]
    book.pop("source_id")
    book["records"] = {
        model._meta.db_table: book["records"][model._meta.db_table] for model in V2_BOOK
    }
    other = Author("historical")

    def preview(payload, status=200):
        data = encode(payload | {"checksum": digest(payload)}).encode()
        return other.call(
            "POST",
            "/me/restores/preview",
            {"file": SimpleUploadedFile("old.json", data)},
            status,
            upload=True,
        )

    preview(v2 | {"version": 4}, 422)
    preview(v2 | {"pending_styles": ["意外字段"]}, 422)
    path = "/me/restores/" + preview(v2)["restore_id"]
    assert other.call("GET", path)["status"] == "preview"
    result = other.call("POST", path + "/commit", {})
    assert other.call("GET", path)["restore_mapping"] == result
    assert m.Revision.objects.filter(owner_id=other.id, plain_text="旧版章节").exists()
    fresh = other.call("POST", "/me/exports", {})
    assert json.loads(other.client.get("/api/v1/files/" + fresh["file_id"]).content)["version"] == 3
