from typing import Literal
from uuid import UUID

from django.db.models import OuterRef, Q, Subquery
from django.utils.timezone import now
from ninja import Body
from pydantic import Field, StrictBool

from common.db import (
    active,
    actor,
    add,
    branch,
    change,
    fields,
    lock_project,
    one,
    page,
    replay,
    require,
    scope,
)
from common.web import B, C, Input, P, api

from . import models as m
from . import services as s


class Handoff(Input):
    revision_id: UUID | None = None
    lock_version: int | None = Field(None, ge=0)
    summary: str = ""
    pending_items: list[str] = Field(default_factory=list)
    source_refs: list[UUID] = Field(default_factory=list)
    author_notes: str = ""


class Memory(Input):
    fact_kind: str = "general"
    mode: str = "balanced"
    extract_after_final: StrictBool | None = None
    model_profile_id: UUID | None = None


COLS = {
    "entity": "world_id type_id name normalized attributes locked",
    "outline": "parent_id chapter_id title kind position body locked revision_no status",
    "plotline": "title summary status",
    "foreshadow": "title status planned_chapter_id note",
}
MODELS = {
    "entity": m.Entity,
    "outline": m.OutlineNode,
    "plotline": m.Plotline,
    "foreshadow": m.Foreshadow,
}


def book(request, pid, bid):
    return branch(request.user.id, pid, bid)


def list_resource(request, pid, bid, kind, cursor: int = 0, limit: int = 50):
    b = book(request, pid, bid)
    return page(
        active(MODELS[kind], **scope(b)).order_by("created_at", "id"), COLS[kind], cursor, limit
    )


def create_resource(request, pid, bid, kind, data):
    values = data.get("data", data)
    allowed = set(COLS[kind].split())
    require(isinstance(values, dict) and set(values) <= allowed)
    with actor(request.user.id):
        b = branch(request.user.id, pid, bid, True)
        validate_resource(b, kind, values)
        if kind == "outline":
            for key, val in {
                "position": 1,
                "kind": "chapter",
                "body": "",
                "status": "planned",
            }.items():
                values.setdefault(key, val)
        if kind in ("plotline", "foreshadow"):
            values.setdefault("status", "planned")
        if kind == "entity":
            values.setdefault("normalized", values.get("name", "").casefold())
            values.setdefault("attributes", {})
        return fields(add(MODELS[kind], **scope(b), **values), COLS[kind])


def update_resource(request, pid, bid, kind, pk, data):
    b = book(request, pid, bid)
    obj = one(MODELS[kind], **scope(b), pk=pk)
    if "lock_version" in data:
        version = data.pop("lock_version")
        require(type(version) is int and version > 0)
        require(version == obj.lock_version, 409, "version_conflict", "记录已更新，请重新读取")
    allowed = set(COLS[kind].split())
    require(set(data) <= allowed)
    require(not getattr(obj, "locked", False) or data == {"locked": False}, 409, "locked")
    validate_resource(b, kind, data, obj)
    with actor(request.user.id):
        if kind == "outline":
            from .planning import remember

            remember(b, obj)
        change(obj, **data)
    return fields(obj, COLS[kind])


def routes(kind, plural):
    @api.get(B + "/" + plural, operation_id="list_" + kind, url_name="list_" + kind)
    def listing(request, project_id: UUID, branch_id: UUID, cursor: int = 0, limit: int = 50):
        return list_resource(request, project_id, branch_id, kind, cursor, limit)

    @api.post(B + "/" + plural, operation_id="create_" + kind, url_name="create_" + kind)
    def creating(request, project_id: UUID, branch_id: UUID, data: Body[dict]):
        return create_resource(request, project_id, branch_id, kind, data)

    @api.patch(
        B + "/" + plural + "/{resource_id}",
        operation_id="update_" + kind,
        url_name="update_" + kind,
    )
    def updating(request, project_id: UUID, branch_id: UUID, resource_id: UUID, data: Body[dict]):
        return update_resource(request, project_id, branch_id, kind, resource_id, data)


for kind in MODELS:
    routes(kind, "entities" if kind == "entity" else kind + "s")


