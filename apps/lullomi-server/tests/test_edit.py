from uuid import uuid4


def test_edit(author):
    a = author
    d = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "江边潮水。"}, etag=d["etag"])
    a.call(
        "POST",
        a.c + "/annotations",
        {
            "revision_id": d["revision_id"],
            "paragraph_id": d["content_json"][0]["id"],
            "range_start": 0,
            "range_end": 2,
        },
    )
    u = a.b + "/chapter-operations"
    body = {"kind": "replace", "chapter_ids": [a.ch], "find": "潮水", "replacement": "灯火"}
    preview = a.call("POST", u + "/preview", body)
    op = a.call("POST", u + "/" + preview["id"] + "/commit", {"preview": preview["preview"]})
    assert a.call("GET", a.c + "/draft")["plain_text"] == "江边灯火。"
    a.call("POST", u + "/" + preview["id"] + "/commit", {"preview": preview["preview"]}, 409)
    assert a.call("GET", a.c + "/annotations")["items"][0]["status"] == "located"
    a.call("POST", u + "/" + op["operation_id"] + "/undo", {})
    assert a.call("GET", a.c + "/draft")["plain_text"] == "江边潮水。"
    body = {"client_chapter_id": str(uuid4()), "title": "灯塔"}
    assert a.call("POST", a.b + "/chapters", body, 201) == a.call(
        "POST", a.b + "/chapters", body, 201
    )


def test_snapshots_and_directory(author):
    a = author
    device = a.call("GET", "/me/devices")["items"][0]["id"]
    a.call("PUT", a.b + "/workspace", {"layout_key": "focus", "state_json": {"tabs": [a.ch]}})
    assert a.call("GET", a.b + "/workspace")["layout_key"] == "focus"
    old = a.call("GET", a.c + "/draft")
    sn = a.call("POST", a.b + "/snapshots", {})
    url = a.b + "/snapshots/" + sn["id"]
    preview = a.call("POST", url + "/preview", {})
    d = a.call("PUT", a.c + "/draft", {"plain_text": "新的文字"}, etag=old["etag"])
    assert a.call("GET", a.c + "/revisions/" + old["revision_id"] + "/diff")["changes"]
    a.call("POST", url + "/restore", {"preview": preview["preview"]}, 409)
    assert a.call("GET", a.c + "/draft") == d
    preview = a.call("POST", url + "/preview", {})
    a.call("POST", url + "/restore", {"preview": preview["preview"]})
    assert not a.call("GET", a.c + "/draft")["plain_text"]
    for operation in ("delete", "restore", "enable"):
        v = a.call("GET", a.b + "/chapters")["order_version"]
        a.call(
            "DELETE" if operation == "delete" else "POST",
            a.c + ("" if operation == "delete" else "/" + operation),
            etag=f'"{v}"',
        )
        a.call("GET", a.c + "/draft", status=200 if operation == "enable" else 404)
    a.call("POST", "/me/devices/" + device + "/revoke", {})
    a.call("GET", "/me", status=401)


def test_restore_story(author):
    a = author
    fact = a.call("POST", a.b + "/facts", {"body": "原始手记"})
    outline = a.call("POST", a.b + "/outlines", {"title": "原章纲"})
    sn = a.call("POST", a.b + "/snapshots", {})
    u = a.b + "/snapshots/" + sn["id"]
    a.call("PATCH", a.b + "/outlines/" + outline["id"], {"title": "新计划"})
    a.call(
        "POST",
        a.b + "/facts/decisions",
        {"fact_id": fact["id"], "status": "accepted", "body": "修改手记"},
    )
    data = a.call("POST", u + "/preview", {})
    a.call("POST", a.b + "/facts", {"body": "新增"})
    a.call("POST", u + "/restore", {"preview": data["preview"]}, 409)
    data = a.call("POST", u + "/preview", {})
    a.call("POST", u + "/restore", {"preview": data["preview"]})
    assert [x["body"] for x in a.call("GET", a.b + "/facts")["items"]] == ["原始手记"]
    assert a.call("GET", a.b + "/outlines")["items"][0]["title"] == "原章纲"


