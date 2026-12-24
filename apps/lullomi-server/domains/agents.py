"""作者智能体目录和生命周期。历史版本只有可用性和审计字段可变。"""

from collections import defaultdict
from functools import cache
from typing import Literal
from uuid import UUID, uuid4

from django.db.models import F, Func, JSONField, Q, Value
from pydantic import Field, StrictBool

from common.agent import SOURCES
from common.db import (
    active,
    actor,
    add,
    change,
    digest,
    ensure,
    fields,
    lock_project,
    one,
    replay,
    require,
)
from common.web import Input, api
from worker.engine import lock_author

from . import models as m
from .accounts import audit
from .connections import profile
from .flows import NAMES, AgentVersionIn, binding_id, resolve, save_version
from .maintenance import agent_purge_requests


def owned_definitions(uid):
    projects = active(m.Project, owner_id=uid).values("id")
    return (
        m.AgentDefinition.objects.filter(owner_id=uid)
        .filter(Q(project_id=None) | Q(project_id__in=projects))
        .exclude(id__in=agent_purge_requests(uid).values("target_id"))
    )


def available_versions(uid):
    heads = owned_definitions(uid).filter(is_enabled=True, is_deleted=False, is_archived=False)
    return active(m.AgentVersion, owner_id=uid, definition_id__in=heads.values("id"))


def version_history(head):
    return list(
        m.AgentVersion.objects.filter(owner_id=head.owner_id, definition_id=head.id).order_by(
            "-version"
        )
    )


def state(head):
    if head.is_deleted:
        return "deleted"
    if head.is_archived:
        return "archived"
    return "enabled" if head.is_enabled else "disabled"


def save_snapshot(uid, data, base=None):
    """调用方持有作者锁。在同一事务中写主表，冻结本次保存的全部内容。"""
    validate_dependencies(uid, data.project_id, data.definition)
    values = {
        "title": data.title,
        "schema_version": 1,
        "definition": data.definition,
        "version": base.version + 1 if base else 1,
        "current_version_id": uuid4(),
    }
    if base:
        head = change(base, **values)
    else:
        head = add(m.AgentDefinition, owner_id=uid, project_id=data.project_id, **values)
    return add(
        m.AgentVersion,
        id=head.current_version_id,
        definition_id=head.id,
        owner_id=uid,
        project_id=head.project_id,
        version=head.version,
        title=head.title,
        schema_version=head.schema_version,
        definition=head.definition,
    )


def restore_definition(uid, snapshot):
    """个人包只含脱敏且重绑后的快照，按版本号最高的一条还原当前配置。"""
    return add(
        m.AgentDefinition,
        owner_id=uid,
        id=snapshot["definition_id"],
        current_version_id=snapshot["id"],
        **{
            name: snapshot[name]
            for name in ("project_id", "title", "version", "definition", "schema_version")
        },
    )


def validate_dependencies(uid, project, d):
    skills = [binding_id(pk) for pk in d.get("skill_ids", [])]
    if skills:
        d["skill_ids"] = skills
    require(len(skills) == len(set(skills)), 422, "invalid_agent_policy")
    for pk in skills:
        resolve(uid, project, m.SkillVersion, pk)
    if d.get("model_profile_id"):
        d["model_profile_id"] = binding_id(d["model_profile_id"])
        profile(uid, d["model_profile_id"])


def available_dependencies(uid):
    skills = {
        str(k): pid
        for k, pid in active(m.SkillVersion, owner_id=uid).values_list("id", "project_id")
    }
    connections = active(
        m.ModelConnection, owner_id=uid, authorized_version=F("endpoint_version")
    ).values("id")
    models = set(
        map(
            str,
            active(m.ModelProfile, owner_id=uid, connection_id__in=connections).values_list(
                "id", flat=True
            ),
        )
    )
    return skills, models


def diagnostics(dependencies, rows):
    skills, models = dependencies
    issues = []
    for row in rows:
        d = row.definition
        if d.get("model_profile_id") and d["model_profile_id"] not in models:
            issues.append(f"v{row.version} 的模型不可用或地址待授权")
        for pk in d.get("skill_ids", []):
            if pk not in skills or skills[pk] not in (None, row.project_id):
                issues.append(f"v{row.version} 的技能不可用或不适用于本书")
                break
    return issues


