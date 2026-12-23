"""把个人写作预设保存为普通流程版本。预设自身不领取任何写作权限。"""

import json
import re
from typing import Literal
from uuid import UUID

from pydantic import Field, StrictBool

from common.db import Problem, branch, fields, require
from common.web import C, Input, api

from . import services as s
from .flows import NAMES, Version, save_version
from .review import CHECKS


class Preset(Input):
    title: str = Field("单章创作", min_length=1, max_length=160)
    project_id: UUID | None = None
    mode: Literal["fast", "standard", "deep"] = "standard"
    collaboration: Literal["auto", "semi", "guided", "custom"] = "auto"
    pauses: list[Literal["outline", "scenes", "writer", "reviews", "revise"]] = Field(
        default_factory=list
    )
    planning: StrictBool = True
    reviewers: list[Literal["continuity", "style"]] = Field(
        default_factory=lambda: ["continuity", "style"]
    )
    revision_checks: list[str] = Field(default_factory=list, max_length=12)


def workflow(data: Preset) -> dict:
    require(bool(data.pauses) == (data.collaboration == "custom"))
    for items in (data.pauses, data.reviewers, data.revision_checks):
        require(len(set(items)) == len(items))
    require(set(data.revision_checks) <= set(CHECKS))
    require(not data.revision_checks or (data.mode != "fast" and data.reviewers))
    require(
        data.collaboration != "semi" or (data.planning and data.mode != "fast"),
        422,
        "outline_required",
    )
    nodes, edges = [], []
    stages = set()

    def step(key, kind, inputs, **extra):
        nodes.append({"id": key, "type": kind, "inputs": inputs, **extra})
        edges.extend([[src, key] for src in inputs.values()])
        return key

    def pause(stage, inputs):
        stages.add(stage)
        if (
            data.collaboration == "guided"
            or (stage == "outline" and data.collaboration == "semi")
            or stage in data.pauses
        ):
            return step(
                "confirm_" + stage,
                "author_confirm",
                inputs,
                optional=stage in ("reviews", "revise"),
            )
        return None

    inputs = {}
    if data.mode != "fast" and data.planning:
        outline = step(
            "outline",
            "outline",
            {},
            prompt="星衍。按本章指令和获准资料设计场景、转折与章末悬念。保留锁定的情节。",
        )
        inputs["outline"] = pause("outline", {"text": outline}) or outline
    if data.mode == "deep":
        scenes = step(
            "scenes",
            "outline",
            inputs,
            prompt="星衍。逐场景列出动作、视角、冲突和过渡，不扩展到下一章。",
        )
        inputs = {"scenes": pause("scenes", {"text": scenes}) or scenes}
    writer = step(
        "writer",
        "write_candidate",
        inputs,
        prompt="执笔。按本章要求和已确认的计划逐场景写作并衔接，只输出本次授权范围的正文。",
    )
    writer = pause("writer", {"text": writer}) or writer
    reviews = {}
    roles = {
        "continuity": "明鉴。核对记忆、人物所知与情节，标明证据缺口。",
        "style": "清辞。核对文风、节奏、语言和对白。",
    }
    if data.mode != "fast":
        for name in data.reviewers:
            prompt = (
                roles[name]
                + "按候选顺序逐稿检查，返回 JSON 数组。每项含从零开始的候选索引 candidate_index、检查项 check 与意见 comment，无问题返回空数组。检查项取自"
                + "、".join(CHECKS)
            )
            reviews[name] = step(
                name, "review", {"candidate": writer}, prompt=prompt, optional=True
            )
    if reviews:
        gate = pause("reviews", reviews)
        if data.revision_checks:
            revised = step(
                "revise",
                "revise",
                {"candidate": writer, **reviews},
                rounds=2 if data.mode == "deep" else 1,
                revision_checks=data.revision_checks,
                prompt="执笔。只处理已授权的审核意见，保留锁定内容。每轮只返回本稿修订后的正文。",
            )
            if gate:
                edges.append([gate, revised])
            pause("revise", {"text": revised})
    require(set(data.pauses) <= stages)
    return {"nodes": nodes, "edges": edges, "mode": data.mode, "collaboration": data.collaboration}


@api.post("/workflows/presets")
def create_preset(request, data: Preset):
    version = Version(title=data.title, project_id=data.project_id, definition=workflow(data))
    return fields(save_version(request.user.id, "workflows", version), NAMES)


def revision_input(node: dict, values: dict, index: int, count: int) -> dict:
    """只让本候选、所选检查项的意见进入修订。审核不完整时保留原稿。"""
    issues = []
    for key, output in values.items():
        if key == "candidate":
            continue
        try:
            rows = json.loads(output)
        except (TypeError, ValueError) as exc:
            raise Problem(422, "invalid_review") from exc
        require(isinstance(rows, list), 422, "invalid_review")
        for row in rows:
            require(
                isinstance(row, dict)
                and isinstance(row.get("comment"), str)
                and row["comment"].strip()
                and row.get("check") in CHECKS,
                422,
                "invalid_review",
            )
            target = row.get("candidate_index", 0 if count == 1 else None)
            require(type(target) is int and 0 <= target < count, 422, "invalid_review")
            if target == index and row["check"] in node["revision_checks"]:
                issues.append({"check": row["check"], "comment": row["comment"]})
    return {"candidate": values["candidate"], "issues": issues}


class LocalCheck(Input):
    base_revision_id: UUID


@api.post(C + "/proofreading")
def proofreading(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, data: LocalCheck):
    b = branch(request.user.id, project_id, branch_id)
    h = s.head(b, chapter_id)
    require(h.draft_id == data.base_revision_id, 409, "stale_revision")
    text = s.draft(h)["plain_text"]
    issues = []

    def issue(start, end, kind):
        issues.append({"start": start, "end": end, "kind": kind})

    for match in re.finditer(r"([，。、；：])\1+|[ \t]+$", text, re.MULTILINE):
        issue(*match.span(), "punctuation" if match[1] else "trailing_space")
    pairs = {"“": "”", "‘": "’", "（": "）", "《": "》", "「": "」", "『": "』"}
    stack = []
    for pos, ch in enumerate(text):
        if ch in pairs:
            stack.append((pos, pairs[ch]))
        elif ch in pairs.values():
            if stack and stack[-1][1] == ch:
                stack.pop()
            else:
                issue(pos, pos + 1, "unpaired")
    for pos, _ in stack:
        issue(pos, pos + 1, "unpaired")
    issues.sort(key=lambda row: row["start"])
    return {"revision_id": h.draft_id, "items": issues[:500], "truncated": len(issues) > 500}
