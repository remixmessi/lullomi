import pytest
from django.db import OperationalError

from adapters import provider
from domains import models as m
from tests.conftest import Author
from worker.engine import tick


def test_unavailable_database(client, monkeypatch):
    def fail(*args, **kwargs):
        raise OperationalError

    monkeypatch.setattr("config.urls.active", fail)
    assert client.get("/api/v1/health/live").status_code == 200
    assert client.get("/api/v1/health/ready").status_code == 503


def test_paginated_private_lists(author):
    a = author
    ids = [a.call("POST", a.b + "/facts", {"body": str(i)})["id"] for i in range(3)]
    page = a.call("GET", a.b + "/facts?limit=2")
    assert page["next_cursor"] == 2
    tail = a.call("GET", a.b + "/facts?cursor=2&limit=2")
    assert tail["next_cursor"] is None and set(ids) == {
        item["id"] for item in page["items"] + tail["items"]
    }
    a.call("GET", a.b + "/facts?limit=0", status=422)


def finalize(a, c):
    d = a.call("GET", c + "/draft")
    a.call("POST", c + "/finalizations", {"revision_id": d["revision_id"]}, etag=d["etag"])
    return d["revision_id"]


def save(a, c, text):
    a.call("PUT", c + "/draft", {"plain_text": text}, etag=a.call("GET", c + "/draft")["etag"])


def test_handoff_and_superseded_sources(author):
    a = author
    save(a, a.c, "丢了钥匙。")
    finalize(a, a.c)
    fid = a.call("POST", a.b + "/facts", {"body": "失物"})["id"]
    h = a.c + "/handoffs"
    note = {"source_refs": [fid], "author_notes": "记得核实", "pending_items": ["下章找回钥匙"]}
    hid = a.call("POST", h, note)["id"]
    assert a.call("POST", h, {})["id"] == hid
    a.call("POST", h + "/" + hid + "/decisions", {"status": "approved"})
    save(a, a.c, "原来没有丢。")
    finalize(a, a.c)
    data = a.call("GET", h + "/" + hid)
    assert data["status"] == "stale" and data["author_notes"] == note["author_notes"]
    assert (
        list(m.Fact.objects.values_list("body", flat=True)) == ["失物"]
        and not m.Task.objects.exists()
    )


def test_two_books_thirty_chapters_and_net(model, monkeypatch):
    a = model
    save(a, a.c, "字" * 800)
    a.payload["base_revision_id"] = a.call("GET", a.c + "/draft")["revision_id"]
    monkeypatch.setattr(provider, "complete", lambda *args: ("文" * 500, {}))
    t = a.call("POST", a.b + "/tasks", a.payload | {"candidate_count": 2}, 202)
    tick()
    options = a.call("GET", a.b + "/tasks/" + t["id"])["candidates"]
    d = a.call("GET", a.c + "/draft")
    applied = a.call(
        "POST",
        a.b + "/suggestions/" + options[1]["id"] + "/apply",
        {"start": 0, "end": 300},
        etag=d["etag"],
    )
    save(a, a.c, applied["plain_text"][:-150])
    for i in range(30):
        c = (
            a.c
            if i == 0
            else a.b
            + "/chapters/"
            + a.call("POST", a.b + "/chapters", {"title": str(i)}, 201)["id"]
        )
        rid = finalize(a, c)
        if i < 4:
            a.call("POST", c + "/releases", {"revision_id": rid, "channel": "手动"})
    a.call("PUT", a.p + "/goals", {"metric": "chapters", "period": "daily", "target": 2})
    info = a.call("GET", a.p + "/statistics")
    assert info["net"] == 950 and info["writing_delta"] == {
        "manual": 800,
        "ai": 300,
        "removed": 150,
    }
    assert info["release"]["inventory"] == 26 and info["release"]["inventory_days"] == 13
    assert info["model_usage"]["calls"] == 2
    other = Author("stranger").book()
    other.call("GET", a.p + "/statistics", status=404)
    assert other.call("GET", other.p + "/statistics")["net"] == 0


