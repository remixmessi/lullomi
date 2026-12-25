import json
from uuid import UUID, uuid4

from django.utils.timezone import now
from ninja import Status
from pydantic import Field

from common.db import (
    SYSTEM,
    Problem,
    active,
    actor,
    add,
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
from common.model_settings import model_settings, runtime_version
from common.web import B, Input, T, api
from worker import engine

from . import models as m
from . import services as s
from .retrieval import excluded_source, hidden_paragraphs, original_rows, question_rows


class Analysis(Input):
    preview_hash: str | None = Field(
        None, pattern=r"^[0-9a-f]{64}$", exclude_if=lambda value: value is None
    )
    scope: str
    chapter_ids: list[UUID] = Field(default_factory=list)
    model_profile_id: UUID


class Evidence(Input):
    chapter_id: UUID
    revision_id: UUID
    paragraph_id: UUID
    quote: str = Field(min_length=1)


class Manual(Input):
    source: Evidence | None = None
    body: str = Field(min_length=1)
    kind: str = "general"
    importance: str = "ordinary"


class Question(Input):
    through_chapter_id: UUID
    question: str = Field(min_length=1, max_length=500)
    viewpoint_id: UUID | None = None
    model_profile_id: UUID | None = None
    preview_id: str | None = None


class World(Input):
    name: str
    rules: dict = Field(default_factory=dict)
    description: str = ""


class EntityType(Input):
    world_id: UUID
    name: str
    schema_body: dict = Field(default_factory=dict, alias="schema_json")


@api.get(B + "/worlds")
def worlds(request, project_id: UUID, branch_id: UUID, cursor: int = 0, limit: int = 50):
    b = branch(request.user.id, project_id, branch_id)
    return page(
        active(m.World, **scope(b)).order_by("created_at", "id"),
        "name rules description",
        cursor,
        limit,
    )


@api.post(B + "/worlds")
def world(request, project_id: UUID, branch_id: UUID, data: World):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        return fields(add(m.World, **scope(b), **data.model_dump()), "name rules description")


@api.post(B + "/entity-types")
def entity_type(request, project_id: UUID, branch_id: UUID, data: EntityType):
    b = branch(request.user.id, project_id, branch_id)
    validate_fields(data)
    one(m.World, **scope(b), pk=data.world_id)
    with actor(b.owner_id):
        return fields(
            add(
                m.EntityType,
                **scope(b),
                **data.model_dump(by_alias=True),
                definition_id=uuid4(),
                version=1,
            ),
            TYPE_VERSION_FIELDS,
        )


@api.post(B + "/facts")
def manual(request, project_id: UUID, branch_id: UUID, data: Manual):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        fact = add(
            m.Fact,
            **scope(b),
            **data.model_dump(exclude={"source"}),
            status="accepted",
            origin="manual",
            policy_version=1,
        )
        if src := data.source:
            require(s.head(b, src.chapter_id).final_id == src.revision_id, 409, "stale_revision")
            rev = one(m.Revision, **scope(b), pk=src.revision_id)
            require(
                src.quote.strip()
                and any(
                    p["id"] == str(src.paragraph_id) and src.quote in p["text"]
                    for p in rev.content_json
                ),
                422,
                "missing_evidence",
            )
            add(
                m.FactSource,
                **scope(b),
                fact_id=fact.id,
                **src.model_dump(),
                checksum=digest(src.quote),
            )
        return fields(fact, "kind body status origin importance")


@api.get(B + "/facts/{fact_id}/sources")
def sources(
    request, project_id: UUID, branch_id: UUID, fact_id: UUID, cursor: int = 0, limit: int = 50
):
    b = branch(request.user.id, project_id, branch_id)
    one(m.Fact, **scope(b), pk=fact_id)
    return page(
        active(m.FactSource, **scope(b), fact_id=fact_id),
        "chapter_id revision_id paragraph_id quote",
        cursor,
        limit,
    )


def history(b, data, kinds=None):
    c, p, access = engine.model_access(b, data.model_profile_id)
    require(
        data.scope in ("all", "selected") and (data.scope == "selected") == bool(data.chapter_ids)
    )
    cfg = digest(
        [p.id, runtime_version(p), c.endpoint_version, "extract-v1"]
        if kinds is None
        else [p.id, runtime_version(p), c.endpoint_version, "extract-v2", kinds]
    )
    ids = active(m.Chapter, **scope(b)).values("id")
    qs = active(m.ChapterHead, **scope(b), chapter_id__in=ids).order_by("chapter_id")
    if data.chapter_ids:
        qs = qs.filter(chapter_id__in=data.chapter_ids)
    rows = list(qs)
    require(rows and (not data.chapter_ids or len(rows) == len(data.chapter_ids)))
    success = set(
        active(m.AnalysisItem, **scope(b), config_hash=cfg, status="completed").values_list(
            "revision_id", flat=True
        )
    )
    items = [
        {
            "chapter_id": str(h.chapter_id),
            "revision_id": str(h.final_id or h.draft_id),
            "reused": (h.final_id or h.draft_id) in success,
        }
        for h in rows
    ]
    selected = {"config": cfg, "items": items, "reused": sum(x["reused"] for x in items)}
    return selected, access


@api.post(B + "/analysis/preview")
def preview(request, project_id: UUID, branch_id: UUID, data: Analysis):
    selected, access = history(branch(request.user.id, project_id, branch_id), data)
    return selected | {"preview_hash": digest([selected, access])}


@api.post(B + "/analysis", response={202: dict})
def analyze(request, project_id: UUID, branch_id: UUID, data: Analysis):
    uid = request.user.id
    with actor(uid):
        b = branch(uid, project_id, branch_id, True)

        def perform():
            selected, access = history(b, data)
            require(
                data.preview_hash is None or data.preview_hash == digest([selected, access]),
                409,
                "stale_preview",
                "分析范围、版本或模型配置已变化，请重新预览",
            )
            t = engine.submit(
                uid,
                data.model_dump(mode="json"),
                "analyze_history",
                digest([request.path, request.headers["Idempotency-Key"]]),
                b,
                expected_access=access,
            )
            for item in selected["items"]:
                add(
                    m.AnalysisItem,
                    **scope(b),
                    task_id=t.id,
                    chapter_id=item["chapter_id"],
                    revision_id=item["revision_id"],
                    config_hash=selected["config"],
                    status="reused" if item["reused"] else "queued",
                )
            return {"task_id": t.id, "reused": selected["reused"]}

        return Status(202, replay(request, data.model_dump(), perform))


@api.get(T + "/items")
def items(
    request, project_id: UUID, branch_id: UUID, task_id: UUID, cursor: int = 0, limit: int = 50
):
    b = branch(request.user.id, project_id, branch_id)
    one(m.Task, **scope(b), id=task_id)
    columns = "chapter_id revision_id status config_hash created_at"
    result = page(
        active(m.AnalysisItem, **scope(b), task_id=task_id).defer("result_ref"),
        columns,
        cursor,
        limit,
    )
    rows = result["items"]
    revisions = {r["revision_id"] for r in rows}
    sequences = dict(active(m.Revision, **scope(b), id__in=revisions).values_list("id", "seq"))
    records = active(
        m.DerivedRecord,
        **scope(b),
        kind="analysis_chapter",
        status="active",
        revision_id__in=revisions,
    ).order_by("-created_at", "-id")
    # 同版并发分析可能有多份结果。原任务只看本项，复用只看创建时已有的同配置结果。
    by_revision = {}
    for rev, created, payload in records.values_list("revision_id", "created_at", "payload"):
        by_revision.setdefault((rev, payload.get("config")), []).append((created, payload))
    for row in rows:
        rev = row["revision_id"]
        records = by_revision.get((rev, row.pop("config_hash")), [])
        started = row.pop("created_at")
        summary = {}
        for created, payload in records:
            if (row["status"] == "completed" and payload.get("item_id") == str(row["id"])) or (
                row["status"] == "reused" and created <= started
            ):
                summary = payload
                break
        row.update(
            revision_seq=sequences.get(rev),
            proposal_count=summary.get("proposal_count"),
            missing_evidence_count=summary.get("missing_evidence_count"),
        )
    return result


def check_item(b, item):
    h = s.head(b, item.chapter_id)
    require((h.final_id or h.draft_id) == item.revision_id, 409, "stale_revision")
    return h


def execute_analysis(n, t, b):
    for item in (
        active(m.AnalysisItem, **scope(b), task_id=t.id)
        .filter(status__in=["queued", "failed"])
        .order_by("created_at")
    ):
        version, initial = item.lock_version, item.status
        check_item(b, item)
        r = one(m.Revision, **scope(b), pk=item.revision_id)
        if not r.plain_text.strip():
            with actor(SYSTEM):
                branch(b.owner_id, b.project_id, b.id, True)
                engine.current(n)
                check_item(b, item)
                change(item, status="empty")
            continue
        kinds = t.input_refs.get("kinds", ["general"])
        prompt = encode(
            {
                "kinds": kinds,
                "task": "仅按 kinds 从本章提取事实，kind 为 general（普通事实）或 character_state（人物状态），返回 JSON 数组。body 是事实，quote 必须是连续原文，importance 区分 ordinary 和 major，conflict 标注是否存在冲突，confidence 为 0 到 1。",
                "text": r.plain_text,
            }
        )
        try:
            output = engine.invoke(n, prompt, guard=lambda item=item: check_item(b, item))
            rows = json.loads(output)
            require(isinstance(rows, list))
            with actor(SYSTEM):
                branch(b.owner_id, b.project_id, b.id, True)
                engine.current(n)
                h = check_item(b, item)
                policies = {
                    p.fact_kind: p
                    for p in active(m.MemoryPolicy, owner_id=b.owner_id, project_id=b.project_id)
                }
                accepted_rows = []
                missing_evidence = 0
                verified_facts = []
                for row in rows:
                    require(
                        isinstance(row, dict)
                        and isinstance(row.get("body"), str)
                        and row["body"].strip()
                    )
                    kind = row.get("kind", "general")
                    if kind not in kinds:
                        continue
                    accepted_rows.append(row)
                    policy = policies.get(kind, policies.get("general"))
                    quote = row.get("quote", "")
                    require(isinstance(quote, str))
                    para = next((p for p in r.content_json if quote and quote in p["text"]), None)
                    if not para:
                        missing_evidence += 1
                    ordinary = row.get("importance") == "ordinary"
                    verified = (
                        ordinary
                        and h.final_id == r.id
                        and para
                        and quote == row["body"]
                        and row.get("conflict") is False
                    )
                    auto = (
                        verified
                        and policy
                        and policy.mode == "automatic"
                        and policy.updated_at <= t.created_at
                    )
                    f = add(
                        m.Fact,
                        **scope(b),
                        kind=kind,
                        body=row["body"],
                        status="accepted" if auto else "pending",
                        importance="ordinary" if ordinary else "major",
                        origin="analysis",
                        policy_version=policy.version if policy else 1,
                    )
                    if verified:
                        verified_facts.append(f"{f.id}:{f.lock_version}")
                    if para:
                        add(
                            m.FactSource,
                            **scope(b),
                            fact_id=f.id,
                            chapter_id=r.chapter_id,
                            revision_id=r.id,
                            paragraph_id=para["id"],
                            quote=quote,
                            checksum=digest(quote),
                        )
                change(item, status="completed", result_ref=encode(accepted_rows))
                add(
                    m.DerivedRecord,
                    **scope(b),
                    kind="analysis_chapter",
                    revision_id=r.id,
                    status="active",
                    order_version=b.order_version,
                    payload={
                        "item_id": str(item.id),
                        "config": item.config_hash,
                        "proposal_count": len(accepted_rows),
                        "missing_evidence_count": missing_evidence,
                        "verified_facts": verified_facts,
                    },
                )
        except Exception:
            with actor(SYSTEM):
                task = engine.locked_task(n.task_id)
                if engine.owns_lease(task, n):
                    active(
                        m.AnalysisItem,
                        **scope(b),
                        id=item.id,
                        task_id=task.id,
                        lock_version=version,
                        status=initial,
                    ).update(status="failed")
            raise
    with actor(SYSTEM):
        locked = branch(b.owner_id, b.project_id, b.id, True)
        task, _ = engine.current(n)
        record_coverage(locked, task)
        change(n, status="completed")
        engine.mark(task, "completed")


def eligible(b, data):
    return list(original_rows(b, data.through_chapter_id, data.viewpoint_id))


def question_plan(b, data, sources):
    basis = [b.id, b.order_version, sources, data.model_dump(exclude={"preview_id"})]
    target = access = None
    if data.model_profile_id:
        c, p, access = engine.model_access(b, data.model_profile_id)
        basis.append(access)
        target = {
            "endpoint": c.endpoint,
            "model_name": p.model_name,
            "settings": model_settings(p).model_dump(),
        }
    return digest(basis), access, target


@api.post(B + "/questions/preview")
def question_preview(request, project_id: UUID, branch_id: UUID, data: Question):
    b = branch(request.user.id, project_id, branch_id)
    rows = eligible(b, data)
    token, _, target = question_plan(b, data, source_manifest(rows))
    return {
        "order_version": b.order_version,
        "sources": sorted({str(r.id) for r, _, _, _ in rows}),
        "preview_id": token,
        "target": target,
    }


@api.post(B + "/questions")
def ask(request, project_id: UUID, branch_id: UUID, data: Question):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        params = data.model_dump(mode="json")

        def execute():
            rows = eligible(b, data)
            sources = source_manifest(rows)
            token, access, _ = question_plan(b, data, sources)
            require(data.preview_id is None or data.preview_id == token, 409, "stale_question")
            matches = []
            terms = data.question.strip("？? ").split()
            require(terms)
            for r, pid, text, start in rows:
                for term in terms:
                    if term in text:
                        matches.append((r, pid, term, text.index(term) + start))
                        break
            key = digest([request.path, request.headers["Idempotency-Key"]])
            if data.model_profile_id:
                t = engine.submit(b.owner_id, params, "question", key, b, expected_access=access)
            else:
                t = add(
                    m.Task,
                    **scope(b),
                    scope="project",
                    kind="question",
                    idempotency_key=key,
                    request_hash=digest(params),
                    status="completed",
                    generation=1,
                    input_refs=params,
                    available_at=now(),
                )
            obj = add(
                m.QuestionScope,
                **scope(b),
                task_id=t.id,
                through_chapter_id=data.through_chapter_id,
                order_version=b.order_version,
                viewpoint_id=data.viewpoint_id,
                source_manifest=sources,
                question=data.question,
                answer=None if data.model_profile_id else ("找到原文匹配" if matches else "未知"),
                status=t.status,
            )
            if not data.model_profile_id:
                for r, pid, quote, pos in matches[:20]:
                    add(
                        m.AnswerEvidence,
                        **scope(b),
                        question_id=obj.id,
                        chapter_id=r.chapter_id,
                        revision_id=r.id,
                        paragraph_id=pid,
                        range_start=pos,
                        range_end=pos + len(quote),
                        quote=quote,
                    )
            return answer(obj)

        return replay(request, params, execute)


def answer(obj):
    ev = [
        fields(x, "chapter_id revision_id paragraph_id range_start range_end quote")
        for x in active(m.AnswerEvidence, question_id=obj.id)
    ]
    return fields(obj, "question answer status task_id through_chapter_id viewpoint_id") | {
        "question_id": obj.id,
        "unknown": not ev,
        "evidence": ev,
    }


@api.get(T + "/answer")
def task_answer(request, project_id: UUID, branch_id: UUID, task_id: UUID):
    b = branch(request.user.id, project_id, branch_id)
    one(m.Task, **scope(b), pk=task_id, kind="question")
    obj = one(m.QuestionScope, **scope(b), task_id=task_id)
    check_sources(b, obj)
    return answer(obj)


@api.get(B + "/questions/{question_id}")
def get_answer(request, project_id: UUID, branch_id: UUID, question_id: UUID):
    b = branch(request.user.id, project_id, branch_id)
    obj = one(m.QuestionScope, **scope(b), pk=question_id)
    check_sources(b, obj)
    return answer(obj)


def check_sources(b, obj):
    rows = eligible(
        b,
        Question(
            question=obj.question,
            through_chapter_id=obj.through_chapter_id,
            viewpoint_id=obj.viewpoint_id,
        ),
    )
    require(
        obj.order_version == b.order_version and source_manifest(rows) == obj.source_manifest,
        409,
        "stale_question",
    )
    return rows


def execute_question(n, t, b):
    obj = one(m.QuestionScope, **scope(b), task_id=t.id)
    rows = list(question_rows(check_sources(b, obj), obj.question))
    result = (
        json.loads(
            engine.invoke(
                n,
                encode(
                    {
                        "task": "依据资料回答，输出 JSON 对象 answer、quote。无依据时 quote 为空。",
                        "question": obj.question,
                        "sources": [x[2] for x in rows],
                    }
                ),
                guard=lambda: check_sources(branch(b.owner_id, b.project_id, b.id), obj),
            )
        )
        if rows
        else {}
    )
    with actor(SYSTEM):
        task, current_branch = engine.current(n)
        check_sources(current_branch, obj)
        quote = result.get("quote")
        found = False
        for r, pid, text, start in rows:
            if quote and quote in text:
                pos = start + text.index(quote)
                found = True
                add(
                    m.AnswerEvidence,
                    **scope(b),
                    question_id=obj.id,
                    chapter_id=r.chapter_id,
                    revision_id=r.id,
                    paragraph_id=pid,
                    quote=quote,
                    range_start=pos,
                    range_end=pos + len(quote),
                )
                break
        change(obj, answer=result["answer"] if found else "未知", status="completed")
        change(n, status="completed")
        engine.mark(task, "completed")


def extraction_receipt(task):
    result = {"extraction_task_id": task.id if task else None}
    if task and task.status == "failed" and task.queue_reason:
        result["extraction_error"] = task.queue_reason
    return result


def extract_final(b, f, is_new):
    key = digest(["extract", f.id])
    prev = active(m.Task, **scope(b), idempotency_key=key).first()
    if prev or not is_new:
        return extraction_receipt(prev)
    from .automation import EXTRACTIONS, Policy

    policy = Policy(b.owner_id, b.project_id)
    model_id = policy.model(True)
    enabled = [k for k in EXTRACTIONS if policy.values[k]]
    if not model_id or not enabled:
        return extraction_receipt(None)
    kinds = ["general" if k == "extraction" else "character_state" for k in enabled]
    try:
        data = Analysis(scope="selected", chapter_ids=[f.chapter_id], model_profile_id=model_id)
        selection, access = history(b, data, kinds)
        t = engine.submit(
            b.owner_id,
            data.model_dump(mode="json")
            | {"auto_policy": policy.freeze(enabled), "kinds": kinds, "finalization_id": str(f.id)},
            "extract",
            key,
            b,
            chapter=f.chapter_id,
            rev=f.revision_id,
            expected_access=access,
        )
    except Problem as exc:
        # 授权或配置失效不撤销定稿，也不能创建可执行的任务。
        if exc.status not in (403, 404, 409, 422):
            raise
        return {"extraction_task_id": None, "extraction_error": exc.code}
    add(
        m.AnalysisItem,
        **scope(b),
        task_id=t.id,
        chapter_id=f.chapter_id,
        revision_id=f.revision_id,
        config_hash=selection["config"],
        status="reused" if selection["reused"] else t.status,
    )
    return extraction_receipt(t)


class AnswerNote(Input):
    title: str = Field(min_length=1)
    body: str | None = None


@api.post(B + "/questions/{question_id}/notes")
def note_answer(request, project_id: UUID, branch_id: UUID, question_id: UUID, data: AnswerNote):
    b = branch(request.user.id, project_id, branch_id)
    obj = one(m.QuestionScope, **scope(b), id=question_id, status="completed")
    check_sources(b, obj)
    body = data.body or obj.answer
    require(body)
    with actor(request.user.id):
        return fields(
            add(
                m.Asset,
                owner_id=request.user.id,
                kind="question_note",
                title=data.title,
                body=body,
                checksum=digest(body),
                tags=[],
            ),
            "title body",
        )


def visible_facts(b, refs):
    ids = set(refs.get("fact_ids", [])) - set(refs.get("excluded_ids", []))
    if not ids:
        return []
    order = list(
        active(m.Chapter, **scope(b)).order_by("sort_key", "id").values_list("id", flat=True)
    )
    limit = UUID(refs.get("through_chapter_id") or refs["chapter_id"])
    target = UUID(refs["chapter_id"])
    require(limit in order and target in order and order.index(limit) <= order.index(target))
    at = order[: order.index(limit) + 1]
    role = refs.get("viewpoint_id")
    if role:
        one(m.Entity, **scope(b), id=role)
    result = []
    excluded = hidden_paragraphs(b, refs.get("excluded_ids", []))
    for pk in sorted(ids):
        f = one(m.Fact, **scope(b), id=pk, status="accepted")
        if (
            role
            and not active(
                m.Knowledge,
                **scope(b),
                character_id=role,
                fact_id=f.id,
                learned_at__in=at,
                belief="known",
            ).exists()
        ):
            continue
        evidence = []
        sources = active(m.FactSource, **scope(b), fact_id=f.id).order_by("id")
        for src in sources:
            if (
                excluded_source(src, excluded)
                or src.chapter_id not in at
                or s.head(b, src.chapter_id).final_id != src.revision_id
            ):
                break
            evidence.append(
                {"revision": str(src.revision_id), "quote": src.quote, "source_id": str(src.id)}
            )
        else:
            if evidence or (f.origin == "manual" and not role):
                result.append({"id": pk, "body": f.body, "evidence": evidence})
    return result


def source_manifest(rows):
    return sorted(digest([r.id, pid, text, start]) for r, pid, text, start in rows)


TYPE_VERSION_FIELDS = "definition_id version name schema_json world_id"


def validate_fields(data):
    from .story import FIELD_TYPES

    definitions = data.schema_body.get("fields", {})
    require(
        data.name.strip()
        and isinstance(definitions, dict)
        and all(
            k.strip() and isinstance(v, str) and v in FIELD_TYPES for k, v in definitions.items()
        )
    )


@api.get(B + "/entity-types")
def type_list(request, project_id: UUID, branch_id: UUID, cursor: int = 0, limit: int = 50):
    b = branch(request.user.id, project_id, branch_id)
    return page(
        active(m.EntityType, **scope(b))
        .order_by("definition_id", "-version")
        .distinct("definition_id"),
        TYPE_VERSION_FIELDS,
        cursor,
        limit,
    )


@api.get(B + "/entity-types/{type_id}/versions")
def type_versions(
    request, project_id: UUID, branch_id: UUID, type_id: UUID, cursor: int = 0, limit: int = 50
):
    b = branch(request.user.id, project_id, branch_id)
    obj = one(m.EntityType, **scope(b), pk=type_id)
    return page(
        active(m.EntityType, **scope(b), definition_id=obj.definition_id).order_by("-version"),
        TYPE_VERSION_FIELDS,
        cursor,
        limit,
    )


@api.post(B + "/entity-types/{type_id}/versions")
def type_revision(request, project_id: UUID, branch_id: UUID, type_id: UUID, data: EntityType):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)

        def write():
            validate_fields(data)
            base = one(m.EntityType, **scope(b), pk=type_id, world_id=data.world_id)
            require(
                not active(
                    m.EntityType,
                    **scope(b),
                    definition_id=base.definition_id,
                    version__gt=base.version,
                ).exists(),
                409,
                "version_conflict",
            )
            return fields(
                add(
                    m.EntityType,
                    **scope(b),
                    definition_id=base.definition_id,
                    version=base.version + 1,
                    **data.model_dump(by_alias=True),
                ),
                TYPE_VERSION_FIELDS,
            )

        return replay(request, data.model_dump(), write)


