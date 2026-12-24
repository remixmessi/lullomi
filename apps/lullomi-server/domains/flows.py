from graphlib import CycleError, TopologicalSorter
from pathlib import PurePosixPath
from uuid import UUID, uuid4

from django.db.models import Q
from pydantic import Field

from common.agent import MODEL_NODES, SOURCES, AgentDefinition, validate_policy
from common.db import Problem, active, actor, add, ensure, fields, lock_project, one, page, require
from common.templates import render_prompt, validate_prompt
from common.web import Input, api

from . import models as m

MODELS = {"skills": m.SkillVersion, "agents": m.AgentVersion, "workflows": m.FlowVersion}
NAMES = "title definition definition_id schema_version version project_id"


class Definition(Input):
    definition: dict


class Version(Definition):
    title: str = Field(min_length=1, max_length=160)
    project_id: UUID | None = None


class AgentVersionIn(Version):
    definition: AgentDefinition


def plan(definition):
    nodes = definition.get("nodes")
    edges = definition.get("edges", [])
    require(isinstance(nodes, list) and 0 < len(nodes) <= 64 and isinstance(edges, list))
    by_id = {}
    writers = []
    for node in nodes:
        require(
            isinstance(node, dict)
            and isinstance(node.get("id"), str)
            and node["id"]
            and node["id"] not in by_id
        )
        require(
            node.get("type")
            in (
                "outline",
                "author_confirm",
                "write_candidate",
                "review",
                "author_review",
                "context",
                "knowledge",
                "condition",
                "revise",
                "compare",
                "memory",
                "subflow",
                "custom",
            )
        )
        if "prompt" in node:
            validate_prompt(node["prompt"])
        if node["type"] == "write_candidate":
            writers.append(node["id"])
        if "revision_checks" in node:
            from .review import CHECKS

            checks = node["revision_checks"]
            require(
                node["type"] == "revise"
                and isinstance(checks, list)
                and 0 < len(checks) <= 12
                and all(c in CHECKS for c in checks)
                and isinstance(node.get("inputs"), dict)
                and "candidate" in node["inputs"]
            )
        if node["type"] == "revise":
            require(type(node.get("rounds")) is int and 0 < node["rounds"] <= 5)
        require(type(node.get("optional", False)) is bool)
        if node["type"] == "memory":
            require(node.get("operation", "read") in ("read", "propose"))
        elif node["type"] != "custom":
            require("operation" not in node)
        if node["type"] != "revise":
            require("rounds" not in node)
        if node["type"] == "custom":
            require(node.get("operation") in ("review", "outline", "context"))
        require(
            not set(node)
            & {
                "script",
                "exec",
                "endpoint",
                "secret",
                "tools",
                "context_sources",
                "skills",
                "disabled",
                "ancestors",
                "dependencies",
                "flow_ids",
                "skill_ids",
            }
        )
        for field in ("agent_version_id", "model_profile_id", "version_id"):
            if field in node:
                require(isinstance(node[field], str) and node[field])
        require("/" not in node["id"] and len(node["id"]) <= 80)
        require(
            isinstance(node.get("inputs", {}), dict)
            and all(isinstance(v, str) for v in node.get("inputs", {}).values())
        )
        if node["type"] == "condition":
            require("source" in node and "equals" in node)
            require(
                type(node["equals"]) in (bool, int, float, str)
                or (
                    node["equals"] is None
                    and isinstance(node.get("bindings"), list)
                    and "equals" in node["bindings"]
                ),
                422,
                "invalid_condition",
            )
        node = node.copy()
        node["inputs"] = {
            k: v.removesuffix(".output").removesuffix(".approved")
            for k, v in node.get("inputs", {}).items()
        }
        by_id[node["id"]] = node
    require(len(writers) <= 1)
    deps = {k: set() for k in by_id}
    for pair in edges:
        require(
            isinstance(pair, list)
            and len(pair) == 2
            and all(isinstance(k, str) and k in deps for k in pair)
        )
        deps[pair[1]].add(pair[0])
    for k, node in by_id.items():
        ancestors = set()
        todo = list(deps[k])
        while todo:
            dep = todo.pop()
            if dep in ancestors:
                continue
            ancestors.add(dep)
            todo.extend(deps[dep])
        refs = list(node.get("inputs", {}).values()) + [
            node[name] for name in ("source", "when") if name in node
        ]
        require(all(isinstance(r, str) and r in ancestors for r in refs), 422, "missing_input")
        if "when" in node:
            require(by_id[node["when"]]["type"] == "condition")
        if node["type"] == "revise":
            require(any(by_id[x]["type"] in ("write_candidate", "subflow") for x in ancestors))
    graph = TopologicalSorter(deps)
    try:
        graph.prepare()
    except CycleError:
        raise Problem(422, "cyclic_flow", "流程包含环路") from None
    groups = []
    while graph.is_active():
        keys = graph.get_ready()
        groups.append([by_id[k] for k in keys])
        graph.done(*keys)
    return groups


