import pytest

from domains import models as m
from worker.engine import tick


def test_gate(model):
    a = model
    nodes = [
        {"id": "plan", "type": "author_confirm"},
        {"id": "a", "type": "write_candidate"},
        {"id": "r", "type": "review"},
    ]
    definition = {"nodes": nodes, "edges": [["plan", "a"], ["a", "r"]]}
    a.call("POST", "/workflows/validate", {"definition": definition | {"edges": [["a", "a"]]}}, 422)
    flow = a.call("POST", "/workflows", {"title": "手动", "definition": definition})
    t = a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": flow["id"]}, 202)
    u = a.b + "/tasks/" + t["id"]
    tick()
    assert not a.calls and a.call("GET", u)["status"] == "awaiting_confirmation"
    a.call("POST", u + "/actions", {"action": "confirm", "expected_generation": 1})
    tick()
    assert a.call("GET", u)["status"] == "completed" and len(a.calls) == 2
    assert m.ReviewIssue.objects.count() == 1 and m.Suggestion.objects.count() == 1
    a.call("GET", u + "/trace")
    assert len(a.calls) == 2


def test_mapping_and_conditions(model):
    a = model
    u = "/workflows"
    nodes = [
        {"id": "write", "type": "write_candidate"},
        {"id": "check", "type": "condition", "source": "write", "equals": "不会命中"},
        {"id": "edit", "type": "revise", "rounds": 4, "when": "check", "inputs": {"text": "write"}},
    ]
    graph = {"nodes": nodes, "edges": [["write", "check"], ["check", "edit"]]}
    a.call("POST", u + "/validate", {"definition": graph | {"edges": []}}, 422)
    flow = a.call("POST", u, {"title": "分支", "definition": graph})
    a.call(
        "POST",
        a.b + "/tasks",
        a.payload | {"workflow_version_id": flow["id"], "candidate_count": 2},
        202,
    )
    tick()
    assert len(a.calls) == 2 and m.Suggestion.objects.count() == 2


def test_agent_template_and_debug(model):
    a = model
    skill = a.call("POST", "/skills", {"title": "对白", "definition": {"text": "避免复述"}})
    agent = a.call(
        "POST",
        "/agents",
        {"title": "审稿", "definition": {"prompt": "对白是否自然", "skill_ids": [skill["id"]]}},
    )
    sub = a.call(
        "POST",
        "/workflows",
        {
            "title": "对白检查",
            "definition": {
                "nodes": [
                    {
                        "id": "reader",
                        "type": "custom",
                        "operation": "review",
                        "agent_version_id": agent["id"],
                    }
                ]
            },
        },
    )
    flow = a.call(
        "POST",
        "/workflows",
        {
            "title": "手动",
            "definition": {
                "nodes": [
                    {"id": "main", "type": "write_candidate"},
                    {"id": "sub", "type": "subflow", "version_id": sub["id"]},
                ],
                "edges": [["main", "sub"]],
            },
        },
    )
    t = a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": flow["id"]}, 202)
    a.call(
        "POST",
        "/workflows/" + flow["id"] + "/versions",
        {"title": "新版", "definition": {"nodes": [{"id": "main", "type": "write_candidate"}]}},
    )
    tick()
    assert len(a.calls) == 2 and "避免复述" in a.calls[1] and "对白是否自然" in a.calls[1]
    assert a.call("GET", a.b + "/tasks/" + t["id"])["flow_version_id"] == flow["id"]
    body = {
        "project_id": a.p.split("/")[-1],
        "branch_id": a.b.split("/")[-1],
        "model_profile_id": a.profile,
        "sample": "你好",
        "node_id": "reader",
    }
    task = a.call("POST", "/workflows/" + sub["id"] + "/debug", body, 202)
    tick()
    assert a.call("GET", a.b + "/tasks/" + task["task_id"])["debug_output"] == "候选"
    assert (
        "你好" in a.calls[-1]
        and m.ReviewIssue.objects.count() == 1
        and m.Suggestion.objects.count() == 1
    )
    a.call("PATCH", a.p, {"external_allowed": False})
    a.call("POST", "/workflows/" + sub["id"] + "/debug", body, 403)


def test_pause_and_uncertainty(model, monkeypatch):
    from adapters import provider

    a = model
    t = a.call("POST", a.b + "/tasks", a.payload, 202)
    u = a.b + "/tasks/" + t["id"]
    a.call("POST", u + "/actions", {"action": "pause", "expected_generation": 1})
    tick()
    assert not a.calls
    a.call("POST", u + "/actions", {"action": "resume", "expected_generation": 1})

    def interrupted(*args):
        a.calls.append("once")
        raise EOFError

    monkeypatch.setattr(provider, "complete", interrupted)
    tick()
    tick()
    assert len(a.calls) == 1 and a.call("GET", u)["status"] == "uncertain"
    a.call("POST", u + "/actions", {"action": "retry_node", "expected_generation": 2}, 409)