def test_annotation_ambiguity_and_rebind(author):
    a = author

    def write(text):
        return a.call(
            "PUT", a.c + "/draft", {"plain_text": text}, etag=a.call("GET", a.c + "/draft")["etag"]
        )

    def anchor(d, index):
        return {
            "revision_id": d["revision_id"],
            "paragraph_id": d["content_json"][index]["id"],
            "range_start": 0,
            "range_end": 2,
        }

    initial = write("一\n二\n三\n归航之后")
    url = a.c + "/annotations"
    for kind in ("comment", "bookmark"):
        a.call("POST", url, anchor(initial, 3) | {"body": "不可导出", "kind": kind})
    for text, status in [
        ("首\n一\n二\n三\n归航之后", "located"),
        ("首\n一\n二\n三\n归航\n之后", "located"),
        ("之后", "unresolved"),
        ("归航\n归航", "unresolved"),
    ]:
        d = write(text)
        rows = a.call("GET", url)["items"]
        assert len(rows) == 2 and all(
            r["status"] == status and r["revision_id"] == initial["revision_id"] for r in rows
        )
    for x in rows:
        u = url + "/" + x["id"]
        a.call("PATCH", u, anchor(initial, 3), 409)
        bound = a.call("PATCH", u, anchor(d, 1))
        assert bound["current_anchor"] == anchor(d, 1) and bound["status"] == "located"
    file = a.call("POST", a.p + "/exports", {"format": "txt"})["file_id"]
    assert "不可导出" not in a.client.get("/api/v1/files/" + file).content.decode()


def test_directory_operations(author):
    a = author

    def op(kind, ids, **kwargs):
        base = a.b + "/chapter-operations"
        p = a.call("POST", base + "/preview", {"kind": kind, "chapter_ids": ids, **kwargs})
        return a.call("POST", base + "/" + p["id"] + "/commit", {"preview": p["preview"]})[
            "operation_id"
        ]

    def listing():
        return a.call("GET", a.b + "/chapters")["items"]

    def text(pk):
        return a.call("GET", a.b + "/chapters/" + pk + "/draft")["plain_text"]

    vols = [a.call("POST", a.b + "/volumes", {"title": str(i)}, 201)["id"] for i in (1, 2)]
    a.call(
        "PUT",
        a.c + "/draft",
        {"plain_text": "一二三四"},
        etag=a.call("GET", a.c + "/draft")["etag"],
    )
    tail = a.call("POST", a.b + "/chapters", {"title": "尾声"}, 201)["id"]
    op("move", [a.ch], volume_id=vols[0])
    op("split", [a.ch], offset=2, title="下半")
    part = listing()[1]["id"]
    assert text(part) == "三四" and text(a.ch) == "一二" and listing()[-1]["id"] == tail
    op("move", [part], volume_id=vols[1])
    op("rename", [a.ch, part], title="港口{n}")
    op("reorder", [tail, part])
    assert [x["id"] for x in listing()] == [a.ch, tail, part]
    assert [x["sort_key"] for x in listing()] == [1, 2, 3]
    assert listing()[-1]["volume_id"] == vols[1] and listing()[-1]["title"] == "港口2"
    merged = op("merge", [a.ch, part])
    assert text(a.ch) == "一二\n三四" and len(listing()) == 2
    a.call("POST", a.b + "/chapter-operations/" + merged + "/undo", {})
    assert text(a.ch) == "一二" and text(part) == "三四"


def test_rebound_anchor_follows_new_quote(author):
    a = author
    url = a.c + "/draft"

    def write(text):
        return a.call("PUT", url, {"plain_text": text}, etag=a.call("GET", url)["etag"])

    def location(d):
        return {
            "paragraph_id": d["content_json"][0]["id"],
            "revision_id": d["revision_id"],
            "range_start": 0,
            "range_end": 2,
        }

    initial = write("旧港")
    marks = a.c + "/annotations"
    mark = a.call("POST", marks, location(initial))
    a.call("PATCH", marks + "/" + mark["id"], location(write("新城")))
    write("潮来新城。")
    row = a.call("GET", marks)["items"][0]
    assert row["revision_id"] == initial["revision_id"] and row["status"] == "located"
    assert row["current_anchor"]["range_start"] == 2


