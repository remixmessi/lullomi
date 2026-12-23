import json

from adapters import provider
from domains import models as m
from worker.engine import tick


def setup_story(a):
    w = a.call(
        "POST",
        a.b + "/worlds",
        {
            "name": "雾岛",
            "rules": {"禁令": {"default": "不得出港", "exceptions": {"救险": "可以出港"}}},
        },
    )
    ty = a.call(
        "POST",
        a.b + "/entity-types",
        {"world_id": w["id"], "name": "船员", "schema_json": {"fields": {"年龄": "integer"}}},
    )
    params = {"world_id": w["id"], "type_id": ty["id"], "name": "甲"}
    a.call("POST", a.b + "/entities", params | {"attributes": {"年龄": "四十"}}, 422)
    entity = a.call("POST", a.b + "/entities", params | {"attributes": {"年龄": 40}})
    d = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "甲负伤。"}, etag=d["etag"])
    a.call("POST", a.c + "/finalizations", {"revision_id": d["revision_id"]}, etag=d["etag"])
    a.payload.update(base_revision_id=d["revision_id"])
    return w, entity, d


def test_story_state_and_exception(model, monkeypatch):
    a = model
    w, e, d = setup_story(a)
    url = a.b + "/entities/" + e["id"] + "/state"
    monkeypatch.setattr(
        provider,
        "complete",
        lambda *args: (json.dumps([{"body": "甲负伤", "quote": "甲负伤"}]), {}),
    )
    a.call("POST", a.b + "/analysis", {"scope": "all", "model_profile_id": a.profile}, 202)
    tick()
    source = m.FactSource.objects.get()
    state = {
        "source_id": str(source.id),
        "title": "遇险",
        "valid_from": 4,
        "valid_to": 6,
        "state_json": {"伤势": "轻伤"},
    }
    a.call("POST", url, state, 409)
    a.call("POST", a.b + "/facts/decisions", {"fact_id": str(source.fact_id), "status": "accepted"})
    a.call("POST", url, state)
    assert not a.call("GET", url + "?at=3")["states"]
    assert a.call("GET", url + "?at=4")["states"][0]["state_json"] == state["state_json"]
    assert not a.call("GET", url + "?at=6")["states"]
    payload = a.payload | {
        "world_ids": [w["id"]],
        "fact_ids": [str(source.fact_id)],
        "entity_ids": [e["id"]],
        "story_time": 5,
    }
    info = a.call("POST", a.b + "/context/preview", payload)["context"]
    assert "轻伤" in str(info) and "可以出港" not in str(info)
    assert "可以出港" in str(a.call("POST", a.b + "/context/preview", payload | {"scene": "救险"}))
    a.call("POST", a.b + "/tasks", payload, 202)
    d = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "甲获救。"}, etag=d["etag"])
    a.call("POST", a.c + "/finalizations", {"revision_id": d["revision_id"]}, etag=d["etag"])
    tick()
    assert not a.call("GET", url)["states"] and m.Task.objects.get(kind="write").status == "stale"


def test_memory_proposals_and_references(model, monkeypatch):
    a = model
    setup_story(a)
    graph = {
        "nodes": [
            {"id": "notes", "type": "knowledge"},
            {"id": "facts", "type": "memory", "operation": "propose"},
            {"id": "writer", "type": "write_candidate"},
        ],
        "edges": [["notes", "facts"], ["facts", "writer"]],
    }
    flow = a.call("POST", "/workflows", {"title": "核对", "definition": graph})

    def complete(c, p, prompt, delta):
        a.calls.append(prompt)
        return (
            json.dumps([{"body": "待核实受伤", "quote": "甲负伤"}]) if len(a.calls) == 1 else "候选"
        ), {}

    monkeypatch.setattr(provider, "complete", complete)
    t = a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": flow["id"]}, 202)
    tick()
    assert a.call("GET", a.b + "/tasks/" + t["id"])["status"] == "completed"
    assert m.Fact.objects.get().status == "pending" and m.FactSource.objects.get().quote == "甲负伤"
    assert "待核实受伤" not in a.calls[1]


def test_worlds_readback_ownership_and_paging(author):
    from tests.conftest import Author

    a = author
    path = a.b + "/worlds"
    assert a.call("GET", path)["items"] == []
    first = a.call("POST", path, {"name": "雾岛", "rules": {"潮汐": "日落退潮"}})
    second = a.call("POST", path, {"name": "山城"})
    page = a.call("GET", path + "?limit=1")
    assert page["items"] == [first]
    assert a.call("GET", path + f"?cursor={page['next_cursor']}")["items"] == [second]
    other = Author("another_writer")
    other.call("GET", path, status=404)
    a.call("DELETE", a.p)
    a.call("GET", path, status=404)
