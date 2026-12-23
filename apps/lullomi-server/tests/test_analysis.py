import json

from django.core.files.uploadedfile import SimpleUploadedFile

from adapters import provider
from domains import models as m
from worker.engine import tick


def test_scope(model, monkeypatch, django_capture_on_commit_callbacks):
    a = model
    raw = "第一章 梦\n雾起。\n第二章 晴\n密信藏在石下。\n第三章 雪\n雾散。"
    j = a.call(
        "POST", "/studies", {"file": SimpleUploadedFile("demo.txt", raw.encode())}, upload=True
    )
    st = "/studies/" + j["study_id"]
    chapters = a.call("GET", st)["chapters"]
    assert len(chapters) == 3 and not a.calls
    body = {
        "scope": "selected",
        "chapter_ids": [chapters[0]["chapter_key"], chapters[2]["chapter_key"]],
        "model_profile_id": a.profile,
    }
    token = a.call("POST", st + "/preview", body)["preview_id"]
    a.call("POST", st + "/runs", {"preview_id": token + "x"}, 409)
    t = a.call("POST", st + "/runs", {"preview_id": token}, 202, key="sel")

    def answer(c, p, prompt, delta):
        a.calls.append(prompt)
        return json.dumps(
            [
                {"dimension": "文风", "claim": "短句", "quote": "雾"},
                {"dimension": "世界观", "claim": "推断", "quote": "虚构"},
            ]
        ), {}

    monkeypatch.setattr(provider, "complete", answer)
    tick()
    u = st + "/runs/" + t["run_id"]
    assert a.call("GET", u)["status"] == "completed"
    report = a.call("GET", u + "/report")
    from tests.conftest import Author

    other = Author("no_study_access")
    verified = next(row for row in report["findings"] if row["evidence_ids"])
    for resource in [
        st,
        u,
        u + "/events",
        u + "/report",
        u + "/evidence/" + verified["evidence_ids"][0],
    ]:
        other.call("GET", resource, status=404)
    assert len(a.calls) == 2 and all("密信" not in text for text in a.calls)
    assert len(report["findings"]) == 4 and m.StudyEvidence.objects.count() == 2
    assert not m.Asset.objects.exists() and m.Project.objects.count() == 1
    a.call(
        "POST",
        u + "/notes",
        {"finding_id": verified["id"], "title": "手法", "body": "写景多用动词。"},
    )
    assert m.Asset.objects.count() == 1 and not m.ResourceGrant.objects.exists()
    with django_capture_on_commit_callbacks(execute=True):
        out = a.call("POST", u + "/exports", {})
    url = "/files/" + out["file_id"]
    assert "短句" in a.client.get("/api/v1" + url).content.decode()
    assert len(a.calls) == 2
    a.call("DELETE", st)
    a.call("GET", url, status=404)
    a.call("GET", u + "/report", status=404)
    saved = a.call("GET", "/resources?kind=study_note")["items"][0]
    assert saved["source_label"] == "来源已删除" and saved["body"] == "写景多用动词。"


def test_study_migration(model, monkeypatch, django_capture_on_commit_callbacks):
    from tests.conftest import Author

    a = model
    source = "第一章 雨\n雾起。不能自动携带的原件。"
    with django_capture_on_commit_callbacks(execute=True):
        study = a.call(
            "POST",
            "/studies",
            {"file": SimpleUploadedFile("study.txt", source.encode())},
            upload=True,
        )
    path = "/studies/" + study["study_id"]
    token = a.call("POST", path + "/preview", {"model_profile_id": a.profile})["preview_id"]
    a.call("POST", path + "/runs", {"preview_id": token}, 202)
    monkeypatch.setattr(
        provider,
        "complete",
        lambda *args: (json.dumps([{"dimension": "文风", "claim": "短句", "quote": "雾起"}]), {}),
    )
    tick()
    for include in (False, True):
        with django_capture_on_commit_callbacks(execute=True):
            out = a.call("POST", "/me/exports", {"include_study_source": include})
        raw = a.client.get("/api/v1/files/" + out["file_id"]).content
        assert ("不能自动携带".encode() in raw) == include and a.profile.encode() not in raw
        other = Author("reader" + str(include))
        with django_capture_on_commit_callbacks(execute=True):
            prev = other.call(
                "POST",
                "/me/restores/preview",
                {"file": SimpleUploadedFile("archive.json", raw)},
                upload=True,
            )
        with django_capture_on_commit_callbacks(execute=True):
            restored = other.call("POST", "/me/restores/" + prev["restore_id"] + "/commit", {})
        st = "/studies/" + restored["studies"][0]
        history = other.call("GET", st + "/runs")["items"][0]
        assert history["source_available"] is include
        assert (
            history["source_version"] == history["covered_count"] == history["selected_count"] == 1
        )
        rid = history["id"]
        u = st + "/runs/" + rid
        hit = other.call("GET", u + "/report")["findings"][0]
        assert hit["claim"] == "短句"
        other.call("GET", u + "/evidence/" + hit["evidence_ids"][0], status=200 if include else 404)
        assert not m.Outbox.objects.filter(owner_id=other.id).exists()


