import json
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from cryptography.fernet import Fernet

from adapters import provider
from common.db import Problem
from domains.connections import metering

ENDPOINT = "http://127.0.0.1:8123/v1"
MODEL = "demo-model"


def model_connection(settings, protocol):
    if protocol == "anthropic_messages":
        endpoint = "http://127.0.0.1:8123"
    elif protocol == "google_interactions":
        endpoint = "http://127.0.0.1:8123/v1beta"
    else:
        endpoint = ENDPOINT
    if protocol == "google_vertex":
        endpoint = "http://127.0.0.1:8123/v1"
    settings.MODEL_KEY = Fernet.generate_key().decode()
    settings.MODEL_ENDPOINTS = (endpoint,)
    secret = Fernet(settings.MODEL_KEY.encode()).encrypt(b"synthetic-secret").decode()
    return (
        SimpleNamespace(endpoint=endpoint, protocol=protocol, secret_ref=secret),
        SimpleNamespace(model_name=MODEL),
    )


def run_stream(monkeypatch, settings, protocol, events, prompt="hello", session_id=None):
    conn, profile = model_connection(settings, protocol)
    captured = {}
    real_client = httpx.Client

    def serve(request):
        captured["request"] = request
        return httpx.Response(
            200,
            text="\n".join("data: " + json.dumps(event) for event in events),
            headers={"content-type": "text/event-stream"},
        )

    monkeypatch.setattr(
        provider.httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(serve), **kwargs),
    )
    deltas = []
    result = provider.complete(conn, profile, prompt, deltas.append, session_id=session_id)
    return result, captured["request"], deltas


@pytest.mark.parametrize(
    ("protocol", "path", "auth"),
    [
        ("openai_compatible", "/v1/chat/completions", ("authorization", "Bearer synthetic-secret")),
        ("opencode_go", "/v1/chat/completions", ("authorization", "Bearer synthetic-secret")),
        ("openai_responses", "/v1/responses", ("authorization", "Bearer synthetic-secret")),
        ("anthropic_messages", "/v1/messages", ("x-api-key", "synthetic-secret")),
        ("google_interactions", "/v1beta/interactions", ("x-goog-api-key", "synthetic-secret")),
        ("pi_messages", "/v1/messages", ("authorization", "Bearer synthetic-secret")),
        (
            "google_generative_ai",
            "/v1/models/demo-model:streamGenerateContent",
            ("x-goog-api-key", "synthetic-secret"),
        ),
        (
            "google_vertex",
            "/v1/publishers/google/models/demo-model:streamGenerateContent",
            ("x-goog-api-key", "synthetic-secret"),
        ),
    ],
)
def test_protocol_routes_authentication_and_request_shape(
    protocol, path, auth, settings, monkeypatch
):
    events = {
        "openai_compatible": [{"choices": [{"delta": {"content": "OK"}, "finish_reason": "stop"}]}],
        "opencode_go": [{"choices": [{"delta": {"content": "OK"}, "finish_reason": "stop"}]}],
        "openai_responses": [
            {"type": "response.output_text.delta", "delta": "OK"},
            {"type": "response.completed", "response": {"status": "completed"}},
        ],
        "anthropic_messages": [
            {"type": "message_start", "message": {"usage": {"input_tokens": 1}}},
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "OK"},
            },
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"}},
            {"type": "message_stop"},
        ],
        "pi_messages": [
            {"type": "start"},
            {"type": "text_start", "contentIndex": 0},
            {"type": "text_delta", "contentIndex": 0, "delta": "OK"},
            {"type": "text_end", "contentIndex": 0, "content": "OK"},
            {
                "type": "done",
                "reason": "stop",
                "usage": {"input": 3, "output": 1},
            },
        ],
        "google_generative_ai": [
            {
                "candidates": [
                    {
                        "index": 0,
                        "content": {"parts": [{"text": "OK"}]},
                        "finishReason": "STOP",
                    }
                ]
            }
        ],
        "google_vertex": [
            {
                "candidates": [
                    {
                        "index": 0,
                        "content": {"parts": [{"text": "OK"}]},
                        "finishReason": "STOP",
                    }
                ]
            }
        ],
        "google_interactions": [
            {
                "event_type": "interaction.created",
                "interaction": {"id": "int_1", "model": MODEL},
            },
            {"event_type": "step.delta", "delta": {"type": "text", "text": "OK"}},
            {
                "event_type": "interaction.completed",
                "interaction": {
                    "status": "completed",
                    "usage": {"total_input_tokens": 3, "total_output_tokens": 1},
                },
            },
        ],
    }[protocol]
    result, request, deltas = run_stream(monkeypatch, settings, protocol, events)

    assert result[0] == "OK" and deltas == ["OK"]
    assert request.url.path == path
    assert request.headers[auth[0]] == auth[1]
    if protocol in ("google_generative_ai", "google_interactions", "google_vertex"):
        assert request.url.query == b"alt=sse"
    if protocol == "google_interactions":
        assert request.headers["api-revision"] == "2026-05-20"
    if protocol == "opencode_go":
        assert request.headers["x-opencode-client"] == "lullomi"
        assert request.headers["user-agent"] == "lullomi/0.1.0"
        assert request.headers["x-opencode-session"]
    body = json.loads(request.content)
    if protocol in ("openai_compatible", "opencode_go"):
        assert body["model"] == MODEL and body["messages"] == [{"role": "user", "content": "hello"}]
    elif protocol == "openai_responses":
        assert body["model"] == MODEL and body["input"][0]["type"] == "message"
    elif protocol == "anthropic_messages":
        assert body["model"] == MODEL and body["max_tokens"] == 4096
        assert request.headers["anthropic-version"] == "2023-06-01"
    elif protocol in ("google_generative_ai", "google_vertex"):
        assert body["contents"][0]["parts"] == [{"text": "hello"}]
        assert request.url.query == b"alt=sse"
    elif protocol == "google_interactions":
        assert body["model"] == MODEL and body["store"] is False and body["stream"] is True
        assert body["input"] == [
            {"type": "user_input", "content": [{"type": "text", "text": "hello"}]}
        ]
        assert result[1] == {"prompt_tokens": 3, "completion_tokens": 1}
    else:
        assert body["model"] == MODEL
        assert body["context"]["messages"][0]["role"] == "user"
        assert body["options"] == {}
        assert result[1] == {"prompt_tokens": 3, "completion_tokens": 1}


