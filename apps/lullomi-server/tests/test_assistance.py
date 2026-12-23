import json
from uuid import uuid4

import pytest

from adapters import provider
from domains import models as m
from worker.engine import tick


def prefs(a, preset="smart", **switches):
    return a.call(
        "PATCH",
        "/me/preferences",
        {"default_model": a.profile, "auto_trigger": {"preset": preset, "switches": switches}},
    )


def edit(a):
    d = a.call("GET", a.c + "/draft")
    draft = a.call("PUT", a.c + "/draft", {"plain_text": "夜半。\n灯火。\n远山。"}, etag=d["etag"])
    return draft, {
        "event": "idle",
        "base_revision_id": draft["revision_id"],
        "cursor": 6,
        "composing": False,
    }


def trigger(a, data, status=200, **kwargs):
    return a.call("POST", a.c + "/assistance", data, status, **kwargs)


def test_presets_inheritance_and_model_choice(model):
    a = model
    policy = a.call("GET", "/me")["preferences"]["auto_trigger"]
    assert policy == {"preset": "balanced", "switches": {}}
    d, data = edit(a)
    assert trigger(a, data)["reason"] == "disabled"
    book = a.call("PATCH", a.p, {"auto_trigger": {"inline": "on"}})
    assert book["external_allowed"] and book["auto_trigger"]["effective"]["inline"]
    assert trigger(a, data)["reason"] == "no_model"
    prefs(a, "conservative")
    assert a.call("GET", a.p)["auto_trigger"]["effective"]["inline"]
    first = trigger(a, data, key="edit")
    assert first == trigger(a, data, key="edit") == trigger(a, data)
    assert first["task_id"] and m.Task.objects.count() == 1
    trigger(a, data | {"cursor": 5}, 409, key="edit")
    a.call("PATCH", "/me/preferences", {"auto_trigger": {"switches": {"plot": True}}})
    assert tick() and len(a.calls) == 1
    assert "灯火" in a.calls[0] and "远山" not in a.calls[0]
    a.call("PATCH", a.p, {"auto_trigger": {"inline": "inherit"}})
    assert trigger(a, data)["reason"] == "disabled"
    manual = a.payload | {"base_revision_id": d["revision_id"]}
    a.call("POST", a.b + "/tasks", manual, 202)
    assert tick() and len(a.calls) == 2
    a.book()
    assert not a.call("GET", a.p)["auto_trigger"]["effective"]["inline"]


def test_invalid_settings_and_ime(model):
    a = model
    for value in (
        "smart",
        {"switches": {"inline": 1}},
        {"preset": "unknown"},
        {"switches": {"generate_chapter": True}},
    ):
        a.call("PATCH", "/me/preferences", {"auto_trigger": value}, 422)
    a.call("PATCH", "/me/preferences", {"default_model": "invalid"}, 422)
    a.call("PATCH", "/me/preferences", {"default_model": str(uuid4())}, 404)
    for value in ({"inline": True}, {"generate_chapter": "on"}, {"inline": "smart"}):
        a.call("PATCH", a.p, {"auto_trigger": value}, 422)
    prefs(a)
    _, data = edit(a)
    for changes in (
        {"cursor": -1},
        {"cursor": 100},
        {"cursor": True},
        {"event": "generate_chapter"},
        {"composing": "false"},
        {"instruction": "改写"},
    ):
        trigger(a, data | changes, 422)
    trigger(a, data | {"base_revision_id": str(uuid4())}, 409)
    assert trigger(a, data | {"composing": True})["reason"] == "composing"
    a.call("PATCH", a.p, {"external_allowed": False})
    assert trigger(a, data)["reason"] == "external_forbidden"
    assert not m.Task.objects.exists() and not a.calls


