from concurrent.futures import ThreadPoolExecutor
from copy import copy
from time import monotonic, sleep
from types import SimpleNamespace
from uuid import uuid4

import pytest
from django.db import connection, connections
from django.test import Client

from adapters import provider
from common.db import Problem
from domains import models as m
from tests.conftest import Author

OPTIONS = {
    "alias": "fast",
    "context_window": 1000000,
    "max_tokens": 131072,
    "thinking_levels": ["off", "low", "medium", "xhigh"],
    "default_thinking_level": "medium",
    "thinking_protocol": "legacy",
    "reasoning_effort": "send",
    "supports_images": True,
    "supports_documents": True,
    "available_for_subagents": True,
    "native_web_search": False,
    "fast_mode": False,
    "allow_empty_thinking_signature": False,
}


def test_settings_create_add_edit_and_replay(author, settings, monkeypatch):
    a = author
    settings.MODEL_ENDPOINTS = ("http://127.0.0.1:8123/v1",)
    config = {"name": "demo", "model_name": "local", "endpoint": settings.MODEL_ENDPOINTS[0]}
    c = a.call("POST", "/connections", config | {"settings": OPTIONS}, 201)
    path = "/connections/" + c["id"]
    profiles = path + "/profiles"
    initial = a.call("GET", "/connections")["items"][0]["profiles"][0]
    assert initial["settings"] == OPTIONS
    assert initial["model_name"] == "local"
    extra = {
        "model_name": "another",
        "settings": {"alias": "新模型"},
        "input_price": "3",
        "currency": "USD",
    }
    model = a.call("POST", profiles, extra, 201)
    assert a.call("POST", profiles, extra | {"settings": OPTIONS}, 201)["existing"]
    item = next(
        p for p in a.call("GET", "/connections")["items"][0]["profiles"] if p["id"] == model["id"]
    )
    assert item["settings"]["alias"] == "新模型"
    url = profiles + "/" + item["id"]
    patch = {"settings": OPTIONS, "lock_version": item["lock_version"]}
    updated = a.call("PATCH", url, patch, key="edit")
    assert updated["settings"] == OPTIONS and updated["lock_version"] > item["lock_version"]
    assert updated["model_name"] == "another" and float(updated["input_price"]) == 3
    assert a.call("PATCH", url, patch, key="edit") == updated
    a.call("PATCH", url, patch, 409)
    a.call("PATCH", url, patch | {"settings": {}}, 409, key="edit")
    a.call("PATCH", url, patch | {"model_name": "override"}, 422)
    Author("other_writer").call("PATCH", url, patch, 404)
    other = a.call("POST", "/connections", config, 201)
    a.call("PATCH", profiles + "/" + other["model_profile_id"], patch, 404)
    seen = []

    def complete(conn, profile, prompt, delta):
        seen.append(provider._request(conn.protocol, profile, prompt)[0])
        return "OK", {}

    monkeypatch.setattr(provider, "complete", complete)
    a.call("POST", path + "/test?profile_id=" + item["id"])
    assert seen[0]["model"] == "another" and seen[0]["reasoning_effort"] == "medium"
    assert seen[0]["max_tokens"] == 131072 and "alias" not in seen[0]
    a.call("POST", path + "/test?profile_id=" + other["model_profile_id"], status=404)
    row = m.ModelConnection.objects.get(id=c["id"])
    a.call(
        "PATCH",
        path,
        {
            "endpoint": row.endpoint,
            "protocol": "anthropic_messages",
            "lock_version": row.lock_version,
        },
    )
    a.call("PATCH", url, patch, 403, key="edit")
    assert len(seen) == 1
    saved = m.ModelProfile.objects.get(id=item["id"])
    assert saved.params.get("reasoning_effort", "auto") == "auto"


@pytest.mark.parametrize(
    "invalid",
    [
        {"context_window": 0},
        {"max_tokens": True},
        {"max_tokens": 11, "context_window": 10},
        {"alias": "a" * 61},
        {"thinking_levels": ["low", "low"]},
        {"default_thinking_level": "low"},
        {"native_web_search": True},
        {"fast_mode": True},
        {"allow_empty_thinking_signature": True},
        {"image_model": True, "available_for_subagents": True},
        {"_runtime_version": 1},
        {"secret": "invalid"},
    ],
)
def test_reject_invalid_settings(author, invalid):
    author.call(
        "POST",
        "/connections",
        {
            "name": "demo",
            "model_name": "test",
            "endpoint": "https://example.org",
            "settings": invalid,
        },
        422,
    )
    assert not m.ModelProfile.objects.exists()
    assert not m.ModelConnection.objects.exists()


