"""AM 合成角色及工作流，除显式 tick 外均不应调用模型。"""

import json

import pytest

from adapters import provider
from common.db import actor, change
from domains import models as m
from tests.conftest import Author
from tests.test_agent import start, workflow
from worker.engine import tick

ROLE = {"title": "校读", "definition": {"prompt": "核查 {{ instruction }}"}}
CAT = "/agents/catalog"


def test_catalog_groups_before_paging(model):
    a = model
    first = a.call("POST", "/agents", ROLE)
    second = a.call("POST", "/agents/" + first["id"] + "/versions", ROLE | {"title": "校读新版"})
    book = a.call("POST", "/agents", ROLE | {"project_id": a.p.split("/")[-1]})
    other = Author("different").book()
    assert other.call("GET", CAT)["items"] == []
    other.call("GET", CAT + "/" + first["definition_id"], status=404)
    page = a.call("GET", CAT + "?limit=1")
    assert page["next_cursor"] == 1 and len(page["items"]) == 1
    more = a.call("GET", CAT + "?limit=1&cursor=1")
    assert more["next_cursor"] is None
    entries = {x["definition_id"]: x for x in page["items"] + more["items"]}
    assert set(entries) == {first["definition_id"], book["definition_id"]}
    assert entries[first["definition_id"]]["version_count"] == 2
    assert entries[first["definition_id"]]["id"] == second["id"]
    assert "definition" not in entries[first["definition_id"]]
    versions = a.call("GET", CAT + "/" + first["definition_id"])["versions"]
    assert versions == [second, first]
    assert len(a.call("GET", "/agents")["items"]) == 3
    a.call("GET", CAT + "?limit=0", status=422)
    a.call("DELETE", a.p)
    assert len(a.call("GET", CAT)["items"]) == 1
    a.call("GET", CAT + "/" + book["definition_id"], status=404)
    assert not a.calls


def act(a, row, action, status=200, **extra):
    path = CAT + "/" + row["definition_id"]
    detail = a.call("GET", path)
    return a.call(
        "POST", path + "/actions", {"action": action, "basis": detail["basis"], **extra}, status
    )


def test_lifecycle_stale_and_replay(model):
    a = model
    row = a.call("POST", "/agents", ROLE, key="initial")
    assert row == a.call("POST", "/agents", ROLE, key="initial")
    path = CAT + "/" + row["definition_id"]
    basis = a.call("GET", path)["basis"]
    cmd = {"action": "copy", "basis": basis, "version_id": row["id"], "title": "副本"}
    other = Author("outside")
    other.call("POST", path + "/actions", cmd, 404)
    result = a.call("POST", path + "/actions", cmd, key="duplicate")
    assert result == a.call("POST", path + "/actions", cmd, key="duplicate")
    assert result["definition_id"] != row["definition_id"] and len(a.call("GET", CAT)["items"]) == 2
    a.call("POST", "/agents/" + row["id"] + "/versions", ROLE)
    a.call("POST", path + "/actions", cmd, 409)
    a.call("POST", "/agents/" + row["id"] + "/versions", ROLE, 409)
    assert act(a, row, "archive")["state"] == "archived"
    assert a.call("GET", path)["state"] == "archived"
    assert len(a.call("GET", "/agents")["items"]) == 1
    act(a, row, "enable", 409)
    assert act(a, row, "restore")["state"] == "disabled"
    act(a, row, "enable")
    assert act(a, row, "delete")["state"] == "deleted"
    assert act(a, row, "restore")["state"] == "disabled"
    act(a, row, "enable")
    assert len(a.call("GET", "/agents")["items"]) == 3 and not a.calls


def test_impact_nested_and_reactivated_task(model):
    a = model
    skill = a.call("POST", "/skills", {"title": "提示", "definition": {"text": "查看场景"}})
    row = a.call(
        "POST",
        "/agents",
        {"title": "执笔", "definition": {"prompt": "写", "skill_ids": [skill["id"]]}},
    )
    path = CAT + "/" + row["definition_id"]
    before = a.call("GET", path)
    sub = workflow(a, [{"id": "w", "type": "write_candidate", "agent_version_id": row["id"]}])
    flow = workflow(a, [{"id": "s", "type": "subflow", "version_id": sub}])
    url = start(a, a.payload | {"workflow_version_id": flow})
    view = a.call("GET", path)
    assert view["basis"] != before["basis"] and {r["node"] for r in view["flows"]} == {"w", "s/w"}
    assert view["tasks"][0]["id"] == url.split("/")[-1] and view["tasks"][0]["status"] == "queued"
    assert "instruction" not in view["tasks"][0]
    act(a, row, "delete", 409)
    act(a, row, "disable")
    a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": flow}, 404)
    act(a, row, "enable")
    tick()
    assert a.call("GET", url)["status"] == "stale" and not a.calls
    act(a, row, "delete", retain_history=True)
    assert a.call("GET", url)["status"] == "stale"
    assert len(a.call("GET", path)["flows"]) == 2
    assert a.call("GET", "/skills")["items"] == [skill]


