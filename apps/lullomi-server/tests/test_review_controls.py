"""合成账号、独立连接和真实 HTTP 中间件的审核回归。"""

import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier, Event
from unittest.mock import Mock

import pytest
from django.db import OperationalError, connection, connections
from django.test import Client
from django.utils.timezone import now

from common.db import SYSTEM, actor, change, one
from domains import accounts
from domains import models as m
from tests.conftest import Author
from worker import engine


def auth(action, name, ip="192.0.2.7"):
    return Client().post(
        f"/api/v1/auth/{action}",
        {"username": name, "password": "synthetic-password"},
        content_type="application/json",
        REMOTE_ADDR=ip,
    )


@pytest.mark.django_db
def test_independent_auth_windows(monkeypatch):
    stamp = now()
    monkeypatch.setattr(accounts, "now", lambda: stamp)
    for index in range(5):
        assert auth("register", f"author{index}").status_code == 201
    stamp += timedelta(minutes=16)
    assert auth("login", "unknown").status_code == 401
    with monkeypatch.context() as patch:
        patch.setattr(accounts, "make_password", Mock(side_effect=AssertionError))
        response = auth("register", "author5")
        assert response.status_code == 429 and response.json()["code"] == "rate_limited"
        assert (
            response.json()["retryable"]
            and not m.Account.objects.filter(username="author5").exists()
        )
    stamp += timedelta(minutes=44)
    assert auth("register", "author5").status_code == 201
    assert not m.RateLimitBucket.objects.exclude(updated_by=SYSTEM).exists()
    assert all(
        "author" not in key and "192.0" not in key
        for key in m.RateLimitBucket.objects.values_list("key", flat=True)
    )


@pytest.mark.django_db
def test_account_and_address_limits(settings, monkeypatch):
    settings.LOGIN_LIMIT = settings.REGISTER_LIMIT = 1
    stamp = now()
    monkeypatch.setattr(accounts, "now", lambda: stamp)
    assert auth("register", "fixture").status_code == 201
    assert auth("register", "FIXTURE", "192.0.2.8").status_code == 429
    with actor(SYSTEM):
        change(one(m.Account, username="fixture"), email="test@example.invalid")
    authenticate = Mock(return_value=None)
    monkeypatch.setattr(accounts, "authenticate", authenticate)
    assert auth("login", " Fixture ").status_code == 401
    assert auth("login", "other").status_code == 429
    assert auth("login", "TEST@example.invalid", "192.0.2.8").status_code == 429
    assert authenticate.call_count == 1
    stamp += timedelta(minutes=15)
    assert auth("login", "fixture").status_code == 401
    assert authenticate.call_count == 2


@pytest.mark.django_db(transaction=True)
def test_auth_parallel_bucket(settings):
    settings.REGISTER_LIMIT = 2
    barrier = Barrier(5)

    def register(i):
        try:
            barrier.wait(timeout=5)
            return auth("register", f"parallel{i}").status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(5) as pool:
        assert sorted(pool.map(register, range(5))) == [201, 201, 429, 429, 429]
    assert m.Account.objects.filter(account_kind="author").count() == 2
    assert m.RateLimitBucket.objects.count() == 3


def test_quota_replay_and_resume(model):
    a = model
    path = a.b + "/tasks"
    first = a.call("POST", path, a.payload, 202, key="original")
    action = path + "/" + first["id"] + "/actions"
    a.call("POST", action, {"action": "pause", "expected_generation": 1})
    for i in range(20):
        a.call("POST", path, a.payload, 202, key=f"new-{i}")
    assert a.call("POST", path, a.payload, 202, key="original") == first
    tables = (m.Task, m.TaskEvent, m.Outbox, m.IdempotencyRecord)
    counts = [table.objects.count() for table in tables]
    for url, body in [(path, a.payload), (action, {"action": "resume", "expected_generation": 1})]:
        error = a.call("POST", url, body, 429, key="retry")
        assert error["code"] == "author_queue_limit" and error["retryable"]
    assert [table.objects.count() for table in tables] == counts
    assert m.Task.objects.get(pk=first["id"]).status == "paused"
    assert engine.claim()
    assert a.call("POST", action, body, key="retry")["generation"] == 2