def test_resume_template_and_style(model, monkeypatch):
    from common.db import Problem

    a = model
    dim = a.call("POST", "/study-dimensions", {"name": "钩子", "question": "在何处兑现？"})
    template = {"title": "章末", "dimension_ids": [dim["id"]]}
    v = a.call("POST", "/study-templates", template)
    raw = "\n".join(f"第{i}章 同名\n片段{i}。" for i in range(1, 7))
    st = (
        "/studies/"
        + a.call(
            "POST",
            "/studies",
            {"file": SimpleUploadedFile("sample.txt", raw.encode())},
            upload=True,
        )["study_id"]
    )
    keys = [x["chapter_key"] for x in a.call("GET", st)["chapters"]]

    def complete(c, p, prompt, delta):
        a.calls.append(prompt)
        if len(a.calls) == 2:
            raise Problem(502, "model_error")
        return json.dumps([{"dimension": "钩子", "claim": "范围内未见兑现", "quote": "片段"}]), {}

    monkeypatch.setattr(provider, "complete", complete)
    token = a.call(
        "POST",
        st + "/preview",
        {
            "model_profile_id": a.profile,
            "template_version_id": v["id"],
            "scope": "selected",
            "chapter_ids": [keys[0], keys[4]],
        },
    )["preview_id"]
    u = st + "/runs/" + a.call("POST", st + "/runs", {"preview_id": token}, 202)["run_id"]
    tick()
    assert a.call("GET", u)["status"] == "failed"
    a.call("POST", u + "/retry", {"expected_generation": 1})
    tick()
    assert (
        a.call("GET", u)["status"] == "completed"
        and len(a.calls) == 3
        and all("片段3" not in x for x in a.calls)
    )
    other = a.call("PATCH", "/study-templates/" + v["id"], template)
    assert other["version"] == 2
    assert len(a.call("GET", u + "/report")["findings"]) == 2 and len(a.calls) == 3
    proposal = a.call("POST", u + "/style-proposals", {"method_text": "先藏后露"})
    a.call(
        "POST",
        "/style-proposals/" + proposal["id"] + "/decisions",
        {"project_id": a.p.split("/")[-1], "scene": "追逐", "decision": "approve"},
    )
    style = a.call("GET", a.p + "/style-profiles")["items"][0]
    payload = a.payload | {"style_profile_id": style["id"]}
    a.call("POST", a.b + "/tasks", payload, 404)
    a.call("POST", a.b + "/tasks", payload | {"scene": "追逐"}, 202)
    tick()
    assert "先藏后露" in a.calls[-1] and "片段" not in a.calls[-1]


def test_full_then_selected_and_late_deletion(model, monkeypatch):
    from domains.studies import DIMS

    a = model
    source = "\n".join("# 同名\n章节内容" + str(i) for i in range(1, 7))
    upload = a.call(
        "POST", "/studies", {"file": SimpleUploadedFile("three.txt", source.encode())}, upload=True
    )
    st = "/studies/" + upload["study_id"]
    chapters = a.call("GET", st)["chapters"]
    assert len(chapters) == 6
    keys = [x["chapter_key"] for x in chapters]

    def submit(ids=None):
        body = {"model_profile_id": a.profile}
        if ids:
            body.update(scope="selected", chapter_ids=ids)
        token = a.call("POST", st + "/preview", body)["preview_id"]
        return st + "/runs/" + a.call("POST", st + "/runs", {"preview_id": token}, 202)["run_id"]

    def respond(c, p, prompt, delta):
        text = json.loads(prompt)["text"]
        a.calls.append(text)
        return json.dumps(
            [{"dimension": name, "quote": text, "claim": "发现" + text} for name in DIMS]
        ), {}

    monkeypatch.setattr(provider, "complete", respond)
    whole = submit()
    tick()
    subset = submit([keys[0], keys[4]])
    tick()
    assert len(a.calls) == 8 and set(a.calls[6:]) == {"章节内容1", "章节内容5"}
    report = a.call("GET", subset + "/report")
    assert len(report["coverage"]) == 2 and len(report["findings"]) == 12
    assert "章节内容3" not in str(report) and "章节内容3" in str(a.call("GET", whole + "/report"))
    assert (
        len(a.calls) == 8 and m.Project.objects.count() == 1 and not m.WritingDelta.objects.exists()
    )

    def delete_during_call(c, p, prompt, delta):
        a.call("DELETE", st)
        return respond(c, p, prompt, delta)

    monkeypatch.setattr(provider, "complete", delete_during_call)
    late = submit([keys[0]])
    tick()
    assert not m.StudyReport.objects.filter(run_id=late.split("/")[-1]).exists()
    a.call("GET", late + "/report", status=404)


