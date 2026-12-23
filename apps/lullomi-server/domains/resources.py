from hashlib import sha256
from itertools import islice
from typing import Literal
from uuid import UUID, uuid4

from django.utils.timezone import now
from ninja import Body
from pydantic import Field

from common.db import (
    active,
    actor,
    add,
    branch,
    change,
    digest,
    encode,
    ensure,
    fields,
    lock_project,
    one,
    page,
    replay,
    require,
)
from common.web import B, Input, P, api

from . import models as m
from .trash import transition


class Resource(Input):
    title: str = Field(min_length=1, max_length=200)
    kind: str = "note"
    body: str | None = None
    tags: list[str] = Field(default_factory=list)
    source_label: str | None = None


class Style(Input):
    scene: str = "general"
    method_text: str = Field(min_length=1)
    sample_refs: list[UUID] = Field(default_factory=list)


@api.get("/style-proposals")
def style_proposals(request, cursor: int = 0, limit: int = 50):
    return page(
        active(m.StyleProposal, owner_id=request.user.id).order_by("-created_at", "id"),
        "method_text status project_id approved_version",
        cursor,
        limit,
    )


class StyleDecision(Input):
    decision: str
    project_id: UUID | None = None
    scene: str = "general"


class Grant(Input):
    project_id: UUID


@api.get("/resources")
def resources(
    request,
    kind: str | None = None,
    cursor: int = 0,
    limit: int = 50,
    q: str | None = None,
    project_id: UUID | None = None,
):
    qs = active(m.Asset, owner_id=request.user.id)
    if project_id is not None:
        one(m.Project, owner_id=request.user.id, pk=project_id)
        granted = active(
            m.ResourceGrant, owner_id=request.user.id, project_id=project_id, revoked_at=None
        )
        qs = qs.filter(id__in=granted.values("asset_id"))
    if kind:
        qs = qs.filter(kind=kind)
    if q is not None:
        from django.db.models import Q

        require(0 < len(q.strip()) <= 200)
        qs = qs.filter(Q(body__icontains=q) | Q(title__icontains=q) | Q(tags__contains=[q]))
    return page(
        qs.order_by("-created_at", "id"),
        "title kind body checksum tags source_label",
        cursor,
        limit,
    )


@api.post("/resources")
def resource_create(request, data: Resource):
    require(data.body is not None, 422, "body_required")
    with actor(request.user.id):
        a = add(
            m.Asset,
            owner_id=request.user.id,
            title=data.title,
            kind=data.kind,
            body=data.body,
            checksum=sha256(data.body.encode()).hexdigest(),
            tags=data.tags,
            source_label=data.source_label,
        )
    return fields(a, "title kind body checksum tags source_label")


@api.patch("/resources/{resource_id}")
def resource_update(request, resource_id: UUID, data: Body[dict]):
    a = one(m.Asset, owner_id=request.user.id, pk=resource_id)
    allowed = {"title", "body", "tags", "source_label"}
    require(set(data) <= allowed)
    with actor(request.user.id):
        if "body" in data:
            require(isinstance(data["body"], str))
            data["checksum"] = sha256(data["body"].encode()).hexdigest()
        change(a, **data)
    return fields(a, "title kind body checksum tags source_label")


@api.delete("/resources/{resource_id}")
def resource_delete(request, resource_id: UUID):
    with actor(request.user.id):
        transition(request, m.Asset, resource_id, "delete")
        active(m.ResourceGrant, owner_id=request.user.id, asset_id=resource_id).update(
            revoked_at=now()
        )
    return {"ok": True}


@api.post("/resources/{resource_id}/restore")
def resource_restore(request, resource_id: UUID):
    with actor(request.user.id):
        row = transition(request, m.Asset, resource_id, "restore")
    return fields(row, "title kind is_deleted is_enabled")


@api.post("/resources/{resource_id}/enable")
def resource_enable(request, resource_id: UUID):
    with actor(request.user.id):
        row = transition(request, m.Asset, resource_id, "enable")
    return fields(row, "title kind is_deleted is_enabled")


@api.put("/resources/{resource_id}/grants")
def grant(request, resource_id: UUID, data: Grant):
    with actor(request.user.id):
        lock_project(request.user.id, data.project_id)
        a = ensure(
            active(m.Asset, owner_id=request.user.id, pk=resource_id).select_for_update().first()
        )
        g = active(
            m.ResourceGrant, owner_id=request.user.id, project_id=data.project_id, asset_id=a.id
        ).first()
        if g:
            change(g, revoked_at=None)
        else:
            g = add(
                m.ResourceGrant, owner_id=request.user.id, project_id=data.project_id, asset_id=a.id
            )
    return fields(g, "project_id asset_id revoked_at")


