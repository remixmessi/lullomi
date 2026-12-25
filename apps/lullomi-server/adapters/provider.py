"""模型协议适配。连接固定到通过校验的解析结果，不沿重定向转发凭据。"""

import ipaddress
import json
import socket
import time
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from urllib.parse import quote, urlsplit
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings

from common.db import Problem, encode, require
from common.model_settings import model_settings, runtime_version

from .live import model_stream
from .model_options import apply_options, native_tools


class ModelOutcomeUnknown(OSError):
    """模型可能已收到请求，不能自动改用备用模型。"""


PROTOCOLS = (
    "openai_compatible",
    "opencode_go",
    "openai_responses",
    "anthropic_messages",
    "google_generative_ai",
    "google_interactions",
    "google_vertex",
    "pi_messages",
)
GOOGLE_MODEL_MARKER = "__lullomi_model__"
OPENCODE_CLIENT = "lullomi"
OPENCODE_USER_AGENT = "lullomi/0.1.0"


def vault():
    try:
        return Fernet(settings.MODEL_KEY.encode())
    except (ValueError, TypeError):
        raise Problem(503, "model_key_missing", "未配置模型主密钥") from None


def address(endpoint, protocol="openai_compatible", resolve=True):
    try:
        u = urlsplit(endpoint)
        host = u.hostname
        port = u.port or (443 if u.scheme == "https" else 80)
        private = endpoint in settings.MODEL_ENDPOINTS
        require(
            host
            and not u.username
            and not u.password
            and not u.query
            and not u.fragment
            and u.scheme in ("http", "https")
            and (private or u.scheme == "https")
            and not any(x.isspace() or x in "\\%" for x in endpoint),
            422,
            "invalid_endpoint",
        )
        require(protocol in PROTOCOLS, 422, "unsupported_model_protocol")
        if not resolve:
            return
        ips = [
            ipaddress.ip_address(item[4][0])
            for item in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        ]
        require(
            ips and (private or all(item.is_global and not item.is_multicast for item in ips)),
            403,
            "endpoint_forbidden",
        )
        path = {
            "openai_compatible": "/chat/completions",
            "opencode_go": "/chat/completions",
            "openai_responses": "/responses",
            "anthropic_messages": (
                "/messages" if u.path.rstrip("/").endswith("/v1") else "/v1/messages"
            ),
            "google_generative_ai": f"/models/{GOOGLE_MODEL_MARKER}:streamGenerateContent",
            "google_interactions": "/interactions",
            "google_vertex": (
                f"/publishers/google/models/{GOOGLE_MODEL_MARKER}:streamGenerateContent"
            ),
            "pi_messages": "/messages",
        }[protocol]
        return (
            httpx.URL(endpoint.rstrip("/") + path).copy_with(host=str(ips[0])),
            u.netloc,
            host,
        )
    except (ValueError, OSError, httpx.InvalidURL):
        raise Problem(422, "invalid_endpoint", "模型目标不可用") from None


@dataclass(frozen=True)
class ChatRequest:
    messages: list[dict]
    tools: list[dict]
    # 仅本次工具循环共享，不放进可恢复历史、日志或其他协议的消息。
    thinking: dict[tuple, list[dict]] = field(default_factory=dict, repr=False, compare=False)


@dataclass(frozen=True)
class ToolBatch:
    calls: list[dict]


def append_calls(pending: dict, fragments: list) -> None:
    require(isinstance(fragments, list), 502, "invalid_tool_call")
    for fragment in fragments:
        require(isinstance(fragment, dict), 502, "invalid_tool_call")
        idx = fragment.get("index")
        require(type(idx) is int and 0 <= idx < 4, 502, "invalid_tool_call")
        call = pending.setdefault(
            idx, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}}
        )
        require(fragment.get("type", "function") == "function", 502, "invalid_tool_call")
        function = fragment.get("function", {})
        require(isinstance(function, dict), 502, "invalid_tool_call")
        for key, src, dest, limit in (
            ("id", fragment, call, 128),
            ("name", function, call["function"], 64),
            ("arguments", function, call["function"], 2048),
        ):
            piece = src.get(key, "")
            require(
                isinstance(piece, str) and len(dest[key]) + len(piece) <= limit,
                502,
                "invalid_tool_call",
            )
            dest[key] += piece


def _messages(prompt: str | ChatRequest) -> tuple[list[dict], list[dict]]:
    if isinstance(prompt, ChatRequest):
        return prompt.messages, prompt.tools
    return [{"role": "user", "content": prompt}], []


def _responses_messages(messages: list[dict]) -> list[dict]:
    result = []
    for message in messages:
        role = message.get("role")
        if role == "tool":
            result.append(
                {
                    "type": "function_call_output",
                    "call_id": message["tool_call_id"],
                    "output": message.get("content", ""),
                }
            )
            continue
        calls = (message.get("tool_calls") or []) if role == "assistant" else []
        content = message.get("content") or ""
        if content or not calls:
            wire_role = "developer" if role == "system" else role
            content_type = "output_text" if wire_role == "assistant" else "input_text"
            result.append(
                {
                    "type": "message",
                    "role": wire_role,
                    "content": [{"type": content_type, "text": content}],
                }
            )
        for call in calls:
            function = call.get("function", {})
            result.append(
                {
                    "type": "function_call",
                    "call_id": call.get("id", ""),
                    "name": function.get("name", ""),
                    "arguments": function.get("arguments", "{}"),
                }
            )
    return result