def test_reference_documents_and_manifest(author):
    from io import BytesIO
    from zipfile import ZipFile

    a = author
    buf = BytesIO()
    with ZipFile(buf, "w") as doc:
        doc.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:t>第一章 雨</w:t></w:p><w:p><w:t>送行。</w:t></w:p></w:document>',
        )
    result = a.call(
        "POST", "/studies", {"file": SimpleUploadedFile("渡口.docx", buf.getvalue())}, upload=True
    )
    assert len(result["manifest"]) == 1
    url = "/studies/" + result["study_id"]
    data = {"chapters": [result["manifest"][0] | {"title": "改章名"}]}
    a.call("PUT", url + "/manifest", data, etag='"' + result["version_id"] + '"')
    assert a.call("GET", url)["chapters"][0]["title"] == "改章名"
    assert m.StudyChapter.objects.filter(title="改章名").get().text_ref == "送行。"
    assert not m.ModelCall.objects.exists()
    a.call("POST", "/studies", {"file": SimpleUploadedFile("空.txt", b" ")}, 422, upload=True)
    assert m.Study.objects.count() == 1


def test_partial_coverage_and_export_cleanup(
    model, monkeypatch, settings, django_capture_on_commit_callbacks
):
    from common.db import Problem

    a = model
    raw = ("# 开篇\n" + "雪" * 5990 + "\n青灯照在窗前。落雪盖住房顶。\n# 转折\n再回首。").encode()
    doc = a.call("POST", "/studies", {"file": SimpleUploadedFile("sample.md", raw)}, upload=True)
    path = "/studies/" + doc["study_id"]
    keys = [x["chapter_key"] for x in a.call("GET", path)["chapters"]]
    dim = a.call(
        "POST",
        "/study-dimensions",
        {
            "name": "开头",
            "question": "如何起笔？",
            "example": "借景开篇",
            "output_schema": {"效果": "文字"},
        },
    )
    template = a.call("POST", "/study-templates", {"title": "结构", "dimension_ids": [dim["id"]]})
    params = {
        "model_profile_id": a.profile,
        "dimensions": [],
        "template_version_id": template["id"],
    }
    info = a.call("POST", path + "/preview", params)
    run = a.call("POST", path + "/runs", {"preview_id": info["preview_id"]}, 202)
    url = path + "/runs/" + run["run_id"]

    def reply(c, p, prompt, delta):
        body = json.loads(prompt)
        a.calls.append(body)
        if len(a.calls) == 2:
            raise Problem(502, "model_error")
        return json.dumps(
            [
                {
                    "dimension": "开头",
                    "claim": "以景入题",
                    "quote": body["text"][:4],
                    "exercise": "试写一场雨",
                }
            ]
        ), {}

    monkeypatch.setattr(provider, "complete", reply)
    assert tick() and a.call("GET", url)["status"] == "failed"
    partial = a.call("GET", url + "/report")
    assert partial["partial"] and not partial["coverage"] and partial["completed_parts"] == 1
    assert len(partial["gaps"]) == 2 and len(partial["findings"]) == 1
    assert partial["findings"][0]["exercise"] == "试写一场雨"
    assert a.calls[0]["text"].endswith("\n") and a.calls[1]["text"].startswith("青灯")
    assert info["model_name"] == "demo" and info["endpoint"].endswith("/v1")
    assert a.calls[0]["templates"] == info["templates"] and "借景开篇" in str(info["templates"])
    assert a.call("GET", path + "/runs")["items"][0]["status"] == "failed"
    out = a.call("POST", url + "/exports", {})
    file = m.FileObject.objects.get(id=out["file_id"])
    exported = settings.FILES / file.storage_key
    assert "未完成" in exported.read_text() and len(a.calls) == 2
    a.call("POST", url + "/retry", {"expected_generation": 1})
    assert tick()
    full = a.call("GET", url + "/report")
    assert full["coverage"] == keys and not full["partial"] and not full["gaps"]
    assert len(full["findings"]) == 3 and len(a.calls) == 4
    ev = a.call("GET", url + "/evidence/" + full["findings"][1]["evidence_ids"][0])
    assert ev["range_start"] == 5991 and ev["quote"] == "青灯照在"
    with django_capture_on_commit_callbacks(execute=True):
        a.call("DELETE", path)
    assert not exported.exists() and not m.StudyEvidence.objects.filter(is_deleted=False).exists()
    assert not m.StudyItem.objects.exclude(result_ref=None).exists()


