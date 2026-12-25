"""专项复审的离线用例，使用合成响应和内存替身。"""

import json
from contextlib import nullcontext
from decimal import Decimal
from types import SimpleNamespace as Obj
from unittest.mock import Mock
from uuid import uuid4

import httpx
import pytest

from adapters import provider
from common.db import Problem
from domains import automation, connections, memory, studies, tasks
from domains import models as m
from domains.management.commands import worker
from tests.test_provider import model_connection
from worker import engine


@pytest.mark.parametrize("protocol", ["openai_compatible", "opencode_go"])
@pytest.mark.parametrize(
    "outcome", ["truncated", "empty", "interrupted", "rejected", "null_message"]
)
def test_failed_call_metering(monkeypatch, settings, protocol, outcome):
    conn, profile = model_connection(settings, protocol)
    profile.id = uuid4()
    profile.input_price = profile.output_price = profile.currency = None
    usage = {"prompt_tokens": 120, "completion_tokens": 30, "cost": 0.015, "currency": "USD"}
    calls = []

    def reply(req):
        calls.append(req)
        if outcome == "rejected":
            return httpx.Response(422, json={"error": {"message": "fixture"}, "usage": usage})
        if outcome == "interrupted":
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text="data: " + json.dumps({"usage": usage, "choices": []}),
            )
        msg = {"tool_calls": [{"id": "cut"}]} if outcome == "truncated" else {"content": ""}
        choice = {"finish_reason": "length", "message": msg}
        if outcome == "null_message":
            choice = {"finish_reason": "stop", "message": None}
        return httpx.Response(200, json={"choices": [choice], "usage": usage})

    client = httpx.Client
    monkeypatch.setattr(
        provider.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(reply), **kw)
    )
    task = Obj(
        id=uuid4(),
        owner_id=uuid4(),
        status="running",
        generation=1,
        input_refs={"model_profile_id": profile.id},
    )
    node = Obj(id=uuid4(), task_id=task.id, generation=1)
    monkeypatch.setattr(engine, "actor", lambda _: nullcontext())
    monkeypatch.setattr(engine, "leased_task", lambda _: task)
    monkeypatch.setattr(engine, "validate", lambda _: None)
    monkeypatch.setattr(engine, "locked_task", lambda _: task)
    monkeypatch.setattr(engine, "profile", lambda *_: (conn, profile))
    recorded = Obj()
    monkeypatch.setattr(engine, "add", lambda cls, **kw: vars(recorded).update(kw) or recorded)
    monkeypatch.setattr(engine, "change", lambda row, **kw: vars(row).update(kw))
    monkeypatch.setattr(engine, "event", Mock())
    with pytest.raises(EOFError if outcome == "interrupted" else Problem) as caught:
        engine.invoke(node, "fixture")
    if outcome != "interrupted":
        assert (
            caught.value.code
            == {
                "truncated": "incomplete_response",
                "empty": "empty_response",
                "rejected": "model_error",
                "null_message": "invalid_response",
            }[outcome]
        )
    assert len(calls) == 1
    assert recorded.status == ("uncertain" if outcome == "interrupted" else "failed")
    assert (recorded.input_tokens, recorded.output_tokens) == (120, 30)
    assert (recorded.amount, recorded.currency, recorded.basis) == (
        Decimal("0.015"),
        "USD",
        "provider",
    )
    engine.event.assert_called_once_with(
        task,
        "usage",
        {
            "call_id": recorded.call_id,
            "input_tokens": 120,
            "output_tokens": 30,
            "amount": Decimal("0.015"),
            "currency": "USD",
            "basis": "provider",
        },
    )


