import json

from adapters import provider
from common.db import Problem
from domains import models as m
from worker.engine import tick


def test_authorized_source_and_organization(model, monkeypatch):
    a = model
    resource = a.call(
        "POST", "/resources", {"title": "港口", "body": "未选择的一段。\n灯塔熄灭。\n后文。"}
    )
    pk = resource["id"]
    grant = "/resources/" + pk + "/grants"
    endpoint = a.b + "/resources/" + pk + "/analyze"
    body = {"model_profile_id": a.profile, "mode": "organize", "query": "灯塔"}
    lookup = a.b + "/resources/search?q=灯塔"
    assert not a.call("GET", lookup)["items"]
    a.call("POST", endpoint, body, 404)
    a.call("PUT", grant, {"project_id": a.p.split("/")[-1]})
    item = a.call("GET", lookup)["items"][0]
    assert item["asset_id"] == pk and item["paragraph"] == 2 and item["text"] == "灯塔熄灭。"

    def complete(c, p, prompt, delta):
        a.calls.append(prompt)
        assert "未选择的一段" not in prompt and "后文" not in prompt
        return (
            json.dumps({"summary": "灯灭", "category": "剧情", "tags": ["港口"]})
            if len(a.calls) == 1
            else "寻找守灯人"
        ), {}

    monkeypatch.setattr(provider, "complete", complete)
    t = a.call("POST", endpoint, body, 202)
    tick()
    info = a.call("GET", a.b + "/tasks/" + t["task_id"])
    assert info["resource_proposal"]["tags"] == ["港口"] and m.Asset.objects.get().tags == []
    a.call("POST", endpoint, body | {"mode": "plot"}, 202)
    tick()
    plan = a.call("GET", a.b + "/outline-proposals")["items"][0]
    assert plan["status"] == "pending" and plan["proposal"]["source"]["asset_id"] == pk
    assert not m.OutlineNode.objects.exists()
    a.call("POST", a.b + "/outline-proposals/" + plan["id"] + "/decisions", {"action": "accept"})
    assert m.OutlineNode.objects.get().body == "寻找守灯人"
    a.call("POST", endpoint, body, 202)
    a.call("DELETE", grant + "/" + a.p.split("/")[-1])
    tick()
    assert not a.call("GET", lookup)["items"] and len(a.calls) == 2


def test_volume_and_book_review_retry(model, monkeypatch):
    a = model
    v = a.call("POST", a.b + "/volumes", {"title": "卷一"}, 201)
    for i in range(3):
        c = (
            a.b
            + "/chapters/"
            + a.call(
                "POST",
                a.b + "/chapters",
                {"title": str(i), "volume_id": v["id"] if i < 2 else None},
                201,
            )["id"]
        )
        a.call(
            "PUT",
            c + "/draft",
            {"plain_text": f"内容{i}"},
            etag=a.call("GET", c + "/draft")["etag"],
        )
    calls = []

    def fake(c, p, prompt, delta):
        text = json.loads(prompt)["text"]
        calls.append(text)
        if len(calls) == 2:
            raise Problem(502, "review_failed")
        return json.dumps({"quote": text, "comment": "核对"}), {}

    monkeypatch.setattr(provider, "complete", fake)
    data = {
        "model_profile_id": a.profile,
        "scope": "volume",
        "volume_id": v["id"],
        "checks": ["基础校对"],
    }
    job = a.call("POST", a.b + "/reviews", data, 202)
    u = a.b + "/tasks/" + job["task_id"]
    tick()
    assert a.call("GET", u)["status"] == "failed" and calls == ["内容0", "内容1"]
    a.call("POST", u + "/actions", {"action": "retry_node", "expected_generation": 1})
    tick()
    assert calls == ["内容0", "内容1", "内容1"] and a.call("GET", u)["status"] == "completed"
    a.call("POST", a.b + "/reviews", data | {"scope": "all", "volume_id": None}, 202)
    tick()
    assert calls[-3:] == ["内容0", "内容1", "内容2"] and m.ReviewIssue.objects.count() == 5


def test_review_preview_cannot_send_changed_manuscript(model):
    a = model
    url = a.b + "/reviews"
    data = {"scope": "all", "checks": ["基础校对"], "model_profile_id": a.profile}
    preview = a.call("POST", url + "/preview", data)
    assert preview["chapter_ids"] == [a.ch] and not a.calls
    old = a.call("GET", a.c + "/draft")
    a.call("PUT", a.c + "/draft", {"plain_text": "晚潮"}, etag=old["etag"])
    a.call("POST", url, data | {"preview_hash": preview["preview_hash"]}, 409)
    assert not a.call("GET", a.b + "/tasks")["items"]
    updated = a.call("POST", url + "/preview", data)
    request = data | {"preview_hash": updated["preview_hash"]}
    result = a.call("POST", url, request, 202, key="review-once")
    assert a.call("POST", url, request, 202, key="review-once") == result


def test_resource_analysis_rechecks_preview_before_queueing(model):
    a = model
    note = a.call("POST", "/resources", {"title": "船期", "body": "今晚有雾。"})
    path = "/resources/" + note["id"]
    a.call("PUT", path + "/grants", {"project_id": a.p.split("/")[-1]})
    request = {"model_profile_id": a.profile, "mode": "plot", "checksum": note["checksum"]}
    fresh = a.call("PATCH", path, {"body": "改为明早。"})
    endpoint = a.b + path + "/analyze"
    assert a.call("POST", endpoint, request, 409)["code"] == "stale_preview"
    assert not m.Task.objects.exists() and not a.calls
    request["checksum"] = fresh["checksum"]
    result = a.call("POST", endpoint, request, 202, key="verified")
    a.call("PATCH", path, {"body": "再次改稿。"})
    assert a.call("POST", endpoint, request, 202, key="verified") == result
    assert m.Task.objects.count() == 1
