"""合成章稿的多 Agent 执行、授权与恢复。"""

import json
from decimal import Decimal

import pytest

from adapters import provider
from common.db import Problem
from domains import models as m
from worker.engine import tick


def workflow(a, nodes, edges=()):
    return a.call(
        "POST", "/workflows", {"title": "合成流程", "definition": {"nodes": nodes, "edges": edges}}
    )["id"]


def start(a, payload):
    receipt = a.call("POST", a.b + "/tasks", payload, 202)
    return a.b + "/tasks/" + receipt["task_id"]


def agent(a, **options):
    return a.call(
        "POST", "/agents", {"title": "校读", "definition": {"prompt": "核查本章", **options}}
    )["id"]


def test_only_ancestors_reach_agents_and_rewind(model, monkeypatch):
    a = model
    # 单线程也要覆盖上一层和不同分支，不能按执行时间认定上游。
    from common.db import actor, change

    with actor(a.id):
        change(m.SitePolicy.objects.get(), worker_limit=1)
    names = []

    def reply(c, p, prompt, delta):
        data = json.loads(prompt)
        names.append(data["node"])
        a.calls.append(data)
        return "上游-" + data["node"], {}

    monkeypatch.setattr(provider, "complete", reply)
    sub = workflow(a, [{"id": "check", "type": "review"}])
    nodes = [
        {"id": "branch", "type": "outline"},
        {"id": "plan", "type": "outline"},
        {"id": "write", "type": "write_candidate"},
        {"id": "sub", "type": "subflow", "version_id": sub},
        {"id": "gate", "type": "author_review"},
    ]
    flow = workflow(
        a, nodes, [["plan", "write"], ["write", "sub"], ["sub", "gate"], ["branch", "gate"]]
    )
    url = start(a, a.payload | {"workflow_version_id": flow})
    tick()
    assert a.call("GET", url)["status"] == "awaiting_confirmation"
    inputs = {item["node"]: item["prior"] for item in a.calls}
    assert inputs["write"] == {"plan": "上游-plan"}
    assert inputs["sub/check"] == {"plan": "上游-plan", "write": "上游-write"}
    a.call(
        "POST",
        url + "/actions",
        {"action": "rewind", "node_id": "branch", "expected_generation": 1},
    )
    tick()
    assert names.count("branch") == 2 and names.count("write") == names.count("sub/check") == 1
    a.call("POST", url + "/actions", {"action": "confirm", "expected_generation": 2})
    tick()
    assert a.call("GET", url)["status"] == "completed" and len(names) == 5


def test_node_model_precedence_and_preview(model, settings, monkeypatch):
    a = model
    other = a.call(
        "POST",
        "/connections",
        {"name": "个人默认", "model_name": "other", "endpoint": settings.MODEL_ENDPOINTS[0]},
        201,
    )["model_profile_id"]
    role = agent(a, model_profile_id=other)

    def complete(c, p, prompt, delta):
        a.calls.append(p.model_name)
        return "候选", {}

    monkeypatch.setattr(provider, "complete", complete)
    flow = workflow(
        a,
        [
            {
                "id": "w",
                "type": "write_candidate",
                "agent_version_id": role,
                "model_profile_id": a.profile,
            }
        ],
    )
    data = a.payload | {"workflow_version_id": flow}
    preview = a.call("POST", a.b + "/context/preview", data)
    start(a, data | {"context_hash": preview["context_hash"]})
    tick()
    assert a.calls == ["demo"]
    assert preview["nodes"][0]["models"][0]["model_profile_id"] == a.profile
    override = data | {"overrides": [{"node": "w", "model_profile_id": other}]}
    a.call("POST", a.b + "/tasks", override | {"context_hash": preview["context_hash"]}, 409)
    updated = a.call("POST", a.b + "/context/preview", override)
    assert updated["model_name"] == updated["nodes"][0]["models"][0]["model_name"] == "other"
    start(a, override)
    tick()
    assert a.calls == ["demo", "other"]


def test_nested_explicit_output_and_branch_isolation(model):
    a = model
    sub = workflow(a, [{"id": "p", "type": "outline"}])
    flow = workflow(
        a,
        [
            {"id": "book", "type": "subflow", "version_id": sub},
            {"id": "w", "type": "write_candidate", "inputs": {"plan": "book.output"}},
        ],
        [["book", "w"]],
    )
    url = start(a, a.payload | {"workflow_version_id": flow})
    tick()
    assert a.call("GET", url)["status"] == "completed"
    assert json.loads(a.calls[-1])["prior"] == {"plan": "候选"}


