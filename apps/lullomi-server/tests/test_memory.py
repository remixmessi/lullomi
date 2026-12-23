import json

from adapters import provider
from domains import models as m
from worker.engine import tick


def test_memory(model, monkeypatch):
    a = model
    for title, text in [("船", "何家船沉没了"), ("信", "周十拿走了钥匙")]:
        c = a.b + "/chapters/" + a.call("POST", a.b + "/chapters", {"title": title}, 201)["id"]
        d = a.call("GET", c + "/draft")
        d = a.call("PUT", c + "/draft", {"plain_text": text}, etag=d["etag"])
        a.call("POST", c + "/finalizations", {"revision_id": d["revision_id"]}, etag=d["etag"])
    ids = [
        str(x.chapter_id)
        for x in m.ChapterHead.objects.exclude(final_id=None).order_by("created_at")
    ]

    def answer(c, p, prompt, delta):
        a.calls.append(prompt)
        return json.dumps(
            [{"quote": "何家船", "body": "何家船沉没了"}] if "何家船" in prompt else []
        ), {}

    monkeypatch.setattr(provider, "complete", answer)
    body = {"scope": "selected", "chapter_ids": ids[:1], "model_profile_id": a.profile}
    a.call("POST", a.b + "/analysis", body, 202)
    tick()
    assert m.Fact.objects.get().status == "pending"
    info = a.call(
        "POST", a.b + "/analysis/preview", {"scope": "all", "model_profile_id": a.profile}
    )
    assert info["reused"] == 1
    a.call("POST", a.b + "/analysis", {"scope": "all", "model_profile_id": a.profile}, 202)
    tick()
    assert len(a.calls) == 2
    q = {"question": "钥匙", "through_chapter_id": ids[0]}
    assert a.call("POST", a.b + "/questions", q)["unknown"]
    assert (
        a.call("POST", a.b + "/questions", q | {"through_chapter_id": ids[1]})["evidence"][0][
            "quote"
        ]
        == "钥匙"
    )
    c = a.b + "/chapters/" + ids[0]
    d = a.call("GET", c + "/draft")
    d = a.call("PUT", c + "/draft", {"plain_text": "换版"}, etag=d["etag"])
    a.call("POST", c + "/finalizations", {"revision_id": d["revision_id"]}, etag=d["etag"])
    assert m.Fact.objects.get().status == "stale"


def test_extraction_and_knowledge(model, monkeypatch):
    a = model
    w = a.call("POST", a.b + "/worlds", {"name": "雾港"})
    ty = a.call(
        "POST", a.b + "/entity-types", {"world_id": w["id"], "name": "人物", "schema_json": {}}
    )
    e = a.call("POST", a.b + "/entities", {"world_id": w["id"], "type_id": ty["id"], "name": "甲"})
    a.call(
        "PUT",
        a.p + "/memory-policy",
        {"mode": "automatic", "extract_after_final": True, "model_profile_id": a.profile},
    )
    d = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "雾散。秘密。"}, etag=d["etag"])
    for _ in range(2):
        ret = a.call(
            "POST", a.c + "/finalizations", {"revision_id": d["revision_id"]}, etag=d["etag"]
        )
        assert ret["extraction_task_id"]
    assert m.Task.objects.count() == 1
    monkeypatch.setattr(
        provider,
        "complete",
        lambda *args: (
            json.dumps(
                [
                    {"body": text, "quote": text, "importance": kind, "conflict": False}
                    for text, kind in [("雾散", "ordinary"), ("秘密", "major")]
                ]
            ),
            {},
        ),
    )
    tick()
    assert m.Fact.objects.get(body="秘密").status == "pending"
    fact = m.Fact.objects.get(status="accepted")
    q = {"through_chapter_id": a.ch, "viewpoint_id": e["id"], "question": "雾散"}
    assert a.call("POST", a.b + "/questions", q)["unknown"]
    a.call(
        "POST",
        a.b + "/entities/" + e["id"] + "/knowledge",
        {"fact_id": str(fact.id), "learned_at": a.ch},
    )
    ans = a.call("POST", a.b + "/questions", q)
    assert not ans["unknown"]
    a.call("POST", a.b + "/questions/" + ans["id"] + "/notes", {"title": "线索"})
    assert a.call("POST", a.b + "/questions", q | {"question": "秘密"})["unknown"]
    a.call("POST", a.b + "/facts/" + str(fact.id) + "/revoke", {})
    a.call("GET", a.b + "/questions/" + ans["id"], status=409)