def test_pause_late_resume_and_frozen_report(model, monkeypatch):
    a = model
    raw = "# 春\n潮生。\n# 夏\n蝉鸣。\n# 秋\n叶落。".encode()
    doc = a.call("POST", "/studies", {"file": SimpleUploadedFile("三季.md", raw)}, upload=True)
    st = "/studies/" + doc["study_id"]
    preview = a.call("POST", st + "/preview", {"model_profile_id": a.profile})
    run = a.call("POST", st + "/runs", {"preview_id": preview["preview_id"]}, 202)
    url = st + "/runs/" + run["run_id"]
    seen = []

    def reply(c, p, prompt, delta):
        text = json.loads(prompt)["text"]
        a.calls.append(text)
        if len(a.calls) == 2:
            a.call("POST", url + "/pause", {"expected_generation": 1})
            seen.append(a.call("GET", url + "/report"))
            a.call("POST", url + "/resume", {"expected_generation": 1}, 409)
        if len(a.calls) == 4:
            seen.append(a.call("GET", url + "/report"))
        return json.dumps([{"dimension": "文风", "claim": text, "quote": text}]), {}

    monkeypatch.setattr(provider, "complete", reply)
    assert tick() and a.call("GET", url)["status"] == "paused"
    paused = a.call("GET", st + "/runs")["items"][0]
    assert paused["covered_count"] == 1 and paused["selected_count"] == 3
    a.call("POST", url + "/resume", {"expected_generation": 1})
    assert tick() and a.call("GET", url)["status"] == "completed"
    assert a.calls == ["潮生。", "蝉鸣。", "蝉鸣。", "叶落。"]
    first = a.call("GET", url + "/report?generation=1")
    assert seen == [first, first] and first["partial"] and first["completed_parts"] == 1
    history = a.call("GET", st + "/runs")["items"][0]
    assert history["report_generations"] == [2, 1]
    assert history["covered_count"] == history["selected_count"] == 3
    assert first["statistics"]["characters"] == 3
    assert first["coverage"] == preview["keys"][:1] and len(first["gaps"]) == 2
    complete = a.call("GET", url + "/report")
    assert (
        complete["generation"] == 2 and not complete["partial"] and len(complete["findings"]) == 3
    )
    a.call("GET", url + "/report?generation=3", status=404)
    assert m.StudyReport.objects.count() == 2 and m.ModelCall.objects.count() == 4


def test_study_manifest_change_during_call(model, monkeypatch):
    a = model
    doc = a.call(
        "POST",
        "/studies",
        {"file": SimpleUploadedFile("篇.txt", "第一章 序\n钟鸣。".encode())},
        upload=True,
    )
    path = "/studies/" + doc["study_id"]
    p = a.call("POST", path + "/preview", {"model_profile_id": a.profile})
    run = a.call("POST", path + "/runs", {"preview_id": p["preview_id"]}, 202)

    def late(*args):
        a.call(
            "PUT",
            path + "/manifest",
            {"chapters": doc["manifest"]},
            etag='"' + doc["version_id"] + '"',
        )
        return json.dumps([{"dimension": "文风", "claim": "迟到", "quote": "钟鸣"}]), {}

    monkeypatch.setattr(provider, "complete", late)
    assert tick() and a.call("GET", path + "/runs/" + run["run_id"])["status"] == "stale"
    assert not m.StudyReport.objects.exists()
    a.call("POST", path + "/runs", {"preview_id": p["preview_id"]}, 409)


def test_study_snapshot_failure_does_not_strand_task(model, monkeypatch):
    from domains import studies

    a = model
    doc = a.call(
        "POST",
        "/studies",
        {"file": SimpleUploadedFile("一.txt", "序章\n出航。".encode())},
        upload=True,
    )
    st = "/studies/" + doc["study_id"]
    token = a.call("POST", st + "/preview", {"model_profile_id": a.profile})["preview_id"]
    run = a.call("POST", st + "/runs", {"preview_id": token}, 202)

    def fail(*args):
        raise ValueError("invalid fragment")

    original = studies.snapshot
    monkeypatch.setattr(studies, "snapshot", fail)
    monkeypatch.setattr(
        provider,
        "complete",
        lambda *args: (json.dumps([{"dimension": "文风", "claim": "短句", "quote": "出航"}]), {}),
    )
    assert tick() and m.Task.objects.get().status == "failed"
    monkeypatch.setattr(studies, "snapshot", original)
    a.call("POST", st + "/runs/" + run["run_id"] + "/retry", {"expected_generation": 1})
    assert (
        tick() and m.Task.objects.get().status == "completed" and m.ModelCall.objects.count() == 1
    )