@api.delete("/resources/{resource_id}/grants/{project_id}")
def revoke_grant(request, resource_id: UUID, project_id: UUID):
    with actor(request.user.id):
        change(
            one(
                m.ResourceGrant,
                owner_id=request.user.id,
                asset_id=resource_id,
                project_id=project_id,
            ),
            revoked_at=now(),
        )
    return {"ok": True}


@api.get(P + "/style-profiles")
def styles(request, project_id: UUID, cursor: int = 0, limit: int = 50):
    one(m.Project, owner_id=request.user.id, pk=project_id)
    return page(
        active(m.StyleProfile, owner_id=request.user.id, project_id=project_id).order_by(
            "-version", "id"
        ),
        "scene version method_text sample_refs approval approved_at",
        cursor,
        limit,
    )


@api.post(P + "/style-profiles")
def style_create(request, project_id: UUID, data: Style):
    with actor(request.user.id):
        lock_project(request.user.id, project_id)
        for ref in data.sample_refs:
            one(m.Asset, owner_id=request.user.id, pk=ref)
        p = add(
            m.StyleProfile,
            owner_id=request.user.id,
            project_id=project_id,
            definition_id=uuid4(),
            scene=data.scene,
            version=(active(m.StyleProfile, project_id=project_id, scene=data.scene).count() + 1),
            method_text=data.method_text,
            sample_refs=list(map(str, data.sample_refs)),
            approval="pending",
        )
    return fields(p, "scene version method_text sample_refs approval approved_at")


@api.post(P + "/style-profiles/{profile_id}/approve")
def style_approve(request, project_id: UUID, profile_id: UUID, data: StyleDecision):
    one(m.Project, owner_id=request.user.id, pk=project_id)
    p = one(m.StyleProfile, owner_id=request.user.id, project_id=project_id, pk=profile_id)
    require(data.decision in ("approve", "reject", "revoke"))
    with actor(request.user.id):
        if data.decision == "approve":
            change(p, approval="approved", approved_at=now())
        elif data.decision == "reject":
            change(p, approval="rejected", approved_at=None)
        else:
            change(p, approval="revoked", approved_at=None)
    return fields(p, "scene version approval approved_at")


@api.post("/style-proposals/{proposal_id}/decisions")
def style_decision(request, proposal_id: UUID, data: StyleDecision):
    p = one(m.StyleProposal, owner_id=request.user.id, pk=proposal_id)
    require(data.decision in ("approve", "reject"))
    require(p.status == "pending", 409, "invalid_transition")
    if data.decision == "approve":
        require(data.project_id is not None)
    with actor(request.user.id):
        if data.decision == "approve":
            lock_project(request.user.id, data.project_id)
            profile = add(
                m.StyleProfile,
                owner_id=request.user.id,
                project_id=data.project_id,
                definition_id=uuid4(),
                scene=data.scene,
                version=1,
                method_text=p.method_text,
                sample_refs=[],
                approval="approved",
                approved_at=now(),
            )
            change(
                p,
                status="approved",
                project_id=data.project_id,
                style_profile_id=profile.id,
                approved_version=profile.version,
            )
        else:
            change(p, status="rejected")
    return {"status": p.status}


from .accounts import admin, audit
from .flows import NAMES, Version, check, expand, plan, save_version


class Approve(Input):
    approved: bool
    note: str = ""


def owned(request, model, pk):
    obj = one(model, owner_id=request.user.id, id=pk)
    if obj.project_id:
        one(m.Project, owner_id=request.user.id, id=obj.project_id)
    return obj


@api.get("/skills/{uuid:version_id}")
def skill(request, version_id: UUID):
    return fields(owned(request, m.SkillVersion, version_id), NAMES)


class SkillSelection(Input):
    files: list[str] = Field(default_factory=list, max_length=255)


_MAIN_ONLY = SkillSelection()


@api.post("/skills/{version_id}/export")
def export_skill(request, version_id: UUID, data: SkillSelection = _MAIN_ONLY):
    v = owned(request, m.SkillVersion, version_id)
    check("skills", v.definition)
    definition = dict(v.definition)
    files = definition.pop("files", {})
    require(len(set(data.files)) == len(data.files) and set(data.files) <= files.keys())
    if data.files:
        definition["files"] = {name: files[name] for name in data.files}
    return {"title": v.title, "definition": definition}