@pytest.mark.parametrize(
    "protocol,case,code,status",
    [
        ("openai_compatible", "truncated", "incomplete_response", "failed"),
        ("openai_compatible", "null_message", "invalid_response", "failed"),
        ("opencode_go", "null_message", "invalid_response", "failed"),
        ("openai_compatible", "no_usage", "invalid_response", "failed"),
        ("openai_responses", "malformed_output", "model_error", "uncertain"),
        ("anthropic_messages", "interrupted", "model_error", "uncertain"),
    ],
)
def test_failed_connection_receipt(monkeypatch, settings, protocol, case, code, status):
    conn, profile = model_connection(settings, protocol)
    conn.endpoint_version = 2
    profile.id, profile.lock_version = uuid4(), 1
    profile.input_price = profile.output_price = profile.currency = None
    request = Obj(user=Obj(id=uuid4()), path="/test", headers={"Idempotency-Key": "probe"})
    row = Obj()
    monkeypatch.setattr(connections, "actor", lambda _: nullcontext())
    monkeypatch.setattr(connections, "permission", lambda _: None)
    monkeypatch.setattr(connections, "profile", lambda *_: (conn, profile))
    monkeypatch.setattr(
        connections, "one", lambda cls, **kw: profile if cls == m.ModelProfile else row
    )
    monkeypatch.setattr(connections, "change", lambda row, **kw: vars(row).update(kw))

    def replay(req, data, perform):
        if hasattr(row, "result_ref"):
            return json.loads(row.result_ref)
        pending = perform()
        row.result_ref = connections.encode(pending)
        return pending

    monkeypatch.setattr(connections, "replay", replay)
    price = {"cost": 0.015, "currency": "USD"}
    tokens = {"prompt_tokens": 120, "completion_tokens": 30}

    def reply(req):
        if case == "interrupted":
            event = {
                "type": "message_delta",
                "usage": {"input_tokens": 120, "output_tokens": 30} | price,
            }
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text="data: " + json.dumps(event),
            )
        if case == "malformed_output":
            usage = {"input_tokens": 120, "output_tokens": 30} | price
            return httpx.Response(200, json={"output": [None], "usage": usage})
        if case == "truncated":
            choice = {"message": {"tool_calls": [{"id": "cut"}]}, "finish_reason": "length"}
            return httpx.Response(200, json={"choices": [choice], "usage": tokens})
        choice = {"message": None, "finish_reason": "stop"}
        if case == "no_usage":
            return httpx.Response(200, json={"choices": [choice]})
        return httpx.Response(200, json={"choices": [choice], "usage": tokens | price})

    serve = Mock(side_effect=reply)
    client = httpx.Client
    monkeypatch.setattr(
        provider.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(serve), **kw)
    )
    connection_id = uuid4()
    for _ in range(2):
        with pytest.raises(Problem) as caught:
            connections.test_connection(request, connection_id)
        assert (caught.value.status, caught.value.code) == (502, code)
    serve.assert_called_once()
    receipt = json.loads(row.result_ref)
    assert receipt["status"] == status
    expected_tokens = (None, None) if case == "no_usage" else (120, 30)
    assert (receipt["input_tokens"], receipt["output_tokens"]) == expected_tokens
    if case in ("truncated", "no_usage"):
        assert receipt["basis"] == "unknown" and receipt["amount"] is None
    else:
        assert (receipt["basis"], receipt["currency"]) == ("provider", "USD")
        assert Decimal(receipt["amount"]) == Decimal("0.015")


def test_full_pool_still_polls_without_leasing(monkeypatch):
    pool = Mock()
    pool.submit.side_effect = lambda *_: Mock(**{"done.return_value": False})
    monkeypatch.setattr(worker, "ThreadPoolExecutor", lambda **kw: nullcontext(pool))
    monkeypatch.setattr(worker, "close_old_connections", lambda: None)
    stop = Mock()
    stop.is_set.return_value = False
    stop.wait.side_effect = lambda _: setattr(stop.is_set, "return_value", True)
    polls = []

    def poll(*, can_start=True):
        polls.append(can_start)
        assert len(polls) <= 9
        return object() if can_start else None

    monkeypatch.setattr(worker, "claim", poll)
    worker.serve(stop)
    assert polls == [True] * 8 + [False]
    assert sum(c.args[0] is worker.process for c in pool.submit.call_args_list) == 8