class UpgradeFields(Input):
    target_type_id: UUID
    lock_version: int
    rename: dict[str, str] = Field(default_factory=dict)
    defaults: dict = Field(default_factory=dict)


@api.post(B + "/entities/{entity_id}/upgrade")
def upgrade_fields(
    request, project_id: UUID, branch_id: UUID, entity_id: UUID, data: UpgradeFields
):
    from .story import COLS, validate_resource

    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)

        def write():
            obj = one(m.Entity, **scope(b), pk=entity_id)
            require(not obj.locked, 409, "locked")
            require(obj.lock_version == data.lock_version, 409, "version_conflict")
            base = one(m.EntityType, **scope(b), pk=obj.type_id)
            target = one(
                m.EntityType,
                **scope(b),
                pk=data.target_type_id,
                world_id=obj.world_id,
                definition_id=base.definition_id,
            )
            require(target.version > base.version and set(data.rename) <= set(obj.attributes))
            attrs = {data.rename.get(k, k): v for k, v in obj.attributes.items()}
            require(
                len(attrs) == len(obj.attributes) and not set(attrs).intersection(data.defaults),
                422,
                "field_collision",
            )
            values = {"attributes": attrs | data.defaults, "type_id": target.id}
            validate_resource(b, "entity", values, obj)
            change(obj, **values)
            return fields(obj, COLS["entity"])

        return replay(request, data.model_dump(), write)


