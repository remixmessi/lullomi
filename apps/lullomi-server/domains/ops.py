import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from django.contrib.auth import logout
from django.db.models import Count, F, Max, OuterRef, Subquery, Sum
from django.db.models.functions import TruncDate
from django.utils.timezone import is_aware, now
from pydantic import Field

from common.db import (
    active,
    actor,
    add,
    branch,
    change,
    ensure,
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
from .accounts import admin
from .maintenance import retention_counts


class Decision(Input):
    disposition: str
    reason: str = ""


class Release(Input):
    revision_id: UUID
    channel: str = Field(min_length=1)
    published_at: datetime | None = None
    note: str = ""


class Queue(Input):
    chapter_ids: list[UUID | None]


class Goal(Input):
    period: str = "daily"
    metric: str = "words"
    target: int | None = Field(None, gt=0, lt=2**63)


class Delete(Input):
    request_id: UUID
    impact_version: int
    password: str


@api.get(B + "/reviews")
def reviews(
    request,
    project_id: UUID,
    branch_id: UUID,
    status: str | None = None,
    cursor: int = 0,
    limit: int = 50,
):
    b = branch(request.user.id, project_id, branch_id)
    qs = active(
        m.ReviewIssue, **scope(b), chapter_id__in=active(m.Chapter, **scope(b)).values("id")
    )
    if status:
        qs = qs.filter(disposition=status)
    return page(
        qs.order_by("-created_at", "id"),
        "task_id chapter_id revision_id kind evidence_refs severity disposition reason",
        cursor,
        limit,
    )


@api.post(B + "/reviews/{issue_id}/decisions")
def review_decision(request, project_id: UUID, branch_id: UUID, issue_id: UUID, data: Decision):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        issue = one(m.ReviewIssue, **scope(b), pk=issue_id)
        require(s.head(b, issue.chapter_id).draft_id == issue.revision_id, 409, "stale_review")
        require(data.disposition in ("accepted", "rejected", "ignored", "exception"))
        if data.disposition == "accepted":
            from worker.engine import validate_result

            validate_result(one(m.Task, **scope(b), pk=issue.task_id))
        change(issue, **data.model_dump())
        return fields(issue, "disposition reason severity kind")


def zone(name):
    from common.db import Problem

    try:
        require(isinstance(name, str) and name)
        return ZoneInfo(name)
    except (ValueError, ZoneInfoNotFoundError):
        raise Problem(422, "invalid_timezone") from None


def author_zone(uid):
    name = (
        active(m.AuthorPreference, owner_id=uid, feature="timezone")
        .values_list("value_json", flat=True)
        .first()
    )
    return zone(name or "UTC")


def period(tz, start, end):
    require(not start or not end or start <= end)

    def within(qs, column="created_at"):
        if start:
            qs = qs.filter(**{column + "__gte": datetime.combine(start, time.min, tz)})
        if end and end < date.max:
            qs = qs.filter(
                **{column + "__lt": datetime.combine(end + timedelta(days=1), time.min, tz)}
            )
        return qs

    return within


class UsageTotals:
    def __init__(self):
        self.calls = self.unknown = 0
        self.tokens = {"input_tokens": None, "output_tokens": None}
        self.amounts = {}

    def include(self, row):
        self.calls += row.get("calls", 1)
        for key in self.tokens:
            if row[key] is not None:
                self.tokens[key] = (self.tokens[key] or 0) + row[key]
        if row["amount"] is None:
            self.unknown += row.get("calls", 1)
        else:
            unit = (row["currency"], row["basis"])
            self.amounts[unit] = self.amounts.get(unit, 0) + Decimal(row["amount"])

    def result(self):
        return {
            **self.tokens,
            "calls": self.calls,
            "unknown_amounts": self.unknown,
            "amounts": [
                {"currency": key[0], "basis": key[1], "amount": str(amount)}
                for key, amount in sorted(self.amounts.items())
            ],
        }


def usage_labels(uid, group_by, ids):
    if group_by == "model":
        profiles = active(m.ModelProfile, owner_id=uid, id__in=ids)
        connections = dict(active(m.ModelConnection, owner_id=uid).values_list("id", "name"))
        return {
            p.id: connections.get(p.connection_id, "已移除连接") + " · " + p.model_name
            for p in profiles
        }
    if group_by == "project":
        return dict(active(m.Project, owner_id=uid, id__in=ids).values_list("id", "title"))
    return dict(active(m.Task, owner_id=uid, id__in=ids).values_list("id", "kind"))


def usage_report(qs, probes=(), *, uid=None, group_by=None):
    # 先由数据库按归属、币种和计价依据聚合，避免逐条读取调用或对每项再做查询。
    keys = ["currency", "basis"]
    if group_by:
        if group_by == "model":
            group = F("model_profile_id")
        else:
            runs = active(m.NodeRun, owner_id=uid, id=OuterRef("node_run_id"))
            tasks = active(m.Task, owner_id=uid, id=OuterRef("task_id"))
            group = Subquery(
                runs.annotate(
                    ref_id=Subquery(tasks.values("id" if group_by == "task" else "project_id")[:1])
                ).values("ref_id")[:1]
            )
        qs = qs.annotate(group_id=group)
        keys.append("group_id")
    grouped = (
        qs.values(*keys)
        .annotate(
            calls=Count("id"),
            inputs=Sum("input_tokens"),
            outputs=Sum("output_tokens"),
            cost=Sum("amount"),
        )
        .order_by()
    )
    total, groups = UsageTotals(), {}

    def include(row, key):
        total.include(row)
        if group_by:
            if key not in groups:
                groups[key] = UsageTotals()
            groups[key].include(row)

    for row in grouped.iterator():
        include(
            {
                **row,
                "input_tokens": row["inputs"],
                "output_tokens": row["outputs"],
                "amount": row["cost"],
            },
            row.get("group_id"),
        )
    for row in probes:
        include(row, UUID(row["model_profile_id"]) if group_by == "model" else "probe")
    if not group_by:
        return total.result()
    labels = usage_labels(uid, group_by, [key for key in groups if isinstance(key, UUID)])
    labels["probe"] = "连接测试"
    labels[None] = "未归属作品" if group_by == "project" else "未归属任务"
    items = [
        {
            "group_id": key if isinstance(key, UUID) else None,
            "label": labels.get(key, "已移除"),
            **value.result(),
        }
        for key, value in groups.items()
    ]
    return total.result() | {
        "groups": sorted(items, key=lambda x: (-x["calls"], x["label"], str(x["group_id"])))
    }


@api.get("/me/usage")
def usage(
    request,
    from_date: date | None = None,
    to_date: date | None = None,
    model_profile_id: UUID | None = None,
    task_id: UUID | None = None,
    project_id: UUID | None = None,
    group_by: Literal["model", "project", "task"] | None = None,
):
    uid = request.user.id
    tz = author_zone(uid)
    within = period(tz, from_date, to_date)
    qs = within(active(m.ModelCall, owner_id=uid))
    if model_profile_id:
        qs = qs.filter(model_profile_id=model_profile_id)
    probes = []
    if task_id or project_id:
        tasks = active(m.Task, owner_id=uid)
        if project_id:
            project = one(m.Project, owner_id=uid, id=project_id)
            tasks = tasks.filter(project_id=project_id, branch_id=project.main_branch_id)
        if task_id:
            tasks = tasks.filter(id=task_id)
        qs = qs.filter(
            node_run_id__in=active(m.NodeRun, owner_id=uid, task_id__in=tasks.values("id")).values(
                "id"
            )
        )
    else:
        rows = within(
            active(
                m.IdempotencyRecord,
                owner_id=uid,
                action__startswith="POST:/api/v1/connections/",
                action__endswith="/test",
            )
        )
        probes = (
            row
            for row in map(json.loads, rows.values_list("result_ref", flat=True).iterator())
            if not model_profile_id or row["model_profile_id"] == str(model_profile_id)
        )
    return usage_report(qs, probes, uid=uid, group_by=group_by) | {"timezone": tz.key}


@api.get(P + "/statistics")
def statistics(
    request,
    project_id: UUID,
    from_date: date | None = None,
    to_date: date | None = None,
    days: int | None = None,
):
    uid = request.user.id
    tz = author_zone(uid)
    today = now().astimezone(tz).date()
    monday = today - timedelta(days=today.weekday())
    if days is not None:
        to_date = to_date or today
        require(1 <= days <= 31 and from_date is None and to_date.toordinal() >= days)
        from_date = to_date - timedelta(days=days - 1)
    within = period(tz, from_date, to_date)
    p = one(m.Project, owner_id=uid, pk=project_id)
    b = branch(uid, p.id, p.main_branch_id)
    chapters = active(m.Chapter, **scope(b))
    heads = active(m.ChapterHead, **scope(b), chapter_id__in=chapters.values("id"))
    words = (
        active(m.Revision, **scope(b), id__in=heads.values("draft_id")).aggregate(
            n=Sum("word_count")
        )["n"]
        or 0
    )
    changes = active(m.WritingDelta, **scope(b))
    selected = within(changes, "recorded_at")
    sums = {
        "manual": Sum("manual_added", default=0),
        "ai": Sum("ai_accepted", default=0),
        "removed": Sum("removed", default=0),
    }
    daily = []
    if days:
        rows = (
            selected.annotate(day=TruncDate("recorded_at", tzinfo=tz))
            .values("day")
            .annotate(**sums)
        )
        by_date = {row.pop("day"): row for row in rows}
        for offset in range(days):
            day = from_date + timedelta(days=offset)
            daily.append({"date": day.isoformat(), **by_date.get(day, dict.fromkeys(sums, 0))})
        d = {k: sum(row[k] for row in daily) for k in sums}
    else:
        d = selected.aggregate(**sums)
    month = today.replace(day=1)
    recent = period(tz, min(month, monday), today)(changes, "recorded_at")
    calendar = {
        row.pop("day"): row
        for row in recent.annotate(day=TruncDate("recorded_at", tzinfo=tz))
        .values("day")
        .annotate(**sums)
    }

    def net_since(start):
        return sum(
            row["manual"] + row["ai"] - row["removed"]
            for day, row in calendar.items()
            if day >= start
        )

    tasks = active(m.Task, **scope(b))
    runs = active(m.NodeRun, owner_id=uid, task_id__in=tasks.values("id"))
    pending = active(
        m.Suggestion,
        **scope(b),
        status="pending",
        base_revision__in=heads.values("draft_id"),
        task_id__in=tasks.filter(status="completed").values("id"),
    )
    stock = heads.exclude(final_id=None).exclude(
        chapter_id__in=active(m.ReleaseRecord, **scope(b)).values("chapter_id")
    )
    stock_words = active(m.Revision, **scope(b), id__in=stock.values("final_id")).aggregate(
        n=Sum("word_count", default=0)
    )["n"]
    return {
        "timezone": tz.key,
        "today_net": net_since(today),
        "today_delta": calendar.get(today, dict.fromkeys(sums, 0)),
        "week_net": net_since(monday),
        "month_net": net_since(month),
        "draft_chapters": heads.exclude(final_id=F("draft_id")).count(),
        "review_chapters": pending.values("chapter_id").distinct().count(),
        "inventory_words": stock_words,
        "daily": daily,
        "goals": list(
            active(m.WritingGoal, owner_id=uid, project_id=p.id).values(
                "target", "metric", "period"
            )
        ),
        "chapters": chapters.count(),
        "finalized_chapters": heads.exclude(final_id=None).count(),
        "draft_words": words,
        "writing_delta": d,
        "net": d["manual"] + d["ai"] - d["removed"],
        "model_usage": usage_report(
            within(active(m.ModelCall, owner_id=uid, node_run_id__in=runs.values("id")))
        ),
        "release": queue(b),
    }


@api.put(P + "/goals")
def goal(request, project_id: UUID, data: Goal):
    require(data.metric in ("words", "chapters"))
    with actor(request.user.id):
        lock_project(request.user.id, project_id)
        g, _ = m.WritingGoal.objects.update_or_create(
            owner_id=request.user.id,
            project_id=project_id,
            period=data.period,
            metric=data.metric,
            defaults={"target": data.target},
        )
        g.refresh_from_db()
        return fields(g, "period metric target")


def order(b):
    slots = active(m.ReleaseSlot, **scope(b))
    ver = slots.aggregate(v=Max("queue_version"))["v"]
    live = list(
        active(m.Chapter, **scope(b)).order_by("sort_key", "id").values_list("id", flat=True)
    )
    if not ver:
        return 0, live
    current = set(live)
    saved = (
        slots.filter(queue_version=ver).order_by("position").values_list("chapter_id", flat=True)
    )
    ids = [pk if pk in current else None for pk in saved]
    placed = set(ids)
    return ver, ids + [pk for pk in live if pk not in placed]


def queue(b):
    ver, ids = order(b)
    live = active(m.Chapter, **scope(b)).values("id")
    finals = set(
        active(m.ChapterHead, **scope(b), chapter_id__in=live, final_id__isnull=False).values_list(
            "chapter_id", flat=True
        )
    )
    released = set(active(m.ReleaseRecord, **scope(b)).values_list("chapter_id", flat=True))
    inventory = len(finals - released)
    continuous = []
    blocked = None
    pending = [pk for pk in ids if pk not in released]
    for pk in pending:
        if pk not in finals:
            blocked = "missing_chapter" if not pk else "chapter_not_finalized"
            break
        continuous.append(pk)
    target = (
        active(
            m.WritingGoal,
            owner_id=b.owner_id,
            project_id=b.project_id,
            period="daily",
            metric="chapters",
        )
        .values_list("target", flat=True)
        .first()
    )
    return {
        "queue_version": ver,
        "etag": f'"{b.order_version}-{ver}"',
        "inventory": inventory,
        "inventory_days": inventory // target if target else None,
        "next_chapter_id": pending[0] if pending else None,
        "continuous_chapters": continuous,
        "continuous_days": len(continuous) // target if target else None,
        "blocked_reason": blocked,
        "published_count": len(released),
        "chapter_ids": ids,
        "finalized_ids": [pk for pk in ids if pk in finals],
    }


@api.get(B + "/release-queue")
def release_queue(request, project_id: UUID, branch_id: UUID):
    return queue(branch(request.user.id, project_id, branch_id))


@api.put(B + "/release-queue")
def configure_queue(request, project_id: UUID, branch_id: UUID, data: Queue):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        q = queue(b)
        require(request.headers.get("If-Match") == q["etag"], 412, "queue_changed")
        ids = list(filter(None, data.chapter_ids))
        require(
            len(set(ids)) == len(ids)
            and set(ids) == set(active(m.Chapter, **scope(b)).values_list("id", flat=True))
        )
        for i, pk in enumerate(data.chapter_ids, 1):
            add(
                m.ReleaseSlot,
                **scope(b),
                position=i,
                chapter_id=pk,
                queue_version=q["queue_version"] + 1,
                kind="chapter" if pk else "gap",
            )
        return queue(b)


@api.get(B + "/releases")
def releases(request, project_id: UUID, branch_id: UUID, cursor: int = 0, limit: int = 50):
    b = branch(request.user.id, project_id, branch_id)
    rows = active(
        m.ReleaseRecord, **scope(b), chapter_id__in=active(m.Chapter, **scope(b)).values("id")
    )
    return page(
        rows.order_by("-marked_at", "id"),
        "chapter_id channel revision_id published_at marked_at queue_version position note",
        cursor,
        limit,
    )


@api.post(C + "/releases")
def release(request, project_id: UUID, branch_id: UUID, chapter_id: UUID, data: Release):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        h = s.head(b, chapter_id, True)

        def write():
            require(h.final_id == data.revision_id, 409, "not_final")
            require(not data.published_at or is_aware(data.published_at))
            ver, ids = order(b)
            require(chapter_id in ids)
            old = active(m.ReleaseRecord, **scope(b), chapter_id=chapter_id).first()
            if old:
                require(old.revision_id == h.final_id, 409, "already_released")
            obj = old or add(
                m.ReleaseRecord,
                **scope(b),
                chapter_id=chapter_id,
                revision_id=h.final_id,
                channel=data.channel,
                published_at=data.published_at or now(),
                marked_at=now(),
                queue_version=max(1, ver),
                position=ids.index(chapter_id) + 1,
                note=data.note,
            )
            return fields(
                obj, "channel revision_id published_at marked_at queue_version position note"
            )

        return replay(request, data.model_dump(), write)


@api.post(C + "/releases/preview")
def release_preview(request, project_id: UUID, branch_id: UUID, chapter_id: UUID):
    b = branch(request.user.id, project_id, branch_id)
    h = s.head(b, chapter_id)
    require(h.final_id, 409, "not_final")
    r = one(m.Revision, **scope(b), pk=h.final_id)
    _, ids = order(b)
    previous = None
    if chapter_id in ids and ids.index(chapter_id) > 0:
        prev = ids[ids.index(chapter_id) - 1]
        if prev and active(m.Chapter, **scope(b), pk=prev).exists():
            published = (
                active(m.ReleaseRecord, **scope(b), chapter_id=prev).order_by("-marked_at").first()
            )
            if published:
                previous = one(m.Revision, **scope(b), pk=published.revision_id).plain_text[-200:]
    return {
        "chapter_id": chapter_id,
        "revision_id": r.id,
        "plain_text": r.plain_text,
        "previous_tail": previous,
    }


@api.get("/me/storage")
def storage(request):
    uid = request.user.id
    used = active(m.FileObject, owner_id=uid).aggregate(total=Sum("size_bytes"))["total"] or 0
    p = one(m.SitePolicy)
    return {
        "used_bytes": used,
        "upload_limit_bytes": p.upload_bytes,
        "by_media_type": list(
            active(m.FileObject, owner_id=uid)
            .values("media_type")
            .annotate(bytes=Sum("size_bytes"))
            .order_by("media_type")
        ),
        "queue": list(
            active(m.Task, owner_id=uid, status="queued")
            .values("queue_reason")
            .annotate(count=Count("id"))
        ),
        "limit_bytes": p.storage_bytes,
        "available_bytes": p.storage_bytes - used,
        "queued_tasks": active(m.Task, owner_id=uid, status__in=["queued", "running"]).count(),
    }


def impact(uid):
    return {
        model._meta.db_table: active(model, owner_id=uid).count()
        for model in [m.Project, m.FileObject, m.Asset, m.Study, m.Task]
    }


@api.post("/me/deletion/preview")
def deletion_preview(request):
    uid = request.user.id
    with actor(uid):
        r = add(
            m.DeletionRequest,
            owner_id=uid,
            impact_version=request.user.lock_version,
            impact=impact(uid),
            requested_at=now(),
            status="preview",
        )
        return fields(r, "impact_version impact status") | {
            "request_id": r.id,
            "backup_retention": retention_counts(one(m.SitePolicy).retention),
            "notice": "离线稿、已下载文件和保留期内的备份不随本次注销立即清除",
        }


@api.post("/me/deletion/confirm")
def deletion_confirm(request, data: Delete):
    uid = request.user.id
    with actor(uid):
        a = ensure(active(m.Account, pk=uid).select_for_update().first())
        require(a.check_password(data.password), 403, "invalid_credentials")
        r = one(
            m.DeletionRequest,
            owner_id=uid,
            id=data.request_id,
            status="preview",
            impact_version=data.impact_version,
        )
        require(
            r.impact == impact(uid)
            and r.impact_version == a.lock_version
            and r.requested_at > now() - timedelta(minutes=10),
            409,
            "stale_preview",
        )
        change(r, status="revoked", confirmed_at=now(), revoked_at=now())
        active(m.DeviceSession, owner_id=uid).update(revoked_at=now())
        active(m.Project, owner_id=uid).update(is_deleted=True)
        active(m.ModelConnection, owner_id=uid).update(secret_ref=None, is_deleted=True)
        active(m.AccountRecovery, owner_id=uid).update(is_deleted=True)
        active(m.Task, owner_id=uid).exclude(status="completed").update(status="cancelled")
        change(
            a,
            is_deleted=True,
            username="closed-" + str(uid),
            email=None,
            email_verified_at=None,
            password=None,
            display_name="已注销",
        )
    logout(request)
    return {"status": "revoked", "purge_pending": True}


@api.get("/admin/jobs")
def jobs(request, cursor: int = 0, limit: int = 50):
    admin(request)
    return page(
        active(m.Task).order_by("-created_at", "id"),
        "scope kind status queue_reason created_at",
        cursor,
        limit,
    )


@api.post("/admin/backups")
def make_backup(request):
    from .maintenance import schedule

    admin(request)
    with actor(request.user.id):
        return replay(request, {}, lambda: fields(schedule(), "entries created_at"))


@api.get("/admin/backups")
def backups(request, cursor: int = 0, limit: int = 50):
    admin(request)
    return page(
        active(m.BackupManifest, scope="site").order_by("-created_at"),
        "created_at verified_at entries",
        cursor,
        limit,
    )


@api.post(B + "/reviews/{issue_id}/apply")
def apply_review(request, project_id: UUID, branch_id: UUID, issue_id: UUID):
    with actor(request.user.id):
        b = branch(request.user.id, project_id, branch_id, True)
        issue = one(m.ReviewIssue, **scope(b), id=issue_id)
        h = s.head(b, issue.chapter_id, True)

        def write():
            require(
                issue.disposition == "pending" and h.draft_id == issue.revision_id,
                409,
                "stale_review",
            )
            s.match(h, request.headers.get("If-Match"))
            from worker.engine import validate_result

            validate_result(one(m.Task, **scope(b), pk=issue.task_id))
            e = issue.evidence_refs
            require(
                e.get("verified") and isinstance(e.get("replacement"), str), 422, "missing_evidence"
            )
            require(
                not active(m.ProtectedRange, **scope(b), revision_id=h.draft_id).exists(),
                409,
                "locked",
            )
            original = s.draft(h)["plain_text"]
            require(original[e["start"] : e["end"]] == e["quote"], 409, "stale_review")
            s.save(
                b,
                h,
                original[: e["start"]] + e["replacement"] + original[e["end"] :],
                "ai",
                accepted=len("".join(e["replacement"].split())),
            )
            change(issue, disposition="accepted")
            return s.draft(h)

        return replay(request, {}, write)


@api.post("/me/deletion/{request_id}/cancel")
def cancel_deletion(request, request_id: UUID):
    with actor(request.user.id):
        obj = one(m.DeletionRequest, owner_id=request.user.id, pk=request_id, status="preview")
        change(obj, status="cancelled")
        return fields(obj, "status")