def test_opencode_uses_task_session_id(settings, monkeypatch):
    _, request, _ = run_stream(
        monkeypatch,
        settings,
        "opencode_go",
        [{"choices": [{"delta": {"content": "OK"}, "finish_reason": "stop"}]}],
        session_id="task-session-1",
    )
    assert request.headers["x-opencode-session"] == "task-session-1"


def test_google_interactions_step_start_model_output_is_text(settings, monkeypatch):
    result, _, deltas = run_stream(
        monkeypatch,
        settings,
        "google_interactions",
        [
            {
                "event_type": "step.start",
                "step": {
                    "type": "model_output",
                    "content": [{"type": "text", "text": "来自 step.start"}],
                },
            },
            {
                "event_type": "interaction.completed",
                "interaction": {"status": "completed"},
            },
        ],
    )

    assert result == ("来自 step.start", {})
    assert deltas == ["来自 step.start"]


def test_google_vertex_uses_express_mode_endpoint(settings, monkeypatch):
    _, request, _ = run_stream(
        monkeypatch,
        settings,
        "google_vertex",
        [{"candidates": [{"content": {"parts": [{"text": "OK"}]}, "finishReason": "STOP"}]}],
    )
    assert request.url.host == "127.0.0.1"
    assert request.url.path == "/v1/publishers/google/models/demo-model:streamGenerateContent"