def test_worker_rotation_and_author_limit(model, settings):
    a = model
    b = Author("second").book()
    profile = b.call(
        "POST",
        "/connections",
        {"name": "demo", "endpoint": settings.MODEL_ENDPOINTS[0], "model_name": "demo"},
        201,
    )
    b.call("PATCH", b.p, {"external_allowed": True})
    b.payload = a.payload | {
        "model_profile_id": profile["model_profile_id"],
        "chapter_id": b.ch,
        "base_revision_id": b.call("GET", b.c + "/draft")["revision_id"],
    }
    with actor(SYSTEM):
        change(one(m.SitePolicy), worker_limit=1)
    for _ in range(4):
        a.call("POST", a.b + "/tasks", a.payload, 202)
    b.call("POST", b.b + "/tasks", b.payload, 202)
    first = engine.claim()
    assert str(first.owner_id) == a.id and not engine.claim()
    engine.execute(first)
    assert str(engine.claim().owner_id) == b.id
    with actor(SYSTEM):
        change(one(m.SitePolicy), worker_limit=5)
    assert engine.claim() and engine.claim() and not engine.claim()
    assert one(m.Task, status="queued").queue_reason == "author_worker_limit"
    b.call("POST", b.b + "/tasks", b.payload, 202)
    assert str(engine.claim().owner_id) == b.id


def test_log_redaction_and_frame_headers(client, monkeypatch, caplog):
    from config import urls

    marker = "synthetic-private-text"
    client.raise_request_exception = False
    for logger in ("django.request", "django.db.backends", "lullomi.http"):
        monkeypatch.setattr(logging.getLogger(logger), "propagate", True)
    caplog.set_level(logging.INFO)
    assert client.get("/api/v1/health/live")["X-Frame-Options"] == "DENY"

    def fail(*args, **kwargs):
        logging.getLogger("django.db.backends").error("SQL %s", marker)
        raise OperationalError(marker)

    monkeypatch.setattr(urls, "active", fail)
    response = client.get("/api/v1/health/ready", {"q": marker})
    assert response.status_code == 503 and response["X-Frame-Options"] == "DENY"
    assert "OperationalError" in caplog.text and response["X-Request-ID"] in caplog.text
    assert any(
        r.name == "django.db.backends" and response["X-Request-ID"] in r.getMessage()
        for r in caplog.records
    )
    monkeypatch.setattr(urls, "active", Mock(side_effect=RuntimeError(marker)))
    response = client.get("/api/v1/health/ready", HTTP_COOKIE=marker)
    assert response.status_code == 500 and response["X-Frame-Options"] == "DENY"
    assert response["X-Request-ID"] in caplog.text and "RuntimeError" in caplog.text
    assert "status=500" in caplog.text and "duration_ms=" in caplog.text
    assert marker not in caplog.text


def test_auth_source_only_from_configured_peer(settings, rf):
    req = rf.get("/", REMOTE_ADDR="192.0.2.1", HTTP_X_REAL_IP="198.51.100.1")
    settings.REAL_IP_PROXIES = set()
    assert accounts.auth_source(req) == "192.0.2.1"
    settings.REAL_IP_PROXIES = {"192.0.2.1"}
    assert accounts.auth_source(req) == "198.51.100.1"
    req.META["HTTP_X_REAL_IP"] = "2001:db8:0::1"
    assert accounts.auth_source(req) == "2001:db8::1"
    req.META["HTTP_X_REAL_IP"] = "198.51.100.1, 203.0.113.1"
    assert accounts.auth_source(req) == "192.0.2.1"
    del req.META["HTTP_X_REAL_IP"]
    assert accounts.auth_source(req) == "192.0.2.1"


def test_eight_running_refreshes_ninth_before_release(model, settings):
    with actor(SYSTEM):
        change(one(m.SitePolicy), worker_limit=8)
    running = []
    for index in range(4):
        a = model if not index else Author(f"author{index}").book()
        if index:
            profile = a.call(
                "POST",
                "/connections",
                {"name": "fixture", "endpoint": settings.MODEL_ENDPOINTS[0], "model_name": "demo"},
                201,
            )
            a.call("PATCH", a.p, {"external_allowed": True})
            a.payload = model.payload | {
                "model_profile_id": profile["model_profile_id"],
                "chapter_id": a.ch,
                "base_revision_id": a.call("GET", a.c + "/draft")["revision_id"],
            }
        for _ in range(2):
            a.call("POST", a.b + "/tasks", a.payload, 202)
            running.append(engine.claim())
    assert all(running)
    ninth = model.call("POST", model.b + "/tasks", model.payload, 202)["id"]
    for _ in range(2):
        assert not engine.claim(can_start=False)
    assert one(m.Task, pk=ninth, status="queued").queue_reason == "worker_limit"
    assert m.NodeRun.objects.count() == 8 and one(m.Outbox, task_id=ninth).processed_at is None
    engine.execute(running[0])
    assert not engine.claim(can_start=False)
    assert str(engine.claim().task_id) == ninth


