from uuid import UUID, uuid4

from django.core import signing
from pydantic import Field

from common.db import (
    Problem,
    active,
    actor,
    add,
    branch,
    change,
    digest,
    fields,
    one,
    page,
    replay,
    require,
    scope,
)
from common.web import B, C, Input, api

from . import models as m
from . import services as s


class Annotation(Input):
    revision_id: UUID
    paragraph_id: UUID
    range_start: int = Field(ge=0)
    range_end: int = Field(ge=0)
    kind: str = "comment"
    body: str = ""


class Operation(Input):
    order_version: int | None = None
    etags: dict[str, str] | None = None
    kind: str
    chapter_ids: list[UUID] = Field(min_length=1)
    title: str = ""
    volume_id: UUID | None = None
    chapter_kind: str | None = None
    find: str = ""
    replacement: str = ""
    offset: int = 0
    occurrences: dict[str, list[int]] | None = None


class Confirm(Input):
    preview: str


@api.get(C + "/annotations")
def annotations(
    request, project_id: UUID, branch_id: UUID, chapter_id: UUID, cursor: int = 0, limit: int = 50
):
    b = branch(request.user.id, project_id, branch_id)
    s.head(b, chapter_id)
    result = page(
        active(m.Annotation, **scope(b), chapter_id=chapter_id),
        "kind body status revision_id paragraph_id range_start range_end current_revision_id current_anchor",
        cursor,
        limit,
    )
    for item in result["items"]:
        if item["status"] != "located":
            item["current_anchor"] = None
    return result


@api.post(C + "/annotations")
def annotate(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, data: Annotation):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        h = s.head(b, chapter_id)
        require(h.draft_id == data.revision_id and data.kind in ("comment", "bookmark"))
        p = next((p for p in s.draft(h)["content_json"] if p["id"] == str(data.paragraph_id)), None)
        require(p and data.range_start < data.range_end <= len(p["text"]))
        a = add(
            m.Annotation,
            **scope(b),
            chapter_id=chapter_id,
            **data.model_dump(),
            status="located",
            current_revision_id=h.draft_id,
            current_anchor=data.model_dump(mode="json", exclude={"kind", "body"}),
        )
        return fields(a, "status")


@api.delete(C + "/annotations/{annotation_id}")
def delete_annotation(
    request, project_id: UUID, branch_id: UUID, chapter_id: UUID, annotation_id: UUID
):
    b = branch(request.user.id, project_id, branch_id)
    s.head(b, chapter_id)
    with actor(request.user.id):
        change(
            one(m.Annotation, **scope(b), chapter_id=chapter_id, pk=annotation_id), is_deleted=True
        )
    return {"ok": True}


def relocate(b, revision):
    for a in active(m.Annotation, **scope(b), chapter_id=revision.chapter_id):
        # 初始引文留作回看。自动定位沿用作者最近指定的引文。
        anchor = a.current_anchor or {
            "revision_id": str(a.revision_id),
            "paragraph_id": str(a.paragraph_id),
            "range_start": a.range_start,
            "range_end": a.range_end,
        }
        source = anchor.get("revision_id") or a.current_revision_id
        old = one(m.Revision, **scope(b), chapter_id=a.chapter_id, pk=source)
        quote = next(p["text"] for p in old.content_json if p["id"] == anchor["paragraph_id"])[
            anchor["range_start"] : anchor["range_end"]
        ]
        import re

        matches = [
            {"paragraph_id": p["id"], "range_start": x.start(), "range_end": x.end()}
            for p in revision.content_json
            for x in re.finditer(re.escape(quote), p["text"])
        ]
        change(
            a,
            status="located" if len(matches) == 1 else "unresolved",
            current_anchor=(
                matches[0] | {"revision_id": str(revision.id)}
                if len(matches) == 1
                else anchor | {"revision_id": str(source)}
            ),
            current_revision_id=revision.id,
        )


def manifest(b):
    return [
        [str(x.chapter_id), str(x.draft_id), str(x.final_id), x.lock_version]
        for x in active(
            m.ChapterHead, **scope(b), chapter_id__in=active(m.Chapter, **scope(b)).values("id")
        ).order_by("chapter_id")
    ]


