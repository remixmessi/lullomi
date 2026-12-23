"""按当前定稿和人物认知筛选原文。预算以序列化后的字符数计，模型用量另外记录。"""

import re
from uuid import UUID

from common.db import active, encode, one, require, scope

from . import models as m


def original_rows(b, through, viewpoint, selected=None, excluded=(), target=None):
    order = list(
        active(m.Chapter, **scope(b)).order_by("sort_key", "id").values_list("id", flat=True)
    )
    require(through in order)
    if target:
        require(target in order and order.index(through) <= order.index(target))
    visible = order[: order.index(through) + 1]
    if selected is not None:
        require(set(selected) <= set(visible), 422, "outside_scope")
    ids = [pk for pk in visible if (selected is None or pk in selected) and str(pk) not in excluded]
    excluded = hidden_paragraphs(b, excluded)
    permitted = {}
    if viewpoint:
        one(m.Entity, **scope(b), pk=viewpoint)
        known = active(
            m.Knowledge, **scope(b), character_id=viewpoint, learned_at__in=visible, belief="known"
        ).values("fact_id")
        facts = active(m.Fact, **scope(b), id__in=known, status="accepted").values("id")
        by_fact = {}
        for src in active(m.FactSource, **scope(b), fact_id__in=facts).order_by("id"):
            by_fact.setdefault(src.fact_id, []).append(src)
        finals = set(
            active(m.ChapterHead, **scope(b), chapter_id__in=visible).values_list(
                "final_id", flat=True
            )
        )
        for sources in by_fact.values():
            if any(
                src.revision_id not in finals or excluded_source(src, excluded) for src in sources
            ):
                continue
            for src in sources:
                permitted.setdefault((src.revision_id, str(src.paragraph_id)), []).append(src.quote)
    current = dict(
        active(m.ChapterHead, **scope(b), chapter_id__in=ids, final_id__isnull=False).values_list(
            "chapter_id", "final_id"
        )
    )
    revs = {r.id: r for r in active(m.Revision, **scope(b), pk__in=current.values())}
    for pk in ids:
        rev = revs.get(current.get(pk))
        if not rev or str(rev.id) in excluded:
            continue
        for para in rev.content_json:
            pid, text = para["id"], para["text"]
            if pid in excluded or not text.strip():
                continue
            if viewpoint:
                for quote in permitted.get((rev.id, pid), []):
                    if quote in text:
                        yield rev, pid, quote, text.index(quote)
            else:
                yield rev, pid, text, 0


def excluded_source(src, excluded):
    return any(
        str(pk) in excluded
        for pk in (src.id, src.fact_id, src.revision_id, src.chapter_id, src.paragraph_id)
    )


def prior_chapters(b, refs):
    ids = refs.get("reference_chapter_ids")
    if not ids:
        return
    target = UUID(refs["chapter_id"])
    through = UUID(refs["through_chapter_id"]) if refs.get("through_chapter_id") else target
    query = (refs.get("asset_query") or "").casefold()
    for r, pid, text, start in original_rows(
        b,
        through,
        refs.get("viewpoint_id"),
        [UUID(x) for x in ids],
        set(refs.get("excluded_ids", [])),
        target,
    ):
        if not query or query in text.casefold():
            yield {
                "chapter_id": str(r.chapter_id),
                "revision_id": str(r.id),
                "paragraph_id": pid,
                "start": start,
                "text": text,
            }


def pinned_passage(b, refs, pin):
    target = UUID(refs["chapter_id"])
    chapter = UUID(pin["chapter_id"])
    require(
        target != chapter and pin["chapter_id"] not in refs.get("reference_chapter_ids", []),
        422,
        "conflicting_context",
    )
    rows = original_rows(
        b,
        UUID(refs.get("through_chapter_id") or refs["chapter_id"]),
        refs.get("viewpoint_id"),
        [chapter],
        set(refs.get("excluded_ids", [])),
        target,
    )
    for rev, pid, text, start in rows:
        if str(rev.id) == pin["revision_id"] and pid == pin["paragraph_id"]:
            return pin | {"text": text, "start": start}
    require(False, 409, "stale_context", "引用的定稿段落不可用，请重新选择。")


def rank(text, query):
    terms = query.casefold().strip("？? ").split()
    line = text.casefold()
    return sum(min(10, line.count(t)) for t in terms)