@pytest.mark.parametrize(
    "protocol",
    [
        "openai_compatible",
        "opencode_go",
        "openai_responses",
        "anthropic_messages",
        "google_generative_ai",
        "google_interactions",
        "google_vertex",
        "pi_messages",
    ],
)
def test_protocol_stream_tool_calls(protocol, settings, monkeypatch):
    tool = {
        "type": "function",
        "function": {
            "name": "search_notes",
            "description": "search",
            "parameters": {"type": "object", "properties": {}},
        },
    }
    prompt = provider.ChatRequest([{"role": "user", "content": "find"}], [tool])
    if protocol in ("openai_compatible", "opencode_go"):
        events = [
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [
                                {
                                    "index": 0,
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {"name": "search_notes", "arguments": '{"q":"灯"}'},
                                }
                            ]
                        },
                        "finish_reason": "tool_calls",
                    }
                ]
            }
        ]
    elif protocol == "openai_responses":
        events = [
            {
                "type": "response.output_item.added",
                "output_index": 0,
                "item": {
                    "type": "function_call",
                    "call_id": "call_1",
                    "name": "search_notes",
                    "arguments": "",
                },
            },
            {
                "type": "response.function_call_arguments.delta",
                "output_index": 0,
                "item_id": "fc_1",
                "delta": '{"q":',
            },
            {
                "type": "response.function_call_arguments.done",
                "output_index": 0,
                "item_id": "fc_1",
                "arguments": '{"q":"灯"}',
            },
            {
                "type": "response.completed",
                "response": {
                    "status": "completed",
                    "output": [
                        {
                            "type": "function_call",
                            "call_id": "call_1",
                            "name": "search_notes",
                            "arguments": '{"q":"灯"}',
                        }
                    ],
                },
            },
        ]
    elif protocol == "anthropic_messages":
        events = [
            {"type": "message_start", "message": {"usage": {"input_tokens": 2}}},
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"type": "tool_use", "id": "call_1", "name": "search_notes"},
            },
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "input_json_delta", "partial_json": '{"q":"灯"}'},
            },
            {"type": "message_delta", "delta": {"stop_reason": "tool_use"}},
            {"type": "message_stop"},
        ]
    elif protocol in ("google_generative_ai", "google_vertex"):
        events = [
            {
                "candidates": [
                    {
                        "index": 0,
                        "content": {
                            "parts": [
                                {"functionCall": {"name": "search_notes", "args": {"q": "灯"}}},
                                {"functionCall": {"name": "search_notes", "args": {"q": "雾"}}},
                            ]
                        },
                        "finishReason": "FUNCTION_CALL",
                    }
                ]
            }
        ]
    elif protocol == "google_interactions":
        events = [
            {
                "event_type": "step.start",
                "step": {
                    "type": "function_call",
                    "id": "call_1",
                    "name": "search_notes",
                    "arguments": {},
                },
            },
            {
                "event_type": "step.delta",
                "step_id": "call_1",
                "delta": {"type": "arguments_delta", "arguments": '{"q":"灯"}'},
            },
            {
                "event_type": "interaction.completed",
                "interaction": {"status": "requires_action"},
            },
        ]
    else:
        events = [
            {"type": "start"},
            {
                "type": "toolcall_start",
                "contentIndex": 0,
                "id": "call_1",
                "toolName": "search_notes",
            },
            {
                "type": "toolcall_delta",
                "contentIndex": 0,
                "delta": '{"q":"灯"}',
            },
            {
                "type": "toolcall_end",
                "contentIndex": 0,
                "toolCall": {
                    "type": "toolCall",
                    "id": "call_1",
                    "name": "search_notes",
                    "arguments": {"q": "灯"},
                },
            },
            {
                "type": "done",
                "reason": "toolUse",
                "usage": {"input": 2, "output": 3},
            },
        ]
    result, request, _ = run_stream(monkeypatch, settings, protocol, events, prompt)

    assert isinstance(result[0], provider.ToolBatch)
    calls = result[0].calls
    assert len(calls) == (2 if protocol in ("google_generative_ai", "google_vertex") else 1)
    assert calls[0]["function"]["name"] == "search_notes"
    assert json.loads(calls[0]["function"]["arguments"])["q"] in {"灯", "雾"}
    body = json.loads(request.content)
    if protocol == "pi_messages":
        assert body["context"]["messages"][0]["toolsAdded"][0] == {
            "name": "search_notes",
            "description": "search",
            "parameters": {"type": "object", "properties": {}},
        }
        assert body["options"] == {"toolChoice": "auto"}
    elif protocol == "google_interactions":
        assert body["tools"] == [
            {
                "type": "function",
                "name": "search_notes",
                "description": "search",
                "parameters": {"type": "object", "properties": {}},
            }
        ]
        assert body["generation_config"] == {
            "tool_choice": "auto",
            "stream_function_call_arguments": True,
        }
        assert body["input"][0] == {
            "type": "user_input",
            "content": [{"type": "text", "text": "find"}],
        }
    else:
        assert body.get("tools")