STORY = (
    m.World,
    m.EntityType,
    m.Entity,
    m.Alias,
    m.OutlineNode,
    m.PlanningItem,
    m.Plotline,
    m.PlotlineLink,
    m.Foreshadow,
    m.ForeshadowEvent,
    m.Fact,
    m.FactSource,
    m.Knowledge,
    m.StoryEvent,
    m.EntityState,
    m.Relation,
    m.ChapterHandoff,
)


def story_version(b):
    return digest(
        [
            list(active(model, **scope(b)).order_by("id").values_list("id", "lock_version"))
            for model in STORY
        ]
    )


def restore_story(b, sn):
    items = active(m.SnapshotItem, **scope(b), snapshot_id=sn.id)
    require(items.filter(object_kind="story_manifest").exists(), 409, "missing_story_snapshot")
    for model in STORY:
        rows = items.filter(object_kind=model._meta.db_table)
        active(model, **scope(b)).exclude(id__in=rows.values("object_id")).update(is_deleted=True)
        for item in rows:
            obj = model.objects.filter(**scope(b), id=item.object_id).first()
            require(obj, 409, "missing_reference")
            values = item.frozen_data
            if (
                model == m.Fact
                and values["status"] == "accepted"
                and obj.status in ("revoked", "stale")
            ):
                values["status"] = "pending"
            if (
                model == m.ChapterHandoff
                and values["status"] == "approved"
                and not all(
                    active(m.Fact, **scope(b), id=pk, status="accepted").exists()
                    for pk in values["source_refs"]
                )
            ):
                values.update(status="stale", approved_at=None)
            change(obj, is_enabled=True, is_deleted=False, **values)


def snapshot(b, reason):
    state = manifest(b)
    sn = add(
        m.Snapshot,
        **scope(b),
        reason=reason,
        order_version=b.order_version,
        manifest_hash=digest(state),
    )
    for volume in active(m.Volume, **scope(b)):
        add(
            m.SnapshotItem,
            **scope(b),
            snapshot_id=sn.id,
            object_kind="volume",
            object_id=volume.id,
            frozen_data={"title": volume.title, "sort_key": volume.sort_key},
        )
    for ch, rev, final, _ in state:
        c = one(m.Chapter, pk=ch, **scope(b))
        add(
            m.SnapshotItem,
            **scope(b),
            snapshot_id=sn.id,
            object_kind="chapter",
            object_id=c.id,
            revision_id=rev,
            frozen_data={
                "title": c.title,
                "sort_key": c.sort_key,
                "volume_id": str(c.volume_id) if c.volume_id else None,
                "final": final,
                "chapter_kind": c.chapter_kind,
                "display_number": c.display_number,
            },
        )
    if reason in ("manual", "before_restore"):
        import json

        from common.db import encode

        add(
            m.SnapshotItem,
            **scope(b),
            snapshot_id=sn.id,
            object_kind="story_manifest",
            object_id=b.id,
            frozen_data={"version": story_version(b)},
        )
        for model in STORY:
            names = [
                f.name
                for f in model._meta.fields
                if f.editable
                and f.name
                not in ("owner_id", "project_id", "branch_id", "id", "is_enabled", "is_deleted")
            ]
            for obj in active(model, **scope(b)):
                frozen = {name: getattr(obj, name) for name in names}
                add(
                    m.SnapshotItem,
                    **scope(b),
                    snapshot_id=sn.id,
                    object_kind=model._meta.db_table,
                    object_id=obj.id,
                    frozen_data=json.loads(encode(frozen)),
                )
    return sn


@api.post(B + "/snapshots")
def create_snapshot(request, project_id: UUID, branch_id: UUID):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        return replay(
            request, {}, lambda: fields(snapshot(b, "manual"), "manifest_hash order_version")
        )


@api.get(B + "/snapshots")
def snapshots(request, project_id: UUID, branch_id: UUID, cursor: int = 0, limit: int = 50):
    return page(
        active(m.Snapshot, **scope(branch(request.user.id, project_id, branch_id))).order_by(
            "-created_at", "id"
        ),
        "reason order_version manifest_hash created_at",
        cursor,
        limit,
    )


def proof(b):
    return digest([b.owner_id, b.id, b.order_version, manifest(b)])


def unpack(token, salt):
    try:
        return signing.loads(token, salt=salt, max_age=1800)
    except signing.BadSignature:
        raise Problem(409, "invalid_preview", "请重新预览") from None