def draft_input(b, revision, refs):
    excluded = set(refs.get("excluded_ids", ()))
    selection = refs.get("selection")
    if selection:
        start, end = selection
        if "cursor" in refs:
            require(start == end == refs["cursor"] and 0 <= end <= len(revision.plain_text))
            start = 0
        else:
            require(0 <= start < end <= len(revision.plain_text))
        forbidden = hidden_paragraphs(b, excluded)
        require(
            str(revision.id) not in excluded and str(revision.chapter_id) not in excluded,
            422,
            "conflicting_context",
        )
        if refs.get("kind") == "generate_chapter":
            forbidden.update(refs.get("locked_paragraphs", ()))
            require(
                str(revision.chapter_id) not in refs.get("reference_chapter_ids", []),
                422,
                "conflicting_context",
            )
        cursor = 0
        for paragraph in revision.content_json:
            stop = cursor + len(paragraph["text"])
            require(
                paragraph["id"] not in forbidden or end <= cursor or start >= stop,
                422,
                "conflicting_context",
            )
            cursor = stop + 1
        text = revision.plain_text[start:end]
        require("cursor" in refs or text.strip())
        return text
    if not excluded:
        return revision.plain_text
    # 当依据或事实被排除时，整段不进入模型，不能从当前草稿绕过排除规则。
    hidden = hidden_paragraphs(b, excluded)
    suppress_all = str(revision.id) in excluded or str(revision.chapter_id) in excluded
    blocked = {p["id"] for p in revision.content_json if suppress_all or p["id"] in hidden}
    require(not blocked.intersection(refs.get("locked_paragraphs", ())), 422, "conflicting_context")
    require(not blocked or refs.get("kind") != "review", 422, "conflicting_context")
    return "\n".join(p["text"] for p in revision.content_json if p["id"] not in blocked)


def hidden_paragraphs(b, excluded):
    if not excluded:
        return set()
    from django.db.models import Q

    ids = (
        active(m.FactSource, **scope(b))
        .filter(Q(pk__in=excluded) | Q(fact_id__in=excluded))
        .values_list("paragraph_id", flat=True)
    )
    return set(excluded) | set(map(str, ids))


def writing_scope(refs):
    result = {"previous_candidate": refs["feedback"]} if "feedback" in refs else {}
    if "cursor" in refs:
        result["output_scope"] = "从 draft 末尾光标处续写，仅返回新增正文。"
    elif refs.get("selection") and refs.get("kind") == "generate_chapter":
        result["output_scope"] = "只返回用于替换 draft 选区的正文，不包含前后段落或解释。"
    return result


def fit_context(b, refs, info, optional):
    limit = refs.get("context_chars", 64000)
    if not refs.get("base_revision_id"):
        return info, {}
    draft = draft_input(b, one(m.Revision, **scope(b), pk=refs["base_revision_id"]), refs)

    def size():
        return len(
            encode(
                {
                    "context": info,
                    "draft": draft,
                    "instruction": refs.get("instruction", ""),
                    "task": "write",
                    **writing_scope(refs),
                }
            )
        )

    if pin := refs.get("reference_passage"):
        info["references"] = [pinned_passage(b, refs, pin)]
    require(size() <= limit, 422, "required_context_too_long", "请缩短指令或减少必需资料")
    optional.extend(prior_chapters(b, refs))
    query = refs.get("asset_query") or ""
    # 相同命中次数优先最近章节，然后保留同章段落与作者所选资料的原始顺序。
    order = (
        {
            str(pk): i
            for i, pk in enumerate(
                active(m.Chapter, **scope(b))
                .order_by("sort_key", "id")
                .values_list("id", flat=True)
            )
        }
        if optional
        else {}
    )
    optional.sort(key=lambda x: (-rank(x["text"], query), -order.get(x.get("chapter_id"), -1)))
    accepted = 0
    capacity = 50 - len(info.get("references", []))
    current_size = size()
    for row in optional:
        if accepted >= capacity:
            break
        key = "references" if "chapter_id" in row else "notes"
        cost = len(encode(row)) + (1 if key in info else len(encode(key)) + 4)
        if current_size + cost <= limit:
            info.setdefault(key, []).append(row)
            current_size += cost
            accepted += 1
    skipped = len(optional) - accepted
    return info, {
        "draft": draft,
        "characters": size(),
        "context_chars": limit,
        "truncated": bool(skipped),
        "omitted_passages": skipped,
        "reason": "context_or_passage_limit" if skipped else None,
    }


def question_rows(rows, question):
    # 分片有少量重叠，保留跨切点的词组。只在已授权段落内取原文。
    phrases = set()
    for phrase in re.findall(r"[一-鿿]{3,}", question):
        for width in (2, 3, 4):
            phrases.update(phrase[i : i + width] for i in range(len(phrase) - width + 1))

    def score(row):
        text = row[2]
        return (rank(text, question), sum(len(p) for p in phrases if p in text))

    parts = []
    for rev, pid, text, start in rows:
        for index in range(0, len(text), 1872):
            parts.append((rev, pid, text[index : index + 2000], start + index))
            if index + 2000 >= len(text):
                break
    parts.sort(key=score, reverse=True)
    remaining = 31000 - len(encode(question))
    for row in parts:
        cost = len(encode(row[2])) + 1
        if cost <= remaining:
            yield row
            remaining -= cost
