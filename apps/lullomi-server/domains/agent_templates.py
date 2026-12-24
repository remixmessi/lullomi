"""从现有单章预设生成独立角色，只有显式选入的个人资源才绑定。"""

from typing import Literal
from uuid import UUID

from pydantic import Field

from common.agent import SOURCES
from common.db import actor, lock_project, replay, require
from common.web import Input, api
from worker.engine import lock_author

from .flows import AgentVersionIn, Version, save_version
from .presets import Preset, workflow

Role = Literal["outline", "writer", "continuity", "style"]
NAMES = {"outline": "星衍", "writer": "执笔", "continuity": "明鉴", "style": "清辞"}


def preset_graph():
    return workflow(Preset(collaboration="semi"))


@api.get("/agents/templates")
def agent_templates(request):
    return {
        "items": [
            {
                "key": n["id"],
                "title": NAMES[n["id"]],
                "type": n["type"],
                "prompt": n["prompt"],
                "context_sources": list(SOURCES),
            }
            for n in preset_graph()["nodes"]
            if n["id"] in NAMES
        ]
    }


class RoleBinding(Input):
    skill_ids: list[UUID] = Field(default_factory=list, max_length=32)
    model_profile_id: UUID | None = None


class RoleSet(Input):
    title: str = Field(min_length=1, max_length=130)
    project_id: UUID | None = None
    bindings: dict[Role, RoleBinding] = Field(default_factory=dict)


def create_team(uid, data):
    graph = preset_graph()
    versions = {}
    for node in graph["nodes"]:
        key = node["id"]
        if key not in NAMES:
            continue
        options = data.bindings.get(key, RoleBinding()).model_dump(mode="json", exclude_none=True)
        definition = {
            "prompt": node.pop("prompt"),
            "context_sources": list(SOURCES),
            "tools": [],
            **options,
        }
        role = save_version(
            uid,
            "agents",
            AgentVersionIn(
                project_id=data.project_id,
                title=data.title + " · " + NAMES[key],
                definition=definition,
            ),
        )
        versions[key] = str(role.id)
        node["agent_version_id"] = str(role.id)
    graph["nodes"].append({"id": "final_review", "type": "author_review"})
    graph["edges"].extend([[key, "final_review"] for key in ("continuity", "style")])
    flow = save_version(
        uid, "workflows", Version(title=data.title, project_id=data.project_id, definition=graph)
    )
    return {"workflow_version_id": flow.id, "versions": versions}


@api.post("/agents/teams")
def install_team(request, data: RoleSet):
    uid = request.user.id
    require(data.title.strip())
    with actor(uid):
        if data.project_id:
            lock_project(uid, data.project_id)
        lock_author(uid)
        return replay(request, data.model_dump(), lambda: create_team(uid, data))