def references(uid, rows):
    # 只提取运行计划的角色 ID，不加载正文、检查点或模型返回值。
    projects = active(m.Project, owner_id=uid).values("id")
    branches = active(m.Branch, owner_id=uid, project_id__in=projects).values("id")
    chapters = active(m.Chapter, owner_id=uid, branch_id__in=branches).values("id")
    versions = {str(r.id): r for r in rows}
    flows = defaultdict(list)
    tasks = defaultdict(list)
    visible = (
        active(m.FlowVersion, owner_id=uid)
        .filter(Q(project_id=None) | Q(project_id__in=projects))
        .order_by("id")
    )
    graphs = {str(f.id): f for f in visible}

    # 共享子流程只按作用域和深度展开一次。保留重复调用的不同节点路径。
    @cache
    def visit(flow_id, pid, depth):
        f = graphs.get(flow_id)
        if depth > 4 or not f or f.project_id not in (None, pid):
            return ()
        found = []
        for node in f.definition.get("nodes", []):
            if node["type"] == "subflow":
                child = (node.get("version_id") or "").lower()
                for v, suffix, inputs, pending in visit(child, pid, depth + 1):
                    found.append(
                        (
                            v,
                            node["id"] + "/" + suffix,
                            inputs,
                            pending or bool(f.definition.get("requires_binding")),
                        )
                    )
            else:
                v = versions.get((node.get("agent_version_id") or "").lower())
                if v and v.project_id in (None, pid):
                    found.append(
                        (
                            v,
                            node["id"],
                            list(node.get("inputs", {})),
                            bool(f.definition.get("requires_binding")),
                        )
                    )
            # 已发布的运行计划最多有 100 个节点。超限的旧图仅显示每个角色版本的首条引用。
            if len(found) > 100:
                found = list({item[0].id: item for item in reversed(found)}.values())
        return tuple(found)

    for flow_id, f in graphs.items():
        for v, path, inputs, pending in visit(flow_id, f.project_id, 0):
            flows[v.definition_id].append(
                {
                    "id": f.id,
                    "title": f.title,
                    "project_id": f.project_id,
                    "version": f.version,
                    "node": path,
                    "agent_version": v.version,
                    "requires_binding": pending,
                    "input_names": inputs,
                }
            )
    history = active(
        m.Task,
        owner_id=uid,
        project_id__in=projects,
        branch_id__in=branches,
        flow_version_id__isnull=False,
    ).filter(Q(chapter_id=None) | Q(chapter_id__in=chapters))
    ids = Func(
        F("input_refs"),
        Value("$.plan[*][*].agent_version_id"),
        function="jsonb_path_query_array",
        output_field=JSONField(),
    )
    for t in (
        history.annotate(role_ids=ids, debug_role=F("input_refs__node__agent_version_id"))
        .values(
            "id",
            "status",
            "kind",
            "project_id",
            "branch_id",
            "chapter_id",
            "flow_version_id",
            "updated_at",
            "queue_reason",
            "role_ids",
            "debug_role",
        )
        .order_by("-updated_at", "id")
        .iterator()
    ):
        used = defaultdict(set)
        for pk in [*t.pop("role_ids"), t.pop("debug_role")]:
            v = versions.get(pk.lower()) if isinstance(pk, str) else None
            if v and v.project_id in (None, t["project_id"]):
                used[v.definition_id].add(v.version)
        for key, nums in used.items():
            tasks[key].append(t | {"agent_versions": sorted(nums)})
    return flows, tasks


def describe(head, rows):
    uid, key = head.owner_id, head.id
    status = state(head)
    flows, tasks = references(uid, rows)
    issues = diagnostics(available_dependencies(uid), rows)
    # 只在引用集合变化时重新确认。任务心跳和状态推进不阻塞停用。
    task_ids = sorted(t["id"] for t in tasks[key])
    basis = digest(
        [
            head.lock_version,
            [(r.id, r.lock_version) for r in rows],
            status,
            flows[key],
            task_ids,
            issues,
        ]
    )
    return {
        "versions": [fields(r, NAMES) for r in rows],
        "unavailable_versions": [
            r.version for r in rows if status != "enabled" or not r.is_enabled or r.is_deleted
        ],
        "state": status,
        "basis": basis,
        "flows": flows[key],
        "tasks": tasks[key],
        "issues": issues,
    }


