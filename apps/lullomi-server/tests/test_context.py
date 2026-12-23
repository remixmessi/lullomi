import json

from adapters import provider
from domains import models as m
from tests.test_acceptance import finalize, save
from tests.test_story import setup_story
from worker.engine import tick


def test_batch_fact_policy_and_atomicity(model, monkeypatch):
    from tests.conftest import Author

    a = model
    save(a, a.c, "日出。风起。灯灭。")
    finalize(a, a.c)
    rows = [
        {"body": word, "quote": word, "importance": "ordinary", "conflict": word == "灯灭"}
        for word in ["日出", "风起", "灯灭"]
    ]
    monkeypatch.setattr(provider, "complete", lambda *args: (json.dumps(rows), {}))
    a.call("POST", a.b + "/analysis", {"scope": "all", "model_profile_id": a.profile}, 202)
    tick()
    route = a.b + "/facts/batch-decisions"
    facts = {f["body"]: f for f in a.call("GET", a.b + "/facts")["items"]}
    assert {k for k, f in facts.items() if f["batch_allowed"]} == {"日出", "风起"}

    def item(name):
        row = facts[name]
        return {"fact_id": row["id"], "lock_version": row["lock_version"]}

    x, y, z = map(item, ["日出", "风起", "灯灭"])
    data = {"status": "accepted", "items": [x, y]}
    missing = a.client.post(
        "/api/v1" + route,
        data,
        content_type="application/json",
        HTTP_X_CSRFTOKEN=a.client.cookies["csrftoken"].value,
    )
    assert missing.status_code == 422 and missing.json()["code"] == "missing_idempotency_key"
    Author("neighbour").call("POST", route, data, 404)
    a.call("POST", route, data | {"items": [x, x]}, 422)
    for bad in [z, y | {"lock_version": y["lock_version"] + 1}]:
        a.call("POST", route, data | {"items": [x, bad]}, 409)
    a.call("PUT", a.p + "/memory-policy", {"mode": "strict"})
    a.call("POST", route, data, 409)
    assert not any(f["batch_allowed"] for f in a.call("GET", a.b + "/facts")["items"])
    assert m.Fact.objects.filter(status="pending").count() == 3
    assert not m.MemoryDecision.objects.exists()
    a.call("PUT", a.p + "/memory-policy", {"mode": "balanced"})
    for status, row in [("accepted", x), ("rejected", y)]:
        body = {"status": status, "items": [row]}
        result = a.call("POST", route, body, key=status)
        assert result == {"count": 1, "status": status}
        assert a.call("POST", route, body, key=status) == result
        a.call("POST", route, body, 409)
    assert m.MemoryDecision.objects.count() == 2
    assert m.Fact.objects.get(body="灯灭").status == "pending"


def test_auto_policy_cannot_approve_inflight_analysis(model, monkeypatch):
    a = model
    save(a, a.c, "落日")
    finalize(a, a.c)
    a.call("POST", a.b + "/analysis", {"scope": "all", "model_profile_id": a.profile}, 202)
    a.call("PUT", a.p + "/memory-policy", {"mode": "automatic"})
    row = {"body": "落日", "quote": "落日", "importance": "ordinary", "conflict": False}
    monkeypatch.setattr(provider, "complete", lambda *args: (json.dumps([row]), {}))
    tick()
    assert m.Fact.objects.get().status == "pending"