@pytest.mark.parametrize(
    "protocol",
    [
        "openai_compatible",
        "opencode_go",
        "openai_responses",
        "anthropic_messages",
        "google_generative_ai",
        "google_interactions",
        "google_vertex",
        "pi_messages",
    ],
)
def test_protocol_4xx_is_model_error(protocol, settings, monkeypatch):
    conn, profile = model_connection(settings, protocol)
    real_client = httpx.Client

    def serve(request):
        return httpx.Response(429, json={"error": {"message": "rate limited"}})

    monkeypatch.setattr(
        provider.httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(serve), **kwargs),
    )
    with pytest.raises(Problem) as caught:
        provider.complete(conn, profile, "hello", lambda _: None)
    assert (caught.value.status, caught.value.code) == (502, "model_error")


@pytest.mark.parametrize(
    "protocol",
    [
        "openai_compatible",
        "opencode_go",
        "openai_responses",
        "anthropic_messages",
        "google_generative_ai",
        "google_interactions",
        "google_vertex",
        "pi_messages",
    ],
)
def test_protocol_stream_interrupt_is_uncertain(protocol, settings, monkeypatch):
    events = {
        "openai_compatible": [{"choices": [{"delta": {"content": "partial"}}]}],
        "opencode_go": [{"choices": [{"delta": {"content": "partial"}}]}],
        "openai_responses": [{"type": "response.output_text.delta", "delta": "partial"}],
        "anthropic_messages": [{"type": "message_start", "message": {"usage": {}}}],
        "google_generative_ai": [
            {"candidates": [{"index": 0, "content": {"parts": [{"text": "partial"}]}}]}
        ],
        "google_interactions": [
            {"event_type": "step.delta", "delta": {"type": "text", "text": "partial"}}
        ],
        "google_vertex": [
            {"candidates": [{"index": 0, "content": {"parts": [{"text": "partial"}]}}]}
        ],
        "pi_messages": [
            {"type": "start"},
            {"type": "text_start", "contentIndex": 0},
            {"type": "text_delta", "contentIndex": 0, "delta": "partial"},
        ],
    }[protocol]
    with pytest.raises(EOFError):
        run_stream(monkeypatch, settings, protocol, events)


@pytest.mark.parametrize("protocol", provider.PROTOCOLS)
def test_protocol_non_stream_response(protocol, settings, monkeypatch):
    conn, profile = model_connection(settings, protocol)
    real_client = httpx.Client
    price = {"cost": 0.015, "currency": "USD", "extra": "private"}
    if protocol in ("openai_compatible", "opencode_go"):
        response_body = {
            "choices": [{"message": {"content": "OK"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 120, "completion_tokens": 30} | price,
        }
    elif protocol == "openai_responses":
        response_body = {
            "status": "completed",
            "output": [{"type": "message", "content": [{"type": "output_text", "text": "OK"}]}],
            "usage": {"input_tokens": 120, "output_tokens": 30} | price,
        }
    elif protocol == "anthropic_messages":
        response_body = {
            "stop_reason": "end_turn",
            "content": [{"type": "text", "text": "OK"}],
            "usage": {"input_tokens": 120, "output_tokens": 30} | price,
        }
    elif protocol == "pi_messages":
        response_body = {
            "reason": "stop",
            "content": [{"type": "text", "text": "OK"}],
            "usage": {"input": 120, "output": 30} | price,
        }
    elif protocol == "google_interactions":
        response_body = {
            "interaction": {
                "status": "completed",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": "OK"}],
                    }
                ],
                "usage": {"total_input_tokens": 120, "total_output_tokens": 30} | price,
            }
        }
    else:
        response_body = {
            "candidates": [
                {
                    "content": {"parts": [{"text": "OK"}]},
                    "finishReason": "STOP",
                }
            ],
            "usageMetadata": {"promptTokenCount": 120, "candidatesTokenCount": 30} | price,
        }

    def serve(request):
        return httpx.Response(200, json=response_body)

    monkeypatch.setattr(
        provider.httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(serve), **kwargs),
    )
    result, usage = provider.complete(conn, profile, "hello", lambda _: None)

    assert result == "OK"
    assert usage == {
        "prompt_tokens": 120,
        "completion_tokens": 30,
        "cost": 0.015,
        "currency": "USD",
    }
    for prices in [(None, None, None), (Decimal(1), Decimal(2), "USD")]:
        profile.input_price, profile.output_price, profile.currency = prices
        record = metering(profile, usage)
        assert (record["basis"], record["currency"], record["amount"]) == (
            "provider",
            "USD",
            Decimal("0.015"),
        )