@pytest.mark.parametrize("reason", ["switch", "revoked", "version", "late", "default"])
def test_policy_revocation(model, monkeypatch, reason):
    a = model
    prefs(a)
    d, data = edit(a)
    trigger(a, data)

    def disable():
        a.call("PATCH", a.p, {"auto_trigger": {"inline": "off"}})

    if reason == "switch":
        disable()
        a.call("PATCH", a.p, {"auto_trigger": {"inline": "inherit"}})
    elif reason == "default":
        a.call("PATCH", "/me/preferences", {"default_model": None})
    elif reason == "revoked":
        a.call("PATCH", a.p, {"external_allowed": False})
    elif reason == "late":

        def delayed(*args):
            disable()
            return "过期", {}

        monkeypatch.setattr(provider, "complete", delayed)
    else:
        a.call("PUT", a.c + "/draft", {"plain_text": "新稿"}, etag=d["etag"])
    tick()
    assert m.Task.objects.get().status == "stale" and not m.Suggestion.objects.exists()
    assert m.ModelCall.objects.count() == int(reason == "late")


def test_inline_is_cursor_only(model):
    a = model
    prefs(a)
    d, data = edit(a)
    task = trigger(a, data)
    assert tick() and m.Task.objects.get().author_confirmed_at is None
    result = a.call("GET", a.b + "/tasks/" + task["task_id"])
    assert result["kind"] == "inline" and result["candidates"][0]["selection"] == [6, 6]
    sid = result["candidates"][0]["id"]
    a.call("POST", a.b + "/suggestions/" + sid + "/apply", {}, 409, etag=d["etag"])
    params = {
        "base_revision_id": d["revision_id"],
        "parts": [{"suggestion_id": sid}],
        "target": [6, 6],
    }
    for changes in ({"target": [0, 1]}, {"finalize": True}):
        a.call("POST", a.c + "/suggestions/merge", params | changes, 409, etag=d["etag"])
    assert a.call("GET", a.c + "/draft") == d
    accepted = a.call("POST", a.c + "/suggestions/merge", params, etag=d["etag"])
    assert (
        accepted["draft"]["plain_text"] == "夜半。\n灯火候选。\n远山。"
        and not accepted["finalization_id"]
    )


def test_event_scope_and_composition(model):
    a = model
    prefs(a, character=False)
    _, data = edit(a)
    assert trigger(a, data | {"event": "paragraph"})["features"] == ["plot"]
    assert tick() and len(a.calls) == 1
    assert json.loads(a.calls[0])["text"] == "灯火。"
    data.pop("cursor")
    assert trigger(a, data | {"event": "chapter"})["features"] == ["plot", "foreshadow"]
    assert tick() and len(a.calls) == 3
    assert trigger(a, data | {"event": "before_final"})["features"] == ["review"]
    assert tick() and m.ReviewIssue.objects.count() > 3 and not m.Finalization.objects.exists()
    assert not m.Suggestion.objects.exists()
    prefs(a, "balanced")
    assert trigger(a, data | {"event": "before_final"})["reason"] == "workflow"


def test_workflow_does_not_restart_disabled_nodes(model):
    a = model
    a.call("PATCH", a.p, {"auto_trigger": {"review": "off"}})
    definition = {
        "nodes": [{"id": "w", "type": "write_candidate"}, {"id": "r", "type": "review"}],
        "edges": [["w", "r"]],
    }
    v = a.call("POST", "/workflows", {"title": "终审", "definition": definition})
    data = a.payload | {"workflow_version_id": v["id"]}
    info = a.call("POST", a.b + "/context/preview", data)
    assert info["nodes"][1]["disabled"] and not info["nodes"][1]["models"]
    a.call("POST", a.b + "/tasks", data, 202)
    assert (
        tick()
        and len(a.calls) == 1
        and m.Suggestion.objects.count() == 1
        and not m.ReviewIssue.objects.exists()
    )
    a.call("PATCH", a.p, {"auto_trigger": {"review": "inherit"}})
    a.call("POST", a.b + "/tasks", data, 202)
    prefs(a, "conservative")
    assert not tick() and m.Task.objects.filter(status="stale").exists()