def test_old_settings_and_noop_edit(model):
    a = model
    row = a.call("GET", "/connections")["items"][0]
    p = row["profiles"][0]
    assert "image_model" not in p["settings"] and p["settings"]["max_tokens"] is None
    path = "/connections/" + row["id"]
    assert (
        a.call(
            "PATCH",
            path + "/profiles/" + p["id"],
            {"settings": {}, "lock_version": p["lock_version"]},
        )
        == p
    )
    assert not a.calls


@pytest.mark.parametrize(
    ("protocol", "expected"),
    [
        ("openai_compatible", {"max_tokens": 8192, "reasoning_effort": "medium"}),
        ("opencode_go", {"max_tokens": 8192, "reasoning_effort": "medium"}),
        ("openai_responses", {"max_output_tokens": 8192, "reasoning": {"effort": "medium"}}),
        (
            "anthropic_messages",
            {"max_tokens": 8192, "thinking": {"type": "enabled", "budget_tokens": 4096}},
        ),
        (
            "google_interactions",
            {"generation_config": {"max_output_tokens": 8192, "thinking_level": "medium"}},
        ),
        (
            "google_vertex",
            {
                "generationConfig": {
                    "maxOutputTokens": 8192,
                    "thinkingConfig": {"thinkingLevel": "MEDIUM"},
                }
            },
        ),
        (
            "google_generative_ai",
            {
                "generationConfig": {
                    "maxOutputTokens": 8192,
                    "thinkingConfig": {"thinkingLevel": "MEDIUM"},
                }
            },
        ),
        ("pi_messages", {"options": {"maxTokens": 8192, "reasoning": "medium"}}),
    ],
)
def test_protocol_mapping(protocol, expected):
    p = SimpleNamespace(
        model_name="local",
        params={
            "max_tokens": 8192,
            "thinking_levels": ["medium"],
            "default_thinking_level": "medium",
        },
    )
    body, _ = provider._request(protocol, p, "hello")
    assert {key: body[key] for key in expected} == expected


def test_protocol_options_and_context():
    p = SimpleNamespace(
        id=uuid4(),
        model_name="local",
        params={
            "thinking_levels": ["high"],
            "default_thinking_level": "high",
            "reasoning_effort": "omit",
        },
    )
    assert "reasoning_effort" not in provider._request("openai_compatible", p, "hello")[0]
    p.params = {"context_window": 12, "max_tokens": 8}
    with pytest.raises(Problem, match="required_context_too_long"):
        provider._request("openai_compatible", p, "超出容量的消息")
    p.params = {
        "thinking_levels": ["high"],
        "default_thinking_level": "high",
        "thinking_protocol": "adaptive",
    }
    p.abilities = ["chat", "native_web_search", "fast_mode"]
    body = provider._request("openai_responses", p, "hello")[0]
    assert body["service_tier"] == "priority" and body["tools"] == [{"type": "web_search"}]
    p.abilities.remove("fast_mode")
    body = provider._request("anthropic_messages", p, "hello")[0]
    assert body["tools"][0]["name"] == "web_search" and body["thinking"] == {"type": "adaptive"}
    assert body["output_config"] == {"effort": "high"}
    prompt = provider.ChatRequest(
        [{"role": "user", "content": "demo"}],
        [{"type": "function", "function": {"name": "search_draft"}}],
    )
    for protocol in ("openai_responses", "anthropic_messages"):
        tools = provider._request(protocol, p, prompt)[0]["tools"]
        assert len(tools) == 2 and tools[0]["name"] == "search_draft"
        assert tools[1]["type"].startswith("web_search") and len(prompt.tools) == 1


