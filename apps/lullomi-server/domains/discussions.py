"""建书前的个人策划。每轮独立派发，只有确认操作能写入新作品。"""

import json
from itertools import batched
from typing import Annotated, Literal
from uuid import UUID

from django.db import IntegrityError
from django.db.models.fields.json import KT
from django.db.models.functions import Left
from ninja import Status
from psycopg.errors import CheckViolation
from pydantic import Field
from pydantic.json_schema import SkipJsonSchema

from common.db import (
    SYSTEM,
    Problem,
    active,
    actor,
    add,
    change,
    digest,
    encode,
    ensure,
    fields,
    one,
    replay,
    require,
    scope,
)
from common.model_settings import matches_version, model_settings, runtime_version
from common.web import Input, api
from worker import engine, planning_agent
from worker.discussion_stream import unfence

from . import book_settings, services, tasks
from . import models as m
from .book_discussion_prompt import (
    COMPACT_PROHIBITED_BEHAVIORS,
    FULL_GUIDANCE,
    PLANNER_NAME,
)
from .connections import permission, profile
from .planning import Direction, Guide
from .schemas import ProjectIn

URL = "/me/book-discussions"
LEGACY_CONTEXT_CHARS = 64000
REFRESH_DISCUSSION = "请刷新页面，使用模型管理中的上下文设置。"
GUIDE = (
    "一句话灵感",
    "目标读者",
    "核心卖点与方向",
    "故事发生在哪里",
    "主角与目标",
    "人物关系",
    "不可改动的设定",
    "主线与支线",
    "冲突与伏笔",
    "全书大纲",
    "分卷大纲",
    "章节细纲",
)
KEYS = ("书名", "题材", "作品简介", "创作语言", "目标字数", *GUIDE)
# 仅供建书前的个人策划对话使用。历史任务没有提示词快照，保留原文供其执行。
LEGACY_PROMPT = (
    "你是小说策划编辑。根据连续问答与作者当前草案，直接回应作者，逐步了解整本作品。"
    "从灵感出发，可先讨论主角、阻力、选择代价、持续冲突与结局，无需先起书名。"
    "参照字段逐步核对题材定位、读者、设定、人物、剧情、大纲及作品资料。作者想结束时总结已定内容与空缺，允许跳过。"
    "首次构思提供三个不同的备选方向，后续按需比较、组合、局部重拟，每次只追问最有帮助的问题。"
    "只整理作者表达或选定的信息，不把未选建议写入草案，不更改锁定字段。不写正文，不代替作者建书。"
    "只输出 JSON 对象，先写 reply（非空的自然对话回复），再写 changes（本轮更新的字段到字符串的映射），"
    "仅用下列字段，无更新用空对象。创作语言用 zh-Hans、zh-Hant、en、ja 或 ko，目标字数用正整数字符串。"
    "memory 可选，简述本轮已定事项、约束和待确认问题，不写未采纳的备选，最多 500 字。旧纪要仅供参考，以作者最新草案为准。"
    '需要作者选择时，把追问写成 follow_up 对象，例如 {"prompt":"谁先发现线索？","options":["主角","对手"]}。'
    "一次只问一题，题干不超过 300 字，给出 2～6 个互不相同、可直接回答的短选项，每项最多 120 字。"
    "不要在 reply 中重复列出选项。比较故事方向时直接用 directions，其他没有选择题的轮次省略 follow_up。"
    "directions 为最多三项的备选数组，无备选用空数组，每项仅含非空字符串 title 和 body。字段："
    "书名、题材、作品简介、创作语言、目标字数、一句话灵感、目标读者、核心卖点与方向、故事发生在哪里、主角与目标、"
    "人物关系、不可改动的设定、主线与支线、冲突与伏笔、全书大纲、分卷大纲、章节细纲"
)
COMPACT_GUIDANCE = (
    f"你叫「{PLANNER_NAME}」，是小说策划编辑。从灵感谈起，无需书名。"
    "首次给三个方向，后续可比较、组合、重拟，按需一问。"
    "区分已定、暂定、候选、废弃，以最新决定为准。仅作者确认建书。"
)
OUTPUT_RULES = (
    "\n\n"
    "只输出 JSON 对象，第一项是非空自然对话 reply。"
    "changes 是字段到字符串的映射，仅写本轮作者明确给定或采纳的内容，保留同字段仍有效的信息。"
    "不改 locked，不写候选或占位，无更新用空对象。创作语言用 zh-Hans、zh-Hant、en、ja 或 ko，目标字数用正整数字符串。"
    "memory 可选，最多 500 字，记录已定事项、约束和待确认问题，不记录未采纳备选。"
    "追问需要点选时使用 follow_up，含 prompt（最多 300 字）和 options（2～6 个非空互异字符串，每项最多 120 字）。"
    "不在 reply 重复选项，无点选时省略 follow_up。"
    "可供选择的故事方向放入 directions，最多三项，每项仅含非空 title 和 body，无备选用空数组。"
    "changes 仅限下列字段，每项最多 10000 字符。" + "、".join(KEYS)
)
COMPACT_OUTPUT_RULES = (
    "\n\n只输出 JSON 对象，首项非空自然回复 reply。"
    "changes 为下列字段→字符串（各≤10000字），仅写本轮给定或采纳项，保留有效项。"
    "禁改 locked、填占位，无更新为{}。创作语言用 zh-Hans、zh-Hant、en、ja、ko，目标字数为正整数字符串。"
    "memory 可选≤500字，只记已定事项、约束、待确认问题。"
    "点选用 follow_up，prompt≤300字，options 为2～6个非空互异短句（各≤120字），reply 不复列。无点选省略。"
    "directions≤3项，仅含非空 title、body，无备选用[]。字段：" + "、".join(KEYS)
)
COMPACT_PROMPT = f"{COMPACT_GUIDANCE}\n\n{COMPACT_PROHIBITED_BEHAVIORS}{COMPACT_OUTPUT_RULES}"
PROMPT = FULL_GUIDANCE + OUTPUT_RULES