@api.post("/skills/{version_id}/zip")
def zip_skill(request, version_id: UUID, data: SkillSelection):
    from base64 import b64encode
    from io import BytesIO
    from zipfile import ZIP_DEFLATED, ZipFile

    definition = export_skill(request, version_id, data)["definition"]
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("SKILL.md", definition["text"])
        for name, body in definition.get("files", {}).items():
            archive.writestr(name, body)
    return {"archive": b64encode(buffer.getvalue()).decode("ascii")}


@api.post("/skills/import")
def import_skill(request, data: Version):
    return fields(save_version(request.user.id, "skills", data), NAMES)


@api.post("/skills/{version_id}/submit")
def submit_skill(request, version_id: UUID, data: SkillSelection = _MAIN_ONLY):
    return submit_public(request, version_id, "skill", export_skill(request, version_id, data))


@api.post("/workflows/{version_id}/submit")
def submit_workflow(request, version_id: UUID):
    return submit_public(request, version_id, "workflow", export_workflow(request, version_id))


def submit_public(request, version_id, kind, package):
    def submit():
        sub = add(
            m.Submission,
            owner_id=request.user.id,
            kind=kind,
            source_version=version_id,
            title=package["title"],
            sanitized_package=package,
            status="pending",
        )
        return fields(sub, "kind title status source_version")

    with actor(request.user.id):
        if request.headers.get("Idempotency-Key"):
            return replay(request, package, submit)
        return submit()


@api.get("/me/submissions")
def my_submissions(request, cursor: int = 0, limit: int = 50):
    return page(
        active(m.Submission, owner_id=request.user.id).order_by("-created_at", "id"),
        "kind title status source_version created_at reviewed_at note",
        cursor,
        limit,
    )


@api.get("/admin/submissions")
def submissions(
    request,
    cursor: int = 0,
    limit: int = 50,
    status: Literal["pending", "approved", "rejected"] = "pending",
):
    admin(request)
    return page(
        active(m.Submission, status=status).order_by("-created_at", "id"),
        "kind title sanitized_package created_at reviewed_at note status",
        cursor,
        limit,
    )


@api.post("/admin/submissions/{submission_id}/decisions")
def decide(request, submission_id: UUID, data: Approve):
    admin(request)
    with actor(request.user.id):
        sub = ensure(
            active(m.Submission, pk=submission_id, status="pending").select_for_update().first()
        )
        change(
            sub,
            status="approved" if data.approved else "rejected",
            reviewed_by=request.user.id,
            reviewed_at=now(),
            note=data.note,
        )
        audit(request, "submission_" + sub.status, sub.id, "submission")
        if data.approved:
            source = m.SkillVersion if sub.kind == "skill" else m.FlowVersion
            version = (
                source.objects.filter(id=sub.source_version, owner_id=sub.owner_id)
                .values_list("version", flat=True)
                .first()
            )
            add(
                m.PublicResource,
                submission_id=sub.id,
                title=sub.title,
                kind=sub.kind,
                version=version or 1,
                package=sub.sanitized_package,
            )
        return fields(sub, "status reviewed_at")


@api.get("/public/skills")
def public_skills(request, cursor: int = 0, limit: int = 50):
    return page(active(m.PublicResource, kind="skill"), "title version package", cursor, limit)


@api.post("/public/skills/{public_id}/install")
def install(request, public_id: UUID):
    return import_skill(
        request, Version.model_validate(one(m.PublicResource, id=public_id, kind="skill").package)
    )


@api.get("/public/workflows")
def public_workflows(request, cursor: int = 0, limit: int = 50):
    return page(active(m.PublicResource, kind="workflow"), "title version package", cursor, limit)


@api.post("/public/workflows/{public_id}/install")
def install_workflow(request, public_id: UUID):
    package = one(m.PublicResource, id=public_id, kind="workflow").package
    return import_workflow(request, Version.model_validate(package))