@pytest.mark.parametrize("stream", [True, False])
@pytest.mark.parametrize("allow,signature", [(False, ""), (True, ""), (False, "signed")])
def test_thinking_replay_is_scoped(settings, monkeypatch, allow, signature, stream):
    import json

    import httpx

    from tests.test_provider import model_connection

    conn, p = model_connection(settings, "anthropic_messages")
    p.id = uuid4()
    p.lock_version = 1
    p.params = {"thinking_levels": ["low"]}
    p.abilities = ["allow_empty_thinking_signature"] if allow else []
    block = {"type": "thinking", "thinking": "synthetic", "signature": signature}
    hidden = {"type": "redacted_thinking", "data": "opaque-data"}
    empty = {"type": "thinking", "thinking": "", "signature": "empty-signed"}
    tool = {"type": "tool_use", "id": "tool1", "name": "search", "input": {}}

    def reply(request):
        if not stream:
            return httpx.Response(
                200, json={"content": [block, hidden, empty, tool], "stop_reason": "tool_use"}
            )
        events = [
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "thinking", "thinking": ""},
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "thinking_delta", "thinking": "synthetic"},
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "signature_delta", "signature": signature},
            },
            {"type": "content_block_start", "index": 1, "content_block": hidden},
            {"type": "content_block_start", "index": 2, "content_block": {"type": "thinking"}},
            {
                "type": "content_block_delta",
                "index": 2,
                "delta": {"type": "signature_delta", "signature": empty["signature"]},
            },
            {"type": "content_block_start", "index": 3, "content_block": tool},
            {"type": "message_stop"},
        ]
        return httpx.Response(
            200,
            text=chr(10).join("data: " + json.dumps(e) for e in events),
            headers={"content-type": "text/event-stream"},
        )

    client = httpx.Client
    monkeypatch.setattr(
        provider.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(reply), **kw)
    )
    first = provider.ChatRequest([{"role": "user", "content": "demo"}], [])
    events = []
    batch, _ = provider.complete(conn, p, first, events.append)
    assert not events and not any(
        value in repr(first) for value in ("synthetic", "opaque-data", "empty-signed")
    )
    follow = provider.ChatRequest(
        [{"role": "assistant", "tool_calls": batch.calls}], [], first.thinking
    )

    def blocks():
        return provider._request(conn.protocol, p, follow)[0]["messages"][0]["content"]

    expected = [block] if signature or allow else []
    assert blocks() == [*expected, hidden, empty, tool]
    size = provider.context_size(conn.protocol, p, follow)
    with pytest.raises(Problem, match="required_context_too_long"):
        provider.check_window(conn.protocol, p, follow, size - 1)
    p.lock_version += 1
    assert blocks() == [tool] and provider.context_size(conn.protocol, p, follow) < size - len(
        hidden["data"]
    )
    p.lock_version -= 1
    p.id = uuid4()
    assert blocks() == [tool]


@pytest.mark.parametrize("case", ["type", "missing", "oversized", "count", "delta", "duplicate"])
def test_reject_invalid_redacted_thinking(settings, monkeypatch, case):
    from tests.test_provider import run_stream

    block = {"type": "redacted_thinking", "data": "opaque"}
    if case == "type":
        block["data"] = 123
    elif case == "missing":
        del block["data"]
    elif case == "oversized":
        block["data"] = "x" * 262145
    events = [
        {"type": "content_block_start", "index": i, "content_block": block}
        for i in range(17 if case == "count" else 1)
    ]
    if case == "delta":
        events.append(
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "signature_delta", "signature": "invalid"},
            }
        )
    if case == "duplicate":
        events.append(events[0])
    events.append({"type": "message_stop"})
    prompt = provider.ChatRequest([{"role": "user", "content": "demo"}], [])
    with pytest.raises(Problem, match="invalid_response"):
        run_stream(monkeypatch, settings, "anthropic_messages", events, prompt)
    assert not prompt.thinking


def test_edit_invalidates_queued_work_and_capacity_stops_before_billing(model):
    from worker.engine import tick

    a = model
    row = a.call("GET", "/connections")["items"][0]
    p = row["profiles"][0]
    path = "/connections/" + row["id"]
    a.call("POST", a.b + "/tasks", a.payload, 202)
    a.call(
        "PATCH",
        path + "/profiles/" + p["id"],
        {"lock_version": p["lock_version"], "settings": {"context_window": 4}},
    )
    tick()
    assert m.Task.objects.get().status == "stale"
    a.call("POST", path + "/test", status=422)
    t = a.call("POST", a.b + "/tasks", a.payload, 202)
    tick()
    assert a.call("GET", a.b + "/tasks/" + t["id"])["queue_reason"] == "required_context_too_long"
    assert not a.calls and not m.ModelCall.objects.exists()