def test_scope_and_invalid_dependencies(model):
    a = model
    pid = a.p.split("/")[-1]
    role = a.call("POST", "/agents", ROLE | {"project_id": pid})
    act(
        a,
        role,
        "copy",
        404,
        version_id=role["id"],
        title="越界",
        project_id=Author("separate").book().p.split("/")[-1],
    )
    skill = a.call(
        "POST", "/skills", {"title": "提示", "project_id": pid, "definition": {"text": "写景"}}
    )
    data = {"title": "主笔", "definition": {"prompt": "写", "skill_ids": [skill["id"]]}}
    a.call("POST", "/agents", data, 404)
    row = a.call("POST", "/agents", data | {"project_id": pid})
    act(a, row, "disable")
    with actor(a.id):
        change(m.SkillVersion.objects.get(pk=skill["id"]), is_enabled=False)
    act(a, row, "enable", 409)
    assert a.call("GET", CAT + "/" + row["definition_id"])["issues"]
    assert not a.calls


def test_preview_origins_and_isolated_sample(model):
    a = model
    skill = a.call("POST", "/skills", {"title": "场景", "definition": {"text": "先写潮声"}})
    row = a.call(
        "POST",
        "/agents",
        {
            "title": "写作",
            "definition": {
                "prompt": "{{ instruction }} / {{ draft }}",
                "skill_ids": [skill["id"]],
                "tools": ["search_notes"],
                "model_profile_id": a.profile,
            },
        },
    )
    w = {"id": "w", "type": "write_candidate", "agent_version_id": row["id"]}
    for node, extra, origin in [
        (w, {}, "agent"),
        (w | {"model_profile_id": a.profile}, {}, "node"),
        (w, {"overrides": [{"node": "w", "model_profile_id": a.profile}]}, "override"),
        (w, {"candidate_profile_ids": [a.profile]}, "candidate"),
    ]:
        flow = workflow(a, [node])
        data = a.payload | {"workflow_version_id": flow} | extra
        item = a.call("POST", a.b + "/context/preview", data)["nodes"][0]
        assert (
            item["model_source"] == origin
            and item["agent_title"] == "写作"
            and item["agent_version"] == 1
        )
        assert (
            item["skill_labels"] == ["场景 · v1"]
            and item["declared_tools"] == ["search_notes"]
            and item["tools"] == []
        )
    sample = {
        "instruction": "合成",
        "draft": "雾港",
        "variables": {},
        "workflow_version_id": flow,
        "node_id": "w",
    }
    url = "/agents/" + row["id"] + "/simulate"
    result = a.call("POST", url, sample)
    assert result["prompt"] == "合成 / 雾港" and result["skills"] == ["先写潮声"]
    a.call("POST", url, sample | {"node_id": "absent"}, 422)
    Author("visitor").call("POST", url, sample, 404)
    act(a, row, "disable")
    a.call("POST", url, sample, 404)
    assert not a.calls and not m.Task.objects.exists()