def test_rank_clip_and_revalidate(model):
    a = model
    save(a, a.c, "旧灯塔亮起。\n灯塔" + "浪" * 4000 + "\n另一段未选择。")
    finalize(a, a.c)
    second = a.call("POST", a.b + "/chapters", {"title": "第二章"}, 201)["id"]
    c = a.b + "/chapters/" + second
    pk = a.call("POST", "/resources", {"title": "海港", "body": "灯塔灯塔\n" + "灯塔\n" * 25})["id"]
    a.call("PUT", "/resources/" + pk + "/grants", {"project_id": a.p.split("/")[-1]})
    item = a.call("POST", a.b + "/facts", {"body": "必须遵守的约束"})["id"]
    payload = a.payload | {
        "chapter_id": second,
        "base_revision_id": a.call("GET", c + "/draft")["revision_id"],
        "asset_query": "灯塔",
        "asset_ids": [pk],
        "reference_chapter_ids": [a.ch],
        "fact_ids": [item],
        "context_chars": 1200,
    }
    p = a.b + "/context/preview"
    result = a.call("POST", p, payload)
    info = result["context"]
    assert "必须遵守的约束" in str(info) and "另一段未选择" not in str(info)
    assert info["notes"][0]["text"] == "灯塔灯塔" and "旧灯塔亮起" in str(info)
    assert result["truncated"] and result["characters"] <= 1200
    a.call("POST", a.b + "/tasks", payload, 202)
    tick()
    assert json.loads(a.calls[0])["context"] == info and len(a.calls[0]) <= 1200
    a.call("POST", a.b + "/tasks", payload, 202)
    save(a, a.c, "旧灯塔改写。")
    finalize(a, a.c)
    tick()
    assert len(a.calls) == 1 and m.Task.objects.filter(status="stale").exists()
    a.call("POST", p, payload | {"instruction": "必需输入" * 500}, 422)
    a.call(
        "POST",
        p,
        a.payload
        | {
            "base_revision_id": a.call("GET", a.c + "/draft")["revision_id"],
            "reference_chapter_ids": [second],
        },
        422,
    )


def test_source_exclusion_and_character_boundaries(model):
    a = model
    _, e, d = setup_story(a)
    fact = a.call(
        "POST",
        a.b + "/facts",
        {
            "body": "甲负伤",
            "source": {
                "chapter_id": a.ch,
                "revision_id": d["revision_id"],
                "paragraph_id": d["content_json"][0]["id"],
                "quote": "甲负伤",
            },
        },
    )
    src = a.call("GET", a.b + "/facts/" + fact["id"] + "/sources")["items"][0]
    p = a.b + "/context/preview"
    data = a.payload | {"fact_ids": [fact["id"]]}
    for excluded in [src["id"], src["paragraph_id"], src["revision_id"], src["chapter_id"]]:
        assert not a.call("POST", p, data | {"excluded_ids": [excluded]})["context"]["facts"]
    later = a.call("POST", a.b + "/chapters", {"title": "第二章"}, 201)["id"]
    a.call(
        "POST",
        a.b + "/entities/" + e["id"] + "/knowledge",
        {"fact_id": fact["id"], "learned_at": later},
    )
    data.update(viewpoint_id=e["id"], reference_chapter_ids=[a.ch])
    assert "甲负伤" not in str(a.call("POST", p, data)["context"])
    data.update(
        chapter_id=later,
        base_revision_id=a.call("GET", a.b + "/chapters/" + later + "/draft")["revision_id"],
    )
    assert "甲负伤" in str(a.call("POST", p, data)["context"])
    assert "甲负伤" not in str(a.call("POST", p, data | {"excluded_ids": [src["id"]]})["context"])


def test_bounded_question_citations(model, monkeypatch):
    a = model
    save(a, a.c, "开头无关\n" + "白浪" * 35000 + "\n最末的雾灯。")
    finalize(a, a.c)

    def reply(conn, profile, prompt, delta):
        a.calls.append(prompt)
        return json.dumps({"answer": "亮", "quote": "最末的雾灯"}), {}

    monkeypatch.setattr(provider, "complete", reply)
    q = {"question": "雾灯", "through_chapter_id": a.ch, "model_profile_id": a.profile}
    response = a.call("POST", a.b + "/questions", q)
    tick()
    assert "最末的雾灯" in a.calls[0] and len(a.calls[0]) <= 32000
    assert (
        a.call("GET", a.b + "/questions/" + response["id"])["evidence"][0]["quote"] == "最末的雾灯"
    )


