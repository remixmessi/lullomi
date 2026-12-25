"""将作者显式配置的参数映射到对应请求体，未设置时保留原协议默认。"""

from common.db import require
from common.model_settings import CHAT, ModelSettings

BUDGETS = {"minimal": 1024, "low": 2048, "medium": 4096, "high": 8192, "xhigh": 16384, "max": 32768}


def native_tools(protocol: str, settings: ModelSettings) -> list[dict]:
    if settings.native_web_search:
        if protocol == "openai_responses":
            return [{"type": "web_search"}]
        if protocol == "anthropic_messages":
            return [{"type": "web_search_20250305", "name": "web_search"}]
    return []


def apply_options(protocol: str, settings: ModelSettings, body: dict) -> None:
    level = settings.default_thinking_level
    if level == "omit":
        level = None
    limit = settings.max_tokens
    if tools := native_tools(protocol, settings):
        body.setdefault("tools", []).extend(tools)
    effort = {"off": "none", "max": "xhigh"}.get(level, level)
    if protocol in CHAT:
        if limit:
            body["max_tokens"] = limit
        if (
            level
            and settings.reasoning_effort != "omit"
            and (level != "off" or settings.reasoning_effort == "send")
        ):
            body["reasoning_effort"] = effort
    elif protocol == "openai_responses":
        if limit:
            body["max_output_tokens"] = limit
        if level:
            body["reasoning"] = {"effort": effort}
        if settings.fast_mode:
            body["service_tier"] = "priority"
    elif protocol == "anthropic_messages":
        if limit:
            body["max_tokens"] = limit
        if level == "off":
            body["thinking"] = {"type": "disabled"}
        elif level and settings.thinking_protocol == "adaptive":
            body["thinking"] = {"type": "adaptive"}
            body["output_config"] = {
                "effort": {"minimal": "low", "xhigh": "high"}.get(level, level)
            }
        elif level:
            require(body["max_tokens"] > 1024, 422, "invalid_token_limit")
            body["thinking"] = {
                "type": "enabled",
                # 窗口较小时给正文留出空间，兼顾标准思考最低预算。
                "budget_tokens": min(BUDGETS[level], max(1024, body["max_tokens"] // 2)),
            }
    elif protocol == "pi_messages":
        if limit:
            body["options"]["maxTokens"] = limit
        if level:
            body["options"]["reasoning"] = level
    elif protocol == "google_interactions":
        if limit:
            body.setdefault("generation_config", {})["max_output_tokens"] = limit
        if level:
            body.setdefault("generation_config", {})["thinking_level"] = {
                "off": "minimal",
                "xhigh": "high",
                "max": "high",
            }.get(level, level)
    elif protocol in ("google_generative_ai", "google_vertex"):
        if limit:
            body.setdefault("generationConfig", {})["maxOutputTokens"] = limit
        if level:
            body.setdefault("generationConfig", {})["thinkingConfig"] = (
                {"thinkingBudget": 0}
                if level == "off"
                else {"thinkingLevel": {"xhigh": "HIGH", "max": "HIGH"}.get(level, level.upper())}
            )
