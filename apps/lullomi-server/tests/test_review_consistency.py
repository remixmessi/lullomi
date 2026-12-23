"""同版定稿、失去租约和延迟回执的回归。"""

import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event
from uuid import uuid4

import pytest
from django.db import connections
from django.utils.timezone import now

from adapters import provider
from common.db import SYSTEM, actor, change
from domains import models as m
from tests.test_acceptance import save
from worker import engine


@pytest.mark.parametrize("stage", ["queue", "claimed", "return", "legacy"])
def test_finalization_identity(model, monkeypatch, stage):
    a = model
    a.call(
        "PUT",
        a.p + "/memory-policy",
        {"mode": "automatic", "extract_after_final": True, "model_profile_id": a.profile},
    )
    save(a, a.c, "潮声")
    path = a.c + "/finalizations"

    def approve():
        d = a.call("GET", a.c + "/draft")
        return a.call("POST", path, {"revision_id": d["revision_id"]}, etag=d["etag"])

    old = approve()

    def replace():
        a.call("POST", path + "/" + old["finalization_id"] + "/revoke", {}, etag=old["etag"])
        new = approve()
        assert (
            old["revision_id"] == new["revision_id"]
            and old["finalization_id"] != new["finalization_id"]
        )

    calls = []

    def complete(*args):
        calls.append(1)
        if stage == "return" and len(calls) == 1:
            replace()
        return json.dumps(
            [{"body": "潮声", "quote": "潮声", "importance": "ordinary", "conflict": False}]
        ), {}

    monkeypatch.setattr(provider, "complete", complete)
    if stage == "legacy":
        task = m.Task.objects.get()
        task.input_refs.pop("finalization_id", None)
        with actor(SYSTEM):
            change(task, input_refs=task.input_refs)
    node = engine.claim() if stage == "claimed" else None
    if stage not in ("return", "legacy"):
        replace()
    if node:
        engine.run_claimed(node)
    else:
        engine.tick()
    assert m.Task.objects.get(pk=old["extraction_task_id"]).status == "stale"
    assert len(calls) == int(stage == "return") and not m.Fact.objects.exists()
    if stage != "legacy":
        assert engine.tick()
        assert m.Fact.objects.get().status == "accepted"
        assert len(calls) == 1 + int(stage == "return")


def analysis(a):
    save(a, a.c, "潮声")
    result = a.call("POST", a.b + "/analysis", {"scope": "all", "model_profile_id": a.profile}, 202)
    return a.b + "/tasks/" + result["task_id"] + "/actions"


@pytest.mark.django_db(transaction=True)
def test_old_worker_after_new_completion(model, monkeypatch):
    path = analysis(model)
    returned, resume = Event(), Event()
    invoke = engine.invoke
    monkeypatch.setattr(provider, "complete", lambda *args: ("[]", {}))

    def delayed(node, *args, **kwargs):
        output = invoke(node, *args, **kwargs)
        if node.generation == 1:
            returned.set()
            assert resume.wait(15)
        return output

    monkeypatch.setattr(engine, "invoke", delayed)

    def work():
        try:
            return engine.tick()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(work)
        try:
            assert returned.wait(10)
            for action in ("pause", "resume"):
                model.call("POST", path, {"action": action, "expected_generation": 1})
            assert pool.submit(work).result(timeout=10)
            item = m.AnalysisItem.objects.get()
            assert item.status == "completed"
        finally:
            resume.set()
        assert first.result(timeout=10)
    assert m.Task.objects.get().status == "completed"
    assert m.AnalysisItem.objects.filter(
        status="completed", lock_version=item.lock_version
    ).exists()
    assert m.DerivedRecord.objects.filter(kind="analysis_chapter").count() == 1


@pytest.mark.parametrize("stage", ["expired", "reassigned", "edited", "active"])
def test_analysis_failure_ownership(model, monkeypatch, stage):
    analysis(model)

    def fail(*args):
        with actor(SYSTEM):
            if stage == "expired":
                m.NodeRun.objects.update(lease_until=now() - timedelta(seconds=1))
            elif stage == "reassigned":
                m.NodeRun.objects.update(lease_owner=uuid4().hex)
            elif stage == "edited":
                m.AnalysisItem.objects.update(status="queued")
        return "bad json", {}

    monkeypatch.setattr(provider, "complete", fail)
    assert engine.tick()
    assert m.AnalysisItem.objects.get().status == ("failed" if stage == "active" else "queued")
    if stage in ("expired", "reassigned"):
        assert m.Task.objects.get().status == m.NodeRun.objects.get().status == "running"


def test_first_manual_words_only_once(author):
    a = author
    body = {"title": "新章", "client_chapter_id": str(uuid4()), "initial_text": "潮 声\n" * 250}
    for key in ("initial", "initial", "mapped"):
        a.call("POST", a.b + "/chapters", body, 201, key=key)
    assert m.WritingDelta.objects.get().manual_added == 500
    assert a.call("GET", a.p + "/statistics")["today_delta"] == {
        "manual": 500,
        "ai": 0,
        "removed": 0,
    }


def test_structure_preserves_statistics(author):
    a = author
    save(a, a.c, "风平浪静")
    path = a.b + "/chapter-operations/"

    def apply(body):
        plan = a.call("POST", path + "preview", body)
        result = a.call("POST", path + plan["id"] + "/commit", {"preview": plan["preview"]})
        assert a.call("GET", a.p + "/statistics")["today_delta"] == {
            "manual": 4,
            "ai": 0,
            "removed": 0,
        }
        return result["operation_id"]

    apply({"kind": "split", "chapter_ids": [a.ch], "offset": 2, "title": "下"})
    op = apply(
        {
            "kind": "merge",
            "chapter_ids": [c["id"] for c in a.call("GET", a.b + "/chapters")["items"]],
        }
    )
    a.call("POST", path + op + "/undo", {})
    assert a.call("GET", a.p + "/statistics")["today_delta"] == {"manual": 4, "ai": 0, "removed": 0}
