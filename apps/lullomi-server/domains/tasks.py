import asyncio
import json
from typing import Literal
from uuid import UUID

from asgiref.sync import sync_to_async
from django.db.models import OuterRef, Subquery
from django.http import StreamingHttpResponse
from django.utils.timezone import now
from ninja import Status
from pydantic import Field, StrictBool

from common.agent import ToolName
from common.db import (
    Problem,
    active,
    actor,
    branch,
    change,
    digest,
    encode,
    fields,
    one,
    page,
    replay,
    require,
    scope,
)
from common.web import B, C, Input, T, api
from worker import engine

from . import models as m
from . import services as s
from .connections import permission, profile
from .flows import check_sources, prepare_plan, preview_nodes
from .memory import Analysis, analyze


class AnalyzeTask(Analysis):
    kind: Literal["analyze_history"]


class Override(Input):
    node: str
    model_profile_id: UUID


class ReferencePassage(Input):
    chapter_id: UUID
    revision_id: UUID
    paragraph_id: UUID


class TaskIn(Input):
    reference_passage: ReferencePassage | None = Field(None, exclude_if=lambda v: v is None)
    cursor: int | None = Field(None, ge=0, strict=True, exclude_if=lambda v: v is None)
    feedback_suggestion_id: UUID | None = Field(None, exclude_if=lambda v: v is None)
    allowed_tools: list[ToolName] = Field(default_factory=list, max_length=3)
    max_tool_rounds: int = Field(0, ge=0, le=4, strict=True)
    overrides: list[Override] = Field(default_factory=list)
    kind: str
    chapter_id: UUID
    base_revision_id: UUID
    model_profile_id: UUID
    instruction: str = Field(min_length=1, max_length=10000)
    workflow_version_id: UUID | None = None
    locked_paragraphs: list[UUID] = Field(default_factory=list)
    asset_ids: list[UUID] = Field(default_factory=list)
    reference_chapter_ids: list[UUID] = Field(default_factory=list, max_length=200)
    context_hash: str | None = Field(None, pattern="^[0-9a-f]{64}$")
    context_chars: int = Field(64000, ge=1024, le=1000000)
    asset_query: str | None = Field(None, min_length=1, max_length=200)
    style_profile_id: UUID | None = None
    scene: str = "general"
    through_chapter_id: UUID | None = None
    viewpoint_id: UUID | None = None
    fact_ids: list[UUID] = Field(default_factory=list)
    world_ids: list[UUID] = Field(default_factory=list, max_length=32)
    entity_ids: list[UUID] = Field(default_factory=list, max_length=100)
    story_time: int | None = None
    excluded_ids: list[UUID] = Field(default_factory=list)
    checks: list[str] = Field(default_factory=list)
    selection: tuple[int, int] | None = None
    fallback_profile_id: UUID | None = None
    candidate_profile_ids: list[UUID] = Field(default_factory=list, max_length=4)
    candidate_count: int = Field(1, ge=1, le=4)
    max_revision_rounds: int = Field(1, ge=0, le=5)


class Apply(Input):
    start: int = 0
    end: int | None = None
    mode: str = "append"


class Action(Input):
    action: str
    expected_generation: int
    node_id: str | None = None
    approved_text: str | None = Field(None, min_length=1, max_length=100000)


def summary(t):
    actions = {
        "queued": ["pause", "cancel"],
        "running": ["pause", "cancel"],
        "paused": ["resume", "cancel"],
        "failed": ["retry_node", "cancel"],
        "awaiting_confirmation": ["confirm", "cancel"],
        "uncertain": ["cancel"],
    }.get(t.status, [])
    plan = t.input_refs.get("plan")
    if plan and t.status in ("paused", "failed", "awaiting_confirmation"):
        actions.append("rewind")
        if t.status != "awaiting_confirmation" and any(
            n.get("optional")
            and n["type"] in ("review", "compare", "outline")
            and n["id"] not in t.input_refs.get("outputs", {})
            for group in plan
            for n in group
        ):
            actions.append("skip")
    if t.status == "paused" and engine.unresolved_calls(t.id):
        actions = ["cancel"]
    return fields(t, "status generation kind chapter_id queue_reason") | {
        "task_id": t.id,
        "flow_version_id": t.flow_version_id,
        "updated_at": t.updated_at,
        "allowed_actions": actions,
        "last_seq": active(m.TaskEvent, task_id=t.id).count(),
    }