def skill_text(d):
    return d["text"] + "".join(
        f"\n\n## {name}\n{body}" for name, body in sorted(d.get("files", {}).items())
    )


def check_skill_files(d):
    files = d.get("files", {})
    require(isinstance(files, dict) and len(files) <= 255)
    names = {"skill.md"}
    for name, body in files.items():
        path = PurePosixPath(name)
        require(
            0 < len(name.encode()) <= 512
            and str(path) == name
            and not path.is_absolute()
            and ".." not in path.parts
            and "\\" not in name
            and ":" not in name
            and name.isprintable()
            and name.casefold() not in names
            and path.suffix.lower() in (".md", ".txt")
            and isinstance(body, str)
            and "\0" not in body
            and 0 < len(body.encode()) <= 256 * 1024
        )
        names.add(name.casefold())
    require(len(skill_text(d).encode()) <= 1024**2, 413, "upload_limit")


def check(kind, d):
    if kind == "workflows":
        plan(d)
    elif kind == "skills":
        require(
            set(d) <= {"text", "description", "files"}
            and isinstance(d.get("text"), str)
            and isinstance(d.get("description", ""), str)
        )
        check_skill_files(d)
    elif kind == "agents":
        validate_policy(d)
        validate_prompt(d["prompt"])


def binding_id(value):
    try:
        return str(UUID(value))
    except (ValueError, AttributeError, TypeError):
        raise Problem(422, "invalid_binding", "请使用有效的版本标识") from None


def check_agent_bindings(uid, project, graph):
    # 保存时只检查本次可见的角色绑定。嵌套上限和出口映射仍在运行前校验。
    seen = set()
    pending = [graph]
    for _ in range(5):
        children = set()
        for flow in pending:
            for node in flow["nodes"]:
                if node.get("agent_version_id"):
                    resolve(uid, project, m.AgentVersion, node["agent_version_id"])
                if node["type"] == "subflow" and node.get("version_id"):
                    children.add(binding_id(node["version_id"]))
        children -= seen
        if not children:
            break
        seen.update(children)
        pending = (
            active(m.FlowVersion, owner_id=uid, id__in=children)
            .filter(Q(project_id=None) | Q(project_id=project))
            .values_list("definition", flat=True)
        )


def save_version(uid, kind, data, base=None):
    check(kind, data.definition)
    if base:
        require(base.project_id == data.project_id)
    with actor(uid):
        if data.project_id:
            lock_project(uid, data.project_id)
        if kind == "agents":
            from .agents import save_snapshot

            return save_snapshot(uid, data, base)
        if kind == "workflows" and not data.definition.get("requires_binding"):
            from worker.engine import lock_author

            lock_author(uid)
            for n in data.definition["nodes"]:
                for field in ("agent_version_id", "version_id"):
                    if n.get(field):
                        n[field] = binding_id(n[field])
            check_agent_bindings(uid, data.project_id, data.definition)
        return add(
            MODELS[kind],
            owner_id=uid,
            definition_id=base.definition_id if base else uuid4(),
            version=base.version + 1 if base else 1,
            schema_version=1,
            is_enabled=base.is_enabled if base else True,
            **data.model_dump(),
        )


def routes(kind, model):
    schema = AgentVersionIn if kind == "agents" else Version

    @api.get("/" + kind, operation_id="list_" + kind, url_name="list_" + kind)
    def listing(request, cursor: int = 0, limit: int = 50):
        uid = request.user.id
        if model == m.AgentVersion:
            from .agents import available_versions

            return page(available_versions(uid), NAMES, cursor, limit)
        books = active(m.Project, owner_id=uid).values("id")
        return page(
            active(model, owner_id=uid).filter(Q(project_id=None) | Q(project_id__in=books)),
            NAMES,
            cursor,
            limit,
        )

    @api.post("/" + kind, operation_id="new_" + kind, url_name="new_" + kind)
    def create(request, data: schema):
        if kind == "agents":
            from .agents import write_agent

            return write_agent(request, data)
        return fields(save_version(request.user.id, kind, data), NAMES)

    @api.post(
        "/" + kind + "/{version_id}/versions",
        operation_id="version_" + kind,
        url_name="version_" + kind,
    )
    def version(request, version_id: UUID, data: schema):
        if kind == "agents":
            from .agents import write_agent

            return write_agent(request, data, version_id)
        return fields(
            save_version(
                request.user.id, kind, data, one(model, pk=version_id, owner_id=request.user.id)
            ),
            NAMES,
        )