@api.get(B + "/facts")
def facts(
    request,
    project_id: UUID,
    branch_id: UUID,
    status: str | None = None,
    source_revision_id: UUID | None = None,
    cursor: int = 0,
    limit: int = 50,
):
    b = book(request, project_id, branch_id)
    qs = active(m.Fact, **scope(b))
    if source_revision_id:
        sources = active(m.FactSource, **scope(b), revision_id=source_revision_id)
        qs = qs.filter(id__in=sources.values("fact_id"))
    if status:
        qs = qs.filter(status=status)
    result = page(
        qs.order_by("-created_at", "id"),
        "kind body status importance policy_version origin",
        cursor,
        limit,
    )
    allowed = batch_eligible(b, result["items"])
    for item in result["items"]:
        item["batch_allowed"] = item["id"] in allowed
    return result


def batch_eligible(b, rows):
    candidates = [
        row
        for row in rows
        if row["origin"] == "analysis"
        and row["importance"] == "ordinary"
        and row["status"] == "pending"
    ]
    if not candidates:
        return set()
    modes = dict(
        active(m.MemoryPolicy, owner_id=b.owner_id, project_id=b.project_id).values_list(
            "fact_kind", "mode"
        )
    )
    ids = {
        row["id"]
        for row in candidates
        if modes.get(row["kind"], modes.get("general", "balanced")) != "strict"
    }
    # 老记录没有保留冲突判断，须逐条审核。
    live = active(m.Chapter, **scope(b)).values("id")
    finals = active(m.ChapterHead, **scope(b), chapter_id__in=live).values("final_id")
    sources = active(m.FactSource, **scope(b), fact_id__in=ids, revision_id__in=finals)
    records = active(
        m.DerivedRecord,
        **scope(b),
        kind="analysis_chapter",
        status="active",
        revision_id__in=sources.values("revision_id"),
    )
    verified = {
        fid
        for payload in records.values_list("payload", flat=True)
        for fid in payload.get("verified_facts", [])
    }
    live_ids = set(sources.values_list("fact_id", flat=True))
    return {
        row["id"]
        for row in candidates
        if row["id"] in live_ids and f"{row['id']}:{row['lock_version']}" in verified
    }


class FactTarget(Input):
    fact_id: UUID
    lock_version: int = Field(ge=1)


class BulkReview(Input):
    status: Literal["accepted", "rejected"]
    items: list[FactTarget] = Field(min_length=1, max_length=100)


@api.post(B + "/facts/batch-decisions")
def batch_decisions(request, project_id: UUID, branch_id: UUID, data: BulkReview):
    expected = {item.fact_id: item.lock_version for item in data.items}
    require(len(expected) == len(data.items))
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)

        def perform():
            rows = list(
                active(m.Fact, **scope(b), pk__in=expected).select_for_update().order_by("id")
            )
            require(len(rows) == len(expected), 404, "not_found")
            require(all(f.lock_version == expected[f.id] for f in rows), 409, "version_conflict")
            allowed = batch_eligible(b, [fields(f, "origin status importance kind") for f in rows])
            require(set(expected) == allowed, 409, "individual_review", "请刷新并逐条核对记忆。")
            for f in rows:
                decide_fact(b, f, data.status, {})
            return {"count": len(rows), "status": data.status}

        return replay(request, data.model_dump(), perform)


@api.post(B + "/facts/decisions")
def fact_decision(request, project_id: UUID, branch_id: UUID, data: Body[dict]):
    b = book(request, project_id, branch_id)
    fid = data.get("fact_id")
    status = data.get("status")
    require(status in ("accepted", "rejected", "revoked", "pending"))
    with actor(request.user.id):
        f = one(m.Fact, **scope(b), pk=fid)
        if "lock_version" in data:
            require(data["lock_version"] == f.lock_version, 409, "version_conflict")
        return decide_fact(b, f, status, data)