def _anthropic_messages(messages: list[dict], thinking: dict) -> tuple[str, list[dict]]:
    systems = []
    result = []
    for message in messages:
        role = message.get("role")
        if role == "system":
            systems.append(str(message.get("content") or ""))
        elif role == "tool":
            result.append(
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": message["tool_call_id"],
                            "content": message.get("content", ""),
                        }
                    ],
                }
            )
        elif role == "assistant" and message.get("tool_calls"):
            blocks = list(thinking.get(message["tool_calls"][0].get("id"), []))
            if message.get("content"):
                blocks.append({"type": "text", "text": message["content"]})
            for call in message["tool_calls"]:
                try:
                    args = json.loads(call["function"].get("arguments") or "{}")
                except (ValueError, TypeError):
                    raise Problem(422, "invalid_tool_history") from None
                blocks.append(
                    {
                        "type": "tool_use",
                        "id": call.get("id", ""),
                        "name": call["function"].get("name", ""),
                        "input": args,
                    }
                )
            result.append({"role": "assistant", "content": blocks})
        else:
            result.append({"role": role, "content": message.get("content") or ""})
    return "\n\n".join(item for item in systems if item), result


def _google_contents(messages: list[dict]) -> tuple[str, list[dict]]:
    systems = []
    result = []
    tool_names = {}
    for message in messages:
        role = message.get("role")
        if role == "system":
            systems.append(str(message.get("content") or ""))
        elif role == "tool":
            tool_id = message.get("tool_call_id", "")
            result.append(
                {
                    "role": "user",
                    "parts": [
                        {
                            "functionResponse": {
                                "name": tool_names.get(tool_id, message.get("name", "tool")),
                                "response": {"result": message.get("content", "")},
                            }
                        }
                    ],
                }
            )
        elif role == "assistant":
            parts = []
            if message.get("content"):
                parts.append({"text": message["content"]})
            for call in message.get("tool_calls", []):
                function = call.get("function", {})
                try:
                    args = json.loads(function.get("arguments") or "{}")
                except (ValueError, TypeError):
                    raise Problem(422, "invalid_tool_history") from None
                tool_id = call.get("id", "")
                tool_names[tool_id] = function.get("name", "")
                parts.append(
                    {
                        "functionCall": {
                            "name": function.get("name", ""),
                            "args": args,
                            "id": tool_id,
                        }
                    }
                )
            result.append({"role": "model", "parts": parts or [{"text": ""}]})
        else:
            result.append({"role": "user", "parts": [{"text": message.get("content") or ""}]})
    return "\n\n".join(item for item in systems if item), result


def _tool_definitions(protocol: str, tools: list[dict]) -> list[dict]:
    if protocol in ("openai_compatible", "opencode_go"):
        return tools
    converted = []
    for tool in tools:
        function = tool.get("function", {})
        declaration = {
            "name": function.get("name", ""),
            "description": function.get("description", ""),
            "parameters": function.get("parameters", {"type": "object"}),
        }
        if protocol in ("openai_responses", "google_interactions"):
            converted.append({"type": "function", **declaration})
        elif protocol == "anthropic_messages":
            converted.append(
                {
                    "name": declaration["name"],
                    "description": declaration["description"],
                    "input_schema": declaration["parameters"],
                }
            )
        else:
            converted.append(declaration)
    return converted


def _pi_content(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(
            item.get("text", "")
            for item in value
            if isinstance(item, dict) and item.get("type") == "text"
        )
    return str(value or "")


def _google_interactions(messages: list[dict]) -> tuple[str, list[dict]]:
    systems = []
    result = []
    tool_names = {}
    for message in messages:
        role = message.get("role")
        if role == "system":
            systems.append(_pi_content(message.get("content")))
        elif role == "tool":
            call_id = message.get("tool_call_id", "")
            result.append(
                {
                    "type": "function_result",
                    "call_id": call_id,
                    "name": message.get("name") or tool_names.get(call_id, "tool"),
                    "result": [{"type": "text", "text": _pi_content(message.get("content"))}],
                    "is_error": message.get("is_error", False),
                }
            )
        elif role == "assistant":
            text = _pi_content(message.get("content"))
            if text:
                result.append(
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": text}],
                    }
                )
            for call in message.get("tool_calls") or []:
                function = call.get("function") or {}
                try:
                    arguments = json.loads(function.get("arguments") or "{}")
                except (ValueError, TypeError):
                    raise Problem(422, "invalid_tool_history") from None
                require(isinstance(arguments, dict), 422, "invalid_tool_history")
                call_id = call.get("id", "")
                name = function.get("name", "")
                tool_names[call_id] = name
                result.append(
                    {
                        "type": "function_call",
                        "id": call_id,
                        "name": name,
                        "arguments": arguments,
                    }
                )
        else:
            result.append(
                {
                    "type": "user_input",
                    "content": [{"type": "text", "text": _pi_content(message.get("content"))}],
                }
            )
    return "\n\n".join(item for item in systems if item), result


def _pi_messages(messages: list[dict], tools: list[dict]) -> list[dict]:
    timestamp = int(time.time() * 1000)
    tool_names = {}
    result = []
    systems = []
    for message in messages:
        role = message.get("role")
        if role == "system":
            systems.append(_pi_content(message.get("content")))
            continue
        if role == "assistant":
            content = []
            text = _pi_content(message.get("content"))
            if text:
                content.append({"type": "text", "text": text})
            for call in message.get("tool_calls") or []:
                function = call.get("function") or {}
                call_id = call.get("id", "")
                name = function.get("name", "")
                try:
                    arguments = json.loads(function.get("arguments") or "{}")
                except (ValueError, TypeError):
                    raise Problem(422, "invalid_tool_history") from None
                require(isinstance(arguments, dict), 422, "invalid_tool_history")
                tool_names[call_id] = name
                content.append(
                    {"type": "toolCall", "id": call_id, "name": name, "arguments": arguments}
                )
            result.append({"role": "assistant", "content": content, "timestamp": timestamp})
        elif role == "tool":
            result.append(
                {
                    "role": "toolResult",
                    "toolCallId": message.get("tool_call_id", ""),
                    "toolName": message.get("name")
                    or tool_names.get(message.get("tool_call_id", ""), "tool"),
                    "content": [{"type": "text", "text": _pi_content(message.get("content"))}],
                    "isError": False,
                    "timestamp": timestamp,
                }
            )
        else:
            result.append(
                {
                    "role": "user",
                    "content": _pi_content(message.get("content")),
                    "timestamp": timestamp,
                }
            )
    system = "\n\n".join(item for item in systems if item)
    if system or tools:
        declarations = []
        for tool in tools:
            function = tool.get("function") or {}
            declarations.append(
                {
                    "name": function.get("name", ""),
                    "description": function.get("description", ""),
                    "parameters": function.get("parameters", {"type": "object"}),
                }
            )
        result.insert(
            0,
            {
                "role": "system",
                "content": system,
                "timestamp": timestamp,
                **({"toolsAdded": declarations} if declarations else {}),
            },
        )
    return result


