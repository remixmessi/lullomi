import json

import pytest

from adapters import provider
from domains import models as m
from worker.engine import tick


def prepare(a):
    saved = a.call("GET", a.c + "/draft")
    saved = a.call(
        "PUT", a.c + "/draft", {"plain_text": "保留开头\n旧句\n保留结尾"}, etag=saved["etag"]
    )
    return saved, a.payload | {"base_revision_id": saved["revision_id"], "selection": [5, 7]}


def generate(a, params):
    task = a.call("POST", a.b + "/tasks", params, 202)
    assert tick()
    return a.call("GET", a.b + "/tasks/" + task["id"])["candidates"]


@pytest.mark.parametrize("finalize", [False, True])
def test_merge_selected_drafts(model, monkeypatch, finalize):
    a = model
    d, params = prepare(a)
    last = d["content_json"][-1]["id"]
    a.call(
        "POST",
        a.c + "/protected-ranges",
        {"revision_id": d["revision_id"], "paragraph_id": last, "range_start": 0, "range_end": 2},
        etag=d["etag"],
    )

    def fake(conn, profile, prompt, delta):
        a.calls.append(json.loads(prompt))
        return ["风起。", "潮落。", "雾散。"][len(a.calls) - 1], {}

    monkeypatch.setattr(provider, "complete", fake)
    params.update(candidate_count=3, locked_paragraphs=[d["content_json"][0]["id"]])
    preview = a.call("POST", a.b + "/context/preview", params)
    assert preview["draft"] == "旧句"
    a.call(
        "POST",
        a.b + "/tasks",
        params | {"selection": [5, 6], "context_hash": preview["context_hash"]},
        409,
    )
    candidates = generate(a, params | {"context_hash": preview["context_hash"]})
    assert len(a.calls) == 3 and all(p["draft"] == "旧句" and "保留" not in str(p) for p in a.calls)
    assert all("选区" in p["output_scope"] for p in a.calls)
    ids = {c["candidate_ref"]: c["id"] for c in candidates}
    body = {
        "base_revision_id": d["revision_id"],
        "target": [5, 7],
        "finalize": finalize,
        "parts": [
            {"suggestion_id": ids["风起。"], "end": 2},
            {"suggestion_id": ids["潮落。"]},
            {"suggestion_id": ids["雾散。"], "start": 1},
        ],
        "separator": "\n",
    }
    path = a.c + "/suggestions/merge"
    a.call("POST", path, body | {"target": [0, 2]}, 409, etag=d["etag"])
    a.call("POST", path, body, 412, etag='"old"')
    old_count = m.Revision.objects.count()
    result = a.call("POST", path, body, key="merge", etag=d["etag"])
    assert result == a.call("POST", path, body, key="merge", etag=d["etag"])
    assert (
        m.Revision.objects.count() == old_count + 1
        and m.Suggestion.objects.filter(status="applied").count() == 3
    )
    draft = result["draft"]
    assert (
        draft["plain_text"] == "保留开头\n风起\n潮落。\n散。\n保留结尾"
        and draft["content_json"][-1]["id"] == last
    )
    assert bool(draft["final_id"]) is finalize and bool(result["finalization_id"]) is finalize
    assert m.Finalization.objects.count() == int(finalize) and m.Task.objects.count() == 1
    assert a.call("GET", a.c + "/protected-ranges")["items"][0]["paragraph_id"] == last
    assert m.WritingDelta.objects.get(revision_id=draft["revision_id"]).ai_accepted == 7
    assert not m.Fact.objects.exists() and not tick()


