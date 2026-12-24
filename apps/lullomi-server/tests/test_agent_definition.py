"""AD 角色主表、不可变配置、旧包以及版本授权。"""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from django.db import IntegrityError, connection, connections

from common.db import actor, change
from domains import models as m
from domains.maintenance import purge_agents
from tests.conftest import Author
from tests.test_agent import start, workflow
from tests.test_agent_management import CAT, ROLE, act
from worker.engine import tick


def test_split_storage_history_and_lifecycle(model):
    a = model
    skill = a.call("POST", "/skills", {"title": "短句", "definition": {"text": "检查分句"}})
    d = {
        "prompt": "初版",
        "model_profile_id": a.profile,
        "skill_ids": [skill["id"]],
        "context_sources": ["facts"],
        "tools": ["search_facts"],
    }
    role = a.call("POST", "/agents", ROLE | {"definition": d})
    head = m.AgentDefinition.objects.get(pk=role["definition_id"], owner_id=a.id)
    assert head.title == role["title"] and str(head.current_version_id) == role["id"]
    assert not head.is_archived and head.is_enabled and head.project_id is None
    first = m.AgentVersion.objects.get(pk=role["id"])
    stamp = (first.updated_at, first.lock_version)
    assert head.definition == first.definition == d
    assert head.version == 1 and head.schema_version == first.schema_version
    assert role["definition"] == d
    flow = workflow(a, [{"id": "w", "type": "write_candidate", "agent_version_id": role["id"]}])
    task = start(a, a.payload | {"workflow_version_id": flow})
    second = a.call(
        "POST", "/agents/" + role["id"] + "/versions", ROLE | {"title": "改名"}, key="v2"
    )
    head.refresh_from_db()
    assert (
        head.title == "改名"
        and str(head.current_version_id) == second["id"]
        and head.lock_version == 2
    )
    assert head.version == 2 and head.definition == ROLE["definition"]
    first.refresh_from_db()
    assert first.definition == d and head.access_version == 1
    assert a.call("GET", CAT + "/" + str(head.id))["versions"] == [second, role]
    assert tick() and a.call("GET", task)["status"] == "completed"
    assert len(a.calls) == 1 and "初版" in a.calls[0]
    act(a, role, "archive")
    head.refresh_from_db()
    assert head.is_archived and not head.is_enabled and not head.is_deleted
    assert not m.AuthorPreference.objects.filter(feature__startswith="archived_agent:").exists()
    a.call("POST", "/agents/" + second["id"] + "/versions", ROLE, 409)
    act(a, role, "restore")
    head.refresh_from_db()
    assert not (head.is_archived or head.is_enabled or head.is_deleted)
    act(a, role, "delete", retain_history=True)
    head.refresh_from_db()
    assert head.is_deleted and str(head.deleted_by) == a.id and head.access_version > 1
    first.refresh_from_db()
    assert first.definition == d and (first.updated_at, first.lock_version) == stamp
    assert not a.call("GET", "/agents")["items"]
    act(a, role, "purge", retain_history=True, confirm_purge=True)
    assert purge_agents() and not m.AgentDefinition.objects.filter(pk=head.id).exists()
    assert a.call("GET", "/skills")["items"] == [skill]


def test_constraints_and_parent_authorization(model):
    a = model
    role = a.call("POST", "/agents", ROLE)
    other = Author("ad_other")
    foreign = other.call("POST", "/agents", ROLE)
    another = a.call("POST", "/agents", ROLE)
    head = m.AgentDefinition.objects.get(pk=role["definition_id"])
    for bad in (another["id"], foreign["id"], uuid4()):
        with pytest.raises(IntegrityError), actor(a.id), connection.cursor() as c:
            m.AgentDefinition.objects.filter(pk=head.id).update(current_version_id=bad)
            c.execute("SET CONSTRAINTS ALL IMMEDIATE")
    for changes in ({"is_archived": True}, {"project_id": a.p.split("/")[-1]}):
        with pytest.raises(IntegrityError), actor(a.id):
            m.AgentDefinition.objects.filter(pk=head.id).update(**changes)
    with pytest.raises(IntegrityError), actor(a.id), connection.cursor() as c:
        m.AgentDefinition.objects.filter(pk=head.id).update(definition={"prompt": "越过版本"})
        c.execute("SET CONSTRAINTS ALL IMMEDIATE")
    for changes in ({"definition": {"prompt": "越过版本"}}, {"title": "覆盖旧标题"}):
        with pytest.raises(IntegrityError), actor(a.id):
            m.AgentVersion.objects.filter(pk=role["id"]).update(**changes)
    flow = workflow(a, [{"id": "w", "type": "write_candidate", "agent_version_id": role["id"]}])
    task = start(a, a.payload | {"workflow_version_id": flow})
    with actor(a.id):
        change(head, is_enabled=False)
    assert a.call("GET", CAT + "/" + str(head.id))["state"] == "disabled"
    assert a.call("GET", "/agents")["items"] == [another]
    a.call("POST", "/agents/" + role["id"] + "/simulate", {"instruction": "写", "draft": ""}, 404)
    a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": flow}, 404)
    tick()
    assert not a.calls and a.call("GET", task)["status"] == "stale"


def test_restore_reordered_agent_versions(model):
    from domains import archive

    a = model
    first = a.call("POST", "/agents", ROLE)
    a.call("POST", "/agents/" + first["id"] + "/versions", ROLE | {"title": "最新"})
    other = Author("ad_restored")
    with actor(a.id):
        pkg = archive.verify(archive.pack(a.id))
    pkg.libraries["agent_version"].reverse()
    with actor(other.id):
        archive.install(other.id, pkg)
    head = m.AgentDefinition.objects.get(owner_id=other.id)
    assert head.definition == ROLE["definition"]
    assert head.title == "最新" and str(head.id) != first["definition_id"]
    assert m.AgentVersion.objects.get(pk=head.current_version_id).version == 2
    assert other.call("GET", CAT)["items"][0]["version_count"] == 2


@pytest.mark.django_db(transaction=True)
def test_concurrent_agent_append(author):
    from django.test import Client

    a = author
    first = a.call("POST", "/agents", ROLE)
    barrier = Barrier(2)

    def append(title):
        client = Client(enforce_csrf_checks=True)
        client.cookies.update(a.client.cookies)
        try:
            barrier.wait(timeout=5)
            return client.post(
                "/api/v1/agents/" + first["id"] + "/versions",
                ROLE | {"title": title},
                content_type="application/json",
                HTTP_IDEMPOTENCY_KEY=uuid4().hex,
                HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
            ).status_code
        finally:
            connections.close_all()

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(append, ["甲", "乙"])) == [200, 409]
    head = m.AgentDefinition.objects.get(pk=first["definition_id"])
    versions = m.AgentVersion.objects.filter(definition_id=head.id)
    assert versions.count() == 2 and versions.get(pk=head.current_version_id).version == 2
