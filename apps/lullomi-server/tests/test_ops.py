from django.core.files.uploadedfile import SimpleUploadedFile

from domains import models as m
from tests.conftest import Author


def test_release(author):
    a = author
    ids = [a.ch]
    ids.extend(
        a.call("POST", a.b + "/chapters", {"title": str(i)}, 201)["id"] for i in range(2, 10)
    )
    for i, pk in enumerate(ids, 1):
        if i == 7:
            continue
        c = a.b + "/chapters/" + pk
        d = a.call("GET", c + "/draft")
        a.call("POST", c + "/finalizations", {"revision_id": d["revision_id"]}, etag=d["etag"])
        if i <= 4:
            a.call("POST", c + "/releases", {"revision_id": d["revision_id"], "channel": "练习"})
    a.call("PUT", a.p + "/goals", {"period": "daily", "metric": "chapters", "target": 2})
    q = a.call("GET", a.b + "/release-queue")
    assert (
        q["inventory"] == 4 and q["continuous_chapters"] == ids[4:6] and q["continuous_days"] == 1
    )
    assert a.call("GET", a.p + "/statistics")["finalized_chapters"] == 8
    for i in [8, 5, 6]:
        c = a.b + "/chapters/" + ids[i - 1]
        preview = a.call("POST", c + "/releases/preview", {})
        a.call("POST", c + "/releases", {"revision_id": preview["revision_id"], "channel": "手动"})
        result = a.call("GET", a.b + "/release-queue")
        if i == 8:
            assert result["next_chapter_id"] == ids[4]
    assert (
        result["next_chapter_id"] == ids[6]
        and result["inventory"] == 1
        and result["continuous_days"] == 0
    )


def test_transfer(author, django_capture_on_commit_callbacks):
    a = author
    d = a.call("GET", a.c + "/draft")
    a.call("PUT", a.c + "/draft", {"plain_text": "私稿"}, etag=d["etag"])
    with django_capture_on_commit_callbacks(execute=True):
        data = a.call("POST", "/me/exports", {})
    raw = a.client.get("/api/v1/files/" + data["file_id"]).content
    assert "私稿".encode() in raw and b"password" not in raw
    other = Author("second")
    with django_capture_on_commit_callbacks(execute=True):
        r = other.call(
            "POST",
            "/me/restores/preview",
            {"file": SimpleUploadedFile("backup.json", raw)},
            upload=True,
        )
    url = "/me/restores/" + r["restore_id"] + "/commit"
    p = other.call("POST", url, {}, key="restore")
    assert p == other.call("POST", url, {}, key="restore") and m.Project.objects.count() == 2
    assert m.Revision.objects.filter(owner_id=other.id, plain_text="私稿").exists()
    other.call(
        "POST",
        "/me/restores/preview",
        {"file": SimpleUploadedFile("broken.json", raw[:-3])},
        422,
        upload=True,
    )


def test_delete(author):
    a = author
    preview = a.call("POST", "/me/deletion/preview", {})
    url = "/me/deletion/confirm"
    body = {
        "request_id": preview["request_id"],
        "impact_version": preview["impact_version"],
        "password": "wrongpass",
    }
    a.call("POST", url, body, 403)
    a.call("GET", a.p)
    a.call("POST", url, body | {"password": "Lullomi-demo-2026!"})
    a.call("GET", a.p, status=401)