@api.post("/workflows/{version_id}/export")
def export_workflow(request, version_id: UUID):
    v = owned(request, m.FlowVersion, version_id)
    d = v.definition
    require(not d.get("requires_binding"), 409, "binding_required")
    ids = {n["id"]: f"node{i}" for i, n in enumerate(d["nodes"])}
    nodes = []
    for group in plan(d):
        for n in group:
            node = {"type": n["type"], "id": ids[n["id"]]}
            for field in ("source", "when"):
                if field in n:
                    node[field] = ids[n[field]]
            for field in ("operation", "rounds", "optional", "revision_checks"):
                if field in n:
                    node[field] = n[field]
            if n["inputs"]:
                # 固定端口决定作者能否改写确认文本，以及修订时针对哪一稿。
                fixed = {"author_confirm": "text", "revise": "candidate"}.get(n["type"])
                node["inputs"] = {
                    (name if name == fixed else f"arg{i}"): ids[src]
                    for i, (name, src) in enumerate(n["inputs"].items())
                }
            required = [k for k in ("agent_version_id", "model_profile_id") if n.get(k)]
            if n["type"] == "subflow":
                required.append("version_id")
            if n["type"] == "condition":
                node["equals"] = None
                required.append("equals")
            if required:
                node["bindings"] = required
            nodes.append(node)
    return {
        "title": v.title,
        "definition": {"nodes": nodes, "edges": [[ids[a], ids[b]] for a, b in d.get("edges", [])]},
    }


@api.post("/workflows/import")
def import_workflow(request, data: Version):
    require(not data.project_id and set(data.definition) <= {"nodes", "edges"})
    check("workflows", data.definition)
    for node in data.definition["nodes"]:
        require(
            set(node)
            <= {
                "id",
                "type",
                "operation",
                "rounds",
                "revision_checks",
                "inputs",
                "when",
                "source",
                "equals",
                "optional",
                "bindings",
            }
        )
        required = node.get("bindings", [])
        require(
            isinstance(required, list)
            and all(
                isinstance(k, str)
                and k in ("version_id", "agent_version_id", "model_profile_id", "equals")
                for k in required
            )
        )
        require(("version_id" in required) == (node["type"] == "subflow"))
        require("equals" not in required or node["type"] == "condition")
    data.definition["requires_binding"] = True
    return fields(save_version(request.user.id, "workflows", data), NAMES) | {
        "requires_binding": True
    }


class Binding(Input):
    bindings: dict[str, dict]


@api.post("/workflows/{version_id}/bind")
def bind_workflow(request, version_id: UUID, data: Binding):
    from .connections import profile

    v = owned(request, m.FlowVersion, version_id)
    uid = request.user.id
    definition = v.definition
    require(definition.pop("requires_binding", False), 409, "already_bound")
    required = {n["id"]: set(n.pop("bindings", [])) for n in definition["nodes"]}
    require(set(data.bindings) == {key for key, cols in required.items() if cols})
    for node in definition["nodes"]:
        values = data.bindings.get(node["id"], {})
        require(set(values) == required[node["id"]])
        for key, value in values.items():
            if key != "equals":
                require(isinstance(value, str) and value)
        node.update(values)
    for group in expand(uid, v.project_id, definition):
        for node in group:
            if node.get("model_profile_id"):
                profile(uid, node["model_profile_id"])
    new = save_version(
        uid, "workflows", Version(title=v.title, definition=definition, project_id=v.project_id), v
    )
    return fields(new, NAMES) | {"requires_binding": False}


class Proposal(Input):
    method_text: str = Field(min_length=1)


@api.post("/studies/{study_id}/runs/{run_id}/style-proposals")
def propose(request, study_id: UUID, run_id: UUID, data: Proposal):
    from .studies import run

    r = run(request.user.id, study_id, run_id)
    ensure(active(m.StudyReport, run_id=r.id).first())
    with actor(request.user.id):
        return fields(
            add(
                m.StyleProposal,
                owner_id=r.owner_id,
                source_run_id=r.id,
                method_text=data.method_text,
                status="pending",
            ),
            "status method_text",
        )