@api.get(B + "/chapter-operations")
def operation_history(request, project_id: UUID, branch_id: UUID, cursor: int = 0, limit: int = 50):
    b = branch(request.user.id, project_id, branch_id)
    return page(
        active(m.ChapterOperation, **scope(b)).order_by("-created_at", "id"),
        "kind created_at affected_ids inverse_of",
        cursor,
        limit,
    )


@api.post(B + "/replacements/preview", operation_id="replacementPreview")
@api.post(B + "/chapter-operations/preview")
def preview(request, project_id: UUID, branch_id: UUID, data: Operation):
    b = branch(request.user.id, project_id, branch_id)
    require(
        data.kind in ("replace", "split", "merge", "move", "rename", "reorder", "classify")
        and len(set(data.chapter_ids)) == len(data.chapter_ids)
    )
    if data.kind == "classify":
        require(data.chapter_kind in ("body", "prologue", "epilogue", "extra"))
    if data.kind == "replace":
        require(data.find)
    if data.kind == "split":
        require(len(data.chapter_ids) == 1)
    if data.kind == "merge":
        require(len(data.chapter_ids) > 1)
    base = proof(b)
    require(data.order_version in (None, b.order_version), 409, "directory_changed")
    if data.etags is not None:
        require(set(data.etags) == set(map(str, data.chapter_ids)))
    items = []
    for ch in data.chapter_ids:
        h = s.head(b, ch)
        d = s.draft(h)
        if data.etags is not None:
            require(d["etag"] == data.etags[str(ch)], 409, "directory_changed")
        items.append(
            {
                "id": ch,
                "etag": d["etag"],
                "count": d["plain_text"].count(data.find) if data.find else 0,
            }
        )
    oid = str(uuid4())
    return {
        "id": oid,
        "affected": items,
        "preview": signing.dumps([oid, base, data.model_dump(mode="json")], salt="op"),
    }


def operate(b, data):
    ids = data.chapter_ids[:]
    chapters = [one(m.Chapter, **scope(b), pk=x) for x in ids]
    if data.volume_id:
        one(m.Volume, **scope(b), pk=data.volume_id)
    positions = sorted(c.sort_key for c in chapters)
    heads = [s.head(b, c.id, True) for c in chapters]
    texts = [s.draft(h)["plain_text"] for h in heads]
    if data.kind in ("replace", "split", "merge"):
        require(
            not active(
                m.ProtectedRange, **scope(b), revision_id__in=[h.draft_id for h in heads]
            ).exists(),
            409,
            "locked",
        )
    if data.kind == "merge":
        s.save(b, heads[0], "\n".join(texts), "merge")
        for c, h in zip(chapters[1:], heads[1:]):
            if h.final_id:
                s.invalidate(b, h.final_id)
            change(c, is_deleted=True)
    elif data.kind == "split":
        require(0 < data.offset < len(texts[0]) and data.title.strip())
        s.save(b, heads[0], texts[0][: data.offset], "split")
        c = chapters[0]
        tail = list(active(m.Chapter, **scope(b), sort_key__gt=c.sort_key).order_by("-sort_key"))
        for row in tail:
            change(row, sort_key=row.sort_key + 1)
            ids.append(row.id)
        created, _ = s.create_chapter(
            b,
            data.title,
            volume_id=c.volume_id,
            sort_key=c.sort_key + 1,
            text=texts[0][data.offset :],
            origin="split",
        )
        ids.append(created.id)
    else:
        for i, (c, h, text) in enumerate(zip(chapters, heads, texts), 1):
            if data.kind == "classify":
                change(c, chapter_kind=data.chapter_kind)
            if data.kind == "rename":
                require(data.title.strip())
                change(c, title=data.title.replace("{n}", str(i)))
            if data.kind == "reorder":
                change(c, sort_key=positions[i - 1])
            if data.kind == "move":
                change(c, volume_id=data.volume_id)
            if data.kind == "replace":
                parts = text.split(data.find)
                selected = (
                    range(len(parts) - 1)
                    if data.occurrences is None
                    else data.occurrences.get(str(c.id), [])
                )
                require(all(0 <= x < len(parts) - 1 for x in selected))
                out = parts[0] + "".join(
                    (data.replacement if j in selected else data.find) + part
                    for j, part in enumerate(parts[1:])
                )
                if out != text:
                    s.save(b, h, out, "replace")
    change(b, order_version=b.order_version + 1)
    return list(map(str, ids))