def task_for(uid, p, b, pk):
    group = branch(uid, p, b)
    t = one(m.Task, **scope(group), pk=pk)
    if t.chapter_id:
        s.head(group, t.chapter_id)
    return t


@api.post(B + "/tasks", response={202: dict})
def create_task(request, project_id: UUID, branch_id: UUID, data: TaskIn | AnalyzeTask):
    if isinstance(data, AnalyzeTask):
        return analyze(
            request, project_id, branch_id, Analysis(**data.model_dump(exclude={"kind"}))
        )
    uid = request.user.id
    params = data.model_dump(mode="json")
    require(data.kind in ("generate_chapter", "review"))
    require(
        data.kind == "generate_chapter" or (data.cursor is None and not data.feedback_suggestion_id)
    )
    with actor(uid):
        b = branch(uid, project_id, branch_id, True)
        h = s.head(b, data.chapter_id, True)
        permission(uid, b.project_id)
        profile(uid, data.model_profile_id)

        def submit():
            require(h.draft_id == data.base_revision_id, 409, "stale_revision")
            if data.kind == "review":
                from .review import prepare

                prepare(b, params, [h.chapter_id])
            else:
                require(not data.checks)
                prepare_writing(b, h, params)
                params["protection_basis"] = s.protection_basis(b, h, params["selection"])
            require(
                set(params["locked_paragraphs"]) <= {p["id"] for p in s.draft(h)["content_json"]}
            )
            from .resources import context

            prepare_plan(b, h, params)
            params["head_version"] = h.lock_version
            info = context(b, params)
            check_sources(params.get("plan", []), info)
            actual = preview_hash(b, params, info)
            require(data.context_hash is None or data.context_hash == actual, 409, "stale_context")
            params["context_hash"] = digest(info)
            kind = "write" if data.kind == "generate_chapter" else "review"
            return summary(
                engine.submit(
                    uid,
                    params,
                    kind,
                    digest([request.path, request.headers["Idempotency-Key"]]),
                    b,
                    chapter=h.chapter_id,
                    rev=h.draft_id,
                )
            )

        # 未启用工具时沿用升级前的请求指纹，避免同键重放失效。
        signature = params.copy()
        if not data.allowed_tools and not data.max_tool_rounds:
            signature.pop("allowed_tools")
            signature.pop("max_tool_rounds")
        return Status(202, replay(request, signature, submit))


@api.get(T)
def task_detail(request, project_id: UUID, branch_id: UUID, task_id: UUID):
    t = task_for(request.user.id, project_id, branch_id, task_id)
    return summary(t) | {
        "debug_output": t.input_refs.get("debug_output"),
        "resource_proposal": t.input_refs.get("resource_proposal"),
        "outputs": t.input_refs.get("outputs", {}),
        "waiting": t.input_refs.get("waiting"),
        "candidates": [
            fields(x, "candidate_ref base_revision status")
            | {
                "selection": t.input_refs.get("selection"),
                "adoption": x.range_ref if isinstance(x.range_ref, dict) else None,
            }
            for x in active(m.Suggestion, task_id=t.id)
        ],
    }


@api.get(T + "/trace")
def trace(
    request, project_id: UUID, branch_id: UUID, task_id: UUID, cursor: int = 0, limit: int = 50
):
    t = task_for(request.user.id, project_id, branch_id, task_id)
    return page(
        active(m.NodeRun, task_id=t.id),
        "generation node_path round_no attempt status created_at updated_at",
        cursor,
        limit,
    )