def test_google_interactions_serializes_tool_history(settings, monkeypatch):
    prompt = provider.ChatRequest(
        [
            {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "search_notes",
                            "arguments": '{"q":"灯"}',
                        },
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "call_1", "content": "Found note"},
        ],
        [],
    )
    _, request, _ = run_stream(
        monkeypatch,
        settings,
        "google_interactions",
        [
            {
                "event_type": "interaction.completed",
                "interaction": {"status": "completed"},
            }
        ],
        prompt,
    )

    body = json.loads(request.content)
    assert body["input"] == [
        {
            "type": "function_call",
            "id": "call_1",
            "name": "search_notes",
            "arguments": {"q": "灯"},
        },
        {
            "type": "function_result",
            "call_id": "call_1",
            "name": "search_notes",
            "result": [{"type": "text", "text": "Found note"}],
            "is_error": False,
        },
    ]


@pytest.mark.parametrize(
    ("protocol", "path", "auth_header"),
    [
        ("openai_compatible", "/v1/models", "authorization"),
        ("anthropic_messages", "/v1/models", "x-api-key"),
        ("google_generative_ai", "/v1/models", "x-goog-api-key"),
        ("google_vertex", "/v1/publishers/google/models", "x-goog-api-key"),
    ],
)
def test_model_list_route_auth_and_normalization(
    protocol, path, auth_header, settings, monkeypatch
):
    conn, _ = model_connection(settings, protocol)
    captured = {}
    real_client = httpx.Client

    def serve(request):
        captured["request"] = request
        return httpx.Response(
            200, json={"data": [{"id": "model-a"}, {"id": "model-b", "name": "Model B"}]}
        )

    monkeypatch.setattr(
        provider.httpx,
        "Client",
        lambda **kwargs: real_client(transport=httpx.MockTransport(serve), **kwargs),
    )

    models = provider.list_models(conn)

    assert captured["request"].method == "GET"
    assert captured["request"].url.path == path
    assert captured["request"].headers[auth_header]
    assert models == [
        {"id": "model-a", "name": "model-a"},
        {"id": "model-b", "name": "model-b"},
    ]


def test_model_list_rejects_unsupported_pi_protocol(settings):
    conn, _ = model_connection(settings, "pi_messages")
    with pytest.raises(Problem, match="model_list_unsupported"):
        provider.list_models(conn)


def test_pi_messages_rejects_error_done_reason(settings, monkeypatch):
    with pytest.raises(Problem) as caught:
        run_stream(
            monkeypatch,
            settings,
            "pi_messages",
            [{"type": "start"}, {"type": "done", "reason": "error"}],
        )
    assert caught.value.code == "incomplete_response"


@pytest.mark.parametrize("protocol", ["openai_compatible", "opencode_go"])
@pytest.mark.parametrize("finish", ["length", "tool_calls"])
def test_nonstream_chat_tool_finish(protocol, finish, settings, monkeypatch):
    from common.agent import declarations

    conn, profile = model_connection(settings, protocol)
    prompt = provider.ChatRequest(
        [{"role": "user", "content": "find"}], declarations(["search_notes"])
    )
    call = {
        "id": "fixture_1",
        "type": "function",
        "function": {"name": "search_notes", "arguments": '{"query":"灯"}'},
    }
    choice = {"finish_reason": finish, "message": {"tool_calls": [call]}}
    usage = {"prompt_tokens": 120, "completion_tokens": 30, "cost": 0.015, "currency": "USD"}
    body = {"choices": [choice], "usage": usage | {"extra": "private"}}
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=body))
    client = httpx.Client
    monkeypatch.setattr(provider.httpx, "Client", lambda **kw: client(transport=transport, **kw))
    if finish == "length":
        with pytest.raises(Problem, match="incomplete_response") as caught:
            provider.complete(conn, profile, prompt, pytest.fail)
        assert caught.value.model_usage == usage
    else:
        batch, recorded = provider.complete(conn, profile, prompt, pytest.fail)
        assert recorded == usage
        assert batch.calls == [call]