def context(b, refs, preview=False):
    from .retrieval import fit_context

    optional = []
    from .memory import visible_facts

    info = {"facts": visible_facts(b, refs)}
    from .story import story_context

    info.update(story_context(b, refs, info["facts"]))
    excluded = set(refs.get("excluded_ids", []))
    grant_ids = refs.get("asset_ids", [])
    for pk in grant_ids:
        if pk in excluded:
            continue
        require(
            active(
                m.ResourceGrant,
                owner_id=b.owner_id,
                project_id=b.project_id,
                asset_id=pk,
                revoked_at=None,
            ).exists(),
            403,
            "asset_revoked",
        )
        data = one(m.Asset, owner_id=b.owner_id, pk=pk)
        if query := refs.get("asset_query"):
            optional.extend(passages(data, query))
        else:
            info.setdefault("notes", []).append(data.body)
    if refs.get("style_profile_id") and refs["style_profile_id"] not in excluded:
        style = one(
            m.StyleProfile,
            owner_id=b.owner_id,
            project_id=b.project_id,
            pk=refs["style_profile_id"],
            approval="approved",
            scene=refs.get("scene", "general"),
        )
        for asset in style.sample_refs:
            require(
                asset not in excluded
                and active(
                    m.ResourceGrant,
                    owner_id=b.owner_id,
                    project_id=b.project_id,
                    asset_id=asset,
                    revoked_at=None,
                ).exists(),
                403,
                "asset_revoked",
            )
            one(m.Asset, owner_id=b.owner_id, id=asset)
        info["style"] = style.method_text
    bounded, details = fit_context(b, refs, info, optional)
    return (bounded, details) if preview else bounded


def passages(asset, query):
    for page_no, body in enumerate((asset.body or "").split("\f"), 1):
        for index, text in enumerate(body.splitlines(), 1):
            if text.strip() and query.casefold() in text.casefold():
                yield {
                    "asset_id": str(asset.id),
                    "checksum": asset.checksum,
                    "page": page_no,
                    "paragraph": index,
                    "text": text,
                }


@api.get(B + "/resources/search")
def search_resources(
    request, project_id: UUID, branch_id: UUID, q: str, cursor: int = 0, limit: int = 25
):
    uid = request.user.id
    branch(uid, project_id, branch_id)
    require(0 < len(q.strip()) <= 200 and 0 <= cursor <= 2**31 and 1 <= limit <= 100)
    ids = active(m.ResourceGrant, owner_id=uid, project_id=project_id, revoked_at=None).values(
        "asset_id"
    )
    assets = active(m.Asset, owner_id=uid, id__in=ids, body__icontains=q).order_by("id")
    hits = (row for asset in assets.iterator(chunk_size=4) for row in passages(asset, q))
    rows = list(islice(hits, cursor, cursor + limit + 1))
    return {"items": rows[:limit], "next_cursor": cursor + limit if len(rows) > limit else None}


class AnalyzeResource(Input):
    model_profile_id: UUID
    mode: Literal["plot", "organize"]
    query: str = Field("", max_length=200)
    checksum: str | None = Field(None, pattern="^[a-f0-9]{64}$")


class Organization(Input):
    summary: str = Field(min_length=1, max_length=10000)
    category: str = Field(min_length=1, max_length=150)
    tags: list[str] = Field(max_length=30)


@api.post(B + "/resources/{resource_id}/analyze", response={202: dict})
def analyze_resource(
    request, project_id: UUID, branch_id: UUID, resource_id: UUID, data: AnalyzeResource
):
    from ninja import Status

    from worker import engine

    from .connections import permission

    uid = request.user.id
    with actor(uid):
        b = branch(uid, project_id, branch_id)
        permission(uid, project_id)
        one(
            m.ResourceGrant,
            owner_id=uid,
            project_id=project_id,
            asset_id=resource_id,
            revoked_at=None,
        )
        asset = ensure(active(m.Asset, owner_id=uid, pk=resource_id).select_for_update().first())

        def submit():
            require(data.checksum in (None, asset.checksum), 409, "stale_preview")
            matches = list(islice(passages(asset, data.query), 201))
            require(matches, 422, "no_matching_passage")
            require(
                len(matches) <= 200 and sum(len(x["text"]) for x in matches) <= 50000,
                413,
                "narrow_selection",
            )
            kind = "planning" if data.mode == "plot" else "resource_organize"
            instructions = (
                "根据所选资料提出一条剧情候选。"
                if data.mode == "plot"
                else "输出 JSON 对象，summary 为摘要，category 为分类，tags 为标签字符串数组。"
            )
            refs = {
                "model_profile_id": str(data.model_profile_id),
                "asset_ids": [str(resource_id)],
                "title": asset.title,
                "sample": encode(matches),
                "node": {"type": kind, "prompt": instructions},
                "source": {
                    "asset_id": str(resource_id),
                    "checksum": asset.checksum,
                    "anchors": [[x["page"], x["paragraph"]] for x in matches],
                },
            }
            task = engine.submit(
                uid, refs, kind, digest([request.path, request.headers["Idempotency-Key"]]), b
            )
            return {"task_id": task.id, "passages": len(matches)}

        return Status(202, replay(request, data.model_dump(exclude_none=True), submit))