def test_cancel_during_write_and_unauthorized_stream(model, monkeypatch):
    a = model
    t = a.call("POST", a.b + "/tasks", a.payload, 202)
    url = a.b + "/tasks/" + t["id"]
    Author("unrelated").call("GET", url + "/events", status=404)

    def delayed(c, p, prompt, delta):
        delta("未完成")
        a.call("POST", url + "/actions", {"action": "cancel", "expected_generation": 1})
        return "迟到的结果", {}

    monkeypatch.setattr(provider, "complete", delayed)
    tick()
    assert a.call("GET", url)["status"] == "cancelled" and not m.Suggestion.objects.exists()
    assert m.ModelCall.objects.count() == 1 and not tick()


def test_two_chapter_conflict_and_classification(author):
    a = author
    second = a.call("POST", a.b + "/chapters", {"title": "续"}, 201)["id"]
    c = a.b + "/chapters/" + second
    for path in [a.c, c]:
        save(a, path, "夜色")
    op = a.b + "/chapter-operations"
    pk = [a.ch, second]
    preview = a.call(
        "POST",
        op + "/preview",
        {"kind": "replace", "chapter_ids": pk, "find": "夜", "replacement": "月"},
    )
    save(a, c, "新的夜色")
    a.call("POST", op + "/" + preview["id"] + "/commit", {"preview": preview["preview"]}, 409)
    assert a.call("GET", a.c + "/draft")["plain_text"] == "夜色"
    preview = a.call(
        "POST", op + "/preview", {"kind": "classify", "chapter_ids": pk, "chapter_kind": "extra"}
    )
    result = a.call("POST", op + "/" + preview["id"] + "/commit", {"preview": preview["preview"]})
    assert m.Chapter.objects.filter(chapter_kind="extra").count() == 2
    a.call("POST", op + "/" + result["operation_id"] + "/undo", {})
    assert m.Chapter.objects.filter(chapter_kind="body").count() == 2


def test_locked_author_selection(model):
    a = model
    save(a, a.c, "序章。")
    d = a.call("GET", a.c + "/draft")
    url = a.c + "/protected-ranges"
    a.call(
        "POST",
        url,
        {
            "revision_id": d["revision_id"],
            "paragraph_id": d["content_json"][0]["id"],
            "range_start": 0,
            "range_end": 2,
        },
        etag=d["etag"],
    )
    a.call("PUT", a.c + "/draft", {"plain_text": "被改。"}, 409, etag=d["etag"])
    a.call("POST", a.b + "/tasks", a.payload | {"base_revision_id": d["revision_id"]}, 202)
    tick()
    path = a.b + "/suggestions/" + str(m.Suggestion.objects.get().id) + "/apply"
    a.call("POST", path, {"mode": "replace"}, 409, etag=d["etag"])
    d = a.call("POST", path, {}, etag=d["etag"])
    lock = a.call("GET", url)["items"][0]
    assert lock["revision_id"] == d["revision_id"]
    a.call("DELETE", url + "/" + lock["id"], etag=d["etag"])
    save(a, a.c, "解锁后可改。")


def test_plot_timeline_and_manual_evidence(author):
    a = author
    save(a, a.c, "北斗在天。")
    rid = finalize(a, a.c)
    src = {
        "revision_id": rid,
        "chapter_id": a.ch,
        "paragraph_id": a.call("GET", a.c + "/draft")["content_json"][0]["id"],
        "quote": "北斗",
    }
    fact = a.call("POST", a.b + "/facts", {"body": "星象", "source": src})
    assert a.call("GET", a.b + "/facts/" + fact["id"] + "/sources")["items"][0]["quote"] == "北斗"
    a.call("POST", a.b + "/facts", {"body": "错误", "source": src | {"quote": "虚构"}}, 422)
    outline = a.call("POST", a.b + "/outlines", {"title": "星象", "chapter_id": a.ch})
    plot = a.call("POST", a.b + "/plotlines", {"title": "归途"})
    links = a.b + "/plotlines/" + plot["id"] + "/outlines"
    a.call("POST", links, {"outline_id": outline["id"]})
    assert a.call("GET", links)["items"][0]["title"] == "星象"
    hint = a.call("POST", a.b + "/foreshadows", {"title": "辨认方向"})
    url = a.b + "/foreshadows/" + hint["id"] + "/events"
    for action in ["plant", "reinforce", "defer", "resolve"]:
        a.call("POST", url, {"chapter_id": a.ch, "revision_id": rid, "action": action})
    assert a.call("GET", url)["items"][-1]["current"]
    save(a, a.c, "风雪。")
    finalize(a, a.c)
    assert not a.call("GET", url)["items"][-1]["current"]
    assert m.Fact.objects.get().status == "stale"