for k, v in MODELS.items():
    routes(k, v)


@api.post("/workflows/validate")
def validate_flow(request, data: Definition):
    return {"groups": [[x["id"] for x in group] for group in plan(data.definition)]}


@api.get("/workflows/{version_id}/debug")
def debug(request, version_id: UUID, node_id: str):
    flow = one(m.FlowVersion, owner_id=request.user.id, id=version_id)
    if flow.project_id:
        one(m.Project, pk=flow.project_id, owner_id=request.user.id)
    nodes = [n for g in plan(flow.definition) for n in g if n["id"] == node_id]
    require(nodes)
    return {
        "node": nodes[0],
        "inputs": [e[0] for e in flow.definition.get("edges", []) if e[1] == node_id],
        "mode": "dry_run",
    }


def resolve(uid, project, model, pk):
    if model == m.AgentVersion:
        from .agents import available_versions

        obj = ensure(available_versions(uid).filter(pk=pk).first())
    else:
        obj = one(model, owner_id=uid, pk=pk)
    require(obj.project_id in (None, project), 404, "not_found")
    return obj.definition


def expand(uid, project, definition, seen=(), prefix="", inherited=()):
    """子流程入口继承父节点的依赖。输出映射必须指向唯一的末端。"""
    require(not definition.get("requires_binding"), 409, "binding_required")
    groups = plan(definition)
    parents = {n["id"]: [] for g in groups for n in g}
    for src, dest in definition.get("edges", []):
        parents[dest].append(src)
    result = []
    exits = {}

    def mapped(key):
        require(len(exits[key]) == 1, 422, "ambiguous_subflow_output")
        return exits[key][0]

    for group in groups:
        stage = []
        for original in group:
            node = original.copy()
            key = node["id"]
            node["id"] = prefix + key
            dependencies = sorted(
                {pk for src in parents[key] for pk in exits[src]} or set(inherited)
            )
            if node["type"] == "subflow":
                require(
                    not node.get("when")
                    and not node.get("inputs")
                    and not node.get("agent_version_id")
                    and not node.get("model_profile_id")
                )
                version = node.get("version_id")
                require(version and version not in seen and len(seen) < 4)
                sub = resolve(uid, project, m.FlowVersion, version)
                nested = expand(
                    uid, project, sub, seen + (version,), node["id"] + "/", dependencies
                )
                used = {dep for g in nested for child in g for dep in child["dependencies"]}
                exits[key] = [child["id"] for g in nested for child in g if child["id"] not in used]
                result.extend(nested)
                require(sum(map(len, result)) <= 100)
                continue
            exits[key] = [node["id"]]
            node["dependencies"] = dependencies
            node["flow_ids"] = list(seen)
            for name in ("when", "source"):
                if name in node:
                    node[name] = mapped(node[name])
            node["inputs"] = {name: mapped(src) for name, src in node["inputs"].items()}
            if node["type"] == "custom":
                node["type"] = node["operation"]
            node["model_source"] = "node" if node.get("model_profile_id") else "task"
            if node.get("agent_version_id"):
                require(node["type"] in MODEL_NODES, 422, "invalid_agent_node")
                node["agent_version_id"] = binding_id(node["agent_version_id"])
                agent = resolve(uid, project, m.AgentVersion, node["agent_version_id"])
                check("agents", agent)
                node["prompt"] = agent["prompt"]
                node["skill_ids"] = agent.get("skill_ids", [])
                node["skills"] = [
                    skill_text(resolve(uid, project, m.SkillVersion, pk))
                    for pk in node["skill_ids"]
                ]
                node["context_sources"] = agent.get("context_sources", list(SOURCES))
                node["tools"] = agent.get("tools", [])
                if agent.get("model_profile_id") and not node.get("model_profile_id"):
                    node["model_source"] = "agent"
                    node["model_profile_id"] = agent["model_profile_id"]
            stage.append(node)
        if stage:
            result.append(stage)
        require(sum(map(len, result)) <= 100)
    if not prefix:
        ancestors = {}
        for group in result:
            for node in group:
                deps = set(node["dependencies"])
                for parent in node["dependencies"]:
                    deps.update(ancestors[parent])
                ancestors[node["id"]] = deps
                node["ancestors"] = sorted(deps)
    return result