def stream(request, get_task, *, include_delta=True):
    raw = request.headers.get("Last-Event-ID", "0")
    require(raw.isdigit() and len(raw) < 19)
    get_task()

    def fetch(seq):
        from django.contrib.sessions.models import Session
        from django.utils.timezone import now

        require(
            Session.objects.filter(
                session_key=request.session.session_key, expire_date__gt=now()
            ).exists(),
            401,
        )
        from common.web import current_device

        require(current_device(request), 401)
        one(m.Account, pk=request.user.id)
        t = get_task()
        events = active(m.TaskEvent, task_id=t.id, seq__gt=seq)
        if not include_delta:
            events = events.exclude(kind="delta")
        return t.status, list(events.order_by("seq")[:100])

    async def chunks():
        seq = int(raw)
        idle = 0
        while True:
            try:
                status, events = await sync_to_async(fetch)(seq)
            except Problem:
                return
            for e in events:
                seq = e.seq
                payload = {
                    "task_id": e.task_id,
                    "generation": e.generation,
                    "seq": seq,
                    "data": json.loads(e.payload_ref or "{}"),
                }
                yield f"id: {seq}\nevent: {e.kind}\ndata: {encode(payload)}\n\n"
            if len(events) == 100:
                continue
            if status not in ("running", "queued"):
                return
            idle += 1
            if idle % 30 == 0:
                yield ": heartbeat\n\n"
            await asyncio.sleep(0.4)

    return StreamingHttpResponse(
        chunks(), content_type="text/event-stream", headers={"X-Accel-Buffering": "no"}
    )


@api.get(T + "/events")
def events(request, project_id: UUID, branch_id: UUID, task_id: UUID):
    return stream(request, lambda: task_for(request.user.id, project_id, branch_id, task_id))


def control_task(request, task_id, data, signature):
    # 作品和拆书均已校验归属。先锁作者，再按回执决定是否需要锁任务和检查配额。
    engine.lock_author(request.user.id)
    return replay(request, signature, lambda: transition(engine.locked_task(task_id), data))


def transition(t, data):
    require(t.generation == data.expected_generation, 409, "invalid_transition")
    options = {
        "pause": (["queued", "running"], "paused"),
        "cancel": (
            ["queued", "running", "paused", "uncertain", "awaiting_confirmation", "failed"],
            "cancelled",
        ),
        "resume": (["paused"], "queued"),
        "retry_node": (["failed"], "queued"),
        "confirm": (["awaiting_confirmation"], "queued"),
        "rewind": (["paused", "failed", "awaiting_confirmation"], "queued"),
        "skip": (["paused", "failed"], "queued"),
    }
    require(data.action in options)
    require(
        data.approved_text is None
        or (data.action == "confirm" and data.node_id and data.approved_text.strip())
    )
    permitted, state = options[data.action]
    require(t.status in permitted, 409, "invalid_transition")
    if state == "queued":
        engine.validate(t)
        require(not engine.unresolved_calls(t.id), 409, "uncertain")
        engine.check_queue_capacity(t.owner_id)
        if data.action in ("rewind", "skip"):
            refs = t.input_refs
            plan = refs.get("plan", [])
            key = data.node_id
            index = next((i for i, g in enumerate(plan) if any(x["id"] == key for x in g)), None)
            require(index is not None)
            node = next(x for x in plan[index] if x["id"] == key)
            if data.action == "skip":
                require(
                    node.get("optional") is True
                    and node["type"] in ("review", "compare", "outline")
                    and key not in refs.get("outputs", {})
                )
                refs.setdefault("outputs", {})[key] = None
            else:
                refs.pop("waiting", None)
                affected = {x["id"] for g in plan for x in g if key in x["ancestors"]} | {key}
                # 已完成的修订即使回退也占用本次授权。每轮可分别修订多个候选。
                for item in (
                    x for g in plan for x in g if x["id"] in affected and x["type"] == "revise"
                ):
                    used = max(
                        (
                            int(k.rsplit("/", 1)[1]) + 1
                            for k in refs.get("checkpoints", {})
                            if k.rsplit("/", 2)[0] == item["id"]
                        ),
                        default=0,
                    )
                    item["rounds"] = max(0, item["rounds"] - used)
                refs["tool_history"] = {
                    k: v
                    for k, v in refs.get("tool_history", {}).items()
                    if k.rsplit("/", 2)[0] not in affected
                }
                for k in affected:
                    refs.get("approved", {}).pop(k, None)
                    refs.get("outputs", {}).pop(k, None)
                    refs.get("runs", {}).pop(k, None)
                    refs.get("proposals", {}).pop(k, None)
                refs["confirmed"] = [k for k in refs.get("confirmed", []) if k not in affected]
                refs["checkpoints"] = {
                    k: v
                    for k, v in refs.get("checkpoints", {}).items()
                    if k.rsplit("/", 2)[0] not in affected
                }
            change(t, input_refs=refs)
        if data.action == "confirm":
            refs = t.input_refs
            key = refs.pop("waiting")
            require(data.node_id is None or data.node_id == key, 409, "invalid_transition")
            gate = next(n for g in refs["plan"] for n in g if n["id"] == key)
            if data.approved_text is not None:
                require(gate["type"] == "author_confirm" and set(gate["inputs"]) == {"text"})
                src = gate["inputs"]["text"]
                require(isinstance(refs.get("outputs", {}).get(src), str), 422, "missing_input")
                refs.setdefault("approved", {})[key] = data.approved_text
            refs.setdefault("confirmed", []).append(key)
            change(t, input_refs=refs)
        change(t, status="queued", generation=t.generation + 1, queue_reason="waiting_for_worker")
        engine.enqueue(t)
    else:
        engine.mark(t, state)
    return summary(t)


