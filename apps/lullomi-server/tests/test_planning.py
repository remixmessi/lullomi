from domains import models as m
from worker.engine import tick


def test_three_modes(model):
    a = model
    url = a.b + "/outline-proposals"
    for mode in ("free", "wizard", "dialogue"):
        body = {"title": "归途", "body": "物归原主", "mode": mode}
        if mode == "dialogue":
            body["model_profile_id"] = a.profile
        a.call("POST", url, body)
        tick()
    rows = a.call("GET", url)["items"]
    assert len(rows) == 3 and len(a.calls) == 1
    a.call("POST", url + "/" + rows[0]["id"] + "/decisions", {"action": "accept"})
    a.call("POST", url + "/" + rows[1]["id"] + "/decisions", {"action": "skip"})
    assert len(a.call("GET", a.b + "/outlines")["items"]) == 1 and not m.Suggestion.objects.exists()
    c = a.c + "/outline"
    a.call("PUT", c, {"title": "尾声", "body": "锁定", "locked": True})
    row = a.call("GET", c)
    a.call("PUT", c, {"title": "重做", "body": "新的", "lock_version": row["lock_version"]}, 409)
    assert a.call("GET", c)["body"] == "锁定"


def composition(a):
    url = a.b + "/outline-proposals"
    parts = []
    for label, body in [("能力", "每日一次"), ("动机", "寻找家人"), ("备选", "从未选入")]:
        item = a.call("POST", url, {"mode": "wizard", "title": label, "body": body + "。无关备选"})
        if label != "备选":
            parts.append(
                {
                    "item_id": item["id"],
                    "lock_version": item["lock_version"],
                    "label": label,
                    "end": len(body),
                    "locked": label == "能力",
                }
            )
    return url, {"title": "初稿", "parts": parts}


def test_author_composition(author):
    a = author
    url, body = composition(a)
    merged = a.call("POST", url + "/compose", body, key="mix")
    assert a.call("POST", url + "/compose", body, key="mix") == merged
    assert merged["proposal"]["body"] == "能力：每日一次\n动机：寻找家人"
    assert m.PlanningItem.objects.count() == 4 and not m.Task.objects.exists()
    assert not m.OutlineNode.objects.exists()
    a.call("POST", url + "/" + merged["id"] + "/decisions", {"action": "accept"})
    assert m.OutlineNode.objects.get().body == merged["proposal"]["body"]
    assert not m.Fact.objects.exists()
    other = a.book()
    other.call("POST", other.b + "/outline-proposals/compose", body, 404)


def test_partial_regeneration(model, monkeypatch):
    import json

    from adapters import provider

    a = model
    url, body = composition(a)
    merged = a.call("POST", url + "/compose", body)
    path = url + "/" + merged["id"] + "/regenerate"
    params = {
        "lock_version": merged["lock_version"],
        "labels": ["动机"],
        "instruction": "调整动机",
        "model_profile_id": a.profile,
    }
    a.call("POST", path, params | {"labels": ["能力"]}, 409)
    a.call("POST", path, params | {"labels": ["其他"]}, 422)
    a.call("POST", path, params | {"lock_version": 0}, 409)

    def fake(conn, profile, prompt, delta):
        a.calls.append(prompt)
        return json.dumps([{"label": "动机", "body": "保护家人"}]), {}

    monkeypatch.setattr(provider, "complete", fake)
    task = a.call("POST", path, params, 202, key="again")
    assert task == a.call("POST", path, params, 202, key="again") and tick()
    assert len(a.calls) == 1 and "每日一次" in a.calls[0] and "寻找家人" in a.calls[0]
    assert "无关备选" not in a.calls[0] and "从未选入" not in a.calls[0]
    result = a.call("GET", url)["items"][0]
    assert result["proposal"]["body"] == "能力：每日一次\n动机：保护家人"
    assert result["proposal"]["parts"][0]["locked"] and not m.OutlineNode.objects.exists()
    a.call("PATCH", a.p, {"external_allowed": False})
    a.call("POST", url + "/" + result["id"] + "/decisions", {"action": "accept"}, 409)
    assert not m.OutlineNode.objects.exists()


def test_composition_stale_and_outside_selection(model, monkeypatch):
    from adapters import provider

    a = model
    url, body = composition(a)
    merged = a.call("POST", url + "/compose", body)
    path = url + "/" + merged["id"] + "/regenerate"
    params = {
        "lock_version": merged["lock_version"],
        "labels": ["动机"],
        "instruction": "重做",
        "model_profile_id": a.profile,
    }
    monkeypatch.setattr(
        provider, "complete", lambda *args: ('[{"label":"能力","body":"越界"}]', {})
    )
    a.call("POST", path, params, 202)
    assert tick() and m.Task.objects.get().status == "failed"
    a.call("POST", path, params, 202)
    a.call("POST", url + "/" + body["parts"][0]["item_id"] + "/decisions", {"action": "skip"})
    assert not tick() and m.Task.objects.filter(status="stale").exists()
    a.call("POST", url + "/compose", body, 409)
    a.call("POST", url + "/" + merged["id"] + "/decisions", {"action": "accept"}, 409)
    assert m.PlanningItem.objects.count() == 4 and not m.OutlineNode.objects.exists()