def enabled(node, prior):
    return "when" not in node or prior.get(node["when"]) is True


def matches(node, prior):
    value = prior.get(node["source"])
    expected = node["equals"]
    return value is not None and type(value) is type(expected) and value == expected


class ControlSample(Input):
    node_id: str = Field(min_length=1, max_length=80)
    prior: dict = Field(max_length=64)


@api.post("/workflows/{version_id}/simulate")
def simulate(request, version_id: UUID, data: ControlSample):
    from common.db import encode

    flow = one(m.FlowVersion, owner_id=request.user.id, pk=version_id)
    if flow.project_id:
        one(m.Project, owner_id=request.user.id, pk=flow.project_id)
    require(not flow.definition.get("requires_binding"), 409, "binding_required")
    node = next((n for g in plan(flow.definition) for n in g if n["id"] == data.node_id), None)
    require(node and node["type"] in ("condition", "author_confirm", "author_review"))
    keys = set(node["inputs"].values()) | {node[k] for k in ("when", "source") if k in node}
    require(set(data.prior) == keys, 422, "missing_input")
    require(len(encode(data.prior)) <= 20000, 413, "narrow_selection")
    result = {"mode": "isolated", "matched": None, "state": "skipped"}
    if not enabled(node, data.prior):
        return result
    if node["type"] == "condition":
        return result | {"matched": matches(node, data.prior), "state": "evaluated"}
    require(
        all(data.prior[key] is not None for key in node["inputs"].values()), 422, "missing_input"
    )
    return result | {"state": "awaiting_confirmation"}


class Sample(Input):
    project_id: UUID
    branch_id: UUID
    model_profile_id: UUID
    node_id: str
    sample: str = Field(min_length=1, max_length=20000)
    variables: dict = Field(default_factory=dict)


@api.post("/workflows/{version_id}/validate")
def validate_version(request, version_id: UUID):
    flow = one(m.FlowVersion, id=version_id, owner_id=request.user.id)
    if flow.project_id:
        one(m.Project, owner_id=request.user.id, id=flow.project_id)
    return validate_flow(request, Definition(definition=flow.definition))


@api.post("/workflows/{version_id}/debug", response={202: dict})
def debug_node(request, version_id: UUID, data: Sample):
    from ninja import Status

    from common.db import branch, digest, replay
    from worker import engine

    from .connections import permission, profile

    uid = request.user.id
    with actor(uid):
        b = branch(uid, data.project_id, data.branch_id)
        permission(uid, b.project_id)
        flow = resolve(uid, b.project_id, m.FlowVersion, version_id)
        node = next(
            (
                node
                for g in expand(uid, b.project_id, flow)
                for node in g
                if node["id"] == data.node_id
            ),
            None,
        )
        require(
            node
            and node["type"] in ("review", "outline", "compare", "write_candidate", "revise")
            and set(data.variables) == set(node.get("inputs", {}))
        )
        profile(uid, data.model_profile_id)
        refs = data.model_dump(mode="json") | {
            "workflow_version_id": str(version_id),
            "node": node,
            "binding_snapshot": True,
        }

        def submit():
            t = engine.submit(
                uid, refs, "debug", digest([request.path, request.headers["Idempotency-Key"]]), b
            )
            return {"task_id": t.id, "mode": "isolated"}

        return Status(202, replay(request, refs, submit))


