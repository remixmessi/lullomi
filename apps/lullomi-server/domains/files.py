import os
import re
from datetime import timedelta
from hashlib import sha256
from uuid import UUID, uuid4

from django.conf import settings
from django.db.models import Sum
from django.http import HttpResponse
from django.utils.timezone import now
from ninja import File, UploadedFile
from pydantic import Field

from common.db import (
    Problem,
    active,
    actor,
    add,
    branch,
    change,
    digest,
    ensure,
    one,
    replay,
    require,
    scope,
    track_file,
)
from common.web import Input, P, api

from . import models as m
from . import services as s
from .accounts import policy
from .maintenance import PREVIEW_TTL, preview_referenced, retire_file


def store(uid, raw, media="text/plain", expiry=None):
    config = policy()
    ensure(active(m.Account, id=uid).select_for_update().first())
    size = active(m.FileObject, owner_id=uid).aggregate(total=Sum("size_bytes"))["total"] or 0
    require(size + len(raw) <= config.storage_bytes, 413, "storage_full")
    key = f"{uid}/{uuid4().hex}"
    obj = add(
        m.FileObject,
        owner_id=uid,
        storage_key=key,
        checksum=sha256(raw).hexdigest(),
        media_type=media,
        size_bytes=len(raw),
        status="ready",
        expires_at=expiry,
    )

    dest = settings.FILES / key
    temp = dest.with_suffix(".part")
    try:
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        require(dest.parent.resolve() == settings.FILES.resolve() / str(uid), 409, "unsafe_path")
        with temp.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        track_file(dest)
        temp.replace(dest)
    except OSError:
        raise Problem(503, "file_write_failed", "附件保存失败，本次写入已取消") from None
    finally:
        temp.unlink(missing_ok=True)
    return obj


def read(obj):
    if obj.expires_at and obj.expires_at <= now():
        # 维护尚未清除预览期限时，仍允许通过有效的素材引用读取。导出保留自身期限。
        where = {"owner_id": obj.owner_id, "file_id": obj.id}
        require(
            active(m.ImportJob, **where, status="preview").exists()
            and active(m.Asset, **where).exists()
            and not active(m.ExportJob, **where).exists(),
            404,
            "not_found",
        )
    path = (settings.FILES / obj.storage_key).resolve()
    require(
        path.is_relative_to(settings.FILES.resolve() / str(obj.owner_id)) and path.is_file(),
        404,
        "not_found",
    )
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == obj.checksum, 409, "file_changed")
    return raw


def parse(text):
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    # 本站导出的歧义标题使用统一前缀。正文中的普通章号不会再被当作分界。
    explicit = re.match(r"^(?:# )?【章节(?: [0-9]+)?】", lines[0])
    entries = []
    for i, row in enumerate(lines):
        if explicit:
            prefix = explicit.group(0)
            if row.startswith(prefix) and row[len(prefix) :].strip():
                entries.append((i, row[len(prefix) :], True))
        elif re.match(
            r"^(?:#{1,4}\s+.+|第[〇零一二三四五六七八九十百千万两\d]+[章回卷节](?:\s.*|[：:].*)?|序章|尾声|番外(?:\s.*)?)$",
            row.strip(),
        ):
            entries.append((i, row.strip().lstrip("#").strip(), True))
    if not entries or entries[0][0] > 0:
        entries.insert(0, (0, "前言" if entries else "正文", False))
    return [
        {
            "title": title,
            "start": i,
            "end": entries[k + 1][0] if k + 1 < len(entries) else len(lines),
            "heading": heading,
        }
        for k, (i, title, heading) in enumerate(entries)
    ]


def reading_text(parts, markdown):
    prefix = "# " if markdown else ""

    def render(marker):
        return "\n".join(prefix + marker + title + "\n" + text for title, text in parts)

    raw = render("")
    if not parts or split(raw, parse(raw)) == parts:
        return raw
    # 保留普通阅读格式，只有重新解析会丢标题或误切正文时才加标记。
    marker = "【章节】"
    i = 1
    while prefix + marker in raw:
        marker = f"【章节 {i}】"
        i += 1
    return render(marker)


def decode(raw):
    require(0 < len(raw) <= policy().upload_bytes and b"\0" not in raw)
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        from common.db import Problem

        raise Problem(422, "invalid_encoding", "请上传 UTF-8 文本") from None


def split(text, rows):
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    pos = 0
    result = []
    for row in rows:
        start = row.get("start")
        end = row.get("end")
        title = row.get("title")
        heading = row.get("heading", False)
        require(
            isinstance(start, int)
            and isinstance(end, int)
            and start == pos
            and start < end <= len(lines)
            and isinstance(title, str)
            and title.strip()
            and isinstance(heading, bool)
        )
        result.append((title, "\n".join(lines[start + int(heading) : end])))
        pos = end
    require(pos == len(lines))
    return result


