import json
from uuid import uuid4

from domains import models as m
from tests.conftest import Author
from tests.test_acceptance import finalize, save
from worker.engine import tick


def test_search_sections_limits_scope_and_tracks_final(author):
    a = author
    url = a.b + "/search/results"
    save(a, a.c, "旧版Key")
    save(a, a.c, "第一段\n🌊Key到港。Key。\n" + "沙" * 150 + "key" + "岸" * 200)
    final = finalize(a, a.c)
    data = {"q": "key", "limit": 1}
    result = a.call("POST", url, data)
    assert result["counts"] == {"text": 2, "entity": 0, "world": 0, "asset": 0}
    (row,) = result["items"]
    assert row["id"] == a.ch and row["paragraph"] == 2 and row["match"] == "Key"
    assert row["start"] == 1 and row["end"] == 4 and row["is_final"] and row["is_draft"]
    assert row["revision_id"] == final and "plain_text" not in row and result["next_cursor"] == 1
    second = a.call("POST", url, data | {"cursor": 1})
    assert len(second["items"][0]["before"]) <= 60 and second["next_cursor"] is None
    assert a.call("POST", url, data | {"exact": True})["counts"]["text"] == 1
    save(a, a.c, "key草稿")
    assert a.call("POST", url, data)["counts"]["text"] == 3
    final_only = a.call("POST", url, data | {"include_drafts": False})
    assert final_only["counts"]["text"] == 2 and not final_only["items"][0]["is_draft"]
    vol = a.call("POST", a.b + "/volumes", {"title": "卷一"}, 201)["id"]
    ch = a.call(
        "POST", a.b + "/chapters", {"title": "尾声", "volume_id": vol, "initial_text": "Key?"}, 201
    )["id"]
    assert a.call("POST", url, data | {"volume_id": vol})["counts"]["text"] == 1
    assert a.call("POST", url, data | {"chapter_id": ch})["items"][0]["id"] == ch
    a.call("POST", url, data | {"chapter_id": a.ch, "volume_id": vol}, 404)
    for bad in [{"q": "  "}, {"q": "x" * 201}, {"q": "\x00"}, {"limit": 0}, {"category": "all"}]:
        a.call("POST", url, data | bad, 422)
    Author("other").call("POST", url, data, 404)
    version = a.call("GET", a.b + "/chapters")["order_version"]
    a.call("DELETE", a.c, etag=f'"{version}"')
    assert a.call("POST", url, data)["counts"]["text"] == 1
    a.call("POST", url, data | {"chapter_id": a.ch}, 404)


def test_search_alias_world_and_revocation(author):
    a = author
    url = a.b + "/search/results"
    w = a.call(
        "POST",
        a.b + "/worlds",
        {"name": "东岸", "rules": {"潮汐": {"default": "涨潮", "exceptions": {"雾天": "听钟"}}}},
    )["id"]
    ty = a.call("POST", a.b + "/entity-types", {"name": "人物", "world_id": w})["id"]
    person = a.call(
        "POST",
        a.b + "/entities",
        {"name": "罗南", "type_id": ty, "world_id": w, "attributes": {"身份": "守灯人"}},
    )["id"]
    a.call("POST", a.b + "/entities/" + person + "/aliases", {"alias": "雾天"})
    info = a.call("POST", "/resources", {"title": "潮表", "body": "涌浪\f旧港\n雾天（旧）"})
    grant = "/resources/" + info["id"] + "/grants"
    data = {"q": "雾天", "category": "asset"}
    assert a.call("POST", url, data)["counts"] == {"text": 0, "asset": 0, "entity": 1, "world": 1}
    a.call("PUT", grant, {"project_id": a.p.split("/")[-1]})
    (item,) = a.call("POST", url, data)["items"]
    assert item["id"] == info["id"] and item["page"] == 2 and item["paragraph"] == 2
    assert a.call("POST", url, data | {"category": "world"})["items"][0]["id"] == w
    assert a.call("POST", url, data | {"category": "entity"})["items"][0]["title"] == "罗南"
    assert a.call("POST", url, {"q": "守灯人", "category": "entity"})["items"][0]["id"] == person
    a.call("DELETE", grant + a.p.removeprefix("/projects"))
    assert not a.call("POST", url, data)["items"]
    a.book()
    assert not any(a.call("POST", a.b + "/search/results", data)["counts"].values())


