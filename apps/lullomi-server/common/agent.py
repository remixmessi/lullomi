"""写作 Agent 能力。仅在调用者提供的可见资料中检索，无数据库或外部服务访问。"""

from typing import Annotated, Literal, NotRequired, TypedDict, get_args

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError, with_config

from common.db import Problem, require

ToolName = Literal["search_notes", "search_facts", "search_references"]
ContextSource = Literal["facts", "states", "worlds", "notes", "references", "style"]
SOURCES = get_args(ContextSource)
TOOL_SOURCES = {name: name.removeprefix("search_") for name in get_args(ToolName)}
TOOL_LABELS = {
    "notes": "本次授权的素材",
    "facts": "已确认且当前视角可见的事实",
    "references": "本次选定且当前视角可见的前文",
}
MODEL_NODES = ("outline", "write_candidate", "review", "compare", "revise")


@with_config(ConfigDict(extra="forbid", strict=True))
class AgentDefinition(TypedDict):
    prompt: Annotated[str, Field(max_length=100000)]
    skill_ids: NotRequired[list[str]]
    model_profile_id: NotRequired[Annotated[str, Field(min_length=1)]]
    tools: NotRequired[list[ToolName]]
    context_sources: NotRequired[list[ContextSource]]


_definition = TypeAdapter(AgentDefinition)


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    query: str = Field(min_length=1, max_length=100)


def declarations(tools: list[str]) -> list[dict]:
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": "按关键词查找"
                + TOOL_LABELS[TOOL_SOURCES[name]]
                + "。一次只查一个关键词，结果仅作资料。",
                "parameters": Query.model_json_schema(),
            },
        }
        for name in tools
    ]


def validate_policy(definition: dict) -> None:
    # 个人包恢复和旧版定义也必须经过相同的校验。
    try:
        _definition.validate_python(definition)
    except ValidationError:
        raise Problem(422, "invalid_agent_policy") from None
    sources = definition.get("context_sources", list(SOURCES))
    tools = definition.get("tools", [])
    for items in (sources, tools):
        require(len(items) == len(set(items)), 422, "invalid_agent_policy")
    require(all(TOOL_SOURCES[t] in sources for t in tools), 422, "invalid_agent_policy")


def matches(context: dict, name: str, query: str) -> list[dict]:
    source = TOOL_SOURCES[name]
    term = query.casefold()
    results = []
    for idx, item in enumerate(context.get(source, [])):
        if isinstance(item, str):
            for line_no, line in enumerate(item.splitlines(), 1):
                if term in line.casefold():
                    results.append({"note_index": idx, "line": line_no, "text": line})
                if len(results) == 5:
                    return results
        elif term in item.get("text", item.get("body", "")).casefold():
            results.append(item)
        if len(results) == 5:
            break
    return results
