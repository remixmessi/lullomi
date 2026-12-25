from difflib import unified_diff
from typing import Literal
from uuid import UUID

from django.db.models import Q
from ninja import Status
from pydantic import Field, TypeAdapter

from common.db import (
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
from common.model_settings import matches_version
from common.web import B, C, Input, api
from worker import engine

from . import models as m
from . import services as s
from .story import COLS


class Guide(Input):
    step: int = Field(ge=0, le=4)
    fields: dict[str, str] = Field(max_length=20)
    locked: list[str] = Field(default_factory=list, max_length=20)


class DiscussionSource(Input):
    id: UUID
    lock_version: int


class Discussion(Input):
    endpoint_version: int
    profile_version: int
    source: DiscussionSource | None = None


class Direction(Input):
    title: str = Field(min_length=1, max_length=100)
    body: str = Field(min_length=1, max_length=20000)


class Plan(Input):
    mode: Literal["free", "wizard", "dialogue"]
    title: str = Field(min_length=1)
    body: str = ""
    model_profile_id: UUID | None = None
    guide: Guide | None = None
    discussion: Discussion | None = None


class Decide(Input):
    action: Literal["accept", "skip", "restore", "lock", "unlock"]


class Outline(Input):
    title: str = Field(min_length=1)
    body: str
    locked: bool = False
    lock_version: int | None = None


@api.get(B + "/outline-proposals")
def plans(request, project_id: UUID, branch_id: UUID, cursor: int = 0, limit: int = 50):
    b = branch(request.user.id, project_id, branch_id)
    return page(
        active(m.PlanningItem, **scope(b)).exclude(mode="history").order_by("-created_at", "id"),
        "mode outline_id proposal status locked",
        cursor,
        limit,
    )


def discussion_input(b, question, source):
    require(0 < len(question.strip()) <= 20000)
    if not source:
        return question
    item = one(m.PlanningItem, **scope(b), id=source["id"])
    require(
        item.mode in ("free", "wizard", "dialogue")
        and item.status in ("pending", "accepted")
        and item.lock_version == source["lock_version"],
        409,
        "stale_outline",
    )
    if item.status != "accepted":
        check_result(b, item)
    sample = encode({"question": question, "reference": item.proposal["body"]})
    require(len(sample) <= 60000, 413, "narrow_selection")
    return sample


def directions(b, task, output):
    choices = TypeAdapter(list[Direction]).validate_json(output)
    require(len(choices) == 3 and len({c.title.strip() for c in choices}) == 3)
    require(all(c.title.strip() and c.body.strip() for c in choices))
    require(len({c.body.strip() for c in choices}) == 3)
    for position, choice in enumerate(choices, 1):
        add(
            m.PlanningItem,
            **scope(b),
            mode="dialogue",
            status="pending",
            proposal={
                "title": choice.title,
                "body": choice.body,
                "task_id": str(task.id),
                "question": task.input_refs["question"],
                "direction": position,
            },
        )


@api.post(B + "/outline-proposals")
def propose(request, project_id: UUID, branch_id: UUID, data: Plan):
    uid = request.user.id
    with actor(uid):
        b = branch(uid, project_id, branch_id, True)

        def write():
            require(data.guide is None or (data.mode == "wizard" and not data.body))
            require(data.discussion is None or data.mode == "dialogue")
            if data.mode == "dialogue":
                require(data.model_profile_id and data.body.strip())
                connection, model, access = engine.model_access(b, data.model_profile_id)
                params = {
                    "title": data.title,
                    "sample": data.body,
                    "node": {"type": "outline", "prompt": "只提供策划提案，不生成正文。"},
                    "model_profile_id": str(data.model_profile_id),
                }
                if data.discussion:
                    opts = data.discussion
                    require(
                        opts.endpoint_version == connection.endpoint_version
                        and matches_version(model, opts.profile_version),
                        409,
                        "target_changed",
                    )
                    source = opts.source.model_dump(mode="json") if opts.source else None
                    params.update(
                        question=data.body,
                        discussion_source=source,
                        sample=discussion_input(b, data.body, source),
                        node={
                            "type": "outline",
                            "prompt": "根据作者问题及可选参考，给出三套不同的小说策划方向。只返回 JSON 数组，恰好三项，每项仅含 title 和 body 两个非空字符串。标题和方案各不重复，不生成正文。",
                        },
                    )
                t = engine.submit(
                    uid,
                    params,
                    "planning",
                    digest([request.path, request.headers["Idempotency-Key"]]),
                    b,
                    expected_access=access,
                )
                return {"task_id": t.id}
            proposal = {"title": data.title, "body": data.body}
            if guide := data.guide:
                require(set(guide.locked) <= guide.fields.keys())
                require(
                    all(
                        key.strip() and len(key) <= 50 and value.strip()
                        for key, value in guide.fields.items()
                    )
                )
                proposal["body"] = "\n".join(f"{k}：{v}" for k, v in guide.fields.items())
                require(len(proposal["body"]) <= 60000, 413, "narrow_selection")
                proposal["guide"] = guide.model_dump()
            obj = add(
                m.PlanningItem,
                **scope(b),
                mode=data.mode,
                status="pending",
                proposal=proposal,
            )
            return fields(obj, "mode proposal status")

        return replay(
            request,
            data.model_dump(
                exclude={k for k in ("guide", "discussion") if getattr(data, k) is None}
            ),
            write,
        )


@api.post(B + "/outline-proposals/{item_id}/decisions")
def decide_plan(request, project_id: UUID, branch_id: UUID, item_id: UUID, data: Decide):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        item = one(m.PlanningItem, **scope(b), id=item_id)

        require(item.mode != "history" and item.status != "archived", 409, "read_only")

        def write():
            if data.action in ("lock", "unlock"):
                change(item, locked=data.action == "lock")
            else:
                require(not item.locked and not item.outline_id, 409, "locked")
                if data.action == "accept":
                    require(item.status == "pending", 409, "invalid_transition")
                    check_result(b, item)
                    if item.mode == "rolling":
                        plan = item.proposal
                        ch = plan["chapter_id"]
                        require(outline_basis(b, [ch])[0] == plan["base"], 409, "stale_outline")
                        outline = store_outline(
                            b,
                            ch,
                            Outline(
                                title=plan["title"],
                                body=plan["body"],
                                lock_version=plan["base"]["lock_version"],
                            ),
                        )
                        change(item, status="accepted", outline_id=outline.id)
                        return fields(item, "mode outline_id status locked")
                    outline = add(
                        m.OutlineNode,
                        **scope(b),
                        kind="plan",
                        position=active(m.OutlineNode, **scope(b)).count() + 1,
                        status="planned",
                        title=item.proposal["title"],
                        body=item.proposal["body"],
                    )
                    change(item, status="accepted", outline_id=outline.id)
                else:
                    change(item, status="skipped" if data.action == "skip" else "pending")
            return fields(item, "mode outline_id status locked")

        return replay(request, data.model_dump(), write)


@api.get(C + "/outline")
def outline(request, project_id: UUID, branch_id: UUID, chapter_id: UUID):
    b = branch(request.user.id, project_id, branch_id)
    s.head(b, chapter_id)
    return fields(
        one(m.OutlineNode, **scope(b), kind="chapter", chapter_id=chapter_id), COLS["outline"]
    )


@api.put(C + "/outline")
def save_outline(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, data: Outline):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        return fields(store_outline(b, chapter_id, data), COLS["outline"])


def store_outline(b, chapter_id, data):
    s.head(b, chapter_id)
    where = scope(b) | {"chapter_id": chapter_id, "kind": "chapter"}
    item = active(m.OutlineNode, **where).first()
    values = data.model_dump(exclude={"lock_version"})
    if item:
        require(data.lock_version == item.lock_version, 409, "version_conflict")
        require(
            not item.locked
            or (not data.locked and item.body == data.body and item.title == data.title),
            409,
            "locked",
        )
        remember(b, item)
        change(item, revision_no=item.revision_no + 1, **values)
    else:
        item = add(
            m.OutlineNode,
            **where,
            **values,
            position=one(m.Chapter, **scope(b), id=chapter_id).sort_key,
            status="planned",
        )
    return item


class AliasIn(Input):
    alias: str = Field(min_length=1, max_length=100)


@api.post(B + "/entities/{entity_id}/aliases")
def add_alias(request, project_id: UUID, branch_id: UUID, entity_id: UUID, data: AliasIn):
    b = branch(request.user.id, project_id, branch_id)
    one(m.Entity, **scope(b), id=entity_id)
    with actor(b.owner_id):
        return fields(
            add(
                m.Alias,
                **scope(b),
                entity_id=entity_id,
                alias=data.alias,
                normalized=data.alias.casefold(),
            ),
            "entity_id alias",
        )


@api.get(B + "/knowledge-search")
def find_entities(request, project_id: UUID, branch_id: UUID, q: str):
    b = branch(request.user.id, project_id, branch_id)
    require(0 < len(q.strip()) <= 200)
    alias = active(m.Alias, **scope(b), normalized__contains=q.casefold()).values("entity_id")
    entities = active(m.Entity, **scope(b)).filter(
        Q(id__in=alias) | Q(normalized__contains=q.casefold())
    )
    return {
        "entities": page(entities, "name world_id type_id attributes"),
        "facts": page(
            active(m.Fact, **scope(b), status="accepted", body__icontains=q), "kind body origin"
        ),
    }


class Rolling(Input):
    chapter_ids: list[UUID] = Field(min_length=1, max_length=30)
    model_profile_id: UUID
    instruction: str = Field(min_length=1, max_length=5000)


class ProposedChapter(Input):
    chapter_id: UUID
    title: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20000)


