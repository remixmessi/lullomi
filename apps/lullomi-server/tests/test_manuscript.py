from domains import models as m
from tests.conftest import Author


def test_drafts(author):
    a = author
    u = a.c + "/draft"
    d = a.call("GET", u)
    body = {"plain_text": "那年\n下了雪。"}
    saved = a.call("PUT", u, body, key="a", etag=d["etag"])
    assert saved["word_count"] == 6 and saved == a.call("PUT", u, body, key="a", etag=d["etag"])
    a.call("PUT", u, {"plain_text": "改稿"}, 409, key="a", etag=d["etag"])
    a.call("PUT", u, body, 412, etag=d["etag"])
    for _ in range(2):
        a.call(
            "POST",
            a.c + "/finalizations",
            {"revision_id": saved["revision_id"]},
            etag=saved["etag"],
        )
    assert m.Finalization.objects.count() == 1
    Author("writer2").call("GET", u, status=404)
    a.call("DELETE", a.p)
    a.call("GET", u, status=404)


def test_csrf_and_accounts(author):
    a = author
    assert a.client.post("/api/v1/projects", {}, content_type="application/json").status_code == 403
    a.call("POST", "/admin/invites", {}, 403)
    code = a.call("POST", "/me/recovery-code/rotate", {"password": "Lullomi-demo-2026!"})["code"]
    body = {"token": code, "password": "restored-demo-password"}
    a.call("POST", "/auth/reset", body)
    a.call("GET", "/me", status=401)
    a.call("POST", "/auth/reset", body, 422)


def test_email_and_browser_session(author):
    a = author
    a.call("POST", "/auth/logout")
    form = {
        "username": "pen_name",
        "password": "synthetic-password",
        "email": "Pen@example.invalid",
    }
    uid = a.call("POST", "/auth/register", form, 201)["id"]
    sign_in = {"username": "PEN@example.invalid", "password": form["password"]}
    a.call("POST", "/auth/login", {**sign_in, "password": "wrong"}, 401)
    assert a.call("POST", "/auth/login", sign_in)["id"] == uid
    assert not a.client.session.get_expire_at_browser_close()
    for mode in ({"remember": False}, {"shared": True, "remember": True}):
        a.call("POST", "/auth/logout")
        assert a.call("POST", "/auth/login", sign_in | mode)["id"] == uid
        assert a.client.session.get_expire_at_browser_close()


def test_edit_profile_keeps_identity_and_checks_version(author):
    a = author
    old = a.call("GET", "/me")
    payload = {"display_name": " 江上 ", "avatar": "forest", "lock_version": old["lock_version"]}
    for extra in (
        {"is_staff": True},
        {"email": "other@example.invalid"},
        {"display_name": "  "},
        {"avatar": "other"},
    ):
        a.call("PATCH", "/me", payload | extra, 422)
    saved = a.call("PATCH", "/me", payload)
    assert saved["display_name"] == "江上" and saved["preferences"]["avatar"] == "forest"
    assert saved["username"] == old["username"] and saved["email"] == old["email"]
    assert (
        a.call("PATCH", "/me", payload | {"display_name": "断桥"}, 409)["code"]
        == "version_conflict"
    )
    assert saved == a.call("GET", "/me")
    assert "avatar" not in Author("other_writer").call("GET", "/me")["preferences"]


def test_author_changes_password_and_relogs(author):
    a = author
    old = "Lullomi-demo-2026!"
    new = "synthetic-new-password"
    other = Author("second_reader")
    other.call("POST", "/auth/logout")
    other.call("POST", "/auth/login", {"username": "writer", "password": old})
    code = a.call("POST", "/me/recovery-code/rotate", {"password": old})["code"]
    a.call("POST", "/me/password", {"current_password": "not-mine", "password": new}, 403)
    a.call("POST", "/me/password", {"current_password": old, "password": old}, 422)
    assert a.call("POST", "/me/password", {"current_password": old, "password": new})["ok"]
    a.call("GET", "/me", status=401)
    other.call("GET", "/me", status=401)
    a.call("POST", "/auth/reset", {"token": code, "password": old}, 422)
    a.call("POST", "/auth/login", {"username": "writer", "password": old}, 401)
    assert a.call("POST", "/auth/login", {"username": "writer", "password": new})["id"] == a.id


def test_recovery_code_checks_username_and_method_before_use(author):
    a = author
    code = a.call("POST", "/me/recovery-code/rotate", {"password": "Lullomi-demo-2026!"})["code"]
    form = {"token": code, "password": "synthetic-new-password", "method": "code"}
    a.call("POST", "/auth/reset", form, 422)
    a.call("POST", "/auth/reset", form | {"method": "email"}, 422)
    a.call("POST", "/auth/reset", form | {"username": "other"}, 422)
    a.call("GET", "/me")
    correct = form | {"username": " WRITER "}
    assert a.call("POST", "/auth/reset", correct)["ok"]
    a.call("GET", "/me", status=401)
    a.call("POST", "/auth/reset", correct, 422)