def upload_text(file):
    require(file.name.lower().endswith((".txt", ".md", ".markdown")))
    raw = file.read(policy().upload_bytes + 1)
    text = decode(raw)
    return raw, text


class Commit(Input):
    chapters: list[dict]
    finalized_count: int = Field(
        0, ge=0, description="按导入顺序定稿前 N 个新增章节，跳过和修订不参与计数。"
    )


class BookExport(Input):
    format: str


@api.post(P + "/imports/preview")
def preview_import(request, project_id: UUID, file: File[UploadedFile]):
    uid = request.user.id
    p = one(m.Project, owner_id=uid, id=project_id)
    raw, text = upload_text(file)
    rows = parse(text)
    with actor(uid):
        b = branch(uid, p.id, p.main_branch_id, True)
        f = store(uid, raw, expiry=now() + PREVIEW_TTL)
        job = add(
            m.ImportJob,
            **scope(b),
            file_id=f.id,
            manifest_hash=digest(rows),
            mode="append" if active(m.Chapter, **scope(b)).exists() else "new",
            mapping=rows,
            order_version=b.order_version,
            status="preview",
        )
    return {"id": job.id, "chapters": rows, "mode": job.mode, "file_id": f.id}


def preview_valid(job, obj):
    return job.status == "preview" and (obj.expires_at or job.created_at + PREVIEW_TTL) > now()


def preview_file(j, lock=False):
    files = active(m.FileObject, owner_id=j.owner_id, id=j.file_id, status="ready")
    obj = (files.select_for_update() if lock else files).first()
    require(
        obj and preview_valid(j, obj),
        409,
        "invalid_preview",
        "预览已失效，请重新上传。",
    )
    return obj


# 先注册固定路径，避免 cancel-empty 被解析为任务 ID。
@api.delete(
    P + "/imports/cancel-empty",
    response={200: dict},
    operation_id="domains_api_cancel_empty_import_project",
)
def cancel_empty_import_project(request, project_id: UUID):
    """取消尚未创建预览任务的新书导入，锁内复核作品仍为空。"""
    from .trash import transition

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


@api.delete(P + "/imports/{job_id}")
def cancel_import(request, project_id: UUID, job_id: UUID, discard_empty: bool = False):
    from .trash import transition

    uid = request.user.id
    with actor(uid):
        j = one(m.ImportJob, owner_id=uid, project_id=project_id, id=job_id)
        b = branch(uid, project_id, j.branch_id, True)
        # 提交、取消都先锁定目录，再锁附件。过期清理也在附件锁内复核。
        obj = active(m.FileObject, owner_id=uid, id=j.file_id).select_for_update().first()
        j.refresh_from_db()
        if j.status in ("cancelled", "expired"):
            return {"ok": True}
        require(j.status == "preview", 409, "import_completed", "已导入，请到书架核对。")
        if discard_empty:
            require(request.headers.get("If-Match"), 412, "version_conflict")
            require(
                j.mode == "new"
                and b.order_version == j.order_version
                and s.empty_project(b, excluding_preview=j.id),
                409,
                "project_changed",
                "作品已有内容，请保留作品并仅取消预览。",
            )
            transition(request, m.Project, project_id, "delete")
        change(j, status="cancelled")
        if obj and not active(m.ImportJob, owner_id=uid, file_id=obj.id, status="preview").exists():
            if preview_referenced(obj):
                change(obj, expires_at=None)
            else:
                retire_file(obj)
        return {"ok": True}


@api.post(P + "/imports/{job_id}/compare")
def compare(request, project_id: UUID, job_id: UUID):
    uid = request.user.id
    j = one(m.ImportJob, owner_id=uid, project_id=project_id, id=job_id)
    b = branch(uid, project_id, j.branch_id)
    preview_file(j)
    return {
        "items": [
            {
                "title": row["title"],
                "matches": list(
                    active(m.Chapter, **scope(b), title=row["title"]).values_list("id", flat=True)
                ),
            }
            for row in j.mapping
        ]
    }