def test_100_chapters(model, monkeypatch):
    from common.db import actor
    from domains import services as s

    a = model
    with actor(a.id):
        b = m.Branch.objects.get()
        s.save(b, m.ChapterHead.objects.get(), "第一章")
        for i in range(2, 101):
            s.create_chapter(b, str(i), text=f"第{i}章")
    ids = list(
        map(
            str,
            m.Chapter.objects.filter(sort_key__in=[1, 3, 10])
            .order_by("sort_key")
            .values_list("id", flat=True),
        )
    )

    def complete(c, p, prompt, delta):
        a.calls.append(prompt)
        return "[]", {}

    monkeypatch.setattr(provider, "complete", complete)
    a.call(
        "POST",
        a.b + "/tasks",
        {
            "kind": "analyze_history",
            "scope": "selected",
            "chapter_ids": ids,
            "model_profile_id": a.profile,
        },
        202,
    )
    tick()
    assert len(a.calls) == 3
    info = a.call("POST", a.b + "/analysis", {"scope": "all", "model_profile_id": a.profile}, 202)
    assert info["reused"] == 3
    tick()
    assert len(a.calls) == 100 and m.AnalysisItem.objects.filter(status="completed").count() == 100


def test_analysis_confirmed_scope_and_replay(model):
    a = model
    path = a.b + "/analysis"
    body = {"scope": "all", "model_profile_id": a.profile}
    preview = a.call("POST", path + "/preview", body)
    a.call("POST", a.b + "/chapters", {"title": "新章"}, 201)
    stale = body | {"preview_hash": preview["preview_hash"]}
    assert a.call("POST", path, stale, 409)["code"] == "stale_preview"
    assert not m.Task.objects.exists()
    checked = body | {"preview_hash": a.call("POST", path + "/preview", body)["preview_hash"]}
    first = a.call("POST", path, checked, 202, key="preview")
    a.call("POST", a.b + "/chapters", {"title": "尾声"}, 201)
    assert a.call("POST", path, checked, 202, key="preview") == first
    assert m.Task.objects.count() == 1 and m.AnalysisItem.objects.count() == 2


def test_analysis_progress_distinguishes_missing_quotes_and_stale_versions(model, monkeypatch):
    from tests.conftest import Author

    a = model
    d = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "灯塔亮了。"}, etag=d["etag"])
    version = m.Revision.objects.get(pk=d["revision_id"]).seq
    results = [
        {"body": "灯塔亮了", "quote": "灯塔亮了"},
        {"body": "陌生人", "quote": "未出现的引文"},
    ]
    monkeypatch.setattr(provider, "complete", lambda *args: (json.dumps(results), {}))
    plan = {"scope": "all", "model_profile_id": a.profile}

    def start():
        task = a.call("POST", a.b + "/analysis", plan, 202)
        return a.b + "/tasks/" + task["task_id"] + "/items"

    path = start()
    assert a.call("GET", path)["items"][0]["proposal_count"] is None
    assert tick()
    row = a.call("GET", path)["items"][0]
    assert row["revision_seq"] == version
    assert row["proposal_count"] == 2 and row["missing_evidence_count"] == 1
    assert "陌生人" not in str(row) and "未出现" not in str(row)
    assert m.Fact.objects.filter(status="pending").count() == 2
    other = Author("reader")
    other.call("GET", path, status=404)
    reused = start()
    assert tick()
    again = a.call("GET", reused)["items"][0]
    assert again["status"] == "reused" and again["missing_evidence_count"] == 1
    assert m.Fact.objects.count() == 2
    a.call("PUT", a.c + "/draft", {"plain_text": "天亮了。"}, etag=d["etag"])
    for url in (path, reused):
        stale = a.call("GET", url)["items"][0]
        assert stale["status"] == "stale" and stale["proposal_count"] is None


def test_analysis_progress_unknown_legacy_count_is_not_zero(model, monkeypatch):
    from common.db import actor, change

    a = model
    d = a.call("GET", a.c + "/draft")
    a.call("PUT", a.c + "/draft", {"plain_text": "风停了。"}, etag=d["etag"])
    monkeypatch.setattr(provider, "complete", lambda *args: ("[]", {}))
    task = a.call("POST", a.b + "/analysis", {"scope": "all", "model_profile_id": a.profile}, 202)
    assert tick()
    url = a.b + "/tasks/" + task["task_id"] + "/items"
    row = a.call("GET", url)["items"][0]
    assert row["proposal_count"] == row["missing_evidence_count"] == 0
    record = m.DerivedRecord.objects.get(kind="analysis_chapter")
    del record.payload["missing_evidence_count"]
    with actor(a.id):
        change(record, payload=record.payload)
    legacy = a.call("GET", url)["items"][0]
    assert legacy["proposal_count"] == 0 and legacy["missing_evidence_count"] is None