def test_no_extra_revision_after_rewind(model):
    a = model
    flow = workflow(
        a,
        [
            {"id": "w", "type": "write_candidate"},
            {"id": "fix", "type": "revise", "rounds": 2},
            {"id": "gate", "type": "author_review"},
        ],
        [["w", "fix"], ["fix", "gate"]],
    )
    url = start(a, a.payload | {"workflow_version_id": flow, "max_revision_rounds": 1})
    tick()
    assert len(a.calls) == 2
    a.call(
        "POST", url + "/actions", {"action": "rewind", "node_id": "fix", "expected_generation": 1}
    )
    tick()
    assert len(a.calls) == 2
    assert a.call("GET", url)["status"] == "awaiting_confirmation"


def test_revision_candidates_are_separate(model, monkeypatch):
    a = model

    def reply(c, p, prompt, delta):
        data = json.loads(prompt)
        a.calls.append(data)
        return ("甲" if data["candidate_index"] == 0 else "乙") + data["node"], {}

    monkeypatch.setattr(provider, "complete", reply)
    flow = workflow(
        a,
        [{"id": "w", "type": "write_candidate"}, {"id": "fix", "type": "revise", "rounds": 1}],
        [["w", "fix"]],
    )
    url = start(a, a.payload | {"workflow_version_id": flow, "candidate_count": 2})
    tick()
    assert [row["prior"] for row in a.calls[2:]] == [{"w": "甲w"}, {"w": "乙w"}]
    assert {c["candidate_ref"] for c in a.call("GET", url)["candidates"]} == {"甲fix", "乙fix"}


def tool_payload(a, tools=("search_notes",), rounds=2, sources=None):
    options = {"context_sources": sources} if sources is not None else {}
    role = agent(a, tools=list(tools), **options)
    flow = workflow(a, [{"id": "w", "type": "write_candidate", "agent_version_id": role}])
    pk = a.call("POST", "/resources", {"title": "港志", "body": "雾灯在东岸。\n孤帆在远处。"})["id"]
    a.call("PUT", "/resources/" + pk + "/grants", {"project_id": a.p.split("/")[-1]})
    return a.payload | {
        "workflow_version_id": flow,
        "asset_ids": [pk],
        "allowed_tools": list(tools),
        "max_tool_rounds": rounds,
    }


def call_tool(name="search_notes", query="雾灯", cid="read_1", **extra):
    return {
        "id": cid,
        "type": "function",
        "function": {
            "name": name,
            "arguments": json.dumps({"query": query, **extra}, ensure_ascii=False),
        },
    }


def test_agent_read_only_lookup_and_resume(model, monkeypatch):
    a = model
    data = tool_payload(a)
    preview = a.call("POST", a.b + "/context/preview", data)
    assert preview["nodes"][0]["tools"] == ["search_notes"] and not a.calls

    def complete(c, p, request, delta):
        a.calls.append(request)
        if len(a.calls) == 1:
            return provider.ToolBatch([call_tool()]), {"prompt_tokens": 3}
        if len(a.calls) == 2:
            raise Problem(502, "provider_error")
        return "雾灯亮了。", {"completion_tokens": 4}

    monkeypatch.setattr(provider, "complete", complete)
    url = start(a, data | {"context_hash": preview["context_hash"]})
    tick()
    assert a.call("GET", url)["status"] == "failed" and len(a.calls) == 2
    assert "雾灯在东岸" not in str(a.calls[0].messages)
    a.call("POST", url + "/actions", {"action": "retry_node", "expected_generation": 1})
    tick()
    assert len(a.calls) == 3 and a.calls[1].messages == a.calls[2].messages
    result = a.calls[-1].messages[-1]
    assert (
        result["tool_call_id"] == "read_1"
        and "雾灯在东岸" in result["content"]
        and "孤帆" not in result["content"]
    )
    task = a.call("GET", url)
    assert task["status"] == "completed" and task["candidates"][0]["candidate_ref"] == "雾灯亮了。"
    assert not m.Finalization.objects.exists() and m.Task.objects.count() == 1
    events = m.TaskEvent.objects.filter(kind="tool_completed")
    assert events.count() == 1 and "雾灯" not in events.get().payload_ref
    assert json.loads(events.get().payload_ref)["matches"] == 1
    a.call("GET", url + "/trace")
    assert m.ModelCall.objects.count() == 3 and len(a.calls) == 3


def test_invalid_restored_tool_history_stops_before_model_dispatch(model, monkeypatch):
    from common.db import actor, change

    a = model
    url = start(a, tool_payload(a))

    def complete(c, p, request, delta):
        a.calls.append(request)
        if len(a.calls) == 1:
            return provider.ToolBatch([call_tool()]), {}
        raise Problem(502, "provider_error")

    monkeypatch.setattr(provider, "complete", complete)
    tick()
    assert a.call("GET", url)["status"] == "failed" and len(a.calls) == 2

    with actor(a.id):
        task = m.Task.objects.get()
        refs = task.input_refs
        refs["tool_history"]["w/0/0"][0][0]["result"] = "损坏的结果"
        change(task, input_refs=refs)

    a.call("POST", url + "/actions", {"action": "retry_node", "expected_generation": 1})
    tick()
    task = a.call("GET", url)
    assert (task["status"], task["queue_reason"]) == ("failed", "invalid_tool_history")
    assert len(a.calls) == 2 and m.ModelCall.objects.count() == 2
    assert m.TaskEvent.objects.filter(kind="tool_completed").count() == 1
    assert not m.Suggestion.objects.exists()