@pytest.mark.parametrize("after", ["retry", "revoke", "replace", "forbid"])
def test_full_queue_finalization_and_independent_retry(model, monkeypatch, after):
    from adapters import provider

    a = model
    a.call(
        "PUT",
        a.p + "/memory-policy",
        {
            "mode": "automatic",
            "extract_after_final": True,
            "model_profile_id": a.profile,
        },
    )
    draft = a.call("GET", a.c + "/draft")
    draft = a.call("PUT", a.c + "/draft", {"plain_text": "潮声"}, etag=draft["etag"])
    tasks = a.b + "/tasks"
    payload = a.payload | {"base_revision_id": draft["revision_id"]}
    waiting = [a.call("POST", tasks, payload, 202)["id"] for _ in range(20)]
    path = a.c + "/finalizations"
    body = {"revision_id": draft["revision_id"]}

    def approve(key):
        return a.call("POST", path, body, key=key, etag=draft["etag"])

    receipt = approve("approve")
    assert receipt == approve("approve") == approve("other")
    assert receipt["extraction_error"] == "author_queue_limit"
    tid = receipt["extraction_task_id"]
    assert a.call("GET", a.c + "/draft")["final_id"] == draft["revision_id"]
    assert m.Finalization.objects.count() == m.Task.objects.filter(kind="extract").count() == 1
    assert m.Task.objects.filter(status="queued").count() == 20
    assert one(m.AnalysisItem, task_id=tid).status == "failed"
    assert one(m.TaskEvent, task_id=tid).kind == "failed"
    assert m.Notification.objects.filter(task_id=tid).count() == 1
    url = tasks + "/" + tid
    detail = a.call("GET", url)
    assert (
        detail["queue_reason"] == "author_queue_limit" and "retry_node" in detail["allowed_actions"]
    )

    def retry(status):
        return a.call(
            "POST",
            url + "/actions",
            {"action": "retry_node", "expected_generation": 1},
            status,
            key="recover",
        )

    assert retry(429)["code"] == "author_queue_limit"
    assert not m.Outbox.objects.filter(task_id=tid).exists() and not a.calls
    a.call(
        "POST",
        tasks + "/" + waiting[0] + "/actions",
        {"action": "cancel", "expected_generation": 1},
    )
    if after == "revoke":
        a.call(
            "POST", path + "/" + receipt["finalization_id"] + "/revoke", {}, etag=receipt["etag"]
        )
        assert retry(409)["code"] == "stale_revision"
    elif after == "replace":
        new = a.call("PUT", a.c + "/draft", {"plain_text": "晚潮"}, etag=receipt["etag"])
        a.call("POST", path, {"revision_id": new["revision_id"]}, etag=new["etag"])
        assert retry(409)["code"] == "stale_revision"
    elif after == "forbid":
        a.call("PATCH", a.p, {"external_allowed": False})
        assert retry(403)["code"] == "external_forbidden"
    else:
        queued = retry(200)
        assert queued == retry(200) and queued["generation"] == 2 and queued["status"] == "queued"
        assert approve("approve") == receipt and approve("current")["extraction_task_id"] == tid
        assert m.Outbox.objects.filter(task_id=tid).count() == 1
        assert m.Task.objects.filter(status="queued").count() == 20
        with actor(SYSTEM):
            for other in m.Task.objects.filter(kind="write", status="queued"):
                engine.mark(other, "cancelled")
        complete = Mock(return_value=("[]", {}))
        monkeypatch.setattr(provider, "complete", complete)
        assert engine.tick() and one(m.Task, id=tid).status == "completed"
        complete.assert_called_once()
        assert one(m.AnalysisItem, task_id=tid).status == "completed"
        return
    assert not m.Outbox.objects.filter(task_id=tid).exists() and not a.calls


@pytest.mark.django_db(transaction=True)
def test_disable_during_resume_locks_author_before_task(model, monkeypatch):
    a = model
    admin = Author("manager")
    with actor(SYSTEM):
        change(one(m.Account, pk=admin.id), is_staff=True)
    tid = a.call("POST", a.b + "/tasks", a.payload, 202)["id"]
    url = a.b + "/tasks/" + tid + "/actions"
    a.call("POST", url, {"action": "pause", "expected_generation": 1})
    held, resume_waiting = Event(), Event()
    original = accounts.change

    def after_lock(row, **updates):
        if isinstance(row, m.Account) and str(row.id) == a.id:
            held.set()
            assert resume_waiting.wait(8)
        return original(row, **updates)

    def disable():
        try:
            return admin.call("PATCH", "/admin/authors/" + a.id, {"enabled": False})
        finally:
            connections.close_all()

    def observe(execute, sql, params, many, context):
        if '"account"' in sql and "FOR NO KEY UPDATE" in sql:
            resume_waiting.set()
        return execute(sql, params, many, context)

    monkeypatch.setattr(accounts, "change", after_lock)
    with ThreadPoolExecutor(1) as pool:
        disabling = pool.submit(disable)
        assert held.wait(8)
        with connection.execute_wrapper(observe):
            result = a.call("POST", url, {"action": "resume", "expected_generation": 1}, 401)
        assert result["code"] == "session_expired" and not disabling.result()["is_enabled"]
    assert one(m.Task, id=tid).status == "cancelled"
    assert not m.Outbox.objects.filter(task_id=tid, processed_at=None).exists()
