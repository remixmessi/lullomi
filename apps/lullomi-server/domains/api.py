from uuid import UUID, uuid4

from django.http import HttpResponse, JsonResponse
from django.utils.timezone import now
from ninja import Body, Status

from common.db import (
    active,
    actor,
    add,
    branch,
    change,
    ensure,
    fields,
    one,
    page,
    replay,
    require,
    scope,
)
from common.web import B, C, P, api

from . import automation, book_settings
from . import models as m
from . import services as s
from .schemas import ChapterIn, DraftIn, FinalizeIn, ProjectIn, VolumeIn
from .trash import transition

PROJECT = "title main_branch_id synopsis genre status is_enabled cover_id"
CHAPTER = "title chapter_kind display_number volume_id sort_key"


@api.get("/projects")
def projects(request, cursor: int = 0, limit: int = 50, trash: bool = False):
    qs = (
        m.Project.objects.filter(owner_id=request.user.id, is_deleted=True)
        if trash
        else active(m.Project, owner_id=request.user.id)
    )
    return page(qs.order_by("-updated_at", "id"), PROJECT, cursor, limit)


@api.post("/projects", response={201: dict})
def new_project(request, data: ProjectIn):
    uid = request.user.id

    def create():
        p, _ = s.create_project(uid, data.title, data.synopsis, data.genre)
        extra = data.model_dump(include={"language", "cover_base64"})
        book_settings.update(p, extra)
        if extra:
            change(p, **extra)
        return fields(p, PROJECT) | {"project_id": p.id}

    with actor(uid):
        if "Idempotency-Key" in request.headers:
            result = replay(request, data.model_dump(), create)
            one(m.Project, owner_id=uid, id=result["id"])
            # 升级前的建书回执没有封面字段。
            result.setdefault("cover_id", None)
        else:
            result = create()
        return Status(201, result)


@api.get(P)
def project(request, project_id: UUID):
    uid = request.user.id
    p = one(m.Project, owner_id=uid, id=project_id)
    return (
        fields(p, PROJECT)
        | book_settings.describe(p)
        | {
            "word_target": book_settings.goal(p),
            "external_allowed": active(
                m.DataPolicy, owner_id=uid, project_id=p.id, external_allowed=True
            ).exists(),
            "auto_trigger": automation.Policy(uid, p.id).describe(),
        }
    )


@api.patch(P)
def update_project(request, project_id: UUID, data: Body[dict]):
    require(
        set(data)
        <= {
            "title",
            "synopsis",
            "genre",
            "external_allowed",
            "auto_trigger",
            "status",
            "cover_base64",
            "word_target",
            *book_settings.MANUAL_DEFAULTS,
        }
    )
    if "title" in data:
        require(
            isinstance(data["title"], str) and data["title"].strip() and len(data["title"]) <= 200
        )
    for field in ("genre", "synopsis"):
        value = data.get(field)
        require(value is None or isinstance(value, str) and value.strip())
    uid = request.user.id
    with actor(uid):
        p = ensure(active(m.Project, owner_id=uid, id=project_id).select_for_update().first())
        require(
            request.headers.get("If-Match") in (None, f'"{p.lock_version}"'),
            412,
            "version_conflict",
        )
        modified = bool(data)
        book_settings.update(p, data)
        if "auto_trigger" in data:
            automation.update_project(uid, p.id, data.pop("auto_trigger"))
        if "external_allowed" in data:
            allowed = data.pop("external_allowed")
            require(isinstance(allowed, bool))
            policy = active(m.DataPolicy, owner_id=uid, project_id=p.id).first()
            if policy:
                if policy.external_allowed != allowed:
                    change(policy, external_allowed=allowed)
            else:
                add(
                    m.DataPolicy,
                    owner_id=uid,
                    project_id=p.id,
                    external_allowed=allowed,
                    policy_version=1,
                )
        if modified:
            change(p, **(data or {"title": p.title}))
        return project(request, project_id)


@api.delete(P)
def remove_project(request, project_id: UUID):
    with actor(request.user.id):
        transition(request, m.Project, project_id, "delete")
    return {"ok": True}


@api.delete(P + "/imports/cancel-empty", response={200: dict})
def cancel_empty_import_project(request, project_id: UUID):
    """取消尚未创建预览任务的新书导入，锁内复核作品仍为空。"""
    uid = request.user.id
    with actor(uid):
        p = one(m.Project, owner_id=uid, id=project_id)
        require(request.headers.get("If-Match") == f'"{p.lock_version}"', 412, "version_conflict")
        b = branch(uid, project_id, p.main_branch_id, lock=True)
        p.refresh_from_db()
        require(request.headers.get("If-Match") == f'"{p.lock_version}"', 412, "version_conflict")
        require(
            s.empty_project(b, excluding_preview=None),
            409,
            "project_changed",
            "作品已有内容，请保留作品并仅取消导入。",
        )
        transition(request, m.Project, project_id, "delete")
    return {"status": "ok"}