def execute_sample(n, t, b):
    from common.db import SYSTEM, change, encode, scope
    from worker import engine

    refs = t.input_refs
    node = refs["node"]
    out = engine.invoke(
        n,
        encode(
            {
                "task": node["type"],
                "input": refs["sample"],
                "variables": refs.get("variables", {}),
                "prompt": render_prompt(
                    node.get("prompt"),
                    refs.get("variables", {})
                    | {"instruction": refs["sample"], "draft": refs["sample"]},
                ),
                "skills": node.get("skills", []),
            }
        ),
    )
    with actor(SYSTEM):
        task, _ = engine.current(n)
        if t.kind == "resource_organize":
            from .resources import Organization

            refs["resource_proposal"] = Organization.model_validate_json(out).model_dump()
        if t.kind == "planning" and "composition_id" in refs:
            from .planning import compose_result

            compose_result(b, task, out)
        elif t.kind == "planning" and "outline_basis" in refs:
            from .planning import rolling_proposals

            rolling_proposals(b, task, out)
        elif t.kind == "planning" and "discussion_source" in refs:
            from .planning import directions

            directions(b, task, out)
        elif t.kind == "planning":
            add(
                m.PlanningItem,
                **scope(b),
                mode="dialogue",
                status="pending",
                proposal={"title": refs["title"], "body": out, "task_id": str(t.id)}
                | ({"source": refs["source"]} if "source" in refs else {}),
            )
        change(task, input_refs=refs | {"debug_output": out})
        change(n, output_ref=out, status="completed")
        engine.mark(task, "completed")


class SkillSample(Input):
    project_id: UUID
    branch_id: UUID
    model_profile_id: UUID
    sample: str = Field(min_length=1, max_length=20000)


@api.post("/skills/{version_id}/test", response={202: dict})
def skill_test(request, version_id: UUID, data: SkillSample):
    from ninja import Status

    from common.db import branch, digest, replay
    from worker import engine

    from .connections import permission, profile

    uid = request.user.id
    with actor(uid):
        b = branch(uid, data.project_id, data.branch_id)
        permission(uid, b.project_id)
        profile(uid, data.model_profile_id)
        skill = resolve(uid, b.project_id, m.SkillVersion, version_id)
        refs = data.model_dump(mode="json") | {
            "skill_version_id": str(version_id),
            "binding_snapshot": True,
            "node": {"type": "skill_test", "skills": [skill_text(skill)]},
        }

        def submit():
            t = engine.submit(
                uid, refs, "debug", digest([request.path, request.headers["Idempotency-Key"]]), b
            )
            return {"task_id": t.id, "mode": "isolated"}

        return Status(202, replay(request, refs, submit))


def prepare_plan(b, head, params: dict) -> None:
    """预览和排队共用同一份依赖、模型、工具和来源解析。"""
    uid = b.owner_id
    from .connections import profile

    version = params.get("workflow_version_id")
    tools = params["allowed_tools"]
    require(
        len(set(tools)) == len(tools) and bool(tools) == bool(params["max_tool_rounds"]),
        422,
        "invalid_agent_policy",
    )
    if params["candidate_profile_ids"]:
        require(
            params["kind"] == "generate_chapter"
            and len(params["candidate_profile_ids"]) == params["candidate_count"]
        )
        for pk in params["candidate_profile_ids"]:
            profile(uid, pk)
    if params["fallback_profile_id"]:
        profile(uid, params["fallback_profile_id"])
    if not version:
        require(not params["overrides"] and not tools)
        return
    require(params["kind"] == "generate_chapter")
    plan = expand(uid, b.project_id, resolve(uid, b.project_id, m.FlowVersion, version))
    nodes = {node["id"]: node for group in plan for node in group}
    require(sum(n["type"] == "write_candidate" for n in nodes.values()) == 1)
    from .automation import apply_to_flow

    apply_to_flow(b, params, nodes)
    remaining = params["max_revision_rounds"]
    for node in nodes.values():
        sources = [nodes[src] for src in node["inputs"].values()]
        if any(src.get("disabled") for src in sources):
            require(
                (node["type"] == "revise" and node.get("revision_checks"))
                or (
                    node["type"] == "author_confirm"
                    and node.get("optional")
                    and all(
                        src.get("disabled") and src["type"] in ("review", "revise")
                        for src in sources
                    )
                ),
                422,
                "disabled_dependency",
            )
            node["disabled"] = True
        if node["type"] == "revise" and not node.get("disabled"):
            node["rounds"] = min(node["rounds"], remaining)
            remaining -= node["rounds"]
            if not node["rounds"]:
                node["disabled"] = True
    if any(
        n["type"] == "memory" and n.get("operation") == "propose" and not n.get("disabled")
        for n in nodes.values()
    ):
        require(not params.get("selection"), 422, "conflicting_context")
        require(str(head.final_id) == params["base_revision_id"], 409, "not_final")
    overrides = params["overrides"]
    require(len({item["node"] for item in overrides}) == len(overrides))
    for item in overrides:
        node = nodes.get(item["node"])
        require(node and node["type"] in MODEL_NODES)
        require(
            not (node["type"] == "write_candidate" and params["candidate_profile_ids"]),
            422,
            "ambiguous_model",
        )
        node["model_profile_id"] = item["model_profile_id"]
        node["model_source"] = "override"
    enabled = set()
    for node in nodes.values():
        if node.get("disabled"):
            node["tools"] = []
            continue
        if node.get("model_profile_id"):
            profile(uid, node["model_profile_id"])
        if node["type"] == "revise":
            require(
                any(nodes[x]["type"] == "write_candidate" for x in node["ancestors"]),
                422,
                "missing_input",
            )
        node["tools"] = sorted(set(node.get("tools", [])).intersection(tools))
        enabled.update(node["tools"])
    require(enabled == set(tools), 422, "invalid_agent_policy")
    params["plan"] = plan
    params["binding_snapshot"] = True