def _thinking_block(block: dict) -> dict:
    if block["type"] == "redacted_thinking":
        data = block.get("data")
        require(isinstance(data, str) and 0 < len(data) <= 262144, 502, "invalid_response")
        return {"type": "redacted_thinking", "data": data}
    result = {"type": "thinking"}
    for key in ("thinking", "signature"):
        value = block.get(key, "")
        if key == "signature" and value is None:
            value = ""
        require(isinstance(value, str) and len(value) <= 262144, 502, "invalid_response")
        result[key] = value
    return result


def _replay_blocks(profile, prompt):
    if not isinstance(prompt, ChatRequest) or not prompt.thinking:
        return {}
    calls = {
        message["tool_calls"][0].get("id")
        for message in prompt.messages
        if message.get("role") == "assistant" and message.get("tool_calls")
    }
    return {
        call: blocks
        for (pk, version, call), blocks in prompt.thinking.items()
        if pk == profile.id and version == runtime_version(profile) and call in calls
    }


def context_size(protocol: str, profile, prompt: str | ChatRequest) -> int:
    # 沿用本地字符估算。仅计算此次目标实际携带的工具和思考回放。
    tools = native_tools(protocol, model_settings(profile))
    if isinstance(prompt, str):
        return len(prompt) + (len(encode(tools)) if tools else 0)
    payload = {"messages": prompt.messages, "tools": prompt.tools + tools}
    if protocol == "anthropic_messages" and (blocks := _replay_blocks(profile, prompt)):
        payload["thinking"] = blocks
    return len(encode(payload))


def check_window(protocol: str, profile, prompt: str | ChatRequest, task_limit=None) -> None:
    limit = model_settings(profile).input_limit
    if limit is None and task_limit is None:
        return
    size = context_size(protocol, profile, prompt)
    require(task_limit is None or size <= task_limit, 422, "required_context_too_long")
    require(
        limit is None or size <= limit,
        422,
        "required_context_too_long",
        "输入与预留输出超过模型上下文窗口",
    )


def _request(protocol: str, profile, prompt: str | ChatRequest) -> tuple[dict, str | None]:
    check_window(protocol, profile, prompt)
    body, suffix = _base_request(protocol, profile, prompt)
    apply_options(protocol, model_settings(profile), body)
    return body, suffix


def _base_request(protocol: str, profile, prompt: str | ChatRequest) -> tuple[dict, str | None]:
    messages, tools = _messages(prompt)
    if protocol in ("openai_compatible", "opencode_go"):
        body = {"model": profile.model_name, "stream": True, "messages": messages}
        if tools:
            body["tools"] = _tool_definitions(protocol, tools)
        return body, None
    if protocol == "openai_responses":
        body = {
            "model": profile.model_name,
            "stream": True,
            "store": False,
            "input": _responses_messages(messages),
        }
        if tools:
            body["tools"] = _tool_definitions(protocol, tools)
        return body, None
    if protocol == "anthropic_messages":
        system, converted = _anthropic_messages(messages, _replay_blocks(profile, prompt))
        body = {
            "model": profile.model_name,
            "max_tokens": 4096,
            "stream": True,
            "messages": converted,
        }
        if system:
            body["system"] = system
        if tools:
            body["tools"] = _tool_definitions(protocol, tools)
        return body, None
    if protocol == "pi_messages":
        body = {
            "model": profile.model_name,
            "context": {"messages": _pi_messages(messages, tools)},
            "options": {},
        }
        if tools:
            body["options"]["toolChoice"] = "auto"
        return body, None
    if protocol == "google_interactions":
        system, converted = _google_interactions(messages)
        body = {"model": profile.model_name, "input": converted, "store": False, "stream": True}
        if system:
            body["system_instruction"] = system
        if tools:
            body["tools"] = _tool_definitions(protocol, tools)
            body["generation_config"] = {
                "tool_choice": "auto",
                "stream_function_call_arguments": True,
            }
        return body, None
    system, contents = _google_contents(messages)
    body = {"contents": contents}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    if tools:
        body["tools"] = [{"functionDeclarations": _tool_definitions(protocol, tools)}]
    return body, quote(profile.model_name, safe="-_.")


def _usage(protocol: str, value: dict) -> dict:
    if protocol in ("openai_compatible", "opencode_go"):
        prompt, completion = "prompt_tokens", "completion_tokens"
    elif protocol == "pi_messages":
        prompt, completion = "input", "output"
    elif protocol == "google_interactions":
        prompt, completion = "total_input_tokens", "total_output_tokens"
    elif protocol in ("openai_responses", "anthropic_messages"):
        prompt, completion = "input_tokens", "output_tokens"
    else:
        prompt, completion = "promptTokenCount", "candidatesTokenCount"
    return {
        "prompt_tokens": value.get(prompt),
        "completion_tokens": value.get(completion),
        "cost": value.get("cost"),
        "currency": value.get("currency"),
    }


_USAGE_CONTAINER = {
    "openai_responses": "response",
    "anthropic_messages": "message",
    "google_interactions": "interaction",
}


def _collect_usage(protocol: str, current: dict, frame: dict) -> None:
    """先收集服务商的累计值，后续正文、工具或结束状态校验失败仍可计量。"""
    usage_key = (
        "usageMetadata" if protocol in ("google_generative_ai", "google_vertex") else "usage"
    )
    container = _USAGE_CONTAINER.get(protocol)
    source = frame.get(container) if container else None
    nested = source.get("usage") if isinstance(source, dict) else None
    # 同一帧先读外层，再用内层已提供的字段覆盖，保留另一层提供的其余字段。
    for value in (frame.get(usage_key), nested):
        if not isinstance(value, dict):
            continue
        for key, item in _usage(protocol, value).items():
            if _valid_usage_item(key, item):
                current[key] = item