@pytest.mark.parametrize(
    "field,value",
    [
        ("result", "损坏的结果"),
        ("result", [{"text": "未授权内容"}]),
        ("signature", "0" * 64),
        ("name", "search_facts"),
        ("id", "bad id"),
    ],
)
def test_restored_history_requires_current_authorized_results(field, value):
    from common.db import Problem, digest
    from worker.agent import restored_history

    context = {"notes": ["雾灯在东岸。", "孤帆在远处。"]}
    row = {
        "id": "read_1",
        "name": "search_notes",
        "query": "雾灯",
        "signature": digest(["search_notes", "雾灯"]),
        "result": [{"note_index": 0, "line": 1, "text": "雾灯在东岸。"}],
    }
    refs = {"max_tool_rounds": 2, "tool_history": {"w/0/0": [[row]]}}
    assert len(restored_history(refs, "w/0/0", ["search_notes"], context)) == 1
    row[field] = value
    with pytest.raises(Problem, match="invalid_tool_history"):
        restored_history(refs, "w/0/0", ["search_notes"], context)


def test_restored_history_rejects_duplicate_ids_queries_and_excess_rounds():
    from common.db import Problem, digest
    from worker.agent import restored_history

    context = {"notes": ["雾灯在东岸。", "孤帆在远处。"]}
    first = {
        "id": "read_1",
        "name": "search_notes",
        "query": "雾灯",
        "signature": digest(["search_notes", "雾灯"]),
        "result": [{"note_index": 0, "line": 1, "text": "雾灯在东岸。"}],
    }
    second_query = {
        "id": "read_1",
        "name": "search_notes",
        "query": "孤帆",
        "signature": digest(["search_notes", "孤帆"]),
        "result": [{"note_index": 1, "line": 1, "text": "孤帆在远处。"}],
    }
    distinct_id = first | {"id": "read_2"}
    histories = (
        [[first, second_query]],
        [[first, distinct_id]],
        [[first], [second_query | {"id": "read_2"}]],
    )
    limits = (2, 2, 1)
    for history, limit in zip(histories, limits, strict=True):
        refs = {"max_tool_rounds": limit, "tool_history": {"w/0/0": history}}
        with pytest.raises(Problem, match="invalid_tool_history"):
            restored_history(refs, "w/0/0", ["search_notes"], context)


@pytest.mark.parametrize(
    "bad,reason",
    [
        (call_tool("save_chapter"), "tool_not_allowed"),
        (call_tool("search_facts"), "tool_not_allowed"),
        (call_tool(chapter_id="other"), "invalid_tool_call"),
        (call_tool(query="  "), "invalid_tool_call"),
    ],
)
def test_reject_unapproved_or_invalid_tool(model, monkeypatch, bad, reason):
    a = model
    data = tool_payload(a)
    monkeypatch.setattr(provider, "complete", lambda *args: (provider.ToolBatch([bad]), {}))
    url = start(a, data)
    tick()
    task = a.call("GET", url)
    assert (task["status"], task["queue_reason"]) == ("failed", reason)
    assert (
        m.ModelCall.objects.count() == 1
        and not m.TaskEvent.objects.filter(kind="tool_completed").exists()
    )
    assert not m.Suggestion.objects.exists() and not m.Finalization.objects.exists()


@pytest.mark.parametrize(
    "mode,reason",
    [("limit", "tool_round_limit"), ("repeat", "tool_repeated"), ("id", "duplicate_tool_id")],
)
def test_agent_loop_stop(model, monkeypatch, mode, reason):
    a = model
    payload = tool_payload(a, rounds=1 if mode == "limit" else 2)

    def complete(c, p, request, delta):
        a.calls.append(request)
        tool = (
            call_tool()
            if len(a.calls) == 1
            else call_tool(
                cid="read_1" if mode == "id" else "read_2",
                query=" 雾灯 " if mode == "repeat" else "孤帆",
            )
        )
        return provider.ToolBatch([tool]), {}

    monkeypatch.setattr(provider, "complete", complete)
    url = start(a, payload)
    tick()
    task = a.call("GET", url)
    assert (task["status"], task["queue_reason"]) == ("failed", reason)
    assert len(a.calls) == 2 and not m.Suggestion.objects.exists()
    assert m.TaskEvent.objects.filter(kind="tool_completed").count() == 1