@api.post(P + "/restore")
def restore_project(request, project_id: UUID):
    with actor(request.user.id):
        p = transition(request, m.Project, project_id, "restore")
        active(m.DataPolicy, owner_id=request.user.id, project_id=p.id).update(
            external_allowed=False
        )
    return fields(p, PROJECT)


@api.post(P + "/enable")
def enable_project(request, project_id: UUID):
    with actor(request.user.id):
        p = transition(request, m.Project, project_id, "enable")
    return fields(p, PROJECT)


@api.get(P + "/branches")
def branches(request, project_id: UUID, cursor: int = 0, limit: int = 50):
    project(request, project_id)
    return page(
        active(m.Branch, owner_id=request.user.id, project_id=project_id),
        "name order_version",
        cursor,
        limit,
    )


@api.get(B + "/volumes")
def volumes(request, project_id: UUID, branch_id: UUID, cursor: int = 0, limit: int = 50):
    b = branch(request.user.id, project_id, branch_id)
    return page(
        active(m.Volume, **scope(b)).order_by("sort_key", "id"), "title sort_key", cursor, limit
    )


@api.post(B + "/volumes", response={201: dict})
def new_volume(request, project_id: UUID, branch_id: UUID, data: VolumeIn):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        change(b, order_version=b.order_version + 1)
        return Status(201, fields(add(m.Volume, **scope(b), **data.model_dump()), "title sort_key"))


@api.get(B + "/chapters")
def chapters(request, project_id: UUID, branch_id: UUID, cursor: int = 0, limit: int = 50):
    b = branch(request.user.id, project_id, branch_id)
    return page(
        active(m.Chapter, **scope(b)).order_by("sort_key", "id"), CHAPTER, cursor, limit
    ) | {"order_version": b.order_version}


@api.post(B + "/chapters", response={201: dict})
def new_chapter(request, project_id: UUID, branch_id: UUID, data: ChapterIn):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        local = data.client_chapter_id

        def write():
            mapping = (
                active(m.OfflineChapter, **scope(b), client_chapter_id=local).first()
                if local
                else None
            )
            if mapping:
                ch = one(m.Chapter, **scope(b), pk=mapping.chapter_id)
            else:
                ch, _ = s.create_chapter(
                    b,
                    text=data.initial_text,
                    **data.model_dump(exclude={"client_chapter_id", "initial_text"}),
                )
                if local:
                    add(
                        m.OfflineChapter,
                        **scope(b),
                        client_chapter_id=local,
                        chapter_id=ch.id,
                        operation_id=uuid4(),
                    )
            return fields(ch, CHAPTER) | {"client_chapter_id": local}

        return Status(
            201,
            replay(request, data.model_dump(), write)
            if local or request.headers.get("Idempotency-Key")
            else write(),
        )


@api.get(C + "/draft")
def read_draft(
    request, response: HttpResponse, project_id: UUID, branch_id: UUID, chapter_id: UUID
):
    h = s.head(branch(request.user.id, project_id, branch_id), chapter_id)
    response["ETag"] = s.etag(h)
    return s.draft(h)


@api.put(C + "/draft")
def write_draft(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, data: DraftIn):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        h = s.head(b, chapter_id, True)

        def write():
            s.match(h, request.headers.get("If-Match"))
            s.save(b, h, data.plain_text, paragraphs=data.content_json)
            return s.draft(h)

        result = replay(request, data.model_dump(), write)
        return JsonResponse(result, headers={"ETag": result["etag"]})


@api.get(C + "/revisions")
def revisions(
    request, project_id: UUID, branch_id: UUID, chapter_id: UUID, cursor: int = 0, limit: int = 50
):
    b = branch(request.user.id, project_id, branch_id)
    s.head(b, chapter_id)
    return page(
        active(m.Revision, **scope(b), chapter_id=chapter_id).order_by("-seq"),
        "seq origin word_count created_at",
        cursor,
        limit,
    )


@api.get(C + "/revisions/{revision_id}")
def revision_detail(
    request, project_id: UUID, branch_id: UUID, chapter_id: UUID, revision_id: UUID
):
    b = branch(request.user.id, project_id, branch_id)
    s.head(b, chapter_id)
    return fields(
        one(m.Revision, **scope(b), chapter_id=chapter_id, pk=revision_id),
        "seq origin word_count created_at plain_text content_json",
    )


@api.post(C + "/revisions/{revision_id}/restore")
def restore_revision(
    request, project_id: UUID, branch_id: UUID, chapter_id: UUID, revision_id: UUID
):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        h = s.head(b, chapter_id, True)

        def restore():
            s.match(h, request.headers.get("If-Match"))
            rev = one(m.Revision, **scope(b), chapter_id=chapter_id, id=revision_id)
            s.save(b, h, rev.plain_text, "restore", rev.content_json)
            return s.draft(h)

        return replay(request, {}, restore)