def test_binding_and_round_limit(model):
    a = model
    sub = a.call(
        "POST",
        "/workflows",
        {"title": "校核", "definition": {"nodes": [{"id": "r", "type": "review"}]}},
    )
    graph = {
        "nodes": [
            {"id": "private", "type": "write_candidate", "model_profile_id": a.profile},
            {"id": "cond", "type": "condition", "source": "private", "equals": "私人条件"},
            {
                "id": "fix",
                "type": "revise",
                "when": "cond",
                "inputs": {"私人变量": "private.output"},
                "rounds": 5,
            },
            {"id": "after", "type": "subflow", "version_id": sub["id"]},
        ],
        "edges": [["private", "cond"], ["cond", "fix"], ["fix", "after"]],
    }
    src = a.call("POST", "/workflows", {"title": "修订", "definition": graph})
    data = a.call("POST", "/workflows/" + src["id"] + "/export", {})
    assert all(
        token not in str(data)
        for token in [sub["id"], a.profile, "私人条件", "私人变量", "private"]
    )
    dest = a.call("POST", "/workflows/import", data)
    a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": dest["id"]}, 409)
    path = "/workflows/" + dest["id"] + "/bind"
    a.call("POST", path, {"bindings": {}}, 422)
    config = {
        "bindings": {
            "node0": {"model_profile_id": a.profile},
            "node1": {"equals": "候选"},
            "node3": {"version_id": sub["id"]},
        }
    }
    bound = a.call("POST", path, config)
    assert bound["definition"]["nodes"][2]["inputs"] == {"arg0": "node0"}
    a.call(
        "POST",
        a.b + "/tasks",
        a.payload | {"workflow_version_id": bound["id"], "max_revision_rounds": 2},
        202,
    )
    tick()
    assert len(a.calls) == 4 and m.Suggestion.objects.count() == 1
    assert m.NodeRun.objects.get(node_path="flow/node2").round_no == 2


def test_debug_candidate_isolated(model):
    a = model
    flow = a.call(
        "POST",
        "/workflows",
        {"title": "隔离", "definition": {"nodes": [{"id": "w", "type": "write_candidate"}]}},
    )
    body = {
        "project_id": a.p.split("/")[-1],
        "branch_id": a.b.split("/")[-1],
        "model_profile_id": a.profile,
        "node_id": "w",
        "sample": "合成样本",
    }
    task = a.call("POST", "/workflows/" + flow["id"] + "/debug", body, 202)
    tick()
    assert a.call("GET", a.b + "/tasks/" + task["task_id"])["debug_output"] == "候选"
    assert not m.Suggestion.objects.exists() and m.Revision.objects.count() == 1


def test_public_flow_and_layout(model):
    from common.db import actor, change
    from tests.conftest import Author

    a = model
    b = Author("another")
    graph = {
        "layout": {"writer": {"x": 5, "y": 10}},
        "nodes": [
            {
                "id": "writer",
                "type": "write_candidate",
                "prompt": "私稿专属",
                "model_profile_id": a.profile,
            }
        ],
    }
    flow = a.call("POST", "/workflows", {"title": "共享流程", "definition": graph})
    assert a.call("GET", "/workflows")["items"][0]["definition"] == graph
    submission = a.call("POST", "/workflows/" + flow["id"] + "/submit", {})
    assert not b.call("GET", "/public/workflows")["items"]
    with actor(a.id):
        change(m.Account.objects.get(pk=a.id), is_staff=True)
    a.call("POST", "/admin/submissions/" + submission["id"] + "/decisions", {"approved": True})
    public = b.call("GET", "/public/workflows")["items"][0]
    assert "私稿专属" not in str(public) and a.profile not in str(public)
    copied = b.call("POST", "/public/workflows/" + public["id"] + "/install", {})
    assert copied["requires_binding"] and copied["id"] != flow["id"]
    b.call(
        "POST",
        "/workflows/" + copied["id"] + "/bind",
        {"bindings": {"node0": {"model_profile_id": a.profile}}},
        404,
    )