def decide_fact(b, f, status, data):
    require(f.status not in ("stale", "revoked"), 409, "stale_fact")
    before = f.status
    body = data.get("body", f.body)
    require(isinstance(body, str) and body.strip())
    if status == "accepted" and f.origin != "manual":
        sources = list(active(m.FactSource, **scope(b), fact_id=f.id))
        require(
            sources
            and all(s.head(b, src.chapter_id).final_id == src.revision_id for src in sources),
            409,
            "missing_evidence",
        )
    if before == "accepted" and (status != "accepted" or body != f.body):
        stale_dependents(b, f.id)
    change(f, status=status, body=body)
    d = add(
        m.MemoryDecision,
        **scope(b),
        fact_id=f.id,
        actor_id=b.owner_id,
        before_state=before,
        after_state=status,
        reason=data.get("reason", ""),
    )
    return fields(f, "kind body status importance origin") | {"decision_id": d.id}


@api.post(B + "/facts/{fact_id}/revoke")
def revoke_fact(request, project_id: UUID, branch_id: UUID, fact_id: UUID):
    b = book(request, project_id, branch_id)
    with actor(request.user.id):
        change(one(m.Fact, **scope(b), pk=fact_id), status="revoked")
        stale_dependents(b, fact_id)
    return {"ok": True}


@api.get(P + "/memory-policy")
def memory_policy(request, project_id: UUID):
    one(m.Project, owner_id=request.user.id, pk=project_id)
    return {
        "items": [
            fields(x, "fact_kind mode version")
            for x in active(m.MemoryPolicy, owner_id=request.user.id, project_id=project_id)
        ]
    }


@api.put(P + "/memory-policy")
def memory_policy_put(request, project_id: UUID, data: Memory):
    require(data.mode in ("strict", "balanced", "automatic"))
    with actor(request.user.id):
        lock_project(request.user.id, project_id)
        if data.extract_after_final is not None:
            if data.extract_after_final:
                from .connections import permission, profile

                require(data.model_profile_id)
                permission(request.user.id, project_id)
                profile(request.user.id, data.model_profile_id)
            from .automation import EXTRACTIONS

            mode = "on" if data.extract_after_final else "off"
            value = (
                {"model_profile_id": str(data.model_profile_id)} if data.extract_after_final else {}
            )
            for key in EXTRACTIONS:
                row, created = m.ProjectOverride.objects.get_or_create(
                    owner_id=request.user.id,
                    project_id=project_id,
                    feature=key,
                    defaults={"mode": mode, "value_json": value},
                )
                if not created and (row.mode != mode or row.value_json != value):
                    change(row, mode=mode, value_json=value)
        p = active(
            m.MemoryPolicy,
            owner_id=request.user.id,
            project_id=project_id,
            fact_kind=data.fact_kind,
        ).first()
        if p:
            change(p, mode=data.mode, version=p.version + 1)
        else:
            p = add(
                m.MemoryPolicy,
                owner_id=request.user.id,
                project_id=project_id,
                fact_kind=data.fact_kind,
                mode=data.mode,
                version=1,
            )
    return fields(p, "fact_kind mode version")


HANDOFF_FIELDS = (
    "chapter_id revision_id status summary pending_items source_refs author_notes approved_at"
)


@api.get(C + "/handoffs")
def handoffs(
    request, project_id: UUID, branch_id: UUID, chapter_id: UUID, cursor: int = 0, limit: int = 50
):
    b = book(request, project_id, branch_id)
    s.head(b, chapter_id)
    return page(
        active(m.ChapterHandoff, **scope(b), chapter_id=chapter_id).order_by("-created_at", "id"),
        HANDOFF_FIELDS,
        cursor,
        limit,
    )


@api.post(C + "/handoffs")
def handoff_create(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, data: Handoff):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        h = s.head(b, chapter_id, True)
        require(h.final_id, 409, "not_final")
        require(data.revision_id in (None, h.final_id), 409, "stale_revision")
        existing = active(
            m.ChapterHandoff, **scope(b), chapter_id=chapter_id, revision_id=h.final_id
        ).first()
        require(
            data.lock_version in (None, existing.lock_version if existing else 0),
            409,
            "version_conflict",
        )
        values = data.model_dump(
            mode="json", exclude_unset=True, exclude={"revision_id", "lock_version"}
        )
        if existing and not values:
            return fields(existing, HANDOFF_FIELDS)
        for ref in values.get("source_refs", existing.source_refs if existing else []):
            one(m.Fact, **scope(b), pk=ref, status="accepted")
        if existing:
            obj = change(existing, **values, status="draft", approved_at=None)
        else:
            obj = add(
                m.ChapterHandoff,
                **scope(b),
                chapter_id=chapter_id,
                revision_id=h.final_id,
                status="draft",
                **data.model_dump(mode="json", exclude={"revision_id", "lock_version"}),
            )
        return fields(obj, HANDOFF_FIELDS)