def test_revoke_between_tool_and_generation(model, monkeypatch):
    a = model
    data = tool_payload(a)

    def complete(c, p, request, delta):
        a.calls.append(request)
        a.call("DELETE", "/resources/" + data["asset_ids"][0] + "/grants/" + a.p.split("/")[-1])
        return provider.ToolBatch([call_tool()]), {}

    monkeypatch.setattr(provider, "complete", complete)
    url = start(a, data)
    tick()
    assert a.call("GET", url)["status"] == "stale" and len(a.calls) == 1
    assert (
        not m.Suggestion.objects.exists()
        and not m.TaskEvent.objects.filter(kind="tool_completed").exists()
    )


def test_tool_policy_and_default_off(model):
    a = model
    data = tool_payload(a)
    start(a, {k: v for k, v in data.items() if k not in ("allowed_tools", "max_tool_rounds")})
    tick()
    assert len(a.calls) == 1 and isinstance(a.calls[0], str)
    for bad in (
        {"max_tool_rounds": 0},
        {"max_tool_rounds": 5},
        {"allowed_tools": ["send"]},
        {"workflow_version_id": None},
        {"allowed_tools": ["search_facts"]},
    ):
        a.call("POST", a.b + "/tasks", data | bad, 422)
    for forbidden in (
        {"tools": ["send"]},
        {"tools": ["search_notes"], "context_sources": ["facts"]},
        {"context_sources": ["all"]},
        {"tools": ["search_notes", "search_notes"]},
    ):
        a.call(
            "POST", "/agents", {"title": "无效", "definition": {"prompt": "检查", **forbidden}}, 422
        )
    a.call(
        "POST",
        "/workflows/validate",
        {
            "definition": {
                "nodes": [{"id": "w", "type": "write_candidate", "tools": ["search_notes"]}]
            }
        },
        422,
    )
    assert m.Task.objects.count() == 1


def test_agent_context_sources_and_indirect_inputs(model):
    a = model
    role = agent(a, context_sources=["facts"])
    writer = {"id": "w", "type": "write_candidate", "agent_version_id": role}
    pk = a.call("POST", "/resources", {"title": "私人素材", "body": "未分配给主笔"})["id"]
    a.call("PUT", "/resources/" + pk + "/grants", {"project_id": a.p.split("/")[-1]})
    data = a.payload | {"asset_ids": [pk], "workflow_version_id": workflow(a, [writer])}
    start(a, data)
    tick()
    assert "未分配给主笔" not in a.calls[0]
    for parent in ("knowledge", "context", "outline"):
        flow = workflow(a, [{"id": "p", "type": parent}, writer], [["p", "w"]])
        a.call("POST", a.b + "/tasks", data | {"workflow_version_id": flow}, 422)
    assert len(a.calls) == 1


@pytest.mark.parametrize("stream", [True, False])
def test_provider_tool_frames(stream, model, monkeypatch):
    import httpx

    from common.agent import declarations
    from domains.connections import profile

    a = model
    c, p = profile(a.id, a.profile)
    call = call_tool()

    def serve(request):
        data = json.loads(request.content)
        assert data["tools"][0]["function"]["name"] == "search_notes"
        if not stream:
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "tool_calls",
                            "message": {"content": None, "tool_calls": [call]},
                        }
                    ],
                    "usage": {"prompt_tokens": 7},
                },
            )
        args = call["function"]["arguments"]
        first = call | {"index": 0, "function": {"name": "search_notes", "arguments": args[:6]}}
        last = {"index": 0, "function": {"arguments": args[6:]}}
        events = [{"choices": [{"delta": {"tool_calls": [part]}}]} for part in (first, last)]
        events.append(
            {
                "choices": [{"delta": {}, "finish_reason": "tool_calls"}],
                "usage": {"prompt_tokens": 7},
            }
        )
        return httpx.Response(
            200,
            text=chr(10).join("data: " + json.dumps(e) for e in events),
            headers={"content-type": "text/event-stream"},
        )

    client = httpx.Client
    monkeypatch.setattr(
        provider.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(serve), **kw)
    )
    request = provider.ChatRequest(
        [{"role": "user", "content": "找灯"}], declarations(["search_notes"])
    )
    result, usage = REAL_COMPLETE(c, p, request, a.calls.append)
    assert result.calls == [call] and usage == {"prompt_tokens": 7} and not a.calls


REAL_COMPLETE = provider.complete