class StopDiscussion(Input):
    expected_generation: int = Field(ge=1)


QueuedQuestion = Annotated[str, Field(min_length=1, max_length=20000)]


class DiscussionQueue(Input):
    expected_version: int = Field(ge=0)
    questions: list[QueuedQuestion] = Field(max_length=5)


class ConversationInput(Input):
    question: str = Field(min_length=1, max_length=20000)
    model_profile_id: UUID
    endpoint_version: int
    profile_version: int
    previous_id: UUID | None = None
    via_id: UUID | None = None
    mode: Literal["continue", "fork", "steer"] = "continue"
    compact: bool = False
    summary: str | None = Field(None, max_length=4800)
    context_hash: str | None = Field(None, max_length=128)
    tools: bool = False
    queued_index: int | None = Field(None, ge=0, le=4)
    queue_version: int | None = Field(None, ge=0)
    draft: dict[str, str] | None = None
    locked: list[str] = Field(default_factory=list, max_length=len(KEYS))
    # 只用于旧页面核对已有回执。公开契约、任务参数和新请求指纹均省略此字段。
    legacy_budget: SkipJsonSchema[int] = Field(
        LEGACY_CONTEXT_CHARS, alias="context_chars", strict=True, ge=4096, le=120000, exclude=True
    )

    @property
    def legacy_request(self) -> bool:
        return "legacy_budget" in self.model_fields_set

    def receipt_body(self) -> dict:
        body = self.model_dump(exclude=set() if self.via_id else {"via_id"})
        if self.legacy_request:
            body["context_chars"] = self.legacy_budget
        return body


class FollowUp(Input):
    prompt: str = Field(min_length=1, max_length=300)
    options: list[Annotated[str, Field(min_length=1, max_length=120)]] = Field(
        min_length=2, max_length=6
    )


class ConversationReply(Input):
    follow_up: FollowUp | None = None
    memory: str = Field("", max_length=500)
    reply: str = Field(min_length=1, max_length=20000)
    changes: dict[str, str] = Field(default_factory=dict)
    directions: list[Direction] = Field(default_factory=list, max_length=3)


class ConfirmBook(ProjectIn):
    word_target: int | None = Field(None, gt=0, le=2**53 - 1)
    guide: Guide | None = None