@api.post(B + "/replacements/{operation_id}/commit", operation_id="replacementCommit")
@api.post(B + "/chapter-operations/{operation_id}/commit")
def commit(request, project_id: UUID, branch_id: UUID, operation_id: UUID, data: Confirm):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)

        def write():
            oid, base, body = unpack(data.preview, "op")
            require(oid == str(operation_id) and proof(b) == base, 409, "directory_changed")
            before = snapshot(b, "before")
            ids = operate(b, Operation.model_validate(body))
            after = snapshot(b, "after")
            op = add(
                m.ChapterOperation,
                **scope(b),
                id=operation_id,
                kind=body["kind"],
                before_snapshot_id=before.id,
                after_snapshot_id=after.id,
                affected_ids=ids,
                actor_id=b.owner_id,
            )
            return {"operation_id": op.id, "order_version": b.order_version}

        return replay(request, data.model_dump(), write)


@api.post(B + "/chapter-operations/{operation_id}/undo")
def undo(request, project_id: UUID, branch_id: UUID, operation_id: UUID):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        op = one(m.ChapterOperation, **scope(b), pk=operation_id)

        def revert():
            after = one(m.Snapshot, **scope(b), pk=op.after_snapshot_id)
            require(
                after.order_version == b.order_version
                and after.manifest_hash == digest(manifest(b)),
                409,
                "directory_changed",
            )
            for pk in op.affected_ids:
                item = active(
                    m.SnapshotItem, **scope(b), snapshot_id=op.before_snapshot_id, object_id=pk
                ).first()
                c = m.Chapter.objects.get(**scope(b), id=pk)
                if not item:
                    change(c, is_deleted=True)
                    continue
                change(
                    c,
                    is_deleted=False,
                    is_enabled=True,
                    **{
                        k: item.frozen_data[k]
                        for k in [
                            "title",
                            "sort_key",
                            "volume_id",
                            "chapter_kind",
                            "display_number",
                        ]
                    },
                )
                h = s.head(b, c.id, True)
                if h.draft_id != item.revision_id:
                    r = one(m.Revision, **scope(b), id=item.revision_id)
                    s.save(b, h, r.plain_text, "restore", r.content_json)
            change(b, order_version=b.order_version + 1)
            rev = add(
                m.ChapterOperation,
                **scope(b),
                kind="undo",
                inverse_of=op.id,
                actor_id=b.owner_id,
                before_snapshot_id=after.id,
                after_snapshot_id=snapshot(b, "undo").id,
                affected_ids=op.affected_ids,
            )
            return {"operation_id": rev.id}

        return replay(request, {}, revert)


class Workspace(Input):
    layout_key: str = Field(min_length=1, max_length=80)
    state_json: dict


@api.get(B + "/workspace")
def workspace(request, project_id: UUID, branch_id: UUID):
    from common.web import current_device

    b = branch(request.user.id, project_id, branch_id)
    w = active(m.WorkspaceState, **scope(b), device_id=current_device(request).id).first()
    return fields(w, "layout_key state_json") if w else {"layout_key": "default", "state_json": {}}


@api.put(B + "/workspace")
def put_workspace(request, project_id: UUID, branch_id: UUID, data: Workspace):
    from common.web import current_device

    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        m.WorkspaceState.objects.update_or_create(
            **scope(b), device_id=current_device(request).id, defaults=data.model_dump()
        )
        return workspace(request, project_id, branch_id)


@api.get(C + "/revisions/{revision_id}/diff")
def diff(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, revision_id: UUID):
    from difflib import unified_diff

    b = branch(request.user.id, project_id, branch_id)
    h = s.head(b, chapter_id)
    old = one(m.Revision, **scope(b), chapter_id=chapter_id, id=revision_id)
    return {
        "changes": list(
            unified_diff(
                old.plain_text.splitlines(True),
                s.draft(h)["plain_text"].splitlines(True),
                fromfile="history",
                tofile="draft",
            )
        ),
        "revision_id": h.draft_id,
    }


@api.patch(C + "/annotations/{annotation_id}")
def rebind(
    request,
    project_id: UUID,
    branch_id: UUID,
    chapter_id: UUID,
    annotation_id: UUID,
    data: Annotation,
):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        h = s.head(b, chapter_id)
        require(h.draft_id == data.revision_id, 409, "stale_revision")
        a = one(m.Annotation, **scope(b), chapter_id=chapter_id, id=annotation_id)
        para = next(
            (x for x in s.draft(h)["content_json"] if x["id"] == str(data.paragraph_id)), None
        )
        require(para and data.range_start < data.range_end <= len(para["text"]))
        change(
            a,
            current_revision_id=h.draft_id,
            current_anchor=data.model_dump(mode="json", exclude={"kind", "body"}),
            status="located",
            body=data.body if "body" in data.model_fields_set else a.body,
        )
        return fields(a, "body current_anchor status")