@api.post(T + "/actions")
def action(request, project_id: UUID, branch_id: UUID, task_id: UUID, data: Action):
    with actor(request.user.id):
        task_for(request.user.id, project_id, branch_id, task_id)
        signature = data.model_dump(
            exclude={"approved_text"} if data.approved_text is None else set()
        )
        return control_task(request, task_id, data, signature)


@api.post(B + "/suggestions/{suggestion_id}/apply")
def apply_suggestion(request, project_id: UUID, branch_id: UUID, suggestion_id: UUID, data: Apply):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        a = one(m.Suggestion, **scope(b), pk=suggestion_id)
        h = s.head(b, a.chapter_id, True)

        def apply():
            require(h.draft_id == a.base_revision and a.status == "pending", 409, "stale_candidate")
            task = one(m.Task, **scope(b), pk=a.task_id)
            engine.validate_result(task)
            require(not task.input_refs.get("selection"), 409, "selection_merge_required")
            s.match(h, request.headers.get("If-Match"))
            require(
                data.mode in ("append", "replace")
                and 0
                <= data.start
                < (data.end if data.end is not None else len(a.candidate_ref))
                <= len(a.candidate_ref)
            )
            piece = a.candidate_ref[data.start : data.end]
            old = one(m.Revision, pk=h.draft_id, **scope(b))
            require(
                data.mode == "append"
                or (
                    not a.range_ref
                    and not active(m.ProtectedRange, **scope(b), revision_id=h.draft_id).exists()
                ),
                409,
                "locked",
            )
            text = (old.plain_text if data.mode == "append" else "") + piece
            new = s.save(b, h, text, "ai", accepted=len("".join(piece.split())))
            change(
                a,
                status="applied",
                range_ref={
                    "revision_id": str(new.id),
                    "mode": data.mode,
                    "parts": [
                        {
                            "start": data.start,
                            "end": data.end if data.end is not None else len(a.candidate_ref),
                            "order": 0,
                        }
                    ],
                },
            )
            return s.draft(h)

        return replay(request, data.model_dump(), apply)


@api.get("/me/notifications")
def notifications(request, cursor: int = 0, limit: int = 50):
    uid = request.user.id
    tasks = active(m.Task, owner_id=uid, id=OuterRef("task_id"))
    events = active(
        m.TaskEvent, owner_id=uid, task_id=OuterRef("task_id"), seq=OuterRef("event_seq")
    )
    rows = (
        active(m.Notification, owner_id=uid)
        .annotate(
            event_kind=Subquery(events.values("kind")[:1]),
            **{
                key: Subquery(tasks.values(key)[:1])
                for key in ("kind", "project_id", "study_id", "chapter_id")
            },
        )
        .order_by("-created_at", "id")
    )
    return page(
        rows,
        "task_id event_seq created_at read_at event_kind kind project_id study_id chapter_id",
        cursor,
        limit,
    )