def test_analysis_dependency_closure(model, monkeypatch):
    a = model
    save(a, a.c, "海雾。")
    first = finalize(a, a.c)
    ch2 = a.b + "/chapters/" + a.call("POST", a.b + "/chapters", {"title": "二"}, 201)["id"]
    save(a, ch2, "港口。")
    second = finalize(a, ch2)
    data = {"scope": "all", "model_profile_id": a.profile}
    monkeypatch.setattr(provider, "complete", lambda *args: ("[]", {}))
    a.call("POST", a.b + "/analysis", data | {"scope": "selected", "chapter_ids": [a.ch]}, 202)
    tick()
    task = a.call("POST", a.b + "/analysis", data, 202)
    tick()
    url = a.b + "/tasks/" + task["task_id"] + "/coverage"
    result = a.call("GET", url)
    assert result["active"] and result["reused"] == 1 and len(result["items"]) == 2
    coverage = m.DerivedRecord.objects.get(pk=result["id"])
    deps = set(
        map(
            str,
            m.Dependency.objects.filter(derived_id=coverage.id).values_list(
                "source_version", flat=True
            ),
        )
    )
    assert deps == {first, second}
    save(a, a.c, "风停。")
    finalize(a, a.c)
    assert not a.call("GET", url)["active"]
    coverage.refresh_from_db()
    assert coverage.status == "stale"
    assert m.DerivedRecord.objects.filter(
        kind="analysis_chapter", revision_id=second, status="active"
    ).exists()
    assert a.call("POST", a.b + "/analysis/preview", data)["reused"] == 1


def test_fact_review_policies(model, monkeypatch):
    a = model
    for i, mode in enumerate(("strict", "balanced", "automatic")):
        a.call("PUT", a.p + "/memory-policy", {"mode": mode})
        save(a, a.c, f"{i}号灯。海雾。退潮。")
        finalize(a, a.c)
        rows = [
            {
                "body": word,
                "quote": word,
                "importance": "ordinary",
                "confidence": confidence,
                "conflict": conflict,
            }
            for word, confidence, conflict in [
                ("号灯", 1, False),
                ("海雾", 0.5, False),
                ("退潮", 1, True),
            ]
        ]
        monkeypatch.setattr(provider, "complete", lambda *args, rows=rows: (json.dumps(rows), {}))
        a.call("POST", a.b + "/analysis", {"scope": "all", "model_profile_id": a.profile}, 202)
        tick()
        assert m.Fact.objects.filter(status="accepted").count() == (2 if mode == "automatic" else 0)
        assert m.Fact.objects.filter(status="pending", body="退潮").count() == 1


def test_changed_preview_and_finished_candidate(model):
    a = model
    data = a.call("POST", "/resources", {"title": "天文", "body": "雨后见星。"})
    pk = data["id"]
    grant = "/resources/" + pk + "/grants"
    book = a.p.split("/")[-1]
    a.call("PUT", grant, {"project_id": book})
    params = a.payload | {"asset_ids": [pk]}
    preview = a.call("POST", a.b + "/context/preview", params)
    a.call("PATCH", "/resources/" + pk, {"body": "云开。"})
    a.call("POST", a.b + "/tasks", params | {"context_hash": preview["context_hash"]}, 409)
    assert not m.Task.objects.exists()
    job = a.call("POST", a.b + "/tasks", params, 202)
    tick()
    result = a.call("GET", a.b + "/tasks/" + job["id"])["candidates"][0]
    a.call("DELETE", grant + "/" + book)
    a.call("PUT", grant, {"project_id": book})
    d = a.call("GET", a.c + "/draft")
    a.call("POST", a.b + "/suggestions/" + result["id"] + "/apply", {}, 409, etag=d["etag"])
    assert a.call("GET", a.c + "/draft") == d and len(a.calls) == 1


def test_exclusions_apply_to_direct_and_workflow_prompts(model):
    a = model
    save(a, a.c, "可见的潮声\n屏蔽的结局")
    d = a.call("GET", a.c + "/draft")
    hidden = d["content_json"][1]["id"]
    data = a.payload | {"base_revision_id": d["revision_id"], "excluded_ids": [hidden]}
    a.call("POST", a.b + "/tasks", data | {"locked_paragraphs": [hidden]}, 422)
    a.call("POST", a.b + "/tasks", data, 202)
    tick()
    flow = a.call(
        "POST",
        "/workflows",
        {"title": "受限正文", "definition": {"nodes": [{"id": "w", "type": "write_candidate"}]}},
    )
    a.call("POST", a.b + "/tasks", data | {"workflow_version_id": flow["id"]}, 202)
    tick()
    assert len(a.calls) == 2 and all("屏蔽的结局" not in p and "可见的潮声" in p for p in a.calls)
    assert a.call("GET", a.c + "/draft") == d
    a.call("POST", a.b + "/tasks", data | {"kind": "review", "selection": [0, 12]}, 422)