def record_coverage(b, task):
    """每层汇总都保留完整的原文版本集合，换版时无需递归遍历。"""
    data = active(m.AnalysisItem, **scope(b), task_id=task.id).order_by("created_at", "id")
    rows = list(data)
    if not rows:
        return
    ids = {row.chapter_id for row in rows}
    chapters = active(m.Chapter, **scope(b), id__in=ids).values("id")
    heads = {
        h.chapter_id: h.final_id or h.draft_id
        for h in active(m.ChapterHead, **scope(b), chapter_id__in=chapters)
    }
    require(
        all(
            heads.get(x.chapter_id) == x.revision_id
            and x.status in ("completed", "reused", "empty")
            for x in rows
        ),
        409,
        "stale_revision",
    )
    sources = {r.revision_id for r in rows}
    items = [
        {"chapter_id": str(r.chapter_id), "revision_id": str(r.revision_id), "status": r.status}
        for r in rows
    ]
    payload = {
        "task_id": str(task.id),
        "items": items,
        "reused": sum(r.status == "reused" for r in rows),
    }
    coverage = add(
        m.DerivedRecord,
        **scope(b),
        kind="analysis_coverage",
        revision_id=rows[0].revision_id,
        payload=payload,
        status="active",
        order_version=b.order_version,
    )
    m.Dependency.objects.bulk_create(
        [m.Dependency(**scope(b), derived_id=coverage.id, source_version=rev) for rev in sources]
    )


@api.get(T + "/coverage")
def analysis_coverage(request, project_id: UUID, branch_id: UUID, task_id: UUID):
    b = branch(request.user.id, project_id, branch_id)
    one(m.Task, **scope(b), pk=task_id)
    row = one(m.DerivedRecord, **scope(b), kind="analysis_coverage", payload__task_id=str(task_id))
    revs = set(
        active(m.Dependency, **scope(b), derived_id=row.id).values_list("source_version", flat=True)
    )
    valid = (
        row.status == "active"
        and row.order_version == b.order_version
        and revs == {UUID(x["revision_id"]) for x in row.payload["items"]}
    )
    chapters = active(m.Chapter, **scope(b)).values("id")
    live = {
        h.final_id or h.draft_id for h in active(m.ChapterHead, **scope(b), chapter_id__in=chapters)
    }
    return {"id": row.id, "active": valid and revs <= live, **row.payload}