def discussion_rows(uid):
    return active(m.Task, owner_id=uid, scope="personal", kind="book_discussion")


def discussions(uid):
    return discussion_rows(uid).exclude(input_refs__has_key="history_only")


def source_turn(uid, pk, via_id):
    if via_id is None:
        return ensure(discussions(uid).filter(id=pk).first())
    # 必须由仍可访问的分支证明该轮属于它的已完成历史，不能仅凭旧链接读取。
    branch = ensure(discussions(uid).filter(id=via_id).only("input_refs").first())
    require(str(pk) in branch.input_refs["history_ids"], 404, "not_found", "该轮不在当前对话中。")
    return ensure(discussion_rows(uid).filter(id=pk, status="completed").first())


def chain(uid, ids, *, validate=False):
    by_id = {str(t.id): t for t in discussion_rows(uid).filter(id__in=ids, status="completed")}
    require(len(by_id) == len(ids), 409, "stale_result")
    rows = [by_id[key] for key in ids]
    if validate:
        # 相同连接、模型和账号授权版本只需核对一次。
        for row in {t.input_refs["access_version"]: t for t in rows}.values():
            engine.validate_result(row)
    return rows


def check_draft(draft):
    require(
        draft.keys() <= set(KEYS)
        and all(len(v) <= 10000 and "\x00" not in v for v in draft.values())
    )


def prepare_prompt(refs, rows, old, data, conn, model):
    """按实际序列化后的请求大小选择提示词，并把选中的内容写入任务快照。"""
    selected = None
    for full, prompt in ((True, PROMPT), (False, COMPACT_PROMPT)):
        candidate = refs | {"planning_prompt": prompt}
        try:
            view = planning_agent.prepare(
                candidate, rows, old, prompt, data.compact, data.summary, conn.protocol, model
            )
        except Problem as exc:
            if full and exc.code == "narrow_selection":
                continue
            # 基础稿可能无需压缩，此时不能采用仅用于已有检查点的手写纪要。
            if selected is not None and exc.code in ("narrow_selection", "invalid_summary"):
                return selected
            raise
        if selected is None or view["covered"] < selected[1]["covered"]:
            selected = candidate, view
        if view["covered"] == old.get("covered", 0):
            break
    return selected


def latest(uid, pk):
    task = ensure(discussions(uid).select_for_update().filter(id=pk).first())
    require(
        "next_id" not in task.input_refs and "created" not in task.input_refs,
        409,
        "discussion_changed",
        "本轮已有后续操作，请刷新对话。",
    )
    return task


def prepare(uid, data, *, lock=False):
    require(
        data.question.strip() and "\x00" not in data.question and "\x00" not in (data.summary or "")
    )
    require(data.via_id is None or (data.previous_id and data.mode == "fork"))
    previous = None
    if data.previous_id:
        if lock and data.mode != "fork":
            previous = latest(uid, data.previous_id)
        else:
            previous = source_turn(uid, data.previous_id, data.via_id)
    require(previous or data.mode == "continue")
    require(data.queued_index is None or (previous and data.mode != "fork"))
    old = previous.input_refs if previous else {}
    ids = list(old.get("history_ids", []))
    if previous:
        permitted = {
            "continue": ("completed", "failed", "cancelled"),
            "fork": ("completed",),
            "steer": ("queued", "running"),
        }
        require(
            previous.status in permitted[data.mode],
            409,
            "discussion_pending",
            "本轮状态已变化，请刷新后核对。",
        )
        if previous.status == "completed":
            ids.append(str(previous.id))
    rows = chain(uid, ids, validate=lock)
    draft = data.draft if data.draft is not None else old.get("draft", {})
    check_draft(draft)
    locked = data.locked if "locked" in data.model_fields_set else old.get("locked", [])
    require(set(locked) <= draft.keys())
    conn, model = profile(uid, data.model_profile_id)
    require(
        conn.endpoint_version == data.endpoint_version
        and matches_version(model, data.profile_version),
        409,
        "target_changed",
    )
    refs = {
        "model_profile_id": str(data.model_profile_id),
        "question": data.question.strip(),
        "history_ids": ids,
        "draft": draft,
        "locked": locked,
        "tools": data.tools,
        "context_chars": model_settings(model).input_limit or 64000,
        "stream_version": 1,
    }
    # 标题留在个人任务中，不进入提示词。旧记录首次续聊时继承最早完成轮的灵感。
    refs["session_title"] = refs["question"][:80]
    if previous and data.mode != "fork":
        origin = rows[0].input_refs if rows and "forked_from" not in old else old
        refs["session_title"] = old.get("session_title") or origin["question"][:80]
        # 未完成轮只提供给作者查阅，不进入提示词、压缩或检索。
        refs["interrupted_ids"] = list(old.get("interrupted_ids", []))
        if previous.status != "completed":
            refs["interrupted_ids"].append(str(previous.id))
    if data.mode == "fork":
        refs["forked_from"] = str(previous.id)
    if data.mode == "steer":
        refs["redirected_from"] = str(previous.id)
    refs, view = prepare_prompt(refs, rows, old, data, conn, model)
    view["context_hash"] = digest(
        [view["context_hash"], conn.endpoint_version, runtime_version(model)]
    )
    return previous, refs, view


