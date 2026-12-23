"""回收站仅列出恢复需要的元数据。删除后停用，清除删除标记后仍需启用。"""

from typing import Literal

from django.db.models import Count, Exists, OuterRef, Subquery

from common.db import active, change, ensure, page, require
from common.web import api

from . import models as m


def transition(request, model, pk, action):
    expected, updates = {
        "delete": ((False, True), {"is_deleted": True}),
        "restore": ((True, False), {"is_deleted": False}),
        "enable": ((False, False), {"is_enabled": True}),
    }[action]
    row = ensure(
        model.objects.select_for_update()
        .filter(owner_id=request.user.id, pk=pk, is_deleted=expected[0], is_enabled=expected[1])
        .first()
    )
    require(
        request.headers.get("If-Match") in (None, f'"{row.lock_version}"'), 412, "version_conflict"
    )
    return change(row, **updates)


@api.get("/me/trash")
def trash(
    request,
    kind: Literal["project", "chapter", "asset"],
    q: str = "",
    cursor: int = 0,
    limit: int = 50,
):
    uid = request.user.id
    require(len(q) <= 200)
    model = {"project": m.Project, "chapter": m.Chapter, "asset": m.Asset}[kind]
    qs = model.objects.filter(owner_id=uid, is_enabled=False)
    if q.strip():
        qs = qs.filter(title__icontains=q.strip())
    names = "title is_deleted deleted_at"
    extra = ""
    if kind == "chapter":
        # 目录版本必须和章节来自同一快照，避免换版后误操作。
        books = active(
            m.Project, owner_id=uid, pk=OuterRef("project_id"), main_branch_id=OuterRef("branch_id")
        )
        branches = active(
            m.Branch, owner_id=uid, pk=OuterRef("branch_id"), project_id=OuterRef("project_id")
        )
        volumes = active(
            m.Volume,
            owner_id=uid,
            pk=OuterRef("volume_id"),
            project_id=OuterRef("project_id"),
            branch_id=OuterRef("branch_id"),
        )
        qs = qs.filter(Exists(books), Exists(branches)).annotate(
            order_version=Subquery(branches.values("order_version")),
            project_title=Subquery(books.values("title")),
            volume_available=Exists(volumes),
        )
        names += " project_id branch_id chapter_kind volume_id"
        extra = " order_version project_title volume_available"
    elif kind == "project":
        names += " status main_branch_id"
    else:
        names += " kind"
    result = page(
        qs.only("id", "lock_version", *names.split()).order_by("-updated_at", "id"),
        names + extra,
        cursor,
        limit,
    )
    rows = result["items"]
    if kind == "project":
        counts = dict(
            active(m.Chapter, owner_id=uid, branch_id__in=[r["main_branch_id"] for r in rows])
            .values("branch_id")
            .annotate(total=Count("id"))
            .values_list("branch_id", "total")
        )
        for row in rows:
            row["chapter_count"] = counts.get(row["main_branch_id"], 0)
    elif kind == "chapter":
        for row in rows:
            available = row.pop("volume_available")
            row["can_restore"] = not row["volume_id"] or available
    return result