def test_partial_docx_portability(model, monkeypatch):
    from io import BytesIO
    from zipfile import ZipFile

    from tests.conftest import Author

    a = model
    buf = BytesIO()
    with ZipFile(buf, "w") as doc:
        rows = "".join(
            f"<w:p><w:t>{v}</w:t></w:p>" for v in ["第一章 雪", "落雪。", "第二章 晴", "晴空。"]
        )
        doc.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            + rows
            + "</w:document>",
        )
    upload = a.call(
        "POST", "/studies", {"file": SimpleUploadedFile("雪.docx", buf.getvalue())}, upload=True
    )
    path = "/studies/" + upload["study_id"]
    initial = a.call("POST", path + "/preview", {"model_profile_id": a.profile})
    job = a.call("POST", path + "/runs", {"preview_id": initial["preview_id"]}, 202)

    def reply(c, p, prompt, delta):
        return (
            json.dumps([{"dimension": "文风", "claim": "短句", "quote": "落雪"}])
            if "落雪" in prompt
            else "[]"
        ), {}

    monkeypatch.setattr(provider, "complete", reply)
    assert tick() and a.call("GET", path + "/runs/" + job["run_id"])["status"] == "failed"
    for include in (False, True):
        pkg = a.call(
            "POST", "/me/exports", {"include_books": False, "include_study_source": include}
        )
        raw = a.client.get("/api/v1/files/" + pkg["file_id"]).content
        other = Author("partial" + str(include))
        preview = other.call(
            "POST",
            "/me/restores/preview",
            {"file": SimpleUploadedFile("data.json", raw)},
            upload=True,
        )
        restore = other.call("POST", "/me/restores/" + preview["restore_id"] + "/commit", {})
        study = "/studies/" + restore["studies"][0]
        detail = other.call("GET", study)
        run = other.call("GET", study + "/runs")["items"][0]
        assert (
            detail["source_available"] == include
            and run["source_available"] == include
            and run["partial"]
        )
        keys = [r["chapter_key"] for r in detail["chapters"]]
        r = study + "/runs/" + run["id"]
        report = other.call("GET", r + "/report")
        assert (
            report["partial"]
            and report["coverage"] == keys[:1]
            and report["gaps"][0]["chapter_key"] == keys[1]
            and report["statistics"]["characters"] == 3
        )
        other.call(
            "GET",
            r + "/evidence/" + report["findings"][0]["evidence_ids"][0],
            status=200 if include else 404,
        )
        if include:
            other.call(
                "PUT",
                study + "/manifest",
                {"chapters": upload["manifest"]},
                etag='"' + detail["version_id"] + '"',
            )
        assert not m.Task.objects.filter(owner_id=other.id, status="queued").exists()


def test_study_explicit_encoding_and_restore(author):
    from tests.conftest import Author

    a = author
    for encoding in ("gb18030", "big5", "utf-16"):
        raw = "第一章 夜\n明月。".encode(encoding)
        result = a.call(
            "POST",
            "/studies?encoding=" + encoding,
            {"file": SimpleUploadedFile("月.txt", raw)},
            upload=True,
        )
        path = "/studies/" + result["study_id"]
        assert result["manifest"][0]["title"] == "第一章 夜"
        a.call(
            "PUT",
            path + "/manifest",
            {"chapters": result["manifest"]},
            etag='"' + result["version_id"] + '"',
        )
        assert (
            m.StudyChapter.objects.filter(study_id=result["study_id"], text_ref="明月。").count()
            == 2
        )
    a.call(
        "POST",
        "/studies?encoding=bogus",
        {"file": SimpleUploadedFile("月.txt", raw)},
        422,
        upload=True,
    )
    a.call(
        "POST",
        "/studies?encoding=gb18030",
        {"file": SimpleUploadedFile("月.pdf", raw)},
        422,
        upload=True,
    )
    pkg = a.call("POST", "/me/exports", {"include_books": False, "include_study_source": True})
    data = a.client.get("/api/v1/files/" + pkg["file_id"]).content
    b = Author("textreader")
    preview = b.call(
        "POST", "/me/restores/preview", {"file": SimpleUploadedFile("data.json", data)}, upload=True
    )
    ids = b.call("POST", "/me/restores/" + preview["restore_id"] + "/commit", {})["studies"]
    assert len(ids) == 3
    for key in ids:
        st = "/studies/" + key
        version = b.call("GET", st)["version_id"]
        b.call("PUT", st + "/manifest", {"chapters": result["manifest"]}, etag='"' + version + '"')
        assert m.StudyChapter.objects.filter(study_id=key, text_ref="明月。").count() == 3
    assert not m.ModelCall.objects.exists()