def legacy_preview(request, data: ConversationInput) -> dict:
    # 旧 Web 直发重试先用新键预览，再用原键提交。只能找回本人的已提交快照。
    uid = request.user.id
    permission(uid)
    require("\x00" not in data.question)
    rows = discussions(uid).filter(
        input_refs__question=data.question.strip(),
        input_refs__model_profile_id=str(data.model_profile_id),
        input_refs__context_chars=data.legacy_budget,
    )
    receipts = active(
        m.IdempotencyRecord,
        owner_id=uid,
        action="POST:" + request.path.removesuffix("/context/preview"),
    )
    body = data.receipt_body()
    snapshots = rows.order_by("-created_at", "-id").values_list("id", "input_refs__context")
    for batch in batched(snapshots.iterator(chunk_size=64), 64):
        # 重复提问可能对应不同的草案与历史。批量核对任务 ID 和完整提交指纹。
        views = {encode({"task_id": pk}): view for pk, view in batch if view}
        hashes = dict(
            receipts.filter(result_ref__in=views).values_list("result_ref", "request_hash")
        )
        for result, view in views.items():
            if result not in hashes or data.context_hash not in (None, view["context_hash"]):
                continue
            submitted = body | {"context_hash": view["context_hash"]}
            if hashes[result] == digest([submitted, request.headers.get("If-Match")]):
                return view
    raise Problem(422, "invalid_input", REFRESH_DISCUSSION)


@api.post(URL + "/context/preview")
def preview_discussion(request, data: ConversationInput):
    # 仅本人已可见的内容在本地整理。模型无效或未授权时也不发起任何外部请求。
    if data.legacy_request:
        return legacy_preview(request, data)
    return prepare(request.user.id, data)[2]


def cancel(task, generation):
    require(task.generation == generation, 409, "invalid_transition")
    if task.status == "cancelled":
        return
    require(task.status in ("queued", "running", "uncertain", "paused"), 409, "invalid_transition")
    tasks.transition(task, tasks.Action(action="cancel", expected_generation=generation))
    active(m.NodeRun, task_id=task.id, generation=generation, status="running").update(
        status="cancelled"
    )


@api.post(URL + "/{task_id}/stop")
def stop_discussion(request, task_id: UUID, data: StopDiscussion):
    uid = request.user.id
    with actor(uid):
        engine.lock_author(uid)
        task = ensure(discussions(uid).select_for_update().filter(id=task_id).first())

        def stop():
            cancel(task, data.expected_generation)
            return {"status": task.status, "generation": task.generation}

        return replay(request, data.model_dump(), stop)