def test_facts_and_references_respect_author_scope(model, monkeypatch):
    from tests.test_story import setup_story

    a = model
    _, person, draft = setup_story(a)
    fact = a.call(
        "POST",
        a.b + "/facts",
        {
            "body": "受伤的甲",
            "source": {
                "chapter_id": a.ch,
                "revision_id": draft["revision_id"],
                "paragraph_id": draft["content_json"][0]["id"],
                "quote": "甲负伤",
            },
        },
    )
    second = a.call("POST", a.b + "/chapters", {"title": "第二章"}, 201)["id"]
    a.call(
        "POST",
        a.b + "/entities/" + person["id"] + "/knowledge",
        {"fact_id": fact["id"], "learned_at": second},
    )
    tools = ["search_facts", "search_references"]
    role = agent(a, tools=tools)
    sub = workflow(a, [{"id": "w", "type": "write_candidate", "agent_version_id": role}])
    flow = workflow(a, [{"id": "story", "type": "subflow", "version_id": sub}])
    data = a.payload | {
        "workflow_version_id": flow,
        "allowed_tools": tools,
        "max_tool_rounds": 1,
        "chapter_id": second,
        "base_revision_id": a.call("GET", a.b + "/chapters/" + second + "/draft")["revision_id"],
        "fact_ids": [fact["id"]],
        "reference_chapter_ids": [a.ch],
        "viewpoint_id": person["id"],
    }

    def reply(c, p, request, delta):
        a.calls.append(request)
        if request.messages[-1]["role"] == "user":
            return provider.ToolBatch(
                [call_tool(name, "甲", f"q{i}") for i, name in enumerate(tools)]
            ), {}
        return "完", {}

    monkeypatch.setattr(provider, "complete", reply)
    for extra, found in (
        ({}, True),
        ({"through_chapter_id": a.ch}, False),
        ({"excluded_ids": [fact["id"]]}, False),
    ):
        url = start(a, data | extra)
        tick()
        assert a.call("GET", url)["status"] == "completed"
        assert "甲负伤" not in str(a.calls[-2].messages)
        rows = [json.loads(msg["content"]) for msg in a.calls[-1].messages if msg["role"] == "tool"]
        assert [bool(group) for group in rows] == [found, found]
        if found:
            assert rows[0][0]["evidence"][0]["quote"] == "甲负伤"
            assert rows[1][0]["revision_id"] == draft["revision_id"]
    assert len(a.calls) == 6


def test_prevent_expired_agent_dispatch(model):
    from common.db import actor, change

    a = model
    role = agent(a)
    data = a.payload | {
        "workflow_version_id": workflow(
            a, [{"id": "w", "type": "write_candidate", "agent_version_id": role}]
        )
    }
    url = start(a, data)
    with actor(a.id):
        change(m.AgentVersion.objects.get(pk=role), is_enabled=False)
    tick()
    assert a.call("GET", url)["status"] == "stale" and not a.calls


def test_oversize_tool_result_never_sent(model, monkeypatch):
    a = model
    data = tool_payload(a) | {"context_chars": 2000}
    a.call("PATCH", "/resources/" + data["asset_ids"][0], {"body": "雾灯" + "海" * 1450})

    def reply(c, p, request, delta):
        a.calls.append(request)
        return provider.ToolBatch([call_tool()]), {}

    monkeypatch.setattr(provider, "complete", reply)
    url = start(a, data)
    tick()
    assert a.call("GET", url)["queue_reason"] == "required_context_too_long"
    assert len(a.calls) == 1 and "海" not in str(a.calls[0].messages)
    assert m.ModelCall.objects.count() == 1
    assert not m.Suggestion.objects.exists()


def test_tool_pause_and_failure_recovery(model, monkeypatch):
    from worker import agent as runtime

    a = model
    data = tool_payload(a)
    url = start(a, data)
    original = runtime.change

    def pause(obj, **values):
        changed = original(obj, **values)
        if isinstance(obj, m.Task) and "tool_history" in obj.input_refs:
            a.call("POST", url + "/actions", {"action": "pause", "expected_generation": 1})
        return changed

    def reply(c, p, request, delta):
        a.calls.append(request)
        if len(a.calls) == 1:
            return provider.ToolBatch([call_tool()]), {}
        raise EOFError

    monkeypatch.setattr(runtime, "change", pause)
    monkeypatch.setattr(provider, "complete", reply)
    tick()
    assert a.call("GET", url)["status"] == "paused" and len(a.calls) == 1
    a.call("POST", url + "/actions", {"action": "resume", "expected_generation": 1})
    tick()
    assert a.call("GET", url)["status"] == "uncertain" and len(a.calls) == 2
    assert a.calls[-1].messages[-1]["role"] == "tool"
    a.call("POST", url + "/actions", {"action": "retry_node", "expected_generation": 2}, 409)
    assert not tick() and len(a.calls) == 2 and not m.Suggestion.objects.exists()


@pytest.mark.parametrize("explicit", [True, False])
def test_gate_returns_author_approved_outline(model, explicit):
    a = model
    flow = workflow(
        a,
        [
            {"id": "p", "type": "outline"},
            {"id": "gate", "type": "author_confirm", "inputs": {"text": "p.output"}},
            {
                "id": "w",
                "type": "write_candidate",
                "inputs": {"outline": "gate.approved"} if explicit else {},
            },
        ],
        [["p", "gate"], ["gate", "w"]],
    )
    url = start(a, a.payload | {"workflow_version_id": flow})
    tick()
    body = {
        "action": "confirm",
        "node_id": "gate",
        "expected_generation": 1,
        "approved_text": "作者改为出海。",
    }
    a.call("POST", url + "/actions", body | {"node_id": "w"}, 409)
    response = a.call("POST", url + "/actions", body, key="gate")
    assert a.call("POST", url + "/actions", body, key="gate") == response
    tick()
    info = a.call("GET", url)
    assert info["waiting"] is None and info["outputs"]["p"] == "候选"
    assert json.loads(a.calls[-1])["prior"] == {
        ("outline" if explicit else "gate"): "作者改为出海。"
    }
    assert not m.Finalization.objects.exists() and len(a.calls) == 2


