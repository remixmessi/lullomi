from django.core.files.uploadedfile import SimpleUploadedFile

from domains import models as m
from tests.conftest import Author


def test_import(author, django_capture_on_commit_callbacks):
    a = author
    raw = "第一章 梦\n船进港了。\n第二章 灯\n雾散了。"
    with django_capture_on_commit_callbacks(execute=True):
        j = a.call(
            "POST",
            a.p + "/imports/preview",
            {"file": SimpleUploadedFile("demo.txt", raw.encode())},
            upload=True,
        )
    assert len(j["chapters"]) == 2
    path = a.p + "/imports/" + j["id"] + "/commit"
    a.call("POST", path, {"chapters": j["chapters"]}, key="import")
    a.call("POST", path, {"chapters": j["chapters"]}, key="import")
    assert (
        len(a.call("GET", a.b + "/search?q=港")["items"]) == 1 and not m.ModelCall.objects.exists()
    )
    with django_capture_on_commit_callbacks(execute=True):
        out = a.call("POST", a.p + "/exports", {"format": "txt"})
    u = "/files/" + out["file_id"]
    Author("other").call("GET", u, status=404)
    assert "雾散了" in a.client.get("/api/v1" + u).content.decode()
    a.call("DELETE", a.p)
    a.call("GET", u, status=404)


def test_cancel_empty_import_project_rechecks_content_under_lock(author):
    a = author
    book = a.call("POST", "/projects", {"title": "待导入作品"}, 201)
    path = "/projects/" + book["id"] + "/imports/cancel-empty"
    etag = '"' + str(book["lock_version"]) + '"'
    a.call("DELETE", path, {}, etag=etag)
    assert not m.Project.objects.filter(id=book["id"], is_deleted=False).exists()

    book = a.call("POST", "/projects", {"title": "已有正文"}, 201)
    project = "/projects/" + book["id"]
    chapters = project + "/branches/" + book["main_branch_id"] + "/chapters"
    chapter = a.call(
        "POST",
        chapters,
        {"title": "第一章"},
        201,
    )
    draft_path = chapters + "/" + chapter["id"] + "/draft"
    draft = a.call("GET", draft_path)
    a.call("PUT", draft_path, {"plain_text": "保留内容"}, etag=draft["etag"])
    fresh = a.call("GET", project)
    a.call("DELETE", project + "/imports/cancel-empty", {}, 409, etag=f'"{fresh["lock_version"]}"')
    assert m.Project.objects.filter(id=book["id"], is_deleted=False).exists()


def test_private_documents(author):
    import io
    import zipfile

    a = author

    def archive(rows):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            for name, text in rows.items():
                z.writestr(name, text)
        return data.getvalue()

    def upload(path, name, raw, status=200):
        return a.call("POST", path, {"file": SimpleUploadedFile(name, raw)}, status, upload=True)

    raw = archive(
        {
            "word/document.xml": '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:p><w:r><w:t>潮音</w:t></w:r></w:p></w:document>'
        }
    )
    assert upload("/resources/upload", "a.docx", raw)["body"] == "潮音"
    upload("/resources/upload", "a.pdf", b"not a pdf", 422)
    skill = upload(
        "/skills/upload", "a.zip", archive({"SKILL.md": "写短句", "references/example.txt": "例句"})
    )
    assert "例句" in skill["definition"]["text"]
    for name in ["run.py", "../example.txt"]:
        upload("/skills/upload", "bad.zip", archive({"SKILL.md": "示例", name: "不执行"}), 422)
    assert m.SkillVersion.objects.count() == 1