@api.get("/agents/catalog")
def agent_catalog(request, cursor: int = 0, limit: int = 50):
    require(0 <= cursor and 1 <= limit <= 200)
    uid = request.user.id
    heads = owned_definitions(uid).defer("definition").order_by("-updated_at", "id")
    page = list(heads[cursor : cursor + limit + 1])
    items = []
    if page:
        grouped = defaultdict(list)
        rows = list(
            m.AgentVersion.objects.filter(
                owner_id=uid, definition_id__in=[r.id for r in page[:limit]]
            ).only("id", "definition_id", "version", "project_id", "definition")
        )
        for r in rows:
            grouped[r.definition_id].append(r)
        flows, tasks = references(uid, rows)
        dependencies = available_dependencies(uid)
        for row in page[:limit]:
            key = row.id
            counts = defaultdict(int)
            for task in tasks[key]:
                counts[task["status"]] += 1
            items.append(
                fields(row, "title project_id version updated_at")
                | {
                    "id": row.current_version_id,
                    "definition_id": key,
                    "version_count": len(grouped[key]),
                    "state": state(row),
                    "flow_count": len({r["id"] for r in flows[key]}),
                    "task_counts": dict(counts),
                    "issues": diagnostics(dependencies, grouped[key]),
                }
            )
    return {"items": items, "next_cursor": cursor + limit if len(page) > limit else None}


@api.get("/agents/catalog/{definition_id}")
def agent_detail(request, definition_id: UUID):
    head = ensure(owned_definitions(request.user.id).filter(pk=definition_id).first())
    return describe(head, version_history(head))


class AgentSample(Input):
    instruction: str = Field(min_length=1, max_length=10000)
    draft: str = Field(max_length=100000)
    variables: dict[str, str] = Field(default_factory=dict, max_length=100)
    workflow_version_id: UUID | None = None
    node_id: str | None = Field(None, max_length=405)


@api.post("/agents/{version_id}/simulate")
def simulate_agent(request, version_id: UUID, data: AgentSample):
    """仅渲染作者提供的样本。没有任务、模型调用、工具执行或作品正文。"""
    from common.templates import render_prompt

    from .flows import expand, skill_text

    uid = request.user.id
    row = ensure(available_versions(uid).filter(id=version_id).first())
    if row.project_id:
        one(m.Project, owner_id=uid, id=row.project_id)
    require(bool(data.workflow_version_id) == bool(data.node_id))
    require(not {"draft", "instruction"}.intersection(data.variables))
    require(sum(map(len, data.variables.values())) <= 100000)
    d = row.definition
    pid = row.project_id
    model_id = d.get("model_profile_id")
    origin = "agent" if model_id else "task"
    if data.workflow_version_id:
        flow = one(m.FlowVersion, owner_id=uid, id=data.workflow_version_id)
        if flow.project_id:
            one(m.Project, owner_id=uid, id=flow.project_id)
        pid = flow.project_id
        require(row.project_id in (None, pid), 404, "not_found")
        plan = expand(uid, pid, flow.definition)
        node = next(
            (
                n
                for g in plan
                for n in g
                if n["id"] == data.node_id and n.get("agent_version_id") == str(row.id)
            ),
            None,
        )
        require(node, 422, "invalid_agent_node", "该节点未绑定此版本")
        if node["inputs"]:
            require(
                set(data.variables) == set(node["inputs"]),
                422,
                "missing_input",
                "请按节点映射填写全部样本变量",
            )
        else:
            require(
                set(data.variables) <= set(node["ancestors"]),
                422,
                "missing_input",
                "请只填写上游节点的样本变量",
            )
        model_id = node.get("model_profile_id")
        origin = node["model_source"]
    label = "沿用任务模型"
    if model_id:
        c, p = profile(uid, model_id)
        label = c.name + " · " + p.model_name
    return {
        "prompt": render_prompt(
            d["prompt"], data.variables | {"instruction": data.instruction, "draft": data.draft}
        ),
        "skills": [
            skill_text(resolve(uid, pid, m.SkillVersion, pk)) for pk in d.get("skill_ids", [])
        ],
        "model_source": origin,
        "model_label": label,
        "context_sources": d.get("context_sources", list(SOURCES)),
        "declared_tools": d.get("tools", []),
    }


class AgentAction(Input):
    action: Literal["copy", "disable", "enable", "archive", "restore", "delete", "purge"]
    basis: str = Field(pattern="^[0-9a-f]{64}$")
    version_id: UUID | None = None
    title: str | None = Field(None, min_length=1, max_length=160)
    project_id: UUID | None = None
    retain_history: StrictBool = False
    confirm_purge: StrictBool = False


TRANSITIONS = {
    "disable": ({"enabled"}, "disabled"),
    "enable": ({"disabled"}, "enabled"),
    "archive": ({"enabled", "disabled"}, "archived"),
    "restore": ({"archived", "deleted"}, "disabled"),
    "delete": ({"enabled", "disabled", "archived"}, "deleted"),
    "purge": ({"deleted"}, "purged"),
}


