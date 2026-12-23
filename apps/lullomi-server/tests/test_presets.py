import json

import pytest

from adapters import provider
from domains import models as m
from worker.engine import tick


def preset(a, **options):
    return a.call("POST", "/workflows/presets", options)


def start(a, flow, **options):
    params = a.payload | {"workflow_version_id": flow["id"]} | options
    info = a.call("POST", a.b + "/context/preview", params)
    task = a.call("POST", a.b + "/tasks", params | {"context_hash": info["context_hash"]}, 202)
    return a.b + "/tasks/" + task["id"], info["nodes"]


def test_offline_check(author):
    a = author
    d = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "春风，，吹。\n“又起。  "}, etag=d["etag"])
    path = a.c + "/proofreading"
    a.call("POST", path, {"base_revision_id": a.ch}, 409)
    out = a.call("POST", path, {"base_revision_id": d["revision_id"]})
    assert [d["plain_text"][x["start"] : x["end"]] for x in out["items"]] == ["，，", "“", "  "]
    assert not m.Task.objects.exists() and a.call("GET", a.c + "/draft") == d


@pytest.mark.django_db(transaction=True)
def test_standard_collaboration(model, monkeypatch):
    a = model

    def complete(c, p, prompt, delta):
        job = json.loads(prompt)
        a.calls.append(job)
        return job["node"] + "结果", {}

    monkeypatch.setattr(provider, "complete", complete)
    flow = preset(a, collaboration="semi", project_id=a.p.split("/")[-1])
    path, nodes = start(a, flow)
    assert len(nodes) == 5 and tick()
    task = a.call("GET", path)
    assert task["waiting"] == "confirm_outline" and len(a.calls) == 1
    a.call(
        "POST",
        path + "/actions",
        {
            "action": "confirm",
            "node_id": task["waiting"],
            "expected_generation": 1,
            "approved_text": "改后章纲",
        },
    )
    assert tick() and len(a.calls) == 4
    assert a.calls[1]["prior"] == {"outline": "改后章纲"} and "outline结果" not in str(a.calls[1:])
    assert {call["node"] for call in a.calls[2:]} == {"continuity", "style"}
    assert all(call["prior"] == {"candidate": "writer结果"} for call in a.calls[2:])
    assert a.call("GET", path)["candidates"][0]["candidate_ref"] == "writer结果"
    assert not m.Finalization.objects.exists() and m.Task.objects.count() == 1


def test_fast_deep_custom_and_author_control(model):
    a = model
    for changes in (
        {"mode": "fast", "collaboration": "semi"},
        {"pauses": ["writer"]},
        {"collaboration": "custom", "pauses": ["unknown"]},
        {"mode": "fast", "revision_checks": ["剧情逻辑"]},
    ):
        a.call("POST", "/workflows/presets", changes, 422)
    task, nodes = start(a, preset(a, mode="fast"))
    assert len(nodes) == 1 and tick() and len(a.calls) == 1
    a.call("PATCH", a.p, {"auto_trigger": {"review": "off"}})
    task, nodes = start(
        a, preset(a, mode="deep", collaboration="guided", revision_checks=["剧情逻辑"])
    )
    assert tick()
    for i, key in enumerate(["outline", "scenes", "writer"], 1):
        item = a.call("GET", task)
        assert item["waiting"] == "confirm_" + key
        a.call(
            "POST",
            task + "/actions",
            {"action": "confirm", "node_id": item["waiting"], "expected_generation": i},
        )
        assert tick()
    assert a.call("GET", task)["status"] == "completed" and len(a.calls) == 4
    path, _ = start(a, preset(a, mode="fast", collaboration="custom", pauses=["writer"]))
    assert tick() and a.call("GET", path)["waiting"] == "confirm_writer"
    a.call(
        "POST",
        path + "/actions",
        {
            "action": "confirm",
            "node_id": "confirm_writer",
            "expected_generation": 1,
            "approved_text": "作者改稿",
        },
    )
    assert tick() and a.call("GET", path)["candidates"][0]["candidate_ref"] == "作者改稿"
    assert len(a.calls) == 5 and not m.Finalization.objects.exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("finding", ["文风一致性", "剧情逻辑", None])
def test_authorized_revision_only(model, monkeypatch, finding):
    a = model

    def complete(c, p, prompt, delta):
        body = json.loads(prompt)
        a.calls.append(body)
        if body["task"] == "review":
            return json.dumps([{"check": finding, "comment": "核对行程"}] if finding else []), {}
        return body["node"] + "结果", {}

    monkeypatch.setattr(provider, "complete", complete)
    flow = preset(a, mode="deep", revision_checks=["剧情逻辑"])
    path, _ = start(a, flow, max_revision_rounds=2)
    assert tick()
    data = a.call("GET", path)
    assert data["status"] == "completed"
    revisions = [call for call in a.calls if call["task"] == "revise"]
    assert len(revisions) == (2 if finding == "剧情逻辑" else 0)
    assert data["candidates"][0]["candidate_ref"] == ("revise结果" if revisions else "writer结果")
    assert not m.Finalization.objects.exists()


def test_manual_continuation_and_feedback(model):
    a = model
    d = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "潮声。不可发送。"}, etag=d["etag"])
    params = a.payload | {"base_revision_id": d["revision_id"], "cursor": 3}
    a.call("POST", a.b + "/tasks", params | {"selection": [0, 1]}, 422)
    task = a.call("POST", a.b + "/tasks", params, 202)
    assert tick() and "不可发送" not in a.calls[0]
    item = a.call("GET", a.b + "/tasks/" + task["id"])["candidates"][0]
    assert item["selection"] == [3, 3]
    revised = params | {"feedback_suggestion_id": item["id"], "instruction": "补一句"}
    a.call("POST", a.b + "/tasks", revised | {"cursor": 2}, 409)
    a.call("POST", a.b + "/tasks", revised, 202)
    assert tick() and "候选" in a.calls[1] and "不可发送" not in a.calls[1]
    a.call("POST", a.b + "/suggestions/" + item["id"] + "/reject", {})
    a.call("POST", a.b + "/tasks", revised, 409)
    assert a.call("GET", a.c + "/draft") == d