def remove_turns(uid, task):
    # 仅 next_id 构成同一段对话。history_ids 也包含从别段继承的轮次。
    refs = task.input_refs
    tip = str(task.id)
    ids = [tip, *refs["history_ids"], *refs.get("interrupted_ids", [])]
    candidates = discussion_rows(uid).filter(id__in=ids)
    parents = {
        successor: str(pk)
        for pk, successor in candidates.values_list("id", KT("input_refs__next_id"))
        if successor
    }
    members = [tip]
    while members[-1] in parents:
        members.append(parents.pop(members[-1]))

    # 其他分支和已建书的历史仍可引用已完成轮。最后一个引用消失时一并回收。
    others = (
        discussions(uid)
        .exclude(id=task.id)
        .exclude(input_refs__has_key="next_id")
        .filter(input_refs__history_ids__has_any_keys=ids)
    )
    shared = {
        pk for history in others.values_list("input_refs__history_ids", flat=True) for pk in history
    }
    private = set(members) - shared
    for row in candidates.filter(id__in=shared.intersection(members)):
        change(row, input_refs=row.input_refs | {"history_only": True})
    candidates.filter(input_refs__has_key="history_only").exclude(id__in=shared).update(
        is_deleted=True
    )
    candidates.filter(id__in=private).update(is_deleted=True)
    for model in (m.Notification, m.TaskEvent):
        active(model, owner_id=uid, task_id__in=members).update(is_deleted=True)
    return {"removed_ids": members}


@api.delete(URL + "/{task_id}")
def remove_discussion(request, task_id: UUID):
    uid = request.user.id
    with actor(uid):
        engine.lock_author(uid)

        def remove():
            task = latest(uid, task_id)
            require(
                request.headers.get("If-Match") == f'"{task.lock_version}"',
                412,
                "version_conflict",
                "对话已变化，请刷新列表后重新确认。",
            )
            if task.status in ("queued", "running", "paused", "uncertain"):
                cancel(task, task.generation)
            return remove_turns(uid, task)

        # 回执按本人和完整路径隔离。重放只返回已删除的轮次 ID。
        return replay(request, {}, remove)


@api.post(URL + "/{task_id}/queue")
def queue_discussion(request, task_id: UUID, data: DiscussionQueue):
    uid = request.user.id
    with actor(uid):
        engine.lock_author(uid)
        ensure(discussions(uid).filter(id=task_id).first())

        def update():
            task = latest(uid, task_id)
            require(all(q.strip() and "\x00" not in q for q in data.questions))
            require(
                task.input_refs.get("queue_version", 0) == data.expected_version,
                409,
                "queue_changed",
            )
            result = {"queue_version": data.expected_version + 1, "questions": data.questions}
            change(task, input_refs=task.input_refs | result)
            engine.event(task, "queue_changed", {"version": result["queue_version"]})
            return result

        return replay(request, data.model_dump(), update)


@api.post(URL, response={202: dict})
def discuss(request, data: ConversationInput):
    uid = request.user.id
    with actor(uid):
        engine.lock_author(uid)
        permission(uid)

        def send():
            require(not data.legacy_request, 422, "invalid_input", REFRESH_DISCUSSION)
            previous, refs, view = prepare(uid, data, lock=True)
            if data.context_hash is not None:
                require(data.context_hash == view["context_hash"], 409, "stale_preview")
            refs["context"] = view
            if previous and data.mode != "fork":
                questions = list(previous.input_refs.get("questions", []))
                if data.queued_index is not None:
                    require(
                        data.queue_version == previous.input_refs.get("queue_version", 0)
                        and data.queued_index < len(questions),
                        409,
                        "queue_changed",
                    )
                    questions.pop(data.queued_index)
                refs["questions"] = questions
                if data.mode == "steer":
                    cancel(previous, previous.generation)
            t = engine.submit(
                uid,
                refs,
                "book_discussion",
                digest([request.path, request.headers["Idempotency-Key"]]),
            )
            # 冻结时若连接并发换版，整轮回滚，不能将旧预览派发到新地址。
            current, model = profile(uid, data.model_profile_id)
            require(
                current.endpoint_version == data.endpoint_version
                and matches_version(model, data.profile_version),
                409,
                "target_changed",
            )
            if previous and data.mode != "fork":
                change(previous, input_refs=previous.input_refs | {"next_id": str(t.id)})
            return {"task_id": t.id}

        try:
            # 旧版未传预算时也把默认值纳入指纹。仅回执匹配兼容该值。
            result = replay(
                request,
                data.receipt_body(),
                send,
                legacy_defaults=None
                if data.legacy_request
                else {"context_chars": LEGACY_CONTEXT_CHARS},
            )
        except IntegrityError as exc:
            cause = exc.__cause__
            if (
                isinstance(cause, CheckViolation)
                and cause.diag.schema_name == "lullomi"
                and cause.diag.table_name == "task"
                and cause.diag.constraint_name == "task_check2"
            ):
                raise Problem(
                    409,
                    "discussion_upgrade_required",
                    "本站数据库尚未支持新书策划对话。请联系部署者升级到 0005 后再发送。本轮未发送给模型。",
                ) from exc
            raise
        ensure(discussions(uid).filter(id=result["task_id"]).first())
        return Status(202, result)