def test_purge(model, django_capture_on_commit_callbacks, settings, monkeypatch):
    from django.db import transaction

    from domains.maintenance import purge
    from worker.engine import tick

    a = model
    a.call("POST", a.b + "/tasks", a.payload, 202)
    tick()
    a.call("POST", "/agents", {"title": "注销测试", "definition": {"prompt": "试写"}})
    other = Author("retained").book()
    with django_capture_on_commit_callbacks(execute=True):
        a.call("POST", "/me/exports", {})
    preview = a.call("POST", "/me/deletion/preview", {})
    a.call(
        "POST",
        "/me/deletion/confirm",
        {
            "request_id": preview["id"],
            "impact_version": preview["impact_version"],
            "password": "Lullomi-demo-2026!",
        },
    )
    directory = settings.FILES / a.id
    with transaction.atomic():
        assert purge()
        assert not m.AgentDefinition.objects.filter(owner_id=a.id).exists()
        assert not m.AgentVersion.objects.filter(owner_id=a.id).exists()
        assert directory.is_dir()
        transaction.set_rollback(True)
    assert directory.is_dir() and m.Revision.objects.filter(owner_id=a.id).exists()

    def fail(*args, **kwargs):
        raise PermissionError

    with monkeypatch.context() as patched, django_capture_on_commit_callbacks(execute=True):
        patched.setattr("domains.maintenance.shutil.rmtree", fail)
        assert purge()
    assert directory.is_dir() and m.DeletionRequest.objects.get(owner_id=a.id).status == "revoked"
    with django_capture_on_commit_callbacks(execute=True):
        assert not purge()
    assert not directory.exists()
    assert (
        not m.Revision.objects.filter(owner_id=a.id).exists()
        and not m.Task.objects.filter(owner_id=a.id).exists()
    )
    assert m.DeletionRequest.objects.get(owner_id=a.id).status == "purged"
    other.call("GET", other.c + "/draft")


def test_book_history(author, django_capture_on_commit_callbacks):
    a = author
    d = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "定稿"}, etag=d["etag"])
    a.call("POST", a.c + "/finalizations", {"revision_id": d["revision_id"]}, etag=d["etag"])
    a.call(
        "PUT", a.c + "/draft", {"plain_text": "草稿"}, etag=a.call("GET", a.c + "/draft")["etag"]
    )
    a.call("POST", a.b + "/facts", {"body": "地点"})
    with django_capture_on_commit_callbacks(execute=True):
        pkg = a.call("POST", a.p + "/exports", {"format": "backup"})
    raw = a.client.get("/api/v1/files/" + pkg["file_id"]).content
    other = Author("copy")
    with django_capture_on_commit_callbacks(execute=True):
        pre = other.call(
            "POST",
            "/project-restores/preview",
            {"file": SimpleUploadedFile("book.json", raw)},
            upload=True,
        )
    with django_capture_on_commit_callbacks(execute=True):
        other.call("POST", "/project-restores/" + pre["restore_id"] + "/commit", {})
    h = m.ChapterHead.objects.get(owner_id=other.id)
    assert (
        m.Revision.objects.filter(owner_id=other.id).count() == 3
        and m.Revision.objects.get(id=h.final_id).plain_text == "定稿"
        and m.Revision.objects.get(id=h.draft_id).plain_text == "草稿"
    )
    assert (
        m.Fact.objects.get(owner_id=other.id).body == "地点"
        and not m.ModelConnection.objects.filter(owner_id=other.id).exists()
    )


def test_usage_probe_and_timezone(model, monkeypatch):
    from datetime import UTC, datetime

    from adapters import provider
    from worker.engine import tick

    a = model
    a.call("PATCH", "/me/preferences", {"timezone": "Unknown/Zone"}, 422)
    a.call("PATCH", "/me/preferences", {"timezone": "America/New_York"})
    path = "/connections/" + a.call("GET", "/connections")["items"][0]["id"] + "/test"
    for _ in range(2):
        a.call("POST", path, {}, key="just-one")
    assert len(a.calls) == 1
    a.call("POST", a.b + "/tasks", a.payload, 202)
    tick()
    totals = a.call("GET", "/me/usage")
    assert totals["calls"] == totals["unknown_amounts"] == 2 and totals["input_tokens"] == 4
    assert a.call("GET", a.p + "/statistics")["model_usage"]["calls"] == 1
    monkeypatch.setattr("domains.services.now", lambda: datetime(2026, 3, 9, 3, 30, tzinfo=UTC))
    d = a.call("GET", a.c + "/draft")
    a.call("PUT", a.c + "/draft", {"plain_text": "新　章。"}, etag=d["etag"])
    assert a.call("GET", a.p + "/statistics?from_date=2026-03-08&to_date=2026-03-08")["net"] == 3
    assert a.call("GET", a.p + "/statistics?from_date=2026-03-09")["net"] == 0
    a.call("GET", "/me/usage?from_date=2026-03-09&to_date=2026-03-07", status=422)

    def broken(*a):
        raise EOFError

    monkeypatch.setattr(provider, "complete", broken)
    a.call("POST", path, {}, 502, key="bad")
    a.call("POST", path, {}, 502, key="bad")
    assert a.call("GET", "/me/usage")["calls"] == 3