def _valid_usage_item(key: str, item) -> bool:
    if key in ("prompt_tokens", "completion_tokens"):
        return type(item) is int and 0 <= item < 2**63
    if key == "currency":
        return isinstance(item, str) and item.isascii() and len(item) == 3 and item.isalpha()
    if key == "cost" and type(item) in (int, float, str):
        try:
            amount = Decimal(str(item))
            return amount.is_finite() and 0 <= amount < 10**14
        except InvalidOperation:
            return False
    return False


def _error_usage(protocol: str, usage: dict, response: httpx.Response) -> None:
    # 错误页只处理小型 JSON，读取或解析失败不改变原 HTTP 状态的重试规则。
    if "json" not in response.headers.get("content-type", "").lower():
        return
    body = bytearray()
    try:
        for chunk in response.iter_bytes():
            if len(body) + len(chunk) > 65536:
                return
            body.extend(chunk)
        frame = json.loads(body)
    except (ValueError, RecursionError, httpx.HTTPError, OSError):
        return
    if isinstance(frame, dict):
        _collect_usage(protocol, usage, frame)


def _response_call(item: dict, index: int) -> dict | None:
    if item.get("type") != "function_call":
        return None
    return {
        "id": item.get("call_id", item.get("id", f"response_call_{index}")),
        "type": "function",
        "function": {
            "name": item.get("name", ""),
            "arguments": item.get("arguments", "{}"),
        },
    }


def _interaction_tool_call(step: dict, index: int) -> dict:
    arguments = step.get("arguments", {})
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments or "{}")
        except (ValueError, TypeError):
            raise Problem(502, "invalid_tool_call") from None
    require(isinstance(arguments, dict), 502, "invalid_tool_call")
    encoded = json.dumps(arguments, separators=(",", ":"))
    require(len(encoded) <= 2048, 502, "invalid_tool_call")
    return {
        "id": step.get("id", f"interaction_call_{index}"),
        "type": "function",
        "function": {
            "name": step.get("name", ""),
            "arguments": encoded,
        },
    }


def _check_response_index(pending: dict, index: int) -> None:
    # output_index 还包含推理、联网等输出，只有本地函数占用调用名额。
    require(
        type(index) is int and index >= 0 and (index in pending or len(pending) < 4),
        502,
        "invalid_tool_call",
    )


def _record_response_item(pending: dict, item: dict, index: int) -> None:
    call = _response_call(item, index)
    if call is None:
        return
    _check_response_index(pending, index)
    pending[index] = call


def _response_delta_call(pending: dict, event: dict) -> dict:
    index = event.get("output_index", 0)
    _check_response_index(pending, index)
    call = pending.setdefault(
        index,
        {
            "id": event.get("call_id", event.get("item_id", f"response_call_{index}")),
            "type": "function",
            "function": {"name": event.get("name", ""), "arguments": ""},
        },
    )
    if event.get("call_id"):
        call["id"] = event["call_id"]
    if event.get("name"):
        call["function"]["name"] = event["name"]
    return call


def _response_done_call(pending: dict, event: dict) -> None:
    call = _response_delta_call(pending, event)
    arguments = event.get("arguments")
    if isinstance(arguments, str):
        call["function"]["arguments"] = arguments


def _finish_tool_batch(interactive: bool, calls: list[dict], usage: dict) -> tuple[ToolBatch, dict]:
    require(interactive, 502, "unexpected_tool_call")
    require(len(calls) <= 4, 502, "invalid_tool_call")
    return ToolBatch(calls), usage


def complete(
    conn, profile, prompt: str | ChatRequest, delta, session_id: str | None = None
) -> tuple[str | ToolBatch, dict]:
    usage = {}
    try:
        return _complete(conn, profile, prompt, delta, session_id, usage)
    except Exception as exc:
        # 保留原异常类型，调用方据此区分明确失败和结果不明，不能因此触发重发。
        if usage:
            exc.model_usage = usage
        raise