def check_sources(plan: list, info: dict) -> None:
    """模型返回的自然语言无法可靠拆分，沿数据依赖传播来源类型。"""
    available = {k for k in SOURCES if info.get(k)}
    origins = {}
    for group in plan:
        for node in group:
            kind = node["type"]
            used = set()
            if kind in MODEL_NODES:
                allowed = set(node.get("context_sources", SOURCES))
                for src in node["inputs"].values() or node["ancestors"]:
                    used.update(origins[src])
                require(used <= allowed, 422, "conflicting_context", "上游结果超出该角色的资料范围")
                used.update(available & allowed)
            elif kind == "author_confirm":
                for src in node["inputs"].values():
                    used.update(origins[src])
            elif kind == "condition":
                used.update(origins[node["source"]])
            elif kind == "knowledge":
                used = available & {"notes"}
            elif kind == "memory" and node.get("operation") != "propose":
                used = available & {"facts"}
            elif kind == "context":
                used = available.copy()
            if "when" in node:
                used.update(origins[node["when"]])
                require(
                    used <= set(node.get("context_sources", SOURCES)), 422, "conflicting_context"
                )
            origins[node["id"]] = used


def preview_nodes(uid, params: dict) -> list[dict]:
    from .agents import available_versions
    from .connections import profile

    known = {}
    nodes = [n for g in params.get("plan", []) for n in g]
    agents = {
        str(a.id): a
        for a in available_versions(uid).filter(
            id__in=[n["agent_version_id"] for n in nodes if n.get("agent_version_id")],
        )
    }
    skills = {
        str(k): f"{title} · v{version}"
        for k, title, version in active(
            m.SkillVersion,
            owner_id=uid,
            id__in=[pk for n in nodes for pk in n.get("skill_ids", [])],
        ).values_list("id", "title", "version")
    }

    def model(pk):
        if pk not in known:
            conn, p = profile(uid, pk)
            known[pk] = {
                "model_profile_id": str(p.id),
                "model_name": p.model_name,
                "connection_id": str(conn.id),
                "connection_name": conn.name,
                "endpoint_version": conn.endpoint_version,
            }
        return known[pk]

    result = []
    for group in params.get("plan", []):
        for n in group:
            models = []
            role = agents.get(n.get("agent_version_id"))
            ids = []
            if not n.get("disabled") and (
                n["type"] in MODEL_NODES or n.get("operation") == "propose"
            ):
                ids = params["candidate_profile_ids"] if n["type"] == "write_candidate" else []
                models = [
                    model(pk)
                    for pk in ids or [n.get("model_profile_id") or params["model_profile_id"]]
                ]
            result.append(
                {
                    "id": n["id"],
                    "type": n["type"],
                    "models": models,
                    "model_source": ("candidate" if ids else n["model_source"]) if models else None,
                    "agent_title": role.title if role else None,
                    "agent_version": role.version if role else None,
                    "declared_tools": role.definition.get("tools", []) if role else [],
                    "skill_labels": [skills.get(pk, "技能不可用") for pk in n.get("skill_ids", [])],
                    "disabled": n.get("disabled", False),
                    "fallback": model(params["fallback_profile_id"])
                    if models and params["fallback_profile_id"]
                    else None,
                    "tools": n["tools"],
                    "max_tool_rounds": params["max_tool_rounds"] if n["tools"] else 0,
                    "context_sources": n.get("context_sources", list(SOURCES))
                    if n["type"] in MODEL_NODES
                    else [],
                    "inputs": n["inputs"],
                    "dependencies": n["dependencies"],
                    "skill_ids": n.get("skill_ids", []),
                    "rounds": n.get("rounds", 1),
                    "agent_version_id": n.get("agent_version_id"),
                }
            )
    return result