def execute(node, task):
    refs = task.input_refs

    def history():
        return chain(task.owner_id, refs["history_ids"], validate=True)

    prompt = refs.get("planning_prompt", LEGACY_PROMPT)
    raw = unfence(planning_agent.run(node, refs, history(), prompt, history))
    answer = ConversationReply.model_validate_json(raw)
    require(
        answer.reply.strip()
        and "\x00" not in answer.reply + answer.memory
        and all(
            d.title.strip() and d.body.strip() and "\x00" not in d.title + d.body
            for d in answer.directions
        )
    )
    if follow_up := answer.follow_up:
        follow_up.prompt = follow_up.prompt.strip()
        follow_up.options = [value.strip() for value in follow_up.options]
        require(
            follow_up.prompt
            and all(follow_up.options)
            and "\x00" not in follow_up.prompt + "".join(follow_up.options)
            and len(set(follow_up.options)) == len(follow_up.options)
        )
    check_draft(answer.changes)
    draft = refs["draft"] | {
        k: v.strip() for k, v in answer.changes.items() if k not in refs["locked"] and v.strip()
    }
    with actor(SYSTEM):
        current, _ = engine.current(node)
        history()
        change(
            current,
            input_refs=current.input_refs
            | {
                "draft": draft,
                "memory": answer.memory,
                "answer": answer.model_dump(exclude={"changes", "memory"}, exclude_none=True),
            },
        )
        change(node, status="completed")
        engine.mark(current, "completed")


@api.get(URL)
def recent(request, cursor: int = 0, limit: int = 50):
    require(0 <= cursor and 1 <= limit <= 100)
    owned = discussions(request.user.id)
    rows = list(
        owned.exclude(input_refs__has_key="next_id")
        .exclude(input_refs__has_key="created")
        .order_by("-created_at", "id")
        .values(
            "id",
            "lock_version",
            "status",
            "created_at",
            question=Left(KT("input_refs__question"), 80),
            title=KT("input_refs__session_title"),
            origin=KT("input_refs__history_ids__0"),
            fork=KT("input_refs__forked_from"),
        )[cursor : cursor + limit + 1]
    )
    # 已有库没有标题的会话只需额外批量读取首问，不拉取历史草案和回复。
    ids = [r["origin"] for r in rows if not r["title"] and r["origin"] and not r["fork"]]
    origins = {
        str(pk): title
        for pk, title in discussion_rows(request.user.id)
        .filter(id__in=ids)
        .values_list("id", Left(KT("input_refs__question"), 80))
    }
    for row in rows:
        origin = row.pop("origin")
        fork = row.pop("fork")
        row["title"] = row["title"] or (not fork and origins.get(origin)) or row["question"]
    return {
        "items": rows[:limit],
        "next_cursor": cursor + limit if len(rows) > limit else None,
    }