def _complete(conn, profile, prompt, delta, session_id, usage):
    protocol = getattr(conn, "protocol", None) or "openai_compatible"
    url, authority, host = address(conn.endpoint, protocol)
    headers = {"Host": authority, "Accept": "text/event-stream, application/json"}
    if protocol == "opencode_go":
        headers.update(
            {
                "x-opencode-client": OPENCODE_CLIENT,
                "User-Agent": OPENCODE_USER_AGENT,
                "x-opencode-session": session_id or str(uuid4()),
            }
        )
    if conn.secret_ref:
        try:
            secret = vault().decrypt(conn.secret_ref.encode()).decode()
        except InvalidToken:
            raise Problem(503, "model_key_invalid", "密钥不可用") from None
        if protocol == "anthropic_messages":
            headers["x-api-key"] = secret
            headers["anthropic-version"] = "2023-06-01"
        elif protocol in ("google_generative_ai", "google_interactions", "google_vertex"):
            headers["x-goog-api-key"] = secret
        else:
            headers["Authorization"] = "Bearer " + secret
    interactive = isinstance(prompt, ChatRequest)
    if protocol == "google_interactions":
        headers["Api-Revision"] = "2026-05-20"
    body, model_suffix = _request(protocol, profile, prompt)
    if protocol in ("google_generative_ai", "google_vertex"):
        url = url.copy_with(
            path=url.path.replace(GOOGLE_MODEL_MARKER, model_suffix), query=b"alt=sse"
        )
    elif protocol == "google_interactions":
        url = url.copy_with(query=b"alt=sse")
    parts = []
    done = False
    pending = {}
    pending_anthropic = {}
    server_tools = set()
    thinking = {}

    def start_thinking(index, block):
        require(
            type(index) is int
            and index >= 0
            and index not in thinking
            and index not in server_tools
            and index not in pending_anthropic
            and len(thinking) < 16,
            502,
            "invalid_response",
        )
        thinking[index] = _thinking_block(block)

    def remember_thinking(calls):
        if not interactive or not calls or not thinking:
            return
        allow = model_settings(profile).allow_empty_thinking_signature
        blocks = [
            block
            for _, block in sorted(thinking.items())
            if block["type"] == "redacted_thinking"
            or block["signature"]
            or (allow and block["thinking"])
        ]
        call_id = calls[0].get("id")
        if blocks and isinstance(call_id, str) and call_id:
            prompt.thinking[profile.id, runtime_version(profile), call_id] = blocks

    pi_blocks = {}
    pi_pending = {}
    pi_calls = {}
    google_calls = {}
    google_call_keys = {}
    interaction_calls = {}
    interaction_call_indexes = {}
    interaction_argument_deltas = set()
    interaction_completed = False
    response_done = False
    finish = None
    heartbeat = time.monotonic()
    poll = getattr(delta, "poll", None)
    emit_piece = not interactive or poll is not None
    with model_stream(url, headers, body, host, poll) as resp:
        if resp.status_code != 200:
            _error_usage(protocol, usage, resp)
            if resp.status_code in (400, 401, 403, 404, 405, 413, 415, 422, 429):
                raise Problem(502, "model_error", "模型服务拒绝请求")
            raise ModelOutcomeUnknown
        if "text/event-stream" not in resp.headers.get("content-type", ""):
            result = json.loads(resp.read())
            _collect_usage(protocol, usage, result)
            if result.get("error") is not None:
                raise ModelOutcomeUnknown
            if protocol in ("openai_compatible", "opencode_go"):
                choice = result["choices"][0]
                require(
                    isinstance(choice, dict) and isinstance(choice.get("message"), dict),
                    502,
                    "invalid_response",
                )
                message = choice["message"]
                finish = choice.get("finish_reason")
                out = message.get("content")
                calls = message.get("tool_calls", [])
                if calls:
                    require(finish in (None, "tool_calls"), 502, "incomplete_response")
            elif protocol == "openai_responses":
                response = result
                finish = "stop" if response.get("status") == "completed" else None
                out = "".join(
                    part.get("text", "")
                    for item in response.get("output", [])
                    if item.get("type") == "message"
                    for part in item.get("content", [])
                    if part.get("type") == "output_text"
                )
                calls = [
                    call
                    for index, item in enumerate(response.get("output", []))
                    if (call := _response_call(item, index)) is not None
                ]
            elif protocol == "anthropic_messages":
                finish = result.get("stop_reason")
                out = "".join(
                    item.get("text", "")
                    for item in result.get("content", [])
                    if item.get("type") == "text"
                )
                calls = [
                    {
                        "id": item.get("id", ""),
                        "type": "function",
                        "function": {
                            "name": item.get("name", ""),
                            "arguments": json.dumps(item.get("input", {}), separators=(",", ":")),
                        },
                    }
                    for item in result.get("content", [])
                    if item.get("type") == "tool_use"
                ]
                if interactive and calls:
                    for i, item in enumerate(result.get("content", [])):
                        if item.get("type") in ("thinking", "redacted_thinking"):
                            start_thinking(i, item)
                    remember_thinking(calls)
            elif protocol == "pi_messages":
                finish = result.get("reason")
                out = "".join(
                    item.get("text", "")
                    for item in result.get("content", [])
                    if item.get("type") == "text"
                )
                calls = [
                    {
                        "id": item.get("id", f"pi_call_{index}"),
                        "type": "function",
                        "function": {
                            "name": item.get("name", ""),
                            "arguments": json.dumps(
                                item.get("arguments", {}), separators=(",", ":")
                            ),
                        },
                    }
                    for index, item in enumerate(result.get("content", []))
                    if item.get("type") == "toolCall"
                ]
            elif protocol == "google_interactions":
                interaction = result.get("interaction") or result
                status = interaction.get("status")
                steps = interaction.get("steps") or result.get("steps") or []
                out = "".join(
                    part.get("text", "")
                    for step in steps
                    if step.get("type") == "model_output"
                    for part in step.get("content", [])
                    if part.get("type") == "text"
                )
                calls = []
                for index, step in enumerate(steps):
                    if step.get("type") != "function_call":
                        continue
                    arguments = step.get("arguments", {})
                    if isinstance(arguments, str):
                        try:
                            arguments = json.loads(arguments or "{}")
                        except (ValueError, TypeError):
                            raise Problem(502, "invalid_tool_call") from None
                    require(isinstance(arguments, dict), 502, "invalid_tool_call")
                    calls.append(
                        {
                            "id": step.get("id", f"interaction_call_{index}"),
                            "type": "function",
                            "function": {
                                "name": step.get("name", ""),
                                "arguments": json.dumps(arguments, separators=(",", ":")),
                            },
                        }
                    )
                if status == "incomplete":
                    finish = "length"
                elif status in ("completed", "requires_action"):
                    finish = "toolUse" if calls else "stop"
                else:
                    finish = status
            else:
                candidate = result.get("candidates", [{}])[0]
                finish = candidate.get("finishReason")
                parts_wire = candidate.get("content", {}).get("parts", [])
                out = "".join(
                    item.get("text", "") for item in parts_wire if not item.get("thought")
                )
                calls = [
                    {
                        "id": item["functionCall"].get("id", f"google_call_{index}"),
                        "type": "function",
                        "function": {
                            "name": item["functionCall"].get("name", ""),
                            "arguments": json.dumps(
                                item["functionCall"].get("args", {}), separators=(",", ":")
                            ),
                        },
                    }
                    for index, item in enumerate(parts_wire)
                    if item.get("functionCall") and not item.get("thought")
                ]
            if calls:
                return _finish_tool_batch(interactive, calls, usage)
            require(
                finish in (None, "stop", "end_turn", "STOP", "length", "toolUse"),
                502,
                "incomplete_response",
            )
            if isinstance(out, str) and out:
                delta(out)
            return out or "", usage
        for line in resp.iter_lines():
            if interactive and time.monotonic() - heartbeat >= 30:
                delta(None)
                heartbeat = time.monotonic()
            if not isinstance(line, str):
                line = line.decode()
            if not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if raw == "[DONE]":
                done = True
                break
            event = json.loads(raw)
            _collect_usage(protocol, usage, event)
            if event.get("error") is not None:
                raise ModelOutcomeUnknown
            if protocol in ("openai_compatible", "opencode_go"):
                for choice in event.get("choices", []):
                    require(choice.get("index", 0) == 0, 502, "unexpected_choice")
                    chunk = choice.get("delta") or {}
                    if chunk.get("tool_calls"):
                        require(interactive, 502, "unexpected_tool_call")
                        append_calls(pending, chunk["tool_calls"])
                    piece = chunk.get("content") or ""
                    if piece:
                        parts.append(piece)
                        if emit_piece:
                            delta(piece)
                    if choice.get("finish_reason"):
                        finish = choice["finish_reason"]
                        done = True
            elif protocol == "openai_responses":
                kind = event.get("type")
                if kind in ("response.failed", "response.incomplete", "error"):
                    raise ModelOutcomeUnknown
                if kind == "response.output_text.delta":
                    piece = event.get("delta", "")
                    parts.append(piece)
                    if emit_piece:
                        delta(piece)
                elif kind == "response.function_call_arguments.delta":
                    call = _response_delta_call(pending, event)
                    call["function"]["arguments"] += event.get("delta", "")
                    require(len(call["function"]["arguments"]) <= 2048, 502, "invalid_tool_call")
                elif kind == "response.function_call_arguments.done":
                    _response_done_call(pending, event)
                elif kind in ("response.output_item.added", "response.output_item.done"):
                    _record_response_item(
                        pending, event.get("item") or {}, event.get("output_index", len(pending))
                    )
                elif kind == "response.completed":
                    response_done = True
                    response = event.get("response") or {}
                    for index, item in enumerate(response.get("output", [])):
                        _record_response_item(pending, item, index)
            elif protocol == "anthropic_messages":
                kind = event.get("type")
                if kind == "error":
                    raise ModelOutcomeUnknown
                if kind == "message_delta":
                    finish = (event.get("delta") or {}).get("stop_reason") or finish
                elif kind == "content_block_start":
                    block = event.get("content_block") or {}
                    if interactive and block.get("type") in ("thinking", "redacted_thinking"):
                        start_thinking(event.get("index"), block)
                    elif block.get("type") in ("tool_use", "server_tool_use"):
                        index = event.get("index")
                        require(
                            type(index) is int
                            and index >= 0
                            and index not in thinking
                            and index not in server_tools
                            and index not in pending_anthropic,
                            502,
                            "invalid_tool_call",
                        )
                        if block["type"] == "server_tool_use":
                            server_tools.add(index)
                            continue
                        require(len(pending_anthropic) < 4, 502, "invalid_tool_call")
                        pending_anthropic[index] = {
                            "id": block.get("id", ""),
                            "type": "function",
                            "function": {"name": block.get("name", ""), "arguments": ""},
                        }
                elif kind == "content_block_stop":
                    index = event.get("index")
                    require(type(index) is int and index >= 0, 502, "invalid_response")
                    server_tools.discard(index)
                elif kind == "content_block_delta":
                    index = event.get("index")
                    block_delta = event.get("delta") or {}
                    if interactive and block_delta.get("type") in (
                        "thinking_delta",
                        "signature_delta",
                    ):
                        key = block_delta["type"].removesuffix("_delta")
                        piece = block_delta.get(key, "")
                        require(
                            type(index) is int
                            and index in thinking
                            and thinking[index]["type"] == "thinking"
                            and isinstance(piece, str)
                            and len(thinking[index][key]) + len(piece) <= 262144,
                            502,
                            "invalid_response",
                        )
                        thinking[index][key] += piece
                    elif block_delta.get("type") == "text_delta":
                        piece = block_delta.get("text", "")
                        parts.append(piece)
                        if emit_piece:
                            delta(piece)
                    elif block_delta.get("type") == "input_json_delta":
                        piece = block_delta.get("partial_json")
                        require(
                            type(index) is int and isinstance(piece, str), 502, "invalid_tool_call"
                        )
                        if index in server_tools:
                            # 托管搜索由服务商执行，不拼接或回放为本地调用。
                            continue
                        require(index in pending_anthropic, 502, "invalid_tool_call")
                        arguments = pending_anthropic[index]["function"]["arguments"] + piece
                        require(len(arguments) <= 2048, 502, "invalid_tool_call")
                        pending_anthropic[index]["function"]["arguments"] = arguments
                elif kind == "message_stop":
                    done = True
            elif protocol == "pi_messages":
                kind = event.get("type")
                if kind == "error":
                    raise ModelOutcomeUnknown
                if kind == "start":
                    continue
                if kind == "done":
                    finish = event.get("reason")
                    require(
                        finish in ("stop", "length", "toolUse"),
                        502,
                        "incomplete_response",
                    )
                    require(not pi_pending, 502, "invalid_tool_call")
                    done = True
                    continue
                index = event.get("contentIndex")
                require(type(index) is int and 0 <= index < 4, 502, "invalid_tool_call")
                if kind == "text_start":
                    require(index not in pi_blocks, 502, "invalid_tool_call")
                    pi_blocks[index] = "text"
                elif kind == "text_delta":
                    require(pi_blocks.get(index) == "text", 502, "invalid_tool_call")
                    piece = event.get("delta", "")
                    require(isinstance(piece, str), 502, "invalid_response")
                    if piece:
                        parts.append(piece)
                        if emit_piece:
                            delta(piece)
                elif kind == "text_end":
                    require(pi_blocks.get(index) == "text", 502, "invalid_tool_call")
                    require(
                        isinstance(event.get("content", ""), str),
                        502,
                        "invalid_response",
                    )
                elif kind == "toolcall_start":
                    require(
                        interactive and index not in pi_blocks,
                        502,
                        "unexpected_tool_call",
                    )
                    call_id = event.get("id", "")
                    name = event.get("toolName", "")
                    require(
                        isinstance(call_id, str) and isinstance(name, str),
                        502,
                        "invalid_tool_call",
                    )
                    pi_blocks[index] = "tool"
                    pi_pending[index] = {
                        "id": call_id,
                        "type": "function",
                        "function": {"name": name, "arguments": ""},
                    }
                elif kind == "toolcall_delta":
                    require(index in pi_pending, 502, "invalid_tool_call")
                    piece = event.get("delta", "")
                    require(
                        isinstance(piece, str)
                        and len(pi_pending[index]["function"]["arguments"]) + len(piece) <= 2048,
                        502,
                        "invalid_tool_call",
                    )
                    pi_pending[index]["function"]["arguments"] += piece
                elif kind == "toolcall_end":
                    require(index in pi_pending, 502, "invalid_tool_call")
                    wire = event.get("toolCall") or {}
                    require(
                        isinstance(wire, dict)
                        and wire.get("type") == "toolCall"
                        and wire.get("id") == pi_pending[index]["id"]
                        and wire.get("name") == pi_pending[index]["function"]["name"],
                        502,
                        "invalid_tool_call",
                    )
                    arguments = wire.get("arguments", {})
                    require(isinstance(arguments, dict), 502, "invalid_tool_call")
                    encoded = json.dumps(arguments, separators=(",", ":"))
                    require(len(encoded) <= 2048, 502, "invalid_tool_call")
                    call = pi_pending.pop(index)
                    call["function"]["arguments"] = encoded
                    pi_calls[index] = call
            elif protocol == "google_interactions":
                kind = event.get("event_type") or event.get("type")
                if kind == "error":
                    raise ModelOutcomeUnknown
                if kind == "interaction.created":
                    continue
                if kind == "step.start":
                    step = event.get("step") or {}
                    if step.get("type") == "model_output":
                        piece = "".join(
                            item.get("text", "")
                            for item in step.get("content", [])
                            if item.get("type") == "text"
                        )
                        if piece:
                            parts.append(piece)
                            if emit_piece:
                                delta(piece)
                    elif step.get("type") == "function_call":
                        require(interactive, 502, "unexpected_tool_call")
                        index = event.get("index", len(interaction_calls))
                        require(type(index) is int and 0 <= index < 4, 502, "invalid_tool_call")
                        call = _interaction_tool_call(step, index)
                        interaction_calls[index] = call
                        interaction_call_indexes[call["id"]] = index
                elif kind == "step.delta":
                    delta_event = event.get("delta") or {}
                    delta_type = delta_event.get("type")
                    if delta_type == "text":
                        piece = delta_event.get("text", "")
                        require(isinstance(piece, str), 502, "invalid_response")
                        if piece:
                            parts.append(piece)
                            if emit_piece:
                                delta(piece)
                    elif delta_type in ("arguments", "arguments_delta"):
                        require(interactive, 502, "unexpected_tool_call")
                        call_id = delta_event.get("id") or event.get("step_id")
                        index = interaction_call_indexes.get(call_id)
                        if index is None:
                            index = event.get("index", len(interaction_calls))
                            require(
                                type(index) is int and 0 <= index < 4,
                                502,
                                "invalid_tool_call",
                            )
                            call_id = call_id or f"interaction_call_{index}"
                            interaction_call_indexes[call_id] = index
                            interaction_calls[index] = {
                                "id": call_id,
                                "type": "function",
                                "function": {
                                    "name": delta_event.get("name", ""),
                                    "arguments": "",
                                },
                            }
                        call = interaction_calls[index]
                        if call_id not in interaction_argument_deltas:
                            call["function"]["arguments"] = ""
                            interaction_argument_deltas.add(call_id)
                        if delta_event.get("name"):
                            call["function"]["name"] = delta_event["name"]
                        piece = delta_event.get("arguments") or delta_event.get("text") or ""
                        require(
                            isinstance(piece, str)
                            and len(call["function"]["arguments"]) + len(piece) <= 2048,
                            502,
                            "invalid_tool_call",
                        )
                        call["function"]["arguments"] += piece
                elif kind == "step.stop":
                    step = event.get("step") or {}
                    if step.get("type") == "function_call":
                        index = event.get("index", len(interaction_calls))
                        require(type(index) is int and 0 <= index < 4, 502, "invalid_tool_call")
                        call = _interaction_tool_call(step, index)
                        if call["id"] not in interaction_argument_deltas:
                            interaction_calls[index] = call
                        interaction_call_indexes[call["id"]] = index
                elif kind in ("interaction.completed", "interaction.complete"):
                    interaction = event.get("interaction") or event
                    status = interaction.get("status", "completed")
                    if status == "incomplete":
                        finish = "length"
                    elif status in ("completed", "requires_action"):
                        finish = "tool_calls" if interaction_calls else "stop"
                    else:
                        finish = status
                    interaction_completed = True
                    done = True
                else:
                    raise Problem(502, "invalid_response", "模型返回了无法识别的事件")
            else:
                for candidate in event.get("candidates", []):
                    require(candidate.get("index", 0) == 0, 502, "unexpected_choice")
                    candidate_index = candidate.get("index", 0)
                    for part_index, item in enumerate(
                        candidate.get("content", {}).get("parts", [])
                    ):
                        if item.get("thought"):
                            continue
                        piece = item.get("text") or ""
                        if piece:
                            parts.append(piece)
                            if emit_piece:
                                delta(piece)
                        function_call = item.get("functionCall")
                        if function_call:
                            require(interactive, 502, "unexpected_tool_call")
                            key = function_call.get("id") or (candidate_index, part_index)
                            index = google_call_keys.setdefault(key, len(google_call_keys))
                            require(index < 4, 502, "invalid_tool_call")
                            arguments = json.dumps(
                                function_call.get("args", {}), separators=(",", ":")
                            )
                            require(len(arguments) <= 2048, 502, "invalid_tool_call")
                            google_calls[index] = {
                                "id": function_call.get("id") or f"google_call_{index}",
                                "type": "function",
                                "function": {
                                    "name": function_call.get("name", ""),
                                    "arguments": arguments,
                                },
                            }
                    if candidate.get("finishReason"):
                        finish = candidate["finishReason"]
                        done = True
    if protocol == "openai_responses":
        done = done or response_done
        if not done:
            raise EOFError("stream interrupted")
        if pending:
            return _finish_tool_batch(
                interactive, [pending[index] for index in sorted(pending)], usage
            )
        require(not finish or finish in ("stop",), 502, "incomplete_response")
    elif protocol == "anthropic_messages":
        if not done:
            raise EOFError("stream interrupted")
        require(finish in (None, "end_turn", "tool_use"), 502, "incomplete_response")
        if pending_anthropic:
            calls = []
            for index in sorted(pending_anthropic):
                call = pending_anthropic[index]
                if not call["function"]["arguments"]:
                    call["function"]["arguments"] = "{}"
                calls.append(call)
            remember_thinking(calls)
            return _finish_tool_batch(interactive, calls, usage)
    elif protocol in ("google_generative_ai", "google_vertex"):
        if not done:
            raise EOFError("stream interrupted")
        require(finish in (None, "STOP", "FUNCTION_CALL", "OTHER"), 502, "incomplete_response")
        if google_calls:
            return _finish_tool_batch(
                interactive, [google_calls[index] for index in sorted(google_calls)], usage
            )
    elif protocol == "google_interactions":
        if not interaction_completed:
            raise EOFError("stream interrupted")
        require(finish in ("stop", "tool_calls", "length"), 502, "incomplete_response")
        if interaction_calls:
            return _finish_tool_batch(
                interactive,
                [interaction_calls[index] for index in sorted(interaction_calls)],
                usage,
            )
    elif protocol == "pi_messages":
        if not done:
            raise EOFError("stream interrupted")
        if pi_calls:
            return _finish_tool_batch(
                interactive, [pi_calls[index] for index in sorted(pi_calls)], usage
            )
        require(finish in (None, "stop", "length"), 502, "incomplete_response")
    else:
        if not done:
            raise EOFError("stream interrupted")
        if pending or finish == "tool_calls":
            require(
                interactive
                and finish in (None, "tool_calls")
                and sorted(pending) == list(range(len(pending))),
                502,
                "invalid_tool_call",
            )
            return ToolBatch([pending[index] for index in sorted(pending)]), usage
        require(finish in (None, "stop"), 502, "incomplete_response")
    text = "".join(parts)
    if not emit_piece and text:
        delta(text)
    return text, usage