def test_concurrent_profile_edit_never_sends_new_options_for_old_task(model, monkeypatch):
    from worker import engine

    a = model
    row = a.call("GET", "/connections")["items"][0]
    p = row["profiles"][0]
    url = "/connections/" + row["id"] + "/profiles/" + p["id"]
    a.call("POST", a.b + "/tasks", a.payload, 202)
    original = engine.invoke_once
    sent = []

    def send(conn, selected, prompt, delta):
        sent.append(selected.params)
        return "候选", {}

    def interleave(node, prompt, profile_id, guard):
        def edit_before_dispatch():
            a.call("PATCH", url, {"lock_version": p["lock_version"], "settings": OPTIONS})

        return original(node, prompt, profile_id, edit_before_dispatch)

    monkeypatch.setattr(provider, "complete", send)
    monkeypatch.setattr(engine, "invoke_once", interleave)
    engine.tick()
    assert sent == [] and m.Task.objects.get().status == "stale"


def test_protocol_change_removes_incompatible_settings(author):
    a = author
    base = {
        "name": "test",
        "endpoint": "https://example.org",
        "model_name": "synth",
        "settings": {
            "native_web_search": True,
            "fast_mode": True,
            "thinking_levels": ["medium"],
            "max_tokens": 512,
        },
    }
    a.call("POST", "/connections", base | {"protocol": "openai_responses"}, 201)
    row = a.call("GET", "/connections")["items"][0]
    path = "/connections/" + row["id"]
    a.call(
        "PATCH",
        path,
        {
            "lock_version": row["lock_version"],
            "endpoint": row["endpoint"],
            "protocol": "anthropic_messages",
        },
    )
    updated = a.call("GET", "/connections")["items"][0]
    assert updated["authorized_version"] is None
    settings = updated["profiles"][0]["settings"]
    assert settings["native_web_search"] and not settings["fast_mode"]
    assert settings["default_thinking_level"] == "omit" and settings["max_tokens"] == 512
    a.call(
        "POST",
        "/connections",
        base
        | {
            "protocol": "anthropic_messages",
            "settings": {"thinking_levels": ["medium"], "max_tokens": 512},
        },
        422,
    )


@pytest.mark.parametrize(
    ("level", "mode", "expected"),
    [
        ("off", "send", "none"),
        ("off", "auto", None),
        ("omit", "send", None),
        ("high", "omit", None),
        ("high", "auto", "high"),
    ],
)
def test_chat_reasoning_modes(level, mode, expected):
    profile = SimpleNamespace(
        model_name="test",
        params={
            "thinking_levels": ["off", "high"],
            "default_thinking_level": level,
            "reasoning_effort": mode,
        },
    )
    body, _ = provider._request("openai_compatible", profile, "hello")
    if expected is None:
        assert "reasoning_effort" not in body
    else:
        assert body["reasoning_effort"] == expected


def edit(a, pk, settings):
    row = m.ModelProfile.objects.get(id=pk)
    return a.call(
        "PATCH",
        f"/connections/{row.connection_id}/profiles/{pk}",
        {"lock_version": row.lock_version, "settings": settings},
    )


@pytest.mark.parametrize("protocol", ["anthropic_messages", "openai_responses"])
def test_search_tool_counts_against_window(author, settings, protocol, monkeypatch):
    settings.MODEL_ENDPOINTS = ("http://127.0.0.1:8123",)
    c = author.call(
        "POST",
        "/connections",
        {
            "name": "demo",
            "protocol": protocol,
            "model_name": "demo",
            "endpoint": settings.MODEL_ENDPOINTS[0],
            "settings": {"context_window": 10, "native_web_search": True},
        },
        201,
    )
    p = m.ModelProfile.objects.get(pk=c["model_profile_id"])
    with pytest.raises(Problem, match="required_context_too_long"):
        provider._request(protocol, p, "请回复 OK")
    monkeypatch.setattr(provider, "complete", lambda *args: pytest.fail("unexpected dispatch"))
    author.call("POST", "/connections/" + c["id"] + "/test", status=422, key="limit")
    assert not m.IdempotencyRecord.objects.filter(request_key="limit").exists()