def test_late_analysis_cannot_restore_replaced_final(model, monkeypatch):
    a = model
    save(a, a.c, "旧船已沉。")
    finalize(a, a.c)

    def replace(*args):
        save(a, a.c, "旧船仍在。")
        finalize(a, a.c)
        return json.dumps([{"body": "旧船已沉", "quote": "旧船已沉"}]), {}

    monkeypatch.setattr(provider, "complete", replace)
    request = a.call(
        "POST", a.b + "/analysis", {"scope": "all", "model_profile_id": a.profile}, 202
    )
    tick()
    assert a.call("GET", a.b + "/tasks/" + request["task_id"])["status"] == "stale"
    assert not m.Fact.objects.exists() and not m.DerivedRecord.objects.exists()
    assert m.ModelCall.objects.count() == 1


def test_pause_analysis_between_chapters(model, monkeypatch):
    from domains import memory

    a = model
    save(a, a.c, "第一段。")
    second = a.b + "/chapters/" + a.call("POST", a.b + "/chapters", {"title": "二"}, 201)["id"]
    save(a, second, "第二段。")
    data = {"scope": "all", "model_profile_id": a.profile}
    job = a.call("POST", a.b + "/analysis", data, 202)
    url = a.b + "/tasks/" + job["task_id"]
    original = memory.change

    def pause(row, **values):
        updated = original(row, **values)
        if (
            isinstance(row, m.AnalysisItem)
            and values.get("status") == "completed"
            and len(a.calls) == 1
        ):
            a.call("POST", url + "/actions", {"action": "pause", "expected_generation": 1})
        return updated

    def reply(c, p, prompt, delta):
        a.calls.append(json.loads(prompt)["text"])
        return "[]", {}

    monkeypatch.setattr(memory, "change", pause)
    monkeypatch.setattr(provider, "complete", reply)
    tick()
    assert a.call("GET", url)["status"] == "paused" and len(a.calls) == 1
    a.call("POST", url + "/actions", {"action": "resume", "expected_generation": 1})
    tick()
    assert (
        sorted(a.calls) == ["第一段。", "第二段。"] and a.call("GET", url)["status"] == "completed"
    )


def test_chinese_question_across_chunk_boundary(model, monkeypatch):
    a = model
    prefix = "白浪" * 20999
    quote = "青铜怀表藏在渡口"
    save(a, a.c, prefix + quote + "。" + "风" * 3000)
    finalize(a, a.c)

    def reply(conn, profile, prompt, delta):
        a.calls.append(prompt)
        return json.dumps({"answer": "渡口", "quote": quote}), {}

    monkeypatch.setattr(provider, "complete", reply)
    params = {
        "question": "他把青铜怀表藏在哪个地方？",
        "through_chapter_id": a.ch,
        "model_profile_id": a.profile,
    }
    result = a.call("POST", a.b + "/questions", params)
    assert tick() and quote in json.loads(a.calls[0])["sources"][0] and len(a.calls[0]) <= 32000
    row = a.call("GET", a.b + "/questions/" + result["id"])["evidence"][0]
    assert row["quote"] == quote and row["range_start"] == len(prefix)
    assert row["range_end"] == len(prefix) + len(quote)


def test_project_resources_stop_at_grant_boundary(author):
    from tests.conftest import Author

    a = author
    pid = a.p.split("/")[-1]
    query = "/resources?project_id=" + pid
    item = a.call("POST", "/resources", {"title": "渡口", "body": "潮起"})
    assert a.call("GET", query)["items"] == []
    path = f"/resources/{item['id']}/grants"
    a.call("PUT", path, {"project_id": pid})
    assert a.call("GET", query)["items"] == [item]
    Author("second_reader").call("GET", query, status=404)
    a.call("DELETE", path + "/" + pid)
    assert a.call("GET", query)["items"] == []
    assert a.call("GET", "/resources")["items"] == [item]