def test_team_and_public_rebind(model):
    a = model
    other = Author("recipient")
    templates = a.call("GET", "/agents/templates")["items"]
    assert {t["key"] for t in templates} == {"writer", "outline", "continuity", "style"}
    skill = a.call("POST", "/skills", {"title": "设定", "definition": {"text": "仅甲书可见"}})
    data = {
        "title": "单章协作",
        "bindings": {"writer": {"model_profile_id": a.profile, "skill_ids": [skill["id"]]}},
    }
    url = "/agents/teams"
    other.call("POST", url, data, 404)
    assert other.call("GET", "/agents")["items"] == []
    result = a.call("POST", url, data, key="team")
    assert a.call("POST", url, data, key="team") == result
    assert len(a.call("GET", "/agents")["items"]) == 4
    assert (
        m.AgentDefinition.objects.filter(
            owner_id=a.id, current_version_id__in=result["versions"].values()
        ).count()
        == 4
    )
    second = a.call("POST", url, data)
    assert not set(result["versions"].values()) & set(second["versions"].values())
    flow = result["workflow_version_id"]
    plan = a.call("POST", a.b + "/context/preview", a.payload | {"workflow_version_id": flow})[
        "nodes"
    ]
    assert [n["type"] for n in plan] == [
        "outline",
        "author_confirm",
        "write_candidate",
        "review",
        "review",
        "author_review",
    ]
    assert plan[2]["model_source"] == "agent" and plan[2]["skill_labels"] == ["设定 · v1"]
    pkg = a.call("POST", "/workflows/" + flow + "/export", {})
    assert not any(
        x in str(pkg)
        for x in [a.profile, skill["id"], "仅甲书可见", "prompt", *result["versions"].values()]
    )
    copied = other.call("POST", "/workflows/import", pkg)
    assert copied["requires_binding"]
    path = "/workflows/" + copied["id"] + "/bind"
    other.call("POST", path, {"bindings": {}}, 422)
    nodes = [n["id"] for n in pkg["definition"]["nodes"] if n.get("bindings")]
    assert len(nodes) == 4

    def bind(ids):
        return {"bindings": {key: {"agent_version_id": value} for key, value in zip(nodes, ids)}}

    other.call("POST", path, bind(result["versions"].values()), 404)
    own = other.call("POST", url, {"title": "重绑"})
    bound = other.call("POST", path, bind(own["versions"].values()))
    assert not bound["requires_binding"] and not a.calls
    assert not m.Task.objects.exists()
    task = start(a, a.payload | {"workflow_version_id": flow})
    tick()
    assert a.call("GET", task)["status"] == "awaiting_confirmation" and len(a.calls) == 1


def test_book_team_isolation(model):
    a = model
    pid = a.p.split("/")[-1]
    data = {"title": "本书专用", "project_id": pid}
    row = a.call("POST", "/agents/teams", data)
    assert all(v["project_id"] == pid for v in a.call("GET", "/agents")["items"])
    assert all(r["flow_count"] == 1 for r in a.call("GET", CAT)["items"])
    a.call(
        "POST",
        "/workflows",
        {
            "title": "通用",
            "definition": {
                "nodes": [
                    {
                        "id": "w",
                        "type": "write_candidate",
                        "agent_version_id": row["versions"]["writer"],
                    }
                ]
            },
        },
        404,
    )
    a.call("DELETE", a.p)
    a.call("POST", "/agents/teams", data, 404)
    assert not a.call("GET", CAT)["items"] and not a.calls


def test_archived_personal_package_requires_new_binding(model):
    from django.core.files.uploadedfile import SimpleUploadedFile

    a = model
    row = a.call("POST", "/agents", ROLE)
    workflow(a, [{"id": "w", "type": "write_candidate", "agent_version_id": row["id"]}])
    act(a, row, "archive")
    assert all(not k.startswith("archived_agent:") for k in a.call("GET", "/me")["preferences"])
    out = a.call("POST", "/me/exports", {})
    raw = a.client.get("/api/v1/files/" + out["file_id"]).content
    assert row["id"].encode() not in raw
    other = Author("rebind")
    preview = other.call(
        "POST", "/me/restores/preview", {"file": SimpleUploadedFile("p.json", raw)}, upload=True
    )
    other.call("POST", "/me/restores/" + preview["restore_id"] + "/commit", {})
    flow = other.call("GET", "/workflows")["items"][0]
    assert flow["definition"]["requires_binding"] and flow["definition"]["nodes"][0][
        "bindings"
    ] == ["agent_version_id"]
    own = other.call("POST", "/agents", ROLE)
    other.call(
        "POST",
        "/workflows/" + flow["id"] + "/bind",
        {"bindings": {"w": {"agent_version_id": own["id"]}}},
    )
    assert not a.calls