def test_interrupted_stream_retains_partial_usage(settings, monkeypatch):
    with pytest.raises(EOFError) as caught:
        run_stream(
            monkeypatch,
            settings,
            "anthropic_messages",
            [
                {
                    "type": "message_start",
                    "message": {"usage": {"input_tokens": 120, "currency": "USD"}},
                },
                {"type": "message_delta", "usage": {"output_tokens": 30, "cost": 0.015}},
            ],
        )
    assert caught.value.model_usage == {
        "prompt_tokens": 120,
        "completion_tokens": 30,
        "cost": 0.015,
        "currency": "USD",
    }


@pytest.mark.parametrize(
    "price,basis,currency,amount",
    [
        ({"cost": 0, "currency": "cny"}, "provider", "CNY", Decimal(0)),
        ({"cost": "bad", "currency": "USD"}, "estimated", "USD", Decimal("0.00018")),
        ({"cost": 0.015, "currency": "?"}, "estimated", "USD", Decimal("0.00018")),
        ({}, "estimated", "USD", Decimal("0.00018")),
    ],
)
def test_stream_price_precedence(monkeypatch, settings, price, basis, currency, amount):
    usage = {"input_tokens": 120, "output_tokens": 30} | price
    (output, collected), _, _ = run_stream(
        monkeypatch,
        settings,
        "openai_responses",
        [
            {"type": "response.output_text.delta", "delta": "OK"},
            {"type": "response.completed", "response": {"status": "completed", "usage": usage}},
        ],
    )
    assert output == "OK"
    profile = SimpleNamespace(input_price=Decimal(1), output_price=Decimal(2), currency="USD")
    record = metering(profile, collected)
    assert (record["basis"], record["currency"], record["amount"]) == (basis, currency, amount)
    if basis == "estimated":
        profile.input_price = profile.output_price = profile.currency = None
        record = metering(profile, collected)
        assert record["basis"] == "unknown" and record["amount"] is record["currency"] is None


@pytest.mark.parametrize(
    "protocol", ["openai_responses", "google_interactions", "anthropic_messages"]
)
@pytest.mark.parametrize(
    "layout", ["outer_price", "inner_price", "nested_zero", "invalid_inner", "null_usage"]
)
def test_stream_merges_outer_and_nested_usage(protocol, layout, settings, monkeypatch):
    tokens = (
        {"total_input_tokens": 120, "total_output_tokens": 30}
        if protocol == "google_interactions"
        else {"input_tokens": 120, "output_tokens": 30}
    )
    price = {"cost": 0.015, "currency": "USD"}
    outer, inner = {
        "outer_price": (price, tokens),
        "inner_price": (tokens, price),
        "nested_zero": (tokens | price, {"cost": 0, "currency": None}),
        "invalid_inner": (tokens | price, {"cost": "not-money", "currency": "?"}),
        "null_usage": (tokens | price, None),
    }[layout]
    if protocol == "openai_responses":
        events = [
            {"type": "response.output_text.delta", "delta": "OK"},
            {
                "type": "response.completed",
                "usage": outer,
                "response": {"status": "completed", "usage": inner},
            },
        ]
    elif protocol == "google_interactions":
        events = [
            {"event_type": "step.delta", "delta": {"type": "text", "text": "OK"}},
            {
                "event_type": "interaction.completed",
                "usage": outer,
                "interaction": {"status": "completed", "usage": inner},
            },
        ]
    else:
        events = [
            {"type": "message_start", "usage": outer, "message": {"usage": inner}},
            {
                "type": "content_block_delta",
                "index": 0,
                "delta": {"type": "text_delta", "text": "OK"},
            },
            {"type": "message_stop"},
        ]

    (output, usage), _, _ = run_stream(monkeypatch, settings, protocol, events)
    assert output == "OK"
    cost = 0 if layout == "nested_zero" else 0.015
    assert usage == {
        "prompt_tokens": 120,
        "completion_tokens": 30,
        "cost": cost,
        "currency": "USD",
    }
    profile = SimpleNamespace(input_price=Decimal(1), output_price=Decimal(2), currency="USD")
    charge = metering(profile, usage)
    assert (charge["basis"], charge["currency"], charge["amount"]) == (
        "provider",
        "USD",
        Decimal(str(cost)),
    )


@pytest.mark.parametrize("protocol", ["google_generative_ai", "google_vertex"])
def test_private_thought_is_not_a_reply(monkeypatch, settings, protocol):
    events = [
        {
            "candidates": [
                {
                    "content": {
                        "parts": [{"thought": True, "text": "internal"}, {"text": "visible"}]
                    },
                    "finishReason": "STOP",
                }
            ]
        }
    ]
    result, _, deltas = run_stream(monkeypatch, settings, protocol, events)
    assert result[0] == "visible" and deltas == ["visible"]