def test_legacy_workflow_read_only(model):
    from common.db import actor, change
    from worker.engine import authorization

    a = model
    flow = workflow(a, [{"id": "w", "type": "write_candidate"}])
    data = a.payload | {"workflow_version_id": flow}
    done = start(a, data)
    tick()
    queued = start(a, data)
    with actor(a.id):
        for task in m.Task.objects.all():
            refs = task.input_refs
            for key in ("binding_snapshot", "max_tool_rounds", "allowed_tools"):
                refs.pop(key)
            refs["plan"] = [[{"id": "w", "type": "write_candidate", "inputs": {}}]]
            refs["access_version"] = authorization(task.owner_id, task.project_id, refs)
            change(task, input_refs=refs)
    tick()
    stopped = a.call("GET", queued)
    assert (stopped["status"], stopped["queue_reason"]) == ("stale", "workflow_preview_required")
    candidate = a.call("GET", done)["candidates"][0]
    assert candidate["candidate_ref"] == "候选"
    draft = a.call("GET", a.c + "/draft")
    saved = a.call(
        "POST", a.b + "/suggestions/" + candidate["id"] + "/apply", {}, etag=draft["etag"]
    )
    assert saved["plain_text"] == "候选" and len(a.calls) == 1 and not tick()


def test_legacy_idempotency_receipts(model):
    from common.db import actor, change, digest
    from domains.tasks import Action, TaskIn

    a = model
    url = a.b + "/tasks"
    receipt = a.call("POST", url, a.payload, 202, key="job")
    action = url + "/" + receipt["task_id"] + "/actions"
    pause = {"action": "pause", "expected_generation": 1}
    result = a.call("POST", action, pause, key="pause")
    with actor(a.id):
        for key, original in (
            (
                "job",
                TaskIn(**a.payload).model_dump(
                    mode="json", exclude={"allowed_tools", "max_tool_rounds"}
                ),
            ),
            ("pause", Action(**pause).model_dump(exclude={"approved_text"})),
        ):
            row = m.IdempotencyRecord.objects.get(request_key=key)
            change(row, request_hash=digest([original, None]))
    assert a.call("POST", url, a.payload, 202, key="job") == receipt
    assert a.call("POST", action, pause, key="pause") == result
    a.call(
        "POST",
        url,
        a.payload | {"allowed_tools": ["search_notes"], "max_tool_rounds": 1},
        409,
        key="job",
    )
    assert not tick() and not a.calls


@pytest.mark.parametrize("status", [202, 408, 500, 502, 503, 504, 429])
def test_http_fallback_only_on_explicit_rejection(model, settings, monkeypatch, status):
    import httpx

    a = model
    backup = a.call(
        "POST",
        "/connections",
        {"name": "备用", "endpoint": settings.MODEL_ENDPOINTS[0], "model_name": "second"},
        201,
    )["model_profile_id"]
    data = tool_payload(a) | {"fallback_profile_id": backup}

    def serve(request):
        a.calls.append(json.loads(request.content)["model"])
        if len(a.calls) == 1:
            return httpx.Response(status)
        return httpx.Response(200, json={"choices": [{"message": {"content": "完成"}}]})

    client = httpx.Client
    monkeypatch.setattr(
        provider.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(serve), **kw)
    )
    monkeypatch.setattr(provider, "complete", REAL_COMPLETE)
    url = start(a, data)
    tick()
    task = a.call("GET", url)
    if status == 429:
        assert task["status"] == "completed" and a.calls == ["demo", "second"]
    else:
        assert task["status"] == "uncertain" and a.calls == ["demo"]
        assert m.ModelCall.objects.get().status == "uncertain" and not task["candidates"]
        a.call("POST", url + "/actions", {"action": "retry_node", "expected_generation": 1}, 409)
        assert not tick() and len(a.calls) == 1


def test_renew_agent_leases_across_tool_turns(model, monkeypatch):
    from datetime import timedelta

    from django.utils.timezone import now

    from worker import engine, flow

    a = model
    moment = now()
    monkeypatch.setattr(engine, "now", lambda: moment)
    monkeypatch.setattr(flow, "now", lambda: moment)

    def complete(c, p, request, delta):
        nonlocal moment
        moment += timedelta(seconds=100)
        a.calls.append(request)
        if len(a.calls) == 1:
            return provider.ToolBatch([call_tool()]), {}
        return "已核对", {}

    monkeypatch.setattr(provider, "complete", complete)
    url = start(a, tool_payload(a))
    tick()
    assert a.call("GET", url)["status"] == "completed" and len(a.calls) == 2
    assert not m.TaskEvent.objects.filter(kind="delta").exists()