def test_probe_replay_counts_provider_amount_once(author, settings, monkeypatch):
    from decimal import Decimal

    import httpx

    from adapters import provider

    settings.MODEL_ENDPOINTS = ("http://127.0.0.1:8123/v1",)
    config = {
        "endpoint": settings.MODEL_ENDPOINTS[0],
        "model_name": "demo",
        "input_price": "1",
        "output_price": "2",
        "currency": "USD",
    }
    calls = []

    def serve(req):
        calls.append(req.url.path)
        price = {"cost": 0.015, "currency": "USD"}
        if req.url.path == "/v1/chat/completions":
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": None, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 30} | price,
                },
            )
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "output": [{"type": "message", "content": [{"type": "output_text", "text": "OK"}]}],
                "usage": {"input_tokens": 120, "output_tokens": 30} | price,
            },
        )

    client = httpx.Client
    monkeypatch.setattr(
        provider.httpx, "Client", lambda **kw: client(transport=httpx.MockTransport(serve), **kw)
    )
    for protocol, status in [("openai_compatible", 502), ("openai_responses", 200)]:
        data = config | {"protocol": protocol, "name": protocol}
        connection = author.call("POST", "/connections", data, 201)
        path = "/connections/" + connection["id"] + "/test"
        for _ in range(2):
            result = author.call("POST", path, {}, status, key="probe-once")
            if status == 502:
                assert result["code"] == "invalid_response" and not result["retryable"]
        totals = author.call("GET", "/me/usage?model_profile_id=" + connection["model_profile_id"])
        assert totals["calls"] == 1 and totals["unknown_amounts"] == 0
        assert (totals["input_tokens"], totals["output_tokens"]) == (120, 30)
        (amount,) = totals["amounts"]
        assert (amount["basis"], amount["currency"]) == ("provider", "USD")
        assert Decimal(amount["amount"]) == Decimal("0.015")
    assert calls == ["/v1/chat/completions", "/v1/responses"]


def test_invalid_price_never_blocks_generation(model, monkeypatch):
    from adapters import provider
    from worker.engine import tick

    a = model
    monkeypatch.setattr(
        provider,
        "complete",
        lambda *args: ("正常正文", {"cost": "未知", "currency": "CNY", "prompt_tokens": 4}),
    )
    a.call("POST", a.b + "/tasks", a.payload, 202)
    tick()
    assert m.Suggestion.objects.get().candidate_ref == "正常正文"
    assert a.call("GET", "/me/usage")["unknown_amounts"] == 1


def test_personal_library_rebinding(model):
    from worker.engine import tick

    a = model
    skill = a.call("POST", "/skills", {"title": "场景", "definition": {"text": "观察天空"}})
    agent = a.call(
        "POST",
        "/agents",
        {
            "title": "作者",
            "definition": {
                "prompt": "写黄昏",
                "skill_ids": [skill["id"]],
                "model_profile_id": a.profile,
            },
        },
    )
    a.call(
        "POST",
        "/workflows",
        {
            "project_id": a.p.split("/")[-1],
            "title": "创作",
            "definition": {
                "nodes": [
                    {
                        "id": "w",
                        "type": "write_candidate",
                        "agent_version_id": agent["id"],
                        "model_profile_id": a.profile,
                    }
                ]
            },
        },
    )
    dim = a.call("POST", "/study-dimensions", {"name": "形式", "question": "如何切入？"})
    a.call("POST", "/study-templates", {"title": "形式分析", "dimension_ids": [dim["id"]]})
    out = a.call("POST", "/me/exports", {})
    raw = a.client.get("/api/v1/files/" + out["file_id"]).content
    assert a.profile.encode() not in raw and b"private" not in raw
    other = Author("restored")
    preview = other.call(
        "POST", "/me/restores/preview", {"file": SimpleUploadedFile("p.json", raw)}, upload=True
    )
    result = other.call("POST", "/me/restores/" + preview["restore_id"] + "/commit", {})
    copy = m.AgentVersion.objects.get(owner_id=other.id)
    parent = m.AgentDefinition.objects.get(owner_id=other.id, pk=copy.definition_id)
    assert (
        parent.current_version_id == copy.id
        and parent.definition == copy.definition
        and parent.definition["prompt"] == "写黄昏"
    )
    assert (
        copy.definition["skill_ids"] == [str(m.SkillVersion.objects.get(owner_id=other.id).id)]
        and "model_profile_id" not in copy.definition
    )
    flow = m.FlowVersion.objects.get(owner_id=other.id)
    assert (
        flow.definition["nodes"][0]["agent_version_id"] == str(copy.id)
        and flow.definition["requires_binding"]
    )
    assert str(flow.project_id) == result["projects"][0]
    assert (
        m.StudyTemplateItem.objects.get(owner_id=other.id).dimension_version_id
        == m.StudyDimension.objects.get(owner_id=other.id).id
    )
    assert not tick() and not a.calls