def test_revoked_dialogue_cannot_be_adopted_or_reused(model):
    a = model
    url = a.b + "/outline-proposals"
    data = {"mode": "dialogue", "title": "远航", "body": "动机", "model_profile_id": a.profile}
    a.call("POST", url, data)
    assert tick()
    original = a.call("GET", url)["items"][0]
    part = {"item_id": original["id"], "label": "动机", "lock_version": original["lock_version"]}
    body = {"title": "航程", "parts": [part]}
    combined = a.call("POST", url + "/compose", body)
    a.call("PATCH", a.p, {"external_allowed": False})
    a.call("PATCH", a.p, {"external_allowed": True})
    for item in (original, combined):
        a.call("POST", url + "/" + item["id"] + "/decisions", {"action": "accept"}, 409)
    a.call("POST", url + "/compose", body, 409)
    assert not m.OutlineNode.objects.exists() and len(a.calls) == 1


def test_rolling_proposals_independent_but_rechecked(model, monkeypatch):
    import json

    from adapters import provider

    a = model
    ids = [a.ch, *(a.call("POST", a.b + "/chapters", {"title": str(i)}, 201)["id"] for i in (2, 3))]
    rows = [{"chapter_id": pk, "title": "潮起", "body": "登船"} for pk in ids]
    monkeypatch.setattr(provider, "complete", lambda *args: (json.dumps(rows), {}))
    params = {"chapter_ids": ids, "instruction": "细纲", "model_profile_id": a.profile}
    a.call("POST", a.b + "/outline-batches", params, 202)
    assert tick()
    url = a.b + "/outline-proposals"
    items = a.call("GET", url)["items"]
    for i, item in enumerate(items):
        if i == 2:
            a.call("PATCH", a.p, {"external_allowed": False})
        a.call(
            "POST",
            url + "/" + item["id"] + "/decisions",
            {"action": "accept"},
            409 if i == 2 else 200,
        )
    assert m.OutlineNode.objects.count() == 2


def test_create_project_replay_and_guided_checkpoint(author):
    a = author
    data = {"title": "山城"}
    book = a.call("POST", "/projects", data, 201, key="create-once")
    assert a.call("POST", "/projects", data, 201, key="create-once") == book
    a.call("POST", "/projects", {"title": "其他"}, 409, key="create-once")
    assert m.Project.objects.count() == 2
    path = a.b + "/outline-proposals"
    guide = {
        "step": 2,
        "fields": {"灵感": "第一场雪", "主角与目标": "寻找旧友"},
        "locked": ["灵感"],
    }
    payload = {"mode": "wizard", "title": "初稿", "guide": guide}
    saved = a.call("POST", path, payload, key="guide")
    assert saved == a.call("POST", path, payload, key="guide")
    assert saved["proposal"]["body"] == "灵感：第一场雪\n主角与目标：寻找旧友"
    assert a.call("GET", path)["items"][0]["proposal"]["guide"] == guide
    cleared = {"step": 2, "fields": {}, "locked": []}
    empty = a.call(
        "POST",
        path,
        payload | {"guide": cleared},
        key="clear-guide",
    )
    assert empty["proposal"]["body"] == ""
    assert empty["proposal"]["guide"] == cleared
    assert any(item["proposal"].get("guide") == cleared for item in a.call("GET", path)["items"])
    a.call("POST", path, payload | {"mode": "free"}, 422)
    guide["locked"] = ["缺失"]
    a.call("POST", path, payload, 422)
    assert not m.Task.objects.exists() and not m.OutlineNode.objects.exists()


def test_three_choices_followup_only_sends_selected_direction(model, monkeypatch):
    import json

    from adapters import provider

    a = model
    path = a.b + "/outline-proposals"
    answers = [{"title": f"备选{i}", "body": f"航线{i}"} for i in range(3)]

    def reply(c, p, prompt, delta):
        a.calls.append(json.loads(prompt)["input"])
        return json.dumps(answers), {}

    monkeypatch.setattr(provider, "complete", reply)
    options = {"endpoint_version": 1, "profile_version": 1}
    payload = {
        "mode": "dialogue",
        "title": "试写",
        "body": "海上迷雾",
        "model_profile_id": a.profile,
        "discussion": options,
    }
    a.call("POST", path, payload | {"discussion": options | {"endpoint_version": 2}}, 409)
    task = a.call("POST", path, payload, key="first")
    assert task == a.call("POST", path, payload, key="first") and tick()
    rows = a.call("GET", path)["items"]
    assert len(rows) == 3 and len(a.calls) == 1
    chosen = next(r for r in rows if r["proposal"]["title"] == "备选1")
    assert chosen["proposal"]["question"] == "海上迷雾"
    payload["body"] = "继续讨论"
    options["source"] = {"id": chosen["id"], "lock_version": chosen["lock_version"]}
    a.call("POST", path, payload)
    assert tick() and len(a.calls) == 2
    assert "航线1" in a.calls[1] and "继续讨论" in a.calls[1]
    assert "航线0" not in a.calls[1] and "航线2" not in a.calls[1] and "海上迷雾" not in a.calls[1]
    a.call("POST", path, payload)
    a.call("POST", path + "/" + chosen["id"] + "/decisions", {"action": "skip"})
    assert not tick() and len(a.calls) == 2
    a.call("POST", path, payload, 409)
    assert len(a.call("GET", path)["items"]) == 6
    assert not m.OutlineNode.objects.exists() and not m.Suggestion.objects.exists()
    b = a.book()
    b.call("PATCH", b.p, {"external_allowed": True})
    b.call("POST", b.b + "/outline-proposals", payload, 404)


def test_invalid_directions_leave_no_partial_proposals(model):
    a = model
    path = a.b + "/outline-proposals"
    data = {
        "mode": "dialogue",
        "title": "试写",
        "body": "灵感",
        "model_profile_id": a.profile,
        "discussion": {"endpoint_version": 1, "profile_version": 1},
    }
    a.call("POST", path, data)
    assert tick() and len(a.calls) == 1
    assert m.Task.objects.get().status == "failed" and not a.call("GET", path)["items"]
