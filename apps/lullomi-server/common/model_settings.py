"""每个模型的私有配置。只在应用边界转换已有的 params 和 abilities。"""

from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .db import require

Level = Literal["off", "minimal", "low", "medium", "high", "xhigh", "max"]
CHAT = ("openai_compatible", "opencode_go")
CAPABILITIES = (
    "supports_images",
    "supports_documents",
    "available_for_subagents",
    "native_web_search",
    "fast_mode",
    "allow_empty_thinking_signature",
)


class ModelSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    alias: str = Field("", max_length=60)
    context_window: int | None = Field(None, gt=0, le=2147483647)
    max_tokens: int | None = Field(None, gt=0, le=2147483647)
    thinking_levels: list[Level] = Field(default_factory=list, max_length=7)
    default_thinking_level: Level | Literal["omit"] | None = None
    thinking_protocol: Literal["legacy", "adaptive"] = "legacy"
    reasoning_effort: Literal["auto", "send", "omit"] = "auto"
    supports_images: bool = False
    supports_documents: bool = False
    available_for_subagents: bool = False
    native_web_search: bool = False
    fast_mode: bool = False
    allow_empty_thinking_signature: bool = False

    @model_validator(mode="after")
    def validate_settings(self):
        if not self.alias.isprintable():
            raise ValueError("别名不能含控制字符")
        if self.context_window and self.max_tokens and self.max_tokens >= self.context_window:
            raise ValueError("最大输出须小于上下文窗口")
        levels = self.thinking_levels
        if len(levels) != len(set(levels)):
            raise ValueError("思考等级不能重复")
        levels.sort(key=get_args(Level).index)
        if self.default_thinking_level is None:
            self.default_thinking_level = levels[0] if levels else None
        elif self.default_thinking_level not in levels and not (
            self.default_thinking_level == "omit" and any(x != "off" for x in levels)
        ):
            raise ValueError("默认思考等级未启用")
        return self

    def insufficient_budget(self, protocol: str) -> bool:
        return (
            protocol == "anthropic_messages"
            and self.thinking_protocol == "legacy"
            and self.default_thinking_level not in (None, "off", "omit")
            and self.max_tokens is not None
            and self.max_tokens <= 1024
        )

    @property
    def input_limit(self) -> int | None:
        if self.context_window is None:
            return None
        return self.context_window - (self.max_tokens or 0)

    def for_protocol(self, protocol: str):
        # 更换协议时移除不再适用的选项，避免日后切回时无意开启。
        return self.model_copy(
            update={
                "default_thinking_level": "omit"
                if self.insufficient_budget(protocol)
                else self.default_thinking_level,
                "reasoning_effort": self.reasoning_effort if protocol in CHAT else "auto",
                "native_web_search": self.native_web_search
                and protocol in ("openai_responses", "anthropic_messages"),
                "fast_mode": self.fast_mode and protocol == "openai_responses",
                "allow_empty_thinking_signature": self.allow_empty_thinking_signature
                and protocol == "anthropic_messages",
            }
        )

    def storage(self, protocol: str, current=None) -> dict:
        require(
            not self.insufficient_budget(protocol),
            422,
            "invalid_token_limit",
            "标准思考的最大输出须超过 1024",
        )
        require(
            self == self.for_protocol(protocol),
            422,
            "unsupported_model_option",
            "此协议不支持所选能力或参数",
        )
        params = {
            k: v
            for k, v in (current.params if current else {}).items()
            if k not in ModelSettings.model_fields and k != "_runtime_version"
        }
        params.update(self.model_dump(exclude=set(CAPABILITIES), exclude_defaults=True))
        abilities = [
            x for x in (current.abilities if current else ["chat"]) if x not in CAPABILITIES
        ]
        abilities.extend(key for key in CAPABILITIES if getattr(self, key))
        return {"params": params, "abilities": abilities}


def runtime_version(profile) -> int:
    # 旧记录及最近一次实质配置变更沿用行版本，连续改名期间保留该值。
    return getattr(profile, "params", {}).get("_runtime_version", profile.lock_version)


def matches_version(profile, version: int) -> bool:
    # 客户端持有的是读取时的行版本。只接受其后没有实质变更的版本。
    return runtime_version(profile) <= version <= profile.lock_version


def model_settings(profile) -> ModelSettings:
    params = getattr(profile, "params", {})
    abilities = getattr(profile, "abilities", [])
    return ModelSettings.model_validate(
        {
            key: key in abilities if key in CAPABILITIES else params[key]
            for key in ModelSettings.model_fields
            if key in CAPABILITIES or key in params
        }
    )