@api.post(C + "/finalizations")
def finalize(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, data: FinalizeIn):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        h = s.head(b, chapter_id, True)

        def write():
            if h.final_id != data.revision_id:
                s.match(h, request.headers.get("If-Match"))
            from .memory import extract_final

            is_new = h.final_id != data.revision_id
            f = s.finalize(b, h, data.revision_id)
            return {
                "finalization_id": f.id,
                "revision_id": f.revision_id,
                **extract_final(b, f, is_new),
                "etag": s.etag(h),
            }

        return replay(request, data.model_dump(), write)


@api.post(C + "/finalizations/{final_id}/revoke")
def revoke(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, final_id: UUID):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        h = s.head(b, chapter_id, True)
        f = one(
            m.Finalization,
            **scope(b),
            chapter_id=chapter_id,
            id=final_id,
            replaced_at=None,
            revoked_at=None,
        )
        require(h.final_id == f.revision_id, 409, "invalid_transition")
        s.match(h, request.headers.get("If-Match"))
        change(f, revoked_at=now())
        s.invalidate(b, h.final_id)
        change(h, final_id=None)
        return s.draft(h)


@api.get(B + "/search")
def search(request, project_id: UUID, branch_id: UUID, q: str, cursor: int = 0, limit: int = 25):
    require(0 < len(q.strip()) <= 200)
    b = branch(request.user.id, project_id, branch_id)
    heads = active(
        m.ChapterHead, **scope(b), chapter_id__in=active(m.Chapter, **scope(b)).values("id")
    )
    return page(
        active(m.Revision, **scope(b), pk__in=heads.values("draft_id"), plain_text__icontains=q),
        "chapter_id plain_text",
        cursor,
        limit,
    )


def directory_routes(part, model, cols):
    from common.web import Input

    class PatchEntry(Input):
        title: str | None = None
        sort_key: int | None = None
        volume_id: UUID | None = None
        chapter_kind: str | None = None
        display_number: str | None = None

    url = B + "/" + part + "/{entry_id}"

    def mutate(req, p, bid, pk, mode, updates=None):
        with actor(req.user.id):
            b = branch(req.user.id, p, bid, True)
            require(req.headers.get("If-Match") == f'"{b.order_version}"', 412, "directory_changed")
            q = model.objects.filter(**scope(b), pk=pk, is_deleted=mode == "restore")
            row = ensure(q.first())
            values = updates or {}
            if mode == "delete":
                if model == m.Volume:
                    require(
                        not m.Chapter.objects.filter(
                            **scope(b), volume_id=row.id, is_deleted=False
                        ).exists(),
                        409,
                        "volume_not_empty",
                    )
                else:
                    h = s.head(b, row.id, True)
                    if h.final_id:
                        s.invalidate(b, h.final_id)
                values = {"is_deleted": True}
            elif mode == "restore":
                values = {"is_deleted": False}
            elif mode == "enable":
                values = {"is_enabled": True}
            else:
                require(row.is_enabled and values and set(values) <= set(cols.split()))
                if "title" in values:
                    require(values["title"] and values["title"].strip())
                if "sort_key" in values:
                    require(values["sort_key"] is not None)
                if "chapter_kind" in values:
                    require(values["chapter_kind"] in ("body", "extra", "prologue", "epilogue"))
            parent = values.get("volume_id", getattr(row, "volume_id", None))
            if parent:
                one(m.Volume, **scope(b), pk=parent)
            change(row, **values)
            change(b, order_version=b.order_version + 1)
            return fields(row, cols + " is_deleted is_enabled") | {"order_version": b.order_version}

    @api.patch(url, operation_id="patch_" + part, url_name="patch_" + part)
    def patch_entry(request, project_id: UUID, branch_id: UUID, entry_id: UUID, data: PatchEntry):
        return mutate(
            request, project_id, branch_id, entry_id, "patch", data.model_dump(exclude_unset=True)
        )

    @api.delete(url, operation_id="delete_" + part, url_name="delete_" + part)
    def delete_entry(request, project_id: UUID, branch_id: UUID, entry_id: UUID):
        return mutate(request, project_id, branch_id, entry_id, "delete")

    @api.post(url + "/restore", operation_id="restore_" + part, url_name="restore_" + part)
    def restore_entry(request, project_id: UUID, branch_id: UUID, entry_id: UUID):
        return mutate(request, project_id, branch_id, entry_id, "restore")

    @api.post(url + "/enable", operation_id="enable_" + part, url_name="enable_" + part)
    def enable_entry(request, project_id: UUID, branch_id: UUID, entry_id: UUID):
        return mutate(request, project_id, branch_id, entry_id, "enable")


directory_routes("volumes", m.Volume, "title sort_key")
directory_routes("chapters", m.Chapter, CHAPTER)