def test_backup_retention():
    from datetime import UTC, datetime, timedelta

    from domains.maintenance import retained_backups

    today = datetime(2026, 12, 20, 10, tzinfo=UTC)
    dates = [today - timedelta(days=i) for i in range(270)]
    keep = retained_backups(dates, {"daily": 14, "weekly": 8, "monthly": 6}, today)
    assert set(dates[:14]) <= keep and dates[-1] not in keep
    assert len({(d.year, d.month) for d in keep}) == 6
    assert len({d.isocalendar()[:2] for d in keep if (today - d).days < 56}) == 8
    assert dates[0] in keep and dates[1] in keep


def test_personal_history_and_unbound_style(model):
    from worker.engine import tick

    a = model
    d = a.call("GET", a.c + "/draft")
    d = a.call("PUT", a.c + "/draft", {"plain_text": "隐去的章节正文"}, etag=d["etag"])
    a.call(
        "POST",
        a.b + "/tasks",
        a.payload | {"kind": "review", "base_revision_id": d["revision_id"]},
        202,
    )
    tick()
    issue = a.call("GET", a.b + "/reviews")["items"][0]
    a.call(
        "POST",
        a.b + "/reviews/" + issue["id"] + "/decisions",
        {"disposition": "exception", "reason": "角色口癖"},
    )
    a.call("POST", a.p + "/style-profiles", {"method_text": "夜景用短句", "scene": "夜景"})
    a.call("POST", "/resources", {"title": "雨天", "body": "雨声"})
    result = a.call("POST", "/me/exports", {"include_books": False})
    raw = a.client.get("/api/v1/files/" + result["file_id"]).content
    assert "隐去的章节正文".encode() not in raw and a.profile.encode() not in raw
    other = Author("history_reader").book()
    other.call("POST", "/resources", {"title": "雨天", "body": "原有笔记"})
    preview = other.call(
        "POST", "/me/restores/preview", {"file": SimpleUploadedFile("p.json", raw)}, upload=True
    )
    assert preview["duplicate_notes"] == ["雨天"] and preview["pending_styles"] == 1
    restored = other.call("POST", "/me/restores/" + preview["restore_id"] + "/commit", {})
    assert not restored["projects"]
    history = other.call("GET", "/resources?kind=review_history")["items"]
    assert "角色口癖" in history[0]["body"]
    assert len(other.call("GET", "/resources?q=雨天")["items"]) == 2
    pending = other.call("GET", "/style-proposals")["items"][0]
    assert pending["method_text"] == "夜景用短句" and pending["status"] == "pending"
    assert not m.StyleProfile.objects.filter(owner_id=other.id).exists()
    assert not m.Task.objects.filter(owner_id=other.id).exists()