@api.post(B + "/chapter-operations/{operation_id}/undo-preview")
def undo_preview(request, project_id: UUID, branch_id: UUID, operation_id: UUID):
    b = branch(request.user.id, project_id, branch_id)
    op = one(m.ChapterOperation, **scope(b), pk=operation_id)
    after = one(m.Snapshot, **scope(b), pk=op.after_snapshot_id)
    return {
        "affected_ids": op.affected_ids,
        "can_undo": after.order_version == b.order_version
        and after.manifest_hash == digest(manifest(b)),
    }


@api.post(B + "/snapshots/{snapshot_id}/preview")
def snapshot_preview(request, project_id: UUID, branch_id: UUID, snapshot_id: UUID):
    b = branch(request.user.id, project_id, branch_id)
    sn = one(m.Snapshot, **scope(b), id=snapshot_id)
    require(
        active(
            m.SnapshotItem, **scope(b), snapshot_id=sn.id, object_kind="story_manifest"
        ).exists(),
        409,
        "operation_snapshot",
    )
    # 预览前记住正文及设定版本，避免将途中发生的新修改签进旧差异。
    basis = [str(sn.id), proof(b), story_version(b)]
    items = active(m.SnapshotItem, **scope(b), snapshot_id=sn.id)
    target = {x.object_id: x for x in items.filter(object_kind="chapter")}
    chapters = {c.id: c for c in active(m.Chapter, **scope(b))}
    live = {h.chapter_id: h for h in active(m.ChapterHead, **scope(b), chapter_id__in=chapters)}
    volumes = {v.id: (v.title, v.sort_key) for v in active(m.Volume, **scope(b))}
    saved_volumes = {
        v.object_id: (v.frozen_data["title"], v.frozen_data["sort_key"])
        for v in items.filter(object_kind="volume")
    }
    common = live.keys() & target.keys()
    metadata = {
        pk
        for pk in common
        if any(
            str(getattr(chapters[pk], field)) != str(value)
            for field, value in target[pk].frozen_data.items()
            if field != "final"
        )
    }
    changed = metadata | {
        pk
        for pk in common
        if (
            live[pk].draft_id != target[pk].revision_id
            or str(live[pk].final_id) != str(target[pk].frozen_data.get("final"))
        )
    }
    removed = live.keys() - target.keys()
    restored = target.keys() - live.keys()
    accepted = set(
        items.filter(object_kind="fact", frozen_data__status="accepted").values_list(
            "object_id", flat=True
        )
    )
    needs_review = m.Fact.objects.filter(
        **scope(b), id__in=accepted, status__in=["revoked", "stale"]
    ).count()
    counts = {
        "chapters": {"current": len(live), "target": len(target)},
        "finals": {
            "current": sum(bool(h.final_id) for h in live.values()),
            "target": sum(
                x.frozen_data.get("final") not in (None, "None") for x in target.values()
            ),
        },
        "accepted": {
            "current": active(m.Fact, **scope(b), status="accepted").count(),
            "target": len(accepted) - needs_review,
        },
    }
    for key, model in [
        ("entities", m.Entity),
        ("worlds", m.World),
        ("outlines", m.OutlineNode),
        ("volumes", m.Volume),
    ]:
        counts[key] = {
            "current": active(model, **scope(b)).count(),
            "target": items.filter(object_kind=model._meta.db_table).count(),
        }
    return {
        "removed": sorted(removed),
        "restored": sorted(restored),
        "changed": sorted(changed),
        "directory_changed": bool(metadata or removed or restored or volumes != saved_volumes),
        "story_changed": items.get(object_kind="story_manifest").frozen_data["version"] != basis[2],
        "titles": {
            str(pk): {
                "current": chapters[pk].title if pk in chapters else None,
                "target": target[pk].frozen_data["title"] if pk in target else None,
            }
            for pk in changed | removed | restored
        },
        "counts": counts,
        "needs_review": needs_review,
        "preview": signing.dumps(basis, salt="snapshot"),
    }