@pytest.mark.parametrize("mode", ["no_model", "balanced", "character_only", "conservative"])
def test_finalization_respects_separate_features(model, monkeypatch, mode):
    a = model
    if mode != "no_model":
        prefs(a, "conservative" if mode == "conservative" else "balanced")
    if mode == "character_only":
        a.call("PATCH", a.p, {"auto_trigger": {"extraction": "off"}})
    d, _ = edit(a)
    result = a.call(
        "POST", a.c + "/finalizations", {"revision_id": d["revision_id"]}, etag=d["etag"]
    )
    assert result["finalization_id"]
    if mode in ("no_model", "conservative"):
        assert not result["extraction_task_id"] and not tick()
        return
    assert result["extraction_task_id"]

    def facts(c, p, prompt, delta):
        a.calls.append(json.loads(prompt))
        return json.dumps(
            [
                {"kind": kind, "body": "灯火", "quote": "灯火"}
                for kind in ("general", "character_state")
            ]
        ), {}

    monkeypatch.setattr(provider, "complete", facts)
    assert tick()
    kinds = ["character_state"] if mode == "character_only" else ["general", "character_state"]
    assert (
        a.calls[0]["kinds"] == kinds
        and list(m.Fact.objects.order_by("created_at").values_list("kind", flat=True)) == kinds
    )
    assert not m.Fact.objects.exclude(status="pending").exists()


def test_delivered_advice_revalidated(model):
    a = model
    prefs(a)
    d, data = edit(a)
    trigger(a, data)
    assert tick()
    sid = str(m.Suggestion.objects.get().id)
    trigger(a, data | {"event": "paragraph"})
    assert tick()
    issue = str(m.ReviewIssue.objects.first().id)
    prefs(a, "conservative")
    params = {
        "base_revision_id": d["revision_id"],
        "parts": [{"suggestion_id": sid}],
        "target": [6, 6],
    }
    a.call("POST", a.c + "/suggestions/merge", params, 409, etag=d["etag"])
    a.call("POST", a.b + "/reviews/" + issue + "/decisions", {"disposition": "accepted"}, 409)
    assert a.call("GET", a.c + "/draft") == d


def test_resaving_policy_keeps_queue(model):
    a = model
    prefs(a)
    _, event = edit(a)
    opts = {"auto_trigger": {"inline": "on"}, "external_allowed": True}
    a.call("PATCH", a.p, opts)
    original = trigger(a, event)
    a.call("PATCH", a.p, opts)
    assert original == trigger(a, event)
    assert tick() and len(a.calls) == 1


def test_legacy_extraction_changes_are_explicit(model):
    a = model
    prefs(a)
    a.call("PUT", a.p + "/memory-policy", {"extract_after_final": False})
    opts = a.call("PATCH", a.p, {"auto_trigger": {"extraction": "on"}})["auto_trigger"]
    assert opts["effective"]["extraction"] and not opts["effective"]["character_extraction"]
    a.call("PATCH", a.p, {"auto_trigger": {"character_extraction": "on"}})
    a.call("PUT", a.p + "/memory-policy", {"extract_after_final": False})
    assert not a.call("GET", a.p)["auto_trigger"]["effective"]["character_extraction"]
    a.call(
        "PUT",
        a.p + "/memory-policy",
        {"extract_after_final": "true", "model_profile_id": a.profile},
        422,
    )


def test_legacy_flow_needs_permissions_before_dispatch(model):
    from common.db import actor, change

    a = model
    v = a.call("POST", "/workflows/presets", {"reviewers": ["style"]})
    a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": v["id"]}, 202)
    t = m.Task.objects.get()
    with actor(t.owner_id):
        t.input_refs.pop("auto_policy")
        change(t, input_refs=t.input_refs)
    a.call("PATCH", a.p, {"auto_trigger": {"review": "off"}})
    assert not tick() and not a.calls
    assert m.Task.objects.get().queue_reason == "workflow_preview_required"
