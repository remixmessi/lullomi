"""审稿开关、选择范围与按项恢复。"""

import json
from uuid import UUID

from ninja import Status
from pydantic import Field

from common.db import (
    SYSTEM,
    active,
    actor,
    add,
    branch,
    change,
    digest,
    encode,
    one,
    replay,
    require,
    scope,
)
from common.web import B, Input, api
from worker import engine

from . import models as m
from . import services as s
from .connections import permission, profile
from .resources import context

CHECKS = (
    "基础校对",
    "AI 痕迹",
    "文风一致性",
    "人物一致性",
    "剧情逻辑",
    "世界观",
    "时空",
    "角色认知",
    "伏笔",
    "商业性",
    "情绪节奏",
    "读者模拟",
)


class BatchReview(Input):
    preview_hash: str | None = Field(
        None, pattern=r"^[0-9a-f]{64}$", exclude_if=lambda v: v is None
    )
    scope: str
    chapter_ids: list[UUID] = Field(default_factory=list)
    volume_id: UUID | None = None
    checks: list[str] = Field(min_length=1)
    instruction: str = "逐项审稿"
    model_profile_id: UUID


def prepare(b, params, ids):
    checks = params.get("checks") or ["基础校对"]
    require(set(checks) <= set(CHECKS) and len(set(checks)) == len(checks))
    require(ids and len(set(ids)) == len(ids))
    params["checks"] = checks
    params["targets"] = []
    for pk in ids:
        h = s.head(b, pk)
        selection = params.get("selection")
        if selection:
            require(
                len(selection) == 2
                and len(ids) == 1
                and 0 <= selection[0] < selection[1] <= len(s.draft(h)["plain_text"])
            )
        params["targets"].append([str(pk), str(h.draft_id)])


@api.get("/review-checks")
def checks(request):
    return {"items": CHECKS}


def review_plan(b, data):
    permission(b.owner_id, b.project_id)
    connection, model = profile(b.owner_id, data.model_profile_id)
    params = data.model_dump(mode="json", exclude={"preview_hash"})
    require(
        data.scope in ("all", "selected", "volume")
        and bool(data.volume_id) == (data.scope == "volume")
        and bool(data.chapter_ids) == (data.scope == "selected")
    )
    chapters = active(m.Chapter, **scope(b)).order_by("sort_key", "id")
    if data.volume_id:
        one(m.Volume, **scope(b), id=data.volume_id)
        chapters = chapters.filter(volume_id=data.volume_id)
    prepare(b, params, data.chapter_ids or list(chapters.values_list("id", flat=True)))
    return params, digest(
        [b.id, b.order_version, params, connection.endpoint_version, model.lock_version]
    )


@api.post(B + "/reviews/preview")
def review_preview(request, project_id: UUID, branch_id: UUID, data: BatchReview):
    params, token = review_plan(branch(request.user.id, project_id, branch_id), data)
    return {"preview_hash": token, "chapter_ids": [row[0] for row in params["targets"]]}


@api.post(B + "/reviews", response={202: dict})
def batch_review(request, project_id: UUID, branch_id: UUID, data: BatchReview):
    uid = request.user.id
    with actor(uid):
        b = branch(uid, project_id, branch_id, True)

        def submit():
            params, token = review_plan(b, data)
            require(data.preview_hash is None or data.preview_hash == token, 409, "stale_preview")
            t = engine.submit(
                uid, params, "review", digest([request.path, request.headers["Idempotency-Key"]]), b
            )
            return {"task_id": t.id, "total": len(params["targets"]) * len(data.checks)}

        return Status(202, replay(request, data.model_dump(mode="json"), submit))


def execute(n, t, b):
    refs = t.input_refs
    for pk, rid in refs["targets"]:

        def guard(pk=pk, rid=rid):
            require(str(s.head(b, pk).draft_id) == rid, 409, "stale_revision")

        guard()
        rev = one(m.Revision, **scope(b), chapter_id=pk, id=rid)
        start, end = refs.get("selection") or [0, len(rev.plain_text)]
        text = rev.plain_text[start:end]
        if not text.strip():
            continue
        for check in refs["checks"]:
            if active(
                m.ReviewIssue, **scope(b), task_id=t.id, revision_id=rid, kind=check
            ).exists():
                continue
            prompt = encode(
                {
                    "task": "只审核指定项，输出 JSON 对象 comment、quote 和可选 replacement。引文照录，主观评价仅作建议。",
                    "check": check,
                    "instruction": refs["instruction"],
                    "text": text,
                    "context": context(b, refs),
                }
            )
            out = engine.invoke(n, prompt, guard=guard)
            try:
                result = json.loads(out)
            except ValueError:
                result = {}
            if not isinstance(result, dict):
                result = {}
            quote = result.get("quote")
            verified = isinstance(quote, str) and bool(quote) and text.count(quote) == 1
            evidence = {"comment": result.get("comment", out), "verified": verified}
            if verified:
                pos = start + text.index(quote)
                evidence.update(
                    quote=quote,
                    start=pos,
                    end=pos + len(quote),
                    replacement=result.get("replacement"),
                )
            with actor(SYSTEM):
                task, _ = engine.current(n)
                guard()
                add(
                    m.ReviewIssue,
                    **scope(b),
                    task_id=t.id,
                    node_run_id=n.id,
                    chapter_id=pk,
                    revision_id=rid,
                    kind=check,
                    evidence_refs=evidence,
                    severity="suggestion",
                    disposition="pending",
                )
                engine.event(task, "review_completed", {"chapter_id": pk, "check": check})
    with actor(SYSTEM):
        task, _ = engine.current(n)
        change(n, status="completed")
        engine.mark(task, "completed")