def outline_basis(b, chapter_ids):
    rows = []
    for pk in chapter_ids:
        s.head(b, pk)
        ch = one(m.Chapter, **scope(b), id=pk)
        qs = active(m.OutlineNode, **scope(b), chapter_id=pk, kind="chapter")
        require(qs.count() <= 1, 409, "ambiguous_outline")
        o = qs.first()
        rows.append(
            {
                "chapter_id": str(pk),
                "order_version": b.order_version,
                "chapter_title": ch.title,
                "outline_id": str(o.id) if o else None,
                "lock_version": o.lock_version if o else None,
                "locked": bool(o and o.locked),
                "title": o.title if o else ch.title,
                "body": o.body if o else "",
            }
        )
    return rows


@api.post(B + "/outline-batches", response={202: dict})
def rolling(request, project_id: UUID, branch_id: UUID, data: Rolling):
    uid = request.user.id
    with actor(uid):
        b = branch(uid, project_id, branch_id, True)

        def submit():
            _, _, access = engine.model_access(b, data.model_profile_id)
            require(len(data.chapter_ids) == len(set(data.chapter_ids)))
            rows = outline_basis(b, data.chapter_ids)
            locked = [r for r in rows if r["locked"]]
            selected = [r["chapter_id"] for r in rows if not r["locked"]]
            require(selected, 409, "locked")
            sample = encode(
                {
                    "instruction": data.instruction,
                    "selected": selected,
                    "current": [r for r in rows if not r["locked"]],
                    "locked": locked,
                }
            )
            require(len(sample) <= 60000, 413, "narrow_selection")
            refs = data.model_dump(mode="json") | {
                "outline_basis": rows,
                "sample": sample,
                "node": {
                    "type": "outline",
                    "prompt": "只为 selected 中每章拟细纲，遵守 locked 的内容。返回 JSON 数组，每项只有 chapter_id、title、body 三个字段。禁止生成正文。",
                },
            }
            task = engine.submit(
                uid,
                refs,
                "planning",
                digest([request.path, request.headers["Idempotency-Key"]]),
                b,
                expected_access=access,
            )
            return {
                "task_id": task.id,
                "selected": selected,
                "preserved": [x["chapter_id"] for x in locked],
            }

        return Status(202, replay(request, data.model_dump(), submit))