@api.get(C + "/handoffs/{handoff_id}")
def handoff_detail(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, handoff_id: UUID):
    b = book(request, project_id, branch_id)
    s.head(b, chapter_id)
    return fields(
        one(m.ChapterHandoff, **scope(b), chapter_id=chapter_id, pk=handoff_id), HANDOFF_FIELDS
    )


@api.post(C + "/handoffs/{handoff_id}/decisions")
def handoff_decide(
    request, project_id: UUID, branch_id: UUID, chapter_id: UUID, handoff_id: UUID, data: Body[dict]
):
    require(data.get("status") in ("approved", "rejected", "stale"))
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        head = s.head(b, chapter_id, True)
        h = one(m.ChapterHandoff, **scope(b), chapter_id=chapter_id, pk=handoff_id)
        require(head.final_id == h.revision_id, 409, "stale_revision")
        require(data.get("lock_version") in (None, h.lock_version), 409, "version_conflict")
        for ref in h.source_refs:
            one(m.Fact, **scope(b), pk=ref, status="accepted")
        change(
            h, status=data["status"], approved_at=now() if data["status"] == "approved" else None
        )
    return fields(h, "status approved_at")


@api.get(B + "/entities/{entity_id}/state")
def entity_state(
    request, project_id: UUID, branch_id: UUID, entity_id: UUID, at: int | None = None
):
    b = book(request, project_id, branch_id)
    e = one(m.Entity, **scope(b), pk=entity_id)
    return {
        "entity": fields(e, "name attributes locked"),
        "states": [
            fields(x, "state_json event_id source_id valid_from valid_to")
            for x in current_states(b, [e.id], at)
        ],
    }


def validate_resource(b, kind, values, obj=None):
    def get(k):
        return values.get(k, getattr(obj, k, None))

    name = get("name" if kind == "entity" else "title")
    require(isinstance(name, str) and name.strip())
    require(type(values.get("locked", False)) is bool)
    if kind == "entity":
        require(get("type_id") and get("world_id"))
        one(m.World, **scope(b), id=get("world_id"))
        schema = one(
            m.EntityType, **scope(b), id=get("type_id"), world_id=get("world_id")
        ).schema_json
        attributes = values.get("attributes", getattr(obj, "attributes", {}))
        require(isinstance(attributes, dict))
        definitions = schema.get("fields", {})
        if definitions:
            require(isinstance(definitions, dict) and set(attributes) <= set(definitions))
            for k, v in attributes.items():
                require(type(v) in FIELD_TYPES.get(definitions[k], ()), 422, "field_type_mismatch")
        if "name" in values:
            values["normalized"] = name.casefold()
    for key in ("chapter_id", "planned_chapter_id"):
        if values.get(key):
            s.head(b, values[key])
    if values.get("parent_id"):
        parent = values["parent_id"]
        seen = {str(obj.id)} if obj else set()
        while parent:
            require(str(parent) not in seen)
            seen.add(str(parent))
            parent = one(m.OutlineNode, **scope(b), pk=parent).parent_id
    if kind == "outline":
        require(type(values.get("position", 1)) is int and isinstance(values.get("body", ""), str))
        values["revision_no"] = obj.revision_no + 1 if obj else 1


class KnowledgeIn(Input):
    fact_id: UUID
    learned_at: UUID
    belief: str = "known"


@api.get(B + "/entities/{entity_id}/knowledge")
def knowledge(
    request, project_id: UUID, branch_id: UUID, entity_id: UUID, cursor: int = 0, limit: int = 50
):
    b = book(request, project_id, branch_id)
    one(m.Entity, **scope(b), pk=entity_id)
    rows = active(
        m.Knowledge,
        **scope(b),
        character_id=entity_id,
        fact_id__in=active(m.Fact, **scope(b), status="accepted").values("id"),
        learned_at__in=active(m.Chapter, **scope(b)).values("id"),
    )
    return page(rows.order_by("-created_at", "id"), "fact_id learned_at belief", cursor, limit)