def test_task_counts_only_matching_replayed_thinking(model, settings):
    from worker import engine

    a = model
    settings.MODEL_ENDPOINTS = ("http://127.0.0.1:8123",)
    target = a.call(
        "POST",
        "/connections",
        {
            "name": "demo",
            "protocol": "anthropic_messages",
            "model_name": "demo",
            "endpoint": settings.MODEL_ENDPOINTS[0],
        },
        201,
    )
    pk = target["model_profile_id"]
    a.call("POST", a.b + "/tasks", a.payload | {"context_chars": 4096, "model_profile_id": pk}, 202)
    n = engine.claim()
    p = m.ModelProfile.objects.get(pk=pk)
    call = {"id": "a", "function": {"name": "search", "arguments": "{}"}}
    prompt = provider.ChatRequest(
        [
            {"role": "assistant", "tool_calls": [call]},
            {"role": "tool", "tool_call_id": "a", "content": "done"},
        ],
        [],
        {
            (p.id, p.lock_version, "a"): [
                {"type": "thinking", "thinking": "思" * 6000, "signature": "demo"}
            ]
        },
    )
    with pytest.raises(Problem, match="required_context_too_long"):
        engine.invoke_once(n, prompt)
    assert not a.calls and not m.ModelCall.objects.exists()
    call["id"] = "another"
    prompt.messages[1]["tool_call_id"] = "another"
    assert engine.invoke_once(n, prompt) == "候选"


@pytest.mark.parametrize("target", ["primary", "candidate", "fallback", "override"])
def test_writing_preview_pins_each_model(model, target):
    from tests.test_agent import workflow

    a = model
    payload = a.payload.copy()
    pk = a.profile
    if target != "primary":
        c = a.call("GET", "/connections")["items"][0]
        pk = a.call("POST", "/connections/" + c["id"] + "/profiles", {"model_name": "other"}, 201)[
            "id"
        ]
        if target == "candidate":
            payload["candidate_profile_ids"] = [pk]
        elif target == "fallback":
            payload["fallback_profile_id"] = pk
        else:
            payload.update(
                workflow_version_id=workflow(a, [{"id": "w", "type": "write_candidate"}]),
                overrides=[{"node": "w", "model_profile_id": pk}],
            )

    def preview():
        return a.call("POST", a.b + "/context/preview", payload)["context_hash"]

    old = preview()
    edit(a, pk, {"max_tokens": 4096})
    a.call("POST", a.b + "/tasks", payload | {"context_hash": old}, 409)
    assert not m.Task.objects.exists()
    fresh = payload | {"context_hash": preview()}
    job = a.call("POST", a.b + "/tasks", fresh, 202, key="submit")
    edit(a, pk, {"max_tokens": 8192})
    assert a.call("POST", a.b + "/tasks", fresh, 202, key="submit") == job
    assert m.Task.objects.count() == 1


def test_study_preview_pins_profile(model):
    from django.core.files.uploadedfile import SimpleUploadedFile

    a = model
    upload = SimpleUploadedFile("synth.txt", "第一章 合成样例。".encode())
    path = "/studies/" + a.call("POST", "/studies", {"file": upload}, upload=True)["study_id"]

    def preview():
        data = a.call("POST", path + "/preview", {"scope": "all", "model_profile_id": a.profile})
        return {"preview_id": data["preview_id"]}

    old = preview()
    edit(a, a.profile, {"max_tokens": 4096})
    a.call("POST", path + "/runs", old, 409)
    assert not m.Task.objects.exists() and not m.StudyRun.objects.exists()
    fresh = preview()
    edit(a, a.profile, {"max_tokens": 4096, "alias": "新名称"})
    a.call("POST", path + "/runs", fresh, 202)


def test_edit_between_preview_check_and_enqueue_rolls_back(model, monkeypatch):
    from worker import engine

    a = model
    saved = a.call("POST", a.b + "/context/preview", a.payload)
    submit = engine.submit

    def interleave(*args, **kwargs):
        edit(a, a.profile, OPTIONS)
        return submit(*args, **kwargs)

    monkeypatch.setattr(engine, "submit", interleave)
    a.call("POST", a.b + "/tasks", a.payload | {"context_hash": saved["context_hash"]}, 409)
    assert not m.Task.objects.exists() and not m.NodeRun.objects.exists()