def test_archive_omits_removed_chapter_dependencies(model):
    from tests.test_story import setup_story

    a = model
    _, entity, d = setup_story(a)
    fact = a.call(
        "POST",
        a.b + "/facts",
        {
            "body": "曾受伤",
            "source": {
                "chapter_id": a.ch,
                "revision_id": d["revision_id"],
                "paragraph_id": d["content_json"][0]["id"],
                "quote": "负伤",
            },
        },
    )
    src = a.call("GET", a.b + "/facts/" + fact["id"] + "/sources")["items"][0]
    a.call(
        "POST",
        a.b + "/entities/" + entity["id"] + "/state",
        {"source_id": src["id"], "valid_from": 1, "title": "受伤", "state_json": {"伤势": "轻"}},
    )
    a.call(
        "POST",
        a.b + "/entities/" + entity["id"] + "/knowledge",
        {"fact_id": fact["id"], "learned_at": a.ch},
    )
    a.call("POST", a.b + "/foreshadows", {"title": "旧事", "planned_chapter_id": a.ch})
    old = a.call("PUT", a.c + "/outline", {"title": "起因", "body": "核查"})
    a.call(
        "PUT",
        a.c + "/outline",
        {"title": "后果", "body": "改写", "lock_version": old["lock_version"]},
    )
    a.call("POST", a.b + "/chapters", {"title": "留下"}, 201)
    version = a.call("GET", a.b + "/chapters")["order_version"]
    a.call("DELETE", a.c, etag=f'"{version}"')
    out = a.call("POST", a.p + "/exports", {"format": "backup"})
    raw = a.client.get("/api/v1/files/" + out["file_id"]).content
    other = Author("restore_omissions")

    def upload(data, code):
        return other.call(
            "POST",
            "/project-restores/preview",
            {"file": SimpleUploadedFile("book.json", data)},
            code,
            upload=True,
        )

    upload(raw[:-10], 422)
    assert not m.Project.objects.filter(owner_id=other.id).exists()
    for i in range(2):
        result = upload(raw, 200)
        assert result["duplicates"] == (["灯下"] if i else [])
        url = "/project-restores/" + result["restore_id"] + "/commit"
        committed = other.call("POST", url, {}, key="x")
        assert other.call("POST", url, {}, key="x") == committed
    assert m.Project.objects.filter(owner_id=other.id).count() == 2
    assert set(m.Chapter.objects.filter(owner_id=other.id).values_list("title", flat=True)) == {
        "留下"
    }
    assert not m.EntityState.objects.filter(owner_id=other.id).exists()
    assert not m.Foreshadow.objects.filter(
        owner_id=other.id, planned_chapter_id__isnull=False
    ).exists()


def test_storage_and_delete_during_generation(model, monkeypatch):
    from adapters import provider
    from worker.engine import tick

    a = model
    exported = a.call("POST", a.p + "/exports", {"format": "txt"})
    job = a.call("POST", a.b + "/tasks", a.payload, 202)
    storage = a.call("GET", "/me/storage")
    assert (
        storage["used_bytes"] > 0
        and storage["available_bytes"] + storage["used_bytes"] == storage["limit_bytes"]
    )
    assert storage["queue"] == [{"queue_reason": "waiting_for_worker", "count": 1}]
    old = a.call("POST", "/me/deletion/preview", {})
    a.call("POST", "/me/deletion/" + old["id"] + "/cancel", {})
    a.call("GET", a.c + "/draft")

    def close(*args):
        preview = a.call("POST", "/me/deletion/preview", {})
        a.call(
            "POST",
            "/me/deletion/confirm",
            {
                "request_id": preview["id"],
                "impact_version": preview["impact_version"],
                "password": "Lullomi-demo-2026!",
            },
        )
        return "不能写回", {}

    monkeypatch.setattr(provider, "complete", close)
    tick()
    a.call("GET", "/files/" + exported["file_id"], status=401)
    assert (
        not m.Suggestion.objects.exists() and m.Task.objects.get(id=job["id"]).status == "cancelled"
    )


def test_calendar_writing_totals_and_goals(author, monkeypatch):
    from datetime import UTC, datetime

    a = author
    a.call("PATCH", "/me/preferences", {"timezone": "America/New_York"})
    moment = datetime(2026, 3, 9, 3, 30, tzinfo=UTC)
    monkeypatch.setattr("domains.services.now", lambda: moment)
    monkeypatch.setattr("domains.ops.now", lambda: moment)
    for text in ("昨夜。", "昨夜。今晨。", "昨夜。今晨"):
        d = a.call("GET", a.c + "/draft")
        a.call("PUT", a.c + "/draft", {"plain_text": text}, etag=d["etag"])
        moment = datetime(2026, 3, 9, 4, 30, tzinfo=UTC)
    path = a.p + "/statistics"
    result = a.call("GET", path + "?days=3")
    assert [row["date"] for row in result["daily"]] == ["2026-03-07", "2026-03-08", "2026-03-09"]
    assert [row["manual"] for row in result["daily"]] == [0, 3, 3]
    assert result["daily"][-1]["removed"] == 1
    assert result["today_net"] == result["week_net"] == 2
    assert result["net"] == result["month_net"] == 5
    assert result["today_delta"] == {"manual": 3, "ai": 0, "removed": 1}
    moment = datetime(2026, 4, 1, 4, 30, tzinfo=UTC)
    assert a.call("GET", path)["month_net"] == 0
    moment = datetime(2026, 3, 9, 4, 30, tzinfo=UTC)
    old = a.call("GET", path + "?days=1&to_date=2026-03-08")
    assert old["net"] == 3 and old["draft_words"] == 5 and old["today_net"] == 2
    for query in ("days=32", "days=0", "days=2&from_date=2026-02-01", "days=2&to_date=0001-01-01"):
        a.call("GET", path + "?" + query, status=422)
    for target in [300, None]:
        a.call("PUT", a.p + "/goals", {"period": "weekly", "target": target})
        assert a.call("GET", path)["goals"] == [
            {"metric": "words", "period": "weekly", "target": target}
        ]
    a.call("PUT", a.p + "/goals", {"target": 2**63}, 422)