def test_live_study_only_completed_selected_parts(model, monkeypatch):
    from tests.conftest import Author

    a = model
    raw = ("# 一\n月光。夜深！\n# 二\n未选正文。\n# 三\n天亮。").encode()
    doc = a.call("POST", "/studies", {"file": SimpleUploadedFile("三.md", raw)}, upload=True)
    st = "/studies/" + doc["study_id"]
    keys = [x["chapter_key"] for x in a.call("GET", st)["chapters"]][::2]
    info = a.call(
        "POST",
        st + "/preview",
        {"scope": "selected", "chapter_ids": keys, "model_profile_id": a.profile},
    )
    job = a.call("POST", st + "/runs", {"preview_id": info["preview_id"]}, 202)
    path = st + "/runs/" + job["run_id"]
    other = Author("live_reader")
    other.call("GET", path + "/progress", status=404)
    captured = []

    def reply(conn, profile, prompt, delta):
        body = json.loads(prompt)
        a.calls.append(body["text"])
        captured.append(a.call("GET", path + "/progress"))
        assert not m.StudyReport.objects.exists()
        return json.dumps(
            [
                {
                    "dimension": "文风",
                    "claim": "短句",
                    "quote": "月光" if len(a.calls) == 1 else "假引文",
                }
            ]
        ), {}

    monkeypatch.setattr(provider, "complete", reply)
    assert tick() and len(captured) == 2
    assert not captured[0]["items"] and len(captured[1]["items"]) == 1
    first = captured[1]["items"][0]
    assert first["chapter_key"] == keys[0] and first["findings"][0]["quote"] == "月光"
    assert (
        first["findings"][0]["range_start"] == 0
        and "天亮" not in str(captured)
        and "未选正文" not in str(captured)
    )
    end = a.call("GET", path + "/progress?limit=1")
    assert end["next_cursor"] == 1
    second = a.call("GET", path + "/progress?cursor=1")["items"][0]["findings"][0]
    assert second["kind"] == "unsupported" and second["quote"] is None
    stat = a.call("GET", path + "/report")["statistics"]
    assert stat == {"characters": 9, "paragraphs": 2, "sentences": 3, "mean_sentence_length": 3.0}
    assert a.call("GET", st + "/runs")["items"][0]["report_generations"] == [1]
    assert len(a.calls) == 2 and m.StudyReport.objects.count() == 1


def test_study_statistics_span_long_paragraph(model, monkeypatch):
    a = model
    raw = ("# 夜\n" + "风" * 6002 + "！？”\n灯下。").encode()
    doc = a.call("POST", "/studies", {"file": SimpleUploadedFile("夜.md", raw)}, upload=True)
    st = "/studies/" + doc["study_id"]
    info = a.call("POST", st + "/preview", {"model_profile_id": a.profile})
    job = a.call("POST", st + "/runs", {"preview_id": info["preview_id"]}, 202)
    monkeypatch.setattr(
        provider, "complete", lambda *_: (json.dumps([{"dimension": "文风", "claim": "断句"}]), {})
    )
    assert tick()
    report = a.call("GET", st + "/runs/" + job["run_id"] + "/report")
    assert report["completed_parts"] == 2 and report["statistics"] == {
        "characters": 6008,
        "paragraphs": 2,
        "sentences": 2,
        "mean_sentence_length": 3004.0,
    }


def test_private_study_reparse_and_change_conflict(author):
    from tests.conftest import Author

    a = author
    text = "第一章 风\r\n廊下。\r\n钟响。"
    result = a.call(
        "POST",
        "/studies?encoding=gb18030",
        {"file": SimpleUploadedFile("钟声.txt", text.encode("gb18030"))},
        upload=True,
    )
    url = "/studies/" + result["study_id"] + "/manifest"
    data = a.call("GET", url)
    assert (
        data["lines"] == ["第一章 风", "廊下。", "钟响。"]
        and data["chapters"] == result["manifest"]
    )
    Author("reader_other").call("GET", url, status=404)
    etag = '"' + data["version_id"] + '"'
    body = {"chapters": [data["chapters"][0] | {"title": "风来"}]}
    a.call("PUT", url, body, etag=etag)
    a.call("PUT", url, body, 412, etag=etag)
    assert a.call("GET", url)["version_id"] != data["version_id"]


