from common.db import actor, change
from domains import models as m
from tests.conftest import Author
from worker.engine import tick


def test_resources(model):
    a = model
    r = a.call("POST", "/resources", {"title": "abc", "body": "不能泄漏的笔记"})
    grant = "/resources/" + r["id"] + "/grants"
    a.call("PUT", grant, {"project_id": a.p.split("/")[-1]})
    t = a.call("POST", a.b + "/tasks", a.payload | {"asset_ids": [r["id"]]}, 202)
    a.call("DELETE", grant + a.p.replace("/projects", ""))
    tick()
    assert not a.calls
    assert a.call("GET", a.b + "/tasks/" + t["id"])["status"] == "stale"


def test_share(author):
    a = author
    private = a.call("POST", "/agents", {"title": "校对", "definition": {"prompt": "仅供自用"}})[
        "id"
    ]
    u = "/workflows"
    flow = a.call(
        "POST",
        u,
        {
            "title": "复用",
            "definition": {
                "nodes": [
                    {
                        "id": "writer",
                        "type": "write_candidate",
                        "agent_version_id": private,
                        "prompt": "不可导出",
                    }
                ]
            },
        },
    )
    data = a.call("POST", u + "/" + flow["id"] + "/export", {})
    assert private not in str(data) and "不可导出" not in str(data) and "仅供自用" not in str(data)
    other = Author("new_author")
    other.call("POST", u + "/import", data)
    skill = a.call(
        "POST", "/skills", {"title": "短句", "definition": {"text": "短句营造紧张气氛。"}}
    )
    sid = a.call("POST", "/skills/" + skill["id"] + "/submit", {})["id"]
    assert not other.call("GET", "/public/skills")["items"]
    with actor(a.id):
        change(m.Account.objects.get(pk=a.id), is_staff=True)
    a.call("POST", "/admin/submissions/" + sid + "/decisions", {"approved": True})
    public = other.call("GET", "/public/skills")["items"][0]
    installed = other.call("POST", "/public/skills/" + public["id"] + "/install", {})
    assert installed["id"] != skill["id"] and installed["definition"] == skill["definition"]


def test_context_revoke(model):
    a = model
    fact = a.call("POST", a.b + "/facts", {"body": "只有作者知道的事实"})
    payload = a.payload | {"fact_ids": [fact["id"]]}
    preview = a.call("POST", a.b + "/context/preview", payload)
    assert "只有作者" in str(preview)
    assert "只有作者" not in str(
        a.call("POST", a.b + "/context/preview", payload | {"excluded_ids": [fact["id"]]})
    )
    a.call("POST", a.b + "/tasks", payload, 202)
    a.call("POST", a.b + "/facts/" + fact["id"] + "/revoke", {})
    tick()
    assert not a.calls and m.Task.objects.get().status == "stale"


def test_registration_and_admin(author, settings, django_capture_on_commit_callbacks, monkeypatch):
    monkeypatch.setattr("socket.getfqdn", lambda *args: "fixture.invalid")
    from django.core import mail

    a = author
    with actor(a.id):
        change(m.Account.objects.get(pk=a.id), is_staff=True)
    settings.EMAIL_HOST = "test"
    settings.DEFAULT_FROM_EMAIL = "test@example.invalid"
    a.call("PATCH", "/admin/policy", {"registration_mode": "invite", "verify_email": True})
    code = a.call("POST", "/admin/invites", {})["code"]
    data = {
        "username": "invited",
        "password": "only-fixtures-1",
        "email": "demo@example.invalid",
        "invite_code": code,
    }
    with django_capture_on_commit_callbacks(execute=True):
        a.call("POST", "/auth/register", data, 201)
    a.call("POST", "/auth/register", data | {"username": "again"}, 403)
    from django.test import Client

    other = Client(enforce_csrf_checks=True)
    other.get("/api/v1/auth/csrf")

    def post(url, body):
        return other.post(
            "/api/v1/auth/" + url,
            body,
            content_type="application/json",
            HTTP_X_CSRFTOKEN=other.cookies["csrftoken"].value,
        ).status_code

    login = {"username": "invited", "password": data["password"]}
    assert post("login", login) == 403
    assert post("verify", {"token": mail.outbox[-1].body}) == 200 and post("login", login) == 200
    a.call("PATCH", "/admin/policy", {"registration_mode": "closed", "verify_email": False})
    a.call("POST", "/auth/register", data | {"username": "blocked"}, 403)
    uid = str(m.Account.objects.get(username="invited").id)
    a.call("PATCH", "/admin/authors/" + uid, {"enabled": False})
    assert other.get("/api/v1/me").status_code == 401
    a.call("PATCH", "/admin/authors/" + uid, {"enabled": True})
    assert other.get("/api/v1/me").status_code == 401
    assert a.call("GET", "/admin/audit")["items"]