def test_selection_bounds_locks_and_late_changes(model):
    a = model
    d, params = prepare(a)
    for changes in (
        {"selection": [0, 300]},
        {"selection": [5, 5]},
        {"excluded_ids": [d["content_json"][1]["id"]]},
        {"locked_paragraphs": [d["content_json"][1]["id"]]},
    ):
        a.call("POST", a.b + "/tasks", params | changes, 422)
    assert not a.calls and not m.Task.objects.exists()
    candidate = generate(a, params)[0]
    item = {"suggestion_id": candidate["id"]}
    body = {"base_revision_id": d["revision_id"], "target": [5, 7], "parts": [item]}
    url = a.c + "/suggestions/merge"
    a.call(
        "POST",
        a.b + "/suggestions/" + candidate["id"] + "/apply",
        {"mode": "replace"},
        409,
        etag=d["etag"],
    )
    a.call("POST", url, body | {"parts": [item, item | {"start": 500}]}, 422, etag=d["etag"])
    a.call(
        "POST",
        a.c + "/protected-ranges",
        {
            "revision_id": d["revision_id"],
            "paragraph_id": d["content_json"][1]["id"],
            "range_start": 0,
            "range_end": 1,
        },
        etag=d["etag"],
    )
    a.call("POST", url, body, 409, etag=d["etag"])
    assert a.call("GET", a.c + "/draft") == d and m.Suggestion.objects.get().status == "pending"


def test_workflow_selection_and_revoked_merge(model):
    a = model
    d, params = prepare(a)
    workflow = a.call(
        "POST",
        "/workflows",
        {"title": "改写", "definition": {"nodes": [{"id": "write", "type": "write_candidate"}]}},
    )
    candidate = generate(a, params | {"workflow_version_id": workflow["id"]})[0]
    assert json.loads(a.calls[0])["draft"] == "旧句" and "保留" not in a.calls[0]
    assert "选区" in json.loads(a.calls[0])["output_scope"]
    body = {
        "base_revision_id": d["revision_id"],
        "target": [5, 7],
        "parts": [{"suggestion_id": candidate["id"]}],
    }
    other = a.call("POST", a.b + "/chapters", {"title": "另章"}, 201)["id"]
    chapter = a.b + "/chapters/" + other
    alt = a.call("GET", chapter + "/draft")
    a.call(
        "POST",
        chapter + "/suggestions/merge",
        body | {"base_revision_id": alt["revision_id"], "target": None},
        404,
        etag=alt["etag"],
    )
    a.call("PATCH", a.p, {"external_allowed": False})
    a.call("POST", a.c + "/suggestions/merge", body, 409, etag=d["etag"])
    assert a.call("GET", a.c + "/draft") == d and not m.Finalization.objects.exists()


@pytest.mark.parametrize("full", [False, True])
def test_finalize_merged_candidate_extracts_once(model, full):
    a = model
    a.call(
        "PUT",
        a.p + "/memory-policy",
        {"mode": "automatic", "extract_after_final": True, "model_profile_id": a.profile},
    )
    d, params = prepare(a)
    candidate = generate(a, params)[0]
    body = {
        "base_revision_id": d["revision_id"],
        "target": [5, 7],
        "parts": [{"suggestion_id": candidate["id"]}],
        "finalize": True,
    }
    path = a.c + "/suggestions/merge"
    a.call("POST", path, body | {"finalize": 1}, 422, etag=d["etag"])
    waiting = 20 if full else 0
    for _ in range(waiting):
        a.call("POST", a.b + "/tasks", params, 202)
    result = a.call("POST", path, body, key="approve", etag=d["etag"])
    assert result == a.call("POST", path, body, key="approve", etag=d["etag"])
    task = m.Task.objects.get(kind="extract")
    assert str(task.id) == result["extraction_task_id"]
    assert str(task.base_revision) == result["draft"]["revision_id"]
    assert m.Task.objects.count() == 2 + waiting and m.Finalization.objects.count() == 1
    if full:
        assert result["extraction_error"] == task.queue_reason == "author_queue_limit"
        assert task.status == "failed" and not m.Outbox.objects.filter(task_id=task.id).exists()
    else:
        assert task.status == "queued" and not result.get("extraction_error")