def test_skill_tryout_and_candidate_rejection(model):
    a = model
    skill = a.call("POST", "/skills", {"title": "写景", "definition": {"text": "使用声音表现距离"}})
    body = {
        "project_id": a.p.split("/")[-1],
        "branch_id": a.b.split("/")[-1],
        "model_profile_id": a.profile,
        "sample": "听见潮声。",
    }
    job = a.call("POST", "/skills/" + skill["id"] + "/test", body, 202)
    tick()
    assert "使用声音表现距离" in a.calls[0] and not m.Suggestion.objects.exists()
    assert a.call("GET", a.b + "/tasks/" + job["task_id"])["debug_output"] == "候选"
    job = a.call("POST", a.b + "/tasks", a.payload, 202)
    tick()
    assert a.call("GET", a.b + "/tasks?kind=write")["items"][0]["id"] == job["id"]
    path = a.b + "/suggestions/" + str(m.Suggestion.objects.get().id)
    a.call("POST", path + "/reject", {})
    a.call("POST", path + "/apply", {}, 409, etag=a.call("GET", a.c + "/draft")["etag"])
    assert m.Revision.objects.count() == 1


def test_old_v2_package(author):
    import json

    from common.db import actor, digest, encode
    from domains.archive import V2_BOOK, install, pack, verify

    with actor(author.id):
        data = json.loads(pack(author.id))
        data.pop("libraries")
        data.pop("checksum")
        data["version"] = 2
        for book in data["books"]:
            book.pop("source_id")
            book["records"] = {
                model._meta.db_table: book["records"][model._meta.db_table] for model in V2_BOOK
            }
        resolved = verify(encode(data | {"checksum": digest(data)}))
        assert len(install(author.id, resolved)["projects"]) == 1
        assert m.Project.objects.count() == 2


def test_million_character_import_search_and_export(author):
    from django.core.files.uploadedfile import SimpleUploadedFile

    a = author
    book = a.call("POST", "/projects", {"title": "百万字合成稿"}, 201)
    path = "/projects/" + book["id"]
    b = path + "/branches/" + book["main_branch_id"]
    text = "潮水涌上石阶。" * 1428 + "雾灯照夜"
    assert len(text) == 10000
    raw = chr(10).join(f"# 合成稿{i}{chr(10)}{text}" for i in range(100)).encode()
    p = a.call(
        "POST",
        path + "/imports/preview",
        {"file": SimpleUploadedFile("million.md", raw)},
        upload=True,
    )
    committed = a.call(
        "POST", path + "/imports/" + p["id"] + "/commit", {"chapters": p["chapters"]}
    )
    assert len(committed["chapter_ids"]) == 100 and not m.Task.objects.exists()
    assert a.call("GET", path + "/statistics")["draft_words"] == 1000000
    assert len(a.call("GET", b + "/search?q=雾灯照夜&cursor=75")["items"]) == 25
    matches = a.call("POST", b + "/search/results", {"q": "雾灯照夜", "cursor": 95, "limit": 10})
    assert matches["counts"]["text"] == 100 and matches["next_cursor"] is None
    assert [x["id"] for x in matches["items"]] == committed["chapter_ids"][95:]
    assert all(x["start"] == 9996 and len(x["before"]) == 49 for x in matches["items"])
    out = a.call("POST", path + "/exports", {"format": "markdown"})
    assert a.client.get("/api/v1/files/" + out["file_id"]).content == raw