def test_alias_keeps_probe_queue_and_candidate_valid(model):
    from worker import engine

    a = model
    c = a.call("GET", "/connections")["items"][0]
    a.call("POST", "/connections/" + c["id"] + "/test", key="probe")
    a.call("POST", a.b + "/tasks", a.payload, 202)
    updated = edit(a, a.profile, {"alias": "快写"})
    assert updated["lock_version"] > c["profiles"][0]["lock_version"]
    assert a.call("GET", "/connections")["items"][0]["tested_at"]
    a.call("POST", "/connections/" + c["id"] + "/test", key="probe")
    assert engine.tick() and len(a.calls) == 2
    candidate = m.Suggestion.objects.get()
    edit(a, a.profile, {"alias": "改名"})
    h = a.call("GET", a.c + "/draft")
    a.call("POST", a.b + f"/suggestions/{candidate.id}/apply", {}, etag=h["etag"])
    assert a.call("GET", a.c + "/draft")["plain_text"] == "候选"


def test_single_review_preview_binds_checks_and_effective_model(model):
    a = model
    data = a.payload | {"kind": "review", "checks": ["基础校对"]}
    preview = a.call("POST", a.b + "/context/preview", data)
    body = data | {"context_hash": preview["context_hash"]}
    a.call("POST", a.b + "/tasks", body | {"checks": ["文风一致性"]}, 409)
    edit(a, a.profile, {"alias": "审稿"})
    a.call("POST", a.b + "/tasks", body, 202)
    edit(a, a.profile, {"max_tokens": 4096})
    a.call("POST", a.b + "/tasks", body, 409)
    assert m.Task.objects.count() == 1


def test_native_search_and_fast_require_fresh_preview(model, settings):
    a = model
    c = a.call(
        "POST",
        "/connections",
        {
            "name": "search",
            "endpoint": settings.MODEL_ENDPOINTS[0],
            "model_name": "synth",
            "protocol": "openai_responses",
        },
        201,
    )
    pk = c["model_profile_id"]
    payload = a.payload | {"model_profile_id": pk}
    for options in ({"native_web_search": True}, {"native_web_search": True, "fast_mode": True}):
        view = a.call("POST", a.b + "/context/preview", payload)
        edit(a, pk, options)
        error = a.call(
            "POST", a.b + "/tasks", payload | {"context_hash": view["context_hash"]}, 409
        )
        assert error["code"] == "stale_context"
    assert not m.Task.objects.exists() and not a.calls


def test_question_preview_binds_model_and_preserves_receipts(model, settings):
    from tests.test_acceptance import finalize, save

    a = model
    save(a, a.c, "白帆靠岸。")
    finalize(a, a.c)
    pk = a.call(
        "POST",
        "/connections",
        {
            "name": "search",
            "model_name": "demo",
            "protocol": "openai_responses",
            "endpoint": settings.MODEL_ENDPOINTS[0],
        },
        201,
    )["model_profile_id"]
    url = a.b + "/questions"
    payload = {"question": "白帆", "through_chapter_id": a.ch, "model_profile_id": pk}

    def preview(enabled, fast):
        plan = a.call("POST", url + "/preview", payload)
        assert plan["target"]["endpoint"] == settings.MODEL_ENDPOINTS[0]
        assert plan["target"]["model_name"] == "demo"
        assert plan["target"]["settings"]["native_web_search"] == enabled
        assert plan["target"]["settings"]["fast_mode"] == fast
        return payload | {"preview_id": plan["preview_id"]}

    current = preview(False, False)
    for fast in (False, True):
        edit(a, pk, {"native_web_search": True, "fast_mode": fast})
        assert a.call("POST", url, current, 409)["code"] == "stale_question"
        current = preview(True, fast)
    a.call("POST", url, payload | {"preview_id": ""}, 409)
    assert not m.Task.objects.exists() and not m.QuestionScope.objects.exists()
    assert not m.Outbox.objects.exists() and not a.calls
    edit(a, pk, {"native_web_search": True, "fast_mode": True, "alias": "快问"})
    receipt = a.call("POST", url, current, key="asked")
    edit(a, pk, {})
    assert a.call("POST", url, current, key="asked") == receipt
    assert m.Task.objects.count() == m.QuestionScope.objects.count() == 1