def _list_models(endpoint: str, protocol: str, secret: str | None) -> list[dict[str, str]]:
    base_url, authority, host = address(endpoint, protocol)
    endpoint_path = urlsplit(endpoint).path.rstrip("/")
    paths = {
        "openai_compatible": "/models",
        "opencode_go": "/models",
        "openai_responses": "/models",
        "anthropic_messages": "/models" if endpoint_path.endswith("/v1") else "/v1/models",
        "google_generative_ai": "/models",
        "google_interactions": "/models",
        "google_vertex": "/publishers/google/models",
    }
    require(
        protocol in paths,
        422,
        "model_list_unsupported",
        "此协议未定义模型列表接口，请手动填写模型名称",
    )
    url = base_url.copy_with(path=endpoint_path + paths[protocol], query=b"")
    headers = {"Host": authority, "Accept": "application/json"}
    if secret:
        if protocol == "anthropic_messages":
            headers.update({"x-api-key": secret, "anthropic-version": "2023-06-01"})
        elif protocol in ("google_generative_ai", "google_interactions", "google_vertex"):
            headers["x-goog-api-key"] = secret
        else:
            headers["Authorization"] = "Bearer " + secret
    try:
        with (
            httpx.Client(trust_env=False, follow_redirects=False, timeout=20) as client,
            client.stream(
                "GET", url, headers=headers, extensions={"sni_hostname": host}
            ) as response,
        ):
            if response.status_code != 200:
                raise Problem(502, "model_list_failed", "模型服务未能返回模型列表")
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                require(len(content) <= 1_000_000, 502, "model_list_invalid")
        payload = json.loads(content)
    except Problem:
        raise
    except httpx.HTTPError:
        raise Problem(502, "model_list_failed", "模型服务暂时无法连接") from None
    except ValueError:
        raise Problem(502, "model_list_invalid", "模型服务返回的列表格式无效") from None
    items = payload.get("data", payload.get("models", [])) if isinstance(payload, dict) else []
    require(isinstance(items, list), 502, "model_list_invalid")
    result = []
    for item in items[:1000]:
        if not isinstance(item, dict):
            continue
        model_id = item.get("id") or item.get("name")
        if protocol == "google_generative_ai" and isinstance(model_id, str):
            model_id = model_id.removeprefix("models/")
        if protocol == "google_vertex" and isinstance(model_id, str):
            model_id = model_id.removeprefix("publishers/google/models/")
        if isinstance(model_id, str) and 0 < len(model_id) <= 200 and model_id.isprintable():
            display_name = item.get("displayName")
            result.append(
                {
                    "id": model_id,
                    "name": display_name if isinstance(display_name, str) else model_id,
                }
            )
    return result


def list_models(conn) -> list[dict[str, str]]:
    protocol = getattr(conn, "protocol", None) or "openai_compatible"
    secret = None
    if conn.secret_ref:
        try:
            secret = vault().decrypt(conn.secret_ref.encode()).decode()
        except InvalidToken:
            raise Problem(503, "model_key_invalid", "密钥不可用") from None
    return _list_models(conn.endpoint, protocol, secret)


def list_models_for_config(endpoint: str, protocol: str, secret: str) -> list[dict[str, str]]:
    require(secret, 422, "model_key_missing", "请先填写此连接的密钥")
    return _list_models(endpoint.rstrip("/"), protocol, secret)