def transition(request, head, data):
    uid = request.user.id
    if data.action != "purge":
        require("confirm_purge" not in data.model_fields_set)
    rows = version_history(head)
    key = head.id
    view = describe(head, rows)
    require(view["basis"] == data.basis, 409, "version_conflict")
    if data.action == "copy":
        source = next((r for r in rows if r.id == data.version_id), None)
        require(
            source
            and not head.is_deleted
            and not source.is_deleted
            and data.title
            and data.title.strip()
            and not data.retain_history
        )
        target = data.project_id if "project_id" in data.model_fields_set else source.project_id
        require(
            source.project_id in (None, target),
            422,
            "scope_mismatch",
            "作品专用智能体只能在原书内复制",
        )
        clone = save_version(
            uid,
            "agents",
            AgentVersionIn(
                title=data.title.strip(), project_id=target, definition=source.definition
            ),
        )
        return {"definition_id": clone.definition_id, "state": "enabled"}
    require(not (data.model_fields_set & {"title", "version_id", "project_id"}))
    allowed, new = TRANSITIONS[data.action]
    require(view["state"] in allowed, 409, "invalid_transition", "请刷新智能体状态")
    if data.action in ("delete", "purge"):
        require(
            data.retain_history or not (view["flows"] or view["tasks"]),
            409,
            "agent_referenced",
            "仍有引用，请确认保留历史或先替换绑定",
        )
    else:
        require(not data.retain_history)
    if data.action == "purge":
        require(data.confirm_purge, 422, "invalid_input", "请确认彻底删除全部版本")
        audit(request, "agent_purge", key, "agent")
        return {"definition_id": key, "state": new}
    if new == "enabled":
        dependencies = available_dependencies(uid)
        require(
            not diagnostics(dependencies, [head]),
            409,
            "binding_changed",
            "请编辑并保存新版，修复最新版本的模型或技能",
        )
        # 只修复旧库的回收标记和依赖可用性，正常生命周期不重写历史快照。
        for row in rows:
            enabled = not diagnostics(dependencies, [row])
            if row.is_deleted or row.is_enabled != enabled:
                change(row, is_enabled=enabled, is_deleted=False)
    change(
        head,
        is_enabled=new == "enabled",
        is_archived=new == "archived",
        is_deleted=new == "deleted",
    )
    return {"definition_id": key, "state": new}


@api.post("/agents/catalog/{definition_id}/actions")
def agent_action(request, definition_id: UUID, data: AgentAction):
    uid = request.user.id
    with actor(uid):
        top = owned_definitions(uid).filter(id=definition_id).only("project_id").first()
        if top:
            for pid in sorted({top.project_id, data.project_id} - {None}):
                lock_project(uid, pid)
        lock_author(uid)
        # 彻底删除后只允许本人同路径、同键、同体重放原回执。首次操作仍需可访问的版本。
        head = owned_definitions(uid).filter(pk=definition_id).select_for_update().first()
        require(head or data.action == "purge", 404, "not_found")

        def perform():
            require(top and head, 404, "not_found")
            return transition(request, head, data)

        # 显式空值指定个人范围，省略表示保持原范围。
        return replay(request, data.model_dump(exclude_unset=True), perform)


def write_agent(request, data, version_id=None):
    uid = request.user.id
    with actor(uid):
        if data.project_id:
            lock_project(uid, data.project_id)
        lock_author(uid)

        heads = owned_definitions(uid).filter(is_deleted=False)
        base = None
        if version_id:
            # 同键重放可使用提交时的快照。首次提交必须以主表当前版本为基准。
            parent = m.AgentVersion.objects.filter(owner_id=uid, pk=version_id).values(
                "definition_id"
            )
            base = ensure(heads.select_for_update().filter(pk__in=parent).first())
            require(base.project_id == data.project_id)

        def save():
            if base:
                require(base.current_version_id == version_id, 409, "version_conflict")
                require(not base.is_archived, 409, "invalid_transition", "请先恢复归档的智能体")
            return {"id": save_version(uid, "agents", data, base).id}

        result = (
            replay(request, data.model_dump(), save)
            if request.headers.get("Idempotency-Key")
            else save()
        )
        saved = (
            m.AgentVersion.objects.filter(owner_id=uid, definition_id__in=heads.values("id"))
            .filter(id=result["id"], project_id=data.project_id)
            .first()
        )
        require(saved, 404, "not_found")
        return fields(saved, NAMES)