def test_question_local_preview_needs_no_model_permission(author):
    a = author
    url = a.b + "/questions"
    body = {"question": "白帆", "through_chapter_id": a.ch}
    plan = a.call("POST", url + "/preview", body)
    assert plan["target"] is None
    assert a.call("POST", url, body | {"preview_id": plan["preview_id"]})["status"] == "completed"
    assert not m.Outbox.objects.exists()


def test_question_preview_checks_owner_and_external_permission(model):
    a = model
    url = a.b + "/questions"
    body = {"question": "白帆", "through_chapter_id": a.ch, "model_profile_id": a.profile}
    other = Author("second_writer").book()
    other.call("PATCH", other.p, {"external_allowed": True})
    other.call("POST", other.b + "/questions/preview", body | {"through_chapter_id": other.ch}, 404)
    plan = a.call("POST", url + "/preview", body)
    old = body | {"preview_id": plan["preview_id"]}
    a.call("PATCH", a.p, {"external_allowed": False})
    a.call("POST", url + "/preview", body, 403)
    a.call("POST", url, old, 403)
    a.call("PATCH", a.p, {"external_allowed": True})
    assert a.call("POST", url, old, 409)["code"] == "stale_question"
    assert not m.Task.objects.exists() and not m.QuestionScope.objects.exists()
    assert not a.calls and not m.Outbox.objects.exists()


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(
    "kind,code",
    [
        ("questions", "stale_question"),
        ("reviews", "stale_preview"),
        ("analysis", "stale_preview"),
        ("dialogue", "target_changed"),
        ("rolling", "target_changed"),
        ("redo", "target_changed"),
        ("extract", "target_changed"),
    ],
)
def test_version_change_at_enqueue_cannot_replace_confirmed_model(model, monkeypatch, kind, code):
    from tests.test_acceptance import save
    from worker import engine

    a = model
    save(a, a.c, "雾港。")
    url = a.b + "/" + kind
    params = {"model_profile_id": a.profile}
    if kind in ("reviews", "analysis", "questions"):
        if kind == "questions":
            params.update(question="雾", through_chapter_id=a.ch)
        else:
            params.update(scope="all")
            if kind == "reviews":
                params.update(checks=["基础校对"])
        token = "preview_id" if kind == "questions" else "preview_hash"
        params[token] = a.call("POST", url + "/preview", params)[token]
    elif kind == "dialogue":
        url = a.b + "/outline-proposals"
        params.update(
            mode="dialogue",
            title="港",
            body="灯",
            discussion={"endpoint_version": 1, "profile_version": 1},
        )
    elif kind == "rolling":
        url = a.b + "/outline-batches"
        params.update(chapter_ids=[a.ch], instruction="拟细纲")
    elif kind == "redo":
        plans = a.b + "/outline-proposals"
        item = a.call("POST", plans, {"mode": "free", "title": "港", "body": "灯"})
        part = {"item_id": item["id"], "lock_version": item["lock_version"], "label": "起"}
        draft = a.call("POST", plans + "/compose", {"title": "港", "parts": [part]})
        url = plans + "/" + draft["id"] + "/regenerate"
        params.update(lock_version=draft["lock_version"], labels=["起"], instruction="改写")
    else:
        a.call(
            "PUT",
            a.p + "/memory-policy",
            params | {"mode": "automatic", "extract_after_final": True},
        )
    submit = engine.submit

    def interleave(*args, **kwargs):
        with ThreadPoolExecutor(1) as pool:
            pool.submit(other_session, a, edit, a.profile, OPTIONS).result(timeout=5)
        return submit(*args, **kwargs)

    monkeypatch.setattr(engine, "submit", interleave)
    if kind == "extract":
        draft = a.call("GET", a.c + "/draft")
        result = a.call(
            "POST",
            a.c + "/finalizations",
            {"revision_id": draft["revision_id"]},
            etag=draft["etag"],
        )
        assert not result["extraction_task_id"] and result["extraction_error"] == code
        assert m.Finalization.objects.filter(revision_id=draft["revision_id"]).exists()
    else:
        assert a.call("POST", url, params, 409)["code"] == code
    assert m.ModelProfile.objects.get(id=a.profile).params["alias"] == OPTIONS["alias"]
    assert not a.calls and not m.ModelCall.objects.exists()
    assert not m.Task.objects.exists() and not m.Outbox.objects.exists()
    assert not m.QuestionScope.objects.exists() and not m.AnalysisItem.objects.exists()