def test_compare_and_author_alternative(model, monkeypatch, settings):
    from adapters import provider

    a = model
    p = a.call(
        "POST",
        "/connections",
        {"name": "另版", "endpoint": settings.MODEL_ENDPOINTS[0], "model_name": "alternative"},
        201,
    )["model_profile_id"]
    graph = {
        "nodes": [
            {"id": "w", "type": "write_candidate"},
            {"id": "judge", "type": "compare", "inputs": {"text": "w.output"}},
        ],
        "edges": [["w", "judge"]],
    }
    f = a.call("POST", "/workflows", {"title": "比较", "definition": graph})

    def fake(c, profile, prompt, delta):
        a.calls.append(prompt)
        return ("推荐一" if len(a.calls) == 3 else profile.model_name), {}

    monkeypatch.setattr(provider, "complete", fake)
    t = a.call(
        "POST",
        a.b + "/tasks",
        a.payload
        | {
            "workflow_version_id": f["id"],
            "candidate_count": 2,
            "candidate_profile_ids": [a.profile, p],
        },
        202,
    )
    tick()
    info = a.call("GET", a.b + "/tasks/" + t["id"])
    assert info["outputs"]["judge"] == "推荐一" and "alternative" in a.calls[-1]
    selected = next(item for item in info["candidates"] if item["candidate_ref"] == "alternative")
    r = a.call(
        "POST",
        a.b + "/suggestions/" + selected["id"] + "/apply",
        {},
        etag=a.call("GET", a.c + "/draft")["etag"],
    )
    assert r["plain_text"] == "alternative" and not r["final_id"]


def test_subflow_limit_and_authorization(model):
    a = model

    def make(nodes):
        return a.call("POST", "/workflows", {"title": "嵌套", "definition": {"nodes": nodes}})["id"]

    writer = make([{"id": "w", "type": "write_candidate"}])

    def sub(version):
        return {"id": "nested", "type": "subflow", "version_id": version}

    multiple = make([sub(writer), {"id": "second", "type": "write_candidate"}])
    a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": multiple}, 422)
    for _ in range(5):
        writer = make([sub(writer)])
    a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": writer}, 422)
    assert not tick() and not a.calls


def test_limited_prompt_interpolation(model):
    import json

    a = model
    for expr in [
        "{{ draft | upper }}",
        "{% for x in draft %}{{ x }}{% endfor %}",
        "{{ x.y }}",
        "{{ 2 * 3 }}",
    ]:
        a.call("POST", "/agents", {"title": "受限模板", "definition": {"prompt": expr}}, 422)
    agent = a.call(
        "POST",
        "/agents",
        {"title": "主笔", "definition": {"prompt": "按 {{ instruction }} 写，参考 {{ plan }}。"}},
    )
    flow = a.call(
        "POST",
        "/workflows",
        {
            "title": "写作",
            "definition": {
                "nodes": [
                    {"id": "p", "type": "outline"},
                    {
                        "id": "w",
                        "type": "write_candidate",
                        "agent_version_id": agent["id"],
                        "inputs": {"plan": "p"},
                    },
                ],
                "edges": [["p", "w"]],
            },
        },
    )
    t = a.call(
        "POST",
        a.b + "/tasks",
        a.payload | {"instruction": "{{ author }}", "workflow_version_id": flow["id"]},
        202,
    )
    tick()
    assert a.call("GET", a.b + "/tasks/" + t["id"])["status"] == "completed"
    assert json.loads(a.calls[1])["agent"] == "按 {{ author }} 写，参考 候选。"


@pytest.mark.django_db(transaction=True)
def test_control_simulation_and_strict_branch(model):
    a = model
    graph = {
        "nodes": [
            {"id": "draft", "type": "write_candidate"},
            {"id": "ok", "type": "condition", "source": "draft", "equals": "候选"},
            {"id": "next", "type": "condition", "source": "ok", "equals": 1},
            {"id": "review", "type": "review", "when": "next"},
            {"id": "gate", "type": "author_confirm", "when": "next", "inputs": {"text": "draft"}},
        ],
        "edges": [["draft", "ok"], ["ok", "next"], ["next", "review"], ["next", "gate"]],
    }
    flow = a.call("POST", "/workflows", {"title": "条件", "definition": graph})
    path = "/workflows/" + flow["id"]

    def simulate(node, prior, status=200):
        return a.call("POST", path + "/simulate", {"node_id": node, "prior": prior}, status)

    assert simulate("ok", {"draft": "候选"})["matched"] is True
    assert simulate("next", {"ok": True})["matched"] is False
    assert simulate("next", {"ok": None})["matched"] is False
    assert simulate("gate", {"draft": "示例", "next": True})["state"] == "awaiting_confirmation"
    assert simulate("gate", {"draft": "示例", "next": False})["state"] == "skipped"
    simulate("draft", {}, 422)
    simulate("next", {}, 422)
    simulate("ok", {"draft": "候选", "other": 42}, 422)
    assert not m.Task.objects.exists() and not a.calls
    exported = a.call("POST", path + "/export", {})
    conditions = [n for n in exported["definition"]["nodes"] if n["type"] == "condition"]
    assert all(n["equals"] is None and "equals" in n["bindings"] for n in conditions)
    a.call("POST", a.b + "/tasks", a.payload | {"workflow_version_id": flow["id"]}, 202)
    assert tick() and len(a.calls) == 1 and m.Task.objects.get().status == "completed"
    assert not m.ReviewIssue.objects.exists()