def test_ambiguous_subflow_output_rejected_before_dispatch(model):
    a = model
    sub = workflow(a, [{"id": "p", "type": "outline"}, {"id": "q", "type": "outline"}])
    flow = workflow(
        a,
        [
            {"id": "sub", "type": "subflow", "version_id": sub},
            {"id": "w", "type": "write_candidate", "inputs": {"x": "sub.output"}},
        ],
        [["sub", "w"]],
    )
    for path in ("/context/preview", "/tasks"):
        body = a.call("POST", a.b + path, a.payload | {"workflow_version_id": flow}, 422)
        assert body["code"] == "ambiguous_subflow_output"
    assert not m.Task.objects.exists() and not a.calls


def test_agent_version_contract(model):
    from common.web import api

    a = model
    spec = api.get_openapi_schema()
    route = spec["paths"]["/api/v1/agents"]
    schemas = spec["components"]["schemas"]
    request = route["post"]["requestBody"]["content"]["application/json"]["schema"]
    root = schemas[request["$ref"].split("/")[-1]]
    definition = schemas[root["properties"]["definition"]["$ref"].split("/")[-1]]
    assert set(definition["properties"]) == {
        "tools",
        "context_sources",
        "model_profile_id",
        "prompt",
        "skill_ids",
    }
    assert definition["required"] == ["prompt"]
    payload = {"title": "初稿", "definition": {"prompt": "核查", "tools": ["search_facts"]}}
    first = a.call("POST", "/agents", payload)
    second = a.call("POST", "/agents/" + first["id"] + "/versions", payload)
    assert first["definition"] == second["definition"] == payload["definition"]
    assert set(second) == set(schemas["AgentVersionDetail"]["required"])
    assert a.call("GET", "/agents")["items"] == [first, second]
    a.call(
        "POST", "/agents", payload | {"definition": {"prompt": "检查", "unsupported": True}}, 422
    )


@pytest.mark.parametrize("kind", ["knowledge", "context"])
def test_structured_inputs_do_not_bypass_tool_lookup(model, monkeypatch, kind):
    a = model
    data = tool_payload(a)
    role = agent(a, tools=["search_notes", "search_facts"], prompt="参考 {{ source }}。")
    data["workflow_version_id"] = workflow(
        a,
        [
            {"id": "src", "type": kind},
            {
                "id": "w",
                "type": "write_candidate",
                "agent_version_id": role,
                "inputs": {"source": "src.output"},
            },
        ],
        [["src", "w"]],
    )

    def complete(c, p, request, delta):
        a.calls.append(request)
        if len(a.calls) == 1:
            return provider.ToolBatch([call_tool()]), {}
        return "候选", {}

    monkeypatch.setattr(provider, "complete", complete)
    url = start(a, data)
    tick()
    assert a.call("GET", url)["status"] == "completed" and len(a.calls) == 2
    assert [tool["function"]["name"] for tool in a.calls[0].tools] == ["search_notes"]
    assert "雾灯在东岸" not in str(a.calls[0].messages)
    assert "雾灯在东岸" in str(a.calls[1].messages) and "孤帆" not in str(a.calls[1].messages)


@pytest.mark.parametrize("binding", ["skill", "subflow"])
def test_disable_nested_binding_during_generation(model, monkeypatch, binding):
    from common.db import actor, change

    a = model
    skill = a.call("POST", "/skills", {"title": "节奏", "definition": {"text": "慢"}})["id"]
    role = agent(a, skill_ids=[skill], tools=["search_facts"])
    sub = workflow(a, [{"id": "w", "type": "write_candidate", "agent_version_id": role}])
    flow = workflow(a, [{"id": "story", "type": "subflow", "version_id": sub}])
    data = a.payload | {
        "workflow_version_id": flow,
        "allowed_tools": ["search_facts"],
        "max_tool_rounds": 1,
    }

    def complete(c, p, request, delta):
        a.calls.append(request)
        with actor(a.id):
            obj = (
                m.SkillVersion.objects.get(pk=skill)
                if binding == "skill"
                else m.FlowVersion.objects.get(pk=sub)
            )
            change(obj, is_enabled=False)
        return provider.ToolBatch([call_tool("search_facts")]), {}

    monkeypatch.setattr(provider, "complete", complete)
    url = start(a, data)
    tick()
    task = a.call("GET", url)
    assert task["status"] == "stale" and task["queue_reason"] == "binding_changed"
    assert len(a.calls) == 1 and not m.TaskEvent.objects.filter(kind="tool_completed").exists()