def test_operation_history_and_input_version(author):
    from tests.conftest import Author

    a = author
    url = a.b + "/chapter-operations"
    d = a.call("GET", a.c + "/draft")
    order = a.call("GET", a.b + "/chapters")["order_version"]
    body = {
        "kind": "rename",
        "title": "初航",
        "chapter_ids": [a.ch],
        "order_version": order,
        "etags": {a.ch: d["etag"]},
    }
    a.call("POST", url + "/preview", body | {"order_version": order + 1}, 409)
    saved = a.call("PUT", a.c + "/draft", {"plain_text": "起航"}, etag=d["etag"])
    a.call("POST", url + "/preview", body, 409)
    body["etags"][a.ch] = saved["etag"]
    p = a.call("POST", url + "/preview", body)
    a.call("POST", url + "/" + p["id"] + "/commit", {"preview": p["preview"]})
    row = a.call("GET", url)["items"][0]
    assert row["affected_ids"] == [a.ch] and row["id"] == p["id"]
    Author("other_author").call("GET", url, status=404)
    a.call("POST", url + "/" + p["id"] + "/undo", {})
    assert a.call("GET", url + "?limit=1")["items"][0]["inverse_of"] == p["id"]


def test_snapshot_preview_final_title_and_revoked_fact(author):
    from tests.conftest import Author
    from tests.test_acceptance import finalize, save

    a = author
    save(a, a.c, "第一阵风。")
    f = a.call("POST", a.b + "/facts", {"body": "东风"})
    snapshot = a.call("POST", a.b + "/snapshots", {})
    url = a.b + "/snapshots/" + snapshot["id"]
    Author("elsewhere").call("POST", url + "/preview", {}, 404)
    first = a.call("POST", url + "/preview", {})
    assert first["changed"] == []
    finalize(a, a.c)
    data = a.call("POST", url + "/preview", {})
    assert data["changed"] == [a.ch]
    assert data["counts"]["finals"] == {"current": 1, "target": 0}
    a.call("POST", url + "/restore", {"preview": first["preview"]}, 409)
    version = a.call("GET", a.b + "/chapters")["order_version"]
    a.call("PATCH", a.c, {"title": "尾声"}, etag=f'"{version}"')
    a.call("POST", a.b + "/facts/" + f["id"] + "/revoke", {})
    a.call("POST", a.b + "/outlines", {"title": "后记"})
    extra = a.call("POST", a.b + "/chapters", {"title": "番外"}, 201)
    data = a.call("POST", url + "/preview", {})
    assert data["directory_changed"] and data["story_changed"]
    assert data["titles"][a.ch] == {"current": "尾声", "target": "序"}
    assert data["removed"] == [extra["id"]]
    assert data["counts"]["outlines"] == {"current": 1, "target": 0}
    assert data["counts"]["accepted"] == {"current": 0, "target": 0}
    assert data["needs_review"] == 1
    result = a.call("POST", url + "/restore", {"preview": data["preview"]}, key="restore-book")
    assert (
        a.call("POST", url + "/restore", {"preview": data["preview"]}, key="restore-book") == result
    )
    assert a.call("GET", a.b + "/facts")["items"][0]["status"] == "pending"
    assert a.call("GET", a.c + "/draft")["final_id"] is None
    undo = a.b + "/snapshots/" + result["before_snapshot_id"]
    diff = a.call("POST", undo + "/preview", {})
    assert diff["restored"] == [extra["id"]]
    assert diff["titles"][extra["id"]] == {"current": None, "target": "番外"}


def test_offline_create_with_initial_draft_and_missing_volume(author):
    a = author
    path = a.b + "/chapters"
    data = {"title": "风向", "initial_text": "晨风。\n潮声。", "client_chapter_id": str(uuid4())}
    a.call("POST", path, data | {"volume_id": str(uuid4())}, 404)
    assert len(a.call("GET", path)["items"]) == 1
    first = a.call("POST", path, data, 201, key="lost")
    assert a.call("POST", path, data, 201, key="lost") == first
    a.call("POST", path, data | {"initial_text": "改写"}, 409, key="lost")
    assert a.call("POST", path, data | {"initial_text": "改写"}, 201) == first
    url = path + "/" + first["id"]
    draft = a.call("GET", url + "/draft")
    assert draft["plain_text"] == data["initial_text"] and not draft["final_id"]
    assert len(a.call("GET", url + "/revisions")["items"]) == 1
    assert len(a.call("GET", path)["items"]) == 2