@pytest.mark.django_db(transaction=True)
def test_team_review_and_preserved_history(model, monkeypatch):
    a = model

    def reply(c, p, prompt, delta):
        data = json.loads(prompt)
        a.calls.append(data)
        return ("[]" if data["task"] == "review" else data["node"] + "结果"), {}

    monkeypatch.setattr(provider, "complete", reply)
    draft = a.call("GET", a.c + "/draft")
    team = a.call("POST", "/agents/teams", {"title": "夜航"})
    path = start(a, a.payload | {"workflow_version_id": team["workflow_version_id"]})
    assert tick() and len(a.calls) == 1
    assert a.call("GET", path)["waiting"] == "confirm_outline"
    a.call(
        "POST",
        path + "/actions",
        {
            "action": "confirm",
            "expected_generation": 1,
            "node_id": "confirm_outline",
            "approved_text": "作者章纲",
        },
    )
    assert tick() and len(a.calls) == 4
    assert a.calls[1]["prior"] == {"outline": "作者章纲"}
    assert {item["node"] for item in a.calls[2:]} == {"continuity", "style"}
    assert a.call("GET", path)["waiting"] == "final_review"
    a.call(
        "POST",
        path + "/actions",
        {"action": "confirm", "node_id": "final_review", "expected_generation": 2},
    )
    assert tick()
    task = a.call("GET", path)
    assert task["status"] == "completed" and task["candidates"][0]["candidate_ref"] == "writer结果"
    trace = a.call("GET", path + "/trace")
    assert trace["items"]
    writer = next(
        v for v in a.call("GET", "/agents")["items"] if v["id"] == team["versions"]["writer"]
    )
    act(a, writer, "disable")
    act(a, writer, "delete", retain_history=True)
    assert a.call("GET", path)["candidates"] == task["candidates"]
    assert a.call("GET", path + "/trace") == trace
    assert a.call("GET", a.c + "/draft") == draft
    assert (
        a.call("PUT", a.c + "/draft", {"plain_text": "手写夜航"}, etag=draft["etag"])["plain_text"]
        == "手写夜航"
    )
    assert len(a.calls) == 4 and m.Task.objects.count() == 1 and not m.Finalization.objects.exists()


def test_dependency_repair_and_reference_stability(model):
    a = model
    skill = a.call("POST", "/skills", {"title": "意象", "definition": {"text": "潮声"}})
    data = {"title": "校读", "definition": {"prompt": "写", "skill_ids": [skill["id"].upper()]}}
    row = a.call("POST", "/agents", data)
    assert row["definition"]["skill_ids"] == [skill["id"]]
    a.call(
        "POST",
        "/agents",
        {
            "title": "重复",
            "definition": {"prompt": "写", "skill_ids": [skill["id"], skill["id"].upper()]},
        },
        422,
    )
    path = CAT + "/" + row["definition_id"]
    node = {"type": "write_candidate", "id": "w", "agent_version_id": row["id"].upper()}
    sub = workflow(a, [node])
    flow = workflow(a, [{"id": "sub", "type": "subflow", "version_id": sub.upper()}])
    task = start(a, a.payload | {"workflow_version_id": flow})
    before = a.call("GET", path)
    assert len(before["flows"]) == 2 and len(before["tasks"]) == 1
    assert tick() and a.call("GET", task)["status"] == "completed"
    assert a.call("GET", path)["basis"] == before["basis"]
    act(a, row, "disable")
    with actor(a.id):
        change(m.SkillVersion.objects.get(pk=skill["id"]), is_enabled=False)
    a.call(
        "POST",
        "/workflows",
        {
            "title": "失效引用",
            "definition": {"nodes": [{"id": "sub", "type": "subflow", "version_id": sub}]},
        },
        404,
    )
    repaired = a.call("POST", "/agents/" + row["id"] + "/versions", ROLE, key="repair")
    assert repaired == a.call("POST", "/agents/" + row["id"] + "/versions", ROLE, key="repair")
    assert a.call("GET", path)["state"] == "disabled" and not a.call("GET", "/agents")["items"]
    act(a, row, "enable")
    assert [r["version"] for r in a.call("GET", "/agents")["items"]] == [2]
    assert a.call("GET", path)["unavailable_versions"] == [1]
    a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": flow}, 404)
    assert len(a.calls) == 1


