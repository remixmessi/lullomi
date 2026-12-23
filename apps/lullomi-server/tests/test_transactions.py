from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from django.db import connections

from common.db import SYSTEM, Problem, actor, add, branch
from domains import models as m
from domains import services as s


@pytest.mark.django_db(transaction=True)
def test_concurrent_save():
    with actor(SYSTEM):
        a = add(m.Account, username="race", display_name="race")
    with actor(a.id):
        p, b = s.create_project(a.id, "稿件")
        ch, h = s.create_chapter(b, "chapter")
    barrier = Barrier(2)

    def writer(text):
        try:
            barrier.wait(timeout=5)
            with actor(a.id):
                current = branch(a.id, p.id, b.id, True)
                locked = s.head(current, ch.id, True)
                s.match(locked, s.etag(h))
                s.save(current, locked, text)
            return 200
        except Problem as exc:
            return exc.status
        finally:
            connections.close_all()

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(writer, ["甲", "乙"])) == [200, 412]
    assert m.Revision.objects.count() == 2 and m.WritingDelta.objects.count() == 1


@pytest.mark.django_db(transaction=True)
def test_parallel_retry(model, monkeypatch):
    import json

    from adapters import provider
    from worker.engine import tick

    a = model
    barrier = Barrier(2)
    calls = []

    def complete(conn, profile, prompt, delta):
        name = json.loads(prompt)["node"]
        calls.append(name)
        if name in ["reader", "critic"] and len(calls) <= 3:
            barrier.wait(timeout=5)
        if name == "critic" and calls.count(name) == 1:
            raise Problem(502, "provider_error")
        delta(name)
        return name, {}

    monkeypatch.setattr(provider, "complete", complete)
    graph = {
        "nodes": [
            {"id": "write", "type": "write_candidate"},
            {"id": "reader", "type": "review"},
            {"id": "critic", "type": "review"},
        ],
        "edges": [["write", "reader"], ["write", "critic"]],
    }
    flow = a.call("POST", "/workflows", {"title": "并行", "definition": graph})
    t = a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": flow["id"]}, 202)
    path = a.b + "/tasks/" + t["id"]
    tick()
    assert a.call("GET", path)["status"] == "failed"
    a.call("POST", path + "/actions", {"action": "retry_node", "expected_generation": 1})
    tick()
    assert (
        a.call("GET", path)["status"] == "completed"
        and calls.count("reader") == calls.count("write") == 1
        and calls.count("critic") == 2
    )
    assert m.ReviewIssue.objects.count() == 2 and m.ModelCall.objects.count() == 4


@pytest.mark.django_db(transaction=True)
def test_global_worker_capacity(model):
    from datetime import timedelta

    from django.utils.timezone import now

    from common.db import change, one
    from worker import engine

    a = model
    with actor(SYSTEM):
        change(one(m.SitePolicy), worker_limit=2)
    for i in range(4):
        a.call("POST", a.b + "/tasks", a.payload | {"instruction": str(i)}, 202)
    barrier = Barrier(4)

    def compete(index):
        try:
            barrier.wait(timeout=5)
            return engine.claim()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(4) as pool:
        claimed = [n for n in pool.map(compete, range(4)) if n]
    assert len(claimed) == 2 and len({n.task_id for n in claimed}) == 2
    assert m.Outbox.objects.filter(processed_at=None).count() == 2
    assert not engine.claim()
    assert m.Task.objects.filter(status="queued", queue_reason="worker_limit").exists()
    with actor(SYSTEM):
        change(claimed[0], lease_until=now() - timedelta(seconds=5))
    third = engine.claim()
    assert third and m.Task.objects.get(pk=claimed[0].task_id).status == "uncertain"
    engine.execute(third)
    engine.execute(claimed[1])
    assert engine.tick() and not engine.tick() and len(a.calls) == 3
    assert not m.Outbox.objects.filter(processed_at=None).exists()


@pytest.mark.django_db(transaction=True)
def test_persistent_worker_parallelism(model, monkeypatch):
    from threading import Event

    from adapters import provider
    from common.db import change, one
    from domains.management.commands.worker import serve

    stop = Event()
    barrier = Barrier(2, action=stop.set)
    with actor(SYSTEM):
        change(one(m.SitePolicy), worker_limit=2)
    for i in range(2):
        model.call("POST", model.b + "/tasks", model.payload | {"instruction": str(i)}, 202)

    def complete(conn, profile, prompt, delta):
        try:
            barrier.wait(timeout=4)
            return "双任务", {}
        finally:
            stop.set()

    monkeypatch.setattr(provider, "complete", complete)
    serve(stop)
    assert m.Task.objects.filter(status="completed").count() == 2
    assert m.ModelCall.objects.count() == 2


@pytest.mark.django_db(transaction=True)
def test_concurrent_asset_grant_and_delete_leave_no_active_grant(author):
    from types import SimpleNamespace
    from uuid import UUID

    from domains.resources import Grant, grant, resource_delete

    a = author
    asset = a.call("POST", "/resources", {"title": "灯火", "body": "港口"})
    pk = UUID(asset["id"])
    request = SimpleNamespace(user=SimpleNamespace(id=UUID(a.id)), headers={})
    project = Grant(project_id=a.p.split("/")[-1])
    barrier = Barrier(2)

    def submit(allow):
        try:
            barrier.wait(timeout=5)
            if allow:
                grant(request, pk, project)
            else:
                resource_delete(request, pk)
            return 200
        except Problem as exc:
            return exc.status
        finally:
            connections.close_all()

    with ThreadPoolExecutor(2) as pool:
        allowed, removed = pool.map(submit, [True, False])
    assert removed == 200 and allowed in (200, 404)
    path = "/resources/" + str(pk)
    a.call("POST", path + "/restore")
    a.call("POST", path + "/enable")
    assert not m.ResourceGrant.objects.filter(asset_id=pk, revoked_at=None).exists()
    assert not a.call("GET", "/resources?project_id=" + str(project.project_id))["items"]
