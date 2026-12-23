import json
from uuid import uuid4

import pytest
from django.test import Client


class Author:
    def __init__(self, name):
        self.client = Client(enforce_csrf_checks=True)
        self.call("GET", "/auth/csrf")
        data = {"username": name, "password": "Lullomi-demo-2026!"}
        self.id = self.call("POST", "/auth/register", data, 201)["id"]
        self.call("POST", "/auth/login", data)

    def call(self, method, path, data=None, status=200, key=None, etag=None, upload=False):
        kwargs = {
            "HTTP_X_CSRFTOKEN": self.client.cookies["csrftoken"].value
            if "csrftoken" in self.client.cookies
            else "",
            "HTTP_IDEMPOTENCY_KEY": key or uuid4().hex,
        }
        if etag:
            kwargs["HTTP_IF_MATCH"] = etag
        uri = "/api/v1" + path
        if upload:
            resp = self.client.post(uri, data, **kwargs)
        else:
            resp = self.client.generic(
                method,
                uri,
                json.dumps(data) if data is not None else "",
                content_type="application/json",
                **kwargs,
            )
        assert resp.status_code == status, (uri, resp.status_code, resp.content[:400])
        from tests.test_contract import check_response

        result = resp.json()
        check_response(method, uri, status, result)
        return result

    def book(self):
        p = self.call("POST", "/projects", {"title": "灯下"}, 201)
        self.p = "/projects/" + p["id"]
        self.b = self.p + "/branches/" + p["main_branch_id"]
        self.ch = self.call("POST", self.b + "/chapters", {"title": "序"}, 201)["id"]
        self.c = self.b + "/chapters/" + self.ch
        return self


@pytest.fixture
def author(db):
    return Author("writer").book()


from adapters import provider


@pytest.fixture
def model(author, settings, monkeypatch):
    from cryptography.fernet import Fernet

    settings.MODEL_KEY = Fernet.generate_key().decode()
    settings.MODEL_ENDPOINTS = ("http://127.0.0.1:8123/v1",)
    a = author
    a.profile = a.call(
        "POST",
        "/connections",
        {
            "name": "test",
            "endpoint": settings.MODEL_ENDPOINTS[0],
            "model_name": "demo",
            "secret": "private",
        },
        201,
    )["model_profile_id"]
    a.call("PATCH", a.p, {"external_allowed": True})
    a.calls = []

    def fake(conn, profile, prompt, delta):
        a.calls.append(prompt)
        delta("候选")
        return "候选", {"prompt_tokens": 2, "completion_tokens": 1}

    monkeypatch.setattr(provider, "complete", fake)
    d = a.call("GET", a.c + "/draft")
    a.payload = {
        "kind": "generate_chapter",
        "chapter_id": a.ch,
        "base_revision_id": d["revision_id"],
        "instruction": "起笔",
        "model_profile_id": a.profile,
    }
    return a


@pytest.fixture(autouse=True)
def restore_seeds(request):
    marker = request.node.get_closest_marker("django_db")
    if not marker or not marker.kwargs.get("transaction"):
        return
    request.getfixturevalue("transactional_db")
    from common.db import SYSTEM, actor, add
    from domains import models as m

    if not m.Account.objects.filter(id=SYSTEM).exists():
        with actor(SYSTEM):
            add(
                m.Account,
                id=SYSTEM,
                username="_worker",
                display_name="系统",
                account_kind="service",
            )
            add(
                m.SitePolicy,
                site_name="test",
                registration_mode="open",
                resource_profile="B",
                upload_bytes=33554432,
                storage_bytes=1073741824,
                worker_limit=2,
                retention={},
            )
