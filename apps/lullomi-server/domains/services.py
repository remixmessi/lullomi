"""稿件写入入口。调用方持有作者事务和分支锁。"""

from uuid import UUID, uuid4

from django.apps import apps
from django.db.models import Exists, Max, Q
from django.utils.timezone import now

from common.db import active, add, change, digest, ensure, one, require, scope

from . import models as m


def create_project(user, title, synopsis=None, genre=None):
    require(title.strip())
    bid = uuid4()
    p = add(
        m.Project,
        owner_id=user,
        title=title,
        main_branch_id=bid,
        synopsis=synopsis,
        genre=genre,
        status="active",
    )
    return p, add(m.Branch, id=bid, owner_id=user, project_id=p.id, name="主线")


def empty_project(b, *, excluding_preview):
    """调用方已按作品、分支加锁。仅排除主分支、本次预览和已释放的预览。"""
    where = {"owner_id": b.owner_id, "project_id": b.project_id}
    project = one(m.Project, owner_id=b.owner_id, id=b.project_id)
    if project.main_branch_id != b.id or project.synopsis or project.genre or project.cover_id:
        return False
    # 使用同一条查询检查所有作品表，包括作者配置、授权和可恢复的历史。
    # 新增作品级资源默认也阻止回收，无需在导入接口逐个登记。
    content = Q(Exists(m.Branch.objects.filter(**where).exclude(id=b.id)))
    content |= Q(
        Exists(
            m.ImportJob.objects.filter(**where)
            .exclude(id=excluding_preview)
            .exclude(status__in=("cancelled", "expired"))
        )
    )
    for model in apps.get_app_config("domains").get_models():
        if hasattr(model, "project_id") and model not in (m.Branch, m.ImportJob):
            content |= Q(Exists(model.objects.filter(**where)))
    return not m.Project.objects.filter(pk=project.id).filter(content).exists()


def document(text, paragraphs=None):
    if paragraphs is None:
        paragraphs = [{"id": str(uuid4()), "text": x} for x in text.split("\n")]
    require(
        isinstance(paragraphs, list)
        and paragraphs
        and all(
            isinstance(p, dict)
            and set(p) == {"id", "text"}
            and isinstance(p["id"], str)
            and 0 < len(p["id"]) < 128
            and isinstance(p["text"], str)
            for p in paragraphs
        )
    )
    require(
        len({p["id"] for p in paragraphs}) == len(paragraphs)
        and "\n".join(p["text"] for p in paragraphs) == text
        and "\0" not in text
    )
    try:
        require(all(str(UUID(p["id"])) == p["id"] for p in paragraphs))
    except ValueError:
        require(False, 422, "invalid_paragraph_id")
    return paragraphs


def revision(b, ch, text, origin, prior=None, paragraphs=None):
    content = document(text, paragraphs)
    return add(
        m.Revision,
        **scope(b),
        chapter_id=ch,
        seq=(m.Revision.objects.filter(chapter_id=ch).aggregate(last=Max("seq"))["last"] or 0) + 1
        if prior
        else 1,
        parent_id=prior.id if prior else None,
        content_json=content,
        plain_text=text,
        schema_version=1,
        checksum=digest(content),
        origin=origin,
        word_count=len("".join(text.split())),
    )


def record_delta(b, new, diff, accepted=0):
    add(
        m.WritingDelta,
        **scope(b),
        chapter_id=new.chapter_id,
        revision_id=new.id,
        operation_id=uuid4(),
        manual_added=max(0, diff - accepted),
        ai_accepted=accepted,
        removed=max(0, accepted - diff),
        recorded_at=now(),
        origin=new.origin,
    )


def create_chapter(
    b,
    title,
    volume_id=None,
    sort_key=None,
    chapter_kind="body",
    display_number=None,
    text="",
    origin="manual",
):
    require(title.strip() and chapter_kind in ("body", "extra", "prologue", "epilogue"))
    if volume_id:
        one(m.Volume, **scope(b), pk=volume_id)
    if sort_key is None:
        sort_key = (active(m.Chapter, **scope(b)).aggregate(k=Max("sort_key"))["k"] or 0) + 1
    ch = add(
        m.Chapter,
        **scope(b),
        title=title,
        volume_id=volume_id,
        sort_key=sort_key,
        chapter_kind=chapter_kind,
        display_number=display_number,
    )
    rev = revision(b, ch.id, text, origin)
    h = add(m.ChapterHead, **scope(b), chapter_id=ch.id, draft_id=rev.id)
    if origin == "manual" and rev.word_count:
        record_delta(b, rev, rev.word_count)
    change(b, order_version=b.order_version + 1)
    return ch, h


def head(b, ch, lock=False):
    chapter = one(m.Chapter, **scope(b), pk=ch)
    if chapter.volume_id:
        one(m.Volume, **scope(b), pk=chapter.volume_id)
    qs = active(m.ChapterHead, **scope(b), chapter_id=ch)
    return ensure((qs.select_for_update() if lock else qs).first())


def etag(h):
    return f'"{h.id}-{h.lock_version}"'


def match(h, tag):
    require(tag == etag(h), 412, "draft_changed", "请读取最新草稿并保留本地修改")