def test_author_usage_groups_and_filters(model, monkeypatch):
    from adapters import provider
    from worker.engine import tick

    a = model
    cid = a.call("GET", "/connections")["items"][0]["id"]
    a.call("POST", "/connections/" + cid + "/test", {})
    task = a.call("POST", a.b + "/tasks", a.payload, 202)
    tick()
    data = {
        "name": "计价",
        "endpoint": "http://127.0.0.1:8123/v1",
        "model_name": "demo",
        "input_price": "5",
        "output_price": "10",
        "currency": "USD",
    }
    priced = a.call("POST", "/connections", data, 201)
    path = "/connections/" + priced["id"] + "/test"
    a.call("POST", path, {})
    monkeypatch.setattr(
        provider, "complete", lambda *args: ("ok", {"cost": "0.5", "currency": "CNY"})
    )
    a.call("POST", path, {})
    groups = a.call("GET", "/me/usage?group_by=model")
    assert groups["calls"] == 4 and groups["unknown_amounts"] == 2 and groups["input_tokens"] == 6
    assert {row["group_id"]: row["calls"] for row in groups["groups"]} == {
        a.profile: 2,
        priced["model_profile_id"]: 2,
    }
    amounts = {r["basis"]: (r["currency"], r["amount"]) for r in groups["amounts"]}
    assert amounts == {"provider": ("CNY", "0.5000000000"), "estimated": ("USD", "0.0000200000")}
    filtered = a.call("GET", "/me/usage?group_by=model&model_profile_id=" + a.profile)
    assert filtered["calls"] == 2 and len(filtered["groups"]) == 1
    for group, pk in [("project", a.p.split("/")[-1]), ("task", task["task_id"])]:
        url = "/me/usage?group_by=" + group
        rows = a.call("GET", url)["groups"]
        assert {r["group_id"]: r["calls"] for r in rows} == {pk: 1, None: 3}
        assert next(r for r in rows if r["group_id"] is None)["label"] == "连接测试"
        assert a.call("GET", url + "&" + group + "_id=" + pk)["calls"] == 1
    other = Author("other_writer").book()
    assert other.call("GET", "/me/usage?group_by=task&task_id=" + task["task_id"])["groups"] == []
    other.call("GET", "/me/usage?group_by=project&project_id=" + a.p.split("/")[-1], status=404)
    a.call("GET", "/me/usage?group_by=unexpected", status=422)
    assert a.call("GET", "/me/usage?group_by=model&to_date=2000-01-01")["groups"] == []
    a.call("POST", "/connections", data | {"input_price": "100000000000000"}, 422)
    a.call("POST", "/connections", data | {"output_price": "0.00000000001"}, 422)