def test_target_change(model):
    a = model
    row = a.call("GET", "/connections")["items"][0]
    path = "/connections/" + row["id"]
    a.call("POST", a.b + "/tasks", a.payload, 202)
    changed = a.call(
        "PATCH",
        path,
        {
            "endpoint": row["endpoint"],
            "lock_version": row["lock_version"],
            "secret": "new-synthetic",
        },
    )
    a.call("POST", a.b + "/tasks", a.payload, 403)
    a.call("POST", path + "/authorize", {"endpoint": row["endpoint"], "endpoint_version": 1}, 409)
    a.call(
        "POST",
        path + "/authorize",
        {"endpoint": row["endpoint"], "endpoint_version": changed["endpoint_version"]},
    )
    tick()
    assert not a.calls and m.Task.objects.get().status == "stale"
    a.call("POST", a.b + "/tasks", a.payload, 202)
    tick()
    assert len(a.calls) == 1


def test_registration_matrix(author, settings, django_capture_on_commit_callbacks, monkeypatch):
    from django.core import mail

    monkeypatch.setattr("socket.getfqdn", lambda *args: "fixture.invalid")
    a = author
    with actor(a.id):
        change(m.Account.objects.get(pk=a.id), is_staff=True)
    settings.EMAIL_HOST = "test"
    settings.DEFAULT_FROM_EMAIL = "test@example.invalid"
    # 矩阵逐项测试策略，给同一测试客户端的 11 次注册留出额度。
    settings.REGISTER_LIMIT = 11
    for mode in ("open", "invite", "closed"):
        for verify in (True, False):
            a.call("PATCH", "/admin/policy", {"registration_mode": mode, "verify_email": verify})
            username = f"new_{mode}_{int(verify)}"
            data = {"username": username, "password": "only-fixtures-1"}
            if verify:
                data["email"] = username + "@example.invalid"
            if mode == "invite":
                a.call("POST", "/auth/register", data, 403)
                data["invite_code"] = a.call("POST", "/admin/invites", {})["code"]
            count = len(mail.outbox)
            with django_capture_on_commit_callbacks(execute=True):
                a.call("POST", "/auth/register", data, 403 if mode == "closed" else 201)
            assert len(mail.outbox) == count + int(mode != "closed" and verify)
            if mode == "invite":
                a.call("POST", "/auth/register", data | {"username": "again"}, 403)
            if mode == "closed":
                assert not m.Account.objects.filter(username=username).exists()


def test_moderation_status_and_invite_listing(author):
    a = author
    other = Author("reviewer")
    v = a.call("POST", "/skills", {"title": "海港", "definition": {"text": "听潮"}})
    path = "/skills/" + v["id"] + "/submit"
    sid = a.call("POST", path, {}, key="first")["id"]
    assert a.call("POST", path, {}, key="first")["id"] == sid
    assert a.call("GET", "/me/submissions")["items"][0]["status"] == "pending"
    assert not other.call("GET", "/me/submissions")["items"]
    a.call("GET", "/admin/invites", status=403)
    with actor(other.id):
        change(m.Account.objects.get(pk=other.id), is_staff=True)
    review = "/admin/submissions/" + sid + "/decisions"
    other.call("POST", review, {"approved": False, "note": "请补充说明"})
    other.call("POST", review, {"approved": True}, 404)
    assert not a.call("GET", "/public/skills")["items"]
    assert a.call("GET", "/me/submissions")["items"][0]["note"] == "请补充说明"
    assert other.call("GET", "/admin/submissions?status=rejected")["items"][0]["id"] == sid
    assert not other.call("GET", "/admin/submissions")["items"]
    invite = other.call("POST", "/admin/invites", {})
    info = other.call("GET", "/admin/invites")["items"][0]
    assert (
        info["id"] == invite["id"]
        and "token_digest" not in info
        and invite["code"] not in str(info)
    )
    other.call("POST", "/admin/invites/" + invite["id"] + "/revoke", {})
    assert other.call("GET", "/admin/invites")["items"][0]["revoked_at"]
    assert {"invite_created", "invite_revoked", "submission_rejected"} <= {
        r["action"] for r in other.call("GET", "/admin/audit")["items"]
    }


def test_sample_only_uses_selected_version_files(model):
    a = model
    skill = a.call(
        "POST",
        "/skills",
        {"title": "海港", "definition": {"text": "听潮", "files": {"参考.md": "两声汽笛"}}},
    )
    a.call(
        "POST",
        "/skills/" + skill["id"] + "/test",
        {
            "project_id": a.p.split("/")[-1],
            "branch_id": a.b.split("/")[-1],
            "model_profile_id": a.profile,
            "sample": "海风",
        },
        202,
    )
    tick()
    assert "听潮" in a.calls[0] and "两声汽笛" in a.calls[0]