@api.post(P + "/imports/{job_id}/commit")
def commit(request, project_id: UUID, job_id: UUID, data: Commit):
    uid = request.user.id
    j = one(m.ImportJob, owner_id=uid, project_id=project_id, id=job_id)
    with actor(uid):
        b = branch(uid, project_id, j.branch_id, True)

        def perform():
            j.refresh_from_db()
            require(
                j.status == "preview" and b.order_version == j.order_version, 409, "invalid_preview"
            )
            obj = preview_file(j, lock=True)
            parts = split(decode(read(obj)), data.chapters)
            additions = sum(row.get("action") in (None, "new") for row in data.chapters)
            require(
                data.finalized_count <= additions,
                422,
                "invalid_finalized_count",
                "定稿数不能超过新增章节数。",
            )
            remaining = data.finalized_count
            from .edit import snapshot

            before = snapshot(b, "before_import")
            created = []
            names = set(active(m.Chapter, **scope(b)).values_list("title", flat=True))
            for i, (title, text) in enumerate(parts):
                row = data.chapters[i]
                mode = row.get("action")
                require(mode in (None, "new", "skip", "revision"))
                if title in names:
                    require(mode, 409, "duplicate_title")
                if mode == "skip":
                    continue
                if mode == "revision":
                    h = s.head(b, row.get("chapter_id"), True)
                    s.match(h, row.get("etag"))
                    s.save(b, h, text, "import")
                else:
                    _, h = s.create_chapter(b, title, text=text, origin="import")
                    if remaining:
                        s.finalize(b, h, h.draft_id)
                        remaining -= 1
                created.append(h.chapter_id)
            change(obj, expires_at=None)
            change(j, status="completed", mapping=data.chapters)
            after = snapshot(b, "after_import")
            op = add(
                m.ChapterOperation,
                **scope(b),
                kind="import",
                before_snapshot_id=before.id,
                after_snapshot_id=after.id,
                affected_ids=list(map(str, created)),
                actor_id=uid,
            )
            return {"chapter_ids": created, "status": "completed", "operation_id": op.id}

        return replay(request, data.model_dump(), perform)


@api.post(P + "/exports")
def export(request, project_id: UUID, data: BookExport):
    uid = request.user.id
    p = one(m.Project, owner_id=uid, id=project_id)

    def perform():
        b = branch(uid, p.id, p.main_branch_id, True)
        if data.format == "backup":
            from .transfer import export_data

            return export_data(uid, p.id)
        require(data.format in ("txt", "markdown"))
        parts = []
        for ch in active(m.Chapter, **scope(b)).order_by("sort_key", "id"):
            h = s.head(b, ch.id)
            require("\n" not in ch.title and "\r" not in ch.title, 422, "multiline_title")
            parts.append((ch.title, s.draft(h)["plain_text"]))
        expires = now() + timedelta(days=1)
        markdown = data.format == "markdown"
        f = store(
            uid,
            reading_text(parts, markdown).encode(),
            "text/markdown" if markdown else "text/plain",
            expiry=expires,
        )
        manifest = add(
            m.BackupManifest,
            owner_id=uid,
            scope="project",
            project_id=p.id,
            schema_version=1,
            storage_key=f.storage_key,
            checksum=f.checksum,
            verified_at=now(),
            entries=[],
        )
        job = add(
            m.ExportJob,
            owner_id=uid,
            scope="reading",
            manifest_id=manifest.id,
            file_id=f.id,
            status="completed",
            expires_at=expires,
        )
        return {"id": job.id, "file_id": f.id, "status": "completed"}

    with actor(uid):
        return replay(request, data.model_dump(), perform)


@api.get("/files/{file_id}")
def download(request, file_id: UUID):
    uid = request.user.id
    f = one(m.FileObject, id=file_id, owner_id=uid, status="ready")
    export = active(m.ExportJob, owner_id=uid, file_id=f.id).first()
    if f.media_type == "image/jpeg":
        one(m.Project, owner_id=uid, cover_id=f.id)
        return HttpResponse(
            read(f),
            content_type="image/jpeg",
            headers={
                "Content-Disposition": 'inline; filename="cover.jpg"',
                "X-Content-Type-Options": "nosniff",
            },
        )
    if export:
        manifest = one(m.BackupManifest, owner_id=uid, id=export.manifest_id)
        if manifest.project_id:
            one(m.Project, owner_id=uid, pk=manifest.project_id)
        if export.scope == "study":
            one(m.Study, owner_id=uid, id=manifest.entries[0]["study_id"])
    elif active(m.Asset, owner_id=uid, file_id=f.id).exists():
        pass
    else:
        jobs = active(m.ImportJob, owner_id=uid, file_id=f.id)
        j = jobs.filter(status="completed").first() or ensure(
            jobs.filter(status="preview").order_by("-created_at").first()
        )
        one(m.Project, owner_id=uid, id=j.project_id)
        require(j.status == "completed" or preview_valid(j, f), 404, "not_found")
    extension = {"text/markdown": "md", "application/json": "json", "text/plain": "txt"}.get(
        f.media_type, "bin"
    )
    return HttpResponse(
        read(f),
        content_type=f.media_type,
        headers={"Content-Disposition": f'attachment; filename="lullomi.{extension}"'},
    )