def rolling_proposals(b, task, output):
    refs = task.input_refs
    rows = TypeAdapter(list[ProposedChapter]).validate_json(output)
    selected = {x["chapter_id"]: x for x in refs["outline_basis"] if not x["locked"]}
    require(
        len(rows) == len(selected) and {str(r.chapter_id) for r in rows} == set(selected),
        422,
        "outline_scope_mismatch",
    )
    for row in rows:
        base = selected[str(row.chapter_id)]
        add(
            m.PlanningItem,
            **scope(b),
            mode="rolling",
            status="pending",
            proposal=row.model_dump(mode="json")
            | {"base": base, "diff": compare_text(base, row.model_dump()), "task_id": str(task.id)},
        )


def outline_text(item):
    return {k: getattr(item, k) for k in ("revision_no", "title", "body", "locked")}


def remember(b, item):
    add(
        m.PlanningItem,
        **scope(b),
        mode="history",
        outline_id=item.id,
        status="archived",
        locked=True,
        proposal=outline_text(item),
    )


def compare_text(left, right):
    def lines(item):
        return [item["title"], *item["body"].split("\n")]

    return "\n".join(
        unified_diff(lines(left), lines(right), fromfile="before", tofile="after", lineterm="")
    )


def history(b, item):
    return active(m.PlanningItem, **scope(b), mode="history", outline_id=item.id).order_by(
        "-created_at", "-id"
    )