@pytest.mark.django_db(transaction=True)
def test_revision_does_not_mix_candidates(model, monkeypatch):
    a = model

    def complete(c, p, prompt, delta):
        body = json.loads(prompt)
        if body["task"] == "review":
            return json.dumps(
                [
                    {"candidate_index": 1, "check": "剧情逻辑", "comment": "修稿乙"},
                    {"candidate_index": 0, "check": "时空", "comment": "甲不在授权内"},
                ]
            ), {}
        if body["task"] == "revise":
            a.calls.append(body)
            return "乙改", {}
        return ["甲", "乙"][body["candidate_index"]], {}

    monkeypatch.setattr(provider, "complete", complete)
    flow = preset(a, revision_checks=["剧情逻辑"])
    path, _ = start(a, flow, candidate_count=2)
    assert tick()
    assert {x["candidate_ref"] for x in a.call("GET", path)["candidates"]} == {"甲", "乙改"}
    assert (
        len(a.calls) == 1
        and a.calls[0]["prior"]["candidate"] == "乙"
        and "甲" not in str(a.calls[0]["prior"])
    )


def test_required_confirmation_cannot_be_skipped_by_name(model):
    a = model
    a.call("PATCH", a.p, {"auto_trigger": {"review": "off"}})
    defn = {
        "nodes": [
            {"id": "w", "type": "write_candidate"},
            {"id": "r", "type": "review"},
            {"id": "confirm_reviews", "type": "author_confirm", "inputs": {"text": "r"}},
        ],
        "edges": [["w", "r"], ["r", "confirm_reviews"]],
    }
    v = a.call("POST", "/workflows", {"title": "自定义确认", "definition": defn})
    a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": v["id"]}, 422)
    assert not a.calls and not m.Task.objects.exists()
    defn["nodes"][-1] = {
        "id": "bad",
        "type": "revise",
        "rounds": 1,
        "revision_checks": ["时空"],
        "inputs": None,
    }
    a.call("POST", "/workflows", {"title": "无效映射", "definition": defn}, 422)


def test_zero_revision_rounds_no_spurious_confirmation(model):
    a = model
    flow = preset(
        a, reviewers=["style"], collaboration="custom", pauses=["revise"], revision_checks=["时空"]
    )
    path, nodes = start(a, flow, max_revision_rounds=0)
    assert nodes[-1]["disabled"] and nodes[-2]["disabled"]
    assert tick() and len(a.calls) == 3
    assert a.call("GET", path)["candidates"][0]["candidate_ref"] == "候选"


def test_manual_feedback_rejects_multi_model_source(model):
    a = model
    v = preset(a, mode="fast")
    path, _ = start(a, v)
    assert tick()
    sid = a.call("GET", path)["candidates"][0]["id"]
    a.call("POST", a.b + "/tasks", a.payload | {"feedback_suggestion_id": sid}, 422)


@pytest.mark.parametrize("action", ["skip", "rewind"])
def test_optional_review_and_exhausted_revision(model, monkeypatch, action):
    a = model
    flow = preset(
        a, reviewers=["style"], collaboration="custom", pauses=["revise"], revision_checks=["时空"]
    )
    path, _ = start(a, flow)

    def answer(c, p, prompt, delta):
        body = json.loads(prompt)
        a.calls.append(body["node"])
        if body["node"] == "style":
            return json.dumps([{"check": "时空", "comment": "核对夜晚"}]), {}
        return body["node"], {}

    monkeypatch.setattr(provider, "complete", answer)
    if action == "skip":
        a.call("POST", path + "/actions", {"action": "pause", "expected_generation": 1})
        assert not tick() and not a.calls  # 消费已经暂停的原派发记录
    else:
        assert tick() and a.call("GET", path)["waiting"] == "confirm_revise"
    a.call(
        "POST",
        path + "/actions",
        {
            "action": action,
            "node_id": "style" if action == "skip" else "revise",
            "expected_generation": 1,
        },
    )
    assert tick()
    out = a.call("GET", path)
    assert out["status"] == "completed" and out["candidates"][0]["candidate_ref"] == "writer"
    assert a.calls == (
        ["outline", "writer"] if action == "skip" else ["outline", "writer", "style", "revise"]
    )


def test_share_preset_keeps_approval_and_revision_scope(model):
    a = model
    flow = preset(a, mode="deep", collaboration="guided", revision_checks=["时空"])
    package = a.call("POST", "/workflows/" + flow["id"] + "/export", {})
    assert "prompt" not in str(package)
    copy = a.call("POST", "/workflows/import", package)
    bound = a.call("POST", "/workflows/" + copy["id"] + "/bind", {"bindings": {}})
    nodes = bound["definition"]["nodes"]
    gate = next(n for n in nodes if n["type"] == "author_confirm")
    assert set(gate["inputs"]) == {"text"}
    revise = next(n for n in nodes if n["type"] == "revise")
    assert revise["revision_checks"] == ["时空"] and "candidate" in revise["inputs"]
    assert "continuity" not in revise["inputs"]
    body = {"node_id": gate["id"], "prior": {gate["inputs"]["text"]: "样例"}}
    result = a.call("POST", "/workflows/" + bound["id"] + "/simulate", body)
    assert result["state"] == "awaiting_confirmation" and not a.calls