def test_handoff_history_and_guarded_edit(author):
    a = author
    other = Author("other")
    path = a.c + "/handoffs"
    assert not a.call("GET", path)["items"] and not m.ChapterHandoff.objects.exists()
    other.call("GET", path, status=404)
    save(a, a.c, "海上有灯。")
    rev = finalize(a, a.c)
    para = a.call("GET", a.c + "/draft")["content_json"][0]
    fid = a.call(
        "POST",
        a.b + "/facts",
        {
            "body": "灯亮了",
            "source": {
                "chapter_id": a.ch,
                "revision_id": rev,
                "paragraph_id": para["id"],
                "quote": "有灯",
            },
        },
    )["id"]
    a.call("POST", a.b + "/facts", {"body": "随笔"})
    facts = a.b + "/facts?source_revision_id=" + rev
    assert [r["id"] for r in a.call("GET", facts)["items"]] == [fid]
    data = {"revision_id": rev, "lock_version": 0, "author_notes": "下章找灯", "source_refs": [fid]}
    h = a.call("POST", path, data)
    a.call("POST", path, data, 409)
    h = a.call("POST", path, data | {"lock_version": h["lock_version"], "summary": "海面亮了"})
    decision = path + "/" + h["id"] + "/decisions"
    a.call("POST", decision, {"status": "approved", "lock_version": h["lock_version"] - 1}, 409)
    a.call("POST", decision, {"status": "approved", "lock_version": h["lock_version"]})
    save(a, a.c, "海面漆黑。")
    finalize(a, a.c)
    a.call("POST", path, data, 409)
    a.call("POST", decision, {"status": "approved"}, 409)
    history = a.call("GET", path)["items"]
    assert (
        len(history) == 1
        and history[0]["status"] == "stale"
        and history[0]["author_notes"] == "下章找灯"
    )
    assert not a.call("GET", facts + "&status=accepted")["items"] and not m.Task.objects.exists()


def test_character_knowledge_readback(author):
    a = author
    world = a.call("POST", a.b + "/worlds", {"name": "岛"})
    ty = a.call(
        "POST", a.b + "/entity-types", {"world_id": world["id"], "name": "人物", "schema_json": {}}
    )
    e = a.call(
        "POST", a.b + "/entities", {"world_id": world["id"], "type_id": ty["id"], "name": "林帆"}
    )
    fid = a.call("POST", a.b + "/facts", {"body": "渡船停靠"})["id"]
    path = a.b + "/entities/" + e["id"] + "/knowledge"
    row = a.call("POST", path, {"fact_id": fid, "learned_at": a.ch, "belief": "suspected"})
    assert a.call("GET", path)["items"] == [row]
    Author("other").call("GET", path, status=404)
    a.call("POST", a.b + "/facts/" + fid + "/revoke", {})
    assert not a.call("GET", path)["items"]


def test_release_history_and_added_chapter(author):
    a = author
    rev = finalize(a, a.c)
    queue = a.b + "/release-queue"
    path = a.b + "/releases"
    q = a.call("GET", queue)
    assert q["finalized_ids"] == [a.ch]
    a.call("PUT", queue, {"chapter_ids": [a.ch, None]}, etag=q["etag"])
    new = a.call("POST", a.b + "/chapters", {"title": "二"}, 201)["id"]
    assert a.call("GET", queue)["chapter_ids"] == [a.ch, None, new]
    a.call("PUT", queue, {"chapter_ids": [a.ch, new]}, etag=q["etag"], status=412)
    a.call("POST", a.c + "/releases", {"revision_id": rev, "channel": "手动", "note": "当晚"})
    record = a.call("GET", path)["items"][0]
    assert (
        record["revision_id"] == rev and record["chapter_id"] == a.ch and record["note"] == "当晚"
    )
    Author("other").call("GET", path, status=404)
    assert a.call("GET", queue)["blocked_reason"] == "missing_chapter"