@api.post(B + "/snapshots/{snapshot_id}/restore")
def restore_snapshot(request, project_id: UUID, branch_id: UUID, snapshot_id: UUID, data: Confirm):
    from django.utils.timezone import now

    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        sn = one(m.Snapshot, **scope(b), id=snapshot_id)

        def apply():
            require(
                unpack(data.preview, "snapshot") == [str(sn.id), proof(b), story_version(b)],
                409,
                "directory_changed",
            )
            before = snapshot(b, "before_restore")
            for kind, model in [("volume", m.Volume), ("chapter", m.Chapter)]:
                items = active(
                    m.SnapshotItem, **scope(b), snapshot_id=sn.id, object_kind=kind
                ).order_by("object_id")
                for obj in active(model, **scope(b)).exclude(id__in=items.values("object_id")):
                    if kind == "chapter":
                        old = one(m.ChapterHead, **scope(b), chapter_id=obj.id)
                        if old.final_id:
                            s.invalidate(b, old.final_id)
                    change(obj, is_deleted=True)
                for item in items:
                    obj = model.objects.filter(**scope(b), id=item.object_id).first()
                    require(obj, 409, "missing_reference")
                    frozen = item.frozen_data.copy()
                    final = frozen.pop("final", None)
                    change(obj, is_deleted=False, is_enabled=True, **frozen)
                    if kind == "volume":
                        continue
                    h = s.head(b, obj.id, True)
                    rev = one(m.Revision, **scope(b), chapter_id=obj.id, id=item.revision_id)
                    if str(h.final_id) != final:
                        if h.final_id:
                            active(
                                m.Finalization,
                                **scope(b),
                                chapter_id=obj.id,
                                replaced_at=None,
                                revoked_at=None,
                            ).update(revoked_at=now())
                            s.invalidate(b, h.final_id)
                        fid = None if final in (None, "None") else UUID(final)
                        if fid:
                            one(m.Revision, **scope(b), chapter_id=obj.id, id=fid)
                            add(
                                m.Finalization,
                                **scope(b),
                                chapter_id=obj.id,
                                revision_id=fid,
                                approved_by=b.owner_id,
                                confirmed_at=now(),
                                operation_id=uuid4(),
                            )
                        change(h, final_id=fid)
                    if h.draft_id != rev.id:
                        change(h, draft_id=rev.id)
                        relocate(b, rev)
            restore_story(b, sn)
            change(b, order_version=b.order_version + 1)
            return {"before_snapshot_id": before.id, "order_version": b.order_version}

        return replay(request, data.model_dump(), apply)


class Protection(Input):
    revision_id: UUID
    paragraph_id: UUID
    range_start: int = Field(ge=0)
    range_end: int = Field(gt=0)
    reason: str = ""


PROTECTION_FIELDS = "revision_id paragraph_id range_start range_end reason"


@api.get(C + "/protected-ranges")
def protections(
    request, project_id: UUID, branch_id: UUID, chapter_id: UUID, cursor: int = 0, limit: int = 50
):
    b = branch(request.user.id, project_id, branch_id)
    h = s.head(b, chapter_id)
    return page(
        active(m.ProtectedRange, **scope(b), chapter_id=chapter_id, revision_id=h.draft_id),
        PROTECTION_FIELDS,
        cursor,
        limit,
    )


@api.post(C + "/protected-ranges")
def protect(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, data: Protection):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        h = s.head(b, chapter_id, True)
        s.match(h, request.headers.get("If-Match"))
        require(h.draft_id == data.revision_id, 409, "stale_revision")
        p = next((p for p in s.draft(h)["content_json"] if p["id"] == str(data.paragraph_id)), None)
        require(p and data.range_start < data.range_end <= len(p["text"]))
        return fields(
            add(m.ProtectedRange, **scope(b), chapter_id=chapter_id, **data.model_dump()),
            PROTECTION_FIELDS,
        )


@api.delete(C + "/protected-ranges/{lock_id}")
def unprotect(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, lock_id: UUID):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        h = s.head(b, chapter_id, True)
        s.match(h, request.headers.get("If-Match"))
        change(
            one(
                m.ProtectedRange,
                **scope(b),
                pk=lock_id,
                chapter_id=chapter_id,
                revision_id=h.draft_id,
            ),
            is_deleted=True,
        )
        return {"ok": True}