@api.get(URL + "/{task_id}")
def conversation(request, task_id: UUID, via_id: UUID | None = None):
    uid = request.user.id
    t = source_turn(uid, task_id, via_id)
    refs = t.input_refs
    rows = chain(uid, refs["history_ids"])
    if t.status == "completed":
        rows.append(t)
    partial, tools = [], []
    last_seq = 0
    for seq, kind, payload in (
        active(m.TaskEvent, task_id=t.id).order_by("seq").values_list("seq", "kind", "payload_ref")
    ):
        last_seq = seq
        if kind == "delta" and refs.get("stream_version") and t.status != "completed":
            partial.append(json.loads(payload)["text"])
        if kind == "tool_completed":
            partial.clear()
            tools.append(json.loads(payload))
    interrupted = (
        discussions(uid).filter(id__in=refs.get("interrupted_ids", [])).order_by("created_at")
    )
    calls = active(
        m.ModelCall, owner_id=uid, node_run_id__in=active(m.NodeRun, task_id=t.id).values("id")
    )
    return {
        "id": t.id,
        "generation": t.generation,
        "last_seq": last_seq,
        "partial": "".join(partial),
        "interrupted": []
        if via_id
        else [
            {"id": row.id, "question": row.input_refs["question"][:80], "status": row.status}
            for row in interrupted
        ],
        "reason": t.queue_reason,
        "tools": tools,
        "context": refs.get("context"),
        "lookup": refs.get("tools", False),
        "questions": [] if via_id else refs.get("questions", []),
        "queue_version": 0 if via_id else refs.get("queue_version", 0),
        "model_profile_id": refs["model_profile_id"],
        "created_at": t.created_at,
        "usage": [
            {
                "model": c.model_name,
                "input_tokens": c.input_tokens,
                "output_tokens": c.output_tokens,
                "amount": str(c.amount) if c.amount is not None else None,
                "currency": c.currency,
                "basis": c.basis,
            }
            for c in calls.order_by("created_at")
        ],
        "status": t.status,
        "question": refs["question"],
        "draft": refs["draft"],
        "locked": refs["locked"],
        "turns": [
            {"id": row.id, "question": row.input_refs["question"], **row.input_refs["answer"]}
            for row in rows
        ],
        "next_id": None if via_id else refs.get("next_id"),
        "project_id": None if via_id else refs.get("created"),
    }


@api.get(URL + "/{task_id}/events")
def events(request, task_id: UUID):
    def visible():
        return ensure(discussions(request.user.id).only("id", "status").filter(id=task_id).first())

    # 兼容旧 Worker 写入的协议原文。旧任务仍可恢复最终问答，但不回放原始增量。
    task = ensure(discussions(request.user.id).filter(id=task_id).first())
    return tasks.stream(request, visible, include_delta=bool(task.input_refs.get("stream_version")))


@api.post(URL + "/{task_id}/confirm", response={201: dict})
def confirm_book(request, task_id: UUID, data: ConfirmBook):
    uid = request.user.id
    with actor(uid):
        engine.lock_author(uid)
        ensure(discussions(uid).filter(id=task_id).first())

        def create():
            t = latest(uid, task_id)
            require(t.status == "completed", 409, "discussion_pending")
            engine.validate_result(t)
            chain(uid, t.input_refs["history_ids"], validate=True)
            require(
                all("\x00" not in s for s in (data.title, data.genre or "", data.synopsis or ""))
            )
            p, b = services.create_project(uid, data.title.strip(), data.synopsis, data.genre)
            extra = data.model_dump(
                include={"language", "cover_base64", "word_target"}, exclude_none=True
            )
            book_settings.update(p, extra)
            if extra:
                change(p, **extra)
            guide = data.guide
            if guide:
                require(
                    guide.fields.keys() <= set(GUIDE) and set(guide.locked) <= guide.fields.keys()
                )
                check_draft(guide.fields)
                require(all(v.strip() for v in guide.fields.values()))
                body = "\n".join(f"{k}：{v}" for k, v in guide.fields.items())
                require(len(body) <= 60000, 413, "narrow_selection")
                if body:
                    add(
                        m.PlanningItem,
                        **scope(b),
                        mode="wizard",
                        status="accepted",
                        proposal={"title": "新书策划", "body": body, "guide": guide.model_dump()},
                    )
                outlines = [k for k in ("全书大纲", "分卷大纲", "章节细纲") if k in guide.fields]
                for pos, key in enumerate(outlines, 1):
                    add(
                        m.OutlineNode,
                        **scope(b),
                        kind="plan",
                        position=pos,
                        title=key,
                        body=guide.fields[key],
                        locked=key in guide.locked,
                        status="planned",
                    )
            change(t, input_refs=t.input_refs | {"created": str(p.id)})
            return fields(p, "title main_branch_id synopsis genre status is_enabled cover_id")

        result = replay(request, data.model_dump(), create)
        one(m.Project, id=result["id"], owner_id=uid)
        return Status(201, result)