def test_file_rollback(author, settings, monkeypatch):
    from pathlib import Path

    import pytest

    from common.db import Problem, actor
    from domains.files import store

    with pytest.raises(RuntimeError), actor(author.id):
        row = store(author.id, b"fixture")
        assert (settings.FILES / row.storage_key).is_file()
        raise RuntimeError
    assert not (settings.FILES / row.storage_key).exists()

    def fail(*args):
        raise OSError

    monkeypatch.setattr(Path, "replace", fail)
    with pytest.raises(Problem, match="file_write_failed"), actor(author.id):
        store(author.id, b"fixture")
    assert not m.FileObject.objects.exists() and not list((settings.FILES / author.id).iterdir())


def test_text_and_empty_pdf(author):
    from io import BytesIO

    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    def upload(with_text):
        writer = PdfWriter()
        writer.add_blank_page(width=300, height=200)
        page = writer.add_blank_page(width=300, height=200)
        if with_text:
            font = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                }
            )
            page[NameObject("/Resources")] = DictionaryObject(
                {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
            )
            stream = DecodedStreamObject()
            stream.set_data(b"BT /F1 12 Tf 24 100 Td (harbor) Tj ET")
            page[NameObject("/Contents")] = stream
        buf = BytesIO()
        writer.write(buf)
        study = author.call(
            "POST",
            "/studies",
            {"file": SimpleUploadedFile("test.pdf", buf.getvalue())},
            200 if with_text else 422,
            upload=True,
        )
        if with_text:
            url = "/studies/" + study["study_id"]
            author.call(
                "PUT",
                url + "/manifest",
                {"chapters": study["manifest"]},
                etag='"' + study["version_id"] + '"',
            )
            assert "harbor" in m.StudyChapter.objects.order_by("-created_at").first().text_ref
            package = author.call(
                "POST", "/me/exports", {"include_study_source": True, "include_books": False}
            )
            payload = author.client.get("/api/v1/files/" + package["file_id"]).content
            other = Author("restored_pdf")
            preview = other.call(
                "POST",
                "/me/restores/preview",
                {"file": SimpleUploadedFile("restore.json", payload)},
                upload=True,
            )
            restored = other.call("POST", "/me/restores/" + preview["restore_id"] + "/commit", {})
            dest = "/studies/" + restored["studies"][0]
            detail = other.call("GET", dest)
            assert detail["source_available"]
            other.call(
                "PUT",
                dest + "/manifest",
                {"chapters": study["manifest"]},
                etag='"' + detail["version_id"] + '"',
            )
            assert (
                "harbor"
                in m.StudyChapter.objects.filter(owner_id=other.id)
                .order_by("-created_at")
                .first()
                .text_ref
            )
        return author.call(
            "POST",
            "/resources/upload",
            {"file": SimpleUploadedFile("test.pdf", buf.getvalue())},
            200 if with_text else 422,
            upload=True,
        )

    document = upload(True)
    assert document["body"].strip() == "harbor"
    author.call(
        "PUT", "/resources/" + document["id"] + "/grants", {"project_id": author.p.split("/")[-1]}
    )
    match = author.call("GET", author.b + "/resources/search?q=harbor")["items"][0]
    assert match["page"] == 2 and match["paragraph"] == 1
    assert upload(False)["code"] == "no_text"


def test_text_roundtrip_and_append_choices(author):
    a = author
    text = "雾散。\n第一章 梦\n这里是正文。\n"
    a.call("PUT", a.c + "/draft", {"plain_text": text}, etag=a.call("GET", a.c + "/draft")["etag"])
    other = a.call("POST", a.b + "/chapters", {"title": "归途，雾尽"}, 201)["id"]
    export = a.call("POST", a.p + "/exports", {"format": "txt"})
    raw = a.client.get("/api/v1/files/" + export["file_id"]).content

    def preview(raw):
        return a.call(
            "POST",
            a.p + "/imports/preview",
            {"file": SimpleUploadedFile("pre.txt", raw)},
            upload=True,
        )

    p = preview(raw)
    assert [r["title"] for r in p["chapters"]] == ["序", "归途，雾尽"]
    job = a.p + "/imports/" + p["id"]
    assert a.call("POST", job + "/compare", {})["items"][0]["matches"] == [a.ch]
    a.call("POST", job + "/commit", {"chapters": p["chapters"]}, 409)
    rows = p["chapters"]
    rows[0].update(action="skip")
    c = a.b + "/chapters/" + other
    rows[1].update(action="revision", chapter_id=other, etag=a.call("GET", c + "/draft")["etag"])
    assert a.call("POST", job + "/commit", {"chapters": rows})["chapter_ids"] == [other]
    target = a.call("POST", "/projects", {"title": "空书"}, 201)
    a.p = "/projects/" + target["id"]
    p = preview(raw)
    ids = a.call("POST", a.p + "/imports/" + p["id"] + "/commit", {"chapters": p["chapters"]})[
        "chapter_ids"
    ]
    url = a.p + "/branches/" + target["main_branch_id"] + "/chapters/" + ids[0] + "/draft"
    assert a.call("GET", url)["plain_text"] == text
    export = a.call("POST", a.p + "/exports", {"format": "txt"})
    assert a.client.get("/api/v1/files/" + export["file_id"]).content == raw


def test_skill_directory_preview_and_export(author):
    import base64
    import io
    import zipfile

    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as out:
        out.writestr("SKILL.md", "听潮")
        out.writestr("references/示范.md", "两声汽笛")
        out.writestr("私记.txt", "不送审")
        out.writestr("scripts/check.py", "不读取")
    preview = author.call(
        "POST",
        "/skills/preview",
        {"file": SimpleUploadedFile("样例.zip", data.getvalue())},
        upload=True,
    )
    assert preview["excluded"] == ["scripts/check.py"] and "不读取" not in str(preview)
    assert not m.SkillVersion.objects.exists()
    v = author.call(
        "POST", "/skills/import", {"title": "海港", "definition": preview["definition"]}
    )
    path = "/skills/" + v["id"]
    assert author.call("POST", path + "/export", {})["definition"] == {"text": "听潮"}
    pick = {"files": ["references/示范.md"]}
    package = author.call("POST", path + "/export", pick)
    assert package["definition"]["files"] == {"references/示范.md": "两声汽笛"}
    author.call("POST", path + "/submit", {"files": ["不存在.txt"]}, 422)
    author.call("POST", path + "/submit", pick)
    assert m.Submission.objects.get().sanitized_package == package
    raw = author.call("POST", path + "/zip", pick)["archive"]
    with zipfile.ZipFile(io.BytesIO(base64.b64decode(raw))) as z:
        assert set(z.namelist()) == {"SKILL.md", "references/示范.md"}
        assert z.read("references/示范.md").decode() == "两声汽笛"
    for file in ["SKILL.md", "../错误.txt", "run.js", "./重复.md", "/绝对.txt", r"坏\路径.md"]:
        author.call(
            "POST",
            "/skills/import",
            {"title": "坏文件", "definition": {"text": "主文", "files": {file: "内容"}}},
            422,
        )
    assert m.SkillVersion.objects.count() == 1


def import_preview(a, text="第一章 风\n潮声"):
    return a.call(
        "POST",
        a.p + "/imports/preview",
        {"file": SimpleUploadedFile("book.txt", text.encode())},
        upload=True,
    )


def test_preview_cancel_and_committed_receipt(author, settings, django_capture_on_commit_callbacks):
    a = author
    job = import_preview(a)
    path = a.p + "/imports/" + job["id"]
    f = m.FileObject.objects.get(id=job["file_id"])
    assert f.expires_at and (settings.FILES / f.storage_key).is_file()
    Author("visitor").call("DELETE", path, status=404)
    with django_capture_on_commit_callbacks(execute=True):
        a.call("DELETE", path)
    assert not (settings.FILES / f.storage_key).exists()
    assert not m.FileObject.objects.filter(is_deleted=False).exists()
    a.call("DELETE", path)
    a.call("POST", path + "/commit", {"chapters": job["chapters"]}, 409)
    job = import_preview(a)
    path = a.p + "/imports/" + job["id"]
    body = {"chapters": job["chapters"], "finalized_count": 1}
    result = a.call("POST", path + "/commit", body, key="same")
    a.call("DELETE", path, status=409)
    assert result == a.call("POST", path + "/commit", body, key="same")
    assert m.FileObject.objects.get(pk=job["file_id"]).expires_at is None
    assert a.client.get("/api/v1/files/" + job["file_id"]).status_code == 200
    assert not m.WritingDelta.objects.exists()


def test_cancel_protects_nonempty_project(author):
    a = author
    p = a.call("POST", "/projects", {"title": "新书"}, 201)
    a.p = "/projects/" + p["id"]
    job = import_preview(a)
    a.call(
        "POST",
        a.p + "/branches/" + p["main_branch_id"] + "/chapters",
        {"title": "已在另一标签写作"},
        201,
    )
    url = a.p + "/imports/" + job["id"] + "?discard_empty=true"
    a.call("DELETE", url, status=409, etag=f'"{p["lock_version"]}"')
    a.call("GET", a.p)
    assert m.ImportJob.objects.get().status == "preview"


def test_expired_and_legacy_previews(author, settings, django_capture_on_commit_callbacks):
    from datetime import timedelta
    from unittest.mock import patch

    from django.utils.timezone import now

    from common.db import actor, change
    from domains.maintenance import expire_files

    a = author
    for legacy in (False, True):
        job = import_preview(a)
        path = a.p + "/imports/" + job["id"]
        obj = m.FileObject.objects.get(pk=job["file_id"])
        if legacy:
            with actor(a.id):
                change(obj, expires_at=None)
        later = now() + timedelta(days=2)
        with (
            patch("domains.maintenance.now", return_value=later),
            django_capture_on_commit_callbacks(execute=True),
        ):
            expire_files()
        assert not (settings.FILES / obj.storage_key).exists()
        a.call("POST", path + "/commit", {"chapters": job["chapters"]}, 409)
        a.call("POST", path + "/compare", {}, 409)


def test_append_count_only_new_and_undo_preserves_release(author):
    from tests.test_acceptance import finalize, save

    a = author
    save(a, a.c, "原文")
    rev = finalize(a, a.c)
    a.call("POST", a.c + "/releases", {"revision_id": rev, "channel": "手动"})
    job = import_preview(a, "# 序\n修订\n# 跳过\n跳过正文\n# 新增\n新增正文")
    first, skip, new = job["chapters"]
    first.update(action="revision", chapter_id=a.ch, etag=a.call("GET", a.c + "/draft")["etag"])
    skip.update(action="skip")
    new.update(action="new")
    path = a.p + "/imports/" + job["id"] + "/commit"
    body = {"chapters": [first, skip, new], "finalized_count": 1}
    a.call("POST", path, body | {"finalized_count": 2}, 422)
    assert a.call("GET", a.c + "/draft")["plain_text"] == "原文"
    out = a.call("POST", path, body)
    d = a.call("GET", a.c + "/draft")
    assert d["plain_text"] == "修订" and d["final_id"] == rev
    new_draft = a.call("GET", a.b + "/chapters/" + out["chapter_ids"][1] + "/draft")
    assert new_draft["final_id"] == new_draft["revision_id"]
    a.call("POST", a.b + "/chapter-operations/" + out["operation_id"] + "/undo", {})
    d = a.call("GET", a.c + "/draft")
    assert d["plain_text"] == "原文" and d["final_id"] == rev
    assert str(m.ReleaseRecord.objects.get().revision_id) == rev
    assert not m.WritingDelta.objects.exclude(origin="manual").exists()


def test_revision_only_rejects_finalization(author):
    from tests.test_acceptance import finalize, save

    a = author
    save(a, a.c, "初稿")
    rev = finalize(a, a.c)
    job = import_preview(a, "# 序\n新稿")
    draft = a.call("GET", a.c + "/draft")
    job["chapters"][0].update(action="revision", chapter_id=a.ch, etag=draft["etag"])
    path = a.p + "/imports/" + job["id"] + "/commit"
    body = {"chapters": job["chapters"]}
    result = a.call("POST", path, body | {"finalized_count": 1}, 422)
    assert result["code"] == "invalid_finalized_count"
    assert a.call("GET", a.c + "/draft") == draft
    a.call("POST", path, body)
    updated = a.call("GET", a.c + "/draft")
    assert updated["plain_text"] == "新稿" and updated["final_id"] == rev


def test_discard_requires_current_empty_project(author):
    a = author
    project = a.call("POST", "/projects", {"title": "新书"}, 201)
    a.p = "/projects/" + project["id"]
    job = import_preview(a)
    url = a.p + "/imports/" + job["id"] + "?discard_empty=true"
    for tag in (None, '"0"'):
        a.call("DELETE", url, status=412, etag=tag)
    import_preview(a)
    a.call("DELETE", url, status=409, etag=f'"{project["lock_version"]}"')
    a.call("GET", a.p)
    assert m.ImportJob.objects.filter(status="preview").count() == 2


def test_referenced_previews_survive_cleanup(author, settings, django_capture_on_commit_callbacks):
    from datetime import timedelta
    from unittest.mock import patch

    from django.utils.timezone import now

    from common.db import actor, add, change
    from domains.maintenance import expire_files

    a = author
    for mode in ("legacy", "current", "cancel"):
        job = import_preview(a)
        obj = m.FileObject.objects.get(pk=job["file_id"])
        with actor(a.id):
            if mode == "legacy":
                change(obj, expires_at=None)
            add(
                m.Asset,
                owner_id=a.id,
                kind="note",
                title="作者留存",
                file_id=obj.id,
                checksum=obj.checksum,
                tags=[],
            )
        with patch("domains.files.now", return_value=now() + timedelta(hours=25)):
            assert a.client.get("/api/v1/files/" + str(obj.id)).status_code == 200
        with patch("domains.maintenance.now", return_value=now() + timedelta(hours=23)):
            expire_files()
        assert m.ImportJob.objects.get(pk=job["id"]).status == "preview"
        with django_capture_on_commit_callbacks(execute=True):
            if mode == "cancel":
                a.call("DELETE", a.p + "/imports/" + job["id"])
            else:
                with patch("domains.maintenance.now", return_value=now() + timedelta(hours=25)):
                    expire_files()
                assert m.ImportJob.objects.get(pk=job["id"]).status == "expired"
        obj.refresh_from_db()
        assert not obj.is_deleted and obj.expires_at is None
        assert (settings.FILES / obj.storage_key).is_file()
        assert a.client.get("/api/v1/files/" + str(obj.id)).status_code == 200


def test_preview_download_before_maintenance(author):
    from datetime import timedelta
    from unittest.mock import patch

    from common.db import actor, change

    for legacy in (True, False):
        preview = import_preview(author)
        obj = m.FileObject.objects.get(pk=preview["file_id"])
        job = m.ImportJob.objects.get(pk=preview["id"])
        if legacy:
            with actor(author.id):
                change(obj, expires_at=None)
        deadline = obj.expires_at or job.created_at + timedelta(hours=24)
        url = "/api/v1/files/" + preview["file_id"]
        with patch("domains.files.now", return_value=deadline - timedelta(seconds=1)):
            assert author.client.get(url).status_code == 200
        with patch("domains.files.now", return_value=deadline):
            assert author.client.get(url).status_code == 404
            base = author.p + "/imports/" + preview["id"]
            author.call("POST", base + "/compare", {}, 409)
            author.call("POST", base + "/commit", {"chapters": preview["chapters"]}, 409)
