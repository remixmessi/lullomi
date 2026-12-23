from datetime import timedelta

from django.utils.timezone import now

from common.db import SYSTEM, actor
from domains import models as m
from worker import engine


def test_single(model):
    a = model
    a.call("POST", a.b + "/tasks", a.payload | {"kind": "write"}, 422)
    a.call("POST", a.b + "/tasks", a.payload | {"chapter_id": None}, 422)
    t = a.call("POST", a.b + "/tasks", a.payload, 202, key="job")
    assert t == a.call("POST", a.b + "/tasks", a.payload, 202, key="job")
    assert engine.tick() and not engine.tick()
    assert len(a.calls) == 1 and m.ModelCall.objects.get().amount is None
    out = a.call("GET", a.b + "/tasks/" + t["task_id"])
    assert out["status"] == "completed", out
    h = a.call("GET", a.c + "/draft")
    assert not h["plain_text"]
    sid = out["candidates"][0]["id"]
    a.call("POST", a.b + "/suggestions/" + sid + "/apply", {}, etag=h["etag"])
    assert a.call("GET", a.c + "/draft")["plain_text"] == "候选"
    assert not m.Finalization.objects.exists() and m.Task.objects.count() == 1


def test_revoke(model):
    a = model
    a.call("POST", a.b + "/tasks", a.payload, 202)
    a.call("PATCH", a.p, {"external_allowed": False})
    engine.tick()
    assert not a.calls and m.Task.objects.get().status == "stale"


def test_lost_lease(model):
    a = model
    a.call("POST", a.b + "/tasks", a.payload, 202)
    engine.claim()
    with actor(SYSTEM):
        m.NodeRun.objects.update(lease_until=now() - timedelta(seconds=2))
    engine.tick()
    assert m.Task.objects.get().status == "uncertain" and not a.calls


def test_review_scope(model):
    import json

    from domains.review import CHECKS

    a = model
    old = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "选中。其他私稿。"}, etag=old["etag"])
    for check in CHECKS:
        body = a.payload | {
            "kind": "review",
            "base_revision_id": d["revision_id"],
            "checks": [check],
            "selection": [0, 3],
        }
        a.call("POST", a.b + "/tasks", body, 202)
        engine.tick()
        assert "其他私稿" not in a.calls[-1] and json.loads(a.calls[-1])["check"] == check
    assert m.ReviewIssue.objects.count() == 12 and not m.Suggestion.objects.exists()
    a.call(
        "POST",
        a.b + "/reviews",
        {"scope": "all", "model_profile_id": a.profile, "checks": ["剧情逻辑"]},
        202,
    )
    engine.tick()
    assert len(a.calls) == 13


def test_fallback_and_choice(model, monkeypatch, settings):
    from adapters import provider
    from common.db import Problem

    a = model
    p = a.call(
        "POST",
        "/connections",
        {"name": "第二个", "endpoint": settings.MODEL_ENDPOINTS[0], "model_name": "second"},
        201,
    )["model_profile_id"]

    def call(conn, profile, prompt, delta):
        a.calls.append(profile.model_name)
        if len(a.calls) == 1:
            raise Problem(502, "model_error")
        return profile.model_name, {}

    monkeypatch.setattr(provider, "complete", call)
    task = a.call(
        "POST",
        a.b + "/tasks",
        a.payload
        | {"fallback_profile_id": p, "candidate_count": 2, "candidate_profile_ids": [a.profile, p]},
        202,
    )
    engine.tick()
    assert (
        a.calls == ["demo", "second", "second"]
        and m.Suggestion.objects.count() == 2
        and not m.Finalization.objects.exists()
    )
    assert a.call("GET", a.b + "/tasks/" + task["id"])["status"] == "completed"


def test_rollback_and_late(model, monkeypatch):
    from django.db import transaction

    from adapters import provider

    a = model
    with transaction.atomic():
        a.call("POST", a.b + "/tasks", a.payload, 202)
        transaction.set_rollback(True)
    assert not m.Task.objects.exists() and not m.Outbox.objects.exists() and not engine.tick()
    t = a.call("POST", a.b + "/tasks", a.payload, 202)

    def complete(*args):
        a.call(
            "POST",
            a.b + "/tasks/" + t["id"] + "/actions",
            {"expected_generation": 1, "action": "cancel"},
        )
        return "迟到的结果", {
            "prompt_tokens": 3,
            "completion_tokens": 5,
            "cost": "0.12",
            "currency": "CNY",
        }

    monkeypatch.setattr(provider, "complete", complete)
    engine.tick()
    assert not m.Suggestion.objects.exists() and m.Task.objects.get().status == "cancelled"
    assert a.call("GET", "/me/usage")["amounts"][0]["basis"] == "provider"


def test_temporary_override_and_approval(model):
    a = model
    flow = a.call(
        "POST",
        "/workflows",
        {"title": "主笔", "definition": {"nodes": [{"id": "writer", "type": "write_candidate"}]}},
    )
    payload = a.payload | {
        "workflow_version_id": flow["id"],
        "overrides": [{"node": "writer", "model_profile_id": a.profile}],
    }
    t = a.call("POST", a.b + "/tasks", payload, 202)
    a.call("PATCH", a.p, {"external_allowed": False})
    a.call("PATCH", a.p, {"external_allowed": True})
    engine.tick()
    assert not a.calls and a.call("GET", a.b + "/tasks/" + t["id"])["status"] == "stale"
    assert "model_profile_id" not in m.FlowVersion.objects.get().definition["nodes"][0]


def test_review_fix(model, monkeypatch):
    import json

    from adapters import provider

    a = model
    h = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "他说说。"}, etag=h["etag"])
    monkeypatch.setattr(
        provider,
        "complete",
        lambda *args: (json.dumps({"comment": "重复", "quote": "说说", "replacement": "说"}), {}),
    )
    a.call(
        "POST",
        a.b + "/tasks",
        a.payload | {"kind": "review", "base_revision_id": d["revision_id"]},
        202,
    )
    engine.tick()
    issue = a.call("GET", a.b + "/reviews")["items"][0]
    url = a.b + "/reviews/" + issue["id"] + "/apply"
    fixed = a.call("POST", url, {}, etag=d["etag"])
    assert fixed["plain_text"] == "他说。" and not fixed["final_id"]
    assert a.call("GET", a.c + "/revisions/" + d["revision_id"])["plain_text"] == "他说说。"
    a.call("POST", url, {}, 409, etag=d["etag"])
