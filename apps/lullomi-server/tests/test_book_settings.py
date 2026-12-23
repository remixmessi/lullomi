from base64 import b64encode
from io import BytesIO

from common.db import actor
from domains import models as m
from domains.archive import install, pack, verify
from tests.conftest import Author


def picture():
    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (90, 120), "teal").save(buf, format="PNG")
    return b64encode(buf.getvalue()).decode()


def test_book_settings_reject_invalid_data_and_foreign_models(model):
    a = model
    for delta in (
        {"language": "unsupported"},
        {"status": "lost"},
        {"cover_base64": "TWFu"},
        {"word_target": -1},
        {"writer_model_id": "bad"},
    ):
        a.call("PATCH", a.p, {"title": "未保存", **delta}, 422)
    a.call("POST", "/projects", {"title": "伪装图片", "cover_base64": "TWFu"}, 422)
    assert m.Project.objects.count() == 1 and not m.FileObject.objects.exists()
    other = Author("someone").book()
    for field in ("writer_model_id", "review_model_id"):
        other.call("PATCH", other.p, {field: a.profile}, 404)
    current = a.call("GET", a.p)
    assert current["title"] == "灯下" and current["language"] == "zh-Hans"
    data = {
        "status": "completed",
        "genre": "悬疑",
        "language": "zh-Hant",
        "word_target": 30000,
        "writer_model_id": a.profile,
        "review_model_id": a.profile,
    }
    etag = '"' + str(current["lock_version"]) + '"'
    saved = a.call("PATCH", a.p, data, etag=etag)
    assert all(saved[k] == v for k, v in data.items())
    assert saved["auto_trigger"] == current["auto_trigger"] and not a.calls
    a.call("PATCH", a.p, {"title": "冲突"}, 412, etag=etag)
    assert a.call("GET", a.p + "/statistics")["goals"][0]["target"] == 30000
    updated = a.call("PATCH", a.p, {"writer_model_id": None, "genre": None, "word_target": None})
    assert (
        updated["writer_model_id"] is None
        and updated["word_target"] is None
        and updated["genre"] is None
    )
    assert updated["review_model_id"] == a.profile


def test_private_book_cover_replay_and_transfer(model):
    a = model
    data = {"title": "新书", "language": "ja", "cover_base64": picture()}
    row = a.call("POST", "/projects", data, 201, key="new-cover")
    assert row == a.call("POST", "/projects", data, 201, key="new-cover")
    assert m.FileObject.objects.count() == 1
    book = "/projects/" + row["id"]
    path = "/api/v1/files/" + row["cover_id"]
    assert a.call("GET", book)["language"] == "ja"
    assert a.call("GET", "/projects")["items"][0]["cover_id"] == row["cover_id"]
    response = a.client.get(path)
    assert response.status_code == 200 and response["Content-Type"] == "image/jpeg"
    assert response["Cache-Control"] == "no-store" and response.content.startswith(b"\xff\xd8")
    other = Author("someone")
    assert other.client.get(path).status_code == 404
    a.call(
        "PATCH", book, {"status": "paused", "writer_model_id": a.profile, "external_allowed": True}
    )
    with actor(a.id):
        blob = pack(a.id, row["id"])
    assert a.profile.encode() not in blob
    with actor(other.id):
        copy = install(other.id, verify(blob))["projects"][0]
    restored = other.call("GET", "/projects/" + copy)
    assert restored["language"] == "ja" and restored["status"] == "paused"
    assert not restored["external_allowed"] and restored["writer_model_id"] is None
    assert restored["cover_id"] != row["cover_id"]
    assert other.client.get("/api/v1/files/" + restored["cover_id"]).status_code == 200
    new = a.call("PATCH", book, {"cover_base64": picture()})
    assert a.client.get(path).status_code == 404
    assert a.call("PATCH", book, {"cover_base64": None})["cover_id"] is None
    assert a.client.get("/api/v1/files/" + new["cover_id"]).status_code == 404
    a.call("PATCH", a.p, {"cover_base64": picture()})
    ident = a.call("GET", a.p)["cover_id"]
    a.call("DELETE", a.p)
    assert a.client.get("/api/v1/files/" + ident).status_code == 404