@api.post(B + "/entities/{entity_id}/knowledge")
def learn(request, project_id: UUID, branch_id: UUID, entity_id: UUID, data: KnowledgeIn):
    b = book(request, project_id, branch_id)
    one(m.Entity, **scope(b), pk=entity_id)
    s.head(b, data.learned_at)
    one(m.Fact, **scope(b), id=data.fact_id, status="accepted")
    require(data.belief in ("known", "suspected", "mistaken"))
    with actor(b.owner_id):
        return fields(
            add(m.Knowledge, **scope(b), character_id=entity_id, **data.model_dump()),
            "fact_id learned_at belief",
        )


FIELD_TYPES = {
    "integer": (int,),
    "number": (int, float),
    "boolean": (bool,),
    "string": (str,),
    "text": (str,),
    "list": (list,),
}


class State(Input):
    source_id: UUID
    title: str = Field(min_length=1, max_length=300)
    valid_from: int
    valid_to: int | None = None
    state_json: dict


def stale_dependents(b, fid):
    active(m.ChapterHandoff, **scope(b), source_refs__contains=[str(fid)]).update(
        status="stale", approved_at=None
    )
    source_ids = active(m.FactSource, **scope(b), fact_id=fid).values("id")
    events = active(m.EntityState, **scope(b), source_id__in=source_ids).values("event_id")
    active(m.StoryEvent, **scope(b), id__in=events).update(status="stale")


def current_states(b, entities, at=None):
    live = active(m.Chapter, **scope(b)).values("id")
    finals = active(m.ChapterHead, **scope(b), chapter_id__in=live).values("final_id")
    facts = active(m.Fact, **scope(b), status="accepted").values("id")
    sources = active(m.FactSource, **scope(b), revision_id__in=finals, fact_id__in=facts).values(
        "id"
    )
    events = active(m.StoryEvent, **scope(b), revision_id__in=finals, status="confirmed").values(
        "id"
    )
    qs = active(
        m.EntityState,
        **scope(b),
        entity_id__in=entities,
        source_id__in=sources,
        event_id__in=events,
    )
    if at is not None:
        qs = qs.filter(Q(valid_to=None) | Q(valid_to__gt=at), valid_from__lte=at)
    return qs.order_by("valid_from", "id")


@api.post(B + "/entities/{entity_id}/state")
def record_state(request, project_id: UUID, branch_id: UUID, entity_id: UUID, data: State):
    require(data.state_json and (data.valid_to is None or data.valid_to > data.valid_from))
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        entity = one(m.Entity, **scope(b), pk=entity_id)
        require(not entity.locked, 409, "locked")
        src = one(m.FactSource, **scope(b), pk=data.source_id)
        fact = one(m.Fact, **scope(b), id=src.fact_id)
        require(
            fact.status == "accepted" and s.head(b, src.chapter_id).final_id == src.revision_id,
            409,
            "missing_evidence",
        )
        event = add(
            m.StoryEvent,
            **scope(b),
            chapter_id=src.chapter_id,
            revision_id=src.revision_id,
            title=data.title,
            story_time=data.valid_from,
            status="confirmed",
        )
        state = add(
            m.EntityState,
            **scope(b),
            entity_id=entity_id,
            event_id=event.id,
            **data.model_dump(exclude={"title"}),
        )
        return fields(state, "entity_id event_id source_id valid_from valid_to state_json")


def story_context(b, refs, facts):
    excluded = set(refs.get("excluded_ids", []))
    info = {}
    scene = refs.get("scene", "general")
    for pk in sorted(set(refs.get("world_ids", [])) - excluded):
        world = one(m.World, **scope(b), id=pk)
        rules = {}
        for name, spec in world.rules.items():
            if isinstance(spec, str):
                rules[name] = spec
            elif isinstance(spec, dict) and isinstance(spec.get("exceptions", {}), dict):
                value = spec.get("exceptions", {}).get(scene, spec.get("default"))
                if isinstance(value, str):
                    rules[name] = value
        info.setdefault("worlds", []).append({"name": world.name, "rules": rules})
    ids = sorted(set(refs.get("entity_ids", [])) - excluded)
    if ids:
        require(refs.get("story_time") is not None, 422, "missing_story_time")
        names = {str(e.id): e.name for e in active(m.Entity, **scope(b), id__in=ids)}
        require(len(names) == len(ids), 404, "not_found")
        permitted = {e["source_id"] for f in facts for e in f["evidence"]} - excluded
        for state in current_states(b, ids, refs["story_time"]).filter(source_id__in=permitted):
            if str(state.id) not in excluded:
                info.setdefault("states", []).append(
                    {
                        "entity": names[str(state.entity_id)],
                        "state": state.state_json,
                        "source_id": str(state.source_id),
                    }
                )
    return info