@pytest.mark.parametrize("local", [False, True])
def test_search_stream_keeps_server_tools_out_of_local_batch(monkeypatch, settings, local):
    def start(index, kind, name):
        return {
            "type": "content_block_start",
            "index": index,
            "content_block": {"type": kind, "id": str(index), "name": name, "input": {}},
        }

    def fragment(index, value):
        return {
            "type": "content_block_delta",
            "index": index,
            "delta": {"type": "input_json_delta", "partial_json": value},
        }

    events = [
        start(0, "server_tool_use", "web_search"),
        fragment(0, '{"query":'),
        fragment(0, '"demo"}'),
        {"type": "content_block_stop", "index": 0},
        {
            "type": "content_block_start",
            "index": 1,
            "content_block": {"type": "web_search_tool_result", "tool_use_id": "0", "content": []},
        },
        {"type": "content_block_stop", "index": 1},
        {"type": "content_block_start", "index": 2, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 2, "delta": {"type": "text_delta", "text": "OK"}},
        {"type": "content_block_stop", "index": 2},
    ]
    if local:
        for i in range(3, 7):
            events.extend(
                [
                    start(i, "tool_use", "lookup"),
                    fragment(i, "{}"),
                    {"type": "content_block_stop", "index": i},
                ]
            )
    events.extend(
        [
            {
                "type": "message_delta",
                "delta": {"stop_reason": "tool_use" if local else "end_turn"},
            },
            {"type": "message_stop"},
        ]
    )
    prompt = provider.ChatRequest([{"role": "user", "content": "hello"}], []) if local else "hello"
    (result, _), _, deltas = run_stream(monkeypatch, settings, "anthropic_messages", events, prompt)
    if local:
        assert [c["id"] for c in result.calls] == ["3", "4", "5", "6"]
    else:
        assert result == "OK" and deltas == ["OK"]


@pytest.mark.parametrize("index", [1, True, -1])
def test_search_rejects_unregistered_delta(monkeypatch, settings, index):
    events = [
        {
            "type": "content_block_start",
            "index": 0,
            "content_block": {"type": "server_tool_use", "name": "web_search"},
        },
        {
            "type": "content_block_delta",
            "index": index,
            "delta": {"type": "input_json_delta", "partial_json": "{}"},
        },
        {"type": "message_stop"},
    ]
    with pytest.raises(Problem, match="invalid_tool_call"):
        run_stream(monkeypatch, settings, "anthropic_messages", events)


@pytest.mark.parametrize("count", [4, 5])
def test_responses_output_positions_are_not_call_counts(monkeypatch, settings, count):
    output = [{"type": "web_search_call"}]
    events = [{"type": "response.output_item.added", "output_index": 0, "item": output[0]}]
    for index in range(1, count + 1):
        call = {"type": "function_call", "call_id": str(index), "name": "lookup", "arguments": "{}"}
        output.append(call)
        events.extend(
            [
                {
                    "type": "response.output_item.added",
                    "output_index": index,
                    "item": call | {"arguments": ""},
                },
                {
                    "type": "response.function_call_arguments.delta",
                    "output_index": index,
                    "delta": "{}",
                },
                {"type": "response.output_item.done", "output_index": index, "item": call},
            ]
        )
    events.append({"type": "response.completed", "response": {"output": output}})
    prompt = provider.ChatRequest([{"role": "user", "content": "hello"}], [])
    if count == 5:
        with pytest.raises(Problem, match="invalid_tool_call"):
            run_stream(monkeypatch, settings, "openai_responses", events, prompt)
    else:
        (result, _), _, _ = run_stream(monkeypatch, settings, "openai_responses", events, prompt)
        assert [c["id"] for c in result.calls] == ["1", "2", "3", "4"]


def test_responses_delta_limit_uses_distinct_local_indexes():
    calls = {}
    for idx in (5, 5, 6, 7, 8):
        provider._response_delta_call(calls, {"output_index": idx})
    for idx in (9, -1, False):
        with pytest.raises(Problem, match="invalid_tool_call"):
            provider._response_delta_call(calls, {"output_index": idx})
