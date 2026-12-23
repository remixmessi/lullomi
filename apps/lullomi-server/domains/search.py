"""作者在一本书内查找原文或资料。始终只返回当前页的短摘录。"""

import re
from typing import Literal
from uuid import UUID

from django.db.models import OuterRef, Q, Subquery
from pydantic import Field, StrictBool

from common.db import active, branch, ensure, one, require, scope
from common.web import B, Input, api

from . import models as m


class SearchRequest(Input):
    q: str = Field(min_length=1, max_length=200)
    category: Literal["text", "entity", "world", "asset"] = "text"
    volume_id: UUID | None = None
    chapter_id: UUID | None = None
    include_drafts: StrictBool = True
    exact: StrictBool = False
    cursor: int = Field(0, ge=0, le=2**31)
    limit: int = Field(20, ge=1, le=50)


def excerpts(text, pattern):
    match = pattern.search(text)
    if not match:
        return None
    start, end = match.span()
    return {
        "before": ("…" if start > 48 else "") + text[max(0, start - 48) : start],
        "match": match.group(),
        "after": text[end : end + 72] + ("…" if len(text) > end + 72 else ""),
        "start": start,
        "end": end,
    }


def manuscript(b, data, pattern):
    where = scope(b)
    chapters = active(m.Chapter, **where)
    if data.volume_id:
        one(m.Volume, **where, pk=data.volume_id)
        chapters = chapters.filter(volume_id=data.volume_id)
    if data.chapter_id:
        chapters = chapters.filter(pk=data.chapter_id)
        ensure(chapters.first())
    heads = active(m.ChapterHead, **where, chapter_id__in=chapters.values("id"))
    available = Q(id__in=heads.values("final_id"))
    if data.include_drafts:
        available |= Q(id__in=heads.values("draft_id"))
    book_entry = chapters.filter(id=OuterRef("chapter_id"))
    head = heads.filter(chapter_id=OuterRef("chapter_id"))
    revisions = (
        active(m.Revision, **where)
        .filter(available, plain_text__icontains=data.q)
        .annotate(
            chapter_title=Subquery(book_entry.values("title")),
            position=Subquery(book_entry.values("sort_key")),
            current_final=Subquery(head.values("final_id")),
            current_draft=Subquery(head.values("draft_id")),
        )
        .only("id", "chapter_id", "content_json")
        .order_by("position", "chapter_id", "-seq")
    )
    for rev in revisions.iterator(chunk_size=8):
        for n, para in enumerate(rev.content_json, 1):
            if hit := excerpts(para["text"], pattern):
                yield hit | {
                    "title": rev.chapter_title,
                    "id": rev.chapter_id,
                    "revision_id": rev.id,
                    "paragraph_id": para["id"],
                    "paragraph": n,
                    "is_draft": rev.id == rev.current_draft,
                    "is_final": rev.id == rev.current_final,
                }


def values(data):
    if isinstance(data, dict):
        for key, value in data.items():
            yield key
            yield from values(value)
    elif isinstance(data, list):
        for value in data:
            yield from values(value)
    elif data is not None:
        yield str(data)


def records(b, pattern, model):
    where = scope(b)
    aliases = {}
    if model == m.Entity:
        for entity_id, alias in (
            active(m.Alias, **where).order_by("id").values_list("entity_id", "alias")
        ):
            aliases.setdefault(entity_id, []).append(alias)
    for row in active(model, **where).order_by("name", "id").iterator(chunk_size=64):
        if model == m.Entity:
            fields = [row.name, *aliases.get(row.id, []), *values(row.attributes)]
        else:
            fields = [row.name, row.description or "", *values(row.rules)]
        for field in fields:
            if hit := excerpts(field, pattern):
                yield hit | {"id": row.id, "title": row.name}
                break


def materials(b, data, pattern):
    grants = active(m.ResourceGrant, owner_id=b.owner_id, project_id=b.project_id, revoked_at=None)
    rows = active(
        m.Asset, owner_id=b.owner_id, id__in=grants.values("asset_id"), body__icontains=data.q
    )
    for asset in rows.order_by("title", "id").only("id", "title", "body").iterator(chunk_size=4):
        for page, body in enumerate(asset.body.split("\f"), 1):
            for n, text in enumerate(body.splitlines(), 1):
                if hit := excerpts(text, pattern):
                    yield hit | {"id": asset.id, "title": asset.title, "page": page, "paragraph": n}


@api.post(B + "/search/results")
def results(request, project_id: UUID, branch_id: UUID, data: SearchRequest):
    b = branch(request.user.id, project_id, branch_id)
    require(data.q.strip() and data.q.isprintable())
    pattern = re.compile(re.escape(data.q), 0 if data.exact else re.IGNORECASE)
    groups = {
        "text": manuscript(b, data, pattern),
        "entity": records(b, pattern, m.Entity),
        "world": records(b, pattern, m.World),
        "asset": materials(b, data, pattern),
    }
    counts = {}
    items = []
    end = data.cursor + data.limit
    for category, rows in groups.items():
        counts[category] = 0
        for index, row in enumerate(rows):
            if category == data.category and data.cursor <= index < end:
                items.append(row)
            counts[category] += 1
    return {
        "items": items,
        "counts": counts,
        "next_cursor": end if counts[data.category] > end else None,
    }