def other_session(author, action, *args):
    other = copy(author)
    other.client = Client(enforce_csrf_checks=True)
    other.client.cookies.update(author.client.cookies)
    try:
        return action(other, *args)
    finally:
        connections.close_all()


def wait_for_lock(future):
    # 等待 PostgreSQL 确认另一事务被当前连接阻塞，不能只凭延时推断。
    deadline = monotonic() + 5
    with connection.cursor() as cursor:
        while True:
            cursor.execute(
                "SELECT EXISTS (SELECT FROM pg_locks WHERE NOT granted "
                "AND pg_backend_pid() = ANY(pg_blocking_pids(pid)))"
            )
            if cursor.fetchone()[0]:
                return
            assert not future.done(), f"另一事务提前结束 {future.result()}"
            assert monotonic() < deadline, "未检测到锁等待"
            sleep(0.01)


@pytest.mark.django_db(transaction=True)
def test_enqueue_waits_for_in_progress_edit_then_rechecks(model):
    from django.db import transaction

    a = model
    url = a.b + "/questions"
    body = {"question": "白帆", "through_chapter_id": a.ch, "model_profile_id": a.profile}
    body["preview_id"] = a.call("POST", url + "/preview", body)["preview_id"]
    with ThreadPoolExecutor(1) as pool:
        with transaction.atomic():
            edit(a, a.profile, OPTIONS)
            future = pool.submit(other_session, a, Author.call, "POST", url, body, 409)
            wait_for_lock(future)
        assert future.result(timeout=5)["code"] == "stale_question"
    assert not m.Task.objects.exists() and not m.QuestionScope.objects.exists()
    assert not m.Outbox.objects.exists() and not a.calls


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("target", ["question", "candidate", "fallback", "override"])
def test_profile_patch_waits_between_last_check_and_task_insert(
    model, settings, monkeypatch, target
):
    from tests.test_agent import workflow
    from worker import engine

    a = model
    pk = a.profile
    if target == "question":
        url = a.b + "/questions"
        body = {"question": "白帆", "through_chapter_id": a.ch, "model_profile_id": pk}
        body["preview_id"] = a.call("POST", url + "/preview", body)["preview_id"]
        status = 200
    else:
        url = a.b + "/tasks"
        status = 202
        body = a.payload.copy()
        pk = a.call(
            "POST",
            "/connections",
            {
                "name": "独立目标",
                "endpoint": settings.MODEL_ENDPOINTS[0],
                "model_name": "other",
            },
            201,
        )["model_profile_id"]
        if target == "candidate":
            body["candidate_profile_ids"] = [pk]
        elif target == "fallback":
            body["fallback_profile_id"] = pk
        else:
            body.update(
                workflow_version_id=workflow(a, [{"id": "w", "type": "write_candidate"}]),
                overrides=[{"node": "w", "model_profile_id": pk}],
            )
        body["context_hash"] = a.call("POST", a.b + "/context/preview", body)["context_hash"]

    def concurrent_edit(other):
        edit(other, pk, OPTIONS)
        return m.Task.objects.filter(owner_id=a.id, status="queued").count()

    insert = engine.add
    pending = []

    def interleave(cls, **fields):
        if cls is m.Task:
            # 已完成末次授权复核，但还没写入任务。确认另一连接确实在等当前事务。
            future = pool.submit(other_session, a, concurrent_edit)
            pending.append(future)
            wait_for_lock(future)
        return insert(cls, **fields)

    monkeypatch.setattr(engine, "add", interleave)
    with ThreadPoolExecutor(1) as pool:
        a.call("POST", url, body, status)
        assert len(pending) == 1 and pending[0].result(timeout=5) == 1
    assert m.ModelProfile.objects.get(pk=pk).params["alias"] == OPTIONS["alias"]
    assert not engine.tick()
    assert m.Task.objects.get().status == "stale"
    assert not a.calls and not m.ModelCall.objects.exists()