def test_pinned_passage_only_uses_the_chosen_final_and_rechecks_before_send(model):
    a = model
    save(a, a.c, "第一段不应外发。\n灯亮了。")
    rid = finalize(a, a.c)
    hit = a.call("POST", a.b + "/search/results", {"q": "灯亮"})["items"][0]
    source = {"chapter_id": a.ch, "revision_id": rid, "paragraph_id": hit["paragraph_id"]}
    next_chapter = a.call("POST", a.b + "/chapters", {"title": "后续"}, 201)["id"]
    c = a.b + "/chapters/" + next_chapter
    data = a.payload | {
        "chapter_id": next_chapter,
        "base_revision_id": a.call("GET", c + "/draft")["revision_id"],
        "reference_passage": source,
    }
    preview = a.b + "/context/preview"
    info = a.call("POST", preview, data)
    assert info["context"]["references"] == [source | {"text": "灯亮了。", "start": 0}]
    for denied in [
        {"excluded_ids": [source["paragraph_id"]]},
        {"reference_passage": source | {"revision_id": str(uuid4())}},
        {"reference_passage": source | {"paragraph_id": str(uuid4())}},
    ]:
        a.call("POST", preview, data | denied, 409)
    a.call("POST", preview, data | {"reference_chapter_ids": [a.ch]}, 422)
    a.call("POST", preview, data | {"chapter_id": a.ch, "base_revision_id": rid}, 422)
    a.call("POST", a.b + "/tasks", data | {"context_hash": info["context_hash"]}, 202)
    tick()
    assert len(a.calls) == 1 and json.loads(a.calls[0])["context"] == info["context"]
    a.call("POST", a.b + "/tasks", data, 202)
    save(a, a.c, "灯灭了。")
    finalize(a, a.c)
    a.call("POST", preview, data, 409)
    tick()
    assert len(a.calls) == 1 and m.Task.objects.filter(status="stale").exists()


def test_pinned_passage_respects_viewpoint_capacity_and_order(model):
    a = model
    save(a, a.c, "只能在作者视角阅读。" * 140)
    source = {
        "chapter_id": a.ch,
        "revision_id": finalize(a, a.c),
        "paragraph_id": a.call("GET", a.c + "/draft")["content_json"][0]["id"],
    }
    second = a.call("POST", a.b + "/chapters", {"title": "下篇"}, 201)["id"]
    path = a.b + "/chapters/" + second
    data = a.payload | {
        "chapter_id": second,
        "base_revision_id": a.call("GET", path + "/draft")["revision_id"],
        "reference_passage": source,
    }
    w = a.call("POST", a.b + "/worlds", {"name": "北岸"})["id"]
    ty = a.call("POST", a.b + "/entity-types", {"name": "人物", "world_id": w})["id"]
    person = a.call("POST", a.b + "/entities", {"name": "望潮", "type_id": ty, "world_id": w})["id"]
    url = a.b + "/context/preview"
    a.call("POST", url, data | {"viewpoint_id": person}, 409)
    assert (
        a.call("POST", url, data | {"context_chars": 1024}, 422)["code"]
        == "required_context_too_long"
    )
    a.call("POST", a.b + "/tasks", data, 202)
    version = a.call("GET", a.b + "/chapters")["order_version"]
    a.call("PATCH", a.c, {"sort_key": 99}, etag=f'"{version}"')
    a.call("POST", url, data, 422)
    tick()
    assert not a.calls