@pytest.mark.parametrize("stream", [True, False])
def test_incomplete_tool_response_stops_before_lookup(model, monkeypatch, stream):
    import httpx

    a = model
    data = tool_payload(a)

    def serve(request):
        a.calls.append(request)
        usage = {"prompt_tokens": 120, "completion_tokens": 30, "cost": 0.015, "currency": "USD"}
        if not stream:
            choice = {"finish_reason": "length", "message": {"tool_calls": [call_tool()]}}
            return httpx.Response(200, json={"choices": [choice], "usage": usage})
        chunk = {"choices": [{"delta": {"tool_calls": [call_tool() | {"index": 0}]}}]}
        chunk["usage"] = usage
        lines = [json.dumps(chunk), json.dumps({"error": {"message": "未完成"}}), "[DONE]"]
        return httpx.Response(
            200,
            text=chr(10).join("data: " + line for line in lines),
            headers={"content-type": "text/event-stream"},
        )

    client = httpx.Client
    monkeypatch.setattr(
        provider.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(serve), **kw)
    )
    monkeypatch.setattr(provider, "complete", REAL_COMPLETE)
    url = start(a, data)
    tick()
    assert len(a.calls) == 1 and not m.TaskEvent.objects.filter(kind="tool_completed").exists()
    assert a.call("GET", url)["status"] == ("uncertain" if stream else "failed")
    assert m.ModelCall.objects.get().status == ("uncertain" if stream else "failed")
    assert m.TaskEvent.objects.filter(kind="usage").count() == 1
    totals = a.call("GET", "/me/usage")
    assert totals["calls"] == 1 and totals["unknown_amounts"] == 0
    assert (totals["input_tokens"], totals["output_tokens"]) == (120, 30)
    (amount,) = totals["amounts"]
    assert amount["currency"] == "USD" and amount["basis"] == "provider"
    assert Decimal(amount["amount"]) == Decimal("0.015")


def test_pause_while_tool_stream_incomplete_does_not_redispatch(model, monkeypatch):
    a = model
    url = start(a, tool_payload(a))

    def partial(c, p, request, delta):
        a.calls.append(request)
        a.call("POST", url + "/actions", {"action": "pause", "expected_generation": 1})
        delta(None)
        raise AssertionError("暂停后应停止流")

    monkeypatch.setattr(provider, "complete", partial)
    tick()
    assert a.call("GET", url)["status"] == "paused"
    assert a.call("GET", url)["allowed_actions"] == ["cancel"]
    assert m.ModelCall.objects.get().status == "uncertain"
    result = a.call("POST", url + "/actions", {"action": "resume", "expected_generation": 1}, 409)
    assert result["code"] == "uncertain" and not tick() and len(a.calls) == 1
    assert not m.TaskEvent.objects.filter(kind="delta").exists()


def test_tool_query_ids_are_scoped_to_one_candidate_and_turn_history(model, monkeypatch):
    a = model
    url = start(a, tool_payload(a) | {"candidate_count": 2})

    def reply(c, p, request, delta):
        a.calls.append(request)
        idx = json.loads(request.messages[1]["content"])["candidate_index"]
        if request.messages[-1]["role"] == "user":
            return provider.ToolBatch([call_tool(query=["孤帆", "雾灯"][idx])]), {}
        return ["帆", "灯"][idx], {}

    monkeypatch.setattr(provider, "complete", reply)
    tick()
    assert len(a.calls) == 4 and "孤帆" not in str(a.calls[-1].messages)
    assert [len(r.messages) for r in a.calls] == [2, 4, 2, 4]
    assert {s["candidate_ref"] for s in a.call("GET", url)["candidates"]} == {"帆", "灯"}
    assert m.TaskEvent.objects.filter(kind="tool_completed").count() == 2


def test_interactive_stream_renews_without_publishing_partial_content(model, monkeypatch):
    from datetime import timedelta
    from types import SimpleNamespace

    import httpx
    from django.utils.timezone import now

    from worker import engine, flow

    a = model
    url = start(a, tool_payload(a))
    moment = now()
    monkeypatch.setattr(engine, "now", lambda: moment)
    monkeypatch.setattr(flow, "now", lambda: moment)
    monkeypatch.setattr(provider, "time", SimpleNamespace(monotonic=lambda: moment.timestamp()))

    class SlowStream(httpx.SyncByteStream):
        def __iter__(self):
            nonlocal moment
            for _ in range(5):
                moment += timedelta(seconds=40)
                yield b'data: {"choices":[{"delta":{"content":"a"}}]}\n\n'
            yield b"data: [DONE]\n\n"

    def serve(request):
        return httpx.Response(
            200, stream=SlowStream(), headers={"content-type": "text/event-stream"}
        )

    client = httpx.Client
    monkeypatch.setattr(
        provider.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(serve), **kw)
    )
    monkeypatch.setattr(provider, "complete", REAL_COMPLETE)
    tick()
    assert a.call("GET", url)["status"] == "completed"
    assert json.loads(m.TaskEvent.objects.get(kind="delta").payload_ref)["text"] == "aaaaa"