def test_personal_notifications_and_idempotent_read(model):
    a = model
    task = a.call("POST", a.b + "/tasks", a.payload, 202)
    tick()
    path = "/me/notifications"
    row = a.call("GET", path)["items"][0]
    assert (
        row["task_id"] == task["id"] and row["event_kind"] == "completed" and row["kind"] == "write"
    )
    assert row["chapter_id"] == a.ch and not row["read_at"]
    other = Author("other")
    read = path + "/" + row["id"] + "/read"
    other.call("POST", read, {}, 404)
    assert not other.call("GET", path)["items"]
    first = a.call("POST", read, {})
    assert first["read_at"] and a.call("POST", read, {}) == first
    assert a.call("GET", path)["items"][0]["read_at"] == first["read_at"]


def test_task_answer_rechecks_evidence(author):
    a = author
    save(a, a.c, "海上有灯。")
    finalize(a, a.c)
    answer = a.call("POST", a.b + "/questions", {"question": "灯", "through_chapter_id": a.ch})
    url = a.b + "/tasks/" + answer["task_id"] + "/answer"
    via_task = a.call("GET", url)
    assert (
        via_task == answer
        and via_task["through_chapter_id"] == a.ch
        and via_task["viewpoint_id"] is None
    )
    Author("other").call("GET", url, status=404)
    save(a, a.c, "漆黑。")
    finalize(a, a.c)
    a.call("GET", url, status=409)


def test_detach_plotline_keeps_locked_outline_and_new_link(author):
    a = author
    other = Author("sailor").book()
    path = a.b + "/plotlines"
    outline = a.call("POST", a.b + "/outlines", {"title": "泊船", "locked": True})
    payload = {"outline_id": outline["id"]}
    first, second = [
        path + "/" + a.call("POST", path, {"title": t})["id"] + "/outlines" for t in ("船", "风")
    ]
    link = a.call("POST", first, payload)
    assert a.call("POST", first, payload) == link
    a.call("POST", second, payload)
    assert a.call("GET", first)["items"] == [outline | {"link_id": link["id"]}]
    old = first + "/" + link["id"]
    other.call("DELETE", old, status=404)
    a.call("DELETE", second + "/" + link["id"], status=404)
    assert a.call("DELETE", old)["ok"]
    assert not a.call("GET", first)["items"]
    assert a.call("GET", second)["items"][0]["id"] == outline["id"]
    current = a.call("POST", first, payload)
    assert current["id"] != link["id"]
    a.call("DELETE", old, status=404)
    assert a.call("GET", first)["items"][0]["link_id"] == current["id"]
    assert a.call("GET", a.b + "/outlines")["items"] == [outline]


@pytest.mark.parametrize("kind", ["outlines", "plotlines", "foreshadows"])
def test_story_edits_check_version_seen_by_author(author, kind):
    a = author
    url = a.b + "/" + kind
    first = a.call("POST", url, {"title": "初稿"})
    item = url + "/" + first["id"]
    payload = {"title": "新标题", "lock_version": first["lock_version"]}
    changed = a.call("PATCH", item, payload)
    assert changed["title"] == "新标题"
    error = a.call("PATCH", item, payload | {"title": "旧窗口"}, 409)
    assert error["code"] == "version_conflict"
    assert a.call("GET", url)["items"] == [changed]
    assert a.call("PATCH", item, {"title": "旧客户端"})["title"] == "旧客户端"


def test_statistics_review_and_release_include_only_current_sources(model):
    a = model
    a.call("POST", a.b + "/tasks", a.payload, 202)
    tick()
    path = a.p + "/statistics"
    state = a.call("GET", path)
    assert state["review_chapters"] == state["draft_chapters"] == 1
    assert state["inventory_words"] == 0
    save(a, a.c, "船到港。")
    rid = finalize(a, a.c)
    state = a.call("GET", path)
    assert state["review_chapters"] == state["draft_chapters"] == 0
    assert state["inventory_words"] == 4
    save(a, a.c, "船刚到港。")
    state = a.call("GET", path)
    assert (
        state["inventory_words"] == 4 and state["draft_words"] == 5 and state["draft_chapters"] == 1
    )
    a.call("POST", a.c + "/releases", {"revision_id": rid, "channel": "手记"})
    assert a.call("GET", path)["inventory_words"] == 0