def test_connection_model_discovery_and_profile_replay(author, monkeypatch, settings):
    from cryptography.fernet import Fernet

    from adapters import provider

    settings.MODEL_KEY = Fernet.generate_key().decode()
    settings.MODEL_ENDPOINTS = ("http://127.0.0.1:8123/v1",)
    a = author
    models = [{"id": "demo-first", "name": "Demo First"}, {"id": "demo-next", "name": "Demo Next"}]
    monkeypatch.setattr(
        provider, "list_models_for_config", lambda endpoint, protocol, secret: models
    )
    before = m.ModelConnection.objects.filter(owner_id=a.id, is_deleted=False).count()
    preview = a.call(
        "POST",
        "/connections/models",
        {
            "endpoint": "http://127.0.0.1:8123/v1",
            "protocol": "openai_compatible",
            "secret": "private",
        },
    )
    assert preview["items"] == models
    assert m.ModelConnection.objects.filter(owner_id=a.id, is_deleted=False).count() == before

    created = a.call(
        "POST",
        "/connections",
        {
            "name": "test",
            "endpoint": "http://127.0.0.1:8123/v1",
            "model_name": "demo-first",
            "secret": "private",
        },
        201,
    )
    assert created["model_profile_id"]
    connection_id = created["id"]
    saved = next(
        item for item in a.call("GET", "/connections")["items"] if item["id"] == connection_id
    )
    assert len(saved["profiles"]) == 1
    assert saved["profiles"][0]["id"] == created["model_profile_id"]
    assert saved["profiles"][0]["model_name"] == "demo-first"
    monkeypatch.setattr(provider, "list_models", lambda conn: models)
    path = "/connections/" + connection_id
    assert a.call("GET", path + "/models")["items"] == models

    data = {
        "model_name": "demo-next",
        "input_price": "1",
        "output_price": "2",
        "currency": "USD",
    }
    first = a.call("POST", path + "/profiles", data, 201, key="add-discovered-profile")
    replayed = a.call("POST", path + "/profiles", data, 201, key="add-discovered-profile")
    repeated = a.call("POST", path + "/profiles", data, 201, key="add-profile-again")
    assert first == replayed and first["existing"] is False
    assert repeated["existing"] is True and repeated["id"] == first["id"]
    assert (
        m.ModelProfile.objects.filter(
            owner_id=a.id, connection_id=connection_id, model_name="demo-next", is_deleted=False
        ).count()
        == 1
    )
    saved = m.ModelProfile.objects.get(
        owner_id=a.id, connection_id=connection_id, model_name="demo-next"
    )
    assert saved.input_price == 1 and saved.output_price == 2 and saved.currency == "USD"

    other = Author("other_writer")
    other.call("GET", path + "/models", status=404)
    other.call("POST", path + "/profiles", data, 404)
    assert m.ModelProfile.objects.filter(connection_id=connection_id).count() == 2


def test_project_package_preview_rename_and_replay(author):
    a = author
    draft = a.call("GET", a.c + "/draft")
    saved = a.call("PUT", a.c + "/draft", {"plain_text": "夜航 🌊"}, etag=draft["etag"])
    a.call(
        "POST", a.c + "/finalizations", {"revision_id": saved["revision_id"]}, etag=saved["etag"]
    )
    refreshed = a.call("GET", a.c + "/draft")
    a.call("PUT", a.c + "/draft", {"plain_text": "夜航 北上 🌊"}, etag=refreshed["etag"])
    exported = a.call("POST", a.p + "/exports", {"format": "backup"})
    raw = a.client.get("/api/v1/files/" + exported["file_id"]).content

    def preview(prefix):
        return a.call(
            "POST", prefix + "/preview", {"file": SimpleUploadedFile("book.json", raw)}, upload=True
        )

    info = preview("/project-restores")
    assert info["duplicates"] == ["灯下"]
    details = info["book_counts"]
    assert details["chapters"] == details["finals"] == 1
    assert details["words"] == 5 and details["revisions"] == 3
    assert details["annotations"] == details["facts"] == 0
    url = "/project-restores/" + info["restore_id"] + "/commit"
    rename = {"title": "  远方  "}
    Author("other_reader").call("POST", url, rename, 404)
    a.call("POST", url, {"title": "  "}, 422)
    a.call("POST", url, {"title": "远" * 201}, 422)
    result = a.call("POST", url, rename, key="restore")
    assert result == a.call("POST", url, rename, key="restore")
    a.call("POST", url, {"title": "重复"}, 409, key="restore")
    assert result == a.call("POST", url, rename)
    copy = a.call("GET", "/projects/" + result["projects"][0])
    assert copy["title"] == "远方" and not copy["external_allowed"]
    assert a.call("GET", a.p)["title"] == "灯下"
    personal = preview("/me/restores")
    assert personal["book_counts"] is None
    a.call("POST", "/me/restores/" + personal["restore_id"] + "/commit", rename, 422)
    assert len(a.call("GET", "/projects")["items"]) == 2