@api.post("/me/notifications/{notification_id}/read")
def read_notification(request, notification_id: UUID):
    with actor(request.user.id):
        row = (
            active(m.Notification, owner_id=request.user.id, id=notification_id)
            .select_for_update()
            .first()
        )
        require(row, 404, "not_found")
        if not row.read_at:
            change(row, read_at=now())
        return fields(row, "read_at")


def feedback_source(b, refs):
    item = one(
        m.Suggestion, **scope(b), chapter_id=refs["chapter_id"], pk=refs["feedback_suggestion_id"]
    )
    require(
        str(item.base_revision) == refs["base_revision_id"] and item.status == "pending",
        409,
        "stale_candidate",
    )
    parent = one(m.Task, **scope(b), id=item.task_id, status="completed", kind="write")
    require(parent.input_refs.get("selection") == refs.get("selection"), 409, "selection_changed")
    require(
        set(parent.input_refs.get("excluded_ids", [])) == set(refs.get("excluded_ids", [])),
        422,
        "conflicting_context",
    )
    require(
        parent.input_refs["model_profile_id"] == refs["model_profile_id"]
        and not (
            any(
                source.get(key)
                for source in (refs, parent.input_refs)
                for key in (
                    "plan",
                    "workflow_version_id",
                    "candidate_profile_ids",
                    "fallback_profile_id",
                )
            )
        ),
        422,
        "feedback_scope",
    )
    require(parent.input_refs.get("feedback_depth", 0) < 8, 422, "feedback_limit")
    engine.validate_result(parent)
    return item.candidate_ref, parent.input_refs.get("feedback_depth", 0) + 1


def prepare_writing(b, h, refs):
    if "cursor" in refs:
        pos = refs["cursor"]
        require(not refs.get("selection") and pos <= len(s.draft(h)["plain_text"]))
        refs["selection"] = [pos, pos]
    if refs.get("feedback_suggestion_id"):
        refs["feedback"], refs["feedback_depth"] = feedback_source(b, refs)


def preview_hash(b, params: dict, info: dict) -> str:
    if (
        not params.get("plan")
        and not params.get("selection")
        and not params.get("protection_basis")
        and not params.get("feedback_suggestion_id")
    ):
        return digest(info)
    # 不将会变化的运行进度写入预览哈希。任何模型目标或授权变化都要重新预览。
    frozen = {key: value for key, value in params.items() if key != "context_hash"}
    return digest([info, frozen, engine.authorization(b.owner_id, b.project_id, params)])


@api.post(B + "/context/preview")
def context_preview(request, project_id: UUID, branch_id: UUID, data: TaskIn):
    from .resources import context

    b = branch(request.user.id, project_id, branch_id)
    h = s.head(b, data.chapter_id)
    require(h.draft_id == data.base_revision_id, 409, "stale_revision")
    permission(b.owner_id, b.project_id)
    _, p = profile(b.owner_id, data.model_profile_id)
    refs = data.model_dump(mode="json")
    require(data.kind in ("generate_chapter", "review"))
    require(
        data.kind == "generate_chapter" or (data.cursor is None and not data.feedback_suggestion_id)
    )
    if data.kind == "generate_chapter":
        require(not data.checks)
        prepare_writing(b, h, refs)
        refs["protection_basis"] = s.protection_basis(b, h, refs["selection"])
    require(set(refs["locked_paragraphs"]) <= {p["id"] for p in s.draft(h)["content_json"]})
    prepare_plan(b, h, refs)
    refs["head_version"] = h.lock_version
    info, details = context(b, refs, preview=True)
    check_sources(refs.get("plan", []), info)
    nodes = preview_nodes(b.owner_id, refs)
    writer = next((n for n in nodes if n["type"] == "write_candidate"), None)
    if writer:
        model_name = writer["models"][0]["model_name"]
    elif data.candidate_profile_ids:
        model_name = profile(b.owner_id, data.candidate_profile_ids[0])[1].model_name
    else:
        model_name = p.model_name
    return {
        "context": info,
        "model_name": model_name,
        "revision_id": h.draft_id,
        **details,
        "context_hash": preview_hash(b, refs, info),
        "nodes": nodes,
    }