class PlotLink(Input):
    outline_id: UUID


@api.post(B + "/plotlines/{plotline_id}/outlines")
def link_outline(request, project_id: UUID, branch_id: UUID, plotline_id: UUID, data: PlotLink):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        one(m.Plotline, **scope(b), pk=plotline_id)
        one(m.OutlineNode, **scope(b), pk=data.outline_id)
        keys = scope(b) | {"plotline_id": plotline_id, "outline_id": data.outline_id}
        link = active(m.PlotlineLink, **keys).first() or add(m.PlotlineLink, **keys)
        return fields(link, "plotline_id outline_id")


@api.get(B + "/plotlines/{plotline_id}/outlines")
def plot_outlines(
    request, project_id: UUID, branch_id: UUID, plotline_id: UUID, cursor: int = 0, limit: int = 50
):
    b = book(request, project_id, branch_id)
    one(m.Plotline, **scope(b), id=plotline_id)
    links = active(m.PlotlineLink, **scope(b), plotline_id=plotline_id)
    nodes = active(m.OutlineNode, **scope(b), id__in=links.values("outline_id")).annotate(
        link_id=Subquery(links.filter(outline_id=OuterRef("pk")).values("pk")[:1])
    )
    return page(nodes.order_by("position", "id"), COLS["outline"] + " link_id", cursor, limit)


@api.delete(B + "/plotlines/{plotline_id}/outlines/{link_id}")
def unlink_outline(request, project_id: UUID, branch_id: UUID, plotline_id: UUID, link_id: UUID):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        one(m.Plotline, **scope(b), pk=plotline_id)
        link = one(m.PlotlineLink, **scope(b), plotline_id=plotline_id, pk=link_id)
        change(link, is_deleted=True)
        return {"ok": True}


class PlotEvent(Input):
    chapter_id: UUID
    revision_id: UUID
    action: str
    note: str = ""


FORESHADOW_STATES = {
    "plant": "planted",
    "reinforce": "reinforced",
    "defer": "deferred",
    "resolve": "resolved",
    "abandon": "abandoned",
}


@api.post(B + "/foreshadows/{hint_id}/events")
def add_plot_event(request, project_id: UUID, branch_id: UUID, hint_id: UUID, data: PlotEvent):
    require(data.action in FORESHADOW_STATES)
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        hint = one(m.Foreshadow, **scope(b), id=hint_id)
        require(s.head(b, data.chapter_id).final_id == data.revision_id, 409, "stale_revision")
        event = add(m.ForeshadowEvent, **scope(b), foreshadow_id=hint_id, **data.model_dump())
        change(hint, status=FORESHADOW_STATES[data.action])
        return fields(event, "chapter_id revision_id action note")


@api.get(B + "/foreshadows/{hint_id}/events")
def plot_events(
    request, project_id: UUID, branch_id: UUID, hint_id: UUID, cursor: int = 0, limit: int = 50
):
    b = book(request, project_id, branch_id)
    one(m.Foreshadow, **scope(b), id=hint_id)
    ids = active(m.Chapter, **scope(b)).values("id")
    result = page(
        active(m.ForeshadowEvent, **scope(b), chapter_id__in=ids, foreshadow_id=hint_id),
        "chapter_id revision_id action note",
        cursor,
        limit,
    )
    finals = set(
        active(m.ChapterHead, **scope(b), chapter_id__in=ids).values_list("final_id", flat=True)
    )
    for row in result["items"]:
        row["current"] = row["revision_id"] in finals
    return result
