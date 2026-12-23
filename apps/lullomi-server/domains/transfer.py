"""白名单数据包，恢复时在当前账号下分配新 ID。"""

from datetime import timedelta
from uuid import UUID

from django.utils.timezone import now
from ninja import File, UploadedFile
from pydantic import Field

from common.db import (
    active,
    actor,
    add,
    change,
    ensure,
    fields,
    one,
    replay,
    require,
)
from common.web import Input, api

from . import models as m
from .archive import install, pack, verify
from .files import policy, read, store


class Export(Input):
    include_study_source: bool = False
    include_books: bool = True
    include_library: bool = True


def export_data(uid, project_id=None, include=False, include_books=True, include_library=True):
    require(include_books or include_library)
    require(not include or include_library)
    expiry = now() + timedelta(days=1)
    kind = "project" if project_id else "personal"
    f = store(
        uid,
        pack(uid, project_id, include, include_books, include_library),
        "application/json",
        expiry,
    )
    manifest = add(
        m.BackupManifest,
        owner_id=uid,
        scope=kind,
        project_id=project_id,
        schema_version=3,
        storage_key=f.storage_key,
        checksum=f.checksum,
        verified_at=now(),
        entries=[{"file_id": str(f.id)}],
    )
    job = add(
        m.ExportJob,
        owner_id=uid,
        scope=kind,
        manifest_id=manifest.id,
        file_id=f.id,
        status="completed",
        expires_at=expiry,
    )
    return {
        "export_id": job.id,
        "file_id": f.id,
        "manifest_id": manifest.id,
        "scope": kind,
        "status": job.status,
        "contents": (
            [
                "revision_history",
                "active_final",
                "volumes",
                "facts",
                "outlines",
                "attachments",
            ]
            if include_books
            else []
        )
        + (
            []
            if project_id or not include_library
            else [
                "notes",
                "study_reports",
                "review_history",
                "pending_styles",
                "skills",
                "agents",
                "workflows",
                "preferences",
                "study_templates",
            ]
            + (["study_source"] if include else [])
        ),
    }


@api.post("/me/exports")
def export_personal(request, data: Export):
    with actor(request.user.id):
        return replay(
            request,
            data.model_dump(),
            lambda: export_data(
                request.user.id,
                include=data.include_study_source,
                include_books=data.include_books,
                include_library=data.include_library,
            ),
        )


@api.get("/me/exports/{export_id}")
def export_status(request, export_id: UUID):
    job = one(m.ExportJob, owner_id=request.user.id, id=export_id)
    return fields(job, "scope manifest_id file_id status expires_at")


class RestoreTitle(Input):
    title: str | None = Field(None, min_length=1, max_length=200)


def book_counts(book):
    records = book.records
    heads = records["chapter_head"]
    drafts = {row["id"]: row for row in records["revision"]}
    words = 0
    for head in heads:
        key = head["draft_id"]
        require(
            isinstance(key, str)
            and key in drafts
            and drafts[key]["chapter_id"] == head["chapter_id"],
            422,
            "invalid_package",
        )
        words += drafts[key]["word_count"]
    return {
        "chapters": len(records["chapter"]),
        "words": words,
        "revisions": len(drafts),
        "finals": sum(h["final_id"] is not None for h in heads),
        "entities": len(records["entity"]),
        "worlds": len(records["world"]),
        "outlines": len(records["outline_node"]),
        "annotations": len(records["annotation"]),
        "facts": len(records["fact"]),
    }


@api.post("/project-restores/preview", operation_id="projectRestorePreview")
@api.post("/me/restores/preview")
def preview(request, file: File[UploadedFile]):
    uid = request.user.id
    limit = policy().upload_bytes
    raw = file.read(limit + 1)
    require(len(raw) <= limit, 413, "package_too_large")
    pkg = verify(raw)
    mode = "project" if "/project-restores/" in request.path else "personal"
    if mode == "project":
        require(
            len(pkg.books) == 1
            and not pkg.notes
            and not pkg.studies
            and not pkg.libraries
            and not pkg.pending_styles,
            422,
            "not_project_package",
        )
    with actor(uid):
        f = store(uid, raw, "application/json", now() + timedelta(hours=1))
        mf = add(
            m.BackupManifest,
            owner_id=uid,
            scope="personal",
            schema_version=pkg.version,
            storage_key=f.storage_key,
            checksum=f.checksum,
            verified_at=now(),
            entries=[{"file_id": str(f.id)}],
        )
        job = add(
            m.RestoreJob,
            owner_id=uid,
            manifest_id=mf.id,
            mode=mode,
            status="preview",
            request_key=str(f.id),
            restore_mapping={},
        )
        return {
            "restore_id": job.id,
            "titles": [x.title for x in pkg.books],
            "book_counts": book_counts(pkg.books[0]) if mode == "project" else None,
            "duplicates": [
                x.title
                for x in pkg.books
                if active(m.Project, owner_id=uid, title=x.title).exists()
            ],
            "notes": len(pkg.notes),
            "pending_styles": len(pkg.pending_styles),
            "duplicate_notes": sorted(
                set(
                    active(
                        m.Asset, owner_id=uid, title__in=[x.title for x in pkg.notes]
                    ).values_list("title", flat=True)
                )
            ),
            "duplicate_studies": sorted(
                set(
                    active(
                        m.Study, owner_id=uid, title__in=[x.title for x in pkg.studies]
                    ).values_list("title", flat=True)
                )
            ),
            "library_counts": {name: len(rows) for name, rows in pkg.libraries.items()},
            "requires_binding": [r["title"] for r in pkg.libraries.get("flow_version", [])],
            "studies": len(pkg.studies),
            "files": len(pkg.files),
            "missing_study_sources": sum(
                r["source_status"] == "missing"
                for st in pkg.studies
                for r in st.records["study_version"]
            ),
        }


@api.post("/project-restores/{restore_id}/commit", operation_id="projectRestoreCommit")
@api.post("/me/restores/{restore_id}/commit")
def restore(request, restore_id: UUID, data: RestoreTitle | None = None):
    uid = request.user.id
    with actor(uid):
        j = ensure(active(m.RestoreJob, owner_id=uid, id=restore_id).select_for_update().first())
        require((j.mode == "project") == ("/project-restores/" in request.path))
        title = data.title.strip() if data and data.title is not None else None
        if title is not None:
            require(j.mode == "project" and title)

        def write():
            if j.status == "completed":
                return j.restore_mapping
            require(j.status == "preview")
            mf = one(m.BackupManifest, id=j.manifest_id, owner_id=uid)
            pkg = verify(
                read(
                    one(
                        m.FileObject,
                        owner_id=uid,
                        pk=mf.entries[0]["file_id"],
                        checksum=mf.checksum,
                    )
                )
            )
            if title is not None:
                pkg.books[0].title = title
            result = install(uid, pkg)
            change(j, status="completed", completed_at=now(), restore_mapping=result)
            return result

        return replay(request, {"title": title} if title is not None else {}, write)


@api.get("/me/restores/{restore_id}")
def restore_status(request, restore_id: UUID):
    return fields(
        one(m.RestoreJob, owner_id=request.user.id, id=restore_id),
        "mode status restore_mapping completed_at",
    )