def draft(h):
    r = one(m.Revision, owner_id=h.owner_id, chapter_id=h.chapter_id, pk=h.draft_id)
    return {
        "chapter_id": h.chapter_id,
        "revision_id": r.id,
        "final_id": h.final_id,
        "plain_text": r.plain_text,
        "content_json": r.content_json,
        "lock_version": h.lock_version,
        "word_count": r.word_count,
        "etag": etag(h),
    }


def save(b, h, text, origin="manual", paragraphs=None, accepted=0):
    old = one(m.Revision, **scope(b), pk=h.draft_id)
    new = revision(b, h.chapter_id, text, origin, old, paragraphs)
    for lock in active(m.ProtectedRange, **scope(b), chapter_id=h.chapter_id, revision_id=old.id):
        index = next(
            (i for i, p in enumerate(old.content_json) if p["id"] == str(lock.paragraph_id)), None
        )
        require(index is not None, 409, "locked")
        target = next((p for p in new.content_json if p["id"] == str(lock.paragraph_id)), None)
        if not target and paragraphs is None and index < len(new.content_json):
            target = new.content_json[index]
        start, end = lock.range_start, lock.range_end
        require(
            target and target["text"][start:end] == old.content_json[index]["text"][start:end],
            409,
            "locked",
        )
        add(
            m.ProtectedRange,
            **scope(b),
            chapter_id=h.chapter_id,
            revision_id=new.id,
            paragraph_id=target["id"],
            range_start=start,
            range_end=end,
            reason=lock.reason,
        )
    if (
        not h.final_id
        and active(
            m.AnalysisItem, **scope(b), revision_id=h.draft_id, status__in=["completed", "reused"]
        ).exists()
    ):
        invalidate(b, h.draft_id)
    change(h, draft_id=new.id)
    if origin not in ("restore", "import", "split", "merge"):
        record_delta(b, new, new.word_count - old.word_count, accepted)
    from .edit import relocate

    relocate(b, new)
    return new


def finalize(b, h, rev):
    require(rev == h.draft_id, 409, "stale_revision", "只能定稿当前草稿")
    fs = active(
        m.Finalization, **scope(b), chapter_id=h.chapter_id, revoked_at=None, replaced_at=None
    )
    if h.final_id == rev:
        return ensure(fs.first())
    if h.final_id:
        fs.update(replaced_at=now())
        invalidate(b, h.final_id)
    change(h, final_id=rev)
    return add(
        m.Finalization,
        **scope(b),
        chapter_id=h.chapter_id,
        revision_id=rev,
        approved_by=b.owner_id,
        confirmed_at=now(),
        operation_id=uuid4(),
    )


def invalidate(b, rev):
    add(
        m.Invalidation,
        **scope(b),
        invalid_version=rev,
        invalidated_at=now(),
        reason="final_changed",
    )
    hints = active(m.ForeshadowEvent, **scope(b), revision_id=rev).values("foreshadow_id")
    active(m.Foreshadow, **scope(b), id__in=hints).update(status="needs_review")
    active(m.StoryEvent, **scope(b), revision_id=rev).update(status="stale")
    facts = active(m.FactSource, **scope(b), revision_id=rev).values("fact_id")
    active(m.Fact, **scope(b), id__in=facts).update(status="stale")
    active(m.ChapterHandoff, **scope(b), revision_id=rev).update(status="stale", approved_at=None)
    active(m.AnalysisItem, **scope(b), revision_id=rev, status__in=["completed", "reused"]).update(
        status="stale"
    )
    from .story import stale_dependents

    for fid in facts.values_list("fact_id", flat=True):
        stale_dependents(b, fid)
    affected = active(m.Dependency, **scope(b), source_version=rev).values("derived_id")
    active(m.DerivedRecord, **scope(b), id__in=affected).update(status="stale")
    active(m.DerivedRecord, **scope(b), revision_id=rev).update(status="stale")


def protection_basis(b, h, selection=None):
    locks = active(
        m.ProtectedRange, **scope(b), chapter_id=h.chapter_id, revision_id=h.draft_id
    ).order_by("id")
    basis = []
    offsets = {}
    if selection:
        offset = 0
        for p in draft(h)["content_json"]:
            offsets[p["id"]] = offset
            offset += len(p["text"]) + 1
    for lock in locks:
        if selection:
            pos = offsets[str(lock.paragraph_id)]
            require(
                selection[1] <= pos + lock.range_start or selection[0] >= pos + lock.range_end,
                409,
                "locked",
            )
        basis.append([str(lock.id), lock.lock_version])
    return basis


def replace_candidate_range(b, h, target, piece, locked):
    old = draft(h)
    start, end = target
    text = old["plain_text"]
    require(0 <= start <= end <= len(text))
    protection_basis(b, h, target)
    updated = text[:start] + piece + text[end:]
    # 按编辑坐标保留选区前后的段落身份。重复段落不能用字符串搜索重定位。
    left = text.count("\n", 0, start)
    right = text.count("\n", 0, end)
    rows = old["content_json"]
    middle = document(updated)[left : left + piece.count("\n") + 1]
    middle[0]["id"] = rows[left]["id"]
    if left != right and len(middle) > 1:
        middle[-1]["id"] = rows[right]["id"]
    paragraphs = rows[:left] + middle + rows[right + 1 :]
    by_id = {p["id"]: p["text"] for p in paragraphs}
    require(all(by_id.get(p["id"]) == p["text"] for p in rows if p["id"] in locked), 409, "locked")
    return save(b, h, updated, "ai", paragraphs=paragraphs, accepted=len("".join(piece.split())))
