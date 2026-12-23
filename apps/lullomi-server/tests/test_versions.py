import json

from adapters import provider
from domains import models as m
from tests.test_story import setup_story
from worker.engine import tick


def test_rolling_outlines(model, monkeypatch):
    a = model
    c = a.c + "/outline"
    locked = a.call("PUT", c, {"title": "本章", "body": "秘密不可提前揭晓", "locked": True})
    ids = [a.call("POST", a.b + "/chapters", {"title": str(i)}, 201)["id"] for i in (2, 3)]
    url = a.b + "/chapters/" + ids[0] + "/outline"
    old = a.call("PUT", url, {"title": "启航", "body": "等潮"})

    def mock(conn, profile, prompt, delta):
        a.calls.append(prompt)
        payload = json.loads(json.loads(prompt)["input"])
        assert payload["locked"][0]["chapter_id"] == a.ch
        return json.dumps(
            [{"chapter_id": pk, "title": "归航", "body": "回港"} for pk in payload["selected"]]
        ), {}

    monkeypatch.setattr(provider, "complete", mock)
    data = {"chapter_ids": [a.ch, *ids], "instruction": "修改后两章", "model_profile_id": a.profile}
    job = a.call("POST", a.b + "/outline-batches", data, 202)
    assert job["preserved"] == [a.ch]
    tick()
    proposals = a.b + "/outline-proposals"
    items = a.call("GET", proposals)["items"]
    assert len(items) == 2 and a.call("GET", url) == old
    other = a.b + "/chapters/" + ids[1] + "/outline"
    a.call("PUT", other, {"title": "作者另写", "body": "上岸"})
    for item in items:
        failed = item["proposal"]["chapter_id"] == ids[1]
        a.call(
            "POST",
            proposals + "/" + item["id"] + "/decisions",
            {"action": "accept"},
            409 if failed else 200,
        )
    assert a.call("GET", other)["body"] == "上岸"
    assert a.call("GET", c) == locked
    assert a.call("GET", url)["body"] == "回港"
    versions = a.b + "/outlines/" + old["id"] + "/versions"
    assert [x["revision_no"] for x in a.call("GET", versions)["items"]] == [2, 1]
    diff = a.call("GET", versions + "/1/compare?to=2")["diff"]
    assert "-等潮" in diff and "+回港" in diff
    restore = {"lock_version": a.call("GET", url)["lock_version"]}
    restored = a.call("POST", versions + "/1/restore", restore, key="restore")
    assert restored["body"] == "等潮" and restored["revision_no"] == 3
    assert a.call("POST", versions + "/1/restore", restore, key="restore") == restored
    a.call("POST", versions + "/1/restore", restore, 409)
    assert len(a.call("GET", proposals)["items"]) == 2
    assert (
        not m.Suggestion.objects.exists() and m.Revision.objects.count() == 3 and len(a.calls) == 1
    )


def test_outline_proposal_stale_before_dispatch(model):
    a = model
    data = {"chapter_ids": [a.ch], "instruction": "拟章纲", "model_profile_id": a.profile}
    a.call("POST", a.b + "/outline-batches", data, 202)
    a.call("PUT", a.c + "/outline", {"title": "已锁", "body": "保留", "locked": True})
    tick()
    assert not a.calls and not m.PlanningItem.objects.exists()
    a.call("POST", a.b + "/outline-batches", data, 409)


def test_field_versions(model):
    a = model
    w, e, _d = setup_story(a)
    url = a.b + "/entity-types/" + e["type_id"] + "/versions"
    v = {
        "name": "船员",
        "world_id": w["id"],
        "schema_json": {"fields": {"年岁": "integer", "能力": "list"}},
    }
    newer = a.call("POST", url, v, key="field")
    assert newer["version"] == 2 and newer == a.call("POST", url, v, key="field")
    a.call("POST", url, v, 409)
    history = a.call("GET", url)["items"]
    assert [x["version"] for x in history] == [2, 1] and history[1]["schema_json"]["fields"] == {
        "年龄": "integer"
    }
    assert a.call("GET", a.b + "/entities")["items"][0]["type_id"] == e["type_id"]
    endpoint = a.b + "/entities/" + e["id"] + "/upgrade"
    data = {"target_type_id": newer["id"], "lock_version": e["lock_version"]}
    a.call("POST", endpoint, data, 422)
    a.call("POST", endpoint, data | {"rename": {"年龄": "年岁"}, "defaults": {"能力": "夜航"}}, 422)
    assert a.call("GET", a.b + "/entities")["items"][0]["attributes"] == {"年龄": 40}
    data.update(rename={"年龄": "年岁"}, defaults={"能力": ["夜航"]})
    result = a.call("POST", endpoint, data)
    assert (
        result["attributes"] == {"年岁": 40, "能力": ["夜航"]} and result["type_id"] == newer["id"]
    )
    a.call("POST", endpoint, data, 409)