def test_history_preserves_selected_chapter_titles_after_reparse(model):
    from tests.conftest import Author

    a = model
    raw = "# 海面\n🌊船过。\n# 暗线\n无关内容。\n# 海面\n离岸。"
    upload = a.call(
        "POST", "/studies", {"file": SimpleUploadedFile("海.md", raw.encode())}, upload=True
    )
    path = "/studies/" + upload["study_id"]
    chapters = a.call("GET", path)["chapters"]
    selected = [chapters[0], chapters[2]]
    preview = a.call(
        "POST",
        path + "/preview",
        {
            "scope": "selected",
            "chapter_ids": [ch["chapter_key"] for ch in reversed(selected)],
            "model_profile_id": a.profile,
        },
    )
    assert preview["source_characters"] == len("🌊船过。离岸。")
    job = a.call("POST", path + "/runs", {"preview_id": preview["preview_id"]}, 202)
    url = path + "/runs/" + job["run_id"]
    boundaries = upload["manifest"]
    boundaries[0]["title"] = "改名"
    a.call(
        "PUT", path + "/manifest", {"chapters": boundaries}, etag='"' + upload["version_id"] + '"'
    )
    history = a.call("GET", path + "/runs")["items"][0]
    assert history["source_version"] == 1
    assert history["selected_count"] == 2 and history["covered_count"] is None
    state = a.call("GET", url)
    assert state["chapters"] == [
        {k: ch[k] for k in ("chapter_key", "ordinal", "title")} for ch in selected
    ]
    assert "船过" not in str(state) and "暗线" not in str(state)
    other = Author("different_reader")
    other.call("GET", path + "/runs", status=404)
    other.call("GET", url, status=404)
    assert not a.calls


def test_study_linked_evidence_is_frozen_ordered_and_scoped(
    model, monkeypatch, django_capture_on_commit_callbacks
):
    from tests.conftest import Author

    a = model
    raw = """第一章 夜渡
他藏起缺角铜钱。
第二章 禁区
门上有缺角铜钱。
第三章 归来
她用缺角铜钱打开暗格。"""
    doc = a.call(
        "POST", "/studies", {"file": SimpleUploadedFile("links.txt", raw.encode())}, upload=True
    )
    st = "/studies/" + doc["study_id"]
    keys = [x["chapter_key"] for x in a.call("GET", st)["chapters"]]
    dim = "伏笔与回收"

    def answer(c, p, prompt, delta):
        data = json.loads(prompt)
        a.calls.append(data["text"])
        assert "setup" in data["task"] and "payoff" in data["task"]
        n = data["chapter"]
        return json.dumps(
            [
                {
                    "dimension": dim,
                    "claim": "藏钱" if n == 1 else "用钱",
                    "quote": data["text"],
                    "kind": "observation",
                    "role": "setup" if n == 1 else "payoff",
                    "clue": "缺角铜钱",
                }
            ]
        ), {}

    def analyze(ordinals):
        params = {
            "scope": "selected",
            "chapter_ids": [keys[n - 1] for n in ordinals],
            "dimensions": [dim],
            "model_profile_id": a.profile,
        }
        preview = a.call("POST", st + "/preview", params)
        t = a.call("POST", st + "/runs", {"preview_id": preview["preview_id"]}, 202)
        assert tick()
        url = st + "/runs/" + t["run_id"]
        return url, a.call("GET", url + "/report")

    monkeypatch.setattr(provider, "complete", answer)
    url, report = analyze([3, 1])
    assert len(a.calls) == 2 and all("门上" not in text for text in a.calls)
    assert len(report["findings"]) == 3
    (linked,) = [x for x in report["findings"] if len(x["evidence_ids"]) == 2]
    assert linked["kind"] == "inference" and "缺角铜钱" in linked["claim"]
    assert linked["evidence_chapters"] == [keys[0], keys[2]]
    other = Author("linkreader")
    for i, pk in enumerate(linked["evidence_ids"]):
        path = url + "/evidence/" + pk
        assert a.call("GET", path)["quote"] == a.calls[i]
        other.call("GET", path, status=404)
    with django_capture_on_commit_callbacks(execute=True):
        out = a.call("POST", url + "/exports", {})
    content = a.client.get("/api/v1/files/" + out["file_id"]).content.decode()
    assert "推断" in content and "门上" not in content and all(text in content for text in a.calls)
    _, first = analyze([1])
    assert "范围内未见回收" in first["findings"][0]["claim"]
    _, ambiguous = analyze([1, 2, 3])
    assert not any(len(row["evidence_ids"]) > 1 for row in ambiguous["findings"])
    assert a.call("GET", url + "/report") == report and len(a.calls) == 6