def test_purge_only_from_trash_with_confirmation_and_replay(model):
    from domains.maintenance import purge_agents

    a = model
    role = a.call("POST", "/agents", ROLE)
    a.call("POST", "/agents/" + role["id"] + "/versions", ROLE)
    other = Author("outside")
    copy = other.call("POST", "/agents", ROLE)
    act(a, role, "purge", 409, confirm_purge=True)
    act(a, role, "archive")
    act(a, role, "purge", 409, confirm_purge=True)
    act(a, role, "delete")
    path = CAT + "/" + role["definition_id"]
    url = path + "/actions"
    cmd = {"action": "purge", "basis": a.call("GET", path)["basis"], "confirm_purge": True}
    other.call("POST", url, cmd, 404)
    act(a, role, "restore", 422, confirm_purge=True)
    act(a, role, "purge", 422, confirm_purge="true")
    act(a, role, "purge", 422)
    act(a, role, "purge", 422, confirm_purge=False)
    act(a, role, "restore")
    act(a, role, "delete")
    a.call("POST", url, cmd, 409)
    cmd["basis"] = a.call("GET", path)["basis"]
    result = a.call("POST", url, cmd, key="remove")
    assert result == {"definition_id": role["definition_id"], "state": "purged"}
    assert m.AgentDefinition.objects.filter(owner_id=a.id, is_deleted=True).count() == 1
    assert m.AgentVersion.objects.filter(owner_id=a.id, is_deleted=False).count() == 2
    assert (
        m.AuditEvent.objects.filter(
            actor_id=a.id, action="agent_purge", target_id=role["definition_id"]
        ).count()
        == 1
    )
    assert a.call("GET", CAT)["items"] == []
    a.call("GET", path, status=404)
    a.call("POST", url, {"action": "restore", "basis": cmd["basis"]}, 404)
    a.call("POST", url, cmd, 404)
    assert a.call("POST", url, cmd, key="remove") == result
    assert purge_agents() and not purge_agents()
    assert not m.AgentVersion.objects.filter(owner_id=a.id).exists()
    assert not m.AuthorPreference.objects.filter(
        owner_id=a.id, feature="archived_agent:" + role["definition_id"]
    ).exists()
    assert other.call("GET", CAT)["items"][0]["id"] == copy["id"]
    assert a.call("POST", url, cmd, key="remove") == result
    a.call("POST", url, cmd | {"confirm_purge": False}, 409, key="remove")
    assert not a.calls


def test_purge_preserves_history(model):
    from domains.maintenance import purge_agents

    a = model
    original = a.call("GET", a.c + "/draft")
    role = a.call("POST", "/agents", ROLE)
    flow = workflow(a, [{"id": "w", "type": "write_candidate", "agent_version_id": role["id"]}])
    task = start(a, a.payload | {"workflow_version_id": flow})
    assert tick()
    before = a.call("GET", task)["candidates"]
    assert before
    with actor(a.id):
        m.FlowBinding.objects.create(
            owner_id=a.id, flow_version_id=flow, node_id="w", agent_version_id=role["id"]
        )
    act(a, role, "delete", retain_history=True)
    act(a, role, "purge", 409, confirm_purge=True)
    act(a, role, "purge", confirm_purge=True, retain_history=True)
    assert purge_agents()
    assert not m.FlowBinding.objects.filter(owner_id=a.id, agent_version_id=role["id"]).exists()
    assert a.call("GET", task)["candidates"] == before and a.call("GET", task + "/trace")["items"]
    assert a.call("GET", a.c + "/draft") == original
    a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": flow}, 404)
    assert len(a.calls) == 1