@api.get(B + "/tasks")
def task_list(
    request,
    project_id: UUID,
    branch_id: UUID,
    kind: str | None = None,
    status: str | None = None,
    cursor: int = 0,
    limit: int = 50,
):
    from django.db.models import Q

    b = branch(request.user.id, project_id, branch_id)
    live = active(m.Chapter, **scope(b)).values("id")
    qs = active(m.Task, **scope(b)).filter(Q(chapter_id=None) | Q(chapter_id__in=live))
    if kind:
        qs = qs.filter(kind=kind)
    if status:
        qs = qs.filter(status=status)
    return page(
        qs.order_by("-updated_at", "id"),
        "kind chapter_id status generation queue_reason updated_at",
        cursor,
        limit,
    )


@api.post(B + "/suggestions/{suggestion_id}/reject")
def reject_candidate(request, project_id: UUID, branch_id: UUID, suggestion_id: UUID):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        item = one(m.Suggestion, **scope(b), id=suggestion_id)
        s.head(b, item.chapter_id)
        require(item.status in ("pending", "rejected"), 409, "invalid_transition")
        if item.status == "pending":
            change(item, status="rejected")
        return fields(item, "status base_revision")


class CandidatePart(Input):
    suggestion_id: UUID
    start: int = Field(0, ge=0)
    end: int | None = Field(None, gt=0)


class CandidateMerge(Input):
    base_revision_id: UUID
    target: tuple[int, int] | None = None
    parts: list[CandidatePart] = Field(min_length=1, max_length=100)
    separator: Literal["", " ", "\n", "\n\n"] = ""
    finalize: StrictBool = False


@api.post(C + "/suggestions/merge")
def merge_candidates(
    request, project_id: UUID, branch_id: UUID, chapter_id: UUID, data: CandidateMerge
):
    from .memory import extract_final

    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        h = s.head(b, chapter_id, True)

        def merge():
            s.match(h, request.headers.get("If-Match"))
            require(h.draft_id == data.base_revision_id, 409, "stale_candidate")
            used, spans, pieces, locked = {}, {}, [], set()
            length = 0
            for index, part in enumerate(data.parts):
                pk = part.suggestion_id
                if pk not in used:
                    item = one(m.Suggestion, **scope(b), chapter_id=chapter_id, id=pk)
                    require(
                        item.base_revision == h.draft_id and item.status == "pending",
                        409,
                        "stale_candidate",
                    )
                    task = one(
                        m.Task,
                        **scope(b),
                        chapter_id=chapter_id,
                        pk=item.task_id,
                        kind__in=("write", "inline"),
                        status="completed",
                    )
                    require(
                        task.kind != "inline" or (not data.finalize and len(data.parts) == 1),
                        409,
                        "inline_only",
                    )
                    engine.validate_result(task)
                    selection = task.input_refs.get("selection")
                    if selection:
                        require(
                            data.target and tuple(selection) == data.target,
                            409,
                            "selection_changed",
                        )
                    locked.update(task.input_refs.get("locked_paragraphs", ()))
                    used[pk], spans[pk] = item, []
                text = used[pk].candidate_ref
                end = len(text) if part.end is None else part.end
                require(part.start < end <= len(text))
                length += end - part.start
                require(length <= 1000000, 413, "narrow_selection")
                pieces.append(text[part.start : end])
                spans[pk].append({"start": part.start, "end": end, "order": index})
            piece = data.separator.join(pieces)
            require(piece.strip())
            position = len(s.draft(h)["plain_text"])
            target = data.target or (position, position)
            new = s.replace_candidate_range(b, h, target, piece, locked)
            for pk, item in used.items():
                change(
                    item,
                    status="applied",
                    range_ref={
                        "revision_id": str(new.id),
                        "mode": "merge",
                        "target": list(target),
                        "parts": spans[pk],
                        "separator": data.separator,
                    },
                )
            final = s.finalize(b, h, new.id) if data.finalize else None
            return {
                "draft": s.draft(h),
                "finalization_id": final.id if final else None,
                **(extract_final(b, final, True) if final else {"extraction_task_id": None}),
            }

        return replay(request, data.model_dump(), merge)