def version_text(b, item, version):
    if item.revision_no == version:
        return outline_text(item)
    result = history(b, item).filter(proposal__revision_no=version).first()
    require(result, 404, "not_found")
    return result.proposal


VERSIONS = B + "/outlines/{outline_id}/versions"


@api.get(VERSIONS)
def outline_versions(
    request, project_id: UUID, branch_id: UUID, outline_id: UUID, cursor: int = 0, limit: int = 25
):
    b = branch(request.user.id, project_id, branch_id)
    item = one(m.OutlineNode, **scope(b), pk=outline_id)
    require(0 <= cursor <= 2**31 and 1 <= limit <= 100)
    start = max(0, cursor - 1)
    items = [] if cursor else [outline_text(item)]
    items.extend(x.proposal for x in history(b, item)[start : cursor + limit])
    return {"items": items[:limit], "next_cursor": cursor + limit if len(items) > limit else None}


@api.get(VERSIONS + "/{version}/compare")
def outline_compare(
    request, project_id: UUID, branch_id: UUID, outline_id: UUID, version: int, to: int
):
    b = branch(request.user.id, project_id, branch_id)
    item = one(m.OutlineNode, **scope(b), pk=outline_id)
    before = version_text(b, item, version)
    after = version_text(b, item, to)
    return {"before": before, "after": after, "diff": compare_text(before, after)}


class RestoreOutline(Input):
    lock_version: int


@api.post(VERSIONS + "/{version}/restore")
def restore_outline(
    request, project_id: UUID, branch_id: UUID, outline_id: UUID, version: int, data: RestoreOutline
):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)

        def restore():
            item = one(m.OutlineNode, **scope(b), id=outline_id)
            require(not item.locked, 409, "locked")
            require(item.lock_version == data.lock_version, 409, "version_conflict")
            old = version_text(b, item, version)
            remember(b, item)
            change(item, title=old["title"], body=old["body"], revision_no=item.revision_no + 1)
            return fields(item, COLS["outline"])

        return replay(request, data.model_dump(), restore)


class PlanPart(Input):
    item_id: UUID
    lock_version: int
    label: str = Field(min_length=1, max_length=80)
    start: int = Field(default=0, ge=0)
    end: int | None = Field(default=None, gt=0)
    locked: bool = False


class Composition(Input):
    title: str = Field(min_length=1, max_length=300)
    parts: list[PlanPart] = Field(min_length=1, max_length=30)


class Redo(Input):
    lock_version: int
    labels: list[str] = Field(min_length=1, max_length=30)
    instruction: str = Field(min_length=1, max_length=5000)
    model_profile_id: UUID


class Replacement(Input):
    label: str
    body: str = Field(min_length=1, max_length=20000)


def check_sources(b, basis):
    # 只检查显式选取的原始提案。历史轮次保留副本，避免递归遍历聊天记录。
    for pk, version in basis.items():
        item = one(m.PlanningItem, **scope(b), pk=pk)
        require(
            item.lock_version == version and item.status in ("pending", "accepted"),
            409,
            "stale_outline",
        )
        require(item.mode in ("free", "wizard", "dialogue"), 409, "invalid_source")
        if item.status != "accepted":
            check_result(b, item)


def check_result(b, item):
    proposal = item.proposal
    if item.mode in ("dialogue", "rolling") or proposal.get("source") or proposal.get("task_id"):
        require(proposal.get("task_id"), 409, "stale_result")
        task = one(m.Task, **scope(b), id=proposal["task_id"], kind="planning", status="completed")
        engine.validate_result(task)
    if item.mode == "composition":
        check_sources(b, proposal["basis"])