def test_purge_confirmed_agent_after_project_is_recycled(model):
    from domains.maintenance import purge_agents

    a = model
    pid = a.p.split("/")[-1]
    data = ROLE | {"project_id": pid}
    role = a.call("POST", "/agents", data)
    newer = a.call("POST", "/agents/" + role["id"] + "/versions", data)
    unconfirmed = a.call("POST", "/agents", data)
    graph = {"nodes": [{"type": "write_candidate", "id": "w", "agent_version_id": role["id"]}]}
    flow = a.call(
        "POST", "/workflows", {"title": "本书流程", "project_id": pid, "definition": graph}
    )
    task_url = start(a, a.payload | {"workflow_version_id": flow["id"]})
    assert tick() and a.call("GET", task_url)["status"] == "completed"
    task_id = task_url.split("/")[-1]
    candidates = m.Suggestion.objects.filter(owner_id=a.id, task_id=task_id)
    candidate_ids = set(candidates.values_list("id", flat=True))
    assert candidate_ids
    with actor(a.id):
        binding = m.FlowBinding.objects.create(
            owner_id=a.id, flow_version_id=flow["id"], node_id="w", agent_version_id=role["id"]
        )
    act(a, role, "delete", retain_history=True)
    assert act(a, role, "purge", confirm_purge=True, retain_history=True)["state"] == "purged"
    act(a, unconfirmed, "delete")
    path = CAT + "/" + unconfirmed["definition_id"]
    cmd = {"action": "purge", "basis": a.call("GET", path)["basis"], "confirm_purge": True}
    snapshots = m.AgentVersion.objects.filter(definition_id=role["definition_id"])
    assert {str(v) for v in snapshots.values_list("id", flat=True)} == {role["id"], newer["id"]}

    a.call("DELETE", a.p)
    a.call("POST", path + "/actions", cmd, status=404)
    assert purge_agents() and not purge_agents()
    assert not m.AgentDefinition.objects.filter(pk=role["definition_id"]).exists()
    assert not snapshots.exists()
    assert not m.FlowBinding.objects.filter(pk=binding.id).exists()
    assert m.AgentDefinition.objects.filter(
        pk=unconfirmed["definition_id"], is_deleted=True
    ).exists()
    assert m.AgentVersion.objects.filter(pk=unconfirmed["id"]).exists()
    assert m.FlowVersion.objects.get(pk=flow["id"]).definition == graph
    assert m.Task.objects.filter(pk=task_id, status="completed").exists()
    assert set(candidates.values_list("id", flat=True)) == candidate_ids
    assert len(a.calls) == 1


def test_purge_retries_one_failure_without_losing_grants_or_blocking_others(model, monkeypatch):
    from django.db import DatabaseError
    from django.db.models import QuerySet

    from domains.maintenance import purge_agents

    a = model
    skill = a.call("POST", "/skills", {"title": "语气", "definition": {"text": "统一称谓"}})
    first = a.call("POST", "/agents", ROLE | {"project_id": a.p.split("/")[-1]})
    second = a.call("POST", "/agents", ROLE)
    untouched = a.call("POST", "/agents", ROLE)
    with actor(a.id):
        m.SkillGrant.objects.create(
            owner_id=a.id, agent_version_id=first["id"], skill_version_id=skill["id"], scope="read"
        )
    for row in (first, second, untouched):
        act(a, row, "delete")
    for row in (first, second):
        act(a, row, "purge", confirm_purge=True)
    original_delete = QuerySet.delete

    def fail_one(qs):
        if qs.model == m.AgentVersion and qs.filter(pk=first["id"]).exists():
            raise DatabaseError("synthetic")
        return original_delete(qs)

    with monkeypatch.context() as patch:
        patch.setattr(QuerySet, "delete", fail_one)
        assert purge_agents()
        assert m.AgentVersion.objects.filter(pk=first["id"]).exists()
        assert m.SkillGrant.objects.filter(agent_version_id=first["id"]).exists()
        assert not m.AgentVersion.objects.filter(pk=second["id"]).exists()
        assert [item["id"] for item in a.call("GET", CAT)["items"]] == [untouched["id"]]
    assert purge_agents() and not purge_agents()
    assert not m.AgentVersion.objects.filter(pk=first["id"]).exists()
    assert not m.SkillGrant.objects.filter(agent_version_id=first["id"]).exists()
    assert a.call("GET", "/skills")["items"] == [skill]
    assert act(a, untouched, "restore")["state"] == "disabled"
    assert not a.calls


def test_purge_prevents_queued_dispatch_and_late_restore(model):
    from domains.maintenance import purge_agents

    a = model
    role = a.call("POST", "/agents", ROLE)
    flow = workflow(a, [{"id": "w", "type": "write_candidate", "agent_version_id": role["id"]}])
    url = start(a, a.payload | {"workflow_version_id": flow})
    assert a.call("GET", url)["status"] == "queued"
    act(a, role, "delete", retain_history=True)
    path = CAT + "/" + role["definition_id"]
    old_basis = a.call("GET", path)["basis"]
    act(a, role, "purge", confirm_purge=True, retain_history=True)
    assert purge_agents()
    a.call("POST", path + "/actions", {"action": "restore", "basis": old_basis}, 404)
    a.call("POST", "/agents/" + role["id"] + "/versions", ROLE, 404)
    tick()
    assert a.call("GET", url)["status"] == "stale" and not a.calls