def test_study_clue_requires_supported_unambiguous_occurrences(model, monkeypatch):
    a = model
    raw = """第一章 雨
门闩。铜锁。铜锁。
第二章 晴
门闩。铜锁。"""
    doc = a.call(
        "POST", "/studies", {"file": SimpleUploadedFile("rain.txt", raw.encode())}, upload=True
    )
    st = "/studies/" + doc["study_id"]
    preview = a.call("POST", st + "/preview", {"model_profile_id": a.profile})
    t = a.call("POST", st + "/runs", {"preview_id": preview["preview_id"]}, 202)

    def answer(c, p, prompt, delta):
        first = json.loads(prompt)["chapter"] == 1
        return json.dumps(
            [
                {
                    "dimension": "伏笔与回收",
                    "kind": "observation",
                    "claim": "线索",
                    "quote": quote,
                    "role": role,
                    "clue": clue,
                }
                for quote, role, clue in [
                    ("门闩。", "payoff" if first else "setup", "门闩"),
                    ("铜锁。", "setup" if first else "payoff", "铜锁"),
                    ("门闩。", "setup" if first else "payoff", "书外线索"),
                    ("门闩。" if first else "门闩不见了", "setup" if first else "payoff", "门闩。"),
                    ("门闩。", "setup", ["错误格式"]),
                ]
            ]
        ), {}

    monkeypatch.setattr(provider, "complete", answer)
    assert tick()
    report = a.call("GET", st + "/runs/" + t["run_id"] + "/report")
    assert len(report["findings"]) == 10
    assert all(len(row["evidence_chapters"]) <= 1 for row in report["findings"])
    assert any(
        row["kind"] == "unsupported" and not row["evidence_chapters"] for row in report["findings"]
    )


def test_linked_evidence_retry_and_library_backup(
    model, monkeypatch, django_capture_on_commit_callbacks
):
    from common.db import Problem
    from tests.conftest import Author

    a = model
    raw = """第一章 失物
她捡到旧钥匙。
第二章 重逢
他用旧钥匙开门。"""
    with django_capture_on_commit_callbacks(execute=True):
        doc = a.call(
            "POST", "/studies", {"file": SimpleUploadedFile("links.txt", raw.encode())}, upload=True
        )
    st = "/studies/" + doc["study_id"]
    params = {"model_profile_id": a.profile, "dimensions": ["伏笔与回收"]}
    preview = a.call("POST", st + "/preview", params)
    job = a.call("POST", st + "/runs", {"preview_id": preview["preview_id"]}, 202)
    url = st + "/runs/" + job["run_id"]

    def reply(c, p, prompt, delta):
        data = json.loads(prompt)
        a.calls.append(data["chapter"])
        if len(a.calls) == 2:
            raise Problem(502, "model_error")
        return json.dumps(
            [
                {
                    "dimension": "伏笔与回收",
                    "claim": "线索",
                    "role": "setup" if data["chapter"] == 1 else "payoff",
                    "clue": "旧钥匙",
                    "quote": data["text"],
                }
            ]
        ), {}

    monkeypatch.setattr(provider, "complete", reply)
    assert tick()
    first = a.call("GET", url + "/report")
    assert first["partial"] and "范围内未见回收" in first["findings"][0]["claim"]
    a.call("POST", url + "/retry", {"expected_generation": 1})
    assert tick() and a.calls == [1, 2, 2]
    assert a.call("GET", url + "/report?generation=1") == first
    assert not a.call("GET", url + "/report")["partial"]
    for include in (False, True):
        with django_capture_on_commit_callbacks(execute=True):
            pkg = a.call(
                "POST", "/me/exports", {"include_books": False, "include_study_source": include}
            )
        raw = a.client.get("/api/v1/files/" + pkg["file_id"]).content
        other = Author("links_restore_" + str(include))
        with django_capture_on_commit_callbacks(execute=True):
            prev = other.call(
                "POST",
                "/me/restores/preview",
                {"file": SimpleUploadedFile("links.json", raw)},
                upload=True,
            )
            copy = other.call("POST", "/me/restores/" + prev["restore_id"] + "/commit", {})
        study = "/studies/" + copy["studies"][0]
        new_url = study + "/runs/" + other.call("GET", study + "/runs")["items"][0]["id"]
        rows = other.call("GET", new_url + "/report")["findings"]
        (pair,) = [row for row in rows if len(row["evidence_ids"]) == 2]
        assert pair["evidence_chapters"] == [
            ch["chapter_key"] for ch in other.call("GET", new_url)["chapters"]
        ]
        assert set(pair["evidence_chapters"]).isdisjoint(first["coverage"])
        for idx, key in enumerate(pair["evidence_ids"]):
            data = other.call("GET", new_url + "/evidence/" + key, status=200 if include else 404)
            if include:
                assert data["quote"] == ["她捡到旧钥匙。", "他用旧钥匙开门。"][idx]
        assert len(other.call("GET", new_url + "/report?generation=1")["findings"]) == 1
        assert a.calls == [1, 2, 2]