def save_composition(b, title, parts, basis, **metadata):
    body = "\n".join(f"{part['label']}：{part['body']}" for part in parts)
    require(len(body) <= 60000, 413, "narrow_selection")
    return add(
        m.PlanningItem,
        **scope(b),
        mode="composition",
        status="pending",
        proposal={"title": title, "body": body, "parts": parts, "basis": basis, **metadata},
    )


@api.post(B + "/outline-proposals/compose")
def compose_plan(request, project_id: UUID, branch_id: UUID, data: Composition):
    uid = request.user.id
    with actor(uid):
        b = branch(uid, project_id, branch_id, True)

        def compose():
            parts, basis = [], {}
            labels = set()
            for part in data.parts:
                key = str(part.item_id)
                label = part.label.strip()
                require(label and label not in labels and "\n" not in label and "\r" not in label)
                labels.add(label)
                require(
                    basis.setdefault(key, part.lock_version) == part.lock_version,
                    409,
                    "stale_outline",
                )
                source = one(m.PlanningItem, **scope(b), id=key)
                text = source.proposal.get("body")
                require(isinstance(text, str))
                end = len(text) if part.end is None else part.end
                require(part.start < end <= len(text) and text[part.start : end].strip())
                parts.append(
                    {
                        "label": label,
                        "body": text[part.start : end],
                        "locked": part.locked or source.locked,
                    }
                )
            check_sources(b, basis)
            item = save_composition(b, data.title, parts, basis)
            return fields(item, "mode proposal status")

        return replay(request, data.model_dump(), compose)


def check_composition(b, refs):
    item = one(m.PlanningItem, **scope(b), mode="composition", id=refs["composition_id"])
    require(
        item.lock_version == refs["lock_version"] and item.status == "pending" and not item.locked,
        409,
        "stale_outline",
    )
    check_sources(b, item.proposal["basis"])
    return item


@api.post(B + "/outline-proposals/{item_id}/regenerate", response={202: dict})
def redo_plan(request, project_id: UUID, branch_id: UUID, item_id: UUID, data: Redo):
    uid = request.user.id
    with actor(uid):
        b = branch(uid, project_id, branch_id, True)

        def submit():
            refs = data.model_dump(mode="json") | {"composition_id": str(item_id)}
            item = check_composition(b, refs)
            check_result(b, item)
            parts = item.proposal["parts"]
            selected = set(data.labels)
            require(len(selected) == len(data.labels) and selected <= {p["label"] for p in parts})
            require(not any(p["locked"] and p["label"] in selected for p in parts), 409, "locked")
            _, _, access = engine.model_access(b, data.model_profile_id)
            sample = encode(
                {
                    "instruction": data.instruction,
                    "selected": data.labels,
                    "parts": [p for p in parts if p["label"] in selected or p["locked"]],
                }
            )
            require(len(sample) <= 60000, 413, "narrow_selection")
            refs.update(
                sample=sample,
                node={
                    "type": "outline",
                    "prompt": "遵守锁定内容，仅为 selected 中每个标签返回一项。输出 JSON 数组，每项只含 label、body，禁止撰写正文。",
                },
            )
            task = engine.submit(
                uid,
                refs,
                "planning",
                digest([request.path, request.headers["Idempotency-Key"]]),
                b,
                expected_access=access,
            )
            return {"task_id": task.id}

        return Status(202, replay(request, data.model_dump(), submit))


def compose_result(b, task, output):
    refs = task.input_refs
    base = check_composition(b, refs).proposal
    rows = TypeAdapter(list[Replacement]).validate_json(output)
    replacements = {row.label: row.body for row in rows if row.body.strip()}
    require(
        len(rows) == len(replacements) and set(replacements) == set(refs["labels"]),
        422,
        "outline_scope_mismatch",
    )
    parts = []
    for part in base["parts"]:
        if part["label"] in replacements:
            require(not part["locked"], 409, "locked")
            part = part | {"body": replacements[part["label"]]}
        parts.append(part)
    save_composition(
        b,
        base["title"],
        parts,
        base["basis"],
        task_id=str(task.id),
        parent_id=refs["composition_id"],
    )