@pytest.mark.parametrize("running,reason", [(8, "worker_limit"), (6, "waiting_for_worker")])
def test_refresh_never_claims_a_free_slot(monkeypatch, running, reason):
    task = Obj(owner_id=uuid4(), status="queued", generation=1, queue_reason="waiting_for_worker")
    job = Obj(task_id=uuid4(), event_key="fixture:1:1", attempt=0)
    rows = {cls: Mock() for cls in (m.SitePolicy, m.NodeRun, m.Task, m.TaskEvent, m.Outbox)}
    rows[m.SitePolicy].select_for_update().get.return_value.worker_limit = 8
    rows[m.NodeRun].order_by.return_value = []
    rows[m.Task].values_list().annotate.return_value = [(uuid4(), 2) for _ in range(running // 2)]
    rows[m.TaskEvent].order_by().values.return_value = m.TaskEvent.objects.values("created_at")
    rows[m.Outbox].select_for_update().order_by().first.return_value = job
    monkeypatch.setattr(engine, "active", lambda cls, **kw: rows[cls])
    monkeypatch.setattr(engine, "actor", lambda _: nullcontext())
    monkeypatch.setattr(engine, "locked_task", lambda _: task)
    monkeypatch.setattr(engine, "change", lambda row, **kw: vars(row).update(kw))
    monkeypatch.setattr(engine, "add", Mock(side_effect=AssertionError))
    assert engine.claim(can_start=False) is None
    assert task.status == "queued" and task.queue_reason == reason and job.attempt == 0


@pytest.mark.parametrize("study", [False, True])
def test_task_control_locks_author_first(monkeypatch, study):
    uid, task_id = uuid4(), uuid4()
    req = Obj(user=Obj(id=uid))
    body = tasks.Action(action="resume", expected_generation=1)
    order = []
    task = Obj(id=task_id, owner_id=uid, generation=1, status="paused")

    def active(cls, **kw):
        order.append(cls)
        qs = Mock()
        qs.count.return_value = 0
        return qs

    for module in (tasks, studies):
        monkeypatch.setattr(module, "actor", lambda _: nullcontext())
        monkeypatch.setattr(module, "replay", lambda req, data, fn: fn())
    monkeypatch.setattr(tasks, "task_for", lambda *_: task)
    monkeypatch.setattr(studies, "run", lambda *_: Obj(task_id=task_id))
    monkeypatch.setattr(engine, "active", active)
    monkeypatch.setattr(engine, "locked_task", lambda pk: order.append("lock_task") or task)
    monkeypatch.setattr(engine, "validate", lambda _: None)
    monkeypatch.setattr(engine, "unresolved_calls", lambda _: False)
    monkeypatch.setattr(engine, "enqueue", Mock())
    monkeypatch.setattr(tasks, "change", lambda row, **kw: vars(row).update(kw))
    monkeypatch.setattr(tasks, "summary", lambda t: t.status)
    if study:
        assert studies.control(req, uuid4(), uuid4(), body) == "queued"
    else:
        assert tasks.action(req, uuid4(), uuid4(), task_id, body) == "queued"
    assert order == [m.Account, "lock_task", m.Task]


def test_disabled_author_refused_before_task_or_replay(monkeypatch):
    account = Mock()
    account.select_for_update.return_value.first.return_value = None
    monkeypatch.setattr(engine, "active", lambda *args, **kw: account)
    monkeypatch.setattr(tasks, "replay", Mock(side_effect=AssertionError))
    req = Obj(user=Obj(id=uuid4()))
    with pytest.raises(Problem, match="session_expired") as caught:
        tasks.control_task(req, uuid4(), None, {})
    assert caught.value.status == 401
    account.select_for_update.assert_called_once_with(no_key=True)


def test_full_queue_registers_one_failed_extraction(monkeypatch):
    b = Obj(id=uuid4(), project_id=uuid4(), owner_id=uuid4())
    f = Obj(id=uuid4(), chapter_id=uuid4(), revision_id=uuid4())
    policy = Mock(values={key: True for key in automation.EXTRACTIONS})
    policy.model.return_value = str(uuid4())
    policy.freeze.return_value = {"version": "fixture"}
    monkeypatch.setattr(automation, "Policy", lambda *_: policy)
    monkeypatch.setattr(
        memory, "history", lambda *_: ({"config": "fixture", "reused": 0}, "fixture")
    )
    monkeypatch.setattr(engine, "authorization", lambda *_, lock_models: "fixture")
    queue = Mock()
    queue.count.return_value = 20
    monkeypatch.setattr(engine, "active", lambda cls, **kw: queue)
    records = {}

    def insert(cls, **kw):
        assert cls not in records
        records[cls] = Obj(id=uuid4(), generation=1, lock_version=1, **kw)
        return records[cls]

    monkeypatch.setattr(engine, "add", insert)
    monkeypatch.setattr(memory, "add", insert)
    monkeypatch.setattr(engine, "event", Mock())
    monkeypatch.setattr(memory, "active", lambda *a, **kw: Obj(first=lambda: records.get(m.Task)))
    result = memory.extract_final(b, f, True)
    assert result == memory.extract_final(b, f, False)
    assert set(records) == {m.Task, m.AnalysisItem}
    task = records[m.Task]
    assert result == {"extraction_task_id": task.id, "extraction_error": "author_queue_limit"}
    assert task.status == records[m.AnalysisItem].status == "failed"
    assert task.input_refs["finalization_id"] == str(f.id)
    engine.event.assert_called_once_with(task, "failed", {"reason": "author_queue_limit"})

    retry = tasks.Action(action="retry_node", expected_generation=1)
    monkeypatch.setattr(engine, "validate", Mock())
    monkeypatch.setattr(engine, "unresolved_calls", lambda _: False)
    monkeypatch.setattr(tasks, "change", lambda row, **kw: vars(row).update(kw))
    monkeypatch.setattr(tasks, "summary", lambda t: t.status)
    with pytest.raises(Problem, match="author_queue_limit"):
        tasks.transition(task, retry)
    assert task.generation == 1 and m.Outbox not in records
    queue.count.return_value = 19
    assert tasks.transition(task, retry) == "queued"
    assert task.generation == 2 and records[m.Outbox].task_id == task.id
    assert memory.extract_final(b, f, False) == {"extraction_task_id": task.id}
    engine.event.assert_called_with(task, "queued")
    with pytest.raises(Problem, match="invalid_transition"):
        tasks.transition(task, retry)
